---
name: create
description: Make or change anything Orchestra holds: implementation or conduct routines, implementation skills, rules files, settings, thresholds (tune), the app's look; list or check them. No arguments: it asks.
argument-hint: "[routine | conduct routine | skill | rules | settings [key=value] | autonomous | tune [--apply | --undo] | look <change> | servers | models | list | show <name> | check [<name>]]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *), Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start, mcp__ccd_view__show_pane, AskUserQuestion, Read, Write, Edit, Glob, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

This skill is a router. Match the arguments to one row, read the file its last column names, and do what it says, asking only for what is missing.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Make an implementation routine, a conduct routine, an implementation skill or a rules file | `routine`, `conduct routine`, `skill`, `rules`, "make a routine", "new implementation skill", "rules file" | `references/routines.md` |
| List, show or check what exists: routines, implementation skills, rules files | `list`, `show <name>`, `check`, "what routines do I have" | `references/routines.md` |
| Change a setting, or open the settings page | `settings`, "turn on", "turn off", "set", a setting's name, "open the phone", a threshold or model | `references/settings.md` |
| Turn Autonomous Mode on or off for a project, tick or untick a stop, its release limit | `autonomous`, "autonomous mode", "stops" | `references/autonomous.md` |
| Tune thresholds from what the ledger measured: propose, `--apply`, `--undo` | `tune`, "tune thresholds", "apply the proposals", "undo the tuning" | `references/tune.md` |
| Write or refresh the desktop app's servers list, `.claude/launch.json` | `servers`, "servers list", "launch.json", "preview entries" | `references/servers.md` |
| Change the app's look: colors, spacing, fonts, or reset it | `look`, "make the app darker", "change the accent", "reset the look" | `references/look.md` |
| Approve, dismiss or undo a newer model | `models`, "new model", "approve", "switch model", "undo the model" | `references/models.md` |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>`, `<data>` or `<session>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`, `<session>` = `${CLAUDE_SESSION_ID}`.

**With no arguments**, ask with the question tool (`AskUserQuestion`, load it with ToolSearch if it is deferred) what to make or change. Read first what you can (the routines and implementation skills that exist: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" routines`), so the options are concrete. At most four options, the likely ones first ("Other" covers the rest): **an implementation routine or skill**, **a setting**, **tune thresholds**, **the app's look**. Ask a second question only when the choice needs a target (which routine, which setting).

A session whose brief says never to ask the user directly sends this question to its conductor instead, and waits for the answer.

With arguments that match no row, say in one line what this command can do and ask the same question.
