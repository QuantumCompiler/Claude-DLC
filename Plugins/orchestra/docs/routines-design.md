# Design: implementation routines and implementation skills

Status: built in Orchestra 0.7.0, 2026-12-15. Builds on Orchestra 0.6.0 (one-turn implementations, the review gate).

## Goal

Stop writing the same rules file again for every build. A project describes once how its changes are built (its
invariants, its documentation duties, its check, its review gate), and each implementation names only its job and its files.
The same routines also describe conducting: the conductor session that starts one nested session per unit.

The idea comes from counsel-review's routines and skills. The content does not: counsel-review's skills say what
to look for *after* a change. Orchestra's say what the drafter must know and keep *while* making it. Review
concerns stay in counsel-review, and the review gate joins the two.

## What it fixes

In the Sovereign releases (v0.0.2 to v0.4.0), the release sessions wrote 64 rules files, about 3,000 characters
each. Most of each file repeated the same text: the layer law, hermetic tests, the concurrency rules, the
MILESTONES and ROADMAP duties, `lib/scripts/ci/test.sh`, `--check-timeout 2400`. That text was:

- **written by the model every time**: about 47K output tokens on Sonnet 5.5;
- **kept in the release session's context**, which every later turn re-reads;
- **free to drift**: one item's rules file can leave out a rule another kept;
- **awkward to write**: the ticket body had to be copied in with every heading moved one level down, because
  Orchestra reads each `## ` line as a section.

The token saving is modest. The larger gains are consistency, a short release skill, and routines that other
projects (Apogee, iStation, EZ-Blackjack) can have too.

## The two new things

### An implementation skill: one concern the drafter must keep

A Markdown file. Its front matter says when it applies; its sections are added to the implementation's own.

```markdown
---
name: sovereign-layer-law
applies: Any change to engine code
when: ["lib/src/engine/**"]
---
# Sovereign: layer law and no dependencies

## Rules
- Layers depend only downward, as lib/src/engine/architecture/modules.json declares.
- No third-party dependency and no Metal Performance Shaders.

## Files
- lib/src/engine/architecture/modules.json

## Inventory
- Each changed module's layer and its dependsOn list in modules.json.

## Review
- No import points upward or sideways.
```

| Section | Goes into |
|---|---|
| `## Rules` | the brief's Rules (the invariants the drafter keeps) |
| `## Files` | the implementation's area, so the inventory reads them |
| `## Inventory` | what the inventory lists |
| `## Review` | what Orchestra's own reviewer checks (unused when a review gate runs) |

**`when`** (optional) is a list of path globs. The skill applies only when a file in the implementation's area matches,
so a kernels skill joins only builds that touch kernels. Plain code makes this choice, not a model; this is the
part counsel-review gives to its hunter, and here it costs nothing.

### An implementation routine: a named profile

A TOML file: which skills, and how the implementation runs.

```toml
name = "sovereign-item"
description = "One Sovereign backlog item, built to the engine guide's rules"
skills = ["sovereign-layer-law", "sovereign-hermetic-tests", "sovereign-concurrency", "sovereign-docs-duties"]
check = ["lib/scripts/ci/test.sh"]
check_timeout = 2400
max_rounds = 3
review_gate = "counsel-review sovereign"
notes = "Sovereign is a native Swift 6 + Metal inference engine. Tests are written first, so they fail without the change."
job_drop_sections = ["Comments"]
```

