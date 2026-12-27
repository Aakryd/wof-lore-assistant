# Wings of Fire Lore Assistant — Project Snapshot

**Project Started:** December 21, 2026  
**Last Updated:** December 27, 2026  
**Repository:** https://github.com/Aakryd/wof-lore-assistant  
**Current Milestone:** Phases 0, 1, 2 & 3 Complete — FastAPI REST + SSE Backend Live — Ready for Phase 4 (Local Web Chat UI)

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

### December 22, 2026 — Phase 1 Bench Testing, Phase 2 Hybrid RAG & Iterative Hardening
*(In strict chronological order of execution)*

#### 1. Phase 1 Hands-On Bench Testing & SQLite Debugging
- Tested the Phase 1 CLI and database directly from PowerShell: resolved Windows script execution policy (`RemoteSigned` / direct `.venv\Scripts\...` invocation) and inspected live `data/wof_lore.db` tables, indexes, and FTS5 triggers via SQLite's `sqlite_master` catalog (`python -m sqlite3` lacks `.tables`).
- Recorded hands-on Phase 1 observations: pure keyword search missing paraphrases/typos, need for richer presets and customizable profiles, starter corpus gaps, and generic words in queries like `"Darkstalker's Mother"` matching unrelated unlocked books on `"mother"`.

#### 2. Phase 2 Core Build — Float32 Vector Store, Hybrid RRF & Spoiler-Safe RAG
- Installed `google-genai 3.12.0` and built pluggable `EmbeddingProvider` and `LLMClient` protocols ([providers.py](../src/wof_assistant/providers.py)) supporting Gemini, local Ollama, and deterministic offline hash embeddings.
- Added SQLite `lore_embeddings` (`float32` L2-normalized vector blobs) with **incremental SHA-256 content-hash syncing** and SQL `book_id` pre-filtering prior to exact dot-product cosine similarity ([vectors.py](../src/wof_assistant/vectors.py)).
- Built **Hybrid Search** ([hybrid_search.py](../src/wof_assistant/hybrid_search.py)) combining Phase 1's BM25 rankings with semantic cosine similarity via **Reciprocal Rank Fusion ($k=60$)**, and built the **Spoiler-Safe RAG Orchestrator** ([rag.py](../src/wof_assistant/rag.py)) with strict context-only prompts, inline `[Book Title, Chapter]` citations, a **zero-LLM-call short-circuit** on fully locked topics, one-time `[SPOILER]` overrides, and a `/mode` CLI toggle (**27/27 passing tests**).

#### 3. Live Gemini API Verification & Model Default Update
- Tested Phase 2 live against Google AI Studio: confirmed `gemini-embedding-001` embedded and cached all 23 lore vectors in SQLite, caught Google's retirement of `gemini-2.5-flash` for new API keys (`404 NOT_FOUND`), and updated defaults across code and `.env.example` to **`gemini-3.5-flash-lite`**.

#### 4. Reading-Progress Presets & Custom Profile Creation/Editing
- Added `main_arcs()` and **8 named presets** in [catalog.py](../src/wof_assistant/catalog.py) (including `main_arcs_all` for readers who finished Books 1–16 without *Legends*, *Winglets*, or *Guide*), `delete_user()` in [repository.py](../src/wof_assistant/repository.py), and interactive `/new`, `/edit`, and `/profile` wizards in [cli.py](../src/wof_assistant/cli.py) (**29/29 passing tests**).

#### 5. Architecture Roadmap Refresh & Phase 2 Checkpoint 1 Push (`0f4fbea`)
- Rewrote [roadmap_and_architecture.md](roadmap_and_architecture.md) to reflect the unified SQLite (Relational + FTS5 + `float32` Vector) architecture, persisted the **Two-Checkpoint Git Cadence** in [AGENTS.md](../AGENTS.md), and pushed commit `0f4fbea` to GitHub.

#### 6. Custom Profile Deletion, Protected Presets & Aligned Profile Table UX
- Added interactive profile deletion (`/delete` and `D` menu option) with deliberate uppercase-`Y` confirmation (**31/31 tests**).
- Enforced **undeletable preset profiles** across the DB and repository layers via a forward-migrated `is_preset` column and `PresetProfileError` (**32/32 tests**).
- Added a forward-migrated `description` column on `users`, automatic book-scope summaries (`summarize_unlocked_books()`), and an aligned, progression-sorted CLI profile table (`1 book → 34 books`) showing profile name, book count, and brief description (**33/33 tests**).

