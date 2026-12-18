---
name: routines
description: List, show or check Orchestra's implementation routines, conduct routines and implementation skills for this project. Use when the user asks to see their Orchestra routines or implementation skills, or to check them. People reach it with /orchestra:info routines.
argument-hint: "[show <name> [--files a,b] | check [<name>]]"
user-invocable: false
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" routines $ARGUMENTS`

Show the output above to the user exactly as printed, in a code block. Add at most two sentences: what is broken, if anything, and how to fix it. Routines and skills are plain files: a project's own go in `.claude/orchestra/routines/*.toml` and `.claude/orchestra/skills/*.md`, yours for every project in Orchestra's data folder (`routines/`, `skills/`); A persona's routines are named `<id>:<routine>` and live in the persona's plugin (`routines/`, with `build-skills/`). `docs/routines-design.md` describes their keys and sections.
