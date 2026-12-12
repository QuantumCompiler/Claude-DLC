---
name: routines
description: List, show or create counsel-review routines and local review skills. Use when the user wants to see their review routines, make a custom routine, or add their own review skill to counsel-review.
argument-hint: [list | show <name> | new <name> | new-skill <name>]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *), Read, Write
---

Manage counsel-review's routines and local review skills. Arguments: `$ARGUMENTS`

Local routines and skills live in the plugin's data folder, outside any repository, so they are never committed. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" paths` to find the folders.

- **`list`** (or no arguments): run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" routines list` and `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" skills list`. Show two short tables: routines (name, skills, hunter on/off, minimum level) and skills (name, built-in or local, enabled, when it applies).
- **`show <name>`**: run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" routines show <name>` and describe it in a few lines, including the skills it can use.
- **`new <name>`**: ask the user, in one round of questions, which skills the routine uses (`all` or a list from `skills list`), whether the hunter chooses among them or all of them always run, the minimum level to report (`low`, `medium` or `critical`), and any notes for the reviewers. Then write `<routines folder>/<name>.toml`:

  ```toml
  name = "<name>"
  skills = ["security", "breaking-changes"]   # or "all"
  hunter = false
  min-level = "medium"
  notes = "Release branch. Treat any public API change as Critical."
  ```

  Confirm with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" routines show <name>` and tell the user how to use it: `/counsel-review self --routine <name>`.
- **`new-skill <name>`**: ask what the skill should look for and what makes a finding Critical, Medium or Low for it. Read one built-in skill (the `builtin_skills` folder from `paths`) as the model, then write `<skills folder>/<name>.md` with the same frontmatter (`name`, `applies`, `enabled: true`) and the same four sections: `## Investigate`, `## Levels`, `## Not a finding`, `## Example` (one finding as JSON). A local skill with a built-in's name replaces the built-in. Confirm it appears in `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" skills list`.
