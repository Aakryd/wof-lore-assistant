# Wings of Fire Lore Assistant — Project Snapshot (Through Phase 2 Hardening)

**Snapshot Date:** December 22, 2026  
**Repository:** https://github.com/Aakryd/wof-lore-assistant  
**Current Milestone:** Phases 0, 1 & 2 Complete & Bench-Hardened — Ready for Phase 3 (FastAPI Backend)

| Metric | Current Verified State |
| :--- | :--- |
| **Runtime & SDK** | Python `3.15.0` (`.venv`), `google-genai 3.12.0`, `pytest 9.2.0` |
| **Active AI Models** | `gemini-3.5-flash-lite` (generation) + `gemini-embedding-001` (768-dim vectors) |
| **Local Fallback & Resilience** | Pluggable `Ollama` adapters, offline `LocalHashEmbeddingProvider`, and automatic `503` graceful degradation |
| **Canonical Book Catalog** | `34` entries + `8` named reading-progress presets + Graphic Novel ↔ Prose mapping |
| **Reader Profile System** | `6` protected `[preset]` profiles + unlimited `[custom]` profiles (add, edit, delete, auto-summarized descriptions) |
| **Starter Lore Corpus** | `23` verified book-scoped entries + incremental SHA-256 cached `float32` SQLite embeddings |
| **Search & Retrieval** | Entity-Anchored Hybrid Search: SQLite FTS5 (BM25) + Exact Cosine Similarity fused via RRF ($k = 60$) |
| **Automated Test Suite** | `36 / 36` passing (`0.23s`, 6 test modules, 100% offline & deterministic) |

---

## 1. What Has Been Built So Far

### Phase 0: Modern Python & Dev Environment Setup
- Structured project using the **`src/` package layout** and [pyproject.toml](../pyproject.toml).
- Configured immutable, type-safe environment settings ([config.py](../src/wof_assistant/config.py)) supporting a pluggable `LLMProvider` (`gemini` | `ollama`), secret template ([.env.example](../.env.example)), [.gitignore](../.gitignore), structured logging ([logging_setup.py](../src/wof_assistant/logging_setup.py)), and workspace agent rules ([AGENTS.md](../AGENTS.md)).

### Phase 1: Book Catalog, SQLite + FTS5, and Deterministic Spoiler Shield
- Authored the 34-book canonical catalog in [books.json](../data/catalog/books.json) and loader/equivalence engine in [catalog.py](../src/wof_assistant/catalog.py), supporting **bidirectional Graphic Novel ↔ Prose unlocking** via `adapts_book_id` plus **8 named presets** and automatic book-scope descriptions (`summarize_unlocked_books()`).
- Built normalized relational SQLite tables (`books`, `users`, `user_unlocked_books`, `lore_entries`) with forward migrations (`is_preset`, `description`) plus an external-content **FTS5 full-text search virtual table** kept in sync via SQLite `INSERT`/`UPDATE`/`DELETE` triggers ([db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py)).
- Implemented deterministic BM25 Spoiler Shield search, **Entity Anchoring** (`extract_entity_anchors()`), metadata-only locked-book peeking, and one-time per-query spoiler overrides in [search.py](../src/wof_assistant/search.py).

