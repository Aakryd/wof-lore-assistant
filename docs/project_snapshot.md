# Wings of Fire Lore Assistant — Project Snapshot

**Snapshot Date:** December 22, 2026  
**Current Milestone:** Phase 0 & Phase 1 Complete — Ready for Phase 2 (Embeddings, Vector Search & Gemini RAG)

| Metric | Current Verified State |
| :--- | :--- |
| **Runtime** | Python `3.15.0` inside isolated `.venv` |
| **Canonical Book Catalog** | `34` entries (Books 1–16, Legends, Winglets #1–#5, Guide, Graphic Novels) |
| **Starter Lore Corpus** | `23` verified, book-scoped lore entries across all arcs & side books |
| **Database & Search** | SQLite relational schema + auto-synced FTS5 BM25 index |
| **Automated Test Suite** | `17 / 17` passing (`pytest` 9.2.0, `0.13s`) |

---

## 1. What Has Been Built So Far

### Phase 0: Modern Python & Dev Environment Setup
- Structured project using the modern **`src/` package layout** and [pyproject.toml](../pyproject.toml).
- Created an isolated `.venv` with `python-dotenv` and `pytest`.
- Added immutable, type-safe environment configuration ([config.py](../src/wof_assistant/config.py)) supporting a pluggable `LLMProvider` (`gemini` | `ollama`), secret template ([.env.example](../.env.example)), [.gitignore](../.gitignore), structured logging ([logging_setup.py](../src/wof_assistant/logging_setup.py)), and 4 passing smoke tests.

### Phase 1: Book Catalog, SQLite + FTS5, and Deterministic Spoiler Shield
- Authored the 34-book canonical catalog in [books.json](../data/catalog/books.json) and loader/equivalence engine in [catalog.py](../src/wof_assistant/catalog.py), supporting **bidirectional Graphic Novel ↔ Prose unlocking** via `adapts_book_id`.
- Built normalized relational SQLite tables (`books`, `users`, `user_unlocked_books`, `lore_entries`) plus an external-content **FTS5 full-text search virtual table** kept in sync via SQLite `INSERT`/`UPDATE`/`DELETE` triggers ([db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py)).
- Implemented the deterministic Spoiler Shield and Opt-In Reveal search engine in [search.py](../src/wof_assistant/search.py):
  - Natural-language FTS5 query sanitizer + weighted BM25 ranking.
  - Strictly filters lore text to unlocked books.
  - Performs a **metadata-only peek** on locked books (never fetching locked text) to warn *which specific locked books* contain more info.
  - Supports **one-time per-query spoiler overrides** (`override_book_ids` or `allow_spoilers=True`) without mutating the user's saved reading progress, while `SpoilerMode.STRICT` blocks overrides and hides spoiler offers.
- Added a 23-entry verified, book-scoped starter lore corpus ([starter_lore.json](../data/lore/starter_lore.json)), multi-file ingestion ([ingest.py](../src/wof_assistant/ingest.py)), and an interactive CLI demo ([cli.py](../src/wof_assistant/cli.py)).
- Verified with **17 passing unit tests** across [test_smoke.py](../tests/test_smoke.py), [test_catalog.py](../tests/test_catalog.py), and [test_spoiler_engine.py](../tests/test_spoiler_engine.py).

---

## 2. Current vs. Upcoming Architecture

```mermaid
flowchart LR
    subgraph Built["Built & Verified (Phases 0-1)"]
        Catalog["books.json (34 Books)"] --> Ingest["ingest.py"]
        Lore["data/lore/*.json (23 Entries)"] --> Ingest
        Ingest --> SQLite[("SQLite + FTS5 BM25")]
        SQLite <--> Search["search.py (Spoiler Shield + Opt-In Reveal)"]
        Search <--> CLI["Interactive CLI (cli.py)"]
    end

    subgraph Next["Queued (Phases 2-6)"]
        Vec[("Vector Store + Embeddings")]
        Hybrid["Hybrid Search (BM25 + Vector RRF)"]
        LLM["Gemini API (Pluggable for Ollama)"]
        API["FastAPI REST + SSE"]
        UI["Minimal Web UI -> React + TS -> Mobile"]
        Evals["Eval Harness & Red-Team Suite"]
    end

    SQLite -.-> Hybrid
    Vec -.-> Hybrid
    Hybrid -.-> LLM
    LLM -.-> API
    API -.-> UI
    LLM -.-> Evals
```

---

## 3. Repository Inventory

- **Docs:** [roadmap_and_architecture.md](roadmap_and_architecture.md), [project_snapshot.md](project_snapshot.md)
- **Root:** [README.md](../README.md), [pyproject.toml](../pyproject.toml), [.env.example](../.env.example), [.gitignore](../.gitignore)
- **Data:** [books.json](../data/catalog/books.json), [starter_lore.json](../data/lore/starter_lore.json)
- **Source (`src/wof_assistant/`):** [__init__.py](../src/wof_assistant/__init__.py), [config.py](../src/wof_assistant/config.py), [logging_setup.py](../src/wof_assistant/logging_setup.py), [models.py](../src/wof_assistant/models.py), [catalog.py](../src/wof_assistant/catalog.py), [db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py), [search.py](../src/wof_assistant/search.py), [ingest.py](../src/wof_assistant/ingest.py), [cli.py](../src/wof_assistant/cli.py)
- **Tests (`tests/`):** [test_smoke.py](../tests/test_smoke.py), [test_catalog.py](../tests/test_catalog.py), [test_spoiler_engine.py](../tests/test_spoiler_engine.py)
