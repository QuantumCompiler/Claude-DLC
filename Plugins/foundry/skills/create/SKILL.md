---
name: create
description: Make or change anything Foundry holds: review skills, routines, policy, settings, the app's look, Store items. Use for /foundry:create.
argument-hint: "[what to make | settings | store]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" *), AskUserQuestion, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

Foundry's web app normally answers this command (its Create, Settings and Store views). You are reading this because the request came to the conversation, so do it here. Match it to one row; with no arguments, ask which with the question tool.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Make a review skill, a routine, an automation policy or a change to the look | anything to create, or "change the look" | `references/make.md` |
| See or change settings | `settings`, a model, a default, GitLab hosts, which skills run | `references/settings.md` |
| Browse, install, update or remove shared skills and routines | `store`, "install the ... skill" | `references/store.md` |

The files the table names are read as they are. Where they write `<root>` or `<data>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`.
