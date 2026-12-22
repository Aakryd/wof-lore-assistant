---
description: Project-specific agent guardrails for the Wings of Fire Lore Assistant.
---

# Workspace Rules

## User-Owned `MISTAKES.md`
- **Initial creation allowed (only if missing):** When starting a new project that does not yet have a `MISTAKES.md`, you may create `MISTAKES.md` automatically using the user's base template customized for that project's layers.
- **Strictly read-only once created:** Once `MISTAKES.md` exists, **never** edit, overwrite, append to, delete, or otherwise modify it.
- You may read `MISTAKES.md` for context (or as a template reference for future projects), and you may include the user's own edits in a Git commit only when the user asks to commit/push changes—never author or alter its contents yourself after initial creation.

## Git & GitHub Cadence
- **Checkpoint 1 — After Phase Build & Automated Tests:** Once a main phase is implemented and `pytest` passes, create a clean commit and push to `origin/main`.
- **Checkpoint 2 — On Phase Completion (Before Starting Next Phase):** After the user finishes hands-on testing/debugging and confirms moving to the next phase, commit and push any additional fixes, refinements, or user-authored `MISTAKES.md` updates (when changes exist and are desirable to publish) before starting the new phase.
- Always inspect `git status` before staging so secrets (`.env`), generated databases (`data/*.db`), local path exports (`__snapshots/`), and informal local scratch files (e.g., `DEBUGGING.txt`, unless explicitly requested) are never accidentally pushed to the public repository.
