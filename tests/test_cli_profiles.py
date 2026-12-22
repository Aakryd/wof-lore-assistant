"""Tests for protected preset profiles vs deletable custom user profiles."""

from __future__ import annotations

import sqlite3

import pytest

from wof_assistant.catalog import BookCatalog
from wof_assistant.cli import ensure_demo_users, format_profile_table
from wof_assistant.db import get_connection
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import PresetProfileError
from wof_assistant.repository import create_user, delete_user, get_user


@pytest.fixture()
def seeded_db() -> tuple[sqlite3.Connection, BookCatalog]:
    conn = get_connection(":memory:")
    catalog, _, _ = bootstrap_database(conn)
    yield conn, catalog
    conn.close()


def test_preset_profiles_cannot_be_deleted(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    profiles = ensure_demo_users(conn, catalog)

    assert len(profiles) == 6
    assert all(p.is_preset is True for p in profiles)

    for preset in profiles:
        with pytest.raises(PresetProfileError, match="cannot be deleted"):
            delete_user(conn, preset.id)
        # Verify the preset profile still exists in SQLite
        assert get_user(conn, preset.id).is_preset is True


def test_custom_profiles_can_be_deleted_while_presets_remain_protected(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    ensure_demo_users(conn, catalog)

    custom = create_user(
        conn,
        catalog,
        user_id="custom_dakota",
        display_name="Dakota Custom",
        unlocked_book_ids=catalog.preset_book_ids("main_arcs_all"),
    )
    assert custom.is_preset is False

    assert delete_user(conn, "custom_dakota") is True
    assert delete_user(conn, "custom_dakota") is False
    with pytest.raises(KeyError):
        get_user(conn, "custom_dakota")


def test_existing_legacy_preset_rows_upgrade_to_protected_automatically(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    # Simulate a pre-migration row created with `is_preset=False`
    create_user(
        conn,
        catalog,
        user_id="reader_book1",
        display_name="Book 1 Reader (Warn & Confirm)",
        unlocked_book_ids=["main_01"],
        is_preset=False,
    )
    assert get_user(conn, "reader_book1").is_preset is False

    ensure_demo_users(conn, catalog)
    upgraded = get_user(conn, "reader_book1")
    assert upgraded.is_preset is True
    assert upgraded.description != ""
    with pytest.raises(PresetProfileError):
        delete_user(conn, "reader_book1")


def test_profile_table_displays_name_book_count_and_description(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
) -> None:
    conn, catalog = seeded_db
    ensure_demo_users(conn, catalog)
    create_user(
        conn,
        catalog,
        user_id="custom_dakota",
        display_name="Dakota Main Arcs",
        unlocked_book_ids=catalog.preset_book_ids("main_arcs_all") | {"legends_darkstalker"},
    )

    users = ensure_demo_users(conn, catalog)
    table = format_profile_table(users, catalog)

    assert "[preset] Book 1 Reader" in table
    assert "1 book " in table
    assert "Finished Book 1 only" in table
    assert "[custom] Dakota Main Arcs" in table
    assert "17 books" in table
    # Auto-summarized description when no manual description was passed
    assert "Main Arcs 1-4 + 1 Legend" in table
