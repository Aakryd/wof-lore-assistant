"""Deterministic Spoiler Shield search engine (SQLite FTS5 + BM25 + Entity Anchoring).

Key security & precision invariants:
1. By default, lore text is ONLY queried from the user's unlocked book set.
2. Locked books are inspected with a metadata-only COUNT/GROUP BY query so we
   can warn the user *which* books would be spoiled—without ever reading or
   returning locked text.
3. Entity Anchoring: When a question names specific canonical Wings of Fire
   entities (e.g. "Turtle" in "What caused Turtle to have a fight with his sister?"
   or "Darkstalker" in "Darkstalker's mother"), generic words like "fight",
   "sister", or "mother" are prevented from matching unrelated characters or
   triggering false-positive spoiler warnings in unrelated locked books.
4. Explicit per-query overrides (`allow_spoilers=True` or `override_book_ids`)
   reveal locked lore for THAT query only and NEVER modify saved progress.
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
_ROYAL_PREFIX_RE = re.compile(r"^(?:queen|king|prince|princess)\s+", re.IGNORECASE)

# Conversational filler words, pronouns, and generic auxiliaries stripped so
# natural questions like "What caused Turtle to have a fight with his sister?"
# focus on content-bearing terms instead of matching "his" across every book.
_STOP_WORDS = frozenset(
    {
        "a",
        "about",
        "after",
        "also",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "between",
        "both",
        "but",
        "by",
        "can",
        "cause",
        "caused",
        "causes",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "done",
        "during",
        "each",
        "even",
        "ever",
        "for",
        "from",
        "get",
        "gets",
        "got",
        "had",
        "happen",
        "happened",
        "happens",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "him",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "made",
        "make",
        "makes",
        "may",
        "me",
        "might",
        "more",
        "most",
        "much",
        "must",
        "my",
        "no",
        "not",
        "now",
        "of",
        "on",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "out",
        "over",
        "own",
        "really",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "us",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "without",
        "would",
        "you",
        "your",
        "yours",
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

    unique_tokens = list(dict.fromkeys(selected))
    return " OR ".join(f'"{tok}"' for tok in unique_tokens)


def extract_entity_anchors(conn: sqlite3.Connection, raw_query: str) -> tuple[str, ...]:
    """Identify canonical Wings of Fire entity tags explicitly mentioned in `raw_query`.

    Returns lowercased anchor phrases (e.g. `('turtle',)` or `('scarlet',)`).
    Returns `()` for purely conceptual queries that name no known entities.
    """
    cleaned_query = _POSSESSIVE_RE.sub("", raw_query).lower()
    if not cleaned_query.strip():
        return ()

    rows = conn.execute("SELECT DISTINCT entity_tags_json FROM lore_entries").fetchall()
    candidates: set[str] = set()
    for row in rows:
        for raw_tag in json.loads(row["entity_tags_json"]):
            tag = str(raw_tag).strip().lower()
            if len(tag) >= 3:
                candidates.add(tag)
            # Also recognize stripped royal short-names ("Queen Thorn" -> "thorn").
            short_royal = _ROYAL_PREFIX_RE.sub("", tag).strip()
            if short_royal != tag and len(short_royal) >= 3:
                candidates.add(short_royal)

    matched: list[str] = []
    for candidate in sorted(candidates):
        pattern = rf"\b{re.escape(candidate)}\b"
        if re.search(pattern, cleaned_query):
            matched.append(candidate)

    return tuple(matched)


def hit_matches_anchors(hit: LoreHit, anchors: tuple[str, ...]) -> bool:
    """Return True if `anchors` is empty or `hit` mentions at least one anchor."""
    if not anchors:
        return True
    haystack = (
        f"{hit.entry.title} {' '.join(hit.entry.entity_tags)} {hit.entry.content}"
    ).lower()
    return any(re.search(rf"\b{re.escape(anchor)}\b", haystack) for anchor in anchors)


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
    """Search Wings of Fire lore while strictly enforcing the user's Spoiler Shield."""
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

    anchors = extract_entity_anchors(conn, query)
    base_unlocked = catalog.resolve_effective_unlocked_ids(user.unlocked_book_ids)

    if allow_spoilers:
        effective_allowed = frozenset(b.id for b in catalog.all_books)
    elif requested_overrides:
        override_expanded = catalog.resolve_effective_unlocked_ids(requested_overrides)
        effective_allowed = base_unlocked | override_expanded
    else:
        effective_allowed = base_unlocked

    # Fetch extra candidates before anchor filtering so top-limit stays full.
    fetch_limit = max(limit * 3, 15) if anchors else limit
    raw_hits = _query_allowed_hits(
        conn=conn,
        catalog=catalog,
        fts_query=fts_query,
        allowed_book_ids=effective_allowed,
        base_unlocked_ids=base_unlocked,
        limit=fetch_limit,
    )
    if anchors:
        hits = tuple(h for h in raw_hits if hit_matches_anchors(h, anchors))[:limit]
    else:
        hits = raw_hits[:limit]

    # Metadata-only check for remaining locked books (never fetches locked content!).
    # When specific canon entities were named in the query, anchor the locked-book
    # peek to those entities so generic words ("sister", "fight", "mother") don't
    # trigger false-positive spoiler warnings in unrelated locked books.
    spoiler_warning: SpoilerWarning | None = None
    if user.spoiler_mode is SpoilerMode.WARN_AND_CONFIRM:
        peek_fts_query = build_fts_query(" ".join(anchors)) if anchors else fts_query
        if peek_fts_query:
            spoiler_warning = _peek_locked_books(
                conn=conn,
                catalog=catalog,
                fts_query=peek_fts_query,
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
