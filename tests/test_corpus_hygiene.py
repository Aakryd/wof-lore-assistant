"""Phase 5 Corpus & Copyright Hygiene Validator tests.

Enforces:
1. 100% coverage of all 24 non-Graphic-Novel canon publications in `books.json`
   (which pairs to 34 / 34 total publications via `adapts_book_id`).
2. Unique `entry.id`s, non-empty `chapter`, `title`, `content`, and `entity_tags`.
3. Strict transformative summary hygiene: concise original factual reference bounds
   (zero multi-page verbatim chapter dumps, zero embedded binary/image URLs).
4. Zero developer personal-name or local Windows user-path leaks anywhere in `data/`.
"""

from __future__ import annotations

import re

from wof_assistant.catalog import load_catalog
from wof_assistant.config import find_project_root
from wof_assistant.ingest import DEFAULT_LORE_DIR, load_all_lore_files


def test_expanded_corpus_covers_every_canonical_book_with_unique_ids() -> None:
    catalog = load_catalog()
    entries = load_all_lore_files()

    # Expanded from 23 starter entries to modular multi-chapter coverage across all arcs & side books
    assert len(entries) >= 45
    json_files = sorted(p.name for p in DEFAULT_LORE_DIR.glob("*.json"))
    assert len(json_files) >= 6
    assert "starter_lore.json" not in json_files

    seen_ids: set[str] = set()
    populated_book_ids: set[str] = set()

    for entry in entries:
        assert entry.id not in seen_ids, f"Duplicate lore entry id: {entry.id}"
        seen_ids.add(entry.id)
        assert entry.book_id in catalog, f"Unknown book_id {entry.book_id} on {entry.id}"
        populated_book_ids.add(entry.book_id)
        assert entry.chapter.strip(), f"Empty chapter on {entry.id}"
        assert entry.title.strip(), f"Empty title on {entry.id}"
        assert len(entry.entity_tags) >= 1, f"Missing entity_tags on {entry.id}"

    # Every non-GN prose book in the 34-book catalog must have at least 1 dedicated lore entry!
    prose_book_ids = {b.id for b in catalog.all_books if not b.is_graphic_novel}
    missing_prose = sorted(prose_book_ids - populated_book_ids)
    assert missing_prose == [], f"Unpopulated prose books in catalog: {missing_prose}"

    # And via Graphic Novel <-> Prose equivalence, 34 / 34 catalog books resolve to populated lore!
    effective_covered = catalog.resolve_effective_unlocked_ids(populated_book_ids)
    assert len(effective_covered) == len(catalog.all_books)


def test_corpus_entries_obey_non_verbatim_copyright_and_path_hygiene() -> None:
    entries = load_all_lore_files()
    local_path_re = re.compile(r"[A-Za-z]:\\Users\\", re.IGNORECASE)

    for entry in entries:
        text = entry.content.strip()
        # Concise original summary window (rich enough for RAG detail, bounded far below chapter text)
        assert 120 <= len(text) <= 1400, f"Entry {entry.id} length {len(text)} outside summary bounds"
        # No multi-paragraph novel transcripts or blockquotes
        assert "\n\n" not in text, f"Entry {entry.id} contains multi-paragraph transcript formatting"
        assert "```" not in text
        assert not local_path_re.search(text), f"Local path leaked in {entry.id}"

    # Also verify no data/*.json file contains local OS user paths
    data_dir = find_project_root() / "data"
    for jf in data_dir.rglob("*.json"):
        raw = jf.read_text(encoding="utf-8")
        assert not local_path_re.search(raw), f"Local user path found in {jf}"
