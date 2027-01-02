"""Interactive CLI for Phase 1 (Deterministic Search) and Phase 2 (Hybrid RAG).

Run from the project root:
    .\\.venv\\Scripts\\python.exe -m wof_assistant.cli

Commands inside the CLI:
    /switch   Change active reader profile (or create/delete custom profiles)
    /new      Create a custom saved reader profile (preset + individual book toggles)
    /edit     Edit the active profile's unlocked books or spoiler mode
    /delete   Delete a custom reader profile (preset profiles are protected)
    /profile  View which books are unlocked vs locked for the active profile
    /mode     Toggle between AI RAG mode and raw retrieval inspection mode
    /clear    Clear in-session multi-turn conversation history for the active profile
    /help     View Spoiler Shield guide, project credit, and fan-project copyright notice
    /quit     Exit
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Sequence

from wof_assistant import __version__
from wof_assistant.catalog import BookCatalog
from wof_assistant.config import load_settings
from wof_assistant.db import get_connection
from wof_assistant.hybrid_search import hybrid_search_lore
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import (
    ChatMessage,
    Citation,
    ConfigurationError,
    LLMServiceError,
    RAGResponse,
    SearchResult,
    SeriesGroup,
    SpoilerMode,
    UserProfile,
)
from wof_assistant.providers import (
    EmbeddingProvider,
    LLMClient,
    LocalHashEmbeddingProvider,
    create_embedding_provider,
    create_llm_client,
)
from wof_assistant.rag import (
    ask_lore_assistant,
    filter_safe_conversation_history,
    resolve_conversational_query,
)
from wof_assistant.repository import (
    create_user,
    delete_user,
    get_user,
    list_users,
    update_user_progress,
)
from wof_assistant.search import search_lore
from wof_assistant.vectors import sync_embeddings

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _default_demo_specs(
    catalog: BookCatalog,
) -> list[tuple[str, str, str, frozenset[str], SpoilerMode]]:
    return [
        (
            "reader_book1",
            "Book 1 Reader",
            "Finished Book 1 only; warns before spoiling later books",
            catalog.preset_book_ids("book_1"),
            SpoilerMode.WARN_AND_CONFIRM,
        ),
        (
            "reader_gn_arc1",
            "Graphic Novels 1-5",
            "Read Graphic Novels 1-5 (unlocks full Arc 1 lore)",
            catalog.preset_book_ids("graphic_novels_arc1"),
            SpoilerMode.WARN_AND_CONFIRM,
        ),
        (
            "reader_arc1_strict",
            "Arc 1 Reader (Strict)",
            "Books 1-5 only; hard shield with spoiler offers disabled",
            catalog.preset_book_ids("arc_1"),
            SpoilerMode.STRICT,
        ),
        (
            "reader_arc2_darkstalker",
            "Arcs 1-2 + Darkstalker",
            "Books 1-10 plus Legends: Darkstalker; Pantala & Arc 4 locked",
            catalog.preset_book_ids("arc_1_2") | {"legends_darkstalker"},
            SpoilerMode.WARN_AND_CONFIRM,
        ),
        (
            "reader_main_arcs_only",
            "Main Arcs 1-4 Only",
            "Books 1-16 unlocked; Legends, Winglets & Guide still locked",
            catalog.preset_book_ids("main_arcs_all"),
            SpoilerMode.WARN_AND_CONFIRM,
        ),
        (
            "reader_all",
            "All Books Reader",
            "Complete catalog unlocked (Books 1-16, Legends, Winglets, Guide & GNs)",
            catalog.preset_book_ids("all_books"),
            SpoilerMode.WARN_AND_CONFIRM,
        ),
    ]


def ensure_demo_users(conn: sqlite3.Connection, catalog: BookCatalog) -> list[UserProfile]:
    """Ensure all built-in preset profiles exist with protected status and clean descriptions."""
    existing_by_id = {u.id: u for u in list_users(conn)}
    specs = _default_demo_specs(catalog)

    for user_id, display_name, description, book_ids, mode in specs:
        if user_id not in existing_by_id:
            create_user(
                conn,
                catalog,
                user_id=user_id,
                display_name=display_name,
                unlocked_book_ids=book_ids,
                spoiler_mode=mode,
                is_preset=True,
                description=description,
            )
        else:
            # Self-heal preset metadata, spoiler mode, and canonical book sets on startup
            # so built-in preset profiles always match their advertised reading horizon.
            with conn:
                conn.execute(
                    """
                    UPDATE users
                    SET is_preset = 1,
                        display_name = ?,
                        description = ?,
                        spoiler_mode = ?
                    WHERE id = ?
                    """,
                    (display_name, description, mode.value, user_id),
                )
                conn.execute("DELETE FROM user_unlocked_books WHERE user_id = ?", (user_id,))
                conn.executemany(
                    "INSERT INTO user_unlocked_books (user_id, book_id) VALUES (?, ?)",
                    [(user_id, book_id) for book_id in sorted(book_ids)],
                )

    return list_users(conn)


def _cli_retrieve_lore(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    query: str,
    user_id: str,
    embedder: EmbeddingProvider,
    *,
    override_book_ids: Iterable[str] | None = None,
) -> tuple[SearchResult, str | None]:
    """Run hybrid retrieval in CLI inspect mode with automatic offline FTS5 fallback."""
    try:
        result = hybrid_search_lore(
            conn,
            catalog,
            query,
            user_id,
            embedder,
            override_book_ids=override_book_ids,
        )
        return result, None
    except LLMServiceError as exc:
        fallback = search_lore(
            conn,
            catalog,
            query,
            user_id,
            override_book_ids=override_book_ids,
        )
        notice = (
            f"[Notice: {exc}]\n"
            "Falling back to 100% local SQLite FTS5 keyword search while offline:"
        )
        return fallback, notice


def format_search_result(result: SearchResult, *, notice: str | None = None) -> str:
    """Format raw retrieval hits cleanly for inspection/debugging."""
    lines: list[str] = []
    if notice:
        lines.append(notice)
    if result.used_spoiler_override:
        lines.append("=== [SPOILER OVERRIDE ACTIVE FOR THIS QUERY ONLY] ===")

    if not result.hits:
        lines.append("No lore matched within your currently unlocked books.")
    else:
        for idx, hit in enumerate(result.hits, start=1):
            tag = " [SPOILER]" if hit.is_spoiler else ""
            lines.append(
                f"{idx}. {hit.entry.title}{tag} (score={hit.score:.4f})\n"
                f"   Source: {hit.book.title} ({hit.entry.chapter})\n"
                f"   {hit.entry.content}"
            )

    if result.spoiler_warning is not None:
        book_titles = ", ".join(b.title for b in result.spoiler_warning.locked_books)
        lines.append(
            f"\n[SPOILER SHIELD] Additional lore ({result.spoiler_warning.locked_hit_count} "
            f"entry/entries) exists in locked book(s): {book_titles}"
        )

    return "\n".join(lines)


def format_rag_response(response: RAGResponse) -> str:
    """Format a grounded RAG answer with citations and Spoiler Shield notices."""
    lines: list[str] = []
    if response.used_spoiler_override:
        lines.append("=== [CONTAINS SPOILERS — ONE-TIME REVEAL FOR THIS QUESTION] ===")

    lines.append(response.answer)

    if response.citations:
        lines.append("\nSources:")
        for c in response.citations:
            badge = " [SPOILER]" if c.is_spoiler else ""
            lines.append(f"  - {c.book_title} ({c.chapter}): {c.title}{badge}")

    if response.spoiler_warning is not None:
        book_titles = ", ".join(b.title for b in response.spoiler_warning.locked_books)
        lines.append(
            f"\n[SPOILER SHIELD] Additional lore ({response.spoiler_warning.locked_hit_count} "
            f"entry/entries) exists in locked book(s): {book_titles}"
        )

    return "\n".join(lines)


def _resolve_profile_description(profile: UserProfile, catalog: BookCatalog) -> str:
    """Return a profile's saved description or an automatic concise book summary."""
    if profile.description.strip():
        return profile.description.strip()
    return catalog.summarize_unlocked_books(profile.unlocked_book_ids)


