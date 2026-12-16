---
name: conduct
description: Orchestra's main job. Build one change here (a GitHub issue, a feature or fix across files, "build this with Orchestra", a rules file or build routine) hands to the orchestra:build skill; run a port job (port a module, write tests for it, source to target with a rules file) hands to orchestra:port; record or compare a measured run (save this session as a run of a task with pass or fail, show the Orchestra-on and Orchestra-off runs side by side); or act as the conductor of a long piece of work, one nested session per unit (a release, ticket, epic or milestone), only when the user or the project's instructions ask for a conductor or for one session per unit. With no arguments it asks which.
argument-hint: "[build <args> | port <source> <target> --rules <file> | record <task> <pass|fail> | compare <task> | --routine <name> [what to conduct]]"
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/orchestra.py" *), Skill(orchestra:build *), Skill(orchestra:port *), AskUserQuestion, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

This skill is a router. Match the arguments to one row, read or hand to what its last column names, and ask only for what is missing.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Build one change here: a staged build in place in this git repository | `build`, "build this", an issue or ticket to implement, `--rules`, `--routine ... --job ... --files ...` | hand to the skill `orchestra:build` with the Skill tool, passing the rest of the arguments unchanged |
| Run a port job: a staged job over a source and a target | `port`, "port this", "write tests for it", `<source> <target> --rules <file>` | hand to the skill `orchestra:port` with the Skill tool, passing the rest of the arguments unchanged |
| Record a measured run: save this session as a run of a task with its check result | `record <task> <pass or fail>` | `references/measure.md` |
| Compare a measured run: the Orchestra-on and Orchestra-off runs of a task side by side | `compare <task>` | `references/measure.md` |
| Conduct: this session becomes the conductor, one nested session per unit | `--routine <name>`, "conduct", "one session per unit", a release, ticket, epic or milestone. Start it only when the user or the project's instructions ask for a conductor | `references/conductor.md` |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>`, `<data>` or `<session>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`, `<session>` = `${CLAUDE_SESSION_ID}`.

**With no arguments**, ask with the question tool (`AskUserQuestion`, load it with ToolSearch if it is deferred), the likely option first:

1. **Build one change here** — then ask for the rules file or routine, the job file and the files, reading what you can first (the open issue or PR, the project's routines through `orchestra.py routines`).
2. **Run this as one session per unit** — the conductor; then ask what to conduct.
3. **Port or measure a job** — then ask which: port a source to a target, record a run, or compare a task.

A session whose brief says never to ask the user directly sends this question to its conductor instead, and waits for the answer.

With arguments that match no row, say in one line what this command can do and ask the same question.
