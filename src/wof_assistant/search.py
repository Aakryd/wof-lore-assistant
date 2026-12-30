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
from collections.abc import Iterable, Sequence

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
_ROYAL_TITLES = frozenset({"queen", "king", "prince", "princess"})

# Descriptive/category tags that remain normal BM25 search keywords rather than
# strict entity filters so ordinary lore questions aren't over-constrained.
_NON_ANCHOR_DESCRIPTIVE_TAGS = frozenset(
    {
        "animus",
        "arc 4",
        "arena",
        "assassin",
        "bloodred egg",
        "camouflage",
        "dragonet prophecy",
        "dragonets of destiny",
        "fireproof",
        "firescales",
        "flamesilk",
        "forgotten island",
        "guide to the dragon world",
        "humans",
        "hybrid",
        "leafspeak",
        "mind-reading",
        "prophecy",
        "scavengers",
        "ten tribes",
        "tribe lore",
        "venom",
        "volcano",
        "war of sandwing succession",
    }
)

# Canonical character names that are also high-frequency common English words;
# only treat them as entity anchors when capitalized mid-sentence, queried alone,
# or introduced with an explicit character-query phrase ("who is blue").
_AMBIGUOUS_PROPER_NAME_TAGS = frozenset({"blue", "freedom", "hope", "leaf", "sky"})

# Reader meta-reference tokens ("in Book 2", "later in Arc 3") stripped when
# building unanchored boolean-AND spoiler peeks so non-tagged character names
# like "Whirlpool" still match their locked passage text.
_PEEK_META_TOKENS = frozenset(
    {
        "arc",
        "arcs",
        "book",
        "books",
        "chapter",
        "chapters",
        "end",
        "first",
        "gn",
        "later",
        "legend",
        "legends",
        "next",
        "novel",
        "novels",
        "part",
        "series",
        "story",
        "winglet",
        "winglets",
    }
)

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


def build_fts_query(raw_query: str, *, operator: str = "OR") -> str:
    """Convert a natural-language question into a safe FTS5 MATCH expression."""
    if operator not in {"OR", "AND"}:
        raise ValueError(f"Unsupported FTS5 boolean operator: {operator!r}")
    cleaned = _POSSESSIVE_RE.sub("", raw_query)
    tokens = [tok.lower() for tok in _TOKEN_RE.findall(cleaned)]
    if not tokens:
        return ""

    meaningful = [tok for tok in tokens if tok not in _STOP_WORDS]
    selected = meaningful or tokens

    unique_tokens = list(dict.fromkeys(selected))
    joiner = f" {operator} "
    return joiner.join(f'"{tok}"' for tok in unique_tokens)


def _is_ambiguous_name_anchored(raw_query: str, candidate: str) -> bool:
    """Disambiguate dragon/human names like 'Hope' or 'Sky' from common English words."""
    cleaned_raw = _POSSESSIVE_RE.sub("", raw_query).strip()
    raw_tokens = _TOKEN_RE.findall(cleaned_raw)
    if not raw_tokens:
        return False

    # 1. Single-word character lookup (e.g., "Sky" or "blue")
    if len(raw_tokens) == 1 and raw_tokens[0].lower() == candidate:
        return True

    # 2. Capitalized mid-sentence proper noun (e.g., "Who is Hope?" or "Wren and Sky")
    if any(tok[0].isupper() and tok.lower() == candidate for tok in raw_tokens[1:]):
        return True

    # 3. Explicit lowercase character-intro phrasing (e.g., "who is blue", "tell me about sky")
    intro_pattern = (
        rf"\b(?:who\s+is|what\s+happens\s+to|tell\s+me\s+about|about|named|"
        rf"character|dragon(?:et)?)\s+{re.escape(candidate)}\b"
    )
    return bool(re.search(intro_pattern, cleaned_raw, flags=re.IGNORECASE))


def build_anchor_peek_fts_query(anchors: Sequence[str]) -> str:
    """Build a phrase-exact FTS5 MATCH query from extracted entity anchors.

    Prevents multi-word royal names like 'Queen Scarlet' or 'Prince Mulberry'
    from splitting into broad '"queen" OR "scarlet"' queries that falsely flag
    every locked book containing any queen or prince.
    """
    clauses: list[str] = []
    for anchor in anchors:
        core = _ROYAL_PREFIX_RE.sub("", anchor.strip()).strip() or anchor.strip()
        cleaned = _POSSESSIVE_RE.sub("", core.lower())
        tokens = [
            tok
            for tok in _TOKEN_RE.findall(cleaned)
            if tok not in _ROYAL_TITLES
        ]
        if not tokens:
            continue
        phrase = " ".join(tokens)
        clause = f'"{phrase}"'
        if clause not in clauses:
            clauses.append(clause)
    return " OR ".join(clauses)