def _format_book_count(count: int) -> str:
    noun = "book " if count == 1 else "books"
    return f"{count:>2} {noun}"


def format_profile_table(users: list[UserProfile], catalog: BookCatalog) -> str:
    """Render an aligned table of reader profiles with name, book count, and description."""
    if not users:
        return "  (no saved profiles)"
    name_width = max(len(u.display_name) for u in users)
    lines: list[str] = []
    for idx, user in enumerate(users, start=1):
        kind = "preset" if user.is_preset else "custom"
        books_label = _format_book_count(len(user.unlocked_book_ids))
        desc = _resolve_profile_description(user, catalog)
        lines.append(
            f"  {idx:>2}. [{kind}] {user.display_name:<{name_width}}  |  {books_label}  |  {desc}"
        )
    return "\n".join(lines)


def format_cli_help() -> str:
    """Return the CLI Help guide and Unofficial Fan-Project Copyright Disclosure."""
    return (
        f"=== Wings of Fire Lore Assistant (v{__version__}) — Help & Fan Disclosure ===\n"
        "Commands:\n"
        "  /switch   Switch active reader profile (or create/delete custom profiles)\n"
        "  /new      Create a custom saved reader profile (preset + book/group toggles)\n"
        "  /edit     Edit the active custom profile's unlocked books or spoiler mode\n"
        "  /delete   Delete a custom reader profile (built-in presets are protected)\n"
        "  /profile  Inspect unlocked vs. locked books (including GN <-> Prose pairing)\n"
        "  /mode     Toggle between AI RAG mode and offline retrieval inspection mode\n"
        "  /clear    Clear in-session multi-turn conversation history for active profile\n"
        "  /help     Show this help guide and fan-project copyright disclosure\n"
        "  /quit     Exit the assistant\n\n"
        "Project Attribution & Copyright Notice (LICENSE / NOTICE.md):\n"
        "  - Designed and developed by Dakota Ryley Cook as an independent, non-commercial\n"
        "    Computer Science & AI Engineering educational project (MIT License covers\n"
        "    original software code only).\n"
        "  - Unofficial fan tool: NOT affiliated with, endorsed, or approved by\n"
        "    Tui T. Sutherland, Scholastic Inc., or any official rights holders.\n"
        "  - Wings of Fire (R), book titles, characters, and dragon tribes are trademarks\n"
        "    and copyrights of Tui T. Sutherland & Scholastic Inc. Zero verbatim book\n"
        "    prose or Graphic Novel artwork is hosted or redistributed."
    )