#### 7. Live RAG Bench Debugging — `503` Graceful Degradation, Entity Anchoring & Book 9 Lore (`789b253`)
- Live testing `"What caused Turtle to have a fight with his sister?"` uncovered an unhandled upstream `503 UNAVAILABLE` spike, false-positive locked-book warnings triggered by pronouns/common words, and a missing Book 9 summary detail:
  - **Fault-Tolerant `503` Fallback:** Wrapped upstream Gemini/Ollama outages in `LLMServiceError` ([providers.py](../src/wof_assistant/providers.py)) and added automatic graceful degradation in `ask_lore_assistant()` ([rag.py](../src/wof_assistant/rag.py)) so temporary cloud spikes keep the session alive and return spoiler-safe retrieved canon passages + citations directly.
  - **Entity-Anchored Search & Spoiler Peeking:** Expanded pronoun/auxiliary `_STOP_WORDS` (`his`, `her`, `caused`, etc.), raised `min_spoiler_similarity` to `0.68`, and added `extract_entity_anchors()` across [search.py](../src/wof_assistant/search.py) & [hybrid_search.py](../src/wof_assistant/hybrid_search.py) so generic words (`"fight"`, `"sister"`, `"mother"`) never pull unrelated books into citations or trigger false spoiler alerts.
  - **Book 9 Starter Corpus Enrichment:** Expanded `b09_turtle_talons_of_power` in [starter_lore.json](../data/lore/starter_lore.json) with Turtle and Anemone's beach animus duel (**36/36 passing tests**, pushed `789b253`).

---

### December 26, 2026 — Multi-PC Cloud Sync Skill & CLI (`898012c`+)

#### 1. Tracked Personal Engineering Logs Across Machines (`898012c`)
- Committed the user's December 22 [MISTAKES.md](../MISTAKES.md) postmortems and added [DEBUGGING.txt](../DEBUGGING.txt) to Git tracking (both protected as strictly user-owned in [AGENTS.md](../AGENTS.md)) so debugging notes travel automatically across computers.

#### 2. One-Command Multi-PC Handoff (`/sync-pc` Skill + `wof-sync` CLI)
- Created the Git-tracked workspace skill [SKILL.md](../.agents/skills/sync-pc/SKILL.md) so typing `/sync-pc` in Antigravity on *any* cloned computer automatically handles both **Leaving This PC** (running `pytest`, updating snapshots if needed, blocking secrets/`.db`, committing & pushing) and **Arriving on Another PC** (`git pull --ff-only`, `.env` check, `pytest`, and context reload from `docs/`).
- Built the cross-platform CLI helper [sync.py](../src/wof_assistant/sync.py) (`python -m wof_assistant.sync status|push|pull` / `wof-sync`) with a hard staged-file security guard (`find_forbidden_staged_files`) and 4 unit tests in [test_sync.py](../tests/test_sync.py) (**40/40 passing tests**).

---

### December 27, 2026 — Phase 3: Mobile-Ready FastAPI Backend (REST + SSE Streaming)

#### 1. Multi-Turn SQLite Chat Persistence & One-Time Override History Isolation
- Added `conversations` and `messages` tables (`ON DELETE CASCADE`) to [db.py](../src/wof_assistant/db.py) and full conversation CRUD (`create_conversation`, `list_conversations`, `delete_conversation`, `append_message`, `list_messages`) to [repository.py](../src/wof_assistant/repository.py).
- Implemented `filter_safe_conversation_history()` in [rag.py](../src/wof_assistant/rag.py) so turns that used a **one-time spoiler override** are automatically excluded from subsequent normal spoiler-safe turns' prompt history—preventing accepted spoilers from bleeding forward across a multi-turn thread.

#### 2. Token Streaming & FastAPI REST + SSE Service (`src/wof_assistant/api/`)
- Added `generate_stream()` to `GeminiLLMClient` and `OllamaLLMClient` ([providers.py](../src/wof_assistant/providers.py)) and `stream_lore_assistant()` to [rag.py](../src/wof_assistant/rag.py).
- Built typed Pydantic v2 contracts ([schemas.py](../src/wof_assistant/api/schemas.py)), thread-safe `create_app()` factory ([app.py](../src/wof_assistant/api/app.py)), and `uvicorn` launcher ([main.py](../src/wof_assistant/api/main.py)):
  - `GET /health`, `GET /books`, `GET /books/{id}`, `GET /presets`
  - `GET /users`, `GET /users/{id}`, `POST /users` (`201`), `PUT /users/{id}`, `DELETE /users/{id}` (`204`, or `403` for protected preset profiles)
  - `POST /chat` & `POST /chat/stream` (Server-Sent Events `event: delta` + `event: complete` streaming, `403` for `STRICT` mode overrides or cross-user conversation access, and graceful `503` / missing-key fallback)
  - `GET /conversations`, `GET /conversations/{id}`, `DELETE /conversations/{id}`
