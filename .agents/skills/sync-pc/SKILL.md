---
name: sync-pc
description: >-
  Synchronize the Wings of Fire Lore Assistant project across multiple computers
  over GitHub. Activate whenever the user invokes /sync-pc or asks to sync,
  handoff, wrap up before switching PCs, push everything for another computer,
  or pull and catch up after arriving on another computer.
---

# Multi-PC Cloud Sync (`sync-pc`)

Use this runbook to seamlessly hand off work between computers via GitHub while
enforcing all workspace safety rules in `AGENTS.md`.

## 1. Determine Direction (`push` vs `pull`)

If the user didn't specify whether they are **leaving** or **arriving** on a PC,
inspect state first:
1. Run `git status --short` and `git fetch origin main` (outside sandbox if DNS is blocked).
2. Compare `HEAD` vs `origin/main` (`git status -sb`):
   - **Dirty working tree or local commits ahead of `origin/main`** (and `0` behind) → run **Leaving This PC (Push)**.
   - **Clean working tree and behind `origin/main`** (or user says they just opened the other PC) → run **Arriving on This PC (Pull & Catch Up)**.
   - **Both dirty/ahead AND behind `origin/main`** → warn the user before pulling or pushing so no work is overwritten, and offer to commit local changes + rebase (`git pull --rebase origin main`).

---

## 2. Leaving This PC (Push Handoff)

1. **Verify tests pass:** Run `.venv` `pytest -q`. If tests fail, report the failure and ask before pushing broken tests.
2. **Update snapshot if needed:** If code, schema, or tests changed since `docs/project_snapshot.md` was last updated, update `docs/project_snapshot.md` in strict chronological order separated by date.
3. **Respect user-owned files (`AGENTS.md`):**
   - **Never** modify `MISTAKES.md` or `DEBUGGING.txt` yourself.
   - **Do** stage and include the user's own edits to `MISTAKES.md` and `DEBUGGING.txt` so they travel to the other PC.
4. **Secret & DB guard:** Verify `.env`, `.env.local`, `.venv/`, and `data/*.db` are **not** staged.
5. **Commit & push:** Run `python -m wof_assistant.sync push -m "<clear commit summary>"` (use `BypassSandbox: true` for the `git push` step when sandbox blocks `github.com`), or run `git add -A`, inspect `git status --short`, `git commit`, and `git push origin main`.
6. **Confirm:** Report the pushed commit hash and confirm `Working tree clean, synced with origin/main`.

---

## 3. Arriving on This PC (Pull & Catch Up)

1. **Pull latest changes:** Run `python -m wof_assistant.sync pull` (or `git pull --ff-only origin main` with `BypassSandbox: true`, followed by sandboxed `pytest -q`).
2. **Sync packages if needed:** If `pyproject.toml` changed or imports fail, run `pip install -e ".[dev]"` inside `.venv`.
3. **Check local `.env`:** Check `Test-Path .env` (never print its contents!). If `.env` is missing on this machine, remind the user to run `Copy-Item .env.example .env` and add `GEMINI_API_KEY`.
4. **Reload project context:** Read `docs/roadmap_and_architecture.md`, `docs/project_snapshot.md`, `MISTAKES.md`, and `DEBUGGING.txt` (read-only), then give the user a concise 3-bullet summary of current milestone, passing test count, and recommended next step.
