# Wings of Fire Lore Assistant — Project Snapshot

**Project Started:** December 21, 2026  
**Last Updated:** December 22, 2026  
**Repository:** https://github.com/Aakryd/wof-lore-assistant  
**Current Milestone:** Phases 0, 1 & 2 Complete & Bench-Hardened — Ready for Phase 3 (FastAPI Backend)

| Metric | December 21, 2026 (Session 1: Phase 0 & 1) | December 22, 2026 (Session 2: Phase 1 Bench + Phase 2) |
| :--- | :--- | :--- |
| **Phases Covered** | Planning, **Phase 0** & **Phase 1** build | **Phase 1** bench testing/refinements & **Phase 2** Hybrid RAG |
| **Runtime & Packages** | Python `3.15.0` inside `.venv` (`python-dotenv`, `pytest`) | + `google-genai 3.12.0` |
| **Active AI Models** | None yet (pure deterministic SQLite engine) | `gemini-3.5-flash-lite` + `gemini-embedding-001` (768-dim) + pluggable `Ollama` |
| **Canonical Book Catalog** | `34` entries + Graphic Novel ↔ Prose equivalence | + `8` named presets & auto-summarized book scopes |
| **Reader Profile System** | `5` demo profiles (`warn_and_confirm` / `strict`) | `6` protected `[preset]` + full `[custom]` CRUD & aligned table UI |
| **Starter Lore Corpus** | `23` verified book-scoped entries | `23` entries (Book 9 duel enriched) + SHA-256 cached `float32` vectors |
| **Database & Search** | SQLite relational schema + trigger-synced FTS5 BM25 | Entity-Anchored FTS5 + `lore_embeddings` + Hybrid RRF ($k=60$) |
| **Automated Test Suite** | `17 / 17` passing (`pytest` 9.2.0, `0.13s`, 3 modules) | `36 / 36` passing (`pytest` 9.2.0, `0.23s`, 6 modules) |
| **GitHub Commits** | Initial repo & Phase 0–1 push (`ea39bf6`) | Phase 1 refinements + Phase 2 Hybrid RAG (`0f4fbea`, `789b253`) |

---

## 1. Project Goals & Locked-In Architectural Decisions

Started as an applied learning project to bridge an **Electrical Engineering background** (C/C++, Python, MATLAB, linear algebra, filtering/SNR, state machines, verification testbenches) into **Computer Science & Engineering (CSE)** and **AI Engineering** through a passion project: a **lore-accurate, spoiler-safe *Wings of Fire* assistant**.

