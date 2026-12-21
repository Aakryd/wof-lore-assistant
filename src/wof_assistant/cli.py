"""Interactive Phase 1 CLI to test the deterministic Spoiler Shield & Opt-In Reveal.

Run from the project root:
    .\\.venv\\Scripts\\python.exe -m wof_assistant.cli
"""

from __future__ import annotations

import sqlite3

from wof_assistant.catalog import BookCatalog
from wof_assistant.config import load_settings
from wof_assistant.db import get_connection
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import SearchResult, SpoilerMode, UserProfile
from wof_assistant.repository import create_user, list_users
from wof_assistant.search import search_lore


def ensure_demo_users(conn: sqlite3.Connection, catalog: BookCatalog) -> list[UserProfile]:
    """Seed helpful demo reader profiles if the database has no users yet."""
    existing = list_users(conn)
    if existing:
        return existing

    create_user(
        conn,
        catalog,
        user_id="reader_book1",
        display_name="Book 1 Reader (Warn & Confirm)",
        unlocked_book_ids=["main_01"],
        spoiler_mode=SpoilerMode.WARN_AND_CONFIRM,
    )
    create_user(
        conn,
        catalog,
        user_id="reader_gn_arc1",
        display_name="Graphic Novels 1-5 Reader (Warn & Confirm)",
        unlocked_book_ids=["gn_01", "gn_02", "gn_03", "gn_04", "gn_05"],
        spoiler_mode=SpoilerMode.WARN_AND_CONFIRM,
    )
    create_user(
        conn,
        catalog,
        user_id="reader_arc1_strict",
        display_name="Arc 1 Reader (STRICT - No Spoiler Offers)",
        unlocked_book_ids=catalog.up_to_main_book(5),
        spoiler_mode=SpoilerMode.STRICT,
    )
    create_user(
        conn,
        catalog,
        user_id="reader_arc2_darkstalker",
        display_name="Arc 1-2 + Darkstalker Reader",
        unlocked_book_ids=catalog.up_to_main_book(10) | {"legends_darkstalker"},
        spoiler_mode=SpoilerMode.WARN_AND_CONFIRM,
    )
    create_user(
        conn,
        catalog,
        user_id="reader_all",
        display_name="All Books Reader (Up to Book 16)",
        unlocked_book_ids=[b.id for b in catalog.all_books],
        spoiler_mode=SpoilerMode.WARN_AND_CONFIRM,
    )
    return list_users(conn)


def format_search_result(result: SearchResult) -> str:
    """Format a SearchResult cleanly for terminal display."""
    lines: list[str] = []
    if result.used_spoiler_override:
        lines.append("=== [SPOILER OVERRIDE ACTIVE FOR THIS QUERY ONLY] ===")

    if not result.hits:
        lines.append("No lore matched within your currently unlocked books.")
    else:
        for idx, hit in enumerate(result.hits, start=1):
            tag = " [SPOILER]" if hit.is_spoiler else ""
            lines.append(
                f"{idx}. {hit.entry.title}{tag}\n"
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


def main() -> None:
    settings = load_settings()
    conn = get_connection(settings.db_path)
    try:
        catalog, book_count, lore_count = bootstrap_database(conn)
        users = ensure_demo_users(conn, catalog)
        print(
            f"Wings of Fire Lore Assistant (Phase 1 — Deterministic Spoiler Engine)\n"
            f"Loaded {book_count} catalog books and {lore_count} lore entries into {settings.db_path}\n"
        )

        active_user = _pick_user(users)
        while True:
            print(f"\nActive Profile: {active_user.display_name} [{active_user.spoiler_mode.value}]")
            query = input("Ask a lore question (or type '/switch' or '/quit'): ").strip()
            if not query:
                continue
            if query.lower() in {"/quit", "/exit", "quit", "exit"}:
                break
            if query.lower() == "/switch":
                active_user = _pick_user(users)
                continue

            result = search_lore(conn, catalog, query, active_user.id)
            print("\n" + format_search_result(result))

            if result.spoiler_warning is not None:
                answer = input(
                    "\nReveal spoilers from those locked book(s) for THIS question only? [y/N]: "
                ).strip().lower()
                if answer in {"y", "yes"}:
                    locked_ids = [b.id for b in result.spoiler_warning.locked_books]
                    revealed = search_lore(
                        conn,
                        catalog,
                        query,
                        active_user.id,
                        override_book_ids=locked_ids,
                    )
                    print("\n" + format_search_result(revealed))
    finally:
        conn.close()


def _pick_user(users: list[UserProfile]) -> UserProfile:
    print("Choose a reader profile:")
    for i, user in enumerate(users, start=1):
        print(f"  {i}. {user.display_name} ({len(user.unlocked_book_ids)} saved book IDs)")
    while True:
        raw = input("Enter number [1]: ").strip() or "1"
        if raw.isdigit() and 1 <= int(raw) <= len(users):
            return users[int(raw) - 1]
        print("Invalid selection, try again.")


if __name__ == "__main__":
    main()
