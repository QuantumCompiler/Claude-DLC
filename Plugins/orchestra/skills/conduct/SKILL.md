---
name: conduct
description: Conductor of long work, one nested session per unit (release, ticket, epic, milestone), only when the user or project instructions ask for one; or record or compare a measured run (pass or fail, Orchestra on vs off). Building and porting are /foundry:run.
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
| Conduct: this session becomes the conductor, one nested session per unit (with nesting on, the default, every piece of work goes to a Lead, which drafts with agents of its own) | `--routine <name>`, "conduct", "one session per unit", a release, ticket, epic or milestone. Start it only when the user or the project's instructions ask for a conductor | `references/conductor.md` (and `references/nest.md` when nesting is on; `references/release.md` for one pull request per release) |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>`, `<data>` or `<session>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`, `<session>` = `${CLAUDE_SESSION_ID}`.

**With no arguments**, ask with the question tool (`AskUserQuestion`, load it with ToolSearch if it is deferred), the likely option first:

1. **Run this as one session per unit** — the conductor (Leads and their agents when nesting is on); then ask what to conduct. Where there are no session tools, or a start is refused, the conductor says so and never quietly starts a plain session or does the work here.
2. **Measure** — then ask which: record a run, or compare a task.

A session whose brief says never to ask the user directly sends this question to its conductor instead, and waits for the answer.

With arguments that match no row, say in one line what this command can do and ask the same question.

**Progress box, by default.** A Conductor and every Lead, of any plugin, keep the app's task list as "The progress box" in `references/nest.md` says: one line per ticket or job, the session under it named in `session`, at most 12 lines, one `in_progress`. A Lead ends each turn with one status line per ticket in work: ticket, stage.
