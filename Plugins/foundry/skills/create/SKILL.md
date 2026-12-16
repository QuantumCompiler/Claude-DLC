---
name: create
description: Make or change anything Counsel Review holds - a review skill, a routine, an automation policy, its settings (defaults, models, GitLab hosts, which skills run), the app's look, or skills and routines from the Store (browse, install, update, remove). Use when the user runs /foundry:create or asks to make or change one of these.
argument-hint: "[what to make | settings | store]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *), AskUserQuestion, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

Counsel Review's web app normally answers this command (its Create, Settings and Store views). You are reading this because the request came to the conversation, so do it here. Match it to one row; with no arguments, ask which with the question tool.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Make a review skill, a routine, an automation policy or a change to the look | anything to create, or "change the look" | `references/make.md` |
| See or change settings | `settings`, a model, a default, GitLab hosts, which skills run | `references/settings.md` |
| Browse, install, update or remove shared skills and routines | `store`, "install the ... skill" | `references/store.md` |

The files the table names are read as they are. Where they write `<root>` or `<data>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`.
