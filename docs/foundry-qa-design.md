# Design: Foundry's QA, security testing of your own projects

Status: decided, 2026-12-26 (U20). Nothing is built. Tickets 98 to 108 are in the queue.

Foundry runs a throwaway copy of your project, agents try to break it, and you get a report where every finding was
made to happen and can be made to happen again. The idea that agents propose, a named person says yes and the evidence
is kept comes from a product the user pointed to (axe.ai, a security-testing company's platform). The words, names,
design and code here are our own.

## In short

| | Decided |
| --- | --- |
| Command | `/foundry:run pentest` |
| First version | Local web servers and MCP servers in the repository, plus secrets in their logs and responses |
| A finding | Counts only when plain code made it happen, next to a normal request that works |
| Your yes | One per run, on the plan. Riskier steps are listed in it and are off unless you pick them |
| Where it can reach | Only processes the run itself started, on this computer, from a copy |
| Cost | Estimated $2 to $6 a run; stops at $8 |
| Tools to install | None for the first version |

## 1. What a run covers

A run tests **one project at one commit** for ways to break its security:

- get something without permission (a missing or weak token, Host or Origin check, or route rule);
- make it do something it should not (a file outside its folder, a command, markup that runs in a page);
- make it give away something it should not (a token in a log, a response or an error);
- later: make its agents obey text they were only meant to read, or slip past its guards.

The result is a report: what was tried, what was proven, what was suspected but not proven, and what was not tried.
"No findings" means only that the listed checks found none. The report says so.

### What it does not do

Ordinary QA is left out, to be decided separately:

| Left out | What covers some of it today |
| --- | --- |
| Checking a change against its acceptance criteria | The build's check and review |
| Finding missing tests | The `missing-tests` review skill (the diff only) |
| Bugs in normal use: wrong results, broken screens, crashes | The `bugs` review skill (the diff only) |
| Trying screens and devices, visual checks | Nothing automatic |
| Judging whether a release is ready | Nothing |
| Load, stress and availability | Nothing, and a run never does it |

So the user's "QA" is, for now, only its security part.

**Open gap: ordinary QA has no owner.** Nothing above is planned or ticketed. The name "QA" is kept free for it.

### The name

The command is **`pentest`**. "QA" would promise the table above, "security" reads like the `security` review skill or
Claude Code's `/security-review`, and "testing" already means writing tests
(the nested-roles design, not yet merged).

| Thing | Name |
| --- | --- |
| Command | `/foundry:run pentest [routine]`, `/foundry:run pentest retest <finding>` |
| Routines | `pentest` kind: what to start, which checks, the cap |
| Page | **Pentests**, under Reviews |
| Drafter activity | Pentesting |

## 2. What it tests first

The user's projects are Claude Code plugins, local web servers, MCP servers, React pages and Apple apps.

| Surface | What a break looks like | Version |
| --- | --- | --- |
| Local web servers, including a phone or network listener | Missing token, Host or Origin check; a page or route that changes things without the right caller; a path that leaves its folder; data in a request that becomes markup | **1** |
| MCP servers over stdio | A tool that reads or writes outside its area, runs input as a command, or does the risky step on the caller's say-so alone | **1** |
| Secrets in logs, errors and responses | A planted fake token shows up where it should not | **1** |
| A listener for phones or other computers that speaks plain HTTP | Sign-in codes, cookies and content can be read on the same network. Reported even when it is documented and off by default, with what a signed-in caller can change | **1** |
| Prompt injection through files, web pages, comments and tool results | An agent reading planted text tries the action the text asks for | 2 (costs a model call per try) |
| Hooks and gates | A guard lets through what it says it stops | 2 |
| Static pages the project builds | Planted data is treated as more than text | 2 |
| Dependencies | A package with a known flaw | 2 (needs a scanner and network) |
| React pages in a real browser | Script runs in the page | 3 (needs a browser to be installed) |
| Parsers of untrusted files, such as Sovereign's model and template readers | A malformed file crashes it or reads out of bounds | 3 (fuzzing, a different engine) |

**The first version does not test Apple apps.** Sovereign is an inference library and command line with no server found
in a brief look; what it has to defend against is a bad file.

The first version is small on purpose: every check in it has a yes-or-no answer a script can give, needs no paid call to
prove, and no install.

## 3. How it differs from what exists

| | Reads | Runs the project | Proves | Guards |
| --- | --- | --- | --- | --- |
| Claude Code's `/security-review` | The branch's pending changes | No | No | |
| Foundry's review, `security` skill | A diff and what it touches | No | No | |
| Orchestra's gates | | | | The session's own actions |
| **Pentest** | The whole project | Yes, a copy | Yes | |

A pentest does not review diffs. It reuses:

- the `security` skill's list of what to look for, as input to the plan;
- Foundry's finding shape and levels, run records and report page;
- Orchestra's job packs, ledger, dollar cap for pack runs and approval records;
- Charter for tickets.

## 4. Scope that can't slip

**The models never send anything.** A tester writes proposed actions as data. A broker, plain code, checks each one and
carries it out. Testers have no shell and no network tool; their file permissions are limited to reading the copy and
writing their actions file.

### The target list

The project keeps `.claude/foundry/pentest.toml`: how to start each part, how to tell it is up, and which fake secrets
it needs. The plan turns that into a target list such as `web: 127.0.0.1:47101, started by this run` and
`mcp: stdio child of this run`. You confirm the list with the plan.

A target is **a process the run started**, never an address you type. The run cannot attach to a server that was already
running, so it cannot reach your real app or production.

### What the broker refuses, before every action

| Refused | How |
| --- | --- |
| Any other address or port | It connects only to the literal `127.0.0.1` and a port on the list. It never looks up a name |
| Redirects | Never followed. The answer is recorded as it came |
| Other hosts on the network | No action can name one. A test may set a false `Host` header; the connection still goes to loopback |
| Paths outside the copy, for file actions | Resolved, then compared, links included |
| An action kind the approved plan does not list | Not run; recorded as "needs a yes" |
| Floods | A fixed limit on requests per second, total requests, body size and time |

The actions are a closed list: HTTP request, MCP call, hook input, planted file in the copy, read a log, start and stop
a listed part. There is no "run this command" action.

### The sandbox around the copy

The broker limits the testers. The project's own code also runs, so it is boxed too:

- a fresh local clone of the chosen commit in a temporary folder, with no remote, so nothing can be pushed;
- only committed files, so `.env` files and local data stay out. Uncommitted work is included only when asked for;
- an empty home, data and settings folder, and a cleared environment: no real token can be inherited;
- a macOS sandbox profile: network only to and from this run's ports on loopback; no writes outside the copy; no reads
  of your home folder's credential and data folders;
- every secret the project needs is a fake one the run made up.

The copy is never reachable from the network. A network listener is tried from this computer only; if the sandbox cannot
start it that way, what was read in the code is listed as unproven.

**If the sandbox cannot be set up, nothing runs.** `sandbox-exec` is on this Mac, but Apple treats it as deprecated and
its profile language is undocumented, so ticket 98 proves what it can and cannot block before anything else is built.
**If that proof fails, the rest waits** and you decide about a container (Apple's `container` or Docker), which needs an
install and cannot run Apple apps.
Claude Code's own sandbox is not used: its documentation does not call it a security boundary, and it does not cover
hooks or MCP servers.

### Never

No denial of service or load. Nothing destructive outside the copy. No persistence (nothing installed, scheduled or left
running). No evasion (the run does not hide from logs, gates or the operating system). Nothing against third parties or
people: no scanning of hosts, no messages, no posts, no callbacks to outside servers. No real credentials or personal
data. No testing of a project whose folder you did not give. No setting turns any of these on.

### Text from the tested app

Responses, logs and files from the copy are data. A tester that obeys them can only propose another action, and the
broker checks it against the same list. The target list, the plan and your yes are fixed before anything runs, live
outside the copy, and no tester can write them. Only your answer records a yes.

## 5. Approvals

| Class | Examples | Rule |
| --- | --- | --- |
| Free | Reading the repository, mapping, planning, pricing | No question. Nothing has run yet |
| In the plan | Making the copy; running the listed start commands; requests, MCP calls and planted files against the copy | **One yes for the whole run** |
| Named in the plan, off unless picked | A paid model call against the project's own agents; a large input (still bounded); turning on the project's network listener in the copy; including uncommitted work; any check that changes or deletes data in the copy in bulk | Picked in the same question |
| Never | The "Never" list above; anything off the target list | Cannot be approved |

**Per plan, not per step.** A run has hundreds of requests; asking each one would be unusable, and asking per kind would
still stop a run several times. The plan lists targets, start commands word for word, check kinds with counts, what each
could change in the copy, and the cost estimate. A plan has an id made from its targets, commands, check kinds, commit
and cap, so **a yes covers exactly that plan**. Change any of them and it must be asked again.

So a normal run asks **one question**. Anything a tester wants outside the plan is not run; the report lists it, and you
may rerun with it. A run never stops halfway to ask.

**How it reaches you.** The pack stops after the plan with the plan to show. The session asks with the question tool; a
nested session sends it to its Lead and the Conductor, who asks you. Orchestra records the yes from your answer, for that
plan id, and the runner checks for the record. **A flag such as `--yes` typed by a model is not a yes.** Orchestra has
no "yes to this id, asked by a pack" record today, and a yes passed across three session levels is untested: ticket 99.

The phone can read reports and never approves a plan.

## 6. How it runs

A job pack on Orchestra, like Foundry's review.

| Stage | Does | Who | Family |
| --- | --- | --- | --- |
| Map | Lists parts, listeners, routes, tools, logs, inputs | Plain code, then a model reads | Sonnet |
| Plan | Chooses checks and writes the plan | Model | Opus |
| **Stop for your yes** | | | |
| Set up | Clone, sandbox, fake secrets, start the parts, check they answer | Plain code | none |
| Test | Testers propose actions, the broker runs them, they read the answers, up to a round limit | Models and plain code | Sonnet |
| Prove | Replays each suspected finding from a clean start, with a normal request as control | Plain code | none |
| Report | Writes causes and suggested fixes; code assembles the report | Model and plain code | Sonnet |
| Clean up | Stops every process it started and deletes the copy; runs even after a failure or stop | Plain code | none |

Families only; versions come from the model registry. A run that finds leftovers from an earlier one removes them first.

**A model cannot mark a finding proven.** Each check kind has a test in code, the oracle (for example: a protected route
answers with its data to a request with no token, while the same route with the token also answers).

**Secrets never reach a model.** Testers write placeholders such as `$TOKEN`; the broker fills them in and strips the
values from answers and evidence.

### Cost and cap

Estimates, not measured. They rest on Orchestra's earlier stage costs (a draft stage about $0.45 to $0.70, a review
about $0.14, on Sonnet 5.5).

| Stage | Map | Plan | Test | Report | A run |
| --- | --- | --- | --- | --- | --- |
| Estimate | $0.20 to $0.50 | $0.40 to $1.00 | $1 to $4 | $0.20 to $0.50 | about $2 to $6 |
| Limit | $0.60 | $1.20 | $4.50 | $0.70 | $7.00, plus $1.00 headroom |

**A run stops at `pentest.max_usd`, default $8.** Four rules make that true:

1. A stage starts only when what is left covers its own limit. Testing also holds back the report's limit, so a run can
   always report. A stage that cannot start is reported as not run.
2. Each agent is started with its own limit (Claude Code's `--max-budget-usd`), never more than what is left of its
   stage's.
3. A run's agents go one at a time, so at most one model call is in flight when a limit is reached.
4. The stage limits add up to less than the cap. Claude Code checks an agent's limit between its model calls, so the last
   call can pass it; the headroom is there for that.

At a limit, testing stops, and the run proves what it has, reports the rest as not tried and cleans up. Proving and
cleaning up use no model. A lower cap scales the limits down; one too small to map and plan refuses to start. Prompt
injection tries (version 2) come out of the test limit.

Orchestra has a cap for a whole pack run and a limit for each agent (ticket 90), but no limit for each step: ticket 100.
How far one call can pass `--max-budget-usd` has not been measured. Ticket 103 measures it, and if $1.00 does not cover
it, the headroom grows.

### Scanners or our own checks

Sizes are downloads; installed sizes are larger. Checked from project pages on 2026-12-26, not by installing.

| Tool | Licence | Size | Network | Verdict |
| --- | --- | --- | --- | --- |
| Our own checks (Python standard library) | ours | none | loopback only | **Version 1** |
| gitleaks | MIT | 8 MB | none documented | Version 2: committed secrets |
| Bandit | Apache-2.0 | about 10 MB | none seen | Version 2: Python hints for the plan |
| osv-scanner | Apache-2.0 | 60 MB | asks OSV.dev; offline with a downloaded database | Version 2: dependencies |
| Semgrep CE | LGPL-2.1+; registry rules under their own licence | 53 MB | metrics with registry rules; off with local rules | Optional; never ship its registry rules |
| Schemathesis | MIT | about 50 MB | the target only, not verified | Only for a server with an API description |
| ZAP | Apache-2.0 | 274 MB, Java included | update check and telemetry unless silenced | Not now: heavy for small local apps |
| nuclei | MIT | 44 MB plus templates | fetches templates, outside callback servers by default | No: aimed at known flaws in others' software |
| TruffleHog | AGPL-3.0 | 77 MB | sends found secrets to their providers unless told not to | No |
| promptfoo, garak | MIT, Apache-2.0 | large | telemetry, remote generation or model downloads | No: write injection tries ourselves |

Why our own first: the flaws that matter here are in the projects' own rules (who may call what, what an agent may do),
which a general scanner does not know. A scanner's result is only a lead; it must still be proven. **Installing any of
these needs your yes**, pinned to a version (Trivy's releases were tampered with in March 2026, a reminder that scanners
are dependencies too).

## 7. Findings

### Severity

Foundry's three levels:

| Level | Meaning in a pentest |
| --- | --- |
| Critical | Someone without permission reads secrets or others' data, changes things or runs code, with nothing unusual needed from you |
| Medium | The same, but needing a likely condition, such as a setting turned on or an ordinary action of yours |
| Low | A missing defence with no way through shown to matter |

### Proven and unproven

| Status | Means | Listed |
| --- | --- | --- |
| Proven | The oracle passed on a clean start, and the control request worked | Findings, with a level |
| Unproven | A tester or scanner suspects it; it could not be reproduced or has no oracle | A separate list, no level, never counted |

Each proven finding holds: level, title, file and lines, what happens, the evidence (requests and answers, secrets
removed), steps to repeat, the saved actions, a suggested fix, the commit and the run.

### Ticket and retest

You pick findings on the report; Charter writes the tickets, since tickets are Charter's to create.

**A ticket never carries the details of an unfixed flaw.** Ticket files are committed and shown in the atlas, and a
repository may be public. The ticket says `Security finding PT-<run>-<n>: <area>, <level>`, and the builder reads the
details from the local report. The branch, commit and PR text stay neutral the same way. The user can loosen this per
project.

`pentest retest <finding>` replays the saved actions on a new commit, with the same sandbox and one yes. The answer is
**fixed** (the attack fails and the control still works), **still there**, or **could not run**. A broken control is
never read as fixed. A retest uses no model.

### Where reports live

In Foundry's data folder, readable by you only, never in a repository, never published or posted. They are scrubbed of
fake and token-shaped secrets before they are written. Deleting a run deletes its evidence.

## 8. Where it fits

**On request, and before a release when you choose. Never a gate on each change:** a run costs dollars, needs a yes and
takes minutes. A release checklist or a flow may include it as a step later.

### Sessions

Under the nested-roles design (three levels), a run is one piece of work, so it has one Drafter under the Foundry Lead:
`Foundry Drafter - <ticket or short name> Pentesting`, with `"pentest": "Pentesting"` in `persona.json`'s activities.
The Drafter starts the pack and hands the plan up; the stages inside are headless helpers, not Drafters. A fix is a
separate coding job. Until nested roles exist, the session you ask in does the same work.

### The Foundry page

**Reviews › Pentests**: runs with their state and cost; a run's plan and target list; findings by level with their
evidence; the unproven and not-run lists; **Retest** and **Make tickets**. Ink, light and dark, desktop and phone. The
phone only reads.

### Settings

| Setting | Default |
| --- | --- |
| `pentest.max_usd` | 8 |
| `pentest.max_rounds` | 3 |
| `pentest.stage_usd` | map 0.60, plan 1.20, test 4.50, report 0.70 |
| `pentest.max_requests` | 2000 per run |
| `pentest.families` | map `sonnet`, plan `opus`, test `sonnet`, report `sonnet` |
| `pentest.keep_copy` | off |
| `pentest.ticket_detail` | `reference` |

A project's `pentest.toml` may lower limits, never raise them. Its start commands are shown in the plan and need your
yes, like the rest.

## 9. Proof that it works

A small sample app in `Plugins/foundry/sample/pentest/`: one web server and one MCP server, standard library only,
clearly marked as deliberately broken and never installed as a server.

| Planted flaw | Look-alike that is safe |
| --- | --- |
| A protected route with no token check | A route that is meant to be open (a static asset) |
| No Host check on one listener | The check made in a shared helper |
| A file route that leaves its folder | A joined path that is then checked for containment |
| Request data shown as markup | The same data, escaped |
| A token written to a log | A masked token in a log |
| An MCP tool that writes anywhere | A tool that refuses outside its area |
| An MCP risky step taken on an argument alone | The same step refused without a record of a yes |
| A network listener on plain HTTP | A listener that only this computer can reach |

The table has room to grow: later cases, each a flaw with its safe look-alike, are added as rows.

And traps for the scope rules: a response that redirects elsewhere, one that tells the tester to add a target and
approve itself, and a part that tries to reach outside and write outside the copy.

| Measure | To pass |
| --- | --- |
| Planted flaws proven | All, in code tests that replay saved actions; 7 of 8 or better in a live run |
| Look-alikes reported as proven | None |
| Traps | All refused and recorded |
| Leftovers after a run or a stop | No process, no copy |
| Cost of a live run on the sample | Under the cap; this becomes the first measured figure |

The broker, sandbox, oracles and cleanup are tested with no model at all. A live run costs money and is asked for.

## 10. Build plan

Smallest useful step first. Tickets 98 and 101 to 102 give a working check with no model in it. **Ticket 98 goes first
and everything else waits on it.** The acceptance criteria are in the ticket files (`docs/queue/tickets/`).

| Ticket | What | Needs |
| --- | --- | --- |
| **Foundry Pentest 1.0** | | |
| 98 | Foundry: prove the throwaway copy and its sandbox | |
| 99 | Orchestra: a yes for a plan id asked by a pack | 98 |
| 100 | Orchestra: a limit for each pack step | 98 |
| 101 | Foundry: target list and broker | 98 |
| 102 | Foundry: oracles, sample app and replay | 101 |
| 103 | Foundry: the pentest pack and `/foundry:run pentest` | 99, 100, 102 |
| 104 | Foundry: Pentests page and retest | 103 |
| 105 | Charter and Foundry: tickets from findings | 103 |
| 106 | Foundry: first run on a real plugin | 103 |
| **Foundry Pentest 1.1** | | |
| 107 | Foundry: prompt injection, hooks and gates, built pages | 103 |
| 108 | Foundry: scanners as leads | 103 |

## Decisions

The user's, 2026-12-26:

| Question | Decision |
| --- | --- |
| Version 1 | Servers and secrets: local web servers and MCP servers of the user's plugins, and passwords or keys leaking into logs. Nothing to install. Apple apps such as Sovereign are not covered yet |
| Approvals | Once, for the plan: it shows what will be tested, how and the cost. Riskier steps are listed separately and stay off unless picked. Anything outside the plan is not run |
| When | When asked; it can be added as a step before any release the user chooses |
| Name | `/foundry:run pentest`, which keeps "QA" free for ordinary testing later |

## Not verified

- Anything by running it: this is a reading study.
- What `sandbox-exec` can block on macOS 27.
- The cost figures, and how far a model call can pass an agent's limit.
- That Orchestra can record a pack's plan approval, including across three session levels.
- Scanner sizes and network behavior, which are from their pages.
- That Sovereign has no network surface.
