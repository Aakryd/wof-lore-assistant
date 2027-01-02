"""SQLite-backed vector store and exact cosine similarity math.

For an EE graduate, vector search is familiar linear algebra:
- Every lore passage and user query becomes a vector in R^d (e.g., d = 768).
- We L2-normalize vectors on storage (`v / ||v||_2`), so cosine similarity
  reduces directly to the inner (dot) product: cos(theta) = a . b.
- Storing vectors in the SAME SQLite database as `lore_entries` guarantees
  atomic foreign-key integrity and deterministic SQL pre-filtering BEFORE
  similarity scoring—so locked-book text never enters memory during safe search.
"""

from __future__ import annotations

import array
import hashlib
import json
import math
import sqlite3
from collections.abc import Sequence

from wof_assistant.catalog import BookCatalog
from wof_assistant.models import LoreEntry, LoreHit, LLMServiceError
from wof_assistant.providers import EmbeddingProvider


def l2_normalize(vector: Sequence[float]) -> list[float]:
    """Scale a vector to unit L2 norm (returns zeros unchanged if norm == 0)."""
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0.0:
        return [0.0 for _ in vector]
    return [float(x) / norm for x in vector]


def dot_product(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute the inner product of two equal-length vectors."""
    if len(a) != len(b):
        raise ValueError(f"Vector dimension mismatch: {len(a)} vs {len(b)}")
    return float(sum(x * y for x, y in zip(a, b)))


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute cosine similarity in [-1.0, 1.0] for any two non-zero vectors."""
    if len(a) != len(b):
        raise ValueError(f"Vector dimension mismatch: {len(a)} vs {len(b)}")
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot_product(a, b) / (norm_a * norm_b)


def pack_vector(vector: Sequence[float]) -> bytes:
    """Pack a sequence of floats into compact IEEE-754 float32 bytes."""
    return array.array("f", vector).tobytes()


def unpack_vector(blob: bytes) -> array.array[float]:
    """Unpack float32 bytes back into an array of floats."""
    arr: array.array[float] = array.array("f")
    arr.frombytes(blob)
    return arr


def format_entry_for_embedding(title: str, content: str, entity_tags_text: str) -> str:
    """Build the canonical text representation embedded for a lore entry."""
    return f"{title}\nTags: {entity_tags_text}\n{content}"


def compute_content_hash(text: str) -> str:
    """Stable SHA-256 hash used for incremental embedding updates."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sync_embeddings(
    conn: sqlite3.Connection,
    embedder: EmbeddingProvider,
    *,
    batch_size: int = 32,
) -> tuple[int, int]:
    """Incrementally embed any new, modified, or model-mismatched lore entries.

    Returns:
        (embedded_count, skipped_count)
    """
    rows = conn.execute(
        """
        SELECT
            le.id,
            le.title,
            le.content,
            le.entity_tags_text,
            emb.model_name AS existing_model,
            emb.dimensions AS existing_dimensions,
            emb.content_hash AS existing_hash
        FROM lore_entries AS le
        LEFT JOIN lore_embeddings AS emb ON emb.entry_id = le.id
        ORDER BY le.id
        """
    ).fetchall()

    to_embed: list[tuple[str, str, str]] = []  # (entry_id, text, content_hash)
    skipped = 0

    for row in rows:
        text = format_entry_for_embedding(
            row["title"], row["content"], row["entity_tags_text"]
        )
        content_hash = compute_content_hash(text)
        if (
            row["existing_model"] == embedder.model_name
            and row["existing_dimensions"] == embedder.dimensions
            and row["existing_hash"] == content_hash
        ):
            skipped += 1
            continue
        to_embed.append((row["id"], text, content_hash))

    embedded = 0
    for start in range(0, len(to_embed), batch_size):
        batch = to_embed[start : start + batch_size]
        texts = [item[1] for item in batch]
        raw_vectors = embedder.embed_documents(texts)
        if len(raw_vectors) != len(batch):
            raise LLMServiceError(
                f"Embedding batch count mismatch from {embedder.model_name}: "
                f"expected {len(batch)} vectors, received {len(raw_vectors)}."
            )
        expected_dim = len(raw_vectors[0]) if raw_vectors else 0
        if expected_dim <= 0 or any(len(vec) != expected_dim for vec in raw_vectors):
            raise LLMServiceError(
                f"Invalid or inconsistent vector dimensions returned by {embedder.model_name}."
            )

        with conn:
            conn.executemany(
                """
                INSERT INTO lore_embeddings (
                    entry_id, model_name, dimensions, content_hash, vector_blob
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(entry_id) DO UPDATE SET
                    model_name = excluded.model_name,
                    dimensions = excluded.dimensions,
                    content_hash = excluded.content_hash,
                    vector_blob = excluded.vector_blob,
                    updated_at = datetime('now')
                """,
                [
                    (
                        entry_id,
                        embedder.model_name,
                        len(vec),
                        content_hash,
                        pack_vector(l2_normalize(vec)),
                    )
                    for (entry_id, _, content_hash), vec in zip(batch, raw_vectors)
                ],
            )
        embedded += len(batch)

    return embedded, skipped


def vector_search_allowed(
    conn: sqlite3.Connection,
    catalog: BookCatalog,
    query_vector: Sequence[float],
    allowed_book_ids: frozenset[str],
    base_unlocked_ids: frozenset[str],
    *,
    model_name: str,
    limit: int = 10,
    min_score: float = 0.25,
) -> tuple[LoreHit, ...]:
    """Score lore entries from ALLOWED books only using exact cosine similarity."""
    if not allowed_book_ids:
        return ()

    unit_query = l2_normalize(query_vector)
    query_dim = len(unit_query)
    placeholders = ", ".join("?" for _ in allowed_book_ids)
    sql = f"""
        SELECT
            le.id,
            le.book_id,
            le.chapter,
            le.title,
            le.content,
            le.entity_tags_json,
            emb.vector_blob
        FROM lore_entries AS le
        JOIN lore_embeddings AS emb ON emb.entry_id = le.id
        WHERE emb.model_name = ?
          AND emb.dimensions = ?
          AND le.book_id IN ({placeholders})
    """
    rows = conn.execute(sql, [model_name, query_dim, *sorted(allowed_book_ids)]).fetchall()

    scored: list[LoreHit] = []
    for row in rows:
        doc_vec = unpack_vector(row["vector_blob"])
        if len(doc_vec) != query_dim:
            continue
        score = dot_product(unit_query, doc_vec)
        if score < min_score:
            continue
        entry = LoreEntry(
            id=row["id"],
            book_id=row["book_id"],
            chapter=row["chapter"],
            title=row["title"],
            content=row["content"],
            entity_tags=tuple(json.loads(row["entity_tags_json"])),
        )
        scored.append(
            LoreHit(
                entry=entry,
                book=catalog.get(entry.book_id),
                score=score,
                is_spoiler=(entry.book_id not in base_unlocked_ids),
            )
        )

    scored.sort(key=lambda hit: hit.score, reverse=True)
    return tuple(scored[:limit])


def vector_peek_locked_books(
    conn: sqlite3.Connection,
    query_vector: Sequence[float],
    excluded_book_ids: frozenset[str],
    *,
    model_name: str,
    min_spoiler_similarity: float = 0.55,
) -> dict[str, int]:
    """Metadata-only semantic peek for locked books.

    Selects ONLY `book_id` and `vector_blob` (never title/content text!) and
    returns `{book_id: match_count}` for locked entries whose cosine similarity
    exceeds `min_spoiler_similarity`.
    """
    unit_query = l2_normalize(query_vector)
    query_dim = len(unit_query)
    if excluded_book_ids:
        placeholders = ", ".join("?" for _ in excluded_book_ids)
        sql = f"""
            SELECT le.book_id, emb.vector_blob
            FROM lore_entries AS le
            JOIN lore_embeddings AS emb ON emb.entry_id = le.id
            WHERE emb.model_name = ?
              AND emb.dimensions = ?
              AND le.book_id NOT IN ({placeholders})
        """
        params: list[object] = [model_name, query_dim, *sorted(excluded_book_ids)]
    else:
        sql = """
            SELECT le.book_id, emb.vector_blob
            FROM lore_entries AS le
            JOIN lore_embeddings AS emb ON emb.entry_id = le.id
            WHERE emb.model_name = ?
              AND emb.dimensions = ?
        """
        params = [model_name, query_dim]

    rows = conn.execute(sql, params).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        doc_vec = unpack_vector(row["vector_blob"])
        if len(doc_vec) != query_dim:
            continue
        if dot_product(unit_query, doc_vec) >= min_spoiler_similarity:
            book_id = str(row["book_id"])
            counts[book_id] = counts.get(book_id, 0) + 1
    return counts
