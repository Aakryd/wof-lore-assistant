# Engineering Mistake & Learning Log

A short log of bugs, wrong assumptions, and surprises caught while building the
Wings of Fire Lore Assistant. Format: **What happened → Which layer failed →
Root cause → Fix / Regression test.**

## [Template] YYYY-MM-DD — Short title of the bug or surprise
* **Layer:** (e.g., Catalog / Schema / SQLite FTS5 / Spoiler Filter / Prompt / Test)
* **What happened:** What did you expect vs. what actually happened?
* **Root cause:** Why did it happen? (e.g., off-by-one, missing filter, agent assumption)
* **Fix & Test:** What changed, and which `pytest` test now prevents it from coming back?

---

## 2026-12-21 — Bundled `.venv/` inside a project snapshot archive
* **Layer:** Tooling / Packaging
* **What happened:** Zipped the whole project folder to share for review, which
  included `.venv/` (2,000+ package files and ~27 MB uncompressed).
* **Root cause:** Archived the directory directly instead of excluding virtual
  environments and caches listed in `.gitignore`.
* **Takeaway / Fix:** Only share source code, `data/`, `tests/`, and config files.
  Keep `.venv/`, `.pytest_cache/`, and `__pycache__/` local.

---

## 2026-12-22 — Gemini model version mismatch when linking API keys
* **Layer:** Configuration / LLM Provider Integration (`config.py`, `.env`, Gemini adapter)
* **What happened:** Hit an error related to the configured Gemini model version when linking the API keys to the project for Phase 2.
* **Root cause:** The default/configured model identifier in `.env` or `config.py` did not match an available/supported model version for the connected API key/SDK.
* **Fix & Test:**
  * Updated the Gemini model name in configuration (keep model IDs in `.env` / `config.py` rather than hardcoding them across files).
  * Updated `WOF_GEMINI_MODEL` default from retired `gemini-2.5-flash` (`404 NOT_FOUND` for new API keys) to `gemini-3.5-flash-lite` across `config.py`, `providers.py`, `.env.example`, and `.env`.
  * **Regression check:** Added/ran an offline `MockProvider` test so `pytest` stays green without live calls, plus a quick smoke check verifying the configured model ID is valid before running Phase 2 queries.

---

## 2026-12-22 — Unhandled upstream 503 UNAVAILABLE crashed the CLI loop
* **Layer:** LLM Provider / Error Handling (`providers.py`, `rag.py`, `cli.py`)
* **What happened:** Pressing `y` on a one-time spoiler reveal hit a temporary
  Google API `503 UNAVAILABLE` spike on `gemini-3.5-flash-lite`. After SDK
  retries exhausted, an uncaught `ServerError` terminated the CLI.
* **Root cause:** External LLM calls were not wrapped in a domain exception or
  fallback path.
* **Fix & Test:** Wrapped API failures in `LLMServiceError` and added graceful
  degradation so the app stays alive and returns spoiler-safe retrieved canon
  passages + citations directly; added regression tests.

---

## 2026-12-22 — False-positive spoiler warnings from missing stop words & low threshold
* **Layer:** Retrieval / Spoiler Peek (`search.py`, `hybrid_search.py`)
* **What happened:** Asking about Turtle and his sister triggered false
  `[SPOILER SHIELD]` warnings for *Assassin*, *Darkstalker*, and *Dragonslayer*,
  and pulled an unrelated Book 1 arena entry into Sources.
* **Root cause:** Generic words like `"his"` were missing from `_STOP_WORDS`,
  and the `0.55` cosine similarity threshold was too permissive for locked-book
  peeks.
* **Fix & Test:** Expanded `_STOP_WORDS`, raised `min_spoiler_similarity` to
  `0.68`, and added Entity Anchoring (`extract_entity_anchors`) so named-entity
  queries anchor both sources and spoiler warnings; added regression tests.

---

