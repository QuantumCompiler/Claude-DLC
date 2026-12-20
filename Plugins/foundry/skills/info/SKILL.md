---
name: info
description: Where to open Foundry's app on this computer and phone. info open opens it; info routines lists review routines and skills.
argument-hint: "[open | routines [show <name>]]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *), Bash(open http://127.0.0.1:*), Bash(xdg-open http://127.0.0.1:*), mcp__Claude_Browser__preview_start, mcp__ccd_view__show_pane, Skill(foundry:routines *), Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Open the app | `open`, "open the app", `open <url>` | `references/open.md` |
| List or show review routines and review skills | `routines`, `skills`, `routines show <name>` | hand to the skill `foundry:routines` with the Skill tool |

**Only when there are no arguments**, do not ask anything. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" info` with Bash, repeat its output to the user exactly as printed, with no commentary, and end.
