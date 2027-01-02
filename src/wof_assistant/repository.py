"""Repository functions for books, user profiles, and lore entries.

Separating SQL queries into a dedicated repository module keeps business logic
(search, RAG, API routes) decoupled from database details.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections.abc import Iterable

from wof_assistant.catalog import BookCatalog
from wof_assistant.models import (
    ChatMessage,
    Citation,
    Conversation,
    LoreEntry,
    PresetProfileError,
    SpoilerMode,
    SpoilerWarning,
    UserProfile,
)

_USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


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
    clean_id = user_id.strip()
    if not _USER_ID_RE.fullmatch(clean_id):
        raise ValueError(
            "user_id must be 1-64 characters using only letters, numbers, underscores, or hyphens."
        )
    clean_name = display_name.replace("\x00", "").strip()
    if not clean_name:
        raise ValueError("display_name cannot be blank.")

    validated_ids = _validate_book_ids(catalog, unlocked_book_ids)
    with conn:
        conn.execute(
            """
            INSERT INTO users (id, display_name, description, spoiler_mode, is_preset)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                clean_id,
                clean_name,
                description.replace("\x00", "").strip(),
                spoiler_mode.value,
                1 if is_preset else 0,
            ),
        )
        conn.executemany(
            """
            INSERT INTO user_unlocked_books (user_id, book_id)
            VALUES (?, ?)
            """,
            [(clean_id, book_id) for book_id in sorted(validated_ids)],
        )
    return get_user(conn, clean_id)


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
    """Replace a custom user's unlocked book set (and optionally their spoiler mode / description).

    Raises:
        PresetProfileError: If `user_id` refers to a protected built-in preset profile.
    """
    current = get_user(conn, user_id)
    if current.is_preset:
        raise PresetProfileError(
            f"Preset profile {user_id!r} is built-in and cannot be modified."
        )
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
                (description.replace("\x00", "").strip(), user_id),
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


def create_conversation(
    conn: sqlite3.Connection,
    user_id: str,
    title: str,
    *,
    conversation_id: str | None = None,
) -> Conversation:
    """Create a new persisted conversation owned by `user_id`."""
    get_user(conn, user_id)
    cid = conversation_id or f"conv_{uuid.uuid4().hex[:12]}"
    collapsed = " ".join(_CTRL_CHARS_RE.sub(" ", title).split())
    clean_title = collapsed[:100] or "New Lore Chat"
    with conn:
        conn.execute(
            "INSERT INTO conversations (id, user_id, title) VALUES (?, ?, ?)",
            (cid, user_id, clean_title),
        )
    return get_conversation(conn, cid)