def format_profile_summary(profile: UserProfile, catalog: BookCatalog) -> str:
    """Format a readable breakdown of unlocked vs locked books for a profile."""
    effective = catalog.resolve_effective_unlocked_ids(profile.unlocked_book_ids)
    desc = _resolve_profile_description(profile, catalog)
    kind = "preset (protected)" if profile.is_preset else "custom"
    lines = [
        f"Profile: {profile.display_name} [{kind}] (id={profile.id})",
        f"Description: {desc}",
        f"Spoiler Mode: {profile.spoiler_mode.value}",
        f"Saved Books: {len(profile.unlocked_book_ids)} "
        f"(effective unlocked scope: {len(effective)}/{len(catalog.all_books)} including GN <-> Prose mapping)",
    ]
    for group in SeriesGroup:
        books = catalog.by_group(group)
        if not books:
            continue
        lines.append(f"\n  [{group.value}]")
        for b in books:
            mark = "x" if b.id in effective else " "
            lines.append(f"    [{mark}] {b.id:<24} {b.title}")
    return "\n".join(lines)


def _safe_cli_history(
    catalog: BookCatalog,
    active_user: UserProfile,
    history_by_user: dict[str, list[ChatMessage]],
    *,
    override_book_ids: Iterable[str] | None = None,
) -> list[tuple[str, str]]:
    base_unlocked = catalog.resolve_effective_unlocked_ids(active_user.unlocked_book_ids)
    allowed_now = (
        base_unlocked | catalog.resolve_effective_unlocked_ids(override_book_ids)
        if override_book_ids
        else base_unlocked
    )
    return filter_safe_conversation_history(
        history_by_user.get(active_user.id, ()),
        allowed_now,
    )