| Key | Means |
|---|---|
| `skills` | the implementation skills it always includes (a skill's `when` can still leave it out) |
| `check`, `check_timeout` | the check commands and their time limit |
| `max_rounds` | fix rounds |
| `review_gate` | the Foundry routine that reviews the change (see the gate design), then a persona's gates, one per line or `;`-separated (`foundry sovereign` then `atelier ui-review`): the persona lists the routine under `gates` and ships a job pack of that name whose script steps print `result: {"findings": [...]}`. After the review passes each gate runs in order; critical and medium findings go to a fix round and every gate runs again; no verdict is never a pass |
| `gate_fix_levels` | levels (`critical`, `medium`, `low`) of Foundry findings that also go back to a fix round. These add up rather than override: see below |
| `review_required` | `true` only (0.98.0), like `--require-review`: a run whose Foundry review did not happen fails and says why. That covers Foundry not being found (Orchestra's reviewer does not stand in), a run that is not one-turn (it fails at start), and a last change the gate did not review. A run with no Foundry gate is not started |
| `notes` | a short paragraph put at the top of the brief |
| `files` | paths every build of this routine includes (optional) |
| `inventory` | `run` (default) or `skip`, for routines whose builds are small, such as docs-only ones |
| `review` | `run` (default) or `skip`: no review stage, the check alone decides; for mechanical changes. A review gate still runs |
| `job_drop_sections` | headings of a job file to leave out (a ticket's `## Comments`) |

## How an implementation uses them

```
/foundry:implement --routine sovereign-item --job lib/documentation/backlog/tickets/42.md --files a.swift,b.swift
```

- **`--job <file>`** reads the file as the Job, whole and raw: its `## ` headings stay as they are, because the job
  file is never split into sections. Headings named in `job_drop_sections` are cut, with what is under them.
- **`--files`** names the area (comma-separated). A ticket's own file list could also come from a project script.
  Sovereign's could come from `backlog.py show --files`.
- **A rules file still works**, with or without a routine. Given both, the rules file's sections are added to the
  routine's (Rules, Files, Review); its `## Check` replaces the routine's.

The implementation's start output, and its report, name the routine and the skills used, and say which skills `when` left out.

### Which value wins

One order, for every value:

1. the implementation's arguments (`--max-rounds`, `--check-timeout`, `--counsel`);
2. the rules file;
3. the routine;
4. the project's settings (`.claude/orchestra.json`);
5. the user's settings (`<data>/settings.json`);
6. Orchestra's defaults.

**The gate's fix levels are the exception: they add up.** A review gate sends back the levels in
`playbook.counsel_fix_levels`, plus those in the routine's `gate_fix_levels`, plus those of `--fix-levels
<level,level>` (0.97.0). None of the three removes a level another gives.

## Where the files live

| Place | For |
|---|---|
| `<project>/.claude/orchestra/routines/*.toml` and `skills/*.md` | a project's own, committed with it, reviewed with it |
| `<data>/routines/*.toml` and `<data>/skills/*.md` | yours, for every project |
| `<plugin>/routines/*.toml` and `<plugin>/build-skills/*.md` | a persona's own (a plugin with a `persona.json`), shipped with the plugin |

A project's file wins over yours of the same name. A persona's routines are named `<id>:<routine>` (the file
`routines/ticket.toml` of the persona `charter` is `charter:ticket`; the file's own name has no prefix). Orchestra
finds the persona as it finds a job pack's plugin: beside Orchestra, else its newest installed copy. Only the
personas listed in the setting `personas.enabled` (default `["foundry", "charter"]`; yours, then the project's) have
their routines listed and run; the setting gates persona routines only, not job packs or stage packs. A persona that
is switched on but not installed, or whose folder cannot be read, is skipped. A file in a project's or your folder
can never take a name with `:`, so no project file can stand in for a persona's routine. A persona routine's build
skills are found in this order: the project's, its superprojects', yours, then that persona's `build-skills/`; a
project's or your own routine does not see a persona's skills. A conduct routine may name a persona implementation routine
(`implementation_routine = "charter:ticket"`), and a persona may ship a conduct routine. This differs from counsel-review, whose Sovereign skills live
in its data folder. In a persona routine's `check` commands, `{persona}` is replaced by the persona's folder,
shell-quoted (`shlex.quote`), when the routine is loaded (`routines.load`); a project's or your own routine keeps the
text as it is. An implementation's rules come from the project's own documents and change with them, so they belong in
the repository.

### Aliases: an old routine name that still works (0.75.0)

A persona's `persona.json` may rename routines it took over: `"aliases": {"charter:idea-to-spec": "compass:idea-to-spec"}`
(old name to new name, both `<persona>:<routine>`). A project that names the old routine keeps working:

- **A name no routine has** is looked up in the aliases of every installed persona, once (never a chain). The new routine
  runs, and the run's start output says `charter:idea-to-spec is now called compass:idea-to-spec: running ... Use ... from
  now on.` A flow step's `run` and a conduct routine's `build_routine` are followed in the same way.
- **A routine that still exists under the old name wins.** While the old persona keeps its routine, the alias is not used (the
  deprecation window); remove the routine to make the alias take over.
- **An alias to a persona that is not installed or not in `personas.enabled` fails**, naming the persona and what to do
  (install the plugin, or add the id to `personas.enabled`); an alias to a routine the target does not have fails too.
- **`routines check`** reports an alias that is not `<persona>:<routine>` to `<persona>:<routine>`, one that points at
  itself, a chain or a loop (the target is itself an old name), an old name that two personas claim (neither is followed),
  and an alias of an enabled persona whose target is missing or switched off.

## What `owns` does (0.94.0)

`persona.json` `owns` is a list of path globs for the files a persona writes ([personas-design](../../../docs/personas-design.md),
"Files a persona owns"). A run of a persona's routine is checked: each changed file must be in `owns` or be one the user
named for the run (`--files`, the files of a `--rules` file, the job file, a flow's own inputs).

- **Mode.** The setting `personas.owns_mode` is `off`, `warn` (the default: the report lists the files) or `enforce` (the
  run fails). A project file may tighten it; a lower value there waits for your yes. A flow with `owns = "enforce"`, an
  implementation routine with the same key, and `--owns enforce` require enforcement whatever the setting says.
- **Attribution.** A flow's `check` and `agent` steps belong to the persona of that flow, a `pack` step to the pack's
  persona, a build step to its routine's persona. Steps of no persona are not checked, also under a required flow.
- **What counts.** Files that already differed from HEAD when the run started, and are still as they were, are not
  blamed. Committed, deleted and renamed files count (both paths). A path and the real path behind it must both be
  allowed. The check compares what git sees in the run's repository. A resumed flow step still answers for what an
  earlier attempt changed and did not restore, also when that attempt's process was killed.
- **Cannot check.** An enforced run whose check cannot run fails; so does a required run of a persona without `owns`.
  `routines check` reports an `owns` entry that is not a valid glob.

## Commands

- `/orchestra:routines`: list the routines and skills this project can use, and where each comes from, with the
  persona routines (`<id>:<routine>`) of the personas switched on, and one line saying which personas are installed
  and whether each is on.
- `/orchestra:routines show <name>`: the routine with its skills expanded: the brief sections an implementation would get
  (for a persona routine, with that persona's implementation skills last in the order).
- `orchestra.py routine check [<name>]`: check that every named skill exists, every `when` glob is valid, every
  section is known, and the check commands are not empty. The release skill runs it in its step 1.

The Orchestra app gets a Routines page later, read only first.

## Conducting: one nested session per unit

This is how Sovereign's **Implementation** session works today, and routines should carry it, not replace it.

### How it works now

`/orchestra:conduct` makes the session it runs in a **conductor**:

- **It starts one session per unit** (a release, ticket, epic or milestone) with the Claude desktop app's
  `start_session`. The app shows each one **indented under the conductor** in the sidebar, because the conductor
  started it. Implementation's are titled `v0.0.2` to `v0.4.0`, by `conduct.title_pattern` (`v{major}.{minor}.{patch}`).
- **How deep sessions go.** `nest.enabled` is on by default, and then there are three levels: the Conductor, a Lead
  per plugin for each release or job (one-off jobs too), and the Lead's Drafters, which only edit files and start
  nothing ([nested-roles-design](../../../docs/nested-roles-design.md)). A release's session is its Lead, which runs the
  unit skill, checks, skills and review gate. With nesting off there is one level: a unit's session starts no sessions
  of its own; subagents are fine. Flows nest by script recursion either way.
- **Every question goes through the conductor.** A unit's session sends its question with `SendMessage`; the
  conductor asks you with the question tool and sends your answer back, quoting you.
- **The conductor checks before it tells you.** A unit's report is a claim, so the conductor checks it with
  `git` and `gh` and sends a failed claim back.
- **Finished sessions stay** under the conductor, as the record of their unit (`conduct.keep_finished`).
- **Standing permissions start off**: merging (`conduct.merge_without_asking`) and starting the next unit
  (`conduct.start_next_without_asking`).
- **Each unit's session gets the brief** in `assets/conduct-brief.md`, with its task filled in. It does all of its
  unit's work, building each item through `orchestra:build`.

What a unit's session actually does (Sovereign's whole release procedure) lives in the project's own skill,
`/sovereign-release-execute-version`. The conductor only knows to start it.

### What a conduct routine adds

The `conduct.*` settings today are one set per project. A routine of kind `conduct` names everything a conductor
needs for one kind of work, so a project can have more than one (releases, and maintenance sweeps), and so the
unit's sessions get the right implementation routine without each skill having to say so.

```toml
name = "sovereign-releases"
kind = "conduct"
unit = "release"
title_pattern = "v{major}.{minor}.{patch}"
unit_skill = "/sovereign-release-execute-version"   # what each unit's session runs first
implementation_routine = "sovereign-item"                     # how its items are built
keep_finished = true
merge_without_asking = false
start_next_without_asking = false
conductor_model = "claude-sonnet-5-6"               # see below
verify = ["git ls-remote origin {branch}", "gh pr view {pr} --json state,mergeable", "gh pr checks {pr}"]
branch_rule = "Name it <prefix>/<kind>/<short-name>."  # optional, 0.12.0: how a session names its branch
persona = "foundry"                                  # optional, 0.21.0: every unit's, unless the unit names its own
```

`/orchestra:conduct --routine sovereign-releases` then:

- **starts each unit's session** under the conductor exactly as now, titled by the pattern;
- **briefs it to run `unit_skill`**, and to build every item with `--routine <implementation_routine>`;
- **checks claims with `verify`** through one script call, `orchestra.py verify --routine <name> --pr <n>`, which
  prints a short verdict. Today the conductor runs those checks itself: 43 `git fetch` calls and many `gh` calls in
  Implementation, each a turn at about 230K tokens of context on Opus;
- **says which model the conductor should run on.** The conductor only starts, relays and checks. Implementation
  ran on Opus 5.5 and cost about $105 of the $508 measured, more than any single release. With
  `conductor_model`, `/orchestra:conduct` says when the session is on a different model and asks once whether to
  go on, as the release skill already does for Sonnet.

- **tells each session how to name its branch (0.12.0).** Orchestra creates no branches; a session's branch is made by
  its host, often as `claude/...`. With `branch_rule` (one line of plain words), each brief gets a rule to name the
  branch it pushes or opens a pull request from by that rule, renaming or creating it before the first push, and the
  conductor's rules say so. Branches already open keep their names. Without the key nothing changes.

- **names a persona (0.21.0).** `persona` is the id of a plugin with a `persona.json`, on the routine or on a
  `[[units]]` table (a unit's own wins; not on `[[standing]]`, build or flow routines). The conductor titles that
  session by the pattern with `<Title>: ` in front (`<Title>` is `persona.json`'s `title`, else the id with a capital
  first letter; a unit's own `title` is kept as written), says it works as `<Title>` and, when no `implementation_routine`
  applies, that it implements with the persona's routines (`<id>:<name>`). Implementation routines are resolved as before.
  `routines load` and `routines check` report a persona that is not installed or is switched off.

What does not change: how deep sessions go (above), every question through the conductor, checks before telling,
finished sessions kept, standing permissions off until you turn them on.

### Units, standing sessions and branches with no checks (0.9.0)

A conductor whose units are not alike (Claude-DLC's projects, each with its own folder and implementation routine) lists them
in the routine, as TOML arrays of tables. Top-level keys come before the first `[[...]]`.

```toml
verify_no_checks = "pass"

[[units]]
name = "Orchestra"              # required, unique among units and standing
folder = "Plugins/orchestra"    # optional
title = "Orchestra"             # optional: the session's title, instead of title_pattern
persona = "foundry"             # optional, 0.21.0: instead of the top-level persona
implementation_routine = "orchestra"     # optional: instead of the top-level implementation_routine

[[standing]]
name = "Thinking Room"          # required: the session's title
covers = "Anything that belongs to no unit."   # required
```

- **A unit's `implementation_routine` wins** over the top-level one, which then applies only to units that name none. The
  conductor's rules say it in one line per unit: its `title` when it has one, and the implementation routine to put in that
  session's `<TASK>`.
- **A standing session is not a unit.** It takes what it `covers`, is started when first needed and is kept.
- `orchestra.py conduct units --routine <name>` prints them; `routines show` prints them readably; `routines check`
  reports a unit whose `implementation_routine` is missing or is not an implementation routine.
- **`verify_no_checks`** is `"fail"` (default) or `"pass"`. With `"pass"`, a `verify` command that exits non-zero and
  prints `no checks reported` (`gh pr checks` on a branch with no CI) counts as passed: `ok (no checks on this branch)`.
  Nothing else about `verify` changes.
- **Routines and skills in a submodule.** An implementation inside a git submodule (`--root MCP/<name>`) searches, after the
  submodule's own `.claude/orchestra/`, the superproject's (found with `git rev-parse --show-superproject-working-tree`,
  repeated upward for nested submodules), then the data folder, then, for a persona routine only, that persona's
  `build-skills/`. The source reads `superproject`. Not a git repository, or no git: no superproject, and nothing
  changes.

## Flow routines: steps one after another (0.20.0)

A third kind of routine, `kind = "flow"` (code: `scripts/orchestra_core/flows.py`). It lists `[[step]]` tables, and a
detached Orchestra process runs them one at a time, in the order written.

```toml
name = "feature"
kind = "flow"
budget_usd = 10                      # optional, a number above zero

[[step]]
id = "spec"
run = "charter:idea-to-spec"         # an implementation or flow routine
input = { idea = "{idea}", files = "docs/specs" }

[[step]]
id = "approve"
ask = "Build the spec in {spec.outputs}?"

[[step]]
id = "build"
needs = ["approve"]
for_each = "spec.outputs"
run = "ticket-build"
input = { job = "{item}", files = "src" }
```

**Keys.** A flow has `name`, `kind`, `description`, `budget_usd`, `owns`, `gate_fix_levels`, `review_required` and
`step`. A flow's `review_required = true` (0.98.0) applies to every implementation step below it, in nested flows too,
as `owns = "enforce"` does; a step whose implementation names no Foundry gate fails. A flow's
`gate_fix_levels` (0.97.0) applies to every implementation step below it, in nested flows too; the levels of the flows
around a step, its routine's and the setting's add up. A step has an `id` (letters, digits, `-`
and `_`, unique) and exactly one of `run`, `agent`, `check`, `ask` or `pack`, and may have `needs` (ids of earlier steps),
`for_each` (`"<earlier id>.outputs"`, which implies that id in `needs`), `input` (string values; `run`, `agent` and
`pack` only), `tier` (`cheap` by default, or `strong`; `agent` only), `on_fail` (`stop` by default, or `continue`),
`unless` (below), `optional` (`run` and `pack` only, below), `check_timeout` (30 to 14400 seconds, 600 by default;
`check` only), `items` (`true` only; `check` only, below) and, on an `ask` step, `options` or `options_from` (below).

**A check step that lists items (0.99.0).** `items = true` on a `check` step makes its outputs a list the step states
itself: the last non-empty line that its commands printed on standard output, which must be a JSON array of non-empty
strings. `[]` means none. The line is read from everything printed, also when the step's `{<id>.result}` is cut. The
items keep their order, exact repeats are dropped, and `for_each` takes them in its usual numeric order. The step fails,
and its note says why, when a command exits non-zero or does not finish, when nothing was printed, or when the last line
is not such an array; a failed step lists nothing, so a `for_each` over it is skipped (or never started) and the flow
fails. These items are also among the flow's outputs, as any step's outputs are. A `for_each` over a step that never
lists outputs (an `ask` step, or a `check` step without `items`) is refused.

This asks a question only when it is needed. The script prints what needs approval, a `for_each` step runs a flow with
one `ask` for each item, and with `[]` the flow goes straight on:

```toml
[[step]]
id = "decide"
check = ["python3 scripts/needs-approval.py"]   # prints ["schema/users.sql"], or []
items = true

[[step]]
id = "gate"
for_each = "decide.outputs"
run = "approve-change"                          # a flow of one step: ask = "Approve the change to {path}?"
input = { path = "{item}" }

[[step]]
id = "ship"
needs = ["gate"]
check = ["scripts/ship.sh"]
```

**A job pack as a step (0.92.0).** `pack = "<persona>:<job>"` runs a persona's job pack on the engine, as a persona's
review gate does. Only a persona that is installed and in `personas.enabled` may be named. `input` is written as the
pack's JSON input, with `root` set to the flow's project when not given. The run's cap is the lower of what the job would
get anyway (the pack's `max_usd` and your limits) and what the flow has left, and its sessions are charged to the step,
whatever the outcome. A run that ends `pass` passes the step; a run the budget stopped ends the flow `stopped` with a
`budget:` note; anything else fails the step. The pack's result is kept with the step, and the paths in
`result["outputs"]` that are relative to the project and name an existing file inside it become the step's outputs.
`flow-stop` also stops a pack run that is going.

**A step that does not run (0.92.0).** `unless = "<input name>"` leaves the step out when that flow input is `1`, `true`,
`yes` or `on`, in any case of the letters. `optional = true` leaves a `run` or `pack` step out when what it runs cannot
be loaded (the persona is not installed or not enabled, there is no such routine or job, and no `else_run` loads), where
without it the flow is refused. A routine that is there but broken is still refused. Such a step is `not run`, with the
reason in its note: it costs nothing and counts no step. A step that `needs` one is `not run` too and says which. It is
never `pass`. The flow can still pass, and then the flow's own note and the report list the steps that did not run and
why. A resume looks at them again.

**What a step does.** `run` of an implementation routine is a normal one-turn implementation, in the flow's process: `input.job` is the job
file, `input.files` the files (comma-separated), and any other input key is written into a job file in the run's folder
as a `## <key>` section. Its outputs are the files the implementation changed. `run` of a flow runs that flow's steps as
children of the step, with the step's `input` as the child's inputs. `agent` is one headless agent that follows the
named implementation skill (its Rules and Inventory sections, then the input as `## <key>` sections), on the implementation pack's draft
agent for `cheap` and its strong draft agent for `strong`; a failed attempt is tried once more, and its outputs are the
files `git status` shows as changed by it. `check` runs each command in the repository and stops at the first that
fails; it has outputs only with `items = true`. `ask` pauses the run.

**A step that falls back (0.76.0).** `else_run = "<persona>:<routine>"` goes with `run`: when `run` cannot be loaded (its
persona is not installed or not in `personas.enabled`, or it has no such routine) the step runs `else_run`. The choice is
made when the flow is checked and again when it runs, so a persona switched on or off between the two is read at run time.
It is separate from aliases, whose rule (a routine that still exists wins) is unchanged. From 0.92.0 the step's note
says that `else_run` ran, and why.

**Choices in `ask` (0.75.0).** Before 0.75.0 an `ask` took any text as its answer, and only `no` was special. An `ask` step may now
have `options = ["A", "B", "stop"]`: two or more different, non-empty strings. `flow-wait` prints them, and
`flow-resume --answer` takes one of them (matched without regard to case or spaces and stored as the option's own text).
An answer that is not an option is refused with an error and the run keeps waiting, unchanged. `stop` always ends the run,
listed or not (the step is `skipped` with the note `declined`, the flow `stopped`; it cannot be resumed). With options, `no` is
just a word that must be an option. A later step reads the choice as `{<id>.answer}`. If that step's answer is missing or is
not one of the options (a state file that was damaged), the step fails: a missing or unreadable answer is never a choice or an
approval. An `ask` with no `options` works as before: any answer, `no` ends it.

**Options a step printed (0.93.0).** `options_from = "<id>"` goes on an `ask` step in place of `options`, never with it.
`<id>` is an earlier `check` step without `for_each`, which this implies in `needs`. The options are the lines of that
step's standard output, stripped, with empty ones left out and lines that differ only in case counted once. Fewer than two,
more than 10, or a line over 40 characters fails the `ask` step, saying which. They are then kept and used as fixed
`options` are. The lines are content: nothing runs them.

**Placeholders.** In `input` values, `ask` text and `check` commands: `{name}` is an input of the flow (`--input
name=value`), `{item}` the current item of `for_each`, `{<id>.outputs}` a step's outputs joined with spaces (with
commas in `input.files`), `{<id>.answer}` an `ask` step's answer and `{<id>.result}` (0.92.0) a finished check step's
whole standard output (at most 20000 characters; a longer one is cut and says so) or a finished pack step's result as
JSON text. What a placeholder puts in is content: it is not read again for placeholders. An unknown placeholder fails the step; a brace
that is none of these is left as it is. In a `check` command no value is written into the command: each goes into an
environment variable that the command refers to (each output separately), so a file name or an idea can never run a
command, whatever quotes stand around the placeholder (inside single quotes it is not expanded). A `{word}` meant for
the shell or for `awk` is read as a placeholder; write `{ word }` there.

**Checked before anything runs.** `flows.graph` loads the flow and every routine it reaches through `run` and refuses a
routine that does not exist or whose persona is off, a `run` of a conduct routine, an `agent` step naming an implementation skill
that does not exist, a cycle (`a -> b -> a`) and flows nested deeper than `flows.max_depth`. Only flows count for
depth; an implementation routine adds none. `routines check` reports the same. `flow-start` also refuses a `{name}` the flow
uses when no `--input` gives it.

**Limits.** `flows.max_steps` (50) counts every run, agent, check and pack step at any depth; one more ends the run
`stopped`. The budget is the flow's `budget_usd`, else `flows.budget_usd` (15). A child flow's budget is the smaller of
its own and what its parent has left, so a child never raises a parent's limit. Before the next step starts, if any
enclosing flow has spent its budget or more, the run ends `stopped` with the note `budget`. **Each headless stage
starts with at most what is left** (`--max-budget-usd`, the least any enclosing flow has left), which Claude Code checks
between turns against its own estimate, so a call can end slightly over its limit and the run can end slightly over its
cap. A stage stopped there is not tried again, and the flow ends `stopped` with a `budget:` note. Stages run inside the
calling session (`playbook.one_turn` off, or no `claude` on PATH) cannot be cut off: there the cap is checked only
between stages. A failed attempt's cost counts. After each step its sessions
are priced with the ledger (`runner.price_sessions`, shared with builds and pack runs): a model with no price counts at
an estimate (the dearest model's rates), and a session that cannot be read ends the run `stopped` with the "could not be
read" note, never a raw ledger error, because an unknown cost is never counted as free. A build step is capped at the
lower of what it would get as a build (pack and user limits) and what the flow has left; its persona gates get the
build's remaining budget as their pack's cap.
One flow runs at a time per repository.

**Pausing.** An `ask` step pauses the whole tree: the run is `paused`, its question is in the state and the process
ends. `flow-resume --answer` carries on. An answer of `no` marks the step `skipped` with the note `declined` and ends
the flow `stopped`; it cannot be resumed. (With `options`, the end is `stop` instead of `no`.) Only `ask` steps pause: an implementation or agent step cannot ask. A `fail` or
`stopped` run can be resumed too: steps that passed are not run again, a step left `running` is run again from its
start, and a stop for steps or budget stays stopped until the setting or the routine's budget allows more.

**The cost tree and report.** `<data>/flows/<run_id>/` holds `state.json` (the tree: each node's path such as
`build[2]/approve`, kind, status, outputs, answer, own cost, note, sessions and, for an implementation, its playbook run),
`runner.json`, `runner.err`, `report.md` and a job file for each step that needs one. A node's own cost is what its own
sessions cost; the report shows it with the cost of everything below. The app lists a flow run with its report, and
every build a flow ran carries the flow's run id as `parent`.

**Not done.** Steps in parallel; questions from headless steps (an implementation or agent step cannot ask); gates for other
personas (an implementation a flow runs uses the gate its routine names, started for the session that called the flow).

## Measuring

Every run records its routine and skills in the ledger. `/orchestra:tune` then compares cost and outcome by
routine, and can propose a change to one routine's settings (`max_rounds`, `inventory`, `check_timeout`) from its
own runs, not from every build at once.

## What this does not do

- **No review skills.** What to look for after a change is counsel-review's, through the review gate.
- **No store** for now. Files in the project and the data folder are enough until there is something to share; what
  a persona plugin ships is a third place, and it travels with the plugin.
- **No model choosing skills.** `when` globs decide, for nothing.
- **No new settings layer beyond the routine.** The precedence above is the whole of it.

## Sovereign, before and after

| | Today | With a routine |
|---|---|---|
| Rules file | ~3,000 characters written by the model per item | none: `--routine sovereign-item --job <ticket> --files <list>` |
| Ticket headings | moved one level down by hand | read raw |
| Release skill step 3 | a page of what each section holds | one line, and `routine check` in step 1 |
| A new invariant | edit the release skill, hope each rules file carries it | edit one skill file in the repository |
| The conductor | `conduct.*` settings, checks run one command per turn on Opus | `--routine sovereign-releases`: the same nested sessions, `verify` in one call, on Sonnet |

## Work, in order

1. Skill and routine files: parsing, the `when` match, merging into the rules, and the precedence order, with tests.
2. `/foundry:implement --routine --job --files`; the start output and report name the routine and skills.
3. `/orchestra:routines` and `routine check`.
4. Sovereign: write `sovereign-item` and its skills from the engine guide, change the release skill's steps 1 and 3,
   then measure one release against v0.4.0.
5. Conduct routines: `kind = "conduct"`, `/orchestra:conduct --routine`, `orchestra.py verify`, and the
   conductor model check. The `conduct.*` settings stay as the defaults for a conductor started without a routine.
6. The ledger and `/orchestra:tune` by routine.

## Decided when building (0.7.0)

- **The check is the routine's alone.** A skill with a `## Check` is refused; a rules file's `## Check` replaces
  the routine's.
- **The caller always gives the files** (`--files`, the routine's `files`, a rules file's `## Files`, and each used
  skill's `## Files`). An implementation with none is refused.
- **The Orchestra routine names its review gate.** counsel-review knows nothing of Orchestra.
- **`when` is matched against the area before the skills' own files join it**, so a skill's `## Files` cannot make
  another skill apply.
- **Not built yet:** `/orchestra:tune` lists each routine's runs, passes, fix rounds and cost, but proposes no change
  to a routine's settings; and the Orchestra app has no Routines page.
