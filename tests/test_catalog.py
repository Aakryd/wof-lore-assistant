"""Tests for the canonical Wings of Fire book catalog."""

from __future__ import annotations

import pytest

from wof_assistant.catalog import BookCatalog, load_catalog
from wof_assistant.models import Book, SeriesGroup


def test_catalog_contains_full_wings_of_fire_scope() -> None:
    catalog = load_catalog()

    # Main arcs 1-4 including Book 16: The Hybrid Prince
    for num in range(1, 17):
        book_id = f"main_{num:02d}"
        assert book_id in catalog
        assert catalog.get(book_id).book_number == num

    assert catalog.get("main_16").title == "The Hybrid Prince"
    assert catalog.get("main_16").series_group is SeriesGroup.ARC_4

    # Legends, Winglets, Guide, and Graphic Novels
    assert "legends_darkstalker" in catalog
    assert "legends_dragonslayer" in catalog
    assert "winglets_05_hero" in catalog
    assert "guide_dragon_world" in catalog
    assert "gn_01" in catalog
    assert "gn_legends_darkstalker" in catalog


def test_up_to_main_book_helper() -> None:
    catalog = load_catalog()
    arc1 = catalog.up_to_main_book(5)
    assert arc1 == frozenset({"main_01", "main_02", "main_03", "main_04", "main_05"})


def test_main_arcs_preset_excludes_legends_winglets_and_guide() -> None:
    catalog = load_catalog()
    main_only = catalog.preset_book_ids("main_arcs_all")

    assert len(main_only) == 16
    assert "main_01" in main_only
    assert "main_16" in main_only
    assert "legends_darkstalker" not in main_only
    assert "legends_dragonslayer" not in main_only
    assert "winglets_02_assassin" not in main_only
    assert "guide_dragon_world" not in main_only

    effective = catalog.resolve_effective_unlocked_ids(main_only)
    assert "legends_darkstalker" not in effective
    assert "gn_legends_darkstalker" not in effective


def test_graphic_novel_and_prose_unlock_equivalence() -> None:
    catalog = load_catalog()

    # Unlocking Graphic Novel 1 unlocks prose Book 1
    from_gn = catalog.resolve_effective_unlocked_ids(["gn_01", "gn_legends_darkstalker"])
    assert "main_01" in from_gn
    assert "legends_darkstalker" in from_gn

    # Unlocking prose Book 1 also covers Graphic Novel 1
    from_prose = catalog.resolve_effective_unlocked_ids(["main_01"])
    assert "gn_01" in from_prose


def test_catalog_rejects_broken_adaptation_link() -> None:
    bad_book = Book(
        id="gn_99",
        title="Ghost Graphic Novel",
        series_group=SeriesGroup.GRAPHIC_NOVEL,
        book_number=99,
        release_year=2099,
        pov_character=None,
        reading_order=999,
        adapts_book_id="main_99_missing",
    )
    with pytest.raises(ValueError, match="adapts unknown book"):
        BookCatalog([bad_book])
