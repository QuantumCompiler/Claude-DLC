---
name: run
description: Foundry's main job, implement or review code. Review your branch or a PR/MR (findings rated Critical, Medium or Low), or generate or post the report of a finished review; implement one change here (a GitHub issue, a feature or fix across files, a rules file or implementation routine; the old word build still works) or run a port job (source to target with a rules file) on Orchestra's staged engine. With no arguments it asks which.
argument-hint: "[self | peer <PR/MR> | implement <args> | port <source> <target> --rules <file> | send <review id> [report]]"
allowed-tools: Skill(foundry:review *), Skill(foundry:implement *), Skill(foundry:implement *), Skill(foundry:port *), AskUserQuestion, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

This skill is a router. Match the arguments to one row, read or hand to what its last column names, and ask only for what is missing.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Review a change | `self`, `peer`, a PR/MR number or URL, "review ...", the review options (`--routine`, `--base`, ...) | hand to the skill `foundry:review` with the Skill tool, passing the rest of the arguments |
| Implement one change here: a staged implementation in place in this git repository | `implement`, `build` (the old word), "implement this", an issue or ticket to implement, `--rules`, `--routine ... --job ... --files ...` | hand to the skill `foundry:implement` with the Skill tool, passing the rest of the arguments unchanged |
| Run a port job: a staged job over a source and a target | `port`, "port this", "write tests for it", `<source> <target> --rules <file>` | hand to the skill `foundry:port` with the Skill tool, passing the rest of the arguments unchanged |
| Generate a finished review's report, or post it | `send <id> [report]`, "post the review" (the app's buttons run this) | `references/send.md` |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>` or `<data>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`.

**An implementation asked for in plain words** (the app's New implementation button sends `implement <words>`, with `--routine <name>` or `--rules <file>` when one was picked): `foundry:implement` needs a rules file, or a routine with a job file and the files. Make what is missing before handing over: find the files the words concern, write the job file (or a whole rules file) outside the repository, and pass `--job`, `--files` or `--rules`. Ask only when the check command or the files can't be worked out. With neither `--routine` nor `--rules`, first run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" implementation-default`: a `routine` it names is the default implementation routine (the project's, from `.claude/orchestra/defaults.json`, else the person's), used when this project has it (otherwise say so and carry on without).

**When the request does not say whether to implement or to review** (no arguments, or words that match neither), ask with the question tool (`AskUserQuestion`, load it with ToolSearch if it is deferred): **review my branch**, **review a PR or MR** (then ask which), **implement a change** (then ask for the rules file or routine, the job and the files), or **open the app to choose** (`/foundry:info open`).

A session whose brief says never to ask the user directly sends this question to its conductor instead, and waits for the answer.
