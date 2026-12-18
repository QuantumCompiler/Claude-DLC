---
name: info
description: Show Orchestra's addresses and figures. With no arguments, the app's address on this computer and on your phone. info cost shows this session's cost so far by model, agent and token kind; info status shows the version, whether Orchestra is on or off and where its data folder is; info why explains Gatekeeper's and Digest's recent decisions in this session; info routines lists, shows or checks the implementation routines, conduct routines and implementation skills; info open opens the Orchestra app (runs, costs, measurements, activity, settings).
argument-hint: "[cost | status | why | routines [show <name> | check [<name>]] | open]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *), Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start, mcp__ccd_view__show_pane, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

Look at the arguments above first. If there are any, do not run the bare command: match them to a row of the table, read the file its last column names, and do what it says.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| This session's cost so far, by model, agent and token kind | `cost`, "what did this cost", "how much have I spent" | `references/figures.md` |
| Orchestra's version, on or off, and where its data folder is | `status`, "is Orchestra on" | `references/figures.md` |
| Why Gatekeeper and Digest decided as they did in this session | `why`, "why was that read stopped" | `references/figures.md` |
| List, show or check implementation routines, conduct routines and implementation skills | `routines`, `routines show <name>`, `routines check`, "what routines do I have" | `references/routines.md` |
| Open the Orchestra app | `open`, "open the app", `open --open <url>` | `references/open.md` |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>`, `<data>` or `<session>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`, `<session>` = `${CLAUDE_SESSION_ID}`.

**Only when there are no arguments**, do not ask anything. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" --data "${CLAUDE_PLUGIN_DATA}" info` with Bash, repeat its output to the user exactly as printed, with no commentary, and end.

With arguments that match no row, run the bare command above and, after its output, say in one line what `info` can show.
