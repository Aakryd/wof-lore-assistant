"""Repository functions for books, user profiles, and lore entries.

Separating SQL queries into a dedicated repository module keeps business logic
(search, RAG, API routes) decoupled from database details.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable

from wof_assistant.catalog import BookCatalog
from wof_assistant.models import (
    LoreEntry,
    PresetProfileError,
    SpoilerMode,
    UserProfile,
)


def sync_catalog(conn: sqlite3.Connection, catalog: BookCatalog) -> int:
    """Upsert every book from the canonical catalog into the `books` table.

    Prose books are inserted before graphic novels so `adapts_book_id`
    foreign keys are always satisfied.
    """
    ordered = sorted(catalog.all_books, key=lambda b: (b.adapts_book_id is not None, b.reading_order))
    with conn:
        conn.executemany(
            """
            INSERT INTO books (
                id, title, series_group, book_number,
                release_year, pov_character, reading_order, adapts_book_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = excluded.title,
                series_group = excluded.series_group,
                book_number = excluded.book_number,
                release_year = excluded.release_year,
                pov_character = excluded.pov_character,
                reading_order = excluded.reading_order,
                adapts_book_id = excluded.adapts_book_id
            """,
            [
                (
                    b.id,
                    b.title,
                    b.series_group.value,
                    b.book_number,
                    b.release_year,
                    b.pov_character,
                    b.reading_order,
                    b.adapts_book_id,
                )
                for b in ordered
            ],
        )
    return len(ordered)


def create_user(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    user_id: str,
    display_name: str,
    unlocked_book_ids: Iterable[str] = (),
    spoiler_mode: SpoilerMode = SpoilerMode.WARN_AND_CONFIRM,
    *,
    is_preset: bool = False,
    description: str = "",
) -> UserProfile:
    """Create a new user profile with their initial unlocked book set."""
    validated_ids = _validate_book_ids(catalog, unlocked_book_ids)
    with conn:
        conn.execute(
            """
            INSERT INTO users (id, display_name, description, spoiler_mode, is_preset)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                display_name,
                description.strip(),
                spoiler_mode.value,
                1 if is_preset else 0,
            ),
        )
        conn.executemany(
            """
            INSERT INTO user_unlocked_books (user_id, book_id)
            VALUES (?, ?)
            """,
            [(user_id, book_id) for book_id in sorted(validated_ids)],
        )
    return get_user(conn, user_id)


def get_user(conn: sqlite3.Connection, user_id: str) -> UserProfile:
    """Fetch a single user profile and their saved unlocked book IDs."""
    row = conn.execute(
        "SELECT id, display_name, description, spoiler_mode, is_preset FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        raise KeyError(f"Unknown user_id: {user_id!r}")

    book_rows = conn.execute(
        "SELECT book_id FROM user_unlocked_books WHERE user_id = ?",
        (user_id,),
    ).fetchall()
    return UserProfile(
        id=row["id"],
        display_name=row["display_name"],
        spoiler_mode=SpoilerMode(row["spoiler_mode"]),
        unlocked_book_ids=frozenset(r["book_id"] for r in book_rows),
        is_preset=bool(row["is_preset"]),
        description=row["description"] or "",
    )


def list_users(conn: sqlite3.Connection) -> list[UserProfile]:
    """Return all saved user profiles (presets ordered by progression first, then custom)."""
    rows = conn.execute(
        """
        SELECT u.id
        FROM users AS u
        ORDER BY
            u.is_preset DESC,
            CASE
                WHEN u.is_preset = 1 THEN (
                    SELECT COUNT(*) FROM user_unlocked_books AS ub WHERE ub.user_id = u.id
                )
                ELSE 0
            END ASC,
            u.rowid ASC
        """
    ).fetchall()
    return [get_user(conn, row["id"]) for row in rows]


def update_user_progress(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    user_id: str,
    unlocked_book_ids: Iterable[str],
    spoiler_mode: SpoilerMode | None = None,
    *,
    description: str | None = None,
) -> UserProfile:
    """Replace a user's unlocked book set (and optionally their spoiler mode / description)."""
    # Ensure user exists before modifying.
    get_user(conn, user_id)
    validated_ids = _validate_book_ids(catalog, unlocked_book_ids)
    with conn:
        if spoiler_mode is not None:
            conn.execute(
                "UPDATE users SET spoiler_mode = ? WHERE id = ?",
                (spoiler_mode.value, user_id),
            )
        if description is not None:
            conn.execute(
                "UPDATE users SET description = ? WHERE id = ?",
                (description.strip(), user_id),
            )
        conn.execute("DELETE FROM user_unlocked_books WHERE user_id = ?", (user_id,))
        conn.executemany(
            "INSERT INTO user_unlocked_books (user_id, book_id) VALUES (?, ?)",
            [(user_id, book_id) for book_id in sorted(validated_ids)],
        )
    return get_user(conn, user_id)


def delete_user(conn: sqlite3.Connection, user_id: str) -> bool:
    """Delete a custom user profile (cascades to `user_unlocked_books`).

    Raises:
        PresetProfileError: If `user_id` refers to a protected built-in preset profile.
    """
    row = conn.execute(
        "SELECT is_preset FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        return False
    if bool(row["is_preset"]):
        raise PresetProfileError(
            f"Preset profile {user_id!r} is built-in and cannot be deleted."
        )

    with conn:
        cursor = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    return cursor.rowcount > 0


def upsert_lore_entries(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    entries: Iterable[LoreEntry],
) -> int:
    """Insert or update book-scoped lore entries (trigger keeps FTS5 synced)."""
    batch = list(entries)
    for entry in batch:
        if entry.book_id not in catalog:
            raise ValueError(
                f"Lore entry {entry.id!r} references unknown book_id {entry.book_id!r}"
            )

    with conn:
        conn.executemany(
            """
            INSERT INTO lore_entries (
                id, book_id, chapter, title, content,
                entity_tags_json, entity_tags_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                book_id = excluded.book_id,
                chapter = excluded.chapter,
                title = excluded.title,
                content = excluded.content,
                entity_tags_json = excluded.entity_tags_json,
                entity_tags_text = excluded.entity_tags_text
            """,
            [
                (
                    e.id,
                    e.book_id,
                    e.chapter,
                    e.title,
                    e.content,
                    json.dumps(list(e.entity_tags)),
                    " ".join(e.entity_tags),
                )
                for e in batch
            ],
        )
    return len(batch)


def count_lore_entries(conn: sqlite3.Connection) -> int:
    """Return total number of lore entries stored in SQLite."""
    row = conn.execute("SELECT COUNT(*) AS total FROM lore_entries").fetchone()
    return int(row["total"]) if row else 0


def _validate_book_ids(catalog: BookCatalog, book_ids: Iterable[str]) -> frozenset[str]:
    result: set[str] = set()
    for book_id in book_ids:
        if book_id not in catalog:
            raise ValueError(f"Unknown book_id: {book_id!r}")
        result.add(book_id)
    return frozenset(result)
