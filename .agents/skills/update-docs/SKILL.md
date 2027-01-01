---
name: update-docs
description: >-
  Audit all code, schema, UI, test, and configuration changes made since the
  last documentation modification and synchronize every project document
  (snapshots, roadmaps, README, visual PDF/DOCX/HTML handbooks, and MISTAKES.md
  with a single-time override prompt unless /mistakes is already toggled ON to
  AGENT_WRITABLE). Activate whenever the user invokes /update-docs or asks to
  update all documentation since the last modification.
---

# Comprehensive Documentation & Visual Handbook Updater (`/update-docs`)

Use this skill whenever the user invokes `/update-docs` (optionally with `include-mistakes` or `skip-mistakes`) or asks to bring all project documentation up to date with recent changes.

## 1. Detect All Changes Since Last Document Modification

1. **Locate active project root:** Use the mounted workspace root if open; otherwise default to `C:\Users\Dakota\.gemini\antigravity\scratch\wof-lore-assistant`.
2. **Diff against last doc update:**
   - Find the most recent commit touching `docs/` (`git log -n 1 --format=%H -- docs/`) and `MISTAKES.md` (`git log -n 1 --format=%H -- MISTAKES.md`).
   - Inspect `git status -sb`, `git log --oneline <last_doc_commit>..HEAD`, and `git diff --stat <last_doc_commit>` (plus uncommitted working-tree diffs).
   - Check live package version (`pyproject.toml` / `src/*/__init__.py`) and run `.venv` `pytest -q` (if tests exist) to capture the exact passing test count.
   - Inventory all new or modified features, routes, schemas, CLI commands, UI screens/modals, roadmaps, and any unlogged bugs, false assumptions, or surprises resolved in the session.

## 2. Coordinate `MISTAKES.md` With the `/mistakes` Lock Controller

1. Read `~/.gemini/config/rules/mistakes-log.md` (`C:\Users\Dakota\.gemini\config\rules\mistakes-log.md` on Windows) and inspect `- **Current Mode:**`:
   - **If `Current Mode` is `AGENT_WRITABLE` (`/mistakes` toggled ON):**
     - **Do not prompt.** Automatically include `MISTAKES.md` in this run whenever there are unlogged bugs, false assumptions, or surprises since `MISTAKES.md` was last updated.
   - **If `Current Mode` is `READ_ONLY` (locked by default):**
     - If the user passed an explicit inline directive (`include-mistakes` or `skip-mistakes`), honor it directly.
     - Otherwise, call **`ask_question`** to offer a single-time `MISTAKES.md` update:
       - **Question:** `MISTAKES.md is currently READ_ONLY (via /mistakes). Should this documentation sync also perform a one-time update to MISTAKES.md?`
       - **Options:**
         1. `(Recommended) Yes — update all docs AND append new postmortems to MISTAKES.md this one time (keep MISTAKES.md READ_ONLY afterward)`
         2. `No — update project docs, snapshots, roadmaps, and PDFs only (leave MISTAKES.md untouched)`
     - When **Yes** is chosen, update `MISTAKES.md` for this run only and **keep `- **Current Mode:**` in `mistakes-log.md` set to `` `READ_ONLY` ``**.

## 3. Update Every Affected Document Consistently

1. **`docs/project_snapshot.md`** (and any active conversation `project_snapshot.md` artifact):
   - Update `Last Updated`, `Current Version`, top session-comparison table, date-separated chronological work log (`YYYY-MM-DD`), architecture Mermaid progress diagram, passing test totals, and the annotated file inventory.
2. **`docs/roadmap_and_architecture.md`** (and any active `roadmap_and_architecture.md` artifact):
   - Sync phase completion statuses, version targets (`0.<phase>.<patch>` -> `1.0.0` -> Phase 7 `1.1+`), ER diagrams, API routes, and queued milestones.
3. **`README.md` & `AGENTS.md` (if impacted):**
   - Update quick-start commands, phase checklists, version badges/disclosures, or newly added skills and rules.
4. **Visual `.pdf` Handbooks, `.docx` & Offline `.html` Previews (`~/.gemini/config/rules/visual-docs-and-previews.md`):**
   - Whenever roadmaps, versions, test counts, architecture/ER schemas, workflows/FSMs, UI/TUI layouts, or `<dialog>` modals changed:
     - In `wof-lore-assistant`, update diagram definitions if needed in [.agents/skills/update-docs/scripts/build_visual_docs.py](./scripts/build_visual_docs.py) and run it with `.venv` Python (`--tests <N>`) to regenerate `docs/wof_architecture_roadmap_ui_and_modals.pdf`, `docs/phase4_design/phase4_architecture_and_ui_preview.pdf`, and `.docx` (and update `docs/phase4_design/phase4_ui_preview.html` if UI/modals changed).
     - Ensure `.gitattributes` marks `*.pdf binary` and `*.docx binary`.
     - **Mandatory visual verification:** Inspect modified `.pdf` pages via `read_file` with `ContentLayers: ["page_image"]` to confirm clean typography, orthogonal non-overlapping arrows, and zero clipped text.
5. **`MISTAKES.md` (when `AGENT_WRITABLE` or approved one-time in Step 2):**
   - Read `MISTAKES.md` completely first so **100% of existing entries are preserved verbatim**.
   - Append new chronological entries at the end using the exact `## YYYY-MM-DD — Short title` (`Layer`, `What happened`, `Root cause`, `Fix & Test`) template.

## 4. Verify & Summarize

1. Run `pytest -q` (if code/scripts were touched) and `git status -sb` (verifying `.env`, `.venv/`, and `*.db*` are never staged).
2. Commit and push if the user's phase checkpoint / sync cadence calls for it (or report clean `git status` ready to commit), and list every updated document along with confirmation of `MISTAKES.md`'s active lock mode (`READ_ONLY` vs. `AGENT_WRITABLE`).