def get_conversation(conn: sqlite3.Connection, conversation_id: str) -> Conversation:
    """Fetch metadata for a single conversation."""
    row = conn.execute(
        "SELECT id, user_id, title, created_at, updated_at FROM conversations WHERE id = ?",
        (conversation_id,),
    ).fetchone()
    if row is None:
        raise KeyError(f"Unknown conversation_id: {conversation_id!r}")
    return Conversation(
        id=row["id"],
        user_id=row["user_id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def list_conversations(
    conn: sqlite3.Connection,
    *,
    user_id: str | None = None,
) -> list[Conversation]:
    """List conversations ordered from most recently updated to oldest."""
    if user_id is not None:
        rows = conn.execute(
            """
            SELECT id, user_id, title, created_at, updated_at
            FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC, rowid DESC
            """,
            (user_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, user_id, title, created_at, updated_at
            FROM conversations
            ORDER BY updated_at DESC, rowid DESC
            """
        ).fetchall()
    return [
        Conversation(
            id=r["id"],
            user_id=r["user_id"],
            title=r["title"],
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]


def delete_conversation(conn: sqlite3.Connection, conversation_id: str) -> bool:
    """Delete a conversation and cascade-delete all of its messages."""
    with conn:
        cursor = conn.execute(
            "DELETE FROM conversations WHERE id = ?",
            (conversation_id,),
        )
    return cursor.rowcount > 0


def append_message(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    *,
    conversation_id: str,
    role: str,
    content: str,
    citations: Iterable[Citation] = (),
    spoiler_warning: SpoilerWarning | None = None,
    used_spoiler_override: bool = False,
    overridden_book_ids: Iterable[str] = (),
    degraded_error: str | None = None,
    message_id: str | None = None,
) -> ChatMessage:
    """Persist a user or assistant message and update the conversation timestamp."""
    if role not in {"user", "assistant"}:
        raise ValueError(f"Unsupported message role: {role!r}")

    get_conversation(conn, conversation_id)
    mid = message_id or f"msg_{uuid.uuid4().hex[:12]}"
    citations_payload = [
        {
            "entry_id": c.entry_id,
            "book_id": c.book_id,
            "book_title": c.book_title,
            "chapter": c.chapter,
            "title": c.title,
            "is_spoiler": c.is_spoiler,
        }
        for c in citations
    ]
    warning_payload = (
        {
            "locked_book_ids": [b.id for b in spoiler_warning.locked_books],
            "locked_hit_count": spoiler_warning.locked_hit_count,
        }
        if spoiler_warning is not None
        else None
    )
    override_ids_list = list(overridden_book_ids)

    with conn:
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, role, content, citations_json,
                spoiler_warning_json, used_spoiler_override,
                overridden_book_ids_json, degraded_error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mid,
                conversation_id,
                role,
                content,
                json.dumps(citations_payload),
                json.dumps(warning_payload) if warning_payload is not None else None,
                1 if used_spoiler_override else 0,
                json.dumps(override_ids_list),
                degraded_error,
            ),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = datetime('now') WHERE id = ?",
            (conversation_id,),
        )

    row = conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
    return _row_to_message(row, catalog)


def list_messages(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    conversation_id: str,
) -> list[ChatMessage]:
    """Return all messages in `conversation_id` in chronological insertion order."""
    get_conversation(conn, conversation_id)
    rows = conn.execute(
        "SELECT * FROM messages WHERE conversation_id = ? ORDER BY rowid ASC",
        (conversation_id,),
    ).fetchall()
    return [_row_to_message(r, catalog) for r in rows]


def _row_to_message(row: sqlite3.Row, catalog: BookCatalog) -> ChatMessage:
    raw_citations = json.loads(row["citations_json"] or "[]")
    citations = tuple(
        Citation(
            entry_id=item["entry_id"],
            book_id=item["book_id"],
            book_title=item["book_title"],
            chapter=item["chapter"],
            title=item["title"],
            is_spoiler=bool(item.get("is_spoiler", False)),
        )
        for item in raw_citations
    )

    warning: SpoilerWarning | None = None
    if row["spoiler_warning_json"]:
        raw_warn = json.loads(row["spoiler_warning_json"])
        books = tuple(
            catalog.get(bid)
            for bid in raw_warn.get("locked_book_ids", ())
            if bid in catalog
        )
        if books:
            warning = SpoilerWarning(
                locked_books=books,
                locked_hit_count=int(raw_warn.get("locked_hit_count", len(books))),
            )

    return ChatMessage(
        id=row["id"],
        conversation_id=row["conversation_id"],
        role=row["role"],
        content=row["content"],
        citations=citations,
        spoiler_warning=warning,
        used_spoiler_override=bool(row["used_spoiler_override"]),
        overridden_book_ids=tuple(json.loads(row["overridden_book_ids_json"] or "[]")),
        degraded_error=row["degraded_error"],
        created_at=row["created_at"],
    )


def _validate_book_ids(catalog: BookCatalog, book_ids: Iterable[str]) -> frozenset[str]:
    result: set[str] = set()
    for book_id in book_ids:
        if book_id not in catalog:
            raise ValueError(f"Unknown book_id: {book_id!r}")
        result.add(book_id)
    return frozenset(result)
