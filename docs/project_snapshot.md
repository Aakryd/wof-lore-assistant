# Wings of Fire Lore Assistant — Cumulative Project Snapshot (By Date)

**Last Updated:** December 22, 2026  
**Project Started:** December 21, 2026  
**Repository:** https://github.com/Aakryd/wof-lore-assistant  
**Current Milestone:** Phases 0, 1 & 2 Complete & Bench-Hardened — Ready for Phase 3 (FastAPI Backend)

| Metric | End of Dec 21, 2026 (Day 1) | End of Dec 22, 2026 (Day 2) |
| :--- | :--- | :--- |
| **Completed Phases** | Phase 0 & Phase 1 | Phase 0, Phase 1 & Phase 2 (Hardened) |
| **Runtime & Packages** | Python `3.15.0` (`python-dotenv`, `pytest`) | + `google-genai 3.12.0` |
| **Search & AI Engine** | Deterministic SQLite FTS5 (BM25) | Entity-Anchored Hybrid RRF + Live Gemini `3.5-flash-lite` RAG |
| **Canonical Catalog** | `34` books + GN ↔ Prose equivalence | + `8` named presets & auto-summarized book scopes |
| **Reader Profiles** | `5` demo profiles | `6` protected `[preset]` + full `[custom]` CRUD & table UI |
| **Starter Lore Corpus** | `23` book-scoped entries | `23` entries (Book 9 duel enriched) + cached `float32` vectors |
| **Automated Tests** | `17 / 17` passing (`3` test modules) | `36 / 36` passing (`6` test modules, `0.23s`) |
| **GitHub Status** | Local workspace only | Live on `origin/main` (`ea39bf6` → `0f4fbea` → `789b253`) |

---

## 1. Work Log Separated by Date

### December 21, 2026 — Day 1: Architecture, Phase 0 & Phase 1

