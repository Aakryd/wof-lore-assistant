# Wings of Fire Lore Assistant

A lore-accurate, spoiler-safe AI assistant for Tui T. Sutherland's *Wings of Fire* series—covering the Main Arcs (Books 1–16+, including *The Hybrid Prince*), *Legends*, *Winglets*, *A Guide to the Dragon World*, and Graphic Novels.

## Project Structure

```text
wof-lore-assistant/
├── .env.example              # Template for environment variables (copy to .env)
├── .gitignore                # Files excluded from version control
├── pyproject.toml            # Project metadata, dependencies, and tool config
├── docs/                     # Architecture roadmap and progress snapshots
├── data/                     # Canonical book catalog & lore datasets (local DBs are gitignored)
├── src/
│   └── wof_assistant/        # Application source package ("src" layout)
└── tests/                    # Automated test suite (pytest)
```

## Documentation

- [Master Architecture, Roadmap, UI/TUI & Modal Previews Handbook (PDF)](docs/wof_architecture_roadmap_ui_and_modals.pdf)
- [Phase 5 Architecture, Golden Evals, `(i)` Popovers & `? Help` Modal Bundle (PDF / Offline HTML Preview)](docs/phase5_design/)
- [Phase 4 Web UI, Modals & Flowcharts Bundle (PDF / DOCX / Offline HTML Preview)](docs/phase4_design/)
- [Architecture & 7-Phase Learning Roadmap (Markdown)](docs/roadmap_and_architecture.md)
- [Project Snapshot (Phases 0–5)](docs/project_snapshot.md)
- [MIT Software License (`LICENSE`)](LICENSE) & [Third-Party IP & Fan-Project Notice (`NOTICE.md`)](NOTICE.md)

## Quick Start (Windows PowerShell)

1. **Activate the virtual environment:**
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
2. **Configure Gemini (optional — needed for AI RAG answers; retrieval inspection works offline without a key):**
   ```powershell
   Copy-Item .env.example .env
   # Edit .env and paste your GEMINI_API_KEY from https://aistudio.google.com/
   ```
3. **Run the test suite and Phase 5 Golden Evaluation Harness:**
   ```powershell
   pytest
   python -m wof_assistant.evals
   ```
4. **Launch the interactive CLI (Hybrid RAG + Spoiler Shield + Opt-In Reveal):**
   ```powershell
   python -m wof_assistant.cli
   ```
5. **Launch the Local Web Chat App & FastAPI Server (REST + SSE Streaming):**
   ```powershell
   python -m wof_assistant.api.main --host 0.0.0.0 --port 8000 --reload
   # Open the Web Chat App in your browser (or via LAN IP on your phone):
   # http://127.0.0.1:8000/
   # Interactive Swagger/OpenAPI docs remain available at:
   # http://127.0.0.1:8000/docs
   ```

## Switching Computers (Cloud Sync via GitHub)

You can sync cleanly between PCs either in **Antigravity chat** or from **any terminal**:

- **In Antigravity Chat:** Type `/sync-pc` when leaving a computer (runs `pytest`, commits safe files including `MISTAKES.md` & `DEBUGGING.txt`, and pushes) or `/sync-pc` when arriving on another computer (pulls, verifies `pytest`, and reloads context from `docs/`).
- **From Terminal:**
  ```powershell
  # Leaving Computer A (runs pytest, blocks secrets/.db, commits & pushes)
  python -m wof_assistant.sync push -m "checkpoint before swapping PCs"

  # Arriving on Computer B (fast-forward pulls & runs pytest)
  python -m wof_assistant.sync pull
  ```

## Build Phases

- [x] **Phase 0:** Modern Python environment, project layout, config, and `pytest` verification
- [x] **Phase 1:** Full *Wings of Fire* book catalog (Books 1–16+, Legends, Winglets, Guide, Graphic Novels), SQLite + FTS5 database, deterministic Spoiler Shield, and one-time opt-in spoiler reveal
- [x] **Phase 2:** Pluggable Gemini/Ollama providers, SQLite float32 vector store with exact cosine similarity, Hybrid Search (BM25 + Vector RRF), and Spoiler-Safe RAG with inline citations
- [x] **Phase 3:** Mobile-ready FastAPI backend with REST profile CRUD, conversation persistence, multi-turn one-time spoiler isolation, and SSE streaming chat (`/docs`)
- [x] **Phase 4:** Minimal local web chat UI with Dark/Light/Tribe theme tokens, profile book-picker modal, private threads, and Frosted Hold-to-Unseal + Re-Blur Spoiler Curtain (`/`)
- [x] **Phase 5 (`v0.5.0`):** Full 34-book original-summary lore corpus (`71` entries), Golden Evaluation Harness (`wof-eval`, `54/54` scenarios, `0.0%` spoiler leaks) + Layer-3 Locked-Entity Fence, progressive-disclosure UI (`? Help` modal, top-layer `ⓘ` info popovers, minimalistic Welcome, duration-free hold meter), and `LICENSE` + `NOTICE.md`
- [ ] **Phase 6 (`v1.0.0`):** React + TypeScript frontend upgrade, mobile PWA/React Native path, and `v1.0.0` production release
- [ ] **Phase 7 (Post-`1.0` / `v1.1+`):** Spoiler-aware Dragon Compendium tab (physical traits, appearances & abilities from user prototype) and Hybrid Designs explorer

## Project Attribution, License & Unofficial Fan Disclosure

- **Project Design & Software License (`LICENSE`):** *Wings of Fire Lore Assistant* (`v0.5.0`) was designed and developed by **Dakota Ryley Cook** as an independent, non-commercial Computer Science & AI Engineering learning project. Original software source code is licensed under the [MIT License](LICENSE).
- **Unofficial Fan Project & Third-Party IP (`NOTICE.md`):** This project is **not affiliated with, endorsed, sponsored, or approved by Tui T. Sutherland, Scholastic Inc., Mike Holmes, or any official *Wings of Fire* rights holders.** *Wings of Fire*®, all book titles, character names, dragon tribes, locations, and story concepts are the copyrighted works and trademarks of **Tui T. Sutherland** and **Scholastic Inc.** and are excluded from the MIT code license (see [NOTICE.md](NOTICE.md)).
- **No Redistribution of Copyrighted Works:** This repository **does not host, bundle, or redistribute** any *Wings of Fire* books, ebooks, verbatim book passages, or Graphic Novel artwork. All lore entries in `data/lore/` are original, concise factual reference summaries with book/chapter pointers intended to help readers avoid spoilers while reading official copies of the series. Please support Tui T. Sutherland by purchasing the official books!