## 2026-12-22 — Snapshot date & chronological drift across a midnight session
* **Layer:** Documentation / Agent Workflow (`docs/project_snapshot.md`)
* **What happened:** Merging snapshots stamped late-night Day 1 work under Day 2
  and grouped items by topic instead of actual execution order.
* **Root cause:** Relied on wall-clock timestamps and topic summaries rather than
  enforcing a single source of truth in chronological order.
* **Fix & Test:** Removed duplicate `__snapshots/`, consolidated into
  `docs/project_snapshot.md`, and verified strict chronological ordering.

---

## 2026-12-22 — PowerShell script policy & Python `sqlite3` REPL `.tables` surprise
* **Layer:** Local Environment / SQLite Tooling (Windows PowerShell, `python -m sqlite3`)
* **What happened:** Activating `.venv\Scripts\Activate.ps1` failed with `running scripts is disabled on this system`, and running `.tables` inside `python -m sqlite3 data/wof_lore.db` returned an unknown-command error instead of listing tables.
* **Root cause:** Fresh Windows PowerShell defaults block unsigned local `.ps1` activation scripts (`Restricted`), and Python's built-in `sqlite3` module CLI wrapper only executes SQL statements—it does not implement the dot-commands (`.tables`, `.schema`) built into the standalone `sqlite3.exe` binary.
* **Takeaway / Fix:** Set `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` (or invoke `.venv\Scripts\python.exe` directly), and inspect SQLite schemas portably with standard SQL: `SELECT type, name FROM sqlite_master ORDER BY type, name;`.

---

## 2026-12-22 — Accidental BM25 keyword overlap inside a "pure semantic" unit test
* **Layer:** Test Design / Hybrid Retrieval (`tests/test_vectors_and_hybrid.py`)
* **What happened:** A Phase 2 test meant to prove vector-only spoiler detection (with zero keyword overlap) queried `"harmless baby"`, which unexpectedly returned a Book 1 hit instead of `0` unlocked hits.
* **Root cause:** Book 1's Glory entry contained the exact word `"harmless"` (`"Most tribes dismiss RainWings as lazy and harmless"`), so FTS5 BM25 matched it even though the test intended zero lexical overlap.
* **Fix & Test:** Replaced the test query with a genuinely zero-keyword-overlap paraphrase (`"Who becomes a carefree infant from a magical berry?"`) in `test_hybrid_search_semantic_spoiler_peek_flags_locked_book_without_leaking`.

---

## 2026-12-26 — Workspace `/sync-pc` slash command invisible without a mounted workspace
* **Layer:** Developer Tooling / Agent Customizations (`.agents/skills/sync-pc/SKILL.md`)
* **What happened:** Created `.agents/skills/sync-pc/SKILL.md` inside the repository expecting `/sync-pc` to appear in the `/` command menu, but typing `/sync-pc` reported an unknown command.
* **Root cause:** Workspace-level `.agents/skills/` directories are only scanned when that project folder is opened as the IDE's Active Workspace; in a scratch session with no mounted workspace root, only global skills are discovered.
* **Fix & Test:** Installed a global mirror at `~/.gemini/config/skills/sync-pc/SKILL.md` while keeping `.agents/skills/sync-pc/SKILL.md` tracked in Git for other computers, alongside `wof-sync` (`tests/test_sync.py`).

---

## 2026-12-27 — SQLite `rowid` rejected inside `CREATE INDEX` & Starlette `422` deprecation
* **Layer:** Database Schema & FastAPI Layer (`db.py`, `api/app.py`)
* **What happened:** Bootstrapping the Phase 3 `messages` table failed with `sqlite3.OperationalError: no such column: rowid` on `CREATE INDEX idx_messages_conversation ON messages(conversation_id, rowid ASC)`, and `pytest` emitted deprecation warnings on `status.HTTP_422_UNPROCESSABLE_ENTITY`.
* **Root cause:** SQLite's implicit `rowid` is already the underlying B-tree key of normal tables and cannot be named as an ordinary column inside a secondary `CREATE INDEX` statement; meanwhile Starlette aligned its status constants with RFC 9110 (`HTTP_422_UNPROCESSABLE_CONTENT`).
* **Fix & Test:** Indexed `messages(conversation_id)` while keeping `ORDER BY rowid ASC` on queries, and switched all validation responses to `HTTP_422_UNPROCESSABLE_CONTENT` (`0` warnings across `tests/test_api.py`).