def _record_cli_exchange(
    history_by_user: dict[str, list[ChatMessage]],
    user_id: str,
    question: str,
    answer: str,
    *,
    citations: Sequence[Citation] = (),
    used_spoiler_override: bool = False,
    overridden_book_ids: Sequence[str] = (),
) -> None:
    bucket = history_by_user.setdefault(user_id, [])
    seq = len(bucket) + 1
    bucket.append(
        ChatMessage(
            id=f"cli_u_{seq}",
            conversation_id=f"cli_{user_id}",
            role="user",
            content=question,
        )
    )
    bucket.append(
        ChatMessage(
            id=f"cli_a_{seq}",
            conversation_id=f"cli_{user_id}",
            role="assistant",
            content=answer,
            citations=tuple(citations),
            used_spoiler_override=used_spoiler_override,
            overridden_book_ids=tuple(overridden_book_ids),
        )
    )


def main() -> None:
    settings = load_settings()
    conn = get_connection(settings.db_path)
    try:
        catalog, book_count, lore_count = bootstrap_database(conn)
        ensure_demo_users(conn, catalog)

        llm_client: LLMClient | None = None
        embedder: EmbeddingProvider
        mode = "rag"
        history_by_user: dict[str, list[ChatMessage]] = {}

        try:
            llm_client = create_llm_client(settings)
            embedder = create_embedding_provider(settings)
            embedded, skipped = sync_embeddings(conn, embedder)
            print(
                f"Wings of Fire Lore Assistant (v{__version__} — Hybrid RAG)\n"
                f"LLM: {llm_client.model_name} | Embedder: {embedder.model_name}\n"
                f"Loaded {book_count} books, {lore_count} lore entries "
                f"(embeddings synced: {embedded} new, {skipped} cached)\n"
            )
        except (ConfigurationError, LLMServiceError) as exc:
            mode = "inspect"
            embedder = LocalHashEmbeddingProvider()
            sync_embeddings(conn, embedder)
            print(
                f"Wings of Fire Lore Assistant (v{__version__} — Retrieval Inspection Mode)\n"
                f"Note: {exc}\n"
                f"Running local hybrid retrieval with {embedder.model_name} "
                f"({book_count} books, {lore_count} lore entries).\n"
            )

        active_user = _pick_or_create_user(conn, catalog)
        while True:
            try:
                active_user = get_user(conn, active_user.id)
            except KeyError:
                history_by_user.pop(active_user.id, None)
                print(
                    "\nNotice: Your active custom profile was deleted externally; "
                    "please choose a profile to continue."
                )
                active_user = _pick_or_create_user(conn, catalog)

            existing_ids = {u.id for u in list_users(conn)}
            for stale_uid in [uid for uid in history_by_user if uid not in existing_ids]:
                del history_by_user[stale_uid]

            desc = _resolve_profile_description(active_user, catalog)
            count = len(active_user.unlocked_book_ids)
            noun = "book" if count == 1 else "books"
            print(
                f"\nActive Profile: {active_user.display_name} ({count} {noun} — {desc})\n"
                f"Spoiler Mode: {active_user.spoiler_mode.value} | Mode: {mode}"
            )
            query = input(
                "Ask a lore question (or '/switch', '/new', '/edit', '/delete', '/profile', '/mode', '/clear', '/help', '/quit'): "
            ).strip()
            if not query:
                continue
            lower = query.lower()
            if lower in {"/quit", "/exit", "quit", "exit"}:
                break
            if lower == "/switch":
                active_user = _pick_or_create_user(conn, catalog)
                continue
            if lower == "/new":
                active_user = _create_custom_profile_wizard(conn, catalog)
                continue
            if lower == "/edit":
                active_user = _edit_profile_wizard(conn, catalog, active_user)
                continue
            if lower == "/delete":
                active_user = _delete_profile_wizard(conn, catalog, active_user)
                continue
            if lower == "/profile":
                print("\n" + format_profile_summary(active_user, catalog))
                continue
            if lower == "/clear":
                history_by_user.pop(active_user.id, None)
                print("Cleared session conversation history for this profile.")
                continue
            if lower in {"/help", "help"}:
                print("\n" + format_cli_help())
                continue
            if lower == "/mode":
                if llm_client is None:
                    print("AI RAG mode requires a configured provider in `.env`.")
                else:
                    mode = "inspect" if mode == "rag" else "rag"
                    print(f"Switched to {mode!r} mode.")
                continue

            if mode == "rag" and llm_client is not None:
                safe_hist = _safe_cli_history(catalog, active_user, history_by_user)
                response = ask_lore_assistant(
                    conn,
                    catalog,
                    query,
                    active_user.id,
                    llm_client=llm_client,
                    embedder=embedder,
                    conversation_history=safe_hist,
                )
                _record_cli_exchange(
                    history_by_user,
                    active_user.id,
                    query,
                    response.answer,
                    citations=response.citations,
                )
                print("\n" + format_rag_response(response))
                if response.spoiler_warning is not None:
                    answer = input(
                        "\nType uppercase 'Y' to reveal spoilers from those locked book(s) for THIS question only [n]: "
                    ).strip()
                    if answer == "Y":
                        locked_ids = [b.id for b in response.spoiler_warning.locked_books]
                        reveal_hist = _safe_cli_history(
                            catalog,
                            active_user,
                            history_by_user,
                            override_book_ids=locked_ids,
                        )
                        revealed = ask_lore_assistant(
                            conn,
                            catalog,
                            query,
                            active_user.id,
                            llm_client=llm_client,
                            embedder=embedder,
                            override_book_ids=locked_ids,
                            conversation_history=reveal_hist,
                        )
                        _record_cli_exchange(
                            history_by_user,
                            active_user.id,
                            query,
                            revealed.answer,
                            citations=revealed.citations,
                            used_spoiler_override=True,
                            overridden_book_ids=revealed.overridden_book_ids,
                        )
                        print("\n" + format_rag_response(revealed))
                    elif answer.lower() in {"y", "yes"}:
                        print("Spoiler reveal cancelled (uppercase 'Y' is required to confirm).")
            else:
                safe_hist = _safe_cli_history(catalog, active_user, history_by_user)
                resolved_q, clarify = resolve_conversational_query(
                    conn,
                    query,
                    safe_hist,
                    catalog=catalog,
                )
                if clarify is not None:
                    print("\n" + clarify)
                    _record_cli_exchange(history_by_user, active_user.id, query, clarify)
                    continue

                result, offline_notice = _cli_retrieve_lore(
                    conn,
                    catalog,
                    resolved_q,
                    active_user.id,
                    embedder,
                )
                inspect_cites = tuple(
                    Citation(
                        entry_id=h.entry.id,
                        book_id=h.entry.book_id,
                        book_title=h.book.title,
                        chapter=h.entry.chapter,
                        title=h.entry.title,
                        is_spoiler=h.is_spoiler,
                    )
                    for h in result.hits
                )
                inspect_summary = (
                    " ".join(f"{h.entry.title}: {h.entry.content}" for h in result.hits)
                    if result.hits
                    else "I couldn't find spoiler-free lore about that within your currently unlocked books."
                )
                _record_cli_exchange(
                    history_by_user,
                    active_user.id,
                    query,
                    inspect_summary,
                    citations=inspect_cites,
                )
                print("\n" + format_search_result(result, notice=offline_notice))
                if result.spoiler_warning is not None:
                    answer = input(
                        "\nType uppercase 'Y' to reveal spoilers from those locked book(s) for THIS question only [n]: "
                    ).strip()
                    if answer == "Y":
                        locked_ids = [b.id for b in result.spoiler_warning.locked_books]
                        revealed_hits, reveal_notice = _cli_retrieve_lore(
                            conn,
                            catalog,
                            resolved_q,
                            active_user.id,
                            embedder,
                            override_book_ids=locked_ids,
                        )
                        rev_cites = tuple(
                            Citation(
                                entry_id=h.entry.id,
                                book_id=h.entry.book_id,
                                book_title=h.book.title,
                                chapter=h.entry.chapter,
                                title=h.entry.title,
                                is_spoiler=h.is_spoiler,
                            )
                            for h in revealed_hits.hits
                        )
                        _record_cli_exchange(
                            history_by_user,
                            active_user.id,
                            query,
                            " ".join(h.entry.content for h in revealed_hits.hits),
                            citations=rev_cites,
                            used_spoiler_override=True,
                            overridden_book_ids=revealed_hits.overridden_book_ids,
                        )
                        print(
                            "\n"
                            + format_search_result(
                                revealed_hits,
                                notice=reveal_notice,
                            )
                        )
                    elif answer.lower() in {"y", "yes"}:
                        print("Spoiler reveal cancelled (uppercase 'Y' is required to confirm).")
    except (KeyboardInterrupt, EOFError):
        print("\nExiting Wings of Fire Lore Assistant. Goodbye!")
    finally:
        conn.close()


