"""Phase 2 tests: vector math, incremental SQLite embedding sync, and Hybrid Search (RRF)."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Sequence

import pytest

from wof_assistant.catalog import BookCatalog
from wof_assistant.db import get_connection
from wof_assistant.hybrid_search import hybrid_search_lore, reciprocal_rank_fusion
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import SpoilerMode, SpoilerPolicyError
from wof_assistant.providers import LocalHashEmbeddingProvider
from wof_assistant.repository import count_lore_entries, create_user, get_user
from wof_assistant.vectors import (
    cosine_similarity,
    l2_normalize,
    pack_vector,
    sync_embeddings,
    unpack_vector,
)


class SemanticStubEmbedder:
    """Deterministic concept embedder used to verify true semantic retrieval offline.

    Maps distinct Wings of Fire concepts onto orthogonal basis axes in R^4 so
    paraphrased queries (with zero keyword overlap) still achieve high cosine
    similarity with their matching lore passages.
    """

    @property
    def model_name(self) -> str:
        return "test-semantic-stub:4"

    @property
    def dimensions(self) -> int:
        return 4

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)

    def _encode(self, text: str) -> list[float]:
        lower = text.lower()
        # Axis 0: firescales / scorching touch
        ax0 = 1.0 if any(k in lower for k in ("firescales", "scorching touch", "melts")) else 0.0
        # Axis 1: aquatic / glowing underwater stripes
        ax1 = 1.0 if any(k in lower for k in ("bioluminescent", "glowing underwater")) else 0.0
        # Axis 2: Peacemaker / enchanted strawberry transformation (Book 10)
        ax2 = 1.0 if any(k in lower for k in ("peacemaker", "magical berry", "carefree infant")) else 0.0
        # Axis 3: fallback baseline
        ax3 = 0.05 if (ax0 + ax1 + ax2) == 0.0 else 0.0
        return [ax0, ax1, ax2, ax3]


@pytest.fixture()
def seeded_db() -> tuple[sqlite3.Connection, BookCatalog]:
    conn = get_connection(":memory:")
    catalog, _, _ = bootstrap_database(conn)
    yield conn, catalog
    conn.close()


def test_vector_math_and_float32_packing() -> None:
    unit = l2_normalize([3.0, 4.0])
    assert math.isclose(unit[0], 0.6, rel_tol=1e-6)
    assert math.isclose(unit[1], 0.8, rel_tol=1e-6)

    assert math.isclose(cosine_similarity([1.0, 0.0], [1.0, 0.0]), 1.0, rel_tol=1e-6)
    assert math.isclose(cosine_similarity([1.0, 0.0], [0.0, 1.0]), 0.0, abs_tol=1e-6)
    assert math.isclose(cosine_similarity([1.0, 0.0], [-1.0, 0.0]), -1.0, rel_tol=1e-6)

    blob = pack_vector([0.25, -0.5, 0.75])
    restored = list(unpack_vector(blob))
    assert restored == pytest.approx([0.25, -0.5, 0.75], abs=1e-6)

    with pytest.raises(ValueError, match="dimension mismatch"):
        cosine_similarity([1.0, 2.0], [1.0])


def test_incremental_embedding_sync_skips_unchanged_and_reembeds_on_model_change(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, _ = seeded_db
    total_lore = count_lore_entries(conn)
    embedder_v1 = LocalHashEmbeddingProvider(dimensions=128)

    embedded_1, skipped_1 = sync_embeddings(conn, embedder_v1)
    assert embedded_1 == total_lore
    assert skipped_1 == 0

    # Running again with unchanged lore & same model skips every single entry
    embedded_2, skipped_2 = sync_embeddings(conn, embedder_v1)
    assert embedded_2 == 0
    assert skipped_2 == total_lore

    # Switching models automatically re-embeds all entries
    embedder_v2 = LocalHashEmbeddingProvider(dimensions=64)
    embedded_3, skipped_3 = sync_embeddings(conn, embedder_v2)
    assert embedded_3 == total_lore
    assert skipped_3 == 0


def test_hybrid_search_finds_conceptual_query_without_keyword_overlap(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    embedder = SemanticStubEmbedder()
    sync_embeddings(conn, embedder)
    create_user(conn, catalog, "u_b1", "Book 1 Reader", unlocked_book_ids=["main_01"])

    # Notice: "scorching touch" and "melts" do NOT appear in b01_peril_scarlet_arena,
    # so keyword BM25 misses—semantic vector search retrieves it cleanly!
    result = hybrid_search_lore(
        conn,
        catalog,
        "Which dragon melts things with a scorching touch?",
        "u_b1",
        embedder,
    )

    assert len(result.hits) >= 1
    assert result.hits[0].entry.id == "b01_peril_scarlet_arena"
    assert result.hits[0].is_spoiler is False


def test_hybrid_search_semantic_spoiler_peek_flags_locked_book_without_leaking(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    embedder = SemanticStubEmbedder()
    sync_embeddings(conn, embedder)
    create_user(conn, catalog, "u_b1", "Book 1 Reader", unlocked_book_ids=["main_01"])

    # Paraphrased Book 10 spoiler query with zero keyword overlap in Book 1 or Book 10
    result = hybrid_search_lore(
        conn,
        catalog,
        "Who becomes a carefree infant from a magical berry?",
        "u_b1",
        embedder,
    )

    assert result.hits == ()
    assert result.spoiler_warning is not None
    locked_ids = [b.id for b in result.spoiler_warning.locked_books]
    assert "main_10" in locked_ids

    # One-time override unlocks Book 10 for this query without changing saved progress
    revealed = hybrid_search_lore(
        conn,
        catalog,
        "Who becomes a carefree infant from a magical berry?",
        "u_b1",
        embedder,
        override_book_ids=["main_10"],
    )
    assert revealed.used_spoiler_override is True
    assert any(h.entry.id == "b10_qibli_darkstalker_peacemaker" and h.is_spoiler for h in revealed.hits)
    assert get_user(conn, "u_b1").unlocked_book_ids == frozenset({"main_01"})


def test_hybrid_search_enforces_strict_mode(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    embedder = SemanticStubEmbedder()
    sync_embeddings(conn, embedder)
    create_user(
        conn,
        catalog,
        "u_strict",
        "Strict Reader",
        unlocked_book_ids=["main_01"],
        spoiler_mode=SpoilerMode.STRICT,
    )

    safe = hybrid_search_lore(
        conn,
        catalog,
        "magical berry carefree infant",
        "u_strict",
        embedder,
    )
    assert safe.hits == ()
    assert safe.spoiler_warning is None

    with pytest.raises(SpoilerPolicyError):
        hybrid_search_lore(
            conn,
            catalog,
            "magical berry carefree infant",
            "u_strict",
            embedder,
            allow_spoilers=True,
        )


def test_rrf_boosts_documents_appearing_in_both_rankers(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    embedder = LocalHashEmbeddingProvider(dimensions=128)
    sync_embeddings(conn, embedder)
    create_user(conn, catalog, "u_all", "All Books", unlocked_book_ids=[b.id for b in catalog.all_books])

    result = hybrid_search_lore(conn, catalog, "Clay bloodred egg fireproof", "u_all", embedder)
    assert len(result.hits) >= 2
    # Manually verify RRF ranks an entry in both lists above a single-list entry
    first = result.hits[0]
    second = result.hits[1]
    fused = reciprocal_rank_fusion([[second, first], [first]], k=60, limit=2)
    assert fused[0].entry.id == first.entry.id