---

## 2026-12-28 — Fake `book_id`s in `remove_book_ids` silently passed with HTTP `200 OK`
* **Layer:** API Boundary Validation (`api/app.py` → `_resolve_requested_books`)
* **What happened:** During live Swagger `/docs` testing on `PUT /users/{user_id}`, sending bogus book IDs inside `unlocked_book_ids` or `add_book_ids` failed with `422` as expected, but sending bogus book IDs inside `remove_book_ids` silently succeeded with `200 OK`.
* **Root cause:** Validation ran *after* set arithmetic (`selected.difference_update(remove_ids)`). Subtracting a nonexistent book ID from a Python `set` is a silent no-op, so fake IDs vanished before `_validate_book_ids()` ever inspected the final set (and contradictory IDs present in both `add_book_ids` and `remove_book_ids` also cancelled out).
* **Fix & Test:** Validated every raw caller-supplied ID across `unlocked_book_ids`, `add_book_ids`, and `remove_book_ids` against `BookCatalog` *before* running set operations, and rejected non-empty `add_book_ids ∩ remove_book_ids` overlaps with `422`; locked in `test_user_profile_crud_and_preset_deletion_403` (`tests/test_api.py`).

---

## 2026-12-30 — `[S-1]` Built-in `[preset]` profiles were undeletable (`DELETE`) but mutable (`PUT` / `/edit`)
* **Layer:** Authorization & Repository Invariants (`repository.py`, `api/app.py`, `cli.py`)
* **What happened:** `DELETE /users/reader_book1` returned `403 Forbidden`, yet `PUT /users/reader_book1` with `{"preset_key": "all_books"}` returned `200 OK`—turning `"Book 1 Reader"` into a 34-book profile while keeping its `"Finished Book 1 only"` description (leaking Book 10 spoilers on the next `/chat` call), and restarting the server did not reset the tampered preset.
* **Root cause:** `PresetProfileError` was only enforced in `delete_user()`, not in `update_user_progress()`, `put_user()`, or `_edit_profile_wizard()`, and `ensure_demo_users()` only inserted *missing* preset IDs rather than re-syncing preset book sets on startup.
* **Fix & Test:** Enforced `PresetProfileError` inside `update_user_progress()` (`403 Forbidden` on `PUT /users/{preset_id}`, read-only notice on CLI `/edit`) and updated `ensure_demo_users()` to self-heal all 6 built-in preset profiles' book sets and spoiler modes on boot; verified by `test_s1_preset_profiles_are_immutable_and_self_heal_on_startup` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[S-2]` Profile downgrade leaked earlier unlocked answers into multi-turn RAG history
* **Layer:** Multi-Turn State Transitions (`rag.py`, `api/app.py`)
* **What happened:** If a custom profile had Books 1–10 unlocked, asked how Darkstalker was defeated in Book 10 (stored with `used_spoiler_override=False` and citation `main_10`), and later *downgraded* their profile to Book 1, continuing that same `conversation_id` injected the prior `"Peacemaker"` answer straight into the Book 1 LLM prompt—and `GET /conversations/{id}` returned the unredacted Book 10 text.
* **Root cause:** `filter_safe_conversation_history()` assumed a profile's reading progress only moved *forward*, checking `used_spoiler_override` while ignoring whether `assistant_msg.citations` were still inside the *current* turn's `allowed_book_ids`.
* **Fix & Test:** Added `is_message_safe_for_books()` in `rag.py` requiring every cited and overridden `book_id` to be a subset of `allowed_book_ids`, and added dynamic transcript self-shielding (`contains_locked_spoilers`, `is_redacted`, and opt-in `include_spoilers` with `STRICT` `403` enforcement) on `GET /conversations/{id}`; verified by `test_s2_profile_downgrade_excludes_relocked_books_from_prompt_and_redacts_transcript` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[S-3]` Cross-profile conversation listing & transcript IDOR leaked spoiler titles
* **Layer:** API Authorization & Multi-User Isolation (`api/app.py`)
* **What happened:** Calling `GET /conversations` without `?user_id=...` listed every profile's threads (exposing spoiler-heavy default titles like `"Why did Kinkajou turn Darkstalker into Peacemaker?"` to a Book 1 reader), and `GET /conversations/{id}` / `DELETE /conversations/{id}` accepted any `conversation_id` without verifying ownership.
* **Root cause:** Ownership checks (`conv.user_id != user.id`) were implemented on `POST /chat` when continuing a conversation, but omitted on the read/list/delete `/conversations` endpoints (Classic IDOR — Insecure Direct Object Reference).
* **Fix & Test:** Separated threads strictly per profile by requiring `user_id` on `GET /conversations`, `GET /conversations/{id}`, and `DELETE /conversations/{id}` and returning `403 Forbidden` (`ConversationOwnershipError`) on cross-profile access; verified by `test_s3_per_profile_conversation_isolation_prevents_cross_user_idor` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[S-4]` Common English words (`"hope"`, `"sky"`, `"blue"`) collided with locked character tags
* **Layer:** Entity Anchoring & FTS5 Spoiler Peeking (`search.py`)
* **What happened:** Asking as a Book 1 reader `"What gives the dragonets hope under the mountain?"` returned `0` Book 1 hits and a false Book 10 spoiler warning—and once unanchored, an `OR`-joined locked-book peek (`"gives" OR "dragonets" OR "hope" OR "mountain"`) flagged 9 locked books mentioning `"mountain"` or `"dragonets"`.
* **Root cause:** Case-insensitive `extract_entity_anchors()` matched lowercase English `"hope"` against Book 10 character tag `"Hope"` (Foeslayer's alias)—as well as `"Sky"`, `"Blue"`, `"Leaf"`, `"Freedom"`, and generic category tags (`"Arena"`, `"Venom"`, `"Hybrid"`)—filtering out all Book 1 hits that lacked that word. Meanwhile, using `OR` instead of `AND` for unanchored keyword locked-book peeks matched single generic words across the locked catalog.
* **Fix & Test:** Excluded generic category tags from strict entity filtering, added `_is_ambiguous_name_anchored()` so `"Hope"`, `"Sky"`, `"Blue"`, `"Leaf"`, and `"Freedom"` only anchor when capitalized mid-sentence, queried alone, or introduced with character phrasing (`"who is blue"`), and switched unanchored keyword spoiler peeks to boolean `AND`; verified by `test_s4_common_english_words_do_not_hijack_queries_as_locked_character_anchors` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[S-5]` Multi-word royal anchors (`"Queen Scarlet"`) split into broad `OR` tokens during spoiler peeks
* **Layer:** FTS5 Query Construction (`search.py`)
* **What happened:** Asking `"Does Queen Scarlet survive past Book 1?"` falsely flagged **11 locked books** (every book containing *any* queen: Coral, Glory, Thorn, Ruby, Wasp, Sequoia, Snowfall), and `"Who is Prince Mulberry?"` falsely flagged *Winter Turning* (`Prince Winter`) and *Legends: Darkstalker* (`Prince Arctic`).
* **Root cause:** `search_lore()` passed `" ".join(anchors)` into `build_fts_query()`, which split `"queen scarlet"` into `"queen" OR "scarlet"` and `"prince mulberry"` into `"prince" OR "mulberry"`.
* **Fix & Test:** Built `build_anchor_peek_fts_query()` to strip generic royal titles (`Queen`, `King`, `Prince`, `Princess`) and emit multi-word anchors as single FTS5 quoted phrases (`"jade mountain academy"`); verified by `test_s5_multi_word_royal_anchors_peek_only_matching_character_books` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[C-1]` Wi-Fi / DNS disconnects bypassed `APIError` and crashed instead of degrading offline
* **Layer:** External Network / Transport Resilience (`providers.py`, `rag.py`)
* **What happened:** HTTP `503` responses from Gemini degraded gracefully, but unplugging Wi-Fi or losing DNS raised `httpx2.ConnectError` / `TimeoutError` / `OSError`, crashing `/chat` (`500`) and the CLI instead of falling back to local SQLite passages.
* **Root cause:** `GeminiEmbeddingProvider` and `GeminiLLMClient` only caught `google.genai.errors.APIError` (HTTP-level errors returned *by* Google's servers), missing lower-level socket/transport exceptions raised when the network itself is unreachable.
* **Fix & Test:** Caught transport/network exceptions across `GeminiEmbeddingProvider`, `GeminiLLMClient` (`generate` & `generate_stream`), and `Ollama*` clients and wrapped them in `LLMServiceError` so total network loss automatically falls back to local FTS5 retrieval + spoiler-safe canon passages; verified by `test_c1_wifi_and_transport_errors_wrap_in_llm_service_error_and_degrade_cleanly` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[C-2 & C-3]` URL-breaking slash `user_id`s and whitespace-only `display_name`s created corrupt rows
* **Layer:** Request Schema & Repository Validation (`api/schemas.py`, `repository.py`)
* **What happened:** `POST /users` accepted `"user_id": "zombie/dragon/id"` (`201 Created`), creating a database row that permanently returned `404` on `GET`, `PUT`, and `DELETE /users/{user_id}` because FastAPI's router split the `/` into extra URL segments; `"display_name": "     "` also passed `min_length=1` before `.strip()`, saving `""` in SQLite.
* **Root cause:** Pydantic `min_length` evaluates raw string length *before* manual `.strip()` calls in route handlers, and custom `user_id` strings lacked a URL-safe character whitelist regex.
* **Fix & Test:** Added Pydantic `@field_validator` rules and repository guards stripping NUL bytes and whitespace up front and enforcing `^[A-Za-z0-9_-]{1,64}$` on `user_id`; verified by `test_c2_and_c3_reject_invalid_user_ids_and_blank_strings` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[C-4 & C-5]` Aborted SSE ghost conversations, SQLite `LIMIT -1` quirk, & CLI lowercase `'y'` spoilers
* **Layer:** Streaming Lifecycle, SQLite Query Bounds & CLI UX (`api/app.py`, `search.py`, `hybrid_search.py`, `cli.py`)
* **What happened:**
  1. Closing a browser/mobile connection mid-stream on `POST /chat/stream` left an empty `0`-message conversation row in SQLite.
  2. Calling Python `search_lore(..., limit=-1)` executed `LIMIT -1` in SQLite—which SQLite interprets as **no row limit at all**, returning every matching row.
  3. The CLI spoiler-reveal prompt still accepted lowercase `'y'` instead of requiring deliberate uppercase `'Y'` like profile deletion.
* **Root cause:** `_prepare_chat_turn()` inserted a new `conversations` row *before* SSE streaming completed; Python search functions trusted callers not to pass `limit <= 0` when bypassing FastAPI's `ge=1` validator; CLI spoiler confirmation used `.lower() in {"y", "yes"}`.
* **Fix & Test:** Deferred `create_conversation()` until generation finishes, guarded `limit <= 0` in `search_lore()` / `hybrid_search_lore()` / `reciprocal_rank_fusion()`, and required uppercase `'Y'` for CLI spoiler reveals; verified by `test_c4_aborted_sse_stream_does_not_leave_ghost_conversation` and `test_c5_non_positive_search_limits_return_empty_hits` (`tests/test_redteam.py`).

