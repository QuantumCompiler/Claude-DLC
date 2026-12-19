---
name: routines
user-invocable: false
description: List or show counsel-review routines and review skills. Use when the user wants to see their review routines or skills. Creating one is /foundry:create.
argument-hint: [list | show <name> | new | new-skill]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *), Read, Write
---

Manage Foundry's routines and local review skills. Arguments: `$ARGUMENTS`

When the user types `/foundry:info routines`, Foundry's web app normally answers it (its Routines & Skills view) and you never see this. You are reading it because the app could not start, or because the user asked about routines in the conversation: answer here, in text.

Yours live in the plugin's data folder, outside any repository, so they are never committed. A project's own are in `<project>/.claude/foundry/routines/*.toml` and `skills/*.md`, committed with it; they win over yours and the store's of the same name, and are changed in the project. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" paths` to find the folders.

- **`list`** (or no arguments): run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" routines list` and `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" skills`. Show two short tables: routines (name, where it comes from: `project`, `local` (yours) or `store`, skills, hunter on/off, minimum level) and skills (name, where it comes from, when it applies). If there are none, say they come from the Store and to run `/foundry:create store` (or install the default routine there).
- **`show <name>`**: run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" routines show <name>` and describe it in a few lines, including the skills it can use.
- **`new` or `new-skill`** (with or without a name): creating routines and skills now lives in `/foundry:create`, which asks the questions, checks the draft and saves it. Tell the user to run `/foundry:create` (it opens as a web page), or, if they would rather stay here, follow the `create` skill's steps in this conversation: read `${CLAUDE_PLUGIN_ROOT}/skills/create/SKILL.md` and do what it says.
