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
    SeriesGroup,
    SpoilerMode,
    SpoilerPolicyError,
    SpoilerWarning,
)
from wof_assistant.repository import get_user

_POSSESSIVE_RE = re.compile(r"['’]s\b", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
_ROYAL_PREFIX_RE = re.compile(r"^(?:queen|king|prince|princess)\s+", re.IGNORECASE)
_ROYAL_TITLES = frozenset({"queen", "king", "prince", "princess"})
_NUM_SPAN_PART = r"#?\s*\d{1,2}(?:\s*(?:[-–—]|to|through|and|,|&)\s*#?\s*\d{1,2})*"
_BOOK_NUM_REF_RE = re.compile(rf"\bbooks?\s+({_NUM_SPAN_PART})\b", re.IGNORECASE)
_BOOK_HASH_REF_RE = re.compile(r"\bbooks?#\s*(\d{1,2})\b", re.IGNORECASE)
_GN_NUM_REF_RE = re.compile(
    rf"\b(?:graphic\s+novels?|gns?)\s*({_NUM_SPAN_PART})\b",
    re.IGNORECASE,
)
_WINGLET_NUM_REF_RE = re.compile(
    rf"\bwinglets?\s*({_NUM_SPAN_PART})\b",
    re.IGNORECASE,
)
_ARC_NUM_REF_RE = re.compile(rf"\barcs?\s*({_NUM_SPAN_PART})\b", re.IGNORECASE)
_SPAN_RANGE_RE = re.compile(r"#?\s*(\d{1,2})\s*(?:[-–—]|to|through)\s*#?\s*(\d{1,2})", re.IGNORECASE)
_SPAN_SINGLE_NUM_RE = re.compile(r"\d{1,2}")
_NON_ALNUM_SPACE_RE = re.compile(r"[^a-z0-9]+")
_ARC_WORD_MAP: dict[str, SeriesGroup] = {
    "first": SeriesGroup.ARC_1,
    "second": SeriesGroup.ARC_2,
    "third": SeriesGroup.ARC_3,
    "fourth": SeriesGroup.ARC_4,
}
_ARC_ORDINAL_REF_RE = re.compile(
    r"\b(first|second|third|fourth)\s+arc\b",
    re.IGNORECASE,
)

# Descriptive/category tags that remain normal BM25 search keywords rather than
# strict entity filters so ordinary lore questions aren't over-constrained.
_NON_ANCHOR_DESCRIPTIVE_TAGS = frozenset(
    {
        "animus",
        "aquatic",
        "arc 4",
        "arena",
        "assassin",
        "bloodred egg",
        "book of clearsight",
        "breath of evil",
        "camouflage",
        "court of refuge",
        "dragonet prophecy",
        "dragonets of destiny",
        "dreamvisitor",
        "eye of onyx",
        "fireproof",
        "firescales",
        "flamesilk",
        "forgotten island",
        "guide to the dragon world",
        "humans",
        "hybrid",
        "hybrid prince",
        "jade mountain academy",
        "jade winglet",
        "leafspeak",
        "mind-reading",
        "othermind",
        "outclaws",
        "poison jungle",
        "prophecy",
        "pyrrhia",
        "rainforest kingdom",
        "ring of vision",
        "scavengers",
        "skyfire",
        "talons of peace",
        "ten tribes",
        "the scorching",
        "tribe lore",
        "venom",
        "volcano",
        "war of sandwing succession",
    }
)

# Canonical character names that are also high-frequency common English words;
# only treat them as entity anchors when capitalized mid-sentence, queried alone,
# or introduced with an explicit character-query phrase ("who is blue").
_AMBIGUOUS_PROPER_NAME_TAGS = frozenset(
    {
        "blaze",
        "blue",
        "burn",
        "cliff",
        "flame",
        "flower",
        "freedom",
        "greatness",
        "hope",
        "jewel",
        "leaf",
        "marsh",
        "nettle",
        "opal",
        "orchid",
        "pineapple",
        "reed",
        "rose",
        "shark",
        "sky",
        "splendor",
        "squid",
        "stone",
        "tempest",
        "viper",
        "webs",
        "willow",
    }
)

# Common reader nicknames mapped to their canonical entity tag (gated by
# `_is_ambiguous_name_anchored` so lowercase "full moon" never false-anchors).
_AMBIGUOUS_ENTITY_ALIASES: dict[str, str] = {
    "moon": "moonwatcher",
}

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
        "became",
        "because",
        "become",
        "becomes",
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

    for alias, canonical_tag in sorted(_AMBIGUOUS_ENTITY_ALIASES.items()):
        if (
            canonical_tag in candidates
            and canonical_tag not in matched
            and re.search(rf"\b{re.escape(alias)}\b", cleaned_query)
            and _is_ambiguous_name_anchored(raw_query, alias)
        ):
            matched.append(canonical_tag)

    return tuple(matched)


def collect_exclusively_locked_entities(
    conn: sqlite3.Connection,
    allowed_book_ids: frozenset[str],
) -> tuple[str, ...]:
    """Return proper-noun canon entities that exist ONLY in locked books and NEVER
    appear anywhere inside the user's currently allowed lore entries.

    Used by the Layer-3 post-generation Spoiler Fence in `rag.py` so even if an
    upstream LLM attempts to leak pretraining knowledge during an unlocked turn,
    locked-only character/tribe/continent names are deterministically intercepted.
    """
    rows = conn.execute(
        "SELECT book_id, title, content, entity_tags_json FROM lore_entries"
    ).fetchall()
    if not rows:
        return ()

    unlocked_chunks: list[str] = []
    locked_candidates: set[str] = set()

    for row in rows:
        bid = str(row["book_id"])
        if bid in allowed_book_ids:
            unlocked_chunks.append(
                f"{row['title']} {row['entity_tags_json']} {row['content']}"
            )
            continue

        for raw_tag in json.loads(row["entity_tags_json"]):
            raw_lower = str(raw_tag).strip().lower()
            if raw_lower in _NON_ANCHOR_DESCRIPTIVE_TAGS:
                continue
            tag = _POSSESSIVE_RE.sub("", raw_lower).strip()
            if len(tag) < 3 or tag in _NON_ANCHOR_DESCRIPTIVE_TAGS:
                continue
            locked_candidates.add(tag)
            if tag.endswith("wings") and len(tag) >= 6:
                locked_candidates.add(tag[:-1])
            short_royal = _ROYAL_PREFIX_RE.sub("", tag).strip()
            if (
                short_royal != tag
                and len(short_royal) >= 3
                and short_royal not in _NON_ANCHOR_DESCRIPTIVE_TAGS
            ):
                locked_candidates.add(short_royal)

    if not locked_candidates:
        return ()

    unlocked_haystack = _POSSESSIVE_RE.sub("", " ".join(unlocked_chunks)).lower()
    exclusive: list[str] = []
    for cand in sorted(locked_candidates):
        if re.search(_anchor_regex_pattern(cand), unlocked_haystack):
            continue
        exclusive.append(cand)
    return tuple(exclusive)


def find_locked_entity_leaks(
    text: str,
    exclusively_locked_entities: Sequence[str],
    *,
    user_question: str = "",
) -> tuple[str, ...]:
    """Return any `exclusively_locked_entities` leaked in `text` that were not
    typed by the user themselves in `user_question`."""
    if not text.strip() or not exclusively_locked_entities:
        return ()

    clean_text = _POSSESSIVE_RE.sub("", text)
    clean_text_lower = clean_text.lower()
    clean_q_lower = _POSSESSIVE_RE.sub("", user_question).lower()

    leaked: list[str] = []
    for entity in exclusively_locked_entities:
        pat = _anchor_regex_pattern(entity)
        if not re.search(pat, clean_text_lower):
            continue
        # Do not penalize echoing a term the reader already explicitly typed in their question
        if clean_q_lower and re.search(pat, clean_q_lower):
            continue
        # Ambiguous common English words ('hope', 'burn', 'sky', etc.) count as entity leaks
        # ONLY when capitalized as a proper noun inside the generated response.
        if entity in _AMBIGUOUS_PROPER_NAME_TAGS:
            cap_pat = rf"\b{re.escape(entity.capitalize())}\b"
            if not re.search(cap_pat, clean_text):
                continue
        leaked.append(entity)
    return tuple(leaked)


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
        found = list(re.finditer(rf"\b{re.escape(anchor)}\b", cleaned_lower))
        if found:
            for m in found:
                surface = cleaned[m.start() : m.end()].strip()
                spans.append((m.start(), m.end(), surface))
            continue
        for alias, canonical_tag in _AMBIGUOUS_ENTITY_ALIASES.items():
            if canonical_tag == anchor:
                for m in re.finditer(rf"\b{re.escape(alias)}\b", cleaned_lower):
                    spans.append((m.start(), m.end(), canonical_tag.title()))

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


def _expand_number_span(span_text: str, *, max_val: int = 50) -> set[int]:
    """Expand '11-15', '10 and 11', or '6, 7, & 8' into individual integers."""
    nums: set[int] = set()
    for m in _SPAN_RANGE_RE.finditer(span_text):
        lo, hi = int(m.group(1)), int(m.group(2))
        if lo > hi:
            lo, hi = hi, lo
        for val in range(lo, min(hi, max_val) + 1):
            nums.add(val)
    scrubbed = _SPAN_RANGE_RE.sub(" ", span_text)
    for tok in _SPAN_SINGLE_NUM_RE.findall(scrubbed):
        val = int(tok)
        if val <= max_val:
            nums.add(val)
    return nums


def _punctuation_loose_title_variants(book_title: str) -> tuple[str, ...]:
    """Build punctuation-optional regex patterns for titles like 'Legends: Darkstalker'
    or 'Winglets #2: Assassin' so mobile queries without ':' or '#2:' still match."""
    cleaned = _POSSESSIVE_RE.sub("", book_title).strip()
    patterns: list[str] = [rf"\b{re.escape(cleaned)}\b"]
    if cleaned != book_title:
        patterns.append(rf"\b{re.escape(book_title)}\b")

    alnum_words = [w for w in _NON_ALNUM_SPACE_RE.split(cleaned.lower()) if w]
    if len(alnum_words) >= 2:
        joined = r"\s+".join(re.escape(w) for w in alnum_words)
        patterns.append(rf"\b{joined}\b")
        # Support 'Winglets Assassin' / 'Winglet Prisoners' (omitting the '#2' issue number)
        if alnum_words[0] == "winglets" and alnum_words[1].isdigit() and len(alnum_words) >= 3:
            tail = r"\s+".join(re.escape(w) for w in alnum_words[2:])
            patterns.append(rf"\bwinglets?\s+{tail}\b")
    return tuple(dict.fromkeys(patterns))


def _strip_referenced_book_titles(catalog: BookCatalog, raw_query: str) -> str:
    """Remove explicit book-title spans so title words like 'Winter Turning' or
    'Legends: Darkstalker' aren't misread as cross-book character anchors unless
    the character is also named outside the book title."""
    scrubbed = raw_query
    for b in catalog.all_books:
        if b.is_graphic_novel:
            continue
        for pat in _punctuation_loose_title_variants(b.title):
            scrubbed = re.sub(pat, " ", scrubbed, flags=re.IGNORECASE)
    return scrubbed


def _query_entries_by_books(
    *,
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    allowed_book_ids: frozenset[str],
    base_unlocked_ids: frozenset[str],
    limit: int,
) -> tuple[LoreHit, ...]:
    """Fallback loader for pure book-overview queries ('What happens in Book 11?')."""
    if not allowed_book_ids or limit <= 0:
        return ()

    placeholders = ", ".join("?" for _ in allowed_book_ids)
    sql = f"""
        SELECT
            le.id,
            le.book_id,
            le.chapter,
            le.title,
            le.content,
            le.entity_tags_json
        FROM lore_entries AS le
        WHERE le.book_id IN ({placeholders})
        ORDER BY le.rowid ASC
        LIMIT ?
    """
    params: list[object] = [*sorted(allowed_book_ids), limit]
    rows = conn.execute(sql, params).fetchall()

    results: list[LoreHit] = []
    for idx, row in enumerate(rows):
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
                score=max(0.01, 1.0 - (idx * 0.05)),
                is_spoiler=(entry.book_id not in base_unlocked_ids),
            )
        )
    return tuple(results)