### Architectural Decisions Confirmed
1. **API-First Backend (Web Now, Mobile Later):** All database, custom profile, spoiler-filtering, and AI orchestration logic lives in a modular Python backend so a v1 web UI and a future mobile app share the exact same engine.
2. **Pluggable AI Layer (Gemini First, Local-Ready):** Start with the **Gemini API** (`gemini-3.5-flash-lite` + `gemini-embedding-001`) for fast iteration, wrapped behind clean `LLMClient` and `EmbeddingProvider` protocols (`gemini` | `ollama`) so local GPU models can be swapped in anytime without rewriting RAG logic.
3. **Full Extensible *Wings of Fire* Scope:** Built to scale across all 16+ main books (including Arc 4 Book 16 *The Hybrid Prince*), *Legends* (*Darkstalker*, *Dragonslayer*), *Winglets* (#1–#5 including *Hero*), *A Guide to the Dragon World*, and the *Graphic Novels* (with bidirectional Graphic Novel ↔ Prose unlocking).
4. **Defense-in-Depth Spoiler Shield + Opt-In Reveal:**
   - **Default Safe Mode (`warn_and_confirm`):** Pre-filters lore text strictly to the reader's unlocked books in SQL, runs a **metadata-only peek** on locked books (never fetching locked text), warns *which specific locked books* contain additional lore, and lets the user explicitly accept a **one-time per-query override** without modifying their saved reading progress.
   - **Hard Lock Mode (`strict`):** Hides spoiler warnings completely and blocks all override requests with `SpoilerPolicyError`.
5. **Frontend Progression:** Keep v1 minimal (HTML/CSS/vanilla JS) to focus early energy on Python, databases, and AI engineering, then upgrade to **React + TypeScript** as a bridge toward mobile (PWA / React Native).

---

## 2. Chronological Work Log by Date

### December 21, 2026 — Planning, Phase 0 & Phase 1 Build
*(Evening session wrapping up just past midnight with the initial GitHub push and `/learn` rule)*

#### 1. Discovery, Architecture & 6-Phase Learning Roadmap
- Aligned on background (EE bachelor's, returning to C/C++/Python/MATLAB), learning style (roadmap & architecture first), and target interface (local web chat → future mobile).
- Created the master 6-phase architecture and learning plan in [roadmap_and_architecture.md](roadmap_and_architecture.md), mapping EE concepts (dot products, SNR/bandpass filtering, testbenches, state machines) onto embeddings, pre-filtered retrieval, AI evals, and REST APIs.
- Refined the plan to incorporate the **Two-Phase Opt-In Spoiler Reveal** consent flow naming locked books.

#### 2. Phase 0 — Modern Python & Dev Environment Setup
- Verified local Python `3.15.0` environment and scaffolded `wof-lore-assistant` using the modern **`src/` package layout** and [pyproject.toml](../pyproject.toml).
- Created an isolated `.venv` and installed editable package dependencies (`python-dotenv`, `pytest`).
- Added immutable, type-safe environment configuration ([config.py](../src/wof_assistant/config.py)), secret template ([.env.example](../.env.example)), [.gitignore](../.gitignore), structured logging ([logging_setup.py](../src/wof_assistant/logging_setup.py)), and **4 passing smoke tests** ([test_smoke.py](../tests/test_smoke.py)).

#### 3. Phase 1 — Book Catalog, SQLite + FTS5 & Deterministic Spoiler Shield (Initial Build)
- Authored the complete 34-book canonical catalog in [books.json](../data/catalog/books.json) and loader/equivalence engine in [catalog.py](../src/wof_assistant/catalog.py), supporting **bidirectional Graphic Novel ↔ Prose unlocking** via `adapts_book_id`.
- Built normalized relational SQLite tables (`books`, `users`, `user_unlocked_books`, `lore_entries`) plus an external-content **FTS5 full-text search virtual table** kept in sync automatically via SQLite `INSERT`/`UPDATE`/`DELETE` triggers ([db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py)).
- Implemented the deterministic Spoiler Shield and Opt-In Reveal search engine in [search.py](../src/wof_assistant/search.py) with natural-language FTS5 query sanitization, weighted BM25 ranking, metadata-only locked-book peeking, one-time per-query overrides, and strict policy enforcement.
- Created a 23-entry verified, book-scoped starter lore corpus ([starter_lore.json](../data/lore/starter_lore.json)), an extensible multi-file ingestion loader ([ingest.py](../src/wof_assistant/ingest.py)), and an interactive terminal demo ([cli.py](../src/wof_assistant/cli.py)) seeded with 5 starter reader profiles.
- Wrote 13 unit tests across [test_catalog.py](../tests/test_catalog.py) and [test_spoiler_engine.py](../tests/test_spoiler_engine.py) — reaching **17/17 passing tests**.

#### 4. End-of-Session Wrap-Up: Snapshot #1, GitHub Setup & `/learn` Rule (`ea39bf6`)
- Generated the end-of-session Phase 0–1 snapshot, authored the personal engineering mistake log ([MISTAKES.md](../MISTAKES.md)), installed **GitHub CLI (`gh`)**, verified Git (`2.56.1`), and published the public repository at https://github.com/Aakryd/wof-lore-assistant (`ea39bf6`).
- Used `/learn` to persist the **user-owned `MISTAKES.md` rule** in [AGENTS.md](../AGENTS.md) (and globally for future projects): `MISTAKES.md` may be auto-created from template in brand-new projects and is strictly read-only to the agent thereafter.

```mermaid
flowchart LR
    subgraph Dec21["End of Session 1 (Dec 21): Phases 0-1 Built"]
        D1Cat["books.json (34 Books)"] --> D1Ing["ingest.py"]
        D1Lore["starter_lore.json (23 Entries)"] --> D1Ing
        D1Ing --> D1DB[("SQLite + FTS5 BM25")]
        D1DB <--> D1Search["search.py (Spoiler Shield + Opt-In Reveal)"]
        D1Search <--> D1CLI["cli.py (5 Demo Profiles)"]
    end
```

---

### December 22, 2026 — Phase 1 Hands-On Testing/Refinements & Phase 2 Hybrid RAG

#### 1. Phase 1 Hands-On Bench Testing & Debugging
- Tested the Phase 1 CLI and database directly from PowerShell: resolved Windows script execution policy (`RemoteSigned` / direct `.venv\Scripts\...` invocation) and inspected live `data/wof_lore.db` tables, indexes, and FTS5 triggers via SQLite's `sqlite_master` catalog (`python -m sqlite3` lacks `.tables`).
- Logged hands-on Phase 1 observations: pure keyword search missing paraphrases/typos, need for richer presets and customizable profiles, starter corpus gaps (e.g., Book 9 sibling fight details), and generic words in queries like `"Darkstalker's Mother"` matching unrelated unlocked books on `"mother"`.

#### 2. Phase 1 Engine Refinements (Catalog Presets, Profile CRUD/Table UX & Entity Anchoring)
- **8 Reading Presets & Custom Profile CRUD:** Added `main_arcs()` and 8 named presets in [catalog.py](../src/wof_assistant/catalog.py) (including `main_arcs_all` for Books 1–16 without *Legends*, *Winglets*, or *Guide*) plus automatic book-scope summaries (`summarize_unlocked_books()`).
- **Protected Presets & Progression-Sorted Profile Table:** Added forward-migrated `is_preset` and `description` columns to `users` ([db.py](../src/wof_assistant/db.py), [repository.py](../src/wof_assistant/repository.py)). Built-in `[preset]` profiles raise `PresetProfileError` if deletion is ever attempted; `[custom]` profiles support `/new`, `/edit`, and uppercase-`Y` confirmed `/delete`, rendered in an aligned progression-ordered table (`1 book → 34 books`) showing name, book count, and brief description.
- **Entity-Anchored BM25 Search & Spoiler Peeking:** Expanded pronoun/auxiliary `_STOP_WORDS` (`his`, `her`, `caused`, etc.) and added `extract_entity_anchors()` in [search.py](../src/wof_assistant/search.py) so queries naming canonical entities (`"Turtle"`, `"Darkstalker's Mother"`) never pull unrelated books into results or trigger false-positive locked-book spoiler warnings on generic words (`"fight"`, `"sister"`, `"mother"`).
- **Book 9 Starter Corpus Update:** Enriched `b09_turtle_talons_of_power` in [starter_lore.json](../data/lore/starter_lore.json) with Turtle and Anemone's beach animus duel.

#### 3. Phase 2 Build, Live Gemini Verification & Resilience Hardening (`0f4fbea`, `789b253`)
- **Pluggable AI Providers:** Installed `google-genai 3.12.0` and built `EmbeddingProvider` and `LLMClient` protocols ([providers.py](../src/wof_assistant/providers.py)) supporting Gemini, local Ollama, and deterministic offline hash embeddings.
- **SQLite Float32 Vector Store:** Added `lore_embeddings` storing L2-normalized `float32` vector blobs with **incremental SHA-256 content-hash syncing** (re-embedding only new/modified entries) and SQL `book_id` pre-filtering prior to exact dot-product cosine similarity ([vectors.py](../src/wof_assistant/vectors.py)).
- **Hybrid Search (RRF) & Grounded RAG:** Built [hybrid_search.py](../src/wof_assistant/hybrid_search.py) combining Phase 1's entity-anchored BM25 rankings with Phase 2's semantic cosine similarity via **Reciprocal Rank Fusion ($k=60$)** (`min_spoiler_similarity = 0.68`), and built [rag.py](../src/wof_assistant/rag.py) with strict context-only prompts, inline `[Book Title, Chapter]` citations, a **zero-LLM-call short-circuit** on fully locked topics, one-time `[SPOILER]` overrides, and a `/mode` CLI toggle between live AI RAG and raw retrieval inspection.
- **Live Gemini Fixes (`404` Model Upgrade & `503` Graceful Degradation):**
  - Caught Google's retirement of `gemini-2.5-flash` for new API keys (`404 NOT_FOUND`) during live testing and updated defaults to **`gemini-3.5-flash-lite`** (confirming `gemini-embedding-001` cached all 23 vectors in SQLite).
  - Caught transient `503 UNAVAILABLE` high-demand spikes during live testing → wrapped upstream API failures in `LLMServiceError` and added **fault-tolerant graceful degradation** in `ask_lore_assistant()` so temporary cloud outages display the spoiler-safe retrieved canon passages + citations directly instead of crashing.
- **Docs, Git Cadence & Tests:** Refreshed [roadmap_and_architecture.md](roadmap_and_architecture.md) to match the unified SQLite architecture, persisted the **Two-Checkpoint Git Cadence** in [AGENTS.md](../AGENTS.md), and grew the automated test suite from **17 → 36 passing tests**.

```mermaid
flowchart LR
    subgraph Dec22["End of Session 2 (Dec 22): Phases 0-2 Built & Bench-Hardened"]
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

## 3. Complete Annotated File Inventory

### Documentation (`docs/`)
- [roadmap_and_architecture.md](roadmap_and_architecture.md) — Master 6-phase architecture & learning roadmap *(created Dec 21, refreshed Dec 22)*
- [project_snapshot.md](project_snapshot.md) — This unified, date-separated project snapshot *(Dec 21 & Dec 22)*

### Project Root & Configuration
- [pyproject.toml](../pyproject.toml) — Package metadata, dependencies (`python-dotenv`, `google-genai`, `pytest`), and tool settings *(Dec 21, updated Dec 22)*
- [README.md](../README.md) — Quick-start instructions and build phase checklist *(Dec 21, updated Dec 22)*
- [.env.example](../.env.example) — Secret & provider environment template (`gemini-3.5-flash-lite`, `gemini-embedding-001`, Ollama) *(Dec 21, updated Dec 22)*
- [.gitignore](../.gitignore) — Excludes `.venv/`, `.env`, caches, and generated local DBs (`data/*.db`) *(Dec 21)*
- [AGENTS.md](../AGENTS.md) — Workspace rules (`MISTAKES.md` read-only protection + Two-Checkpoint Git Cadence) *(created Dec 21 session, updated Dec 22)*
- [MISTAKES.md](../MISTAKES.md) — User-authored engineering mistake & learning log *(created Dec 21, updated by user Dec 22)*

### Data Assets (`data/`)
- [books.json](../data/catalog/books.json) — 34 canonical *Wings of Fire* publications (Arcs 1–4, Legends, Winglets #1–#5, Guide, Graphic Novels) *(Dec 21)*
- [starter_lore.json](../data/lore/starter_lore.json) — 23 book-scoped lore entries across arcs and side books *(created Dec 21, Book 9 enriched Dec 22)*
- [.gitkeep](../data/.gitkeep) — Keeps `data/` tracked in Git while generated `.db` files remain ignored *(Dec 21)*

### Source Package (`src/wof_assistant/`)
- [__init__.py](../src/wof_assistant/__init__.py) — Package version (`0.1.0`) *(Dec 21)*
- [config.py](../src/wof_assistant/config.py) — Immutable `Settings` dataclass & `LLMProvider` enum *(Dec 21, embedding settings added Dec 22)*
- [logging_setup.py](../src/wof_assistant/logging_setup.py) — Structured stdout logging configuration *(Dec 21)*
- [models.py](../src/wof_assistant/models.py) — Domain models & domain errors (`SpoilerPolicyError`, `PresetProfileError`, `ConfigurationError`, `LLMServiceError`) *(Dec 21, expanded Dec 22)*
- [catalog.py](../src/wof_assistant/catalog.py) — `BookCatalog` loader, Graphic Novel ↔ Prose equivalence, 8 named presets, and `summarize_unlocked_books()` *(Dec 21, presets/summaries added Dec 22)*
- [db.py](../src/wof_assistant/db.py) — SQLite connection factory, relational schema, FTS5 virtual table + sync triggers, `lore_embeddings` table, and forward migrations (`is_preset`, `description`) *(Dec 21, vectors & migrations added Dec 22)*
- [repository.py](../src/wof_assistant/repository.py) — CRUD operations for books, progression-ordered reader profiles (with `PresetProfileError` delete protection), and lore entries *(Dec 21, delete/preset protection added Dec 22)*
- [search.py](../src/wof_assistant/search.py) — Natural-language FTS5 query sanitizer, `extract_entity_anchors()`, BM25 spoiler-filtered search, entity-anchored metadata-only locked-book peeking, and one-time override logic *(Dec 21, entity anchoring added Dec 22)*
- [ingest.py](../src/wof_assistant/ingest.py) — Database bootstrap and multi-file `data/lore/*.json` ingestion *(Dec 21)*
- [cli.py](../src/wof_assistant/cli.py) — Interactive terminal application with aligned profile table, `/switch`, `/new`, `/edit`, `/delete`, `/profile`, `/mode`, and `/quit` *(Dec 21, RAG & profile CRUD added Dec 22)*
- [providers.py](../src/wof_assistant/providers.py) — `EmbeddingProvider` & `LLMClient` protocols + Gemini, Ollama, and offline deterministic hash implementations *(Dec 22)*
- [vectors.py](../src/wof_assistant/vectors.py) — L2 unit normalization, dot-product cosine similarity, `float32` blob packing, incremental SHA-256 `sync_embeddings()`, SQL-prefiltered vector search, and semantic spoiler peeking *(Dec 22)*
- [hybrid_search.py](../src/wof_assistant/hybrid_search.py) — Entity-anchored Reciprocal Rank Fusion (`reciprocal_rank_fusion()`, `hybrid_search_lore()`) *(Dec 22)*
- [rag.py](../src/wof_assistant/rag.py) — Context-only prompt builder, zero-LLM-call short-circuit, `503` graceful degradation fallback, inline citations, and `ask_lore_assistant()` *(Dec 22)*

### Automated Test Suite (`tests/` — 36 Tests)
- [test_smoke.py](../tests/test_smoke.py) — 4 tests *(Dec 21)*: package version, Gemini defaults, Ollama override, invalid provider error
- [test_catalog.py](../tests/test_catalog.py) — 5 tests *(4 Dec 21 + 1 Dec 22)*: 34-book scope, `up_to_main_book`, `main_arcs_all` excluding side books, Graphic Novel equivalence, invalid adaptation check
- [test_spoiler_engine.py](../tests/test_spoiler_engine.py) — 12 tests *(9 Dec 21 + 3 Dec 22)*: Book 1 vs. Book 5/16 isolation, Pantala shielding, Graphic Novel unlocks, one-time opt-in reveal preserving saved profile, `allow_spoilers=True`, `STRICT` mode blocking, permanent progress update, Main Arcs shielding *Winglets*, Turtle fight zero false-positive spoiler warnings, Darkstalker's mother zero unrelated hits, FTS5 query sanitizer
- [test_vectors_and_hybrid.py](../tests/test_vectors_and_hybrid.py) — 6 tests *(Dec 22)*: vector linear algebra & `float32` packing, incremental SHA-256 embedding sync, conceptual retrieval without keyword overlap, semantic spoiler peek + override, `STRICT` mode in hybrid search, RRF multi-ranker boost
- [test_rag.py](../tests/test_rag.py) — 5 tests *(Dec 22)*: verified zero locked text inside LLM prompt, zero-LLM-call short-circuit on locked topics, one-time `[SPOILER]` override preserving profile, `503` graceful degradation fallback, Gemini/Ollama provider factory validation
- [test_cli_profiles.py](../tests/test_cli_profiles.py) — 4 tests *(Dec 22)*: preset profiles undeletable (`PresetProfileError`), custom profile deletion, legacy DB forward migration, formatted profile table with descriptions

---

## 4. Quick Commands & Environment Notes

```powershell
# Activate the virtual environment (after setting RemoteSigned once for CurrentUser)
.\.venv\Scripts\Activate.ps1

# Run the full offline test suite (36 tests)
pytest -v

# Launch the interactive Hybrid RAG & Spoiler Shield CLI
python -m wof_assistant.cli

# Inspect the live SQLite database schema and tables directly
python -m sqlite3 data/wof_lore.db
# Inside sqlite3 prompt: SELECT name FROM sqlite_master WHERE type = 'table';
```

> [!NOTE]
> - **Gemini Setup:** Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (uses `gemini-3.5-flash-lite` + `gemini-embedding-001` by default). Without a key, the CLI automatically runs in offline Retrieval Inspection Mode.
> - **Git Workflow:** Following [AGENTS.md](../AGENTS.md), milestones are pushed to GitHub after a phase passes automated tests (Checkpoint 1) and again upon phase completion after hands-on bench testing (Checkpoint 2).
