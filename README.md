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

- [Architecture & 6-Phase Learning Roadmap](docs/roadmap_and_architecture.md)
- [Project Snapshot (Phase 0 & Phase 1)](docs/project_snapshot.md)

## Quick Start (Windows PowerShell)

1. **Activate the virtual environment:**
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
2. **Copy the environment template (only needed once we reach Phase 2 for Gemini):**
   ```powershell
   Copy-Item .env.example .env
   ```
3. **Run the test suite:**
   ```powershell
   pytest
   ```
4. **Try the Phase 1 interactive Spoiler Shield CLI:**
   ```powershell
   python -m wof_assistant.cli
   ```

## Build Phases

- [x] **Phase 0:** Modern Python environment, project layout, config, and `pytest` verification
- [x] **Phase 1:** Full *Wings of Fire* book catalog (Books 1–16+, Legends, Winglets, Guide, Graphic Novels), SQLite + FTS5 database, deterministic Spoiler Shield, and one-time opt-in spoiler reveal
- [ ] **Phase 2:** Embeddings, vector store, hybrid search, and Gemini RAG pipeline with citations
- [ ] **Phase 3:** Mobile-ready FastAPI backend with SSE streaming chat & user reading profiles
- [ ] **Phase 4:** Minimal local web chat UI with interactive Spoiler Shield controls
- [ ] **Phase 5:** Automated evaluation harness (lore accuracy & 0% spoiler-leak tests)
- [ ] **Phase 6:** React + TypeScript frontend upgrade & mobile path
