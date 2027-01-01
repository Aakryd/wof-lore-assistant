---
description: Project-specific agent guardrails for the Wings of Fire Lore Assistant.
---

# Workspace Rules

## User-Owned Files (`MISTAKES.md` & `DEBUGGING.txt`)
- **Initial creation allowed (only if missing):** When starting a new project that does not yet have a `MISTAKES.md`, you may create `MISTAKES.md` automatically using the user's base template customized for that project's layers.
- **Protected by default (`READ_ONLY`), controllable via `/mistakes`:** Once `MISTAKES.md` exists, follow the active lock mode in `~/.gemini/config/rules/mistakes-log.md` (`READ_ONLY` by default—never modify `MISTAKES.md` unless the user invokes `/mistakes` to run a **one-time** update, **toggles ON** `AGENT_WRITABLE` mode, or gives an explicit override in chat; **toggle OFF** restores `READ_ONLY`). Never delete or overwrite existing user-written entries.
- `MISTAKES.md` is tracked in Git so it syncs across the user's computers—always include updates to it when committing/pushing changes.

## Visual Documentation, UI/Modal Previews & Roadmaps (PDF-First)
- Always maintain full, up-to-date `.pdf` documentation inside `docs/` covering the **Roadmap**, **System Architecture & Database Schema**, **End-to-End Workflows & State Machines**, **all UI / GUI / XUI / CLI formats** (desktop, mobile drawer, terminal, themes), and **visual previews of every modal/dialog** (`#profileDialog`, `#confirmDialog`, etc.).
- Before implementing new UI/GUI screens, modals, or major workflow changes, deliver updated `.pdf` visual previews (plus offline interactive `.html` mockups where applicable) in `docs/` and visually verify every rendered PDF page via `read_file` (`page_image`). Keep `*.pdf binary` and `*.docx binary` in `.gitattributes`.

## Git & GitHub Cadence
- **Checkpoint 1 — After Phase Build & Automated Tests:** Once a main phase is implemented and `pytest` passes, create a clean commit and push to `origin/main`.
- **Checkpoint 2 — On Phase Completion (Before Starting Next Phase):** After the user finishes hands-on testing/debugging and confirms moving to the next phase, commit and push any additional fixes, refinements, or user-authored `MISTAKES.md` / `DEBUGGING.txt` updates before starting the new phase.
- **Multi-PC Handoff (`/sync-pc`):** When the user runs `/sync-pc` (or asks to swap PCs), follow `.agents/skills/sync-pc/SKILL.md`.
- Always inspect `git status` before staging so secrets (`.env`) and generated databases (`data/*.db`) are never pushed to the public repository.