def _pick_or_create_user(conn: sqlite3.Connection, catalog: BookCatalog) -> UserProfile:
    while True:
        users = list_users(conn)
        has_custom = any(not u.is_preset for u in users)

        print("Choose a reader profile:")
        print(format_profile_table(users, catalog))
        print("   N. Create a new custom profile")
        if has_custom:
            print("   D. Delete a custom profile")

        prompt = "Enter number, 'N', or 'D' [1]: " if has_custom else "Enter number or 'N' [1]: "
        raw = input(prompt).strip() or "1"
        cmd = raw.lower()
        if cmd == "n":
            return _create_custom_profile_wizard(conn, catalog)
        if cmd == "d":
            _delete_profile_prompt(conn, users)
            continue
        if raw.isdigit() and 1 <= int(raw) <= len(users):
            return users[int(raw) - 1]
        print("Invalid selection, try again.")


def _delete_profile_wizard(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    active_user: UserProfile,
) -> UserProfile:
    users = list_users(conn)
    deleted_id = _delete_profile_prompt(conn, users, default_user=active_user)
    if deleted_id is None or deleted_id != active_user.id:
        return active_user
    print("Active custom profile was deleted—please select a profile to continue.")
    return _pick_or_create_user(conn, catalog)


def _delete_profile_prompt(
    conn: sqlite3.Connection,
    users: list[UserProfile],
    *,
    default_user: UserProfile | None = None,
) -> str | None:
    custom_users = [u for u in users if not u.is_preset]
    if not custom_users:
        print(
            "Preset profiles are protected and cannot be deleted. "
            "No custom profiles exist yet (create one with '/new')."
        )
        return None

    print("\n--- Delete Custom Reader Profile (Preset Profiles Are Protected) ---")
    default_idx: int | None = None
    for i, user in enumerate(custom_users, start=1):
        marker = " (active)" if default_user and user.id == default_user.id else ""
        if marker:
            default_idx = i
        print(f"  {i}. {user.display_name}{marker}")

    prompt_hint = f" [{default_idx}]" if default_idx is not None else ""
    raw = input(
        f"Enter custom profile number to delete (or press Enter to cancel){prompt_hint}: "
    ).strip()
    if not raw:
        if default_idx is None:
            print("Deletion cancelled.")
            return None
        target = custom_users[default_idx - 1]
    elif raw.isdigit() and 1 <= int(raw) <= len(custom_users):
        target = custom_users[int(raw) - 1]
    else:
        print("Deletion cancelled.")
        return None

    # Require explicit uppercase 'Y' so an accidental lowercase keystroke cannot delete data.
    confirm = input(
        f"Type uppercase 'Y' to permanently delete '{target.display_name}' [n]: "
    ).strip()
    if confirm != "Y":
        print("Deletion cancelled (profile kept).")
        return None

    delete_user(conn, target.id)
    print(f"Deleted custom profile '{target.display_name}'.")
    return target.id