def build_unanchored_peek_fts_query(raw_query: str) -> str:
    """Build a boolean-AND FTS5 query for unanchored locked-book spoiler peeks.

    Strips reader meta-words like 'Book 2' or 'later' so questions about untagged
    characters (e.g., 'What happened to Whirlpool in Book 2?') still flag their
    locked book without matching generic words across 10+ unrelated books.
    """
    cleaned = _POSSESSIVE_RE.sub("", raw_query)
    tokens = [tok.lower() for tok in _TOKEN_RE.findall(cleaned)]
    if not tokens:
        return ""

    meaningful = [tok for tok in tokens if tok not in _STOP_WORDS]
    core = [
        tok
        for tok in meaningful
        if tok not in _PEEK_META_TOKENS and not tok.isdigit()
    ]
    selected = core or meaningful or tokens
    unique_tokens = list(dict.fromkeys(selected))
    return " AND ".join(f'"{tok}"' for tok in unique_tokens)


def _anchor_regex_pattern(anchor: str) -> str:
    """Build a word-boundary regex allowing singular/plural '*wing(s)' inflections."""
    if anchor.endswith("wings") and len(anchor) >= 6:
        return rf"\b{re.escape(anchor[:-1])}s?\b"
    if anchor.endswith("wing") and len(anchor) >= 5:
        return rf"\b{re.escape(anchor)}s?\b"
    return rf"\b{re.escape(anchor)}\b"


def _canonical_entity_key(anchor: str) -> str:
    core = _ROYAL_PREFIX_RE.sub("", anchor.strip().lower()).strip() or anchor.strip().lower()
    if core.endswith("wings") and len(core) >= 6:
        return core[:-1]
    return core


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
            raw_lower = str(raw_tag).strip().lower()
            if raw_lower in _NON_ANCHOR_DESCRIPTIVE_TAGS:
                continue
            tag = _POSSESSIVE_RE.sub("", raw_lower).strip()
            if len(tag) < 3 or tag in _NON_ANCHOR_DESCRIPTIVE_TAGS:
                continue
            candidates.add(tag)

            # Support singular dragon tribe forms ("HiveWings" -> "hivewing").
            if tag.endswith("wings") and len(tag) >= 6:
                candidates.add(tag[:-1])

            # Also recognize stripped royal short-names ("Queen Thorn" -> "thorn").
            short_royal = _ROYAL_PREFIX_RE.sub("", tag).strip()
            if (
                short_royal != tag
                and len(short_royal) >= 3
                and short_royal not in _NON_ANCHOR_DESCRIPTIVE_TAGS
            ):
                candidates.add(short_royal)

    matched: list[str] = []
    for candidate in sorted(candidates):
        pattern = rf"\b{re.escape(candidate)}\b"
        if not re.search(pattern, cleaned_query):
            continue
        if candidate in _AMBIGUOUS_PROPER_NAME_TAGS and not _is_ambiguous_name_anchored(
            raw_query, candidate
        ):
            continue
        matched.append(candidate)

    return tuple(matched)


def extract_distinct_entities(conn: sqlite3.Connection, raw_text: str) -> tuple[str, ...]:
    """Return distinct human-readable entity mentions in `raw_text` without overlap duplicates.

    Merges overlapping spans (e.g. 'Scarlet' inside 'Queen Scarlet' or 'Darkstalker'
    inside 'Darkstalker\\'s Scroll') and singular/plural tribe forms so callers can
    tell whether a prior turn had exactly 1 obvious subject vs. 2+ competing entities.
    """
    anchors = extract_entity_anchors(conn, raw_text)
    if not anchors:
        return ()

    cleaned = _POSSESSIVE_RE.sub("", raw_text)
    cleaned_lower = cleaned.lower()

    spans: list[tuple[int, int, str]] = []
    for anchor in anchors:
        for m in re.finditer(rf"\b{re.escape(anchor)}\b", cleaned_lower):
            surface = cleaned[m.start() : m.end()].strip()
            spans.append((m.start(), m.end(), surface))

    # Prefer longer enclosing spans first (e.g. 'Queen Scarlet' over 'Scarlet').
    spans.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    kept: list[tuple[int, int, str]] = []
    for start, end, surface in spans:
        if any(start >= ks and end <= ke for ks, ke, _ in kept):
            continue
        kept.append((start, end, surface))

    distinct: list[str] = []
    seen_keys: set[str] = set()
    for _, _, surface in kept:
        key = _canonical_entity_key(surface)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        label = surface if any(ch.isupper() for ch in surface) else surface.title()
        distinct.append(label)

    return tuple(distinct)


def hit_matches_anchors(hit: LoreHit, anchors: tuple[str, ...]) -> bool:
    """Return True if `anchors` is empty or `hit` mentions at least one anchor."""
    if not anchors:
        return True
    raw_haystack = f"{hit.entry.title} {' '.join(hit.entry.entity_tags)} {hit.entry.content}"
    haystack = _POSSESSIVE_RE.sub("", raw_haystack).lower()
    return any(re.search(_anchor_regex_pattern(anchor), haystack) for anchor in anchors)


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

    if limit <= 0:
        return SearchResult(
            query=query,
            hits=(),
            spoiler_warning=None,
            used_spoiler_override=is_override_request,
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
        peek_fts_query = (
            build_anchor_peek_fts_query(anchors)
            if anchors
            else build_unanchored_peek_fts_query(query)
        )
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