- Added 8 end-to-end offline `TestClient` integration tests in [test_api.py](../tests/test_api.py) (**48/48 passing tests, 0 warnings**).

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
- [AGENTS.md](../AGENTS.md) — Workspace rules (`MISTAKES.md` & `DEBUGGING.txt` read-only protection + Two-Checkpoint Git Cadence + `/sync-pc`) *(Dec 21–26)*
- [MISTAKES.md](../MISTAKES.md) — User-authored engineering mistake & learning log *(created Dec 21, updated by user Dec 22)*
- [DEBUGGING.txt](../DEBUGGING.txt) — User-authored bench debugging observations *(tracked Dec 26)*
- [.agents/skills/sync-pc/SKILL.md](../.agents/skills/sync-pc/SKILL.md) — Multi-PC cloud handoff skill (`/sync-pc`) *(Dec 26)*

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
- [sync.py](../src/wof_assistant/sync.py) — Cross-platform multi-PC Git sync CLI (`status`, `push`, `pull`) with staged-secret safety guard *(Dec 26)*
- [api/schemas.py](../src/wof_assistant/api/schemas.py) — Pydantic v2 REST & SSE request/response contracts *(Dec 27)*
- [api/app.py](../src/wof_assistant/api/app.py) — FastAPI application factory, dependency state, and `/books`, `/presets`, `/users`, `/chat`, `/chat/stream`, `/conversations` routes *(Dec 27)*
- [api/main.py](../src/wof_assistant/api/main.py) — Uvicorn server launcher (`python -m wof_assistant.api.main` / `wof-api`) *(Dec 27)*

### Automated Test Suite (`tests/` — 48 Tests)
- [test_smoke.py](../tests/test_smoke.py) — 4 tests *(Dec 21)*: package version, Gemini defaults, Ollama override, invalid provider error
- [test_catalog.py](../tests/test_catalog.py) — 5 tests *(4 Dec 21 + 1 Dec 22)*: 34-book scope, `up_to_main_book`, `main_arcs_all` excluding side books, Graphic Novel equivalence, invalid adaptation check
- [test_spoiler_engine.py](../tests/test_spoiler_engine.py) — 12 tests *(9 Dec 21 + 3 Dec 22)*: Book 1 vs. Book 5/16 isolation, Pantala shielding, Graphic Novel unlocks, one-time opt-in reveal preserving saved profile, `allow_spoilers=True`, `STRICT` mode blocking, permanent progress update, Main Arcs shielding *Winglets*, Turtle fight zero false-positive spoiler warnings, Darkstalker's mother zero unrelated hits, FTS5 query sanitizer
- [test_vectors_and_hybrid.py](../tests/test_vectors_and_hybrid.py) — 6 tests *(Dec 22)*: vector linear algebra & `float32` packing, incremental SHA-256 embedding sync, conceptual retrieval without keyword overlap, semantic spoiler peek + override, `STRICT` mode in hybrid search, RRF multi-ranker boost
- [test_rag.py](../tests/test_rag.py) — 5 tests *(Dec 22)*: verified zero locked text inside LLM prompt, zero-LLM-call short-circuit on locked topics, one-time `[SPOILER]` override preserving profile, `503` graceful degradation fallback, Gemini/Ollama provider factory validation
- [test_cli_profiles.py](../tests/test_cli_profiles.py) — 4 tests *(Dec 22)*: preset profiles undeletable (`PresetProfileError`), custom profile deletion, legacy DB forward migration, formatted profile table with descriptions
- [test_sync.py](../tests/test_sync.py) — 4 tests *(Dec 26)*: forbidden staged secret/DB guard, `push` commit & push sequence, `pull` fast-forward + missing `.env` reminder, hard abort & unstage if `.env` is staged
- [test_api.py](../tests/test_api.py) — 8 tests *(Dec 27)*: `/health` & OpenAPI spec, `/books` & `/presets`, custom profile CRUD + `403` preset protection, multi-turn chat persistence + one-time spoiler override history isolation, zero-LLM short-circuit + `STRICT` `403` + conversation ownership isolation, SSE `/chat/stream` token streaming, missing-key startup fallback, and `503` graceful degradation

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
