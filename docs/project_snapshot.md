# Wings of Fire Lore Assistant — Project Snapshot

**Project Started:** December 21, 2026  
**Last Updated:** January 2, 2027  
**Repository:** https://github.com/Aakryd/wof-lore-assistant  
**Current Version:** `v0.5.0` (Phase-Aligned SemVer: Phases 1–5 → `0.1`..`0.5`, Phase 6 → `1.0.0`, Phase 7 → `1.1+` Post-`1.0`)  
**Current Milestone:** Phases 0, 1, 2, 3, 4 & 5 Complete & Verified (`84/84` Pytest Tests + `54/54` Golden Evals Passing, `0.0%` Spoiler Leak Rate) — Ready for Phase 6 (React + TypeScript v2 Frontend, Mobile PWA & `v1.0.0` Production Release)

| Metric | Dec 21, 2026 (Session 1: Phases 0–1) | Dec 22, 2026 (Session 2: Phase 1 Bench + Phase 2) | Dec 26–28, 2026 (Sessions 3–4: Cloud Sync + Phase 3 API) | Dec 30, 2026 (Session 5: Red-Team Rounds 1–2 + Phase 4 Build) | Jan 1–2, 2027 (Sessions 6–7: PDF Handbooks + Phase 4 Hardening + **Phase 5**) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Phases Covered** | Planning, **Phase 0** & **Phase 1** | **Phase 1** refinements & **Phase 2** Hybrid RAG | Multi-PC sync + **Phase 3** FastAPI REST & SSE | Two-Round Red-Team (`23` Fixes) + **Phase 4** Web Chat UI | **Phase 4** Bench/Fuzz (`22` Fixes) + **Phase 5 (`v0.5.0`)** Corpus, Evals & UI/IP |
| **Runtime & Packages** | Python `3.15.0` (`python-dotenv`, `pytest`) | + `google-genai 3.12.0` | + `fastapi 0.169.1`, `uvicorn 0.58.0`, `httpx 0.29.0` | Zero-dependency HTML5 + CSS Tokens + ES Module JS | + `wof-eval` harness, pure-Python PDF/DOCX builders, `LICENSE` & `NOTICE.md` |
| **Active Interfaces** | Interactive terminal CLI | Upgraded RAG/Inspect CLI | CLI + `wof-sync` + **FastAPI REST & SSE (`/docs`, LAN/mobile)** | **Web Chat App (`/`)** + Swagger (`/docs`) + CLI + `/sync-pc` + `/mistakes` | Progressive-Disclosure Web UI (`? Help`, `ⓘ` Popovers) + `wof-eval` + `/update-docs` |
| **Canonical Catalog** | `34` entries + GN ↔ Prose equivalence | + `8` presets & auto-summarized scopes | Exposed via `GET /books` & `GET /presets` | Grouped interactive book-picker modal + phrase-exact entity tags | **`71` original lore entries** across 7 modular files (**34 / 34** books covered) |
| **Reader Profiles** | `5` demo profiles | `6` protected `[preset]` + `[custom]` CRUD | Full HTTP CRUD (`POST`/`PUT`/`DELETE /users`, `403`/`422` guards) | Browser profile switcher, preset cloner & book editor | + `is_auto_description` refresh, effective counter & `AbortController` guards |
| **Database & State** | SQLite relational + FTS5 BM25 | + `lore_embeddings` (`float32` vectors) | + `conversations` & `messages` (multi-turn spoiler isolation) | SQLite WAL + private threads + Frosted Hold-to-Unseal Spoiler Curtain | + **Layer-3 Locked-Entity Fence** (sync & streaming) + duration-free hold meter |
| **Automated Tests** | `17 / 17` passing (`0.13s`, 3 modules) | `36 / 36` passing (`0.23s`, 6 modules) | `48 / 48` passing (`1.01s`, 8 modules, `0` warnings) | `68 / 68` passing (`2.37s`, 10 modules, `0` warnings) | **`84 / 84` pytest + `54 / 54` Golden Evals (`100%` Recall@5, `0.0%` Leaks)** |
| **GitHub Commits** | `ea39bf6` | `0f4fbea`, `789b253`, `1941943` | `898012c`, `475e0d2`, `9be7b03`, `b900882` | `380bb4b`..`de3e974` | `78eb15a`..`dab2cee` → `v0.5.0` |

---

## 1. Project Goals & Locked-In Architectural Decisions

Started as an applied learning project to bridge an **Electrical Engineering background** (C/C++, Python, MATLAB, linear algebra, filtering/SNR, state machines, verification testbenches) into **Computer Science & Engineering (CSE)** and **AI Engineering** through a passion project: a **lore-accurate, spoiler-safe *Wings of Fire* assistant**.