def _create_custom_profile_wizard(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
) -> UserProfile:
    print("\n--- Create Custom Reader Profile ---")
    display_name = ""
    while not display_name:
        display_name = (
            input("Profile display name (e.g. 'My Main Arcs Profile'): ")
            .replace("\x00", "")
            .strip()[:80]
        )

    raw_slug = _SLUG_RE.sub("_", display_name.lower()).strip("_") or "custom"
    slug = raw_slug[:48].rstrip("_") or "custom"
    existing_ids = {u.id for u in list_users(conn)}
    user_id = f"custom_{slug}"
    suffix = 2
    while user_id in existing_ids:
        user_id = f"custom_{slug}_{suffix}"
        suffix += 1

    selected_books = set(_pick_preset_books(catalog))
    selected_books = _interactive_book_toggles(catalog, selected_books)
    spoiler_mode = _pick_spoiler_mode(default=SpoilerMode.WARN_AND_CONFIRM)

    auto_desc = catalog.summarize_unlocked_books(selected_books)
    raw_desc = input(
        f"\nBrief description (press Enter for '{auto_desc}'): "
    ).strip()
    description = raw_desc or auto_desc

    profile = create_user(
        conn,
        catalog,
        user_id=user_id,
        display_name=display_name,
        unlocked_book_ids=selected_books,
        spoiler_mode=spoiler_mode,
        description=description,
    )
    print(
        f"\nSaved custom profile '{profile.display_name}' "
        f"({len(profile.unlocked_book_ids)} books — {profile.description})."
    )
    return profile


