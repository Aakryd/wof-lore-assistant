"""Canonical Wings of Fire book catalog loader and Spoiler Shield helpers."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from wof_assistant.config import find_project_root
from wof_assistant.models import Book, SeriesGroup

DEFAULT_CATALOG_PATH = find_project_root() / "data" / "catalog" / "books.json"


class BookCatalog:
    """In-memory index of all canonical Wings of Fire books.

    Handles both prose editions and Graphic Novel adaptations so unlocking
    either format cleanly resolves its equivalent lore scope.
    """

    def __init__(self, books: Iterable[Book]) -> None:
        ordered = sorted(books, key=lambda b: b.reading_order)
        self._books: tuple[Book, ...] = tuple(ordered)
        self._by_id: dict[str, Book] = {}
        for book in self._books:
            if book.id in self._by_id:
                raise ValueError(f"Duplicate book id in catalog: {book.id!r}")
            self._by_id[book.id] = book

        # Validate adaptation links (every graphic novel must point to a real prose book).
        for book in self._books:
            if book.adapts_book_id is not None and book.adapts_book_id not in self._by_id:
                raise ValueError(
                    f"Book {book.id!r} adapts unknown book {book.adapts_book_id!r}"
                )

        # Reverse index: prose_book_id -> list of graphic novel IDs that adapt it.
        self._adaptations_of: dict[str, tuple[str, ...]] = {}
        temp_map: dict[str, list[str]] = {}
        for book in self._books:
            if book.adapts_book_id:
                temp_map.setdefault(book.adapts_book_id, []).append(book.id)
        self._adaptations_of = {k: tuple(v) for k, v in temp_map.items()}

    @property
    def all_books(self) -> tuple[Book, ...]:
        return self._books

    def get(self, book_id: str) -> Book:
        try:
            return self._by_id[book_id]
        except KeyError as exc:
            raise KeyError(f"Unknown book id: {book_id!r}") from exc

    def __contains__(self, book_id: str) -> bool:
        return book_id in self._by_id

    def by_group(self, group: SeriesGroup) -> tuple[Book, ...]:
        return tuple(b for b in self._books if b.series_group is group)

    def up_to_main_book(self, max_book_number: int) -> frozenset[str]:
        """Return IDs of main-series books 1..max_book_number."""
        main_groups = {
            SeriesGroup.ARC_1,
            SeriesGroup.ARC_2,
            SeriesGroup.ARC_3,
            SeriesGroup.ARC_4,
        }
        return frozenset(
            b.id
            for b in self._books
            if b.series_group in main_groups
            and b.book_number is not None
            and b.book_number <= max_book_number
        )

    def main_arcs(self, arcs: Iterable[int] = (1, 2, 3, 4)) -> frozenset[str]:
        """Return IDs for the specified main-series arcs only (excluding Legends/Winglets/Guide)."""
        arc_groups = {
            1: SeriesGroup.ARC_1,
            2: SeriesGroup.ARC_2,
            3: SeriesGroup.ARC_3,
            4: SeriesGroup.ARC_4,
        }
        selected_groups: set[SeriesGroup] = set()
        for arc in arcs:
            if arc not in arc_groups:
                raise ValueError(f"Unsupported arc number: {arc!r}. Choose from 1, 2, 3, 4.")
            selected_groups.add(arc_groups[arc])
        return frozenset(b.id for b in self._books if b.series_group in selected_groups)

    def list_presets(self) -> tuple[tuple[str, str], ...]:
        """Return `(preset_key, human_label)` pairs for common reading progress milestones."""
        return (
            ("empty", "Start Empty (0 books)"),
            ("book_1", "Book 1 Only (The Dragonet Prophecy)"),
            ("arc_1", "Main Arc 1 Only (Books 1-5)"),
            ("arc_1_2", "Main Arcs 1-2 Only (Books 1-10)"),
            ("arc_1_3", "Main Arcs 1-3 Only (Books 1-15)"),
            ("main_arcs_all", "All Main Arcs 1-4 Only (Books 1-16, no Legends/Winglets/Guide)"),
            ("graphic_novels_arc1", "Graphic Novels 1-5 Only"),
            ("all_books", "All Books (Main Arcs + Legends + Winglets + Guide + GNs)"),
        )

    def preset_book_ids(self, preset_key: str) -> frozenset[str]:
        """Resolve a named reading-progress preset to its canonical book IDs."""
        presets: dict[str, frozenset[str]] = {
            "empty": frozenset(),
            "book_1": frozenset({"main_01"}),
            "arc_1": self.main_arcs((1,)),
            "arc_1_2": self.main_arcs((1, 2)),
            "arc_1_3": self.main_arcs((1, 2, 3)),
            "main_arcs_all": self.main_arcs((1, 2, 3, 4)),
            "graphic_novels_arc1": frozenset({"gn_01", "gn_02", "gn_03", "gn_04", "gn_05"}),
            "all_books": frozenset(b.id for b in self._books),
        }
        try:
            return presets[preset_key]
        except KeyError as exc:
            valid = ", ".join(presets)
            raise ValueError(f"Unknown preset {preset_key!r}. Choose from: {valid}") from exc

    def summarize_unlocked_books(self, unlocked_ids: Iterable[str]) -> str:
        """Generate a concise human-readable summary for a custom profile's book set."""
        selected = frozenset(unlocked_ids)
        if not selected:
            return "No books unlocked yet"
        if selected == frozenset(b.id for b in self._books):
            return "Complete catalog unlocked (all 34 entries)"

        parts: list[str] = []
        arc_labels = [
            (1, SeriesGroup.ARC_1, "Arc 1"),
            (2, SeriesGroup.ARC_2, "Arc 2"),
            (3, SeriesGroup.ARC_3, "Arc 3"),
            (4, SeriesGroup.ARC_4, "Arc 4"),
        ]
        full_arcs: list[int] = []
        partial_main = 0
        for num, grp, _ in arc_labels:
            grp_ids = {b.id for b in self.by_group(grp)}
            hit_count = len(selected & grp_ids)
            if grp_ids and hit_count == len(grp_ids):
                full_arcs.append(num)
            else:
                partial_main += hit_count

        if full_arcs == [1, 2, 3, 4]:
            parts.append("Main Arcs 1-4")
        elif full_arcs:
            parts.append("Arc " + ", ".join(str(n) for n in full_arcs))
        if partial_main:
            parts.append(f"{partial_main} main book(s)")

        extra_groups = [
            (SeriesGroup.LEGENDS, "Legend", "Legends"),
            (SeriesGroup.WINGLETS, "Winglet", "Winglets"),
            (SeriesGroup.GUIDE, "Guide", "Guide"),
            (SeriesGroup.GRAPHIC_NOVEL, "GN", "GNs"),
        ]
        for grp, singular, plural in extra_groups:
            cnt = len(selected & {b.id for b in self.by_group(grp)})
            if cnt == 1:
                parts.append(f"1 {singular}")
            elif cnt > 1:
                parts.append(f"{cnt} {plural}")

        return " + ".join(parts) if parts else f"{len(selected)} book(s) unlocked"

    def resolve_effective_unlocked_ids(self, raw_unlocked_ids: Iterable[str]) -> frozenset[str]:
        """Expand unlocked IDs across Graphic Novel <-> Prose equivalences.

        If a user has read `gn_01` (The Dragonet Prophecy Graphic Novel), they
        have effectively unlocked `main_01` lore—and reading `main_01` likewise
        covers `gn_01`.
        """
        effective: set[str] = set()
        for book_id in raw_unlocked_ids:
            book = self.get(book_id)
            effective.add(book.id)
            if book.adapts_book_id:
                effective.add(book.adapts_book_id)
            for gn_id in self._adaptations_of.get(book.id, ()):
                effective.add(gn_id)
        return frozenset(effective)


def load_catalog(path: Path | None = None) -> BookCatalog:
    """Load the canonical book catalog from JSON."""
    target = path or DEFAULT_CATALOG_PATH
    raw_items = json.loads(target.read_text(encoding="utf-8"))
    books = [
        Book(
            id=item["id"],
            title=item["title"],
            series_group=SeriesGroup(item["series_group"]),
            book_number=item.get("book_number"),
            release_year=int(item["release_year"]),
            pov_character=item.get("pov_character"),
            reading_order=int(item["reading_order"]),
            adapts_book_id=item.get("adapts_book_id"),
        )
        for item in raw_items
    ]
    return BookCatalog(books)