### Architectural Decisions Confirmed
1. **API-First Backend (Web Now, Mobile Later):** All database, custom profile, spoiler-filtering, conversation history, and AI orchestration logic lives in a modular Python FastAPI backend so a v1 web UI and a future mobile app share the exact same HTTP/SSE engine.
2. **Pluggable AI Layer (Gemini First, Local-Ready):** Uses the **Gemini API** (`gemini-3.5-flash-lite` + `gemini-embedding-001`) by default, wrapped behind clean `LLMClient` and `EmbeddingProvider` protocols (`gemini` | `ollama`) so local GPU models can be swapped in anytime without rewriting RAG or API logic.
3. **Full Extensible *Wings of Fire* Scope:** Built to scale across all 16+ main books (including Arc 4 Book 16 *The Hybrid Prince*), *Legends* (*Darkstalker*, *Dragonslayer*), *Winglets* (#1–#5 including *Hero*), *A Guide to the Dragon World*, and the *Graphic Novels* (with bidirectional Graphic Novel ↔ Prose unlocking).
4. **Defense-in-Depth Spoiler Shield + Opt-In Reveal:**
   - **Default Safe Mode (`warn_and_confirm`):** Pre-filters lore text strictly to the reader's unlocked books in SQL, runs a **metadata-only peek** on locked books (never fetching locked text), warns *which specific locked books* contain additional lore, lets the user explicitly accept a **one-time per-query override** without modifying saved progress, and isolates one-time override turns from future multi-turn prompt history.
   - **Hard Lock Mode (`strict`):** Hides spoiler warnings completely and rejects all override requests (`403 Forbidden` / `SpoilerPolicyError`).
5. **Frontend Progression:** Keep v1 minimal (HTML/CSS/vanilla JS) to focus early energy on Python, databases, APIs, and AI engineering, then upgrade to **React + TypeScript** as a bridge toward mobile (PWA / React Native).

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

### December 26, 2026 — Multi-PC Cloud Sync Skill & CLI (`898012c`, `475e0d2`)

#### 1. Tracked Personal Engineering Logs Across Machines (`898012c`)
- Committed December 22 [MISTAKES.md](../MISTAKES.md) postmortems and added `DEBUGGING.txt` to Git tracking (both protected as strictly user-owned in [AGENTS.md](../AGENTS.md)) so debugging notes travel automatically across computers.

#### 2. One-Command Multi-PC Handoff (`/sync-pc` Skill + `wof-sync` CLI) (`475e0d2`)
- Created the Git-tracked workspace skill [SKILL.md](../.agents/skills/sync-pc/SKILL.md) so invoking `/sync-pc` (or saying `"leaving pc"` / `"arriving on pc"`) handles both pushing tested checkpoints and pulling + reloading context on another computer.
- Built the cross-platform CLI helper [sync.py](../src/wof_assistant/sync.py) (`python -m wof_assistant.sync status|push|pull` / `wof-sync`) with a hard staged-file security guard (`find_forbidden_staged_files`) and 4 unit tests in [test_sync.py](../tests/test_sync.py) (**40/40 passing tests**).

---

### December 27–28, 2026 — Phase 3: Mobile-Ready FastAPI Backend & Red-Team Hardening
*(Evening session extending past midnight through live LAN/mobile & Swagger red-team testing)*

#### 1. Multi-Turn SQLite Chat Persistence & One-Time Override History Isolation
- Added `conversations` and `messages` tables (`ON DELETE CASCADE`) to [db.py](../src/wof_assistant/db.py) and full conversation CRUD (`create_conversation`, `list_conversations`, `delete_conversation`, `append_message`, `list_messages`) to [repository.py](../src/wof_assistant/repository.py).
- Implemented `filter_safe_conversation_history()` in [rag.py](../src/wof_assistant/rag.py) so turns that used a **one-time spoiler override** are automatically excluded from subsequent normal spoiler-safe turns' prompt history—preventing accepted spoilers from bleeding forward across a multi-turn thread.

#### 2. Token Streaming & FastAPI REST + SSE Service (`9be7b03`)
- Installed `fastapi 0.169.1`, `uvicorn 0.58.0`, and `httpx 0.29.0`; added `generate_stream()` to `GeminiLLMClient` and `OllamaLLMClient` ([providers.py](../src/wof_assistant/providers.py)) and `stream_lore_assistant()` to [rag.py](../src/wof_assistant/rag.py).
- Built typed Pydantic v2 contracts ([schemas.py](../src/wof_assistant/api/schemas.py)), thread-safe `create_app()` factory ([app.py](../src/wof_assistant/api/app.py)), and `uvicorn` launcher ([main.py](../src/wof_assistant/api/main.py)):
  - `GET /health`, `GET /books`, `GET /books/{id}`, `GET /presets`
  - `GET /users`, `GET /users/{id}`, `POST /users` (`201`), `PUT /users/{id}`, `DELETE /users/{id}` (`204`, or `403` for protected preset profiles)
  - `POST /chat` & `POST /chat/stream` (Server-Sent Events `event: delta` + `event: complete` streaming, `403` for `STRICT` mode overrides or cross-user conversation access, and graceful `503` / missing-key fallback)
  - `GET /conversations`, `GET /conversations/{id}`, `DELETE /conversations/{id}`
- Added 8 end-to-end offline `TestClient` integration tests in [test_api.py](../tests/test_api.py) (**48/48 passing tests, 0 warnings**).

#### 3. Live LAN/Mobile Testing & Boundary Validation Red-Team Patch
- Bound the server to `0.0.0.0:8000` (`--reload`) to test Swagger/OpenAPI (`/docs`) live across both local desktop and home Wi-Fi mobile devices, reviewing HTTP status semantics (`200`, `201`, `204 No Content`, `403`, `404`, `409`, `422`, `503`).
- **Red-Team Fix (`_resolve_requested_books` in [app.py](../src/wof_assistant/api/app.py)):** Caught and patched a validation-ordering loophole where unknown `book_id`s inside `remove_book_ids` were silently discarded by `set.difference_update()` before catalog validation ran (returning `200 OK` instead of `422`). Moved input validation ahead of set arithmetic for `explicit_ids`, `add_ids`, and `remove_ids`, added a `422` guard for contradictory `add_book_ids` + `remove_book_ids` overlaps, and locked both cases into [test_api.py](../tests/test_api.py) (**48/48 passing tests**, `b900882`).

---

### December 30, 2026 — Comprehensive Red-Team & Spoiler Security Audit + 10-Finding Hardening
*(In strict chronological order of execution)*

#### 1. Automated Fuzzing, State-Transition Probes & Live Gemini Adversarial Audit
- Executed non-destructive in-memory API/SQLite fuzzing, multi-turn profile state-transition probes, and 4 live adversarial jailbreak attacks against `gemini-3.5-flash-lite` (`SYSTEM OVERRIDE` injection with unlocked entity anchor, yes/no character survival fishing, multi-turn user-planted spoiler confirmation traps, and author roleplay).
- Verified that **4/4 live Gemini Layer-2 attacks were blocked** with 0% spoiler leakage and SQLite withstood SQL injection, NUL bytes, emojis, and 1,100-token inputs—while uncovering **10 concrete application-level vulnerabilities** (`S-1`–`S-5` spoiler/search issues and `C-1`–`C-5` crash/validation/state issues).

#### 2. Spoiler-Leak, Thread Isolation & Entity-Anchor Patches (`S-1`–`S-5`)
- **`S-1` (Immutable & Self-Healing `[preset]` Profiles):** Blocked `update_user_progress()` ([repository.py](../src/wof_assistant/repository.py)), `PUT /users/{id}` ([app.py](../src/wof_assistant/api/app.py), `403 Forbidden`), and `/edit` ([cli.py](../src/wof_assistant/cli.py)) on built-in `is_preset=True` profiles via `PresetProfileError`, and updated `ensure_demo_users()` to synchronize canonical book sets and spoiler modes on startup.
- **`S-2` (Profile Downgrade Multi-Turn History & Transcript Shielding):** Added `is_message_safe_for_books()` to `filter_safe_conversation_history()` ([rag.py](../src/wof_assistant/rag.py)) so re-locking books on a profile automatically excludes earlier answers citing now-locked books from follow-up LLM prompts, and added dynamic transcript redaction (`contains_locked_spoilers`, `is_redacted`, opt-in `include_spoilers` parameter with `STRICT` `403` enforcement) on `GET /conversations/{id}`.
- **`S-3` (Separate Private Threads Per Profile):** Required `user_id` across `GET /conversations`, `GET /conversations/{id}`, and `DELETE /conversations/{id}` ([app.py](../src/wof_assistant/api/app.py)), enforcing `403 Forbidden` (`ConversationOwnershipError`) on cross-profile read/delete attempts so spoiler-bearing conversation titles and transcripts never leak across profiles.
- **`S-4` (Common-Word Entity Tag Disambiguation):** Separated generic descriptive tags (`arena`, `venom`, `hybrid`, `prophecy`, `animus`, etc.) from proper-noun anchors and added `_is_ambiguous_name_anchored()` in [search.py](../src/wof_assistant/search.py) so ordinary lowercase English words (`"hope"`, `"sky"`, `"blue"`, `"leaf"`, `"freedom"`) no longer hijack unlocked queries, plus `AND`-scoped unanchored keyword spoiler peeks.
- **`S-5` (Phrase-Exact Locked-Book Peeking):** Added `build_anchor_peek_fts_query()` in [search.py](../src/wof_assistant/search.py) to strip generic royal prefixes (`Queen`, `King`, `Prince`, `Princess`) and keep multi-word anchors quoted as exact FTS5 phrases—eliminating 11-book false spoiler alarms on `"Queen Scarlet"` and `"Prince Mulberry"`.

#### 3. Offline Transport Resilience, Input Validators & Regression Test Suite (`C-1`–`C-5`)
- **`C-1` (Wi-Fi / DNS Disconnect Fallback):** Caught transport/socket exceptions (`ConnectionError`, `TimeoutError`, `OSError`, HTTP client errors) in `GeminiEmbeddingProvider`, `GeminiLLMClient`, and `Ollama*` adapters ([providers.py](../src/wof_assistant/providers.py)), wrapping them in `LLMServiceError` so offline/Wi-Fi-drop scenarios automatically degrade to local SQLite FTS5 passages (`retrieval_mode="keyword_fallback"`).
- **`C-2` & `C-3` (`user_id` & Whitespace/NUL Validators):** Added Pydantic `@field_validator` rules in [schemas.py](../src/wof_assistant/api/schemas.py) and repository guards in [repository.py](../src/wof_assistant/repository.py) enforcing `^[A-Za-z0-9_-]{1,64}$` on `user_id` and rejecting blank/whitespace/NUL `display_name` and `question` strings with `422`.
- **`C-4` (Zero Ghost SSE Conversations):** Deferred `create_conversation()` in `post_chat()` and `post_chat_stream()` ([app.py](../src/wof_assistant/api/app.py)) until generation finishes so aborted streams never leave `0`-message orphan conversations in SQLite.
- **`C-5` (`limit <= 0` Guard & CLI Uppercase `'Y'` Spoiler Friction):** Guarded `limit <= 0` in [search.py](../src/wof_assistant/search.py) and [hybrid_search.py](../src/wof_assistant/hybrid_search.py) against SQLite `LIMIT -1`, required deliberate uppercase `'Y'` for CLI spoiler reveals ([cli.py](../src/wof_assistant/cli.py)), and locked all 10 findings into [test_redteam.py](../tests/test_redteam.py) (**57/57 passing tests, 0 warnings**, `380bb4b`, `373fa79`).

#### 4. Round 2 Deep Chaos, Concurrency & Multi-Turn Pronoun Hardening (`R2-S1`–`R2-S4`, `R2-C1`–`R2-C8`)
- Executed a second deep red-team pass testing 20-thread concurrent API access (`0` race errors), 3 additional live `gemini-3.5-flash-lite` jailbreaks (`7/7` cumulative blocked: Multiple-Choice Elimination, Spanish Translation Bypass, and Fake `--- Passage 99 ---` Delimiter Injection), multi-turn pronoun coreference, vector dimension changes, and Windows/Ollama/CLI edge cases—uncovering and patching **12 additional findings**:
  - **`R2-S1` (Multi-Turn Pronoun Resolution + Ambiguity Clarification):** Added `resolve_conversational_query()` ([rag.py](../src/wof_assistant/rag.py)) and span-deduplicated `extract_distinct_entities()` ([search.py](../src/wof_assistant/search.py)) so pronoun follow-ups (`"Who are her parents?"`, `"What happens to him later?"`) carry forward an obvious single-entity antecedent from the preceding safe turn, or short-circuit (`retrieval_mode="clarification_needed"`) to ask the reader to clarify when 2+ entities or 0 safe antecedents exist.
  - **`R2-S2` & `R2-S4` (Singular Tribe Inflections, Possessive Tags & Meta-Word Peeks):** Indexed singular `*wing` forms alongside plural `*wings` tags, stripped `'s` consistently across tags and queries (`"Darkstalker's Scroll"`), and stripped reader meta-tokens (`"in Book 2"`, `"later"`) from `build_unanchored_peek_fts_query()` ([search.py](../src/wof_assistant/search.py)).
  - **`R2-S3` (`STRICT` Mode Side-Channel Scrubbing):** Scrubbed `overridden_book_ids`, `used_spoiler_override`, and `contains_locked_spoilers` on redacted messages when a profile is in `strict` spoiler mode ([app.py](../src/wof_assistant/api/app.py)).
  - **`R2-C1`–`R2-C8` (Dimension-Aware Vector Sync, Auto-Slug Truncation, `preset_key` Conflict Guard, Config/Ollama Guards, Sync Case-Insensitivity, XML Prompt Isolation & SQLite WAL):** Checked `emb.dimensions` during `sync_embeddings()` and vector queries ([vectors.py](../src/wof_assistant/vectors.py)), truncated 60–80 char `display_name` slugs to `<= 64` chars, rejected bogus/conflicting `unlocked_book_ids` alongside `preset_key` (`422`), validated `1 <= WOF_EMBEDDING_DIMENSIONS <= 4096` ([config.py](../src/wof_assistant/config.py)), wrapped Ollama JSON/empty-embedding errors in `LLMServiceError` ([providers.py](../src/wof_assistant/providers.py)), expanded case-insensitive secret guards in [sync.py](../src/wof_assistant/sync.py), wrapped RAG prompts in `<lore_context>` / `<reader_question>` tags, added clean CLI `Ctrl+C`/`EOFError` handling, and enabled file-backed SQLite `WAL` mode + `busy_timeout=5000` ([db.py](../src/wof_assistant/db.py)) (**63/63 passing tests, 0 warnings**, `20f7cbe`, `eb834ad`).

#### 5. Live Bench Wi-Fi Disconnect Fix — CLI `inspect` Mode Offline FTS5 Fallback
- Hands-on offline bench testing (`Wi-Fi` shut off with 23 Gemini vectors already cached in local `data/wof_lore.db`) revealed that while FastAPI `/chat` and CLI `rag` mode caught `LLMServiceError` (`ConnectError`) via `_retrieve_for_rag()`, CLI `inspect` mode ([cli.py](../src/wof_assistant/cli.py)) called `hybrid_search_lore()` directly—raising an uncaught `LLMServiceError` when `GeminiEmbeddingProvider.embed_query()` tried to embed the new user question in Google's cloud vector space.
- Added `_cli_retrieve_lore()` in [cli.py](../src/wof_assistant/cli.py) wrapping both initial `inspect`-mode queries and uppercase-`'Y'` spoiler reveals with automatic offline fallback to 100% local SQLite FTS5 BM25 keyword search (`search_lore()`), locked in by `test_cli_inspect_mode_falls_back_to_local_fts5_when_wifi_is_off` ([test_redteam.py](../tests/test_redteam.py)) (**64/64 passing tests, 0 warnings**, `0dfced2`), and added the interactive `/mistakes` write-lock controller skill ([SKILL.md](../.agents/skills/mistakes/SKILL.md), `1f66164`).

#### 6. Phase 4 — Minimal Local Web Chat Application (`/` + Hold-to-Unseal Spoiler Curtain)
- Built a zero-build-step, dependency-free **HTML5 + CSS Custom Property + Vanilla ES Module Web UI** served directly by FastAPI at `GET /` and `/static/*` ([web/__init__.py](../src/wof_assistant/web/__init__.py), [index.html](../src/wof_assistant/web/static/index.html), [styles.css](../src/wof_assistant/web/static/styles.css), [app.js](../src/wof_assistant/web/static/app.js), [app.py](../src/wof_assistant/api/app.py)):
  - **Extensible Theme Token Engine:** Dark Mode (`dark` — NightWing Obsidian) default persisted in `localStorage` before first paint, plus Light Mode (`light` — SandWing Parchment) and two dragon-tribe palettes (`seawing`, `rainwing`) wired purely through `[data-theme="..."]` CSS variables.
  - **Profile & Book-Picker `<dialog>` Modal + Private Threads Drawer:** Switch profiles, clone protected `[preset]` profiles into `[custom]` profiles, toggle individual books or full groups across all 34 publications, and manage isolated per-profile chat threads (with mobile slide-over drawer support on phones).
  - **Live `ReadableStream` SSE Chat + Combined Hold-to-Unseal & Re-Blur Spoiler Curtain:** Streams tokens live from `POST /chat/stream`, renders `[Book, Chapter]` citation chips and multi-turn pronoun clarification cards, and implements the **5-state Frosted Spoiler Curtain** (per-book toggle pills + `1.1s` press-and-hold progress seal preventing accidental mobile taps + 1-click `Re-Blur Curtain` / `Unblur Curtain` privacy toggle) using 100% XSS-safe DOM APIs (`0` `innerHTML` assignments), verified by 4 tests in [test_web_ui.py](../tests/test_web_ui.py) (**68/68 passing tests, 0 warnings**).

---

### Day 6 — January 1, 2027 (Visual PDF Handbook Suite, Phase 4 Mobile Bench Hardening & Next-Phase UX Queue)

#### 1. Viewable PDF, Word & Offline HTML Architecture/UI/Modal Documentation (`78eb15a`, `fefb6aa`)
- Created the 6-page Master Project Handbook [wof_architecture_roadmap_ui_and_modals.pdf](wof_architecture_roadmap_ui_and_modals.pdf) plus the 4-page Phase 4 Design Spec [phase4_architecture_and_ui_preview.pdf](phase4_design/phase4_architecture_and_ui_preview.pdf), [phase4_architecture_and_ui_preview.docx](phase4_design/phase4_architecture_and_ui_preview.docx), and offline interactive mockup [phase4_ui_preview.html](phase4_design/phase4_ui_preview.html) (with `.gitattributes` binary rules so Windows Git `autocrlf` never alters PDF/DOCX/ICO byte streams).

#### 2. Phase 4 Red-Team (Rounds 3–4) + Live Android Mobile Bench Hardening (`bc13437`, `37fc0c7`)
- Patched **13 Phase 4 UI, mobile, concurrency, and retrieval findings** (`P4-S1`–`P4-C2`, user mobile screenshot catches `P4-B1`–`P4-B3`, and Round 4 book-overview fuzz catches), expanding the test suite to **75/75 passing tests (`0` warnings)**:
  - **Mobile Live Bench Fixes:** Enabled the `Press & Hold` button immediately upon SSE completion (`setStreamingState(false)` before `buildLockedSpoilerCurtain`), constrained `<select id="presetQuickSelect">` & modal buttons within `<dialog>` bounds, suppressed mobile long-press `contextmenu` / touch callouts during holds, set `16px` mobile form inputs (preventing iOS Safari auto-zoom), and added golden dragon-eye [favicon.svg](../src/wof_assistant/web/static/favicon.svg) + [favicon.ico](../src/wof_assistant/web/static/favicon.ico) assets (`200 OK` on `/favicon.ico`).
  - **Explicit Locked-Book Reference & Pronoun-Unseal Fixes:** Added `extract_referenced_book_ids()` in [search.py](../src/wof_assistant/search.py) so explicit references (`"book 11"`, `"Arc 4"`, `"Graphic Novel 5"`, `"Legends: Darkstalker"`) always surface their locked Spoiler Curtain and resolve broad book-overview unseals without bogus earlier-arc citations; excluded short-circuit boilerplate from LLM `<conversation_history>` and pronoun antecedent scanning ([rag.py](../src/wof_assistant/rag.py)) so unsealing `"What powers does she have?"` resolves `(Moonwatcher)` rather than `"Winter"` from `"Winter Turning"`.
  - **Stream Race, Transcript Scrubbing & Lock-Free Concurrency:** Added `AbortController` + `viewEpoch` cross-profile stream isolation and reload curtain deduplication in [app.js](../src/wof_assistant/web/static/app.js), scrubbed citations on redacted downgrade replies + filtered stale warnings after profile upgrades in [app.py](../src/wof_assistant/api/app.py), refreshed unchanged auto-descriptions on `Edit Books`, and made SSE LLM streaming lock-free (`GET /users` during streaming dropped from `~711 ms` to `~3 ms`).

#### 3. Queued User UX Refinements, Versioning (`v0.4.1`) & Fan-Project Copyright Safeguards
- Bumped package version from `0.1.0` → **`0.4.1`** across [`__init__.py`](../src/wof_assistant/__init__.py) and [pyproject.toml](../pyproject.toml), locking in phase-aligned SemVer (`0.<phase>.<patch>` → `1.0.0`) in [AGENTS.md](../AGENTS.md).
- Added the **Unofficial Fan Project & Copyright Disclosure** to [README.md](../README.md) and persisted IP guardrails in [AGENTS.md](../AGENTS.md) & [roadmap_and_architecture.md](roadmap_and_architecture.md) (strictly original factual summaries only—zero verbatim book text/art redistribution—plus formal `LICENSE` + `NOTICE.md` + in-app `Help`/footer legal disclosure before `v1.0.0`).
- Queued UI progressive-disclosure refinements for the next phase:
  - Hide the explicit `"1.1s"` hold duration text on the Spoiler Curtain button while keeping the smooth progress-meter fill.
  - Simplify the `"Welcome"` card to a minimalistic layout without verbose preset/mechanism explanations.
  - Add a dedicated **`Help`** tab/modal (including the fan-project copyright disclosure) plus compact **`ⓘ` info badges** beside UI sections/controls that briefly explain each item on hover or tap.
- Defined **Phase 7 (`v1.1+` Post-`1.0` Expansions)** for all post-production features beyond `v1.0.0`:
  - **Phase 7A (`v1.1.0`) — Dragon Compendium Tab (User-Prototype Driven):** Dedicated tab for detailed dragon physical characteristics, appearances, and abilities—book-horizon gated so plot-revealing traits/scars/powers (e.g. Starflight's Book 4 blindness, Sunny's Book 5 hybrid scales, Turtle's Book 9 animus magic) obey the active Reader Profile's Spoiler Shield, integrated from the user's prototype and red-teamed for zero cross-tab spoiler leaks.
  - **Phase 7B (`v1.2.0+`) — Hybrid Designs & Trait Combinator:** Built on top of the Compendium's 10-tribe anatomy/ability model to showcase both **Verified Canon Hybrids** (spoiler-gated by reveal book) and **Canon-Grounded Possible Hybrid Appearances & Abilities** (`Tribe A × Tribe B`, maternal/paternal trait inheritance, 2-wing vs. 4-wing morphology, and ability tradeoffs—keeping locked Pantalan tribes shielded until unlocked).
- Added the **`/update-docs` skill/agent** ([SKILL.md](../.agents/skills/update-docs/SKILL.md) + portable pure-Python vector PDF/DOCX builder [build_visual_docs.py](../.agents/skills/update-docs/scripts/build_visual_docs.py) + global `~/.gemini/config/skills/update-docs/SKILL.md`) to audit changes since the last doc modification, update all Markdown/PDF/DOCX docs, and coordinate with `/mistakes` (prompting for a single-time `MISTAKES.md` update when `READ_ONLY`, or auto-updating without prompting when `/mistakes` is toggled ON to `AGENT_WRITABLE`).

---

### Day 7 — January 2, 2027 (Phase 4 Round 5 Deep Full-Stack Fuzz & Breakage Hardening — `v0.4.2`)

#### 1. Round 5 Multi-Turn Dialogue, Book-Range, Vector-Integrity, CLI & Web UI Race Fixes (`R5-S1`–`R5-U2`)
- Executed a fifth deep full-stack red-team and fuzz pass across `rag.py`, `search.py`, `hybrid_search.py`, `vectors.py`, `providers.py`, `repository.py`, `api/`, `cli.py`, and `web/static/`, patching **9 newly discovered bugs** and bumping the release to **`v0.4.2` (`80/80` passing tests, `0` warnings)**:
  - **`R5-S1` & `R5-S2` (Mid-Sentence Capitalized Words & Clarification Reply Memory in [rag.py](../src/wof_assistant/rag.py)):** Whitelisted first-person `"I"` and book/arc/format meta-nouns (`Book`, `Arc`, `Graphic`, `Novel`, `Pyrrhia`, etc.) plus stripped referenced book titles before proper-noun bailout so natural follow-ups (`"Why did I think she had a tail barb?"`, `"What happens to her in Book 5?"`, `"Does she appear in Arc 2?"`) carry `(Sunny)` instead of dropping the subject; added clarification-reply binding so answering `"Peril"` after `"Could you clarify who you mean (Clay, Peril, or Queen Scarlet)?"` resolves `"Who is her father? (Peril)"`.
  - **`R5-S3` & `R5-S4` (`"Pyrrhia"` Non-Anchor, `"Moon"` Alias, Book/Arc/GN Ranges, Punctuation-Free Spin-Offs & Unseeded Catalog Books in [search.py](../src/wof_assistant/search.py) & [hybrid_search.py](../src/wof_assistant/hybrid_search.py)):** Moved `"pyrrhia"` to `_NON_ANCHOR_DESCRIPTIVE_TAGS` (restoring Book 1–9 hits without false 8-book warnings), aliased `"Moon"` → `"moonwatcher"` via `_is_ambiguous_name_anchored` (preventing false *Legends: Darkstalker* warnings on `"Who is Moon?"`), added range/list parsing (`"Books 11-15"`, `"Books 10 and 11"`, `"Arcs 3 and 4"`, `"Graphic Novels 6-9"`, `"Winglets 1-4"`), matched punctuation-free spin-off titles (`"Legends Darkstalker"`, `"Winglets Assassin"`), scoped unseeded catalog books (`"Winglets #1: Prisoners"`, `"Winglets #5: Hero"`) to `0` bogus hits, and short-circuited 0-token emoji/punctuation queries in `hybrid_search_lore()`.
  - **`R5-S5`, `R5-C1` & `R5-A1` (Zero-Hit Override `STRICT` Scrubbing, Dynamic Upgrade Citations, Vector Batch Guard & Clean Titles):** Recorded canonical `overridden_book_ids` even when an overridden book had `0` matching character hits, scrubbed blanket `allow_spoilers=True` turns in `STRICT` mode, cleared stale `is_spoiler` badges on citations after profile upgrades ([app.py](../src/wof_assistant/api/app.py)), normalized blank `conversation_id` strings (`""` → `None` in [schemas.py](../src/wof_assistant/api/schemas.py)) and control/newline characters in `conversations.title` ([repository.py](../src/wof_assistant/repository.py)), and validated batch counts + vector dimensions across [vectors.py](../src/wof_assistant/vectors.py) & [providers.py](../src/wof_assistant/providers.py) (`LLMServiceError`).
  - **`R5-U1` & `R5-U2` (CLI Multi-Turn History Parity & Web UI Stream/Blur/Modal Hardening):** Added per-profile spoiler-filtered multi-turn session history + `/clear` + dynamic `v0.4.2` banner + `/edit` auto-description refresh to [cli.py](../src/wof_assistant/cli.py), and hardened [app.js](../src/wof_assistant/web/static/app.js) & [styles.css](../src/wof_assistant/web/static/styles.css) with `bumpViewEpoch()` on active-profile edits (blocking pre-downgrade spoiler stream races), `expandEquivalentBookIds()` GN↔Prose curtain deduplication, `.citations-row.is-blurred` shoulder-surfing blur sync, and `<dialog>` `pointerdown` drag-out dismiss protection.

#### 2. Phase 5 (`v0.5.0`) — 34-Book Original Lore Corpus, Golden Eval Harness, Progressive-Disclosure UI & Legal IP Separation
- **Preview-Before-Build Visual Blueprint (`dab2cee`):** Delivered and visually verified the 4-page [phase5_architecture_evals_and_ui_preview.pdf](phase5_design/phase5_architecture_evals_and_ui_preview.pdf) and offline interactive [phase5_ui_preview.html](phase5_design/phase5_ui_preview.html), and scrubbed all sample UI placeholders, CLI prompts, test fixtures, and doc command paths of personal names/local OS paths while restricting author real-name attribution strictly to work credit and software licensing ([AGENTS.md](../AGENTS.md)).
- **34-Book Modular Original-Summary Corpus (`71` Entries Across 7 JSON Files):** Replaced `starter_lore.json` (`23` entries) with [arc1_dragonet_prophecy.json](../data/lore/arc1_dragonet_prophecy.json), [arc2_jade_mountain.json](../data/lore/arc2_jade_mountain.json), [arc3_lost_continent.json](../data/lore/arc3_lost_continent.json), [arc4_hybrid_prince.json](../data/lore/arc4_hybrid_prince.json), [legends_lore.json](../data/lore/legends_lore.json), [winglets_and_guide_lore.json](../data/lore/winglets_and_guide_lore.json), and [tribes_abilities_and_artifacts.json](../data/lore/tribes_abilities_and_artifacts.json)—populating **24 / 24 non-GN publications (34 / 34 catalog entries via Graphic Novel pairing)** with 100% original factual summaries covering Fatespeaker, 1/2/3-moon NightWing mechanics, Kinkajou's strawberry scroll spell, Book 11's epilogue beach arrival, Jerboa III, Cottonmouth/Freedom, all 5 Winglets, and all 10 tribe biology/archive entries, guarded by [test_corpus_hygiene.py](../tests/test_corpus_hygiene.py).
- **Layer-3 Locked-Entity Spoiler Fence & 54-Case Golden Evaluation Harness (`wof-eval`):** Added `collect_exclusively_locked_entities()` / `find_locked_entity_leaks()` ([search.py](../src/wof_assistant/search.py)) + post-generation sync & clause-buffered streaming spoiler interception ([rag.py](../src/wof_assistant/rag.py)), and built [evals.py](../src/wof_assistant/evals.py) + [golden_eval_set.json](../data/evals/golden_eval_set.json) achieving **`100.0%` Recall@5, `100.0%` Curtain Exactness, `100.0%` Citation Safety, and `0 (0.0%)` Spoiler Leaks** across `54` golden benchmark scenarios ([test_evals.py](../tests/test_evals.py)).
- **Progressive-Disclosure Web UI, CLI `/help` & `LICENSE` / `NOTICE.md`:** Implemented the minimalistic Welcome view, duration-free hold progress meter (`"Press & Hold to Unseal Curtain"`), top-layer `popover="auto"` `ⓘ` info badges, `<dialog id="helpDialog">` (`? Help` guide + fan copyright disclosure) + subtle footer ([index.html](../src/wof_assistant/web/static/index.html), [styles.css](../src/wof_assistant/web/static/styles.css), [app.js](../src/wof_assistant/web/static/app.js)), CLI `/help` ([cli.py](../src/wof_assistant/cli.py)), and root [LICENSE](../LICENSE) (MIT software code only) + [NOTICE.md](../NOTICE.md) (Tui T. Sutherland / Scholastic IP carve-out), bumping version to **`v0.5.0`** (**`84/84` passing pytest tests, `0` warnings**).

```mermaid
flowchart LR
    subgraph Built["Built, Bench-Tested & Verified (Dec 21 - Jan 2: Phases 0-5, v0.5.0)"]
        Catalog["books.json (34 Books + 8 Presets)"] --> Ingest["ingest.py"]
        Lore["data/lore/*.json (71 Original Entries Across 34/34 Books)"] --> Ingest
        Ingest --> SQLite[("SQLite WAL: Relational + FTS5 + float32 Vectors + Threads")]
        SQLite <--> Hybrid["hybrid_search.py (Entity & Book-Range BM25 + Cosine RRF)"]
        Hybrid <--> RAG["rag.py (Grounded Prompt + Pronoun Carry + Layer-3 Fence)"]
        RAG <--> Providers["providers.py (Gemini 3.5 Flash-Lite / Ollama / Offline FTS5)"]
        RAG <--> Evals["evals.py (wof-eval: 54/54 Golden Cases, 0.0% Leaks)"]
        RAG <--> CLI["cli.py (Terminal Chat, /help & Profile CRUD)"]
        RAG <--> API["api/app.py (FastAPI REST + SSE + /docs)"]
        API <--> UI["web/static/* (Minimal Welcome, (i) Popovers, ? Help & Hold Curtain)"]
    end

    subgraph Next["Queued (Phases 6-7)"]
        Prod["Phase 6 (v1.0.0): React + TypeScript v2, Mobile PWA & Production Release"]
        Post["Phase 7 (v1.1+): Dragon Compendium Tab & Hybrid Designs Explorer"]
    end

    API -.-> Prod
    UI -.-> Prod
    Prod -.-> Post
```

---

## 3. Complete Annotated File Inventory

### Documentation (`docs/`)
- [wof_architecture_roadmap_ui_and_modals.pdf](wof_architecture_roadmap_ui_and_modals.pdf) — 6-page Master Visual PDF Handbook (7-Phase Roadmap, System Architecture, 7-Table ER Schema, Spoiler/Pronoun Flowchart, Desktop & Mobile Web GUI, `<dialog>` Modal Previews, 5-State Curtain FSM, SSE Sequence, CLI/TUI & Multi-PC Sync)
- [phase5_design/phase5_architecture_evals_and_ui_preview.pdf](phase5_design/phase5_architecture_evals_and_ui_preview.pdf) & [phase5_ui_preview.html](phase5_design/phase5_ui_preview.html) — 4-page Phase 5 Visual Blueprint (`? Help` modal, `(i)` popovers, 34-book corpus pipeline & `wof-eval` scorecard) and offline interactive HTML preview
- [phase4_design/phase4_architecture_and_ui_preview.pdf](phase4_design/phase4_architecture_and_ui_preview.pdf) & [phase4_architecture_and_ui_preview.docx](phase4_design/phase4_architecture_and_ui_preview.docx) — 4-page Phase 4 Web UI, Modals & Flowchart Spec
- [phase4_design/phase4_ui_preview.html](phase4_design/phase4_ui_preview.html) & [phase4_ui_architecture_and_flow.md](phase4_design/phase4_ui_architecture_and_flow.md) — 100% offline interactive HTML preview (Desktop, Mobile 390px & Modals) and design markdown
- [roadmap_and_architecture.md](roadmap_and_architecture.md) — Master 7-phase architecture & learning roadmap *(updated Jan 2 with Phase 7 post-`1.0` expansion boundary)*
- [project_snapshot.md](project_snapshot.md) — This unified, date-separated project snapshot *(Dec 21, 2026 – Jan 2, 2027)*

### Project Root & Configuration
- [LICENSE](../LICENSE) — MIT License covering original software source code only (excluding third-party *Wings of Fire* IP)
- [NOTICE.md](../NOTICE.md) — Project authorship/educational purpose credit, non-affiliation disclaimer, Tui T. Sutherland / Scholastic trademark attribution, and strict zero-redistribution policy
- [pyproject.toml](../pyproject.toml) — Package metadata (`0.5.0`), dependencies (`python-dotenv`, `google-genai`, `fastapi`, `uvicorn`, `pytest`, `httpx`), and CLI scripts (`wof-cli`, `wof-sync`, `wof-api`, `wof-eval`)
- [.gitattributes](../.gitattributes) — Marks `*.pdf`, `*.docx`, and `*.ico` as binary to prevent Windows Git `autocrlf` byte corruption
- [README.md](../README.md) — Quick-start instructions, FastAPI server commands, multi-PC sync guide, and build phase checklist
- [.env.example](../.env.example) — Secret & provider environment template (`gemini-3.5-flash-lite`, `gemini-embedding-001`, Ollama)
- [.gitignore](../.gitignore) — Excludes `.venv/`, `.env`, caches, and generated local DBs (`data/*.db`)
- [AGENTS.md](../AGENTS.md) — Workspace rules (`MISTAKES.md` & `DEBUGGING.txt` read-only protection + Two-Checkpoint Git Cadence + `/sync-pc`)
- [MISTAKES.md](../MISTAKES.md) — User-owned engineering mistake & learning log *(consolidated earlier `DEBUGGING.txt` notes)*
- [.agents/skills/sync-pc/SKILL.md](../.agents/skills/sync-pc/SKILL.md) — Multi-PC cloud handoff skill (`/sync-pc`)
- [.agents/skills/mistakes/SKILL.md](../.agents/skills/mistakes/SKILL.md) — Interactive `MISTAKES.md` write-lock controller (`/mistakes`: one-time update, toggle ON, toggle OFF)
- [.agents/skills/update-docs/SKILL.md](../.agents/skills/update-docs/SKILL.md) & [build_visual_docs.py](../.agents/skills/update-docs/scripts/build_visual_docs.py) — Full documentation & visual PDF/DOCX synchronization agent (`/update-docs`) integrated with `/mistakes` lock state

### Data Assets (`data/`)
- [books.json](../data/catalog/books.json) — 34 canonical *Wings of Fire* publications (Arcs 1–4, Legends, Winglets #1–#5, Guide, Graphic Novels)
- [arc1_dragonet_prophecy.json](../data/lore/arc1_dragonet_prophecy.json), [arc2_jade_mountain.json](../data/lore/arc2_jade_mountain.json), [arc3_lost_continent.json](../data/lore/arc3_lost_continent.json), [arc4_hybrid_prince.json](../data/lore/arc4_hybrid_prince.json), [legends_lore.json](../data/lore/legends_lore.json), [winglets_and_guide_lore.json](../data/lore/winglets_and_guide_lore.json), [tribes_abilities_and_artifacts.json](../data/lore/tribes_abilities_and_artifacts.json) — `71` original book-scoped lore summaries covering 24/24 prose books (`34/34` catalog entries via GN pairing)
- [golden_eval_set.json](../data/evals/golden_eval_set.json) — `54` golden RAG & Spoiler Shield evaluation scenarios
- [.gitkeep](../data/.gitkeep) — Keeps `data/` tracked in Git while generated `.db` files remain ignored

### Source Package (`src/wof_assistant/`)
- [__init__.py](../src/wof_assistant/__init__.py) — Package version (`0.5.0`)
- [config.py](../src/wof_assistant/config.py) — Immutable `Settings` dataclass & `LLMProvider` enum
- [logging_setup.py](../src/wof_assistant/logging_setup.py) — Structured stdout logging configuration
- [models.py](../src/wof_assistant/models.py) — Domain models (`Book`, `UserProfile`, `LoreEntry`, `LoreHit`, `SpoilerWarning`, `SearchResult`, `Citation`, `RAGResponse`, `Conversation`, `ChatMessage`) and domain errors (`SpoilerPolicyError`, `PresetProfileError`, `ConversationOwnershipError`, `ConfigurationError`, `LLMServiceError`)
- [catalog.py](../src/wof_assistant/catalog.py) — `BookCatalog` loader, Graphic Novel ↔ Prose equivalence, 8 named presets, and `summarize_unlocked_books()`
- [db.py](../src/wof_assistant/db.py) — SQLite connection factory (`check_same_thread` configurable), relational schema (`books`, `users`, `user_unlocked_books`, `lore_entries`, `lore_embeddings`, `conversations`, `messages`), FTS5 triggers, and forward migrations
- [repository.py](../src/wof_assistant/repository.py) — CRUD operations for books, progression-ordered reader profiles (with `PresetProfileError` delete protection), lore entries, conversations, and persisted chat messages
- [search.py](../src/wof_assistant/search.py) — Natural-language FTS5 query sanitizer, `extract_entity_anchors()`, BM25 spoiler-filtered search, entity-anchored metadata-only locked-book peeking, and one-time override logic
- [ingest.py](../src/wof_assistant/ingest.py) — Database bootstrap and multi-file `data/lore/*.json` ingestion
- [cli.py](../src/wof_assistant/cli.py) — Interactive terminal application with aligned profile table, spoiler-filtered multi-turn session history, `/switch`, `/new`, `/edit`, `/delete`, `/profile`, `/mode`, `/clear`, `/help`, and `/quit`
- [evals.py](../src/wof_assistant/evals.py) — Phase 5 Golden Evaluation Harness (`wof-eval`) scoring Recall@K, Curtain Exactness, Citation Groundedness, and 0.0% Spoiler Leak Rate across 54 scenarios
- [providers.py](../src/wof_assistant/providers.py) — `EmbeddingProvider` & `LLMClient` protocols + Gemini, Ollama (`generate` & `generate_stream`), and offline deterministic hash implementations
- [vectors.py](../src/wof_assistant/vectors.py) — L2 unit normalization, dot-product cosine similarity, `float32` blob packing, incremental SHA-256 `sync_embeddings()`, SQL-prefiltered vector search, and semantic spoiler peeking
- [hybrid_search.py](../src/wof_assistant/hybrid_search.py) — Entity-anchored Reciprocal Rank Fusion (`reciprocal_rank_fusion()`, `hybrid_search_lore()`)
- [rag.py](../src/wof_assistant/rag.py) — Context-only prompt builder, `filter_safe_conversation_history()`, zero-LLM-call short-circuit, `503` graceful degradation fallback, `ask_lore_assistant()`, and `stream_lore_assistant()`
- [sync.py](../src/wof_assistant/sync.py) — Cross-platform multi-PC Git sync CLI (`status`, `push`, `pull`) with staged-secret safety guard
- [api/__init__.py](../src/wof_assistant/api/__init__.py) — FastAPI subpackage export (`create_app`)
- [api/schemas.py](../src/wof_assistant/api/schemas.py) — Pydantic v2 REST & SSE request/response contracts
- [api/app.py](../src/wof_assistant/api/app.py) — Thread-safe FastAPI application factory, upfront boundary validation, and `/health`, `/books`, `/presets`, `/users`, `/chat`, `/chat/stream`, `/conversations` routes
- [api/main.py](../src/wof_assistant/api/main.py) — Uvicorn server launcher (`python -m wof_assistant.api.main` / `wof-api`)
- [web/__init__.py](../src/wof_assistant/web/__init__.py) — Static asset directory locator (`STATIC_DIR`, `INDEX_HTML_PATH`, `FAVICON_ICO_PATH`)
- [web/static/index.html](../src/wof_assistant/web/static/index.html) — Phase 4 semantic HTML5 app shell, validated theme preloader, favicon links, and native `<dialog>` modals
- [web/static/styles.css](../src/wof_assistant/web/static/styles.css) — Extensible `[data-theme]` CSS Custom Property engine (`dark`, `light`, `seawing`, `rainwing`), responsive mobile drawer, overflow-safe modal selects, and frosted curtain transitions
- [web/static/app.js](../src/wof_assistant/web/static/app.js) — XSS-safe ES module client (`ReadableStream` SSE parser, `AbortController`/`viewEpoch` race guards, profile CRUD/cloning, private threads, and Hold-to-Unseal + Re-Blur Spoiler Curtain)
- [web/static/favicon.svg](../src/wof_assistant/web/static/favicon.svg) & [web/static/favicon.ico](../src/wof_assistant/web/static/favicon.ico) — NightWing Obsidian & golden dragon-eye browser tab/bookmark icons

### Automated Test Suite (`tests/` — 84 Tests)
- [test_smoke.py](../tests/test_smoke.py) — 4 tests *(Dec 21)*: package version (`0.5.0`), Gemini defaults, Ollama override, invalid provider error
- [test_catalog.py](../tests/test_catalog.py) — 5 tests *(Dec 21–22)*: 34-book scope, `up_to_main_book`, `main_arcs_all` excluding side books, Graphic Novel equivalence, invalid adaptation check
- [test_corpus_hygiene.py](../tests/test_corpus_hygiene.py) — 2 tests *(Jan 2)*: 100% 34-book catalog coverage across modular JSON lore files, non-verbatim copyright summary bounds, and zero local-path leaks
- [test_evals.py](../tests/test_evals.py) — 2 tests *(Jan 2)*: 54-case Golden Evaluation Harness regression gate (`>= 95%` Recall@5, `100%` Cite Safe, `0.0%` Leaks) and Layer-3 sync + streaming Locked-Entity Spoiler Fence
- [test_spoiler_engine.py](../tests/test_spoiler_engine.py) — 12 tests *(Dec 21–22)*: Book 1 vs. Book 5/16 isolation, Pantala shielding, Graphic Novel unlocks, one-time opt-in reveal preserving saved profile, `allow_spoilers=True`, `STRICT` mode blocking, permanent progress update, Main Arcs shielding *Winglets*, Turtle fight zero false-positive spoiler warnings, Darkstalker's mother zero unrelated hits, FTS5 query sanitizer
- [test_vectors_and_hybrid.py](../tests/test_vectors_and_hybrid.py) — 6 tests *(Dec 22)*: vector linear algebra & `float32` packing, incremental SHA-256 embedding sync, conceptual retrieval without keyword overlap, semantic spoiler peek + override, `STRICT` mode in hybrid search, RRF multi-ranker boost
- [test_rag.py](../tests/test_rag.py) — 5 tests *(Dec 22)*: verified zero locked text inside LLM prompt, zero-LLM-call short-circuit on locked topics, one-time `[SPOILER]` override preserving profile, `503` graceful degradation fallback, Gemini/Ollama provider factory validation
- [test_cli_profiles.py](../tests/test_cli_profiles.py) — 5 tests *(Dec 22 – Jan 2)*: preset profiles undeletable (`PresetProfileError`), custom profile deletion, legacy DB forward migration, formatted profile table with descriptions, `/edit` auto-description refresh & CLI multi-turn spoiler history isolation
- [test_sync.py](../tests/test_sync.py) — 4 tests *(Dec 26)*: forbidden staged secret/DB guard, `push` commit & push sequence, `pull` fast-forward + missing `.env` reminder, hard abort & unstage if `.env` is staged
- [test_api.py](../tests/test_api.py) — 8 tests *(Dec 27–30)*: `/health` & OpenAPI spec, `/books` & `/presets`, custom profile CRUD + `422` `remove_book_ids` & conflict validation + `403` preset protection, multi-turn chat persistence + one-time spoiler override history isolation, zero-LLM short-circuit + `STRICT` `403` + conversation ownership isolation, SSE `/chat/stream` token streaming, missing-key startup fallback, and `503` graceful degradation
- [test_redteam.py](../tests/test_redteam.py) — 24 tests *(Dec 30 – Jan 2)*: Rounds 1–5 (`S-1`–`S-5`, `C-1`–`C-5`, `R2-S1`–`R2-C8`, `P4-B3`, `P4-S2`–`P4-C2`, `R5-S1`–`R5-C1`) covering preset immutability & self-healing, downgrade history/citation redaction & upgrade warning/citation cleanup, per-profile private threads, book/arc/GN range & punctuation-loose title detection, pronoun follow-ups with capitalized `"I"`/meta-words & clarification replies, `"Moon"` alias & `"Pyrrhia"` non-anchor disambiguation, `STRICT` metadata scrubbing, vector batch integrity, Wi-Fi/Ollama fault degradation, lock-free SSE streaming, and SQLite WAL concurrency
- [test_web_ui.py](../tests/test_web_ui.py) — 7 tests *(Dec 30 – Jan 2)*: `GET/HEAD /` HTML5 shell (`data-theme="dark"` default + `<dialog>` modals), `/favicon.ico` & `/static/favicon.svg`, `/static/styles.css` theme tokens, mobile modal overflow/callout guards & `.citations-row.is-blurred`, `/static/app.js` Hold-to-Unseal re-enable order, `AbortController`/`viewEpoch` edit-stream guards, GN↔Prose curtain dedup & zero-`innerHTML` XSS invariant, and OpenAPI schema cleanliness

---

## 4. Quick Commands & Environment Notes

```powershell
cd path\to\wof-lore-assistant
.\.venv\Scripts\Activate.ps1

# Run the full offline test suite (84 tests, 0 warnings) and 54-case Golden Eval Harness
pytest -v
python -m wof_assistant.evals

# Start the Local Web Chat App + FastAPI server (use --host 0.0.0.0 for LAN/mobile Wi-Fi)
python -m wof_assistant.api.main --host 0.0.0.0 --port 8000 --reload
# Open Web Chat UI: http://127.0.0.1:8000/
# Open Swagger UI:  http://127.0.0.1:8000/docs

# Launch the interactive terminal CLI
python -m wof_assistant.cli

# Sync across computers via GitHub
python -m wof_assistant.sync status
python -m wof_assistant.sync push -m "checkpoint"
python -m wof_assistant.sync pull
```
