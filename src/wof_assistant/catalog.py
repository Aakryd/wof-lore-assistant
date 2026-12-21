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
