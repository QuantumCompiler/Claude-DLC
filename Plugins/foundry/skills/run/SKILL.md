---
name: run
description: Foundry's main job, build or review code. Review your branch or a PR/MR with Counsel Review (findings rated Critical, Medium or Low), or generate or post the report of a finished review; build one change here (a GitHub issue, a feature or fix across files, a rules file or build routine) or run a port job (source to target with a rules file) on Orchestra's staged engine. With no arguments it asks which.
argument-hint: "[self | peer <PR/MR> | build <args> | port <source> <target> --rules <file> | send <review id> [report]]"
allowed-tools: Skill(foundry:review *), Skill(foundry:build *), Skill(foundry:port *), AskUserQuestion, Read(/${CLAUDE_PLUGIN_ROOT}/**)
---

Arguments: `$ARGUMENTS`

This skill is a router. Match the arguments to one row, read or hand to what its last column names, and ask only for what is missing.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Review a change | `self`, `peer`, a PR/MR number or URL, "review ...", the review options (`--routine`, `--base`, ...) | hand to the skill `foundry:review` with the Skill tool, passing the rest of the arguments |
| Build one change here: a staged build in place in this git repository | `build`, "build this", an issue or ticket to implement, `--rules`, `--routine ... --job ... --files ...` | hand to the skill `foundry:build` with the Skill tool, passing the rest of the arguments unchanged |
| Run a port job: a staged job over a source and a target | `port`, "port this", "write tests for it", `<source> <target> --rules <file>` | hand to the skill `foundry:port` with the Skill tool, passing the rest of the arguments unchanged |
| Generate a finished review's report, or post it | `send <id> [report]`, "post the review" (the app's buttons run this) | `references/send.md` |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>` or `<data>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`.

**A build asked for in plain words** (the app's New build button sends `build <words>`, with `--routine <name>` or `--rules <file>` when one was picked): `foundry:build` needs a rules file, or a routine with a job file and the files. Make what is missing before handing over: find the files the words concern, write the job file (or a whole rules file) outside the repository, and pass `--job`, `--files` or `--rules`. Ask only when the check command or the files can't be worked out. With neither `--routine` nor `--rules`, first run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" build-default`: a `routine` it names is the default build routine (the project's, from `.claude/orchestra/defaults.json`, else the person's), used when this project has it (otherwise say so and carry on without).

**When the request does not say whether to build or to review** (no arguments, or words that match neither), ask with the question tool (`AskUserQuestion`, load it with ToolSearch if it is deferred): **review my branch**, **review a PR or MR** (then ask which), **build a change** (then ask for the rules file or routine, the job and the files), or **open the app to choose** (`/foundry:info open`).

A session whose brief says never to ask the user directly sends this question to its conductor instead, and waits for the answer.
