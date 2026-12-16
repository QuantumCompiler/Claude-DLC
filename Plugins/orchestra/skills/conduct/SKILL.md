---
name: conduct
description: Orchestra's main job. Act as the conductor of a long piece of work, one nested session per unit (a release, ticket, epic or milestone), only when the user or the project's instructions ask for a conductor or for one session per unit; or record or compare a measured run (save this session as a run of a task with pass or fail, show the Orchestra-on and Orchestra-off runs side by side). Building and porting are Foundry's (/foundry:run). With no arguments it asks which.
argument-hint: "[record <task> <pass|fail> | compare <task> | flow <routine> [key=value ...] | --routine <name> [what to conduct]]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *), Skill(foundry:run *), AskUserQuestion, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

This skill is a router. Match the arguments to one row, read or hand to what its last column names, and ask only for what is missing.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Build or port (Foundry's job now) | `build`, `port`, "build this", "port this" | say it is now `/foundry:run`, and hand to the skill `foundry:run` with the Skill tool, passing the arguments unchanged |
| Record a measured run: save this session as a run of a task with its check result | `record <task> <pass or fail>` | `references/measure.md` |
| Compare a measured run: the Orchestra-on and Orchestra-off runs of a task side by side | `compare <task>` | `references/measure.md` |
| Flow: run a flow routine, its steps one after another in the background, with a budget and a cost tree | `flow <routine> [key=value ...]`, "flow", "run the flow" | `references/flow.md` |
| Conduct: this session becomes the conductor, one nested session per unit | `--routine <name>`, "conduct", "one session per unit", a release, ticket, epic or milestone. Start it only when the user or the project's instructions ask for a conductor | `references/conductor.md` |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>`, `<data>` or `<session>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`, `<session>` = `${CLAUDE_SESSION_ID}`.

**With no arguments**, ask with the question tool (`AskUserQuestion`, load it with ToolSearch if it is deferred), the likely option first:

1. **Run this as one session per unit** — the conductor; then ask what to conduct.
2. **Measure** — then ask which: record a run, or compare a task.

A session whose brief says never to ask the user directly sends this question to its conductor instead, and waits for the answer.

With arguments that match no row, say in one line what this command can do and ask the same question.
