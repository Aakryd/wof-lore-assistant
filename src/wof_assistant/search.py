"""Deterministic Spoiler Shield search engine (SQLite FTS5 + BM25).

Key security invariant:
1. By default, lore text is ONLY queried from the user's unlocked book set.
2. Locked books are inspected with a metadata-only COUNT/GROUP BY query so we
   can warn the user *which* books would be spoiled—without ever reading or
   returning locked text.
3. Explicit per-query overrides (`allow_spoilers=True` or `override_book_ids`)
   reveal locked lore for THAT query only and NEVER modify the user's saved
   reading progress.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable

from wof_assistant.catalog import BookCatalog
from wof_assistant.models import (
    LoreEntry,
    LoreHit,
    SearchResult,
    SpoilerMode,
    SpoilerPolicyError,
    SpoilerWarning,
)
from wof_assistant.repository import get_user

_POSSESSIVE_RE = re.compile(r"['’]s\b", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")

# Common conversational filler words stripped so natural questions like
# "Who is Queen Scarlet's champion?" match cleanly in FTS5.
_STOP_WORDS = frozenset(
    {
        "a",
        "about",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "happen",
        "happened",
        "happens",
        "has",
        "have",
        "how",
        "i",
        "in",
        "into",
        "is",
        "it",
        "me",
        "of",
        "on",
        "or",
        "really",
        "tell",
        "that",
        "the",
        "their",
        "them",
        "there",
        "they",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "you",
    }
)


def build_fts_query(raw_query: str) -> str:
    """Convert a natural-language question into a safe FTS5 MATCH expression."""
    cleaned = _POSSESSIVE_RE.sub("", raw_query)
    tokens = [tok.lower() for tok in _TOKEN_RE.findall(cleaned)]
    if not tokens:
        return ""

    meaningful = [tok for tok in tokens if tok not in _STOP_WORDS]
    selected = meaningful or tokens

    # Deduplicate while preserving order, then combine with OR so BM25 ranks
    # entries matching more terms higher without dropping partial matches.
    unique_tokens = list(dict.fromkeys(selected))
    return " OR ".join(f'"{tok}"' for tok in unique_tokens)


def search_lore(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    query: str,
    user_id: str,
    *,
    allow_spoilers: bool = False,
    override_book_ids: Iterable[str] | None = None,
    limit: int = 5,
) -> SearchResult:
    """Search Wings of Fire lore while strictly enforcing the user's Spoiler Shield.

    Args:
        conn: Open SQLite connection.
        catalog: Canonical Wings of Fire book catalog.
        query: Natural-language question or keywords.
        user_id: Active reader's profile ID.
        allow_spoilers: When True (one-time opt-in), allow hits from ALL books
            for this single query without changing the user's saved profile.
        override_book_ids: Optional one-time list of specific locked book IDs
            the user accepted spoiling for this single query.
        limit: Maximum number of ranked lore hits to return.
    """
    user = get_user(conn, user_id)
    requested_overrides = frozenset(override_book_ids or ())
    is_override_request = allow_spoilers or bool(requested_overrides)

    if is_override_request and user.spoiler_mode is SpoilerMode.STRICT:
        raise SpoilerPolicyError(
            f"User {user_id!r} is in STRICT spoiler mode; spoiler overrides are disabled."
        )

    fts_query = build_fts_query(query)
    if not fts_query:
        return SearchResult(query=query, hits=(), spoiler_warning=None)

    base_unlocked = catalog.resolve_effective_unlocked_ids(user.unlocked_book_ids)

    if allow_spoilers:
        effective_allowed = frozenset(b.id for b in catalog.all_books)
    elif requested_overrides:
        override_expanded = catalog.resolve_effective_unlocked_ids(requested_overrides)
        effective_allowed = base_unlocked | override_expanded
    else:
        effective_allowed = base_unlocked

    hits = _query_allowed_hits(
        conn=conn,
        catalog=catalog,
        fts_query=fts_query,
        allowed_book_ids=effective_allowed,
        base_unlocked_ids=base_unlocked,
        limit=limit,
    )

    # Metadata-only check for any remaining locked books (never fetches content!).
    spoiler_warning: SpoilerWarning | None = None
    if user.spoiler_mode is SpoilerMode.WARN_AND_CONFIRM:
        spoiler_warning = _peek_locked_books(
            conn=conn,
            catalog=catalog,
            fts_query=fts_query,
            excluded_book_ids=effective_allowed,
        )

    revealed_locked_ids = tuple(
        sorted(
            {hit.entry.book_id for hit in hits if hit.is_spoiler},
            key=lambda bid: catalog.get(bid).reading_order,
        )
    )

    return SearchResult(
        query=query,
        hits=hits,
        spoiler_warning=spoiler_warning,
        used_spoiler_override=is_override_request,
        overridden_book_ids=revealed_locked_ids,
    )


def _query_allowed_hits(
    *,
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    fts_query: str,
    allowed_book_ids: frozenset[str],
    base_unlocked_ids: frozenset[str],
    limit: int,
) -> tuple[LoreHit, ...]:
    if not allowed_book_ids:
        return ()

    placeholders = ", ".join("?" for _ in allowed_book_ids)
    # Weight title (2.0), content (1.0), entity_tags_text (1.5) in BM25.
    sql = f"""
        SELECT
            le.id,
            le.book_id,
            le.chapter,
            le.title,
            le.content,
            le.entity_tags_json,
            -bm25(lore_entries_fts, 2.0, 1.0, 1.5) AS relevance_score
        FROM lore_entries_fts
        JOIN lore_entries AS le ON le.rowid = lore_entries_fts.rowid
        WHERE lore_entries_fts MATCH ?
          AND le.book_id IN ({placeholders})
        ORDER BY bm25(lore_entries_fts, 2.0, 1.0, 1.5) ASC
        LIMIT ?
    """
    params: list[object] = [fts_query, *sorted(allowed_book_ids), limit]
    rows = conn.execute(sql, params).fetchall()

    results: list[LoreHit] = []
    for row in rows:
        entry = LoreEntry(
            id=row["id"],
            book_id=row["book_id"],
            chapter=row["chapter"],
            title=row["title"],
            content=row["content"],
            entity_tags=tuple(json.loads(row["entity_tags_json"])),
        )
        results.append(
            LoreHit(
                entry=entry,
                book=catalog.get(entry.book_id),
                score=float(row["relevance_score"]),
                is_spoiler=(entry.book_id not in base_unlocked_ids),
            )
        )
    return tuple(results)


def _peek_locked_books(
    *,
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    fts_query: str,
    excluded_book_ids: frozenset[str],
) -> SpoilerWarning | None:
    """Return ONLY the locked books and match counts—never any lore text."""
    if excluded_book_ids:
        placeholders = ", ".join("?" for _ in excluded_book_ids)
        sql = f"""
            SELECT le.book_id, COUNT(*) AS hit_count
            FROM lore_entries_fts
            JOIN lore_entries AS le ON le.rowid = lore_entries_fts.rowid
            WHERE lore_entries_fts MATCH ?
              AND le.book_id NOT IN ({placeholders})
            GROUP BY le.book_id
        """
        params: list[object] = [fts_query, *sorted(excluded_book_ids)]
    else:
        sql = """
            SELECT le.book_id, COUNT(*) AS hit_count
            FROM lore_entries_fts
            JOIN lore_entries AS le ON le.rowid = lore_entries_fts.rowid
            WHERE lore_entries_fts MATCH ?
            GROUP BY le.book_id
        """
        params = [fts_query]

    rows = conn.execute(sql, params).fetchall()
    if not rows:
        return None

    locked_books = tuple(
        sorted(
            (catalog.get(row["book_id"]) for row in rows),
            key=lambda b: b.reading_order,
        )
    )
    total_locked_hits = sum(int(row["hit_count"]) for row in rows)
    return SpoilerWarning(locked_books=locked_books, locked_hit_count=total_locked_hits)