def hit_matches_anchors(hit: LoreHit, anchors: tuple[str, ...]) -> bool:
    """Return True if `anchors` is empty or `hit` mentions at least one anchor."""
    if not anchors:
        return True
    raw_haystack = f"{hit.entry.title} {' '.join(hit.entry.entity_tags)} {hit.entry.content}"
    haystack = _POSSESSIVE_RE.sub("", raw_haystack).lower()
    return any(re.search(_anchor_regex_pattern(anchor), haystack) for anchor in anchors)


def _populated_lore_book_ids(conn: sqlite3.Connection) -> frozenset[str]:
    return frozenset(
        str(row["book_id"])
        for row in conn.execute("SELECT DISTINCT book_id FROM lore_entries").fetchall()
    )


def _canonicalize_override_book_ids(
    catalog: BookCatalog,
    requested_overrides: frozenset[str],
    base_unlocked: frozenset[str],
    hits: Sequence[LoreHit],
) -> tuple[str, ...]:
    """Record every locked canonical book revealed or explicitly overridden for this query."""
    revealed: set[str] = {hit.entry.book_id for hit in hits if hit.is_spoiler}
    for bid in requested_overrides:
        if bid not in catalog:
            continue
        book = catalog.get(bid)
        canonical_id = book.adapts_book_id or book.id
        if canonical_id not in base_unlocked:
            revealed.add(canonical_id)
    return tuple(sorted(revealed, key=lambda bid: catalog.get(bid).reading_order))


