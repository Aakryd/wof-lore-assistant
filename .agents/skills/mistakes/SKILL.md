---
name: mistakes
description: >-
  Manage the MISTAKES.md write-lock protection with interactive options to
  update MISTAKES.md one time, toggle automatic agent updates ON, or toggle
  strictly read-only protection OFF/ON. Activate whenever the user invokes
  /mistakes or asks to toggle or run the MISTAKES.md override agent/command.
---

# `MISTAKES.md` Override & Lock Controller (`/mistakes`)

Use this skill whenever the user invokes `/mistakes` (with or without an inline argument such as `once`, `on`, `off`, or `status`).

## 1. Check Current Lock State
1. Read `~/.gemini/config/rules/mistakes-log.md` (`C:\Users\Dakota\.gemini\config\rules\mistakes-log.md` on Windows) to inspect `- **Current Mode:**` (`READ_ONLY` vs. `AGENT_WRITABLE`).
2. Locate the active project's `MISTAKES.md` (workspace root if mounted, otherwise `C:\Users\Dakota\.gemini\antigravity\scratch\wof-lore-assistant\MISTAKES.md`).

## 2. Prompt With Options (Unless Specified Inline)
- If the user already wrote an explicit inline choice (e.g., `/mistakes once`, `/mistakes on`, `/mistakes off`, `/mistakes status`), execute that choice directly without asking again.
- Otherwise, call the **`ask_question`** tool with a single multiple-choice question showing the current lock mode in the prompt:
  - **Question:** `MISTAKES.md is currently <READ_ONLY | AGENT_WRITABLE>. How would you like to handle MISTAKES.md updates?`
  - **Options:**
    1. `(Recommended) One-time update — append recent bugs/fixes now and keep MISTAKES.md locked (read-only) afterward`
    2. `Toggle ON — unlock MISTAKES.md so the agent automatically appends new postmortems until turned off`
    3. `Toggle OFF — lock MISTAKES.md back to strictly read-only (user-owned)`

## 3. Execute the Selected Action

### Option A: One-Time Update (`once`)
1. Read `MISTAKES.md` so every existing entry is preserved verbatim.
2. Append chronological postmortem entry/entries for any unlogged bugs, wrong assumptions, or surprises resolved in the session using the exact project template:
   - `## YYYY-MM-DD — Short title`
   - `* **Layer:** ...`
   - `* **What happened:** ...`
   - `* **Root cause:** ...`
   - `* **Fix & Test:** ...`
3. Ensure `- **Current Mode:**` in `~/.gemini/config/rules/mistakes-log.md` remains `` `READ_ONLY` `` (if it was `READ_ONLY`), and confirm to the user that `MISTAKES.md` was updated for this one turn and remains locked.

### Option B: Toggle ON (`on` → `AGENT_WRITABLE`)
1. Edit `~/.gemini/config/rules/mistakes-log.md` to set:
   `- **Current Mode:** \`AGENT_WRITABLE\` *(Unlocked via \`/mistakes\` — agent may append postmortems)*`
2. If there are unlogged bugs/fixes from the current turn that the user wanted recorded right away, append them to `MISTAKES.md` (preserving all existing entries).
3. Confirm that automatic `MISTAKES.md` appending is now **ON** until toggled off with `/mistakes`.

### Option C: Toggle OFF (`off` → `READ_ONLY`)
1. Edit `~/.gemini/config/rules/mistakes-log.md` to set:
   `- **Current Mode:** \`READ_ONLY\` *(Strictly user-owned; change via \`/mistakes\`)*`
2. Confirm that `MISTAKES.md` is now **LOCKED (`READ_ONLY`)** and will only be modified by the user (or future `/mistakes` overrides).
