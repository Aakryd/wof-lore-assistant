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
  * *(Fill in the exact fix you used—e.g., changed `GEMINI_MODEL` from `gemini-2.5-flash` to `gemini-3.5-flash-lite`, or updated the SDK.)*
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