### Phase 2: Vector Store, Hybrid RRF, Live Gemini RAG & Bench Hardening
- Built pluggable `EmbeddingProvider` and `LLMClient` protocols ([providers.py](../src/wof_assistant/providers.py)) with concrete adapters for **Gemini** (`gemini-embedding-001` + `gemini-3.5-flash-lite`), **local Ollama**, and deterministic offline feature-hashing, wrapping upstream API outages in `LLMServiceError`.
- Added SQLite `lore_embeddings` (`float32` L2-normalized vector blobs) with **incremental SHA-256 content-hash syncing**, SQL `book_id` pre-filtering prior to exact dot-product cosine similarity, and semantic locked-book spoiler peeking ([vectors.py](../src/wof_assistant/vectors.py)).
- Implemented **Entity-Anchored Hybrid Search** ([hybrid_search.py](../src/wof_assistant/hybrid_search.py)) combining BM25 keyword rankings and semantic cosine similarity via **Reciprocal Rank Fusion (RRF)** while eliminating pronoun/common-word false-positive spoiler warnings.
- Built the **Spoiler-Safe RAG Orchestrator** ([rag.py](../src/wof_assistant/rag.py)) featuring strict context-only prompts, inline `[Book Title, Chapter]` citations, a **zero-LLM-call short-circuit** on locked topics, **fault-tolerant `503` graceful degradation** to retrieved canon passages, and one-time `[SPOILER]` overrides.
- Upgraded the interactive CLI ([cli.py](../src/wof_assistant/cli.py)) with a progression-sorted profile table (name, book count, brief description), protected `[preset]` profiles (`PresetProfileError`), and full `[custom]` profile CRUD (`/new`, `/edit`, `/delete`, `/profile`, `/mode`).
- Verified with **36 passing unit tests** across 6 test modules.

---

## 2. Current vs. Upcoming Architecture

```mermaid
flowchart LR
    subgraph Built["Built, Bench-Tested & Verified (Phases 0-2)"]
        Catalog["books.json (34 Books + 8 Presets)"] --> Ingest["ingest.py"]
        Lore["data/lore/*.json (23 Entries)"] --> Ingest
        Ingest --> SQLite[("SQLite: Relational + FTS5 + float32 Vectors")]
        SQLite <--> Hybrid["hybrid_search.py (Entity-Anchored BM25 + Cosine RRF)"]
        Hybrid <--> RAG["rag.py (Grounded Prompt + Citations + 503 Fallback)"]
        RAG <--> Providers["providers.py (Gemini 3.5 Flash-Lite / Ollama)"]
        RAG <--> CLI["cli.py (/new, /edit, /delete, /profile, /mode)"]
    end

    subgraph Next["Queued (Phases 3-6)"]
        API["Phase 3: FastAPI REST + SSE Streaming"]
        UI["Phase 4: Minimal Local Web Chat UI"]
        Evals["Phase 5: Golden Eval Suite & Spoiler Red-Teaming"]
        Mobile["Phase 6: React + TypeScript & Mobile App"]
    end

    RAG -.-> API
    API -.-> UI
    RAG -.-> Evals
    API -.-> Mobile
```

---

## 3. Repository Inventory

- **Docs:** [roadmap_and_architecture.md](roadmap_and_architecture.md), [project_snapshot.md](project_snapshot.md)
- **Root:** [README.md](../README.md), [pyproject.toml](../pyproject.toml), [.env.example](../.env.example), [.gitignore](../.gitignore), [AGENTS.md](../AGENTS.md), [MISTAKES.md](../MISTAKES.md)
- **Data:** [books.json](../data/catalog/books.json), [starter_lore.json](../data/lore/starter_lore.json)
- **Source (`src/wof_assistant/`):** [__init__.py](../src/wof_assistant/__init__.py), [config.py](../src/wof_assistant/config.py), [logging_setup.py](../src/wof_assistant/logging_setup.py), [models.py](../src/wof_assistant/models.py), [catalog.py](../src/wof_assistant/catalog.py), [db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py), [search.py](../src/wof_assistant/search.py), [providers.py](../src/wof_assistant/providers.py), [vectors.py](../src/wof_assistant/vectors.py), [hybrid_search.py](../src/wof_assistant/hybrid_search.py), [rag.py](../src/wof_assistant/rag.py), [ingest.py](../src/wof_assistant/ingest.py), [cli.py](../src/wof_assistant/cli.py)
- **Tests (`tests/`):** [test_smoke.py](../tests/test_smoke.py), [test_catalog.py](../tests/test_catalog.py), [test_cli_profiles.py](../tests/test_cli_profiles.py), [test_spoiler_engine.py](../tests/test_spoiler_engine.py), [test_vectors_and_hybrid.py](../tests/test_vectors_and_hybrid.py), [test_rag.py](../tests/test_rag.py)
