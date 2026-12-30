"""SQLite + FTS5 database connection and schema management.

SQLite gives us a full relational database (foreign keys, transactions, joins)
AND a built-in BM25 full-text search engine (FTS5) inside a single local file.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS books (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    series_group TEXT NOT NULL,
    book_number INTEGER,
    release_year INTEGER NOT NULL,
    pov_character TEXT,
    reading_order INTEGER NOT NULL,
    adapts_book_id TEXT REFERENCES books(id)
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    spoiler_mode TEXT NOT NULL DEFAULT 'warn_and_confirm',
    is_preset INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS user_unlocked_books (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, book_id)
);

CREATE TABLE IF NOT EXISTS lore_entries (
    id TEXT UNIQUE NOT NULL,
    book_id TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    chapter TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    entity_tags_json TEXT NOT NULL,
    entity_tags_text TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lore_entries_book_id
    ON lore_entries(book_id);

CREATE TABLE IF NOT EXISTS lore_embeddings (
    entry_id TEXT PRIMARY KEY REFERENCES lore_entries(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    vector_blob BLOB NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_lore_embeddings_model
    ON lore_embeddings(model_name);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_conversations_user_id
    ON conversations(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    spoiler_warning_json TEXT,
    used_spoiler_override INTEGER NOT NULL DEFAULT 0,
    overridden_book_ids_json TEXT NOT NULL DEFAULT '[]',
    degraded_error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation_id
    ON messages(conversation_id);

-- External-content FTS5 virtual table: indexes title, content, and entity tags
-- without duplicating the underlying text storage.
CREATE VIRTUAL TABLE IF NOT EXISTS lore_entries_fts USING fts5(
    title,
    content,
    entity_tags_text,
    content='lore_entries',
    content_rowid='rowid',
    tokenize='porter unicode61'
);

-- Keep FTS5 automatically in sync whenever lore_entries changes.
CREATE TRIGGER IF NOT EXISTS lore_entries_ai AFTER INSERT ON lore_entries BEGIN
    INSERT INTO lore_entries_fts(rowid, title, content, entity_tags_text)
    VALUES (new.rowid, new.title, new.content, new.entity_tags_text);
END;

CREATE TRIGGER IF NOT EXISTS lore_entries_ad AFTER DELETE ON lore_entries BEGIN
    INSERT INTO lore_entries_fts(lore_entries_fts, rowid, title, content, entity_tags_text)
    VALUES ('delete', old.rowid, old.title, old.content, old.entity_tags_text);
END;

CREATE TRIGGER IF NOT EXISTS lore_entries_au AFTER UPDATE ON lore_entries BEGIN
    INSERT INTO lore_entries_fts(lore_entries_fts, rowid, title, content, entity_tags_text)
    VALUES ('delete', old.rowid, old.title, old.content, old.entity_tags_text);
    INSERT INTO lore_entries_fts(rowid, title, content, entity_tags_text)
    VALUES (new.rowid, new.title, new.content, new.entity_tags_text);
END;
"""


def get_connection(
    db_path: Path | str,
    *,
    check_same_thread: bool = True,
) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys, WAL concurrency, and Row access enabled."""
    is_memory = str(db_path) == ":memory:"
    if not is_memory:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(db_path),
        timeout=10.0,
        check_same_thread=check_same_thread,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if not is_memory:
        conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create all tables, indexes, FTS5 virtual tables, and sync triggers."""
    conn.executescript(SCHEMA_SQL)
    # Lightweight forward migrations for existing local databases.
    user_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "is_preset" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN is_preset INTEGER NOT NULL DEFAULT 0;")
    if "description" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN description TEXT NOT NULL DEFAULT '';")
    conn.commit()
