"""Tests for the SQLite + FTS5 Spoiler Shield and Opt-In Spoiler Reveal engine."""

from __future__ import annotations

import sqlite3

import pytest

from wof_assistant.catalog import BookCatalog
from wof_assistant.db import get_connection
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import SpoilerMode, SpoilerPolicyError
from wof_assistant.repository import create_user, delete_user, get_user, update_user_progress
from wof_assistant.search import build_fts_query, search_lore


@pytest.fixture()
def seeded_db() -> tuple[sqlite3.Connection, BookCatalog]:
    """Create a fresh in-memory SQLite DB populated with catalog + starter lore."""
    conn = get_connection(":memory:")
    catalog, _, _ = bootstrap_database(conn)
    yield conn, catalog
    conn.close()


def test_book1_reader_does_not_get_book5_sunny_spoilers(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(conn, catalog, "u_book1", "Book 1 Reader", unlocked_book_ids=["main_01"])

    result = search_lore(conn, catalog, "Tell me about Sunny's background", "u_book1")

    assert result.used_spoiler_override is False
    assert len(result.hits) == 1
    assert result.hits[0].entry.book_id == "main_01"
    assert result.hits[0].is_spoiler is False
    assert "Stonemover" not in result.hits[0].entry.content
    assert "Thorn" not in result.hits[0].entry.content

    # Metadata-only spoiler warning tells the reader Book 5 holds more info
    assert result.spoiler_warning is not None
    locked_ids = [b.id for b in result.spoiler_warning.locked_books]
    assert "main_05" in locked_ids


def test_book1_reader_asking_about_pantala_gets_shielded_warning_only(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(conn, catalog, "u_book1", "Book 1 Reader", unlocked_book_ids=["main_01"])

    result = search_lore(conn, catalog, "Who are the HiveWings on Pantala?", "u_book1")

    assert result.hits == ()
    assert result.spoiler_warning is not None
    locked_ids = [b.id for b in result.spoiler_warning.locked_books]
    assert "main_11" in locked_ids
    assert "main_12" in locked_ids


def test_book1_reader_asking_about_umber_flags_arc2_and_book16(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(conn, catalog, "u_book1", "Book 1 Reader", unlocked_book_ids=["main_01"])

    result = search_lore(conn, catalog, "What happens to Umber?", "u_book1")

    assert [h.entry.book_id for h in result.hits] == ["main_01"]
    assert result.spoiler_warning is not None
    locked_ids = [b.id for b in result.spoiler_warning.locked_books]
    assert "main_06" in locked_ids
    assert "main_16" in locked_ids


def test_graphic_novel_reader_unlocks_matching_prose_lore(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(
        conn,
        catalog,
        "u_gn",
        "Graphic Novel Reader",
        unlocked_book_ids=["gn_01", "gn_02", "gn_03", "gn_04", "gn_05"],
    )

    result = search_lore(conn, catalog, "Who are Sunny's parents Stonemover Thorn?", "u_gn")

    returned_book_ids = {h.entry.book_id for h in result.hits}
    assert "main_05" in returned_book_ids
    assert all(h.is_spoiler is False for h in result.hits)


def test_opt_in_spoiler_reveal_is_one_time_and_preserves_saved_progress(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(conn, catalog, "u_optin", "Curious Reader", unlocked_book_ids=["main_01"])

    # Step 1: Safe query flags main_05 as a locked book with more info
    initial = search_lore(conn, catalog, "Sunny", "u_optin")
    assert initial.spoiler_warning is not None
    assert "main_05" in [b.id for b in initial.spoiler_warning.locked_books]

    # Step 2: User explicitly accepts spoiling main_05 for THIS question only
    revealed = search_lore(
        conn,
        catalog,
        "Sunny",
        "u_optin",
        override_book_ids=["main_05"],
    )
    assert revealed.used_spoiler_override is True
    assert revealed.overridden_book_ids == ("main_05",)
    hits_by_book = {h.entry.book_id: h for h in revealed.hits}
    assert "main_01" in hits_by_book and hits_by_book["main_01"].is_spoiler is False
    assert "main_05" in hits_by_book and hits_by_book["main_05"].is_spoiler is True

    # Step 3: Saved user profile is completely untouched on subsequent queries!
    saved_profile = get_user(conn, "u_optin")
    assert saved_profile.unlocked_book_ids == frozenset({"main_01"})
    followup = search_lore(conn, catalog, "Sunny", "u_optin")
    assert [h.entry.book_id for h in followup.hits] == ["main_01"]


def test_allow_spoilers_all_books_override(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(conn, catalog, "u_book1", "Book 1 Reader", unlocked_book_ids=["main_01"])

    revealed = search_lore(
        conn,
        catalog,
        "Tell me about Darkstalker and Peacemaker",
        "u_book1",
        allow_spoilers=True,
        limit=10,
    )
    assert revealed.used_spoiler_override is True
    assert revealed.spoiler_warning is None
    revealed_books = {h.entry.book_id for h in revealed.hits}
    assert "legends_darkstalker" in revealed_books
    assert "main_10" in revealed_books
    assert all(h.is_spoiler is True for h in revealed.hits)


def test_strict_mode_hides_warnings_and_blocks_overrides(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(
        conn,
        catalog,
        "u_strict",
        "Strict Reader",
        unlocked_book_ids=["main_01"],
        spoiler_mode=SpoilerMode.STRICT,
    )

    safe_result = search_lore(conn, catalog, "Darkstalker", "u_strict")
    assert safe_result.hits == ()
    assert safe_result.spoiler_warning is None

    with pytest.raises(SpoilerPolicyError):
        search_lore(conn, catalog, "Darkstalker", "u_strict", allow_spoilers=True)

    with pytest.raises(SpoilerPolicyError):
        search_lore(
            conn,
            catalog,
            "Darkstalker",
            "u_strict",
            override_book_ids=["legends_darkstalker"],
        )


def test_updating_user_progress_unlocks_lore_permanently(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(conn, catalog, "u_prog", "Growing Reader", unlocked_book_ids=["main_01"])

    update_user_progress(conn, catalog, "u_prog", unlocked_book_ids=["main_01", "main_05"])
    result = search_lore(conn, catalog, "Stonemover", "u_prog")

    assert len(result.hits) == 1
    assert result.hits[0].entry.book_id == "main_05"
    assert result.hits[0].is_spoiler is False


def test_main_arcs_only_reader_still_shields_legends_and_winglets(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(
        conn,
        catalog,
        "u_main_only",
        "Main Arcs 1-4 Only",
        unlocked_book_ids=catalog.preset_book_ids("main_arcs_all"),
    )

    # Deathbringer's assassin training lives in Winglets #2: Assassin
    result = search_lore(conn, catalog, "Quickstrike Deathbringer assassin", "u_main_only")
    assert result.hits == ()
    assert result.spoiler_warning is not None
    assert [b.id for b in result.spoiler_warning.locked_books] == ["winglets_02_assassin"]

    # Deleting custom profile cascades cleanly
    assert delete_user(conn, "u_main_only") is True
    with pytest.raises(KeyError):
        get_user(conn, "u_main_only")


def test_turtle_fight_query_on_main_arcs_emits_no_false_positive_side_book_warnings(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(
        conn,
        catalog,
        "u_main_only",
        "Main Arcs 1-4 Only",
        unlocked_book_ids=catalog.preset_book_ids("main_arcs_all"),
    )

    result = search_lore(
        conn,
        catalog,
        "What caused Turtle to have a fight with his sister?",
        "u_main_only",
    )

    assert len(result.hits) >= 1
    assert result.hits[0].entry.id == "b09_turtle_talons_of_power"
    assert "Anemone" in result.hits[0].entry.content
    assert "b01_peril_scarlet_arena" not in [h.entry.id for h in result.hits]
    assert all(
        "turtle"
        in f"{h.entry.title} {' '.join(h.entry.entity_tags)} {h.entry.content}".lower()
        for h in result.hits
    )
    # Pronouns ("his") and generic words ("sister", "fight") must NOT trigger
    # false-positive warnings on Winglets: Assassin or Legends!
    assert result.spoiler_warning is None


def test_darkstalker_mother_query_on_arc1_does_not_return_unrelated_mothers(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    create_user(
        conn,
        catalog,
        "u_gn_arc1",
        "Graphic Novels 1-5",
        unlocked_book_ids=catalog.preset_book_ids("graphic_novels_arc1"),
    )

    result = search_lore(conn, catalog, "Darkstalker's Mother", "u_gn_arc1")
    assert result.hits == ()
    assert result.spoiler_warning is not None
    locked_ids = [b.id for b in result.spoiler_warning.locked_books]
    assert "legends_darkstalker" in locked_ids
    assert "main_10" in locked_ids


def test_fts_query_sanitizer_handles_punctuation_and_empty_input() -> None:
    assert build_fts_query("Who is Queen Scarlet's champion?!") == '"queen" OR "scarlet" OR "champion"'
    assert build_fts_query("??? ... !!!") == ""