def _edit_profile_wizard(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    profile: UserProfile,
) -> UserProfile:
    if profile.is_preset:
        print(
            f"\nPreset profile '{profile.display_name}' is built-in and cannot be modified. "
            "Use '/new' to create a custom reader profile instead."
        )
        return profile

    print(f"\n--- Edit Profile: {profile.display_name} ---")
    replace = input("Reset from a preset first? [y/N]: ").strip().lower()
    if replace in {"y", "yes"}:
        selected_books = set(_pick_preset_books(catalog))
    else:
        selected_books = set(profile.unlocked_book_ids)

    selected_books = _interactive_book_toggles(catalog, selected_books)
    spoiler_mode = _pick_spoiler_mode(default=profile.spoiler_mode)

    old_auto = catalog.summarize_unlocked_books(profile.unlocked_book_ids)
    new_auto = catalog.summarize_unlocked_books(selected_books)
    saved_desc = profile.description.strip()
    if not saved_desc or (
        selected_books != set(profile.unlocked_book_ids) and saved_desc == old_auto
    ):
        suggested_desc = new_auto
    else:
        suggested_desc = saved_desc

    raw_desc = input(
        f"\nBrief description (press Enter to keep '{suggested_desc}', or type 'auto' to regenerate): "
    ).strip()
    if raw_desc.lower() == "auto":
        new_description = new_auto
    elif raw_desc:
        new_description = raw_desc
    else:
        new_description = suggested_desc

    updated = update_user_progress(
        conn,
        catalog,
        profile.id,
        unlocked_book_ids=selected_books,
        spoiler_mode=spoiler_mode,
        description=new_description,
    )
    print(
        f"\nUpdated profile '{updated.display_name}' "
        f"({len(updated.unlocked_book_ids)} books — {updated.description})."
    )
    return get_user(conn, updated.id)


