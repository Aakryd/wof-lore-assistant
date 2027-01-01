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

---

## 2026-12-30 — `[R2-S1]` Multi-turn pronoun follow-ups (`"Who are her parents?"`) lost entity context
* **Layer:** Multi-Turn Conversational Retrieval (`rag.py`, `search.py`)
* **What happened:** Asking `"Tell me about Sunny"` on Turn 1 warned `main_05`, whereas following up on Turn 2 with `"Who are her parents?"` emitted **zero** Book 5 spoiler warning; asking `"Who is Umber?"` (`['main_06', 'main_16']`) followed by `"What happens to him later?"` forgot `"Umber"` and falsely warned *Winglets: Assassin* and *Legends: Darkstalker* on the word `"later"`.
* **Root cause:** Retrieval was stateless across turns—`_retrieve_for_rag()` passed only the latest raw `question` string to `hybrid_search_lore()`, so pronoun-only follow-ups had no entity anchor (and blindly guessing when 2+ entities appeared in Turn 1 would risk fetching the wrong character).
* **Fix & Test:** Added span-deduplicated `extract_distinct_entities()` (`search.py`) and `resolve_conversational_query()` (`rag.py`): when a follow-up uses personal pronouns (`he`, `him`, `his`, `she`, `her`, `they`, `them`, `their`) with no explicit entity, it carries forward the subject if the preceding safe turn named **1 obvious entity**, or short-circuits (`retrieval_mode="clarification_needed"`, `llm_called=False`) asking the user to clarify when 2+ entities or 0 safe antecedents exist; verified by `test_r2_s1_multiturn_pronoun_followups_carry_obvious_entity_or_request_clarification` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[R2-S2 & R2-S4]` Singular tribe inflections, possessive tags, & `"in Book 2"` meta-words missed spoiler peeks
* **Layer:** Entity Anchoring & Unanchored FTS5 Peeks (`search.py`)
* **What happened:**
  1. `"Does Clay ever meet a HiveWing?"` anchored only on `"clay"` and missed `"HiveWing"` (no Book 11 warning).
  2. `"Darkstalker's Scroll"` could *never* match as a full tag in `extract_entity_anchors()`.
  3. `"Who is Whirlpool?"` flagged `main_02`, whereas `"What happened to Whirlpool in Book 2?"` missed `main_02` completely.
* **Root cause:** `starter_lore.json` stored plural tribe tags (`"HiveWings"`), while regex matching didn't generate singular `*wing` forms; `_POSSESSIVE_RE` stripped `'s` from `raw_query` (`"darkstalker scroll"`) without stripping `'s` from `raw_tag` (`"darkstalker's scroll"`); and unanchored `AND` peeks required reader meta-words (`"book"`, `"2"`, `"later"`) to appear inside in-universe passage text.
* **Fix & Test:** Indexed singular `*wing` candidates alongside plural `*wings` tags, stripped `'s` symmetrically on both tags and queries, and added `build_unanchored_peek_fts_query()` to strip meta-reference tokens and digits before `AND` peeking; verified by `test_r2_s2_and_s4_singular_tribes_possessive_tags_and_meta_word_peeks` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[R2-S3]` `STRICT` mode transcript redaction still leaked override metadata side-channels
* **Layer:** API Response Serialization (`api/app.py` → `_to_message_schema`)
* **What happened:** After using a one-time spoiler override for `main_10` and later switching that profile to `strict` mode, `GET /conversations/{id}` hid `content` and `citations`, yet still returned `overridden_book_ids: ["main_10"]`, `used_spoiler_override: true`, and `contains_locked_spoilers: true`.
* **Root cause:** `_to_message_schema()` conditionally cleared `citations` and `spoiler_warning` in `STRICT` mode while passing `msg.overridden_book_ids`, `msg.used_spoiler_override`, and `contains_locked` straight through to `ChatMessageSchema`.
* **Fix & Test:** Scrubbed `overridden_book_ids=[]`, `used_spoiler_override=False`, and `contains_locked_spoilers=False` whenever `should_redact and user.spoiler_mode is SpoilerMode.STRICT`; verified by `test_r2_s3_strict_mode_scrubs_all_override_metadata_side_channels` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[R2-C1]` Changing `WOF_EMBEDDING_DIMENSIONS` skipped re-embedding and crashed search (`500`)
* **Layer:** Vector Store Incremental Sync (`vectors.py`, `providers.py`)
* **What happened:** When using an embedder whose `model_name` did not embed dimensionality (such as `OllamaEmbeddingProvider` `"ollama:nomic-embed-text"`), changing `WOF_EMBEDDING_DIMENSIONS` from `768` to `256` caused `sync_embeddings()` to skip all 23 entries (`skipped=23`) and then crash `hybrid_search_lore()` with `ValueError: Vector dimension mismatch: 256 vs 768`.
* **Root cause:** `sync_embeddings()` checked `existing_model == embedder.model_name` and `existing_hash == content_hash`, omitting `existing_dimensions == embedder.dimensions`, and vector queries did not filter on `emb.dimensions`.
* **Fix & Test:** Added `existing_dimensions == embedder.dimensions` to `sync_embeddings()` and filtered `AND emb.dimensions = ?` (plus length guards) in `vector_search_allowed()` and `vector_peek_locked_books()`; verified by `test_r2_c1_vector_dimension_changes_reembed_without_dimension_mismatch_crash` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[R2-C2 & R2-C3]` 60–80 char `display_name` auto-slug overflow & `preset_key` + `unlocked_book_ids` loophole
* **Layer:** Profile Creation & Update Validation (`api/app.py`, `cli.py`)
* **What happened:**
  1. Sending a valid 72-character `display_name` (within `CreateUserRequest`'s `max_length=80`) with no `user_id` failed with `422: user_id must be 1-64 characters...` (and crashed `cli.py` `/new` with `ValueError`).
  2. Calling `POST /users` with both `"preset_key": "book_1"` and `"unlocked_book_ids": ["COMPLETELY_FAKE_BOOK_999"]` returned `201 Created` instead of `422`, while `PUT /users/{id}` with both fields silently dropped `unlocked_book_ids`.
* **Root cause:** Auto-slug generation prepended `"custom_"` to an untruncated 80-char slug (`87 > 64`), and `post_user()` passed `explicit_ids=None` whenever `preset_key` was set—bypassing catalog validation on `unlocked_book_ids`.
* **Fix & Test:** Truncated auto-generated slugs to 48 chars (`custom_<slug[:48]>`), validated `unlocked_book_ids` unconditionally before set math, and rejected conflicting `preset_key` + non-empty `unlocked_book_ids` payloads with `422`; verified by `test_r2_c2_c3_c7_long_display_names_preset_conflicts_and_nul_descriptions` (`tests/test_redteam.py`).

---

## 2026-12-30 — `[R2-C4..C8]` `.env` dimension bounds, Ollama HTML errors, Windows `.ENV` sync guard, NUL descriptions, & SQLite WAL
* **Layer:** Config, Providers, Git Sync Guard, Prompt Hygiene, CLI & SQLite Concurrency (`config.py`, `providers.py`, `sync.py`, `rag.py`, `api/schemas.py`, `cli.py`, `db.py`)
* **What happened:**
  1. Invalid `WOF_EMBEDDING_DIMENSIONS` values (`"abc"`, `"0"`, `"-768"`) crashed with raw `int()` errors or accepted `<= 0`.
  2. Non-JSON HTML proxy responses or `{"embeddings": []}` from local Ollama raised `JSONDecodeError` / `RuntimeError` instead of `LLMServiceError`.
  3. `find_forbidden_staged_files()` used case-sensitive matching, missing Windows `.ENV`, `.env.production`, `.sqlite3`, `.pem`, and `.key`.
  4. `UpdateUserRequest.description` allowed raw `\x00` bytes; `cli.py` printed raw tracebacks on `Ctrl+C` / `EOFError`; and file-backed SQLite used default journal locking instead of `WAL`.
* **Root cause:** Happy-path environment/JSON parsing, Linux-style case-sensitive filename checks on Windows, missing NUL-byte validator on `description`, and default SQLite connection pragmas.
* **Fix & Test:** Enforced `1 <= WOF_EMBEDDING_DIMENSIONS <= 4096` (`ConfigurationError`), wrapped Ollama JSON/empty-vector faults in `LLMServiceError`, normalized `find_forbidden_staged_files()` to lowercase with expanded secret/DB patterns, stripped `\x00` on `description`, added `<lore_context>` / `<reader_question>` structural tags, caught `(KeyboardInterrupt, EOFError)` in `cli.py`, and enabled `PRAGMA journal_mode = WAL;` + `busy_timeout = 5000` on file-backed SQLite DBs; verified by `test_r2_c4_c5_c6_c8_config_dims_ollama_faults_sync_guard_and_sqlite_wal` (`tests/test_redteam.py`).

---

## 2026-12-30 — CLI `inspect` mode crashed offline despite local SQLite vector cache (+ WAL `.db-shm` gitignore)
* **Layer:** CLI Retrieval Mode & Vector Coordinate Space (`cli.py`, `providers.py`, `.gitignore`)
* **What happened:** After shutting off Wi-Fi on the local machine (with all 23 Gemini embeddings already cached in `data/wof_lore.db`), asking `"Why is clay fireproof?"` in CLI `inspect` mode crashed with `LLMServiceError: Gemini embedding network/transport error (ConnectError): [Errno 11001] getaddrinfo failed`. In addition, enabling SQLite `WAL` mode created an untracked `data/wof_lore.db-shm` file.
* **Root cause:**
  1. **Vector-space coupling:** Even though the 23 document vectors were cached locally, computing cosine similarity ($\cos\theta = \mathbf{q} \cdot \mathbf{d}$) against 768-dim `gemini-embedding-001` vectors requires embedding the *new query string* $\mathbf{q}$ with that exact same cloud neural model (a local hash vector lives in an incompatible coordinate space).
  2. **Layer bypass:** FastAPI `/chat` and CLI `rag` mode routed retrieval through `_retrieve_for_rag()` (which caught `LLMServiceError` and fell back to local SQLite FTS5 `search_lore()`), whereas CLI `inspect` mode (`cli.py` line 357) called `hybrid_search_lore()` directly with no `try / except LLMServiceError` fallback—and `.gitignore` listed `.db-wal` without WAL's companion `.db-shm` shared-memory index file.
* **Fix & Test:** Added `_cli_retrieve_lore()` in `cli.py` so both initial `inspect` searches and uppercase-`'Y'` spoiler reveals automatically degrade to 100% local SQLite FTS5 keyword search when offline, and added `data/*.db-shm` / `data/*.sqlite*` to `.gitignore`; verified by `test_cli_inspect_mode_falls_back_to_local_fts5_when_wifi_is_off` (`tests/test_redteam.py`).

---

## 2027-01-01 — FastAPI Application Factory (`create_app`) vs. `uvicorn main:app` CLI invocation
* **Layer:** ASGI Server Entrypoint (`api/main.py`, `api/app.py`)
* **What happened:** Launching Uvicorn with `python -m uvicorn wof_assistant.api.main:app` failed with `ERROR: Error loading ASGI app. Attribute "app" not found in module "wof_assistant.api.main"`.
* **Root cause:** To keep unit tests side-effect-free at import time, the FastAPI app uses the **Application Factory** pattern (`create_app()` in `api/app.py`), while `api/main.py` is a CLI launcher (`python -m wof_assistant.api.main`) rather than a module exporting a global `app` instance.
* **Takeaway / Fix:** Run `python -m wof_assistant.api.main --host 0.0.0.0 --port 8000` (or `wof-api`), or pass `--factory` directly to Uvicorn (`uvicorn wof_assistant.api.app:create_app --factory`).

---

## 2027-01-01 — `[P4-B1]` Live-streamed Spoiler Curtains rendered with checked books and a permanently greyed-out `Press & Hold` button
* **Layer:** Frontend Async Streaming Lifecycle (`web/static/app.js`, `web/static/styles.css`)
* **What happened:** On mobile testing (`photo_2027-01-01_16-29-36.jpg`), when a Frosted Spoiler Curtain appeared after asking a question, its locked-book pills were already checked (`✓ Winglets #2: Assassin`, `✓ Legends: Darkstalker`), yet the `Press & Hold` button underneath rendered greyed out (`disabled`) and unclickable.
* **Root cause:** `submitQuestion()` set `state.isStreaming = true` before `await streamChatTurn(...)` and only cleared `state.isStreaming = false` inside `finally`. Because `buildLockedSpoilerCurtain()` ran synchronously inside `onComplete()` *before* `streamChatTurn()` returned, `syncHoldButtonLabel()` evaluated `holdBtn.disabled = (count === 0 || state.isStreaming)` while `state.isStreaming` was still `true`—and `finally` never re-enabled `holdBtn`.
* **Fix & Test:** Centralized streaming UI state in `setStreamingState(active)` (syncing every `.hold-seal-btn` in the DOM via `dataset.selectedCount`) and called `setStreamingState(false)` inside `onComplete()` *before* constructing `buildLockedSpoilerCurtain()`; locked in `test_static_js_enforces_hold_button_reenable_abort_guards_and_curtain_dedup` (`tests/test_web_ui.py`).

---

## 2027-01-01 — `[P4-B2 & P4-U2]` Mobile `<dialog>` `<select>` overflow, touch `contextmenu` hold interruption, & `<16px` input zoom
* **Layer:** Responsive Mobile CSS & Touch Events (`web/static/styles.css`, `web/static/app.js`)
* **What happened:**
  1. In the Custom Profile modal on mobile (`photo_2027-01-01_16-29-32.jpg`), `#presetQuickSelect` (`"All Main Arcs 1-4 Only (Books 1-16, no Legends/Winglets/Guide) (16)"`) overflowed past the right border of the modal, and `"Select Group"` wrapped awkwardly onto two lines.
  2. Holding `.hold-seal-btn` for `1.1s` on mobile browsers could be interrupted at `~500ms` by the OS long-press `contextmenu` / touch callout, keyboard `Space` + `Tab` lacked a `blur` cancel handler, and `<16px` mobile inputs risked iOS Safari tap auto-zoom.
* **Root cause:** `.control-select-sm` used `width: auto` with no `max-width: 100%; min-width: 0;` inside a flex row; `.book-group-header .btn` lacked `flex-shrink: 0; white-space: nowrap;`; `.hold-seal-btn` lacked `contextmenu` `preventDefault()` and `-webkit-touch-callout: none;`; and form controls inherited `12.75px–15px` font sizes on mobile viewports.
* **Fix & Test:** Added `max-width: 100%; min-width: 0; text-overflow: ellipsis;` across selects/buttons, `white-space: nowrap` on group toggle buttons, `contextmenu` + `blur` cancellation and `-webkit-touch-callout: none` on `.hold-seal-btn`, and `font-size: 16px` under `@media (max-width: 768px)`; verified by `test_static_css_prevents_mobile_modal_overflow_ios_zoom_and_touch_callout` (`tests/test_web_ui.py`).

---

## 2027-01-01 — `[P4-B3 & Round 4]` Explicit `"book 11"` scene queries missed the Spoiler Curtain while Gemini parroted Turn-1 boilerplate
* **Layer:** Explicit Book-Reference Retrieval & Prompt History Hygiene (`search.py`, `hybrid_search.py`, `rag.py`)
* **What happened:** On an Arcs 1–2 profile (`main_11` locked), asking `"Who is Blue and what powers does he have?"` followed by `"Who landed on the beach in the epilog of book 11?"` (`photo_2027-01-01_16-28-49.jpg`) returned **no** `Press & Hold` Spoiler Curtain, cited 5 unrelated Arc 1–2 passages, and yet Gemini still wrote `"Additional lore exists in locked book(s)."` in plain text! In addition, Round 4 fuzzing showed pure overview queries (`"What happens in Book 11?"`) returned `0` BM25 hits even after unsealing, and `"What happens in Legends: Darkstalker?"` flagged 5 books instead of 1.
* **Root cause:**
  1. `build_unanchored_peek_fts_query()` stripped `"book"` and `"11"` as meta-words without recording that `"book 11"` explicitly targeted locked `main_11` (*The Lost Continent*).
  2. Unscoped vector search returned top-5 low-similarity unlocked passages (`>= 0.25`), while Turn 1's `0`-citation short-circuit notice (`"Additional lore exists in locked book(s): The Lost Continent."`) entered Turn 2's `<conversation_history>`, causing Gemini to mimic that sentence even when `spoiler_warning` was `None`.
  3. Pure overview queries (`"What happens in Book 11?"`) had only stop/meta words (`0` FTS5 token matches), and book titles containing character names (`"Legends: Darkstalker"`) triggered cross-book character anchors.
* **Fix & Test:** Added `extract_referenced_book_ids()`, `_strip_referenced_book_titles()`, and `_query_entries_by_books()` in `search.py` / `hybrid_search.py` to scope explicit book/arc/title queries cleanly and guarantee locked-book `SpoilerWarning` curtains, and excluded `_is_system_notice_reply()` boilerplate from LLM `<conversation_history>` in `rag.py`; verified by `test_p4_b3_explicit_locked_book_reference_flags_curtain_and_excludes_notice_parroting` (`tests/test_redteam.py`).

---

## 2027-01-01 — `[P4-S1, P4-U1 & P4-C1]` Cross-profile mid-stream async races, duplicate reload curtains, & truncated SSE zombie bubbles
* **Layer:** Frontend State Machine & ReadableStream SSE Parser (`web/static/app.js`)
* **What happened:**
  1. Switching profiles or threads while `POST /chat/stream` or `loadConversation()` was in flight had no `AbortController` or generation guard, allowing an old profile's completing response (or a detached `requestAnimationFrame` hold timer) to write into the newly selected profile's state.
  2. Reloading a thread where a Spoiler Curtain had already been unsealed rendered *both* a fresh locked curtain on Turn 1 and the unsealed `One-Time Spoiler Reveal` card below it.
  3. If a network drop closed an SSE stream after HTTP `200` headers arrived but before `event: complete`, `streamChatTurn()` exited its `while` loop without throwing, leaving the bubble permanently stuck on `"streaming..."` (or the curtain stuck mid-unseal with no retry).
* **Root cause:** Uncancelled async promises/animation frames across profile transitions, lack of look-ahead subtraction of persisted `overridden_book_ids` in `loadConversation()`, and missing `sawComplete` / trailing `TextDecoder` flush checks on stream EOF.
* **Fix & Test:** Added `bumpViewEpoch()` + `AbortController` guards and `curtain.isConnected` frame checks, subtracted consecutive unsealed book IDs when rendering persisted warnings, and enforced trailing UTF-8 decode + `sawComplete` validation in `streamChatTurn()`; verified in `tests/test_web_ui.py`.

---

## 2027-01-01 — `[P4-S2, P4-S3 & P4-S4]` Redacted downgrade citation leaks, pronoun-unseal `"Winter Turning"` hijack, & stale upgrade curtains
* **Layer:** Transcript Redaction & Conversational Coreference (`api/app.py`, `rag.py`)
* **What happened:**
  1. Downgrading a `warn_and_confirm` profile redacted `content` (`is_redacted: true`) on `GET /conversations/{id}`, yet still returned full `citations` (exposing spoiler entry hover titles like `"Darkstalker's Transformation into Peacemaker"`).
  2. Asking `"Who is Moonwatcher?"` → `"What powers does she have?"` → holding to unseal Turn 2's curtain hijacked the unsealed query into `"What powers does she have? (Winter)"`.
  3. Upgrading a profile from Book 1 to Arc 1 still displayed a locked Book 5 Spoiler Curtain when re-opening earlier threads.
* **Root cause:** `_to_message_schema()` only cleared `citations=[]` when `strict_scrub` was true and serialized persisted `msg.spoiler_warning` without filtering `locked_books` against current `base_unlocked`; meanwhile `resolve_conversational_query()` checked only the single preceding pair, saw `0` entities in Turn 2's pronoun question, scanned Turn 2's short-circuit warning text (`"...Moon Rising, Winter Turning..."`), and extracted character tag `"Winter"` from the book title `"Winter Turning"`.
* **Fix & Test:** Cleared `citations=[]` whenever `should_redact` is true, added `_to_filtered_warning_schema()` against `base_unlocked`, and updated `resolve_conversational_query()` to walk backward past `_is_system_notice_reply()` boilerplate until a real antecedent turn is reached; verified by `test_p4_s2_and_s4_downgrade_scrubs_redacted_citations_and_upgrade_clears_stale_warnings` and `test_p4_s3_pronoun_followup_curtain_unseal_preserves_subject_past_short_circuit_titles` (`tests/test_redteam.py`).

---

## 2027-01-01 — `[P4-U3, P4-C2 & Favicon]` Edit modal froze auto-descriptions, `ctx.lock` blocked concurrent reads (`711 ms`), & `/favicon.ico` `404`
* **Layer:** Profile Modal UX, FastAPI Concurrency & Static Assets (`web/static/app.js`, `api/app.py`, `rag.py`, `web/static/favicon.*`)
* **What happened:**
  1. Editing a custom profile from Books 1–5 (`"Arc 1"`) up to Books 1–10 saved `10` unlocked books while leaving its description frozen on `"Arc 1"`.
  2. While `POST /chat/stream` waited on network LLM streaming, concurrent `GET /users` or `/conversations` requests across tabs/devices blocked for the entire LLM stream duration (`~711 ms` in mock probe; `5–10s+` on live Gemini).
  3. Mobile browser refreshes logged `"GET /favicon.ico HTTP/1.1" 404 Not Found`, and `HEAD /` returned `405 Method Not Allowed`.
* **Root cause:** `openProfileDialog("edit")` pre-filled auto-generated descriptions into `profileDescInput` and `PUT` them back as explicit custom overrides; `post_chat_stream()` held `with ctx.lock:` across slow network LLM generation instead of only around fast SQLite operations; and `/` lacked `HEAD` + favicon routes/assets.
* **Fix & Test:** Added `is_auto_description` to `UserProfileSchema` (keeping `profileDescInput` blank with an `"Auto: ..."` placeholder and auto-refreshing unchanged auto-descriptions in `put_user()`), narrowed `db_lock` strictly to SQLite retrieval/persistence (dropping concurrent `GET /users` latency during streaming from `711.2 ms` to `3.1 ms` with mid-stream delete `KeyError` safety), enabled `HEAD /`, and added dragon-eye `favicon.svg` + `favicon.ico` (`200 OK`); verified by `test_p4_u3_and_c2_auto_description_refresh_lockfree_streaming_and_midstream_delete` (`tests/test_redteam.py`) and `test_head_root_returns_200_ok` (`tests/test_web_ui.py`).

