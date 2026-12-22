"""Spoiler-Safe RAG (Retrieval-Augmented Generation) orchestrator.

Defense-in-Depth Flow:
1. Retrieve ONLY from the reader's unlocked books (or explicit one-time override).
2. Short-circuit if zero lore passages match—never call the LLM without grounded
   context, eliminating pretraining spoiler leaks on locked topics like Pantala
   or Darkstalker.
3. Build a strict groundedness system prompt forbidding outside knowledge and
   requiring inline citations (`[Book Title, Chapter]`).
4. Return a structured `RAGResponse` with answer text, structured citations, and
   any metadata-only `SpoilerWarning` for opt-in reveal.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable

from wof_assistant.catalog import BookCatalog
from wof_assistant.hybrid_search import hybrid_search_lore
from wof_assistant.models import (
    Citation,
    LLMServiceError,
    LoreHit,
    RAGResponse,
    SearchResult,
)
from wof_assistant.providers import EmbeddingProvider, LLMClient
from wof_assistant.search import search_lore


def build_rag_prompts(
    question: str,
    hits: tuple[LoreHit, ...],
    *,
    used_spoiler_override: bool = False,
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

    user_prompt = (
        "LORE CONTEXT:\n"
        + "\n\n".join(context_blocks)
        + f"\n\nREADER QUESTION:\n{question}\n\n"
        "Provide a clear, accurate, concise answer grounded strictly in the LORE CONTEXT above."
    )
    return system_prompt, user_prompt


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
    limit: int = 5,
    temperature: float = 0.2,
    fallback_on_llm_error: bool = True,
) -> RAGResponse:
    """Answer a Wings of Fire question using Spoiler-Safe RAG.

    Uses Hybrid Search (BM25 + Vector RRF) when `embedder` is provided, or
    falls back cleanly to Keyword BM25 search when `embedder` is None (or if
    the embedding API experiences a transient outage).
    """
    if embedder is not None:
        try:
            search_result: SearchResult = hybrid_search_lore(
                conn,
                catalog,
                question,
                user_id,
                embedder,
                allow_spoilers=allow_spoilers,
                override_book_ids=override_book_ids,
                limit=limit,
            )
            retrieval_mode = "hybrid"
        except LLMServiceError:
            if not fallback_on_llm_error:
                raise
            search_result = search_lore(
                conn,
                catalog,
                question,
                user_id,
                allow_spoilers=allow_spoilers,
                override_book_ids=override_book_ids,
                limit=limit,
            )
            retrieval_mode = "keyword_fallback"
    else:
        search_result = search_lore(
            conn,
            catalog,
            question,
            user_id,
            allow_spoilers=allow_spoilers,
            override_book_ids=override_book_ids,
            limit=limit,
        )
        retrieval_mode = "keyword"

    # Short-circuit: NEVER call the LLM when zero grounded passages exist.
    # This prevents the LLM from leaking pretraining spoilers on locked topics.
    if not search_result.hits:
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

    citations = tuple(
        Citation(
            entry_id=hit.entry.id,
            book_id=hit.entry.book_id,
            book_title=hit.book.title,
            chapter=hit.entry.chapter,
            title=hit.entry.title,
            is_spoiler=hit.is_spoiler,
        )
        for hit in search_result.hits
    )

    system_prompt, user_prompt = build_rag_prompts(
        question,
        search_result.hits,
        used_spoiler_override=search_result.used_spoiler_override,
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
        passages = "\n\n".join(
            f"- [{hit.book.title}, {hit.entry.chapter}] {hit.entry.title}: {hit.entry.content}"
            for hit in search_result.hits
        )
        fallback_answer = (
            f"[Notice: {exc}]\n"
            "Showing the matching spoiler-safe lore passages directly while the AI model recovers:\n\n"
            f"{passages}"
        )
        return RAGResponse(
            question=question,
            answer=fallback_answer,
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