def extract_referenced_book_ids(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    raw_query: str,
) -> frozenset[str]:
    """Detect explicit book numbers/ranges, arc references, or book titles in `raw_query`.

    Maps Graphic Novel references to their paired prose `adapts_book_id` so canonical
    IDs align with `lore_entries.book_id`. Returns ALL matched catalog book IDs so
    queries about not-yet-seeded books (e.g. 'What happens in Winglets #1: Prisoners?')
    never leak unrelated hits from other books; callers intersect with
    `_populated_lore_book_ids(conn)` before emitting a `SpoilerWarning` curtain.
    """
    cleaned = raw_query.strip()
    if not cleaned:
        return frozenset()

    matched_raw: set[str] = set()

    # 1. Explicit "Book 11" / "Books 11-15" / "Books 10 and 11" / "Book#5"
    book_nums: set[int] = set()
    for m in _BOOK_NUM_REF_RE.finditer(cleaned):
        book_nums.update(_expand_number_span(m.group(1), max_val=30))
    for m in _BOOK_HASH_REF_RE.finditer(cleaned):
        book_nums.add(int(m.group(1)))
    if book_nums:
        for b in catalog.all_books:
            if (
                not b.is_graphic_novel
                and b.series_group
                in {
                    SeriesGroup.ARC_1,
                    SeriesGroup.ARC_2,
                    SeriesGroup.ARC_3,
                    SeriesGroup.ARC_4,
                }
                and b.book_number in book_nums
            ):
                matched_raw.add(b.id)

    # 2. Explicit "Graphic Novel 5" / "Graphic Novels 6-9" / "GN 1"
    gn_nums: set[int] = set()
    for m in _GN_NUM_REF_RE.finditer(cleaned):
        gn_nums.update(_expand_number_span(m.group(1), max_val=30))
    if gn_nums:
        for b in catalog.by_group(SeriesGroup.GRAPHIC_NOVEL):
            if b.book_number in gn_nums:
                matched_raw.add(b.id)

    # 3. Explicit "Winglet #2" / "Winglets 1-4"
    winglet_nums: set[int] = set()
    for m in _WINGLET_NUM_REF_RE.finditer(cleaned):
        winglet_nums.update(_expand_number_span(m.group(1), max_val=20))
    if winglet_nums:
        for b in catalog.by_group(SeriesGroup.WINGLETS):
            if b.book_number in winglet_nums:
                matched_raw.add(b.id)

    # 4. Explicit "Arc 3" / "Arcs 3 and 4" / "fourth arc"
    target_groups: set[SeriesGroup] = set()
    for m in _ARC_NUM_REF_RE.finditer(cleaned):
        for arc_idx in _expand_number_span(m.group(1), max_val=4):
            if 1 <= arc_idx <= 4:
                target_groups.add(SeriesGroup(f"arc_{arc_idx}"))
    for m in _ARC_ORDINAL_REF_RE.finditer(cleaned):
        target_groups.add(_ARC_WORD_MAP[m.group(1).lower()])
    for grp in target_groups:
        for b in catalog.by_group(grp):
            matched_raw.add(b.id)

    # 5. Explicit book titles (including punctuation-free 'Legends Darkstalker' / 'Winglets Assassin')
    lowered = _POSSESSIVE_RE.sub("", cleaned).lower()
    for b in catalog.all_books:
        if b.is_graphic_novel:
            continue
        if any(
            re.search(pat, lowered, flags=re.IGNORECASE)
            for pat in _punctuation_loose_title_variants(b.title)
        ):
            matched_raw.add(b.id)
            continue
        # Also recognize distinct multi-word subtitles after ':' (e.g. "Guide to the Dragon World"),
        # skipping single common/character words ("Hero", "Assassin", "Darkstalker") unless prefixed.
        full_title = _POSSESSIVE_RE.sub("", b.title).lower()
        if ":" in full_title:
            subtitle = full_title.split(":", 1)[1].strip()
            if " " in subtitle and re.search(rf"\b{re.escape(subtitle)}\b", lowered):
                matched_raw.add(b.id)

    canonical_ids: set[str] = set()
    for bid in matched_raw:
        book = catalog.get(bid)
        canonical_ids.add(book.adapts_book_id or book.id)

    return frozenset(canonical_ids)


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

    referenced_books = extract_referenced_book_ids(conn, catalog, query)
    anchor_source = (
        _strip_referenced_book_titles(catalog, query) if referenced_books else query
    )
    anchors = extract_entity_anchors(conn, anchor_source)
    base_unlocked = catalog.resolve_effective_unlocked_ids(user.unlocked_book_ids)

    if allow_spoilers:
        effective_allowed = frozenset(b.id for b in catalog.all_books)
    elif requested_overrides:
        override_expanded = catalog.resolve_effective_unlocked_ids(requested_overrides)
        effective_allowed = base_unlocked | override_expanded
    else:
        effective_allowed = base_unlocked

    # If the reader asked exclusively about specific book(s)/arc(s) without naming
    # cross-book character anchors (e.g. "Who landed on the beach in the epilogue
    # of Book 11?"), scope allowed retrieval to those referenced books so we never
    # return unrelated earlier-arc hits when the target book is locked.
    search_allowed = (
        effective_allowed & referenced_books
        if referenced_books and not anchors
        else effective_allowed
    )

    # Fetch extra candidates before anchor filtering so top-limit stays full.
    fetch_limit = max(limit * 3, 15) if anchors else limit
    raw_hits = _query_allowed_hits(
        conn=conn,
        catalog=catalog,
        fts_query=fts_query,
        allowed_book_ids=search_allowed,
        base_unlocked_ids=base_unlocked,
        limit=fetch_limit,
    )
    if anchors:
        hits = tuple(h for h in raw_hits if hit_matches_anchors(h, anchors))[:limit]
    else:
        hits = raw_hits[:limit]

    # When an explicitly referenced book/arc IS unlocked (or just unsealed via the
    # 1.1s Spoiler Curtain) on a broad overview query like "What happens in Book 11?"
    # whose meta-tokens don't BM25-match passage text, fall back to that book's entries.
    if not hits and referenced_books and search_allowed and not anchors:
        hits = _query_entries_by_books(
            conn=conn,
            catalog=catalog,
            allowed_book_ids=search_allowed,
            base_unlocked_ids=base_unlocked,
            limit=limit,
        )

    # Metadata-only check for remaining locked books (never fetches locked content!).
    # When specific canon entities were named in the query, anchor the locked-book
    # peek to those entities so generic words ("sister", "fight", "mother") don't
    # trigger false-positive spoiler warnings in unrelated locked books.
    spoiler_warning: SpoilerWarning | None = None
    if user.spoiler_mode is SpoilerMode.WARN_AND_CONFIRM:
        populated_books = _populated_lore_book_ids(conn)
        warnable_referenced = referenced_books & populated_books
        # When the query explicitly targets specific book(s)/arc(s) with no separate
        # character anchor ("What happens in Book 11?", "What happens in Legends: Darkstalker?"),
        # warn ONLY on the referenced books that are still locked rather than fuzzy-matching
        # words like "happens" or title words across other locked books.
        if referenced_books and not anchors:
            explicit_only_locked = warnable_referenced - effective_allowed
            if explicit_only_locked:
                locked_books = tuple(
                    sorted(
                        (catalog.get(bid) for bid in explicit_only_locked),
                        key=lambda b: b.reading_order,
                    )
                )
                spoiler_warning = SpoilerWarning(
                    locked_books=locked_books,
                    locked_hit_count=len(locked_books),
                )
        else:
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

            explicit_locked_ids = warnable_referenced - effective_allowed
            if explicit_locked_ids:
                merged_ids = set(explicit_locked_ids)
                base_hits = 0
                if spoiler_warning is not None:
                    merged_ids.update(b.id for b in spoiler_warning.locked_books)
                    base_hits = spoiler_warning.locked_hit_count
                merged_books = tuple(
                    sorted(
                        (catalog.get(bid) for bid in merged_ids),
                        key=lambda b: b.reading_order,
                    )
                )
                spoiler_warning = SpoilerWarning(
                    locked_books=merged_books,
                    locked_hit_count=max(base_hits, len(merged_books)),
                )

    revealed_locked_ids = _canonicalize_override_book_ids(
        catalog,
        requested_overrides,
        base_unlocked,
        hits,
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
