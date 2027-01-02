"""Tests for protected preset profiles vs deletable custom user profiles."""

from __future__ import annotations

import sqlite3

import pytest

from wof_assistant.catalog import BookCatalog
from wof_assistant.cli import (
    _edit_profile_wizard,
    _record_cli_exchange,
    _safe_cli_history,
    ensure_demo_users,
    format_profile_table,
)
from wof_assistant.db import get_connection
from wof_assistant.ingest import bootstrap_database
from wof_assistant.models import ChatMessage, Citation, PresetProfileError
from wof_assistant.rag import resolve_conversational_query
from wof_assistant.repository import create_user, delete_user, get_user, update_user_progress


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
        user_id="custom_reader",
        display_name="Custom Reader",
        unlocked_book_ids=catalog.preset_book_ids("main_arcs_all"),
    )
    assert custom.is_preset is False

    assert delete_user(conn, "custom_reader") is True
    assert delete_user(conn, "custom_reader") is False
    with pytest.raises(KeyError):
        get_user(conn, "custom_reader")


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
        user_id="custom_main_arcs",
        display_name="Custom Main Arcs",
        unlocked_book_ids=catalog.preset_book_ids("main_arcs_all") | {"legends_darkstalker"},
    )

    users = ensure_demo_users(conn, catalog)
    table = format_profile_table(users, catalog)

    assert "[preset] Book 1 Reader" in table
    assert "1 book " in table
    assert "Finished Book 1 only" in table
    assert "[custom] Custom Main Arcs" in table
    assert "17 books" in table
    # Auto-summarized description when no manual description was passed
    assert "Main Arcs 1-4 + 1 Legend" in table


def test_cli_edit_wizard_refreshes_auto_description_and_session_history_isolates_spoilers(
    seeded_db: tuple[sqlite3.Connection, BookCatalog],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn, catalog = seeded_db
    ensure_demo_users(conn, catalog)

    custom = create_user(
        conn,
        catalog,
        user_id="custom_cli_test",
        display_name="CLI Auto Desc",
        unlocked_book_ids=catalog.preset_book_ids("arc_1"),
        description="Arc 1",
    )

    # Simulate /edit: reset=no, add arc_2, done, default mode, press Enter on description
    inputs = iter(["n", "+arc_2", "done", "", ""])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    updated = _edit_profile_wizard(conn, catalog, custom)
    assert updated.description == "Arc 1, 2"

    # Simulate CLI multi-turn history: normal turn carries pronoun subject, one-time 'Y' reveal
    # and subsequent profile downgrade are excluded from safe history!
    history_by_user: dict[str, list[ChatMessage]] = {}
    _record_cli_exchange(
        history_by_user,
        updated.id,
        "Tell me about Moonwatcher",
        "Moonwatcher hears Darkstalker at Jade Mountain.",
        citations=(
            Citation(
                entry_id="b06_moonwatcher_jade_mountain",
                book_id="main_06",
                book_title="Moon Rising",
                chapter="Ch. 1-24",
                title="Moonwatcher's Powers",
            ),
        ),
    )
    _record_cli_exchange(
        history_by_user,
        updated.id,
        "Who is Blue?",
        "Blue is a SilkWing on Pantala.",
        citations=(
            Citation(
                entry_id="b11_pantala_silkwings_hivewings",
                book_id="main_11",
                book_title="The Lost Continent",
                chapter="Ch. 1-25",
                title="Pantala",
                is_spoiler=True,
            ),
        ),
        used_spoiler_override=True,
        overridden_book_ids=("main_11",),
    )

    safe_hist = _safe_cli_history(catalog, updated, history_by_user)
    assert all("SilkWing" not in text for _, text in safe_hist)
    resolved_q, clarify = resolve_conversational_query(
        conn,
        "What powers does she have?",
        safe_hist,
        catalog=catalog,
    )
    assert clarify is None
    assert resolved_q == "What powers does she have? (Moonwatcher)"

    # Downgrade profile to Book 1 only -> Book 6 turn is excluded too!
    downgraded = update_user_progress(
        conn,
        catalog,
        updated.id,
        unlocked_book_ids=catalog.preset_book_ids("book_1"),
    )
    assert _safe_cli_history(catalog, downgraded, history_by_user) == []
