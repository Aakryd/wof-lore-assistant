---
description: Project-specific agent guardrails for the Wings of Fire Lore Assistant.
---

# Workspace Rules

## User-Owned Files (`MISTAKES.md` & `DEBUGGING.txt`)
- **Initial creation allowed (only if missing):** When starting a new project that does not yet have a `MISTAKES.md`, you may create `MISTAKES.md` automatically using the user's base template customized for that project's layers.
- **Strictly read-only once created:** Once `MISTAKES.md` or `DEBUGGING.txt` exists, **never** edit, overwrite, append to, delete, or otherwise modify them.
- Both `MISTAKES.md` and `DEBUGGING.txt` are tracked in Git so they sync across the user's computers—always include the user's own edits to them when committing/pushing changes, while never altering their contents yourself.

## Git & GitHub Cadence
- **Checkpoint 1 — After Phase Build & Automated Tests:** Once a main phase is implemented and `pytest` passes, create a clean commit and push to `origin/main`.
- **Checkpoint 2 — On Phase Completion (Before Starting Next Phase):** After the user finishes hands-on testing/debugging and confirms moving to the next phase, commit and push any additional fixes, refinements, or user-authored `MISTAKES.md` / `DEBUGGING.txt` updates before starting the new phase.
- **Multi-PC Handoff (`/sync-pc`):** When the user runs `/sync-pc` (or asks to swap PCs), follow `.agents/skills/sync-pc/SKILL.md`.
- Always inspect `git status` before staging so secrets (`.env`) and generated databases (`data/*.db`) are never pushed to the public repository.
