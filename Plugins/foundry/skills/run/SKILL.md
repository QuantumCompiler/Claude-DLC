---
name: run
description: Foundry's main job: review a branch or PR/MR, send its report, implement a change ("build" too), port with a rules file, or test an iOS app (qa). No arguments: it asks.
argument-hint: "[self | peer <PR/MR> | implement <args> | port <source> <target> --rules <file> | qa [replay | export] <ticket> | qa tests [run | remove | back | save | use] | qa web <folder> <ticket> | send <review id> [report]]"
allowed-tools: Skill(foundry:review *), Skill(foundry:implement *), Skill(foundry:implement *), Skill(foundry:port *), AskUserQuestion, Read(/${CLAUDE_PLUGIN_ROOT}/**), Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/qa.py" *)
---

Arguments: `$ARGUMENTS`

This skill is a router. Match the arguments to one row, read or hand to what its last column names, and ask only for what is missing.

| What it does | The words that pick it | Where the steps are |
| --- | --- | --- |
| Review a change | `self`, `peer`, a PR/MR number or URL, "review ...", the review options (`--routine`, `--base`, ...) | hand to the skill `foundry:review` with the Skill tool, passing the rest of the arguments |
| Implement one change here: a staged implementation in place in this git repository | `implement`, `build` (the old word), "implement this", an issue or ticket to implement, `--rules`, `--routine ... --job ... --files ...` | hand to the skill `foundry:implement` with the Skill tool, passing the rest of the arguments unchanged |
| Run a port job: a staged job over a source and a target | `port`, "port this", "write tests for it", `<source> <target> --rules <file>` | hand to the skill `foundry:port` with the Skill tool, passing the rest of the arguments unchanged |
| Use the iOS app like a person and report what is broken (no ticket), and save a problem it found as a test | "test my app", "try signing up", "QA my app", "save problem 2 as a test", "is that bug still there", `qa` with words and no ticket | `references/tester.md` |
| Test a ticket's acceptance criteria in the iOS app | `qa <ticket>`, `qa replay <ticket>`, `qa export <ticket>`, `qa tests`, `qa tests run <ticket|all>`, "show the saved tests", "test this ticket in the app" | `references/qa.md` |
| Generate a finished review's report, or post it | `send <id> [report]`, "post the review" (the app's buttons run this) | `references/send.md` |

The files the table names are read as they are, so no variables are filled in there. Where they write `<root>` or `<data>`, use: `<root>` = `${CLAUDE_PLUGIN_ROOT}`, `<data>` = `${CLAUDE_PLUGIN_DATA}`.

**An implementation asked for in plain words** (the app's New implementation button sends `implement <words>`, with `--routine <name>` or `--rules <file>` when one was picked): `foundry:implement` needs a rules file, or a routine with a job file and the files. Make what is missing before handing over: find the files the words concern, write the job file (or a whole rules file) outside the repository, and pass `--job`, `--files` or `--rules`. Ask only when the check command or the files can't be worked out. With neither `--routine` nor `--rules`, first run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/counsel.py" implementation-default`: a `routine` it names is the default implementation routine (the project's, from `.claude/orchestra/defaults.json`, else the person's), used when this project has it (otherwise say so and carry on without).

**When the request does not say whether to implement or to review** (no arguments, or words that match neither), ask with the question tool (`AskUserQuestion`, load it with ToolSearch if it is deferred): **review my branch**, **review a PR or MR** (then ask which), **implement a change** (then ask for the rules file or routine, the job and the files), or **open the app to choose** (`/foundry:info open`).

A session whose brief says never to ask the user directly sends this question to its conductor instead, and waits for the answer.
