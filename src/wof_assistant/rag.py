"""Spoiler-Safe RAG (Retrieval-Augmented Generation) orchestrator.

Defense-in-Depth Flow:
1. Retrieve ONLY from the reader's unlocked books (or explicit one-time override).
2. Filter multi-turn conversation history so any prior one-time spoiler override
   turn CANNOT bleed back into subsequent normal spoiler-safe turns.
3. Short-circuit if zero lore passages match—never call the LLM without grounded
   context, eliminating pretraining spoiler leaks on locked topics like Pantala
   or Darkstalker.
4. Build a strict groundedness system prompt forbidding outside knowledge and
   requiring inline citations (`[Book Title, Chapter]`).
5. Support both synchronous `ask_lore_assistant` and token-streaming
   `stream_lore_assistant` (for FastAPI Server-Sent Events), with automatic
   graceful degradation if the upstream LLM hits a transient 503/429 error.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator, Sequence

from wof_assistant.catalog import BookCatalog
from wof_assistant.hybrid_search import hybrid_search_lore
from wof_assistant.models import (
    ChatMessage,
    Citation,
    LLMServiceError,
    LoreHit,
    RAGResponse,
    SearchResult,
)
from wof_assistant.providers import EmbeddingProvider, LLMClient
from wof_assistant.search import search_lore


def is_message_safe_for_books(
    assistant_msg: ChatMessage,
    allowed_book_ids: frozenset[str],
) -> bool:
    """Return True only if `assistant_msg` cites and reveals books inside `allowed_book_ids`.

    Protects both:
    - One-time spoiler overrides (`used_spoiler_override=True`) from bleeding
      into subsequent normal spoiler-safe turns.
    - Profile downgrades (where a user previously had Book 10 unlocked, got a
      non-override Book 10 answer, and later re-locked their profile to Book 1).
    """
    cited_books = frozenset(c.book_id for c in assistant_msg.citations)
    if not cited_books.issubset(allowed_book_ids):
        return False

    if assistant_msg.used_spoiler_override:
        revealed = frozenset(assistant_msg.overridden_book_ids)
        if not revealed or not revealed.issubset(allowed_book_ids):
            return False

    return True


def filter_safe_conversation_history(
    messages: Sequence[ChatMessage],
    allowed_book_ids: frozenset[str],
    *,
    max_turns: int = 4,
) -> list[tuple[str, str]]:
    """Extract recent `(role, content)` turns safe for the current book horizon.

    Crucial multi-turn security invariant:
    - If Turn 1 used a one-time spoiler override (e.g., peeking at Book 5), and
      Turn 2 returns to normal spoiler-safe mode (Book 1 only), Turn 1's spoiler
      exchange is EXCLUDED from Turn 2's prompt.
    - If Turn 1 cited a book that was unlocked at the time (e.g., Book 10) and
      the reader subsequently downgraded their profile (re-locking Book 10),
      Turn 1's now-locked exchange is ALSO excluded from Turn 2's prompt.
    """
    exchanges: list[tuple[ChatMessage, ChatMessage]] = []
    pending_user: ChatMessage | None = None

    for msg in messages:
        if msg.role == "user":
            pending_user = msg
        elif msg.role == "assistant" and pending_user is not None:
            exchanges.append((pending_user, msg))
            pending_user = None

    safe_pairs: list[tuple[ChatMessage, ChatMessage]] = [
        (user_msg, assistant_msg)
        for user_msg, assistant_msg in exchanges
        if is_message_safe_for_books(assistant_msg, allowed_book_ids)
    ]

    trimmed = safe_pairs[-max_turns:] if max_turns > 0 else []
    history: list[tuple[str, str]] = []
    for user_msg, assistant_msg in trimmed:
        history.append(("user", user_msg.content))
        history.append(("assistant", assistant_msg.content))
    return history


def build_rag_prompts(
    question: str,
    hits: tuple[LoreHit, ...],
    *,
    used_spoiler_override: bool = False,
    conversation_history: Sequence[tuple[str, str]] = (),
) -> tuple[str, str]:
    """Construct the (system_prompt, user_prompt) pair for grounded generation."""
    spoiler_rule = (
        "4. The user explicitly accepted a ONE-TIME SPOILER REVEAL for this question. "
        "Passages marked [SPOILER] come from books beyond their saved progress—"
        "clearly note which book each spoiler fact comes from."
        if used_spoiler_override
        else "4. STRICT SPOILER SHIELD: Never reveal, hint at, confirm, or deny ANY "
        "events, secret identities, parentage, tribe origins, or character fates "
        "that are NOT explicitly written in the LORE CONTEXT below—even if you "
        "know them from later Wings of Fire books."
    )

    system_prompt = (
        "You are a lore-accurate Wings of Fire scholar assistant.\n"
        "Follow these non-negotiable rules:\n"
        "1. Answer ONLY using facts explicitly stated in the provided LORE CONTEXT.\n"
        "2. Do NOT use outside memory, fanon, or later-book knowledge.\n"
        "3. Cite your sources inline in brackets using the exact format "
        "[Book Title, Chapter], e.g., [The Dragonet Prophecy, Ch. 1-5].\n"
        f"{spoiler_rule}\n"
        "5. If the LORE CONTEXT only partially answers the question, share what IS "
        "known within the provided passages and state clearly that no further lore "
        "was found in the currently unlocked books."
    )

    context_blocks: list[str] = []
    for idx, hit in enumerate(hits, start=1):
        spoiler_badge = " [SPOILER]" if hit.is_spoiler else ""
        context_blocks.append(
            f"--- Passage {idx}{spoiler_badge} ---\n"
            f"Source: [{hit.book.title}, {hit.entry.chapter}]\n"
            f"Title: {hit.entry.title}\n"
            f"Facts: {hit.entry.content}"
        )

    history_section = ""
    if conversation_history:
        formatted_turns = "\n".join(
            f"{role.upper()}: {text}" for role, text in conversation_history
        )
        history_section = f"RECENT SPOILER-SAFE CONVERSATION HISTORY:\n{formatted_turns}\n\n"

    user_prompt = (
        history_section
        + "LORE CONTEXT:\n"
        + "\n\n".join(context_blocks)
        + f"\n\nREADER QUESTION:\n{question}\n\n"
        "Provide a clear, accurate, concise answer grounded strictly in the LORE CONTEXT above."
    )
    return system_prompt, user_prompt


def _retrieve_for_rag(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    question: str,
    user_id: str,
    *,
    embedder: EmbeddingProvider | None,
    allow_spoilers: bool,
    override_book_ids: Iterable[str] | None,
    limit: int,
    fallback_on_llm_error: bool,
) -> tuple[SearchResult, str]:
    if embedder is not None:
        try:
            result = hybrid_search_lore(
                conn,
                catalog,
                question,
                user_id,
                embedder,
                allow_spoilers=allow_spoilers,
                override_book_ids=override_book_ids,
                limit=limit,
            )
            return result, "hybrid"
        except LLMServiceError:
            if not fallback_on_llm_error:
                raise
            result = search_lore(
                conn,
                catalog,
                question,
                user_id,
                allow_spoilers=allow_spoilers,
                override_book_ids=override_book_ids,
                limit=limit,
            )
            return result, "keyword_fallback"

    result = search_lore(
        conn,
        catalog,
        question,
        user_id,
        allow_spoilers=allow_spoilers,
        override_book_ids=override_book_ids,
        limit=limit,
    )
    return result, "keyword"


def _build_short_circuit_response(
    question: str,
    search_result: SearchResult,
    retrieval_mode: str,
) -> RAGResponse:
    if search_result.spoiler_warning is not None:
        titles = ", ".join(b.title for b in search_result.spoiler_warning.locked_books)
        answer = (
            "I couldn't find spoiler-free lore about that within your currently "
            f"unlocked books. Additional lore exists in locked book(s): {titles}."
        )
    else:
        answer = (
            "I don't have any lore entries matching that question in the current "
            "knowledge base within your unlocked books."
        )
    return RAGResponse(
        question=question,
        answer=answer,
        citations=(),
        spoiler_warning=search_result.spoiler_warning,
        used_spoiler_override=search_result.used_spoiler_override,
        overridden_book_ids=search_result.overridden_book_ids,
        retrieved_hits=(),
        retrieval_mode=retrieval_mode,
        llm_called=False,
    )


def _build_citations(hits: tuple[LoreHit, ...]) -> tuple[Citation, ...]:
    return tuple(
        Citation(
            entry_id=hit.entry.id,
            book_id=hit.entry.book_id,
            book_title=hit.book.title,
            chapter=hit.entry.chapter,
            title=hit.entry.title,
            is_spoiler=hit.is_spoiler,
        )
        for hit in hits
    )


def _build_degraded_fallback_text(exc: LLMServiceError, hits: tuple[LoreHit, ...]) -> str:
    passages = "\n\n".join(
        f"- [{hit.book.title}, {hit.entry.chapter}] {hit.entry.title}: {hit.entry.content}"
        for hit in hits
    )
    return (
        f"[Notice: {exc}]\n"
        "Showing the matching spoiler-safe lore passages directly while the AI model recovers:\n\n"
        f"{passages}"
    )


def ask_lore_assistant(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    question: str,
    user_id: str,
    *,
    llm_client: LLMClient,
    embedder: EmbeddingProvider | None = None,
    allow_spoilers: bool = False,
    override_book_ids: Iterable[str] | None = None,
    conversation_history: Sequence[tuple[str, str]] = (),
    limit: int = 5,
    temperature: float = 0.2,
    fallback_on_llm_error: bool = True,
) -> RAGResponse:
    """Answer a Wings of Fire question synchronously using Spoiler-Safe RAG."""
    search_result, retrieval_mode = _retrieve_for_rag(
        conn,
        catalog,
        question,
        user_id,
        embedder=embedder,
        allow_spoilers=allow_spoilers,
        override_book_ids=override_book_ids,
        limit=limit,
        fallback_on_llm_error=fallback_on_llm_error,
    )

    if not search_result.hits:
        return _build_short_circuit_response(question, search_result, retrieval_mode)

    citations = _build_citations(search_result.hits)
    system_prompt, user_prompt = build_rag_prompts(
        question,
        search_result.hits,
        used_spoiler_override=search_result.used_spoiler_override,
        conversation_history=conversation_history,
    )

    try:
        answer = llm_client.generate(
            system_prompt,
            user_prompt,
            temperature=temperature,
        )
    except LLMServiceError as exc:
        if not fallback_on_llm_error:
            raise
        return RAGResponse(
            question=question,
            answer=_build_degraded_fallback_text(exc, search_result.hits),
            citations=citations,
            spoiler_warning=search_result.spoiler_warning,
            used_spoiler_override=search_result.used_spoiler_override,
            overridden_book_ids=search_result.overridden_book_ids,
            retrieved_hits=search_result.hits,
            retrieval_mode=retrieval_mode,
            llm_called=False,
            degraded_error=str(exc),
        )

    return RAGResponse(
        question=question,
        answer=answer,
        citations=citations,
        spoiler_warning=search_result.spoiler_warning,
        used_spoiler_override=search_result.used_spoiler_override,
        overridden_book_ids=search_result.overridden_book_ids,
        retrieved_hits=search_result.hits,
        retrieval_mode=retrieval_mode,
        llm_called=True,
    )


def stream_lore_assistant(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    question: str,
    user_id: str,
    *,
    llm_client: LLMClient,
    embedder: EmbeddingProvider | None = None,
    allow_spoilers: bool = False,
    override_book_ids: Iterable[str] | None = None,
    conversation_history: Sequence[tuple[str, str]] = (),
    limit: int = 5,
    temperature: float = 0.2,
    fallback_on_llm_error: bool = True,
) -> Iterator[dict[str, object]]:
    """Stream token deltas followed by the final `RAGResponse` event.

    Yields dicts of shape:
      - `{"type": "delta", "text": "..."}`
      - `{"type": "complete", "response": RAGResponse(...)}`
    """
    search_result, retrieval_mode = _retrieve_for_rag(
        conn,
        catalog,
        question,
        user_id,
        embedder=embedder,
        allow_spoilers=allow_spoilers,
        override_book_ids=override_book_ids,
        limit=limit,
        fallback_on_llm_error=fallback_on_llm_error,
    )

    if not search_result.hits:
        short = _build_short_circuit_response(question, search_result, retrieval_mode)
        yield {"type": "delta", "text": short.answer}
        yield {"type": "complete", "response": short}
        return

    citations = _build_citations(search_result.hits)
    system_prompt, user_prompt = build_rag_prompts(
        question,
        search_result.hits,
        used_spoiler_override=search_result.used_spoiler_override,
        conversation_history=conversation_history,
    )

    chunks: list[str] = []
    try:
        stream_fn = getattr(llm_client, "generate_stream", None)
        if callable(stream_fn):
            for delta in stream_fn(system_prompt, user_prompt, temperature=temperature):
                text = str(delta)
                if text:
                    chunks.append(text)
                    yield {"type": "delta", "text": text}
        else:
            full = llm_client.generate(
                system_prompt,
                user_prompt,
                temperature=temperature,
            )
            if full:
                chunks.append(full)
                yield {"type": "delta", "text": full}
    except LLMServiceError as exc:
        if not fallback_on_llm_error:
            raise
        fallback_text = _build_degraded_fallback_text(exc, search_result.hits)
        if not chunks:
            yield {"type": "delta", "text": fallback_text}
            final_text = fallback_text
        else:
            suffix = f"\n\n[Stream interrupted — {exc}]"
            yield {"type": "delta", "text": suffix}
            final_text = "".join(chunks) + suffix

        degraded_resp = RAGResponse(
            question=question,
            answer=final_text,
            citations=citations,
            spoiler_warning=search_result.spoiler_warning,
            used_spoiler_override=search_result.used_spoiler_override,
            overridden_book_ids=search_result.overridden_book_ids,
            retrieved_hits=search_result.hits,
            retrieval_mode=retrieval_mode,
            llm_called=False,
            degraded_error=str(exc),
        )
        yield {"type": "complete", "response": degraded_resp}
        return

    completed = RAGResponse(
        question=question,
        answer="".join(chunks).strip(),
        citations=citations,
        spoiler_warning=search_result.spoiler_warning,
        used_spoiler_override=search_result.used_spoiler_override,
        overridden_book_ids=search_result.overridden_book_ids,
        retrieved_hits=search_result.hits,
        retrieval_mode=retrieval_mode,
        llm_called=True,
    )
    yield {"type": "complete", "response": completed}
