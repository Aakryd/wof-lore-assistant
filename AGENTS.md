---
description: Project-specific agent guardrails for the Wings of Fire Lore Assistant.
---

# Workspace Rules

## User-Owned Files (`MISTAKES.md` & `DEBUGGING.txt`)
- **Initial creation allowed (only if missing):** When starting a new project that does not yet have a `MISTAKES.md`, you may create `MISTAKES.md` automatically using the user's base template customized for that project's layers.
- **Protected by default (`READ_ONLY`), controllable via `/mistakes`:** Once `MISTAKES.md` exists, follow the active lock mode in `~/.gemini/config/rules/mistakes-log.md` (`READ_ONLY` by default—never modify `MISTAKES.md` unless the user invokes `/mistakes` to run a **one-time** update, **toggles ON** `AGENT_WRITABLE` mode, or gives an explicit override in chat; **toggle OFF** restores `READ_ONLY`). Never delete or overwrite existing user-written entries.
- `MISTAKES.md` is tracked in Git so it syncs across the user's computers—always include updates to it when committing/pushing changes.

## Visual Documentation, UI/Modal Previews & Roadmaps (PDF-First + `/update-docs`)
- Always maintain full, up-to-date `.pdf` documentation inside `docs/` covering the **Roadmap**, **System Architecture & Database Schema**, **End-to-End Workflows & State Machines**, **all UI / GUI / XUI / CLI formats** (desktop, mobile drawer, terminal, themes), and **visual previews of every modal/dialog** (`#profileDialog`, `#confirmDialog`, etc.).
- Before implementing new UI/GUI screens, modals, or major workflow changes, deliver updated `.pdf` visual previews (plus offline interactive `.html` mockups where applicable) in `docs/` and visually verify every rendered PDF page via `read_file` (`page_image`). Keep `*.pdf binary` and `*.docx binary` in `.gitattributes`.
- **On-Demand Full Doc Sync (`/update-docs`):** When the user runs `/update-docs` (or asks to update all docs since the last modification), follow `.agents/skills/update-docs/SKILL.md`—synchronizing snapshots, roadmaps, visual PDFs/DOCX, and offering a single-time `MISTAKES.md` update unless `/mistakes` is already toggled ON (`AGENT_WRITABLE`).

## Git, Phase Versioning & GitHub Cadence
- **Phase-Aligned Semantic Versioning (`0.<phase>.<patch>` -> `1.0.0` -> `1.x`):** Keep `version` in `pyproject.toml`, `__version__` in `src/wof_assistant/__init__.py`, and `tests/test_smoke.py` synchronized with the active phase (`0.4.1` for hardened Phase 4, `0.5.0` when Phase 5 lands, `0.5.x` for Phase 5 fixes, `0.6.x` -> `1.0.0` for the Phase 6 production release, and `1.1+` for Phase 7 post-`1.0` expansions).
- **Checkpoint 1 — After Phase Build & Automated Tests:** Once a main phase is implemented and `pytest` passes, create a clean commit and push to `origin/main`.
- **Checkpoint 2 — On Phase Completion (Before Starting Next Phase):** After the user finishes hands-on testing/debugging and confirms moving to the next phase, commit and push any additional fixes, refinements, or user-authored `MISTAKES.md` / `DEBUGGING.txt` updates before starting the new phase.
- **Multi-PC Handoff (`/sync-pc`):** When the user runs `/sync-pc` (or asks to swap PCs), follow `.agents/skills/sync-pc/SKILL.md`.
- Always inspect `git status` before staging so secrets (`.env`) and generated databases (`data/*.db`) are never pushed to the public repository.

## Author Privacy & Attribution
- **Real name restricted strictly to work credit & licensing:** Only use the developer's real name when formally crediting project authorship/design or in software licensing (`LICENSE`, `NOTICE.md`, `README.md` credit, and Help/About attribution). Never use the developer's name or local OS home-directory paths (`C:\Users\<username>\...`) in example profile names, UI placeholders, CLI prompts, test fixtures, mockups, or command path examples—always use neutral placeholders (`"My Main Arcs 1-4 Profile"`, `custom_reader`, `path/to/wof-lore-assistant`, `$HOME/.gemini/...`).

## Copyright, Intellectual Property & Fan-Project Guardrails
- **Zero Copyrighted Text or Artwork Redistribution:** Never commit, bundle, or redistribute verbatim *Wings of Fire* book prose, chapter transcripts, ebooks, audiobooks, or Graphic Novel artwork. All tracked `data/lore/*.json` entries must consist strictly of **original, transformative factual summaries** written in our own words with book/chapter citation pointers.
- **Visible Fan-Project Disclosure:** Maintain clear unofficial, non-commercial fan/educational disclosures (attributing *Wings of Fire* trademarks and copyrights to Tui T. Sutherland and Scholastic Inc., and separating the open-source code license from third-party IP) across `README.md`, `NOTICE.md` / `LICENSE`, the CLI, and the Web UI `Help` / footer before final release.
