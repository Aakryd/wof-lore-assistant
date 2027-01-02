"""Hybrid retrieval combining BM25 keyword search and Vector Cosine Similarity.

Why Hybrid Search?
- Keyword search (SQLite FTS5 / BM25) shines on exact proper nouns like
  "Stonemover", "Qibli", or "Pyrrhia".
- Semantic vector search shines on conceptual questions like
  "Which dragon burns everything she touches?" -> Peril's firescales.
- Reciprocal Rank Fusion (RRF) merges both ranked lists cleanly without needing
  to calibrate BM25 scores against cosine similarities:

      RRF(doc) = sum( 1 / (k + rank_i(doc)) )   with k = 60
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence

from wof_assistant.catalog import BookCatalog
from wof_assistant.models import (
    LoreHit,
    SearchResult,
    SpoilerMode,
    SpoilerPolicyError,
    SpoilerWarning,
)
from wof_assistant.providers import EmbeddingProvider
from wof_assistant.repository import get_user
from wof_assistant.search import (
    _canonicalize_override_book_ids,
    _strip_referenced_book_titles,
    build_fts_query,
    extract_entity_anchors,
    extract_referenced_book_ids,
    hit_matches_anchors,
    search_lore,
)
from wof_assistant.vectors import vector_peek_locked_books, vector_search_allowed


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[LoreHit]],
    *,
    k: int = 60,
    limit: int = 5,
) -> tuple[LoreHit, ...]:
    """Fuse multiple ranked LoreHit lists into one deduplicated ranking using RRF."""
    if limit <= 0:
        return ()
    rrf_scores: dict[str, float] = {}
    best_hit: dict[str, LoreHit] = {}

    for hit_list in ranked_lists:
        for rank_idx, hit in enumerate(hit_list, start=1):
            entry_id = hit.entry.id
            rrf_scores[entry_id] = rrf_scores.get(entry_id, 0.0) + (1.0 / (k + rank_idx))
            if entry_id not in best_hit:
                best_hit[entry_id] = hit

    ordered_ids = sorted(
        rrf_scores.keys(),
        key=lambda eid: (-rrf_scores[eid], best_hit[eid].book.reading_order, eid),
    )

    fused: list[LoreHit] = []
    for entry_id in ordered_ids[:limit]:
        base = best_hit[entry_id]
        fused.append(
            LoreHit(
                entry=base.entry,
                book=base.book,
                score=rrf_scores[entry_id],
                is_spoiler=base.is_spoiler,
            )
        )
    return tuple(fused)


def hybrid_search_lore(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    query: str,
    user_id: str,
    embedder: EmbeddingProvider,
    *,
    allow_spoilers: bool = False,
    override_book_ids: Iterable[str] | None = None,
    limit: int = 5,
    candidate_limit: int = 10,
    min_vector_score: float = 0.25,
    min_spoiler_similarity: float = 0.68,
    rrf_k: int = 60,
) -> SearchResult:
    """Run Spoiler-Safe Hybrid Search (BM25 + Semantic Vectors fused via RRF).

    Maintains every Phase 1 Spoiler Shield invariant:
    - Safe retrieval queries ONLY allowed books (in both FTS5 and SQL vector store).
    - Locked-book peeking merges metadata-only signals from BM25 and high-confidence
      vector similarity—never exposing locked lore text.
    - One-time overrides never mutate the user's saved profile.
    - STRICT-mode users raise `SpoilerPolicyError` on override attempts and never
      receive spoiler warnings.
    """
    user = get_user(conn, user_id)
    requested_overrides = frozenset(override_book_ids or ())
    is_override_request = allow_spoilers or bool(requested_overrides)

    if is_override_request and user.spoiler_mode is SpoilerMode.STRICT:
        raise SpoilerPolicyError(
            f"User {user_id!r} is in STRICT spoiler mode; spoiler overrides are disabled."
        )

    if limit <= 0 or not query.strip() or not build_fts_query(query):
        return SearchResult(
            query=query,
            hits=(),
            spoiler_warning=None,
            used_spoiler_override=is_override_request,
        )

    # 1. Keyword (BM25) retrieval + keyword locked-book peek
    keyword_result = search_lore(
        conn,
        catalog,
        query,
        user_id,
        allow_spoilers=allow_spoilers,
        override_book_ids=requested_overrides,
        limit=candidate_limit,
    )

    # 2. Resolve allowed vs base unlocked books identically to search_lore
    base_unlocked = catalog.resolve_effective_unlocked_ids(user.unlocked_book_ids)
    if allow_spoilers:
        effective_allowed = frozenset(b.id for b in catalog.all_books)
    elif requested_overrides:
        effective_allowed = base_unlocked | catalog.resolve_effective_unlocked_ids(
            requested_overrides
        )
    else:
        effective_allowed = base_unlocked

    # 3. Semantic vector retrieval (SQL pre-filtered to effective_allowed, or
    # scoped to explicitly referenced books when no character anchors are present)
    referenced_books = extract_referenced_book_ids(conn, catalog, query)
    anchor_source = (
        _strip_referenced_book_titles(catalog, query) if referenced_books else query
    )
    anchors = extract_entity_anchors(conn, anchor_source)
    search_allowed = (
        effective_allowed & referenced_books
        if referenced_books and not anchors
        else effective_allowed
    )
    query_vector = embedder.embed_query(query)
    raw_vector_hits = vector_search_allowed(
        conn,
        catalog,
        query_vector,
        search_allowed,
        base_unlocked,
        model_name=embedder.model_name,
        limit=max(candidate_limit * 2, 15) if anchors else candidate_limit,
        min_score=min_vector_score,
    )
    if anchors:
        vector_hits = tuple(
            h for h in raw_vector_hits if hit_matches_anchors(h, anchors)
        )[:candidate_limit]
    else:
        vector_hits = raw_vector_hits[:candidate_limit]

    # 4. Fuse ranked lists via Reciprocal Rank Fusion
    fused_hits = reciprocal_rank_fusion(
        [keyword_result.hits, vector_hits],
        k=rrf_k,
        limit=limit,
    )

    # 5. Merge metadata-only locked-book spoiler signals.
    # When the query names explicit canon entities (e.g. "Turtle" or "Darkstalker"),
    # `keyword_result.spoiler_warning` is already entity-anchored so unrelated
    # locked books cannot false-alarm via broad franchise cosine similarity.
    # When no entities are named (paraphrased conceptual queries), also include
    # high-confidence semantic vector peeks.
    spoiler_warning: SpoilerWarning | None = None
    if user.spoiler_mode is SpoilerMode.WARN_AND_CONFIRM:
        locked_counts: dict[str, int] = {}
        if keyword_result.spoiler_warning is not None:
            for book in keyword_result.spoiler_warning.locked_books:
                locked_counts[book.id] = locked_counts.get(book.id, 0) + 1

        vec_locked: dict[str, int] = {}
        if not anchors and not referenced_books:
            vec_locked = vector_peek_locked_books(
                conn,
                query_vector,
                effective_allowed,
                model_name=embedder.model_name,
                min_spoiler_similarity=min_spoiler_similarity,
            )
            for book_id, count in vec_locked.items():
                locked_counts[book_id] = max(locked_counts.get(book_id, 0), count)

        if locked_counts:
            locked_books = tuple(
                sorted(
                    (catalog.get(bid) for bid in locked_counts),
                    key=lambda b: b.reading_order,
                )
            )
            kw_total = (
                keyword_result.spoiler_warning.locked_hit_count
                if keyword_result.spoiler_warning is not None
                else 0
            )
            vec_total = sum(vec_locked.values())
            spoiler_warning = SpoilerWarning(
                locked_books=locked_books,
                locked_hit_count=max(kw_total, vec_total, len(locked_books)),
            )

    revealed_locked_ids = _canonicalize_override_book_ids(
        catalog,
        requested_overrides,
        base_unlocked,
        fused_hits,
    )

    return SearchResult(
        query=query,
        hits=fused_hits,
        spoiler_warning=spoiler_warning,
        used_spoiler_override=is_override_request,
        overridden_book_ids=revealed_locked_ids,
    )
