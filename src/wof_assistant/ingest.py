"""Lore dataset loader and database bootstrap / ingestion helpers.

Scaling up to all 16+ books is designed to be data-driven: drop additional
book-scoped JSON files into `data/lore/` and re-run ingestion.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from wof_assistant.catalog import BookCatalog, load_catalog
from wof_assistant.config import find_project_root
from wof_assistant.db import init_db
from wof_assistant.models import LoreEntry
from wof_assistant.repository import sync_catalog, upsert_lore_entries

DEFAULT_LORE_DIR = find_project_root() / "data" / "lore"


def load_lore_file(path: Path) -> list[LoreEntry]:
    """Parse a JSON lore file into validated LoreEntry objects."""
    raw_items = json.loads(path.read_text(encoding="utf-8"))
    return [
        LoreEntry(
            id=item["id"],
            book_id=item["book_id"],
            chapter=item["chapter"],
            title=item["title"],
            content=item["content"],
            entity_tags=tuple(item.get("entity_tags", ())),
        )
        for item in raw_items
    ]


def load_all_lore_files(lore_dir: Path | None = None) -> list[LoreEntry]:
    """Load every `*.json` lore file from the lore directory in deterministic order."""
    target_dir = lore_dir or DEFAULT_LORE_DIR
    entries: list[LoreEntry] = []
    for json_file in sorted(target_dir.glob("*.json")):
        entries.extend(load_lore_file(json_file))
    return entries


def bootstrap_database(
    conn: sqlite3.Connection,
    *,
    catalog: BookCatalog | None = None,
    lore_dir: Path | None = None,
) -> tuple[BookCatalog, int, int]:
    """Initialize schema, sync the canonical book catalog, and ingest all lore JSONs.

    Returns:
        (catalog, books_synced_count, lore_entries_ingested_count)
    """
    active_catalog = catalog or load_catalog()
    init_db(conn)
    books_count = sync_catalog(conn, active_catalog)
    entries = load_all_lore_files(lore_dir)
    lore_count = upsert_lore_entries(conn, active_catalog, entries)
    if entries:
        keep_ids = [e.id for e in entries]
        placeholders = ", ".join("?" for _ in keep_ids)
        with conn:
            conn.execute(
                f"DELETE FROM lore_entries WHERE id NOT IN ({placeholders})",
                keep_ids,
            )
    return active_catalog, books_count, lore_count