#### 1. Discovery, Architecture & 6-Phase Learning Roadmap
- Designed the applied CSE + AI Engineering roadmap ([roadmap_and_architecture.md](roadmap_and_architecture.md)) bridging Electrical Engineering fundamentals (vectors/dot products, filtering/SNR, state machines, verification testbenches) into full-stack AI engineering.
- Locked in core decisions: **API-First Python backend** (minimal web v1 → React + TypeScript & mobile later), **Gemini first** with pluggable local **Ollama** support, **full extensible *Wings of Fire* scope** (Books 1–16 including *The Hybrid Prince*, *Legends*, *Winglets* #1–#5, *Guide*, Graphic Novels), and a **Two-Phase Opt-In Spoiler Reveal** naming locked books without mutating saved progress.

#### 2. Phase 0 — Modern Python Environment & Package Scaffold
- Created the project using the **`src/` layout** and [pyproject.toml](../pyproject.toml) inside an isolated `.venv`.
- Added immutable typed settings ([config.py](../src/wof_assistant/config.py)), secret hygiene ([.env.example](../.env.example), [.gitignore](../.gitignore)), structured logging ([logging_setup.py](../src/wof_assistant/logging_setup.py)), and **4 passing smoke tests** ([test_smoke.py](../tests/test_smoke.py)).

#### 3. Phase 1 — Canonical Catalog, SQLite + FTS5 & Deterministic Spoiler Shield
- Authored the 34-entry catalog ([books.json](../data/catalog/books.json), [catalog.py](../src/wof_assistant/catalog.py)) with bidirectional **Graphic Novel ↔ Prose equivalence** via `adapts_book_id`.
- Built the relational SQLite schema (`books`, `users`, `user_unlocked_books`, `lore_entries`) and trigger-synced external-content **FTS5 BM25 index** ([db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py)).
- Implemented the deterministic Spoiler Shield & metadata-only locked-book peek ([search.py](../src/wof_assistant/search.py)), 23-entry book-scoped starter corpus ([starter_lore.json](../data/lore/starter_lore.json)), multi-file ingestion ([ingest.py](../src/wof_assistant/ingest.py)), interactive CLI ([cli.py](../src/wof_assistant/cli.py)), personal engineering log ([MISTAKES.md](../MISTAKES.md)), and 13 new unit tests (**17/17 passing**).

---

### December 22, 2026 — Day 2: GitHub, Bench Debugging, Phase 2 Hybrid RAG & Hardening

#### 1. GitHub Repository Setup & `/learn` Rule Persistence
- Installed **GitHub CLI (`gh`)**, verified Git (`2.56.1`), added clean relative-link docs in `docs/`, excluded local `__snapshots/` from Git, and pushed initial commit `ea39bf6` to https://github.com/Aakryd/wof-lore-assistant.
- Added workspace rules in [AGENTS.md](../AGENTS.md) protecting user-owned `MISTAKES.md` and establishing the **Two-Checkpoint Git Cadence**.

#### 2. Phase 1 Hands-On Bench Testing & Debugging
- Resolved Windows PowerShell `Activate.ps1` execution policy (`RemoteSigned` / direct `.venv\Scripts\...` invocation) and inspected live SQLite schema via `sqlite_master`.

#### 3. Phase 2 Core — Float32 Vector Store, Hybrid RRF & Live Gemini RAG (`0f4fbea`)
- Installed `google-genai 3.12.0` and built pluggable `EmbeddingProvider` & `LLMClient` protocols ([providers.py](../src/wof_assistant/providers.py)) for Gemini, local Ollama, and offline deterministic hash embeddings.
- Added SQLite `lore_embeddings` (`float32` L2-normalized vector blobs) with **incremental SHA-256 content-hash syncing** and SQL `book_id` pre-filtering prior to exact dot-product cosine similarity ([vectors.py](../src/wof_assistant/vectors.py)).
- Built **Hybrid Search** ([hybrid_search.py](../src/wof_assistant/hybrid_search.py)) via **Reciprocal Rank Fusion (RRF, $k=60$)** and the **Spoiler-Safe RAG Orchestrator** ([rag.py](../src/wof_assistant/rag.py)) with strict context-only prompts, inline `[Book Title, Chapter]` citations, and zero-LLM-call short-circuiting on locked topics.
- Updated default generation model from retired `gemini-2.5-flash` to **`gemini-3.5-flash-lite`** after live API verification.

#### 4. Phase 2 Bench Hardening, Profile UX & SNR Fixes (`789b253`)
- **Protected Preset Profiles & Custom Profile CRUD:** Added forward-migrated `is_preset` and `description` columns to `users` ([db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py)). Built-in `[preset]` profiles raise `PresetProfileError` if deletion is ever attempted; `[custom]` profiles support `/new`, `/edit`, and uppercase-`Y` confirmed `/delete`, plus automatic book-scope descriptions (`summarize_unlocked_books()`) in an aligned, progression-ordered CLI table.
- **Fault-Tolerant `503` Graceful Degradation:** Wrapped upstream Gemini/Ollama outages (`503 UNAVAILABLE` / `429`) in `LLMServiceError` and added automatic fallback in `ask_lore_assistant()` so temporary cloud spikes display the spoiler-safe retrieved canon passages + citations directly instead of crashing.
- **Entity-Anchored Search & Spoiler Peeking:** Expanded pronoun/auxiliary `_STOP_WORDS` (`his`, `her`, `caused`, etc.), raised `min_spoiler_similarity` to `0.68`, and added `extract_entity_anchors()` in [search.py](../src/wof_assistant/search.py) & [hybrid_search.py](../src/wof_assistant/hybrid_search.py) so generic words (`"fight"`, `"sister"`, `"mother"`) never pull unrelated books into citations or trigger false-positive spoiler warnings.
- **Book 9 Lore Enrichment:** Expanded `b09_turtle_talons_of_power` in [starter_lore.json](../data/lore/starter_lore.json) with Turtle and Anemone's beach animus duel, growing the test suite to **36/36 passing tests**.

---

## 2. Current vs. Upcoming Architecture

```mermaid
flowchart LR
    subgraph Built["Built, Bench-Tested & Verified (Dec 21-22: Phases 0-2)"]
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
- **Tests (`tests/` — 36 Tests):** [test_smoke.py](../tests/test_smoke.py) *(Dec 21)*, [test_catalog.py](../tests/test_catalog.py) *(Dec 21–22)*, [test_spoiler_engine.py](../tests/test_spoiler_engine.py) *(Dec 21–22)*, [test_vectors_and_hybrid.py](../tests/test_vectors_and_hybrid.py) *(Dec 22)*, [test_rag.py](../tests/test_rag.py) *(Dec 22)*, [test_cli_profiles.py](../tests/test_cli_profiles.py) *(Dec 22)*
