---
name: routines
user-invocable: false
description: List or show counsel-review routines and review skills. Use when the user wants to see their review routines or skills. Creating one is /foundry:create.
argument-hint: [list | show <name> | new | new-skill]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *), Read, Write
---

Manage Counsel Review's routines and local review skills. Arguments: `$ARGUMENTS`

When the user types `/foundry:info routines`, Counsel Review's web app normally answers it (its Routines & Skills view) and you never see this. You are reading it because the app could not start, or because the user asked about routines in the conversation: answer here, in text.

Local routines and skills live in the plugin's data folder, outside any repository, so they are never committed. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" paths` to find the folders.

- **`list`** (or no arguments): run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" routines list` and `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" skills`. Show two short tables: routines (name, skills, hunter on/off, minimum level) and skills (name, from the store or yours, enabled, when it applies). If there are none, say they come from the Store and to run `/foundry:create store` (or install the default routine there).
- **`show <name>`**: run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" routines show <name>` and describe it in a few lines, including the skills it can use.
- **`new` or `new-skill`** (with or without a name): creating routines and skills now lives in `/foundry:create`, which asks the questions, checks the draft and saves it. Tell the user to run `/foundry:create` (it opens as a web page), or, if they would rather stay here, follow the `create` skill's steps in this conversation: read `${CLAUDE_PLUGIN_ROOT}/skills/create/SKILL.md` and do what it says.