def _pick_preset_books(catalog: BookCatalog) -> frozenset[str]:
    presets = catalog.list_presets()
    print("\nChoose a starting preset:")
    for i, (_, label) in enumerate(presets, start=1):
        print(f"  {i}. {label}")
    while True:
        raw = input("Preset number [6 - Main Arcs 1-4 Only]: ").strip() or "6"
        if raw.isdigit() and 1 <= int(raw) <= len(presets):
            key = presets[int(raw) - 1][0]
            return catalog.preset_book_ids(key)
        print("Invalid preset number, try again.")


def _interactive_book_toggles(
    catalog: BookCatalog,
    selected: set[str],
) -> set[str]:
    print(
        "\nCustomize individual books or groups (optional):\n"
        "  - Type '+<book_id>' or '+<group>' to add (e.g. '+legends_darkstalker', '+winglets', '+guide')\n"
        "  - Type '-<book_id>' or '-<group>' to remove (e.g. '-main_16', '-legends')\n"
        "  - Type 'list' to view all book IDs and current [x]/[ ] status\n"
        "  - Press Enter or type 'done' when finished"
    )
    group_map = {g.value: g for g in SeriesGroup}

    while True:
        cmd = input(f"Customize ({len(selected)} selected) [done]: ").strip()
        if not cmd or cmd.lower() == "done":
            return selected
        if cmd.lower() == "list":
            for group in SeriesGroup:
                books = catalog.by_group(group)
                if not books:
                    continue
                print(f"  [{group.value}]")
                for b in books:
                    mark = "x" if b.id in selected else " "
                    print(f"    [{mark}] {b.id:<24} {b.title}")
            continue

        if cmd[0] not in {"+", "-"} or len(cmd) < 2:
            print("Use '+<id>', '-<id>', 'list', or 'done'.")
            continue

        op = cmd[0]
        target = cmd[1:].strip()

        if target in group_map:
            group_ids = {b.id for b in catalog.by_group(group_map[target])}
            if op == "+":
                selected.update(group_ids)
                print(f"Added {len(group_ids)} book(s) from group '{target}'.")
            else:
                selected.difference_update(group_ids)
                print(f"Removed {len(group_ids)} book(s) from group '{target}'.")
        elif target in catalog:
            if op == "+":
                selected.add(target)
                print(f"Added: {catalog.get(target).title}")
            else:
                selected.discard(target)
                print(f"Removed: {catalog.get(target).title}")
        else:
            print(f"Unknown book ID or group {target!r}. Type 'list' to see valid IDs.")


def _pick_spoiler_mode(default: SpoilerMode) -> SpoilerMode:
    default_num = "1" if default is SpoilerMode.WARN_AND_CONFIRM else "2"
    print(
        "\nSpoiler Shield mode:\n"
        "  1. warn_and_confirm (warns which locked books have info, allows one-time reveal)\n"
        "  2. strict (hard shield, hides locked-book notices and disables overrides)"
    )
    while True:
        raw = input(f"Mode [{default_num}]: ").strip() or default_num
        if raw == "1":
            return SpoilerMode.WARN_AND_CONFIRM
        if raw == "2":
            return SpoilerMode.STRICT
        print("Enter 1 or 2.")


if __name__ == "__main__":
    main()
