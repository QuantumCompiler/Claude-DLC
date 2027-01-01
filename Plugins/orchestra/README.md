# Orchestra

Orchestra is a Claude Code plugin that lowers the API bill for long coding work. It moves reading and drafting onto cheaper Claude models, keeps bulky content out of the main conversation, and measures the result in dollars.

Status: version 0.12.6. The ledger works; the saving parts are not built yet.

**Building and porting are [Foundry](../foundry/README.md)'s.** From 0.14.0 Orchestra is the engine: the stage machine,
checks, gates, conducting and the ledger. The agents each stage starts and the text they are told are Foundry's
(`packs/implement.json`, `packs/port.json`), so `/foundry:run` needs both plugins.

## Install locally

Orchestra needs **Python 3.11 or later** as the `python3` on your PATH (macOS's own `/usr/bin/python3` is 3.9). On an older one its gates and other hooks are off: each session says so once, and no tool call is blocked or changed. The exception is the [Drafter gate](#drafter-sessions), which runs on 3.9. `/orchestra:info status` shows which Python is in use.

This folder is both the plugin and a one-plugin marketplace named `orchestra-local`. From this folder:

```bash
claude plugin marketplace add ./ --scope local
```

```bash
claude plugin install orchestra@orchestra-local --scope local
```

`--scope local` keeps it to this folder. Use `--scope user` to have it in every project. It loads in place, so edits take effect in the next session or after `/reload-plugins`.

For one session without installing:

```bash
claude --plugin-dir /path/to/Orchestra
```

## Commands

| Command | What it does |
| --- | --- |
The menu shows three commands. Each is a short router: with arguments it does what they name, with none it asks (`info` prints the addresses at once).

| Command | What it does |
| --- | --- |
| `/orchestra:conduct` | Orchestra's main job. With no arguments it asks: implement one change here, run this as one session per unit, or port or measure a job |
| `/foundry:run implement --rules <file> \| --routine <name> --job <file> --files a,b [...]` | The staged playbook for one change in place in a git repository (a GitHub issue across several files and docs): inventory (the approved Haiku), brief, draft (the approved Sonnet), check, review (this session's model), fix, report. It hands to the hidden skill `orchestra:build`, which a model or another skill may also start with the Skill tool (args `--rules <file> ...`). See [Build: a change in place](#build-a-change-in-place) |
| `/foundry:run port <source> <target> --rules <file>` | The same playbook over a source and a target. The rules file says what the job is (a port, writing tests, ...); see `bench/port-regex-partial/rules.md` and `bench/tests-gguf-utility/rules.md`. Hands to the hidden skill `orchestra:port` |
| `/orchestra:conduct record <task> <pass\|fail>` | Save this session as a measured run of a task, with its check result |
| `/orchestra:conduct compare <task>` | The on and off runs of a task side by side, with the difference in dollars and percent |
| `/orchestra:conduct [--routine <name>]` | Makes this session a conductor: one nested session per unit of work, relayed and checked from here. A model starts it only when you or the project ask for that. See [Conduct: one session per unit](#conduct-one-session-per-unit) |
| `/orchestra:create` | Makes or changes anything Orchestra holds. With no arguments it asks what: an implementation routine, conduct routine, implementation skill or rules file; a setting; thresholds; the app's look |
| `/orchestra:create settings` | A settings page (in the browser pane) with every setting, grouped, to change and save for all projects or this project; see [Settings](#settings) |
| `/orchestra:create tune [--apply \| --undo]` | Proposes threshold changes from the measured records, each with its evidence; `--apply` asks you to confirm, then writes them; `--undo` puts the previous file back |
| `/orchestra:create look <change>` | Changes the app's look by writing `<data folder>/ui/custom.css`; "reset the look" deletes it. See [The app](#the-app) |
| `/orchestra:create list \| show <name> \| check` | The implementation routines, conduct routines and implementation skills this project can use; `show` expands one, `check` checks them all. See [Routines and implementation skills](#routines-and-implementation-skills) |
| `/orchestra:info` | The app's address for this computer, and for your phone with its code, printed in the conversation |
| `/orchestra:info open` | The Orchestra app: playbook runs, costs, measurements, activity and settings, in the browser pane; also the **◆ Orchestra** button above the prompt. See [The app](#the-app) |
| `/orchestra:info cost` | This session's cost so far, by model, by agent and by token kind |
| `/orchestra:info status` | Version, whether Orchestra is on or off, the data folder, the thresholds in force, files marked "read directly" |
| `/orchestra:info why` | Explains this session's latest read-gate, output-filter and Digest decisions |
| `/orchestra:info routines [show <name> \| check]` | The same list, show and check of routines and implementation skills, with the routines of the personas switched on (`<id>:<routine>`) |

Skills hidden from the menu (`user-invocable: false`) and open to the model: `build`, `port`, `routines` and `run`.

### Old names

The old commands still work for two releases, through the mod (`src/oldnames.ts`), which says the new name each time. Without the mod a hidden name answers "can only be invoked by Claude" and a removed one is unknown. The table goes in 0.13.0.

| Old | New |
| --- | --- |
| `/orchestra:build …` | `/foundry:implement …` |
| `/orchestra:port …` | `/foundry:run port …` |
| `/orchestra:record …`, `/orchestra:compare …` | `/orchestra:conduct record …`, `/orchestra:conduct compare …` |
| `/orchestra:tune …` | `/orchestra:create tune …` |
| `/orchestra:settings` | `/orchestra:create settings` |
| `/orchestra:open` | `/orchestra:info open` |
| `/orchestra:cost`, `/orchestra:status`, `/orchestra:why` | `/orchestra:info cost`, `/orchestra:info status`, `/orchestra:info why` |
| `/orchestra:routines …` | `/orchestra:info routines …` |
| `/orchestra:conduct`, `/orchestra:info` | unchanged |

### Implement: a change in place

`/foundry:run implement` runs inventory (Haiku), brief, draft (Sonnet, `foundry:implement`), check, review (the session's model, `foundry:implement-review`), fix (Sonnet; after two failed checks in a row, one step-up to the session's model), report. The session that starts it only relays Orchestra's next steps; the agents do the work. The draft agents can Read, Edit, Write, Grep and Glob, but not run commands: the check runs the implementation and tests, and its failures come back to the fix stage.

Arguments:

| Argument | Meaning |
| --- | --- |
| `--routine <name>` | Implement by a routine: its skills, check and settings. See [Routines and implementation skills](#routines-and-implementation-skills) |
| `--job <file>` | With a routine: the job, read as it is (a ticket, an issue saved to a file); its `## ` headings stay |
| `--files a,b` | With a routine: the area, comma-separated, as in `## Files` |
| `--counsel <routine>` | Foundry's routine reviews the change instead of Orchestra's reviewer (one-turn implementations) |
| `--rules <file>` | Required without a routine. With one, its sections are added to the routine's, and its `## Check` replaces the routine's. The rules file, absolute or relative to the repository root (or the current folder). Keep it outside the repository, or it is simply never counted as a change |
| `--root <dir>` | The repository, or any folder in it. Default: the git repository of the current folder (a worktree is its own repository) |
| `--max-rounds <n>` | Fix rounds after the first draft, 1 to 6, the step-up included. Default: `playbook.max_fix_rounds` (2) |
| `--max-usd <dollars>` | A hard budget for this run's stages. No stage starts once the run has spent that much, and each headless stage starts with at most what is left: the run ends with the outcome `budget` and its report (it can end slightly over; see Run limits). Default: `playbook.max_usd` (0, no limit). A run whose cost is unknown (a stage session with no readable record, or prices that cannot be read) is stopped too, as `stopped (budget)`: an unknown cost is never counted as nothing |
| `--confirm-step-up` | Pause before the step-up to the session's model and ask. Default: `playbook.confirm_step_up` (off) |
| `--owns enforce` | With a persona's routine: the run fails when it changes a file outside the persona's `owns` and the files you named, whatever `personas.owns_mode` says |
| `--fix-levels <level,level>` | With a review gate: also send Foundry findings at these levels (`critical`, `medium`, `low`) back to a fix round, on top of `playbook.counsel_fix_levels`. It only adds levels |
| `--require-review` | The run fails, and says why, when Foundry's review does not happen: Foundry is not found, the run is not one-turn, or the last change was not reviewed. It needs a Foundry gate (`--counsel`, or a `## Review gate` or `review_gate` line); without one the run is not started |
| `--check-timeout <seconds>` | Each check command is stopped after this long and counts as failed. Default: `playbook.check_timeout_s` (1800) |
| `--ticket <number or file>` | The ticket QA tests. Required when the review gate lists `foundry qa`, refused when it does not |

**Run limits.** `playbook.max_usd` (or `--max-usd`) is the dollar budget: before each stage the runner prices the run's headless stages so far, and a stage that would start at or after the budget is not started; the run ends cleanly, the report says `Why: budget: ...` and shows the spend. Each headless stage starts with at most what is left (`--max-budget-usd`), which Claude Code checks between turns against its own estimate, so a call can end slightly over its limit and the run can end slightly over its cap. A stage stopped at it is not tried again, and a failed attempt's cost counts. Stages run inside the calling session (`playbook.one_turn` off, or no `claude` on PATH) cannot be cut off: there the cap is checked only between stages. `playbook.confirm_step_up` (or `--confirm-step-up`) makes the run pause before the step-up: `implement-wait` prints `PAUSED` and the question, the caller asks the user (a conductor asks the person it works for), then runs `implement-confirm --session <id> --yes` (the run goes on) or `--no` (it ends before the step-up). `--max-rounds` is the per-run fix-round limit; `drive()` also takes `max_usd`, `max_fix_rounds` and `confirm_step_up`. A project file can tighten `playbook.max_usd` and `playbook.confirm_step_up`, but loosening them waits for your yes, as for a gate. `playbook.limits(state)` returns every limit and its use (budget, spend, fix rounds left, step-up and pause) for gates and status views to read.

**A pack's default never raises your limit (0.78.1).** The cap of a build, port or job pack run is:

1. `--max-usd`, when you give one. It wins over everything, higher or lower, which is how one run is raised. `0` removes the pack's and `playbook.max_usd` limits.
2. Otherwise the **lower** of the pack's `max_usd` and your limit. Your limit is `playbook.max_usd`, else `gates.budget.cap_usd` (modes ask and enforce). The gate's cap counts only when `playbook.max_usd` is 0: it is not a second limit beside it.
3. With `--max-usd 0`, `gates.budget.cap_usd` still applies.

A flow also has its own `budget_usd`: no step starts once it is spent, and a headless stage of a step starts with at most what the flow has left (for an implementation step, the lower of that and the cap above).

**Job pack runs have a cap too (0.77.0).** `pack-start --max-usd <dollars>` caps a job pack run; without it, the lower of the pack file's `max_usd` and your limit caps it (see the order below); with none of them the run behaves as before. The engine prices the finished agent attempts before each attempt starts and after each one ends: at or above the cap, or with a cost it cannot read, no agent starts and the run ends `stopped` with a note starting `budget:` (the result object says `result: "stopped (budget)"`). Each agent gets `--max-budget-usd` (what is left, divided by the agents of its step that run at once). **A run can still overshoot** by what the agents already running spend: they are not cut off, and `--max-budget-usd` is a client-side estimate that has not been tested on a paid run. The result object adds `cost_usd`, `cost_estimated_usd` (the part priced as an estimate), `cost_unknown` (session ids with no readable transcript) and `cost_note`; a model with no entry in `config/rates.json` is priced at the dearest model's rates and marked as an estimate. A build's persona gate gets the build's remaining budget as its cap, and its cost counts in the build's total.

**Prompt cache.** `playbook.cache_5m` (off by default) gives each headless stage (the runner's `claude -p` stages and job pack agents) `CLAUDE_CODE_PROMPT_CACHE_TTL=5m` and `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL=5m`, so it writes a 5-minute cache instead of the 1-hour one a subscription gets. Every `claude -p` Orchestra and Foundry start also passes `--strict-mcp-config`. Digest's reader is an Agent-tool subagent, so the calling session's own cache settings cover it. `bench/port-regex-partial/run.sh cache-ab` measures the setting.

Stage agents in the background. Orchestra asks for each stage agent in the foreground. Some hosts run every agent in the background anyway: the Claude desktop app is one. When that happens, the Agent call returns at once, and Orchestra's `SubagentStop` hook takes the agent's final message when it stops and moves the run on. The dispatcher waits for the completion notice, then runs `orchestra.py playbook-next --session <id>`, which prints the next step. Until the agent stops, a second call to it is refused. If the host takes the agent's report through a hand-back tool call instead of its final message, Orchestra reads the report from the agent's transcript. If the completion notice says the agent was stopped or killed, `playbook-next --stopped` gives the stage back and asks for the agent again.

The rules file is Markdown: `# Title`, then these sections.

| Section | Required | Holds |
| --- | --- | --- |
| `## Job` | yes | What to do: for an issue, its title and body |
| `## Files` | yes | The files or area, one per line: a path, a folder (its tracked and new files), or a glob, relative to the repository root. ``- `path`: note`` is fine. A path that does not exist yet is a file to create. At least one must exist; at most 80 files in all |
| `## Rules` | no | Invariants the change must keep (`## Draft` is the same section) |
| `## Inventory` | no | What the inventory should list, if not the default (the types, functions and tests the job touches, and the passages in docs) |
| `## Review` | no | The reviewer's checklist |
| `## Check` | yes | Shell commands, one per line (optionally in a code block), run one after another at the repository root; the first failure stops them |
| `## Open questions` | no | Points the drafter and reviewer must settle |

What changed is read from git: the files that differ from `HEAD`, leaving out any that already differed when the run started and were not changed again. The reviewer gets the diff. A check may take longer than the Bash tool's 10-minute limit: it runs in a detached process, and the check command waits up to `playbook.check_wait_s` (480 s), then says the check is still running and asks for the same command again.

The run ends with `orchestra.py playbook-report`, whose output is the final report, also saved as `report.md` in the run's folder under the data folder:

```
Orchestra implementation report: <title>
RESULT: pass | pass (last fix not reviewed) | fail | stopped (budget) | stopped (QA could not check)
Why: <how the run ended>
Rounds: <n> of <max> fix rounds; reviews: <verdicts>
Files changed (<n>):
- <path>
Check: passed | FAILED, exit code <n> (run <n>; earlier: ...)
Check summary:
<exit code, result lines, failing tests, error lines and the last lines, copied from the log; the log's path>
Cost of this run: $<total> (inventory $..., draft $..., check $..., review $..., fix $...)
Report saved: <path>
```

`RESULT: pass` means the run finished, its last check passed, and no reviewer issue was left without a fix round. `RESULT: stopped (budget)` means the budget stop ended the run, before its next stage or during one, so the work was not fully reviewed; it is reported so whatever the check says, and the Why and Check lines keep the details. Nothing is committed: that is the caller's decision.

**QA as a build step.** A last line `foundry qa` in the review gate (a routine's `review_gate` or a rules file's `## Review gate`) has Foundry's QA test a ticket in the app once the check, the review and any persona gates have passed. The run needs `--ticket <number or file>` and does not start without it; only one-turn implementations run QA, and any other ends as not passed. QA builds a throwaway commit of the working tree (no ref, branch or index of yours changes). A failed criterion, or a proven Critical or Medium finding, goes to a fix round, back through the check and every review, and QA runs again. Anything else that is not a pass, including a question QA would ask you first, ends the run as `stopped (QA could not check)`. It never answers for you, and it does not run when the branch has someone else's commits. It spends at most what is left of the run's budget and `max_usd` of `.claude/foundry/qa.toml` (else $5). Under nested sessions the Lead runs it (`nest draft --routine <name>`, then `nest qa`).

**Saved tests first.** With `in_build = true` under `[tests]` in the project's `.claude/foundry/qa.toml` (off unless it is
exactly `true`), the QA step first runs the project's saved tests (`qa tests run all`) on the same commit. They call no
model and cost nothing. A failed one goes to a fix round like any QA failure, and QA itself is not started. One that
could not be checked, or a question, ends the run as `stopped (QA could not check)`. A project with no saved tests goes
on to QA, and the report says so.

### Routines and implementation skills

An implementation routine says once how a project's changes are implemented, so each implementation names only its job and its files:

```
/foundry:run implement --routine item --job docs/tickets/42.md --files Sources/Sampler.swift,README.md
```

An **implementation skill** is a Markdown file holding one thing the drafter must keep. Its `when` globs (optional) say which
files make it apply; plain code decides, so it costs nothing. Its sections are added to the implementation's:

```markdown
---
name: layer-law
applies: Any engine change
when: ["lib/src/engine/**"]
---
## Rules
- Layers depend only downward.
## Files
- lib/src/engine/architecture/modules.json
## Inventory
- Each changed module's layer and dependencies.
## Review
- No import points upward.
```

An **implementation routine** is a TOML file:

| Key | Means |
| --- | --- |
| `skills` | Its implementation skills, by name |
| `check` | Required. The check commands |
| `check_timeout`, `max_rounds` | Like `--check-timeout` and `--max-rounds` |
| `review_gate` | `"foundry <routine>"` (`"counsel-review <routine>"` still works): Foundry reviews the change, its `review` job run on Orchestra's engine. More lines (or `;`) add a persona's gate after it, such as `atelier ui-review`: the persona must list the routine under `gates` in its `persona.json` and have a job pack of that name. Critical and medium findings go back to a fix round, low ones only warn; a gate that cannot run or returns no findings is never a pass. A last line `foundry qa` adds QA (above). One-turn builds only |
| `gate_fix_levels` | Levels of Foundry findings that also go back to a fix round, such as `["medium"]`. Like `--fix-levels`, it adds to `playbook.counsel_fix_levels` and never removes a level; the setting, this key and the flag add up |
| `review_required` | `true` only: like `--require-review`, every run of the routine fails when Foundry's review does not happen |
| `notes` | A paragraph put before the job |
| `files` | Paths every implementation of it includes |
| `inventory` | `"run"` (default) or `"skip"` for small implementations |
| `review` | `"run"` (default) or `"skip"`: no review stage, for version bumps, syncs and doc-only edits |
| `job_drop_sections` | Headings of a job file to leave out, with what is under them, such as `["Comments"]` |

A project's own go in `.claude/orchestra/routines/*.toml` and `.claude/orchestra/skills/*.md`, committed with it;
yours for every project in the data folder's `routines/` and `skills/`. An implementation inside a git submodule
(`--root MCP/<name>`) also finds those folders in its superproject (and that one's, for nested submodules): source
`superproject` in `routines list`, `show` and the report. A project's file wins over its superproject's, and that
over yours, of the same name. A persona (a plugin with a `persona.json`) ships its own routines in its `routines/`
folder and their implementation skills in `implementation-skills/` (`build-skills/` is still read); they are named `<id>:<routine>` (such as `charter:ticket`) and run
only for the personas listed in the setting `personas.enabled` (default `foundry` and `charter`; job packs and stage
packs are not affected). A persona routine's implementation skills are found in the order project, superproject, yours, then
the persona's; a project's or your own routine does not see a persona's skills, and no file of a project or yours
can take a name with `:`. For each value, the implementation's arguments win, then a rules file, then the routine, then the settings. The start
output and the report name the routine, the skills used and the skills their `when` left out, and `/orchestra:create tune`
lists each routine's runs, passes, fix rounds and cost. The design is [docs/routines-design.md](docs/routines-design.md).

**Optional personas.** A persona's `persona.json` may list plugin ids in `optional_personas`, such as
`"optional_personas": ["charter"]`. While a listed plugin is off or not installed, `routines check` does not report
what that persona's aliases, flows and conduct routines need from it. Only the report changes: running the alias or
the flow still fails and says what to turn on, and checking an old name by name still reports it. A routine's review
gate is never optional. A value that is not a list is ignored.

A **flow routine** (`kind = "flow"`) lists `[[step]]` tables that a detached process runs one after another: an implementation
or flow routine (`run`), one headless agent following an implementation skill (`agent`, `tier` cheap or strong), a shell command
(`check`), a question for you (`ask`) or a persona's job pack (`pack = "<persona>:<job>"`). A step can `need` earlier steps, repeat over an earlier step's outputs, such as the files it made
(`for_each = "<step>.outputs"`; a `check` step has outputs only with `items = true`, when the last line it prints is a JSON
array of strings, so a flow can ask you something only when a script lists a reason; the step fails when that line cannot
be read) and carry on after a failure (`on_fail = "continue"`); `{name}`, `{item}`,
`{<step>.outputs}`, `{<step>.answer}` and `{<step>.result}` (what a check printed, or a pack's result) fill its `input`, `ask` and `check` (passed as environment variables there).
`unless = "<input>"` leaves a step out when that input is yes, and `optional = true` leaves a `run` or `pack` step out when
its persona or routine is not there; such a step is `not run`, never `pass`. A flow's `gate_fix_levels` adds its
levels to the review gate of every implementation step below it, nested flows included, and a flow's
`review_required = true` requires Foundry's review of each of those steps (a step with no Foundry gate fails). The flow and every
routine it reaches are checked before anything runs (`routines check`), except that a persona's flow may run a bare routine name that
no file gives: the project writes that one itself, and starting the flow refuses it until it does. Run one with `/orchestra:conduct flow <routine>
[key=value ...]` (`flow-start`, `flow-wait`, `flow-resume`, `flow-stop`, `flow-report` in `scripts/orchestra.py`); the
report shows what each step cost. A flow stops at its `budget_usd`: no step starts once it is spent, and each headless
stage starts with at most what is left (`--max-budget-usd`), which Claude Code checks between turns against its own
estimate, so a call can end slightly over its limit and the run can end slightly over its cap. Three settings, in
`/orchestra:create settings`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `flows.max_depth` | `3` | How deep flows may call flows (the flow you start is 1; an implementation adds none) |
| `flows.max_steps` | `50` | The most run, agent and check steps in one run, at any depth |
| `flows.budget_usd` | `15` | Dollars a flow may spend when its routine has no `budget_usd` |

### The hub: every plugin's app in one place

`/orchestra:info open` opens Orchestra's app. Each installed plugin that declares an `app` in its `persona.json` has
its own group in the navigation, and its page is shown in place; a **Project** picker and a **Projects** page work
across them. The plugin's own server keeps its token: the browser holds only Orchestra's. On the phone, Atelier,
Charter, Compass and Foundry are shown too, read only ([On your phone](#on-your-phone)). How a plugin declares itself
is in [hub-design](../../docs/hub-design.md).

The app's local server, left running across an install, restarts itself on the new version when its page is next
loaded, at the same address.

A plugin with no app of its own still gets a page: its `persona.json` declares only a title and an icon,
`"app": {"title": "Atelier", "icon": "sparkle"}`, and Orchestra draws it. The page says whether the plugin is on (and
the command that turns it on), whether Orchestra runs its routines (`personas.enabled`), and lists its commands, its
routines and its recent runs, for the picked project. It is listed once the plugin is installed, on or off.

Charter's page lists each project's atlas as a card. When Charter has built the atlas in the project (the `out` folder of
`.claude/charter/atlas.json`), the card opens that local copy inside the hub, read only and with no claude.ai sign-in;
a small "Open the artifact" link stays for sharing. The atlas's "← Library" link goes back to Charter's page in the hub, not to claude.ai, and the page says when the local copy is behind the published atlas. Without a local build the card opens the artifact.

### Conduct: one session per unit

`/orchestra:conduct` (or asking for a conductor session) makes a long-lived session run a project as a series of nested sessions. It needs the Claude desktop app's session tools. Nesting is on by default ([Leads and Drafters](#leads-and-drafters)): each piece of work then goes to a Lead, which drafts with agents of its own, and what follows about one session per unit and its brief describes nesting off.

- The **conductor** starts the sessions, passes their questions and reports to you and your answers back, and checks their claims (commits, pull requests, CI) with read-only git and `gh` commands before telling you.
- **One nested session per unit**, directly under the conductor, one at a time unless you ask otherwise. It does all of the unit's work, including fixes in other repositories, using `orchestra:build` (the hidden skill) for each item. It starts no sessions of its own; subagents are fine. (This is with nesting off; with it on, see [Leads and Drafters](#leads-and-drafters).)
- **Every question comes from the conductor**, through the question tool. This is how Orchestra works by default, and no setting changes it. Sessions never ask you directly: they send their question, its options and a recommendation to the conductor, which asks you and sends your words back.
- **Standing permissions are off by default.** While one is off, the conductor asks you each time.
- **Finished sessions stay** listed under the conductor as the record of their unit, and the conductor starts the next one.

Each nested session gets its rules in a short brief, [assets/conduct-brief.md](assets/conduct-brief.md). Six settings, in `/orchestra:create settings` (group **Conductor**) or the files under [Settings](#settings); set them for one project in `<conductor's project>/.claude/orchestra.json`. A standing permission (`conduct.merge_without_asking`, `conduct.start_next_without_asking`) that the project's file turns on is in force only after your yes: accept it on the app's Gates page on your Mac, or add `<project folder>:<setting>` to `gates.accepted_project_overrides` in your own settings file. A project's conduct routine gives no standing permission; your own routines and settings do.

| Setting | Default | Meaning |
| --- | --- | --- |
| `conduct.unit` | `release` | What one nested session covers: a release, ticket, epic, milestone, ... |
| `conduct.title_pattern` | `v{major}.{minor}.{patch}` | Each nested session's title. `{placeholders}` are filled from the unit, the rest is kept, for example `{key}` or `Epic: {name}` |
| `conduct.keep_finished` | `true` | Finished sessions are never archived or deleted. `false`: the conductor may archive one once its report is checked |
| `conduct.conductor_does_no_work` | `true` | The conductor only starts, relays and checks. `false`: it may do small work itself |
| `conduct.merge_without_asking` | `false` | A session may merge its unit's pull request once checks pass |
| `conduct.start_next_without_asking` | `false` | The conductor starts the next unit without asking |

**One pull request per release** is the default for a conducted project: one pull request (merge request on GitLab) per release version, not one per ticket. The branch is named for the version, each ticket is one commit, a draft is opened at the start, the merge is a merge commit that is asked unless `conduct.merge_without_asking` is on for the project, and an annotated tag, the host's release and the atlas follow. The steps are in [references/release.md](skills/conduct/references/release.md); a release skill of the project wins where it says something else. Neither GitHub nor GitLab (or no `gh`/`glab`): it says so and stops. No setting here changes a gate or a permission.

| Setting | Default | Meaning |
| --- | --- | --- |
| `conduct.pr_per` | `release` | `release`: one request per release. `job`: one per job |
| `conduct.pr_base` | `auto` | The base branch; `auto` is the remote's default branch |
| `conduct.pr_footer` | `none` | A line at the end of the request's text |
| `conduct.commit_trailers` | none | Trailer lines added to each commit |
| `conduct.atlas_commit_to_base` | `false` | Commit the rebuilt atlas straight to the base branch |
| `conduct.release_artifact` | `none` | A file to attach to the host's release |

To keep one pull request per job in a project: Settings, group **Conductor**, **One pull request per** = Job, saved to this project; or `orchestra.py --project <folder> settings --scope project --set conduct.pr_per=job`.

`orchestra.py release settings | title | body | check | tag` does the parts that should read the same every time: the settings in force, the title (`v1.2.3 - Title Case Words`), the body's skeleton, the commit subject check (`v1.2.3 : Title Case Words`) and the annotated tag. None of them pushes, merges, opens a request or makes a release.

**A conduct routine** (`kind = "conduct"`) holds the same six values as `unit`, `title_pattern`, `keep_finished`,
`conductor_does_no_work`, `merge_without_asking` and `start_next_without_asking`, and adds (a routine or a unit can
also name a persona, so its session is titled for the persona and implements with the persona's routines):

| Key | Means |
| --- | --- |
| `unit_skill` | The skill each unit's session runs first, such as `/my-release` |
| `implementation_routine` | The implementation routine its items are implemented with |
| `verify` | Commands that check a unit's claims, with `{placeholders}`; the conductor runs them all in one call, `orchestra.py verify --routine <name> --set pr=12 --set branch=v1.2.0` |
| `verify_no_checks` | `"fail"` (default) or `"pass"`: with `"pass"`, a `verify` command that exits non-zero with `no checks reported` in its output counts as passed, shown as `ok (no checks on this branch)` |
| `conductor_model` | The model the conductor should run on; when the session is on another, it asks you once whether to go on |
| `branch_rule` | How a session names the branch it pushes, one line of plain words; each session's brief gets a rule to rename or create its branch by it before the first push, and `routines show` prints it |
| `persona` | A persona (a plugin with a `persona.json`) every unit's session works as, unless its unit names its own: the session is titled `<Title>: ` plus the pattern and implements with the persona's routines, `<id>:<name>` |
| `[[units]]` | The units, one table each: `name` (required, unique), and optional `folder`, `title` (the session's title, instead of `title_pattern`), `persona` (instead of the top-level one) and `implementation_routine` (instead of the top-level one) |
| `[[standing]]` | Standing sessions, which are not units: `name` (the session's title) and `covers` (what it takes), both required. Started when first needed and kept |

Top-level keys come before the first `[[...]]` table. `/orchestra:conduct --routine <name>` uses the routine; the
settings stay the defaults without one. `orchestra.py conduct units --routine <name>` prints each unit (name, folder,
title, the implementation routine it gets: its own, else the top-level one, else `none`) and each standing session; the rules
carry the same, one line each, and `routines show <name>` prints them readably. `routines check` reports a unit's
`implementation_routine` that is missing or is not an implementation routine.

The settings are read when the skill runs: after changing one, run `/orchestra:conduct` again (a conductor that started before nesting was turned on is told when it next starts a session). (The status line's name for any main session is also "Conductor", set by `roles.main`; it does not mean this skill is running.)

Working in the background, with no command: **Digest** (the main model can ask a cheap reader one question about a large file; answers are cached by file content; the reader agents and the skill are [Foundry](../foundry/README.md)'s, so Digest is offered only where Foundry is installed), the **read gate** (a whole read of a text file over 50 KB is stopped once, with a suggestion), and the **output filter** (long output from a successful build or test command is saved to a log and replaced by a summary; failing runs are never changed).

Every figure is computed from Claude Code's own session records and the prices in [config/rates.json](config/rates.json).

## The app

`/orchestra:info open`, or the **◆ Orchestra** button above the prompt, opens a local web app in the desktop app's browser pane (in a terminal, your browser). In the desktop app Orchestra opens the pane itself, with no model call, and reuses a tab already showing the app. On the iPhone, which has no browser pane, the button opens a short summary instead: the phone address as a link (or where to turn phone access on), the runs going now and the last three, and the cost of the recent sessions. It never shows the sign-in code (that is on your Mac, in `/orchestra:info`); `orchestra.py mobile` prints it as JSON.

**A short, lasting address.** The app lives at `http://127.0.0.1:47830/orchestra`. The first time in each browser, open it with `/orchestra:info open` (or the button): that link carries a signed pass that works once, for ten minutes, and hands the page its key, which the page keeps. After that the short address works in that browser, after a reload and in later sessions; without the key it only says how to open the app. The port and key are kept in `app.json` in the data folder, readable by you only; the key is in no address. Each session runs its own server, and a link it opens goes to that server, so it shows that session's project. **The short address shows the project of the server holding the port.** A new server takes the port when it is free, or from one of its own session, or from one no page has asked anything for 30 seconds; otherwise it runs at another port and says so. A session's server holding the port stays up while the session does, so a bookmark keeps working.

**The app's look.** If `<data folder>/ui/custom.css` exists, the page links it after its own styles (served at `/custom.css`; no other file of `ui/` is served). `/orchestra:create look <change>` writes only that file, overriding Ink's `--ink-*` custom properties, and "reset the look" deletes it. A change CSS cannot make (a new page, a moved control) is a change to the plugin: `create` says so and offers to make it in a clone of the repository.

| Page | Shows |
| --- | --- |
| Home | On or off, the latest session's cost, a chart of cost per day with a link to Costs, the latest playbook runs in a compact list (the Runs page's list without tabs or the scratch switch, in "Recent runs" and "Previous runs" sections that fold and remember their state) |
| Activity | Totals and charts of decisions per day and by project, then the read gate's, output filter's and Digest's latest decisions in sortable Recent and Previous tables, grouped by day |
| Autonomous | Every project's [Autonomous Mode](#autonomous-mode): Stop everything on top (and Resume when stopped), what waits for you, the choices agents made (mark one read; see the words that reverse it), and each project's switch, stops and spending limit |
| Costs | The 30 sessions Orchestra saw most recently: totals, charts of cost per day, project and model (the "Time unit" switch on the per-day chart, shared with Home and kept in `display.period`, shows Years, Months, Days, Hours or Per run), and a sortable table (Recent and Previous sessions) whose rows open into the cost by model, agent and token kind; at the foot, [nested sessions](#leads-and-drafters) as a tree with totals per level |
| Flavor | Your flavor (see [Flavor](#flavor)): switch between Global and a project; suggestions waiting for you (Accept, Edit, Dismiss); entries by category with their strength, and Add, Edit and Delete; in a project, the global entries with Override and Switch off here; a Preview of the exact text a session starts with and its character count |
| Gates | One row a gate in four groups, each with a switch for Off, Warn, Ask and Block (`off`, `warn`, `ask`, `enforce`) and a line saying what that mode does; counts of the modes and of a project's asks waiting for your yes, with Accept and Undo; each gate's settings under its row (rare ones under "Rarely used"); setting names and the file behind "Show setting names and file"; a save bar when something changed; your yeses (with Withdraw) and the last 50 decisions, folded. The MR, Resource and Question gates are shown as Merging, Heavy work and Questions |
| Measurements | Totals and the mean cost per run, a sortable table of recorded on and off runs per task (rows open into the runs), and what `/orchestra:create tune` would propose |
| Projects | Totals and a chart of projects per plugin, then Recent, Previous and Hidden projects in sortable tables grouped by day; open one for its page: totals, its plugins (atlases and links) and its runs. A plugin that has no app of its own gets a page of totals and its atlases, newest first |
| Runs | Totals and charts of runs per day and by project, then every `/foundry:run implement` and `/foundry:run port` run with its result, repeats and a flow's steps folded under one row, in "Recent runs" and "Previous runs" sections that fold and remember their state, grouped by day with each day's counts and cost, and tabs for All, Needs attention and Passed (scratch runs hidden until you ask); open one for its report, checks, reviews, diff and brief |
| Settings | Every setting, in groups that fold, with totals on top; see [Settings](#settings) |

**API or Usage.** Every page that shows a cost (Home, Runs, Costs, Measurements, a project's page) has an **API | Usage** switch in its header. **API** (the default) shows dollars at API prices. **Usage** shows tokens, counted from the same session records and never a dollar figure: the Costs page gets total tokens, tokens by kind (input, output, cache read, cache write), the busiest model and day, "Tokens per day" stacked by model, and tokens by model and kind in each session's breakdown. Measurements keeps its dollar comparison for API mode, because recorded runs hold no token counts. The choice is the `display.unit` setting (`api` or `usage`, in the Settings page's Display group), saved when you click, so it is remembered.

In Usage mode, Home and Costs also show a **Plan limits** card: your 5-hour and weekly limits as a share used, when each resets, and how old the figure is (a figure over 30 minutes old says it may be out of date). The share comes only from Claude Code's status line, so the card shows a note instead of a number until you add Orchestra's status line (see [Running cost in your own status line](#running-cost-in-your-own-status-line)) and Claude Code has replied once. Runs' per-day totals in its list are dollars, so Usage mode leaves them out.

The page is React on Ink (the house design system), built from `app/` into the committed `app/dist/` with `cd app && npm install && npm run build`. Installs need only Python: the built files are served as they are.

Only Settings (its values, and approving or undoing a model), Gates (its settings, accepting a project's ask and withdrawing a yes), Autonomous (Stop everything, and marking a choice read) and Flavor change anything (and hiding a project from the lists). Flavor writes through the same store as `orchestra.py flavor` (`POST /api/flavor/...`), and the phone only reads it. The hub's "Open the artifact" link opens the artifact in your default browser, so the hub stays where it is: on this Mac the page asks the server (`POST /api/open-artifact`) to run `open https://claude.ai/artifact/<id>`, and only for a `claude.ai` artifact address; if that fails, or on the phone, the link opens the https address in a new tab. The server listens on `127.0.0.1` behind the app's key and stops ten minutes after the tab closes, unless it is a session's server at the short address.

### On your phone

Turn on **Open on your phone** (`app.phone_access`) in Settings. On the same Wi-Fi, type the address on the app's Home page (your Mac's name and port, such as `http://my-mac.local:8377`), then its 6-digit code, once. The phone's view is read only.

**The other plugins.** Atelier, Charter, Compass and Foundry are in the phone's navigation in the same order as on the
Mac, read only. Anything that would change something is refused, whatever their pages show. The phone reads only the
routes named in `scripts/orchestra_core/phone_plugins.py`; another plugin, or a new route, is not on the phone until it
is named there. In the answers, a project's folder reads as its name and other paths as their last name; paths are
found in free text by their form, so an unusual one may show in part. Turning Foundry's own phone access off does not
take Foundry off Orchestra's phone. Not on the phone: from
Foundry, tokens, the inbox, automatic reviews, the Store, QA runs, the post preview and anything that browses files or
repositories; do those on your Mac. Charter shows its links and the atlas built in a project. Reading a plugin starts
its local server, as opening it on the Mac does.

- **Not encrypted.** It is plain HTTP, so someone who can listen on that network could read the pages and the sign-in. Turn it on only on a network you trust.
- **When it is up.** While it is on, the app stays running as long as a Claude Code session with Orchestra is open and the Mac is awake. macOS may ask once to let Python accept incoming connections.
- **Signing out every phone:** delete `phone.json` in the data folder; a new code is made.
- Off by default, and only the all-projects settings can turn it on.

## Status line

Orchestra puts one word in Claude Code's status line, under the prompt:

| Shows | When |
| --- | --- |
| **Conductor** | Orchestra is on and the main session is working |
| **Reader**, **Drafter**, ... | One of Orchestra's agents is running; `Reader ×2` or `Reader, Drafter` when several run at once |
| **Skipped** | For about 10 seconds after Orchestra let through something it would otherwise handle: a large read the gate didn't stop (a second attempt, the session's quiet start, a file marked "read directly" or just edited), Digest turned down, or long output it didn't filter. Short output and small or non-text files don't count. |
| **Disabled** | Orchestra is off (`ORCHESTRA=off`, or `"enabled": false`) |
| **Error** | A hook failed in this session (see `hook-errors.log` in the data folder), the settings don't load, or the status line can't run Orchestra's helper |

The names are Orchestra's own and can be changed in the settings, for example `{"roles.draft": "Composer"}`:

| Setting | Role | Default name |
| --- | --- | --- |
| `roles.main` | the main session | Conductor |
| `roles.reader` | foundry:digest | Reader |
| `roles.deep_reader` | foundry:digest-deep | Senior Reader |
| `roles.inventory` | orchestra-inventory | Inventory |
| `roles.draft` | orchestra-draft | Drafter |
| `roles.strong_draft` | orchestra-draft-strong | Senior Drafter |
| `roles.review` | orchestra-review | Reviewer |

It comes from a small mod in `hooks/register.tsx`. The mod watches Orchestra's agent calls as they start and end, and asks `scripts/orchestra.py statusbar` for the rest every 5 seconds. It needs no setup and makes no model calls.

### Running cost in your own status line

To see the session's running cost instead, point your own `~/.claude/settings.json` at `statusline.py`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 /path/to/Orchestra/scripts/statusline.py"
  }
}
```

It shows, for example, `orchestra $0.3259 · 1 sub-agent`.

**It also records your plan limits.** If you use Claude with a subscription (Pro, Max or Ultra), Claude Code gives your 5-hour and weekly limits only to a status line, in the `rate_limits` of the JSON it pipes in, and only after the first reply of a session. `statusline.py` saves them to `plan-limits.json` in the data folder (written atomically; a missing window is left out; the printed line does not change and a failure to save never breaks it). It finds the folder from `CLAUDE_PLUGIN_DATA`, and writes nothing when that is not set, so put the data folder in the command (`/orchestra:info status` shows where it is):

```json
{
  "statusLine": {
    "type": "command",
    "command": "CLAUDE_PLUGIN_DATA=/path/to/the/data/folder python3 /path/to/Orchestra/scripts/statusline.py"
  }
}
```

The app's Usage mode (below) reads that file, and only that file, for its "Plan limits" card. Orchestra never edits your `settings.json` or reads any credentials.

## Which model each family means

Agent files, job packs and defaults name a model **family** (`haiku`, `sonnet`, `opus`, `fable`), not a version. Orchestra holds the approved model of each family and applies it: to headless stages when it builds their command, and to in-session agents of Orchestra, Foundry, Charter, Atelier and Compass through its mod, as each one starts.

- The registry is [config/models.json](config/models.json), the only place a current version is written. Your data folder keeps its own copy (`models.json`, key `approved`), seeded once, so a plugin update that changes the shipped value moves nobody. A copy for other plugins is written to `<hub>/models.json`.
- An exact model id written by you or a project (in a setting, a routine or an agent call) is a **pin** and is never moved.
- If you map an alias yourself (`ANTHROPIC_DEFAULT_<FAMILY>_MODEL`), or force one model on every subagent (`CLAUDE_CODE_SUBAGENT_MODEL_FORCE`), Orchestra leaves it to Claude Code.
- With Orchestra off (the plugin disabled, or mods disabled), agents run Claude Code's own latest model of their family. This is the one exception to "nothing switches without your yes".
- When an agent did not run the model it should have, whatever the cause, you are told as it stops, and `/orchestra:info why` lists it.

**Looking for new models.** At most once a week, at a session start (and on **Check now** on the Settings page, or `orchestra.py models check`), Orchestra reads three public pages: the [models overview](https://platform.claude.com/docs/en/about-claude/models/overview.md) and [pricing](https://platform.claude.com/docs/en/about-claude/pricing.md) pages and Claude Code's [model settings page](https://code.claude.com/docs/en/model-config.md). The requests are plain GETs that send nothing about you, your project or your computer. A newer model is proposed (`orchestra.py models status`, the Settings page, one line at a session start); **it is never switched without your yes**. A model you have approved (and the one before it) that `config/rates.json` does not list yet is priced from what the check read. To turn the weekly check off, set `{"models.check_weekly": false}` in your settings.

**Approving a model.** In the app, the Models section of Settings shows each proposal as a card: the current and the new model with their input, output and cache-read prices, whether your Claude Code is new enough, and what is pinned. **Use …** approves it, **Not now** dismisses it, and **Go back to …** undoes the last approval. In Claude Code, `/orchestra:create models` asks you; in a terminal:

```
orchestra.py models status
orchestra.py models approve <family> <model id>
orchestra.py models dismiss <family> <model id>
orchestra.py models undo <family>
```

- **Approve** moves that one family, in every plugin. The model id must be the one proposed now. It is refused when your Claude Code is older than the model needs (the older of the one running the app and the one headless stages start); a version that cannot be read is said, and does not stop you.
- **Not now** hides the proposal, and its session-start line, until there is a newer model, a price changes or the minimum version changes.
- **Undo** goes back one step, and the earlier model keeps its recorded price.
- **Pins do not move**: exact ids in `*_model` settings, `conductor_model` in conduct routines, `ANTHROPIC_DEFAULT_<FAMILY>_MODEL` and `CLAUDE_CODE_SUBAGENT_MODEL_FORCE`.
- **An agent cannot say yes for you.** From a session, `models approve` and `models undo` change nothing until you have said yes to that exact change, once per change, whatever the gate modes say and however the command is written. Your recorded yes, the app's button or your own terminal are what count; the button counts only in an app that Claude Code or your terminal started. Every change is announced and listed under **Gates**. As with other approvals, this makes a false yes harder and easier to see; it is not a wall.
- **Orchestra off** is the exception to all of this: agents then run Claude Code's own latest model of their family without asking.

## Drafter sessions

A Drafter is a Claude Code session that may read files and edit files in its job's area, and nothing else. A session is one when its first prompt opens with the line `[orchestra: drafter]`, as written or after the app's Background section. The lines after it, up to the first blank line, are its header:

```
[orchestra: drafter]
job: spec-12
area: /path/to/project/.claude/worktrees/spec-12/docs/specs
activity: compass:research

<the job>
```

- `job`: an id of up to 80 letters, digits, `_`, `.` and `-`. Give each Drafter a new one.
- `area`: an absolute folder the session may edit in; repeat the line for more. The home folder, the Claude configuration folder, Orchestra's own folders, and `.git` and `.claude` folders are not accepted (a worktree under `.claude/worktrees/` is).
- `activity`: `<persona>:<name>`, for the extra tools below.

A line with a value that is not accepted is ignored, so the session can do less, and it is told which.

**Allowed tools.** `Read`, `Grep`, `Glob`, `Edit`, `Write`, the app's plan and wrap-up tools, the activity's extra tools, and `ToolSearch` only to load those. Everything else is refused, including shell commands, agents, messages, questions and other MCP tools.

**File area.** `Edit` and `Write` work only inside the area, by the file's real path, and never on git, Claude or MCP configuration, on a protected folder or on a file with more than one hard link. With no area there are no edits. Reading is not limited to the area.

**Extra tools.** A persona's `persona.json` may list them: `"activities": {"research": {"word": "Researching", "tools": ["WebSearch", "WebFetch"]}}`. Only the installed persona is read, never a project file, and tools that run commands, start or message sessions or agents, or drive the machine are not accepted. `orchestra.py routines show compass:research` lists them.

**Checking it.** `orchestra.py drafter status` prints `Drafter gate: on`, or `off` with the reason (Orchestra disabled, `ORCHESTRA_GATES=off`, the hooks not registered, or a failed self-test): start no Drafter then. `orchestra.py drafter confirm --job <id>` confirms that exactly one session is marked for the job and prints its area and tools; give a Drafter no work until it does. The gate itself has no switch in settings or the environment. It runs on Python 3.9 too; these two commands need 3.11.

**What it does not do.** It never approves a call: the app's own permission mode still applies to an allowed one. It is the one exception to "no gate blocks the way out": a Drafter cannot ask or send a message, so its way out is its end-of-turn note.

## Leads and Drafters

On by default (`nest.enabled`; a project's `.claude/orchestra.json` can turn it off). `/orchestra:conduct` then runs three levels: the conductor hands every piece of work, one-off jobs too, to a **Lead** (one lasting Lead per plugin), and the Lead drafts with **agents** of its own ([below](#drafting-with-agents); with `nest.drafting` = `sessions`, with [Drafter sessions](#drafter-sessions)). A drafting agent only edits files in its area; the Lead runs the checks, commits, and merges where you have allowed it. With a conduct routine that has a `unit_skill`, the release's session is its Lead. Where there are no session tools, or a start is refused, the conductor says so and never starts a plain session instead. A conductor that starts something other than a Lead or a Drafter is told, without anything being stopped, to use Leads. The steps are in [references/nest.md](skills/conduct/references/nest.md).

`orchestra.py nest <action>` keeps each plugin's jobs and handover notes in the data folder (`leads/<project>/<plugin>/`, never in the repository), prints the start parameters for a Lead and each Drafter, and records each Drafter's work: its diff, the check's result and the acceptance. `nest check` first compiles the area's changed and new `.py` files (a syntax error is reported with its line, and counts neither as a pass nor as a failed check), then runs the command given to `nest draft`. `nest diff` also names the files git ignores in the area that are new or changed; `nest explain` records that the Lead has read them. It accepts work only when the diff was printed, `check` then passed, no such file is unexplained, and nothing outside the area changed. `nest status` shows what is on.

**A change outside a Drafter's area.** One in the Drafter's own worktree stops the job. When every such change is in the main checkout, the job is paused instead: the refusal names the files, and nothing of that job goes on until you say yes, given as for a gate (your answer to the question that names `gate call <id>`, or a line `approve <id>`). `nest resume --job <id>` then takes the files as they are now as the new starting point, and asks again if one of them, or another, changed since.

**One lasting Lead per plugin.** A Lead is not archived when its jobs are done: new work reaches it with `nest add-jobs`, and the app compacts its session by itself when it fills (nothing can bring that on). The Lead writes its handover before a job that may run past that, and reads it again afterwards. While a plugin's Lead is there, `lead-brief` records nothing and says to use `add-jobs`; to replace the Lead, archive it first. A Lead reports merges, questions and results at the end of its turn, and the conductor names the order when two Leads' pull requests are to merge.

**Done elsewhere.** `nest done-elsewhere --plugin <p> --job <id> --text "<reason>"` marks a `todo` job whose work was merged outside this nest, so a Lead is no longer offered it. `nest jobs` and a Lead's brief show it as done elsewhere with the reason, and the reason goes into the handover notes. It is not an accept: it adds no Drafter and records no check.

**A job the Lead does itself.** `nest own --plugin <p> --job <id>` records that the Lead does a `todo` job itself, and since when, so the status page, the app's pages and the progress box show it as being written by the Lead and not as waiting. It adds no Drafter, gives no permission and counts toward no limit, and it refuses where a new job would be refused (Stop everything, the release limit). `next` does not hand the job out again. `done-elsewhere` closes it; `drop` or `park` gives it back. A Lead that has written nothing for a while reads as quiet, with the time.

**Tickets and the atlas.** In a project whose Charter queue is ticket files (`.claude/charter/atlas.json` with `"source": {"kind": "files"}`), a job with a `ticket` is kept in step with it in words only. `nest draft` and `nest hand-over` say to flag the ticket in-progress (in the `tickets` key of what they print), `nest accept` and `nest done-elsewhere` say to close or update it, each with publishing the atlas in the same pass, and `nest progress` and `nest status` name the jobs whose ticket disagrees with them. Nothing is refused or asked, and the ticket files are only read.

With one pull request per release (`conduct.pr_per` = `release`) a job has no request of its own, so `accept` and `done-elsewhere` say to close the ticket and publish the atlas from the release branch as soon as the ticket's commit is on it, naming the project's own publishing skill where there is one, else `/charter:run`. `nest next`, `draft`, `hand-over` and `started` also name jobs of the batch accepted since the last publish on record (Charter's `published` record; with none, nothing is said).

Orchestra builds the titles: `Conductor`, `<Plugin> Lead`, `<Plugin> Drafter - <ticket or short name> <Activity>`, at most 60 characters.

**Three gates.** `gates.pr.mode` (`off` or `ask`) decides whether opening a pull or merge request asks first. `gates.budget.release_cap_usd` (0 is none) is a budget per release while Autonomous Mode is off: it counts what the mode's release limit counts, so not sessions working outside the repository and its worktrees unless a jobs file names them, and with no release started it counts everything on record. The merge gate is `gates.mr`. The gates page shows these three first and the rest under More gates.

**Progress box.** In the desktop app the conductor and every Lead keep the app's task list: one line per ticket or job, naming the Lead (or Drafter session) working on it, at most 12 lines. `nest progress --plugin <p>` prints the items. When a turn begins and the list is behind the jobs, a hook adds one reminder with the items; it stops nothing. A Lead also ends each turn with one status line per ticket in work.

**Activity words.** Each plugin declares its own in `persona.json`: `"activities": {"<job or routine>": {"word": "Researching"}}`, with `tools` if it needs extra ones. A word is one to 20 letters, hyphens allowed. `routines check` names every job and routine of a switched-on persona that has no word. A plugin that declares no words gets Orchestra's built-in ones where it has them. Every installed plugin, and every one Orchestra has built-in words for, also takes `implement` (Coding), `fix` (Fixing), `write` (Writing) and `docs` (Documenting), listed or not. A plugin's own word for one of them wins, and they add no extra tools.

**Past sessions.** A Drafter session the app has deleted is shown as a past session and its cost stays counted. Nothing waits for it, keeps it or offers it: `nest next` closes its open record and offers the job again. This is told from the app's own session files (the session's record is gone and its deletion marker is there); where that cannot be told, the session is treated as still there. A finished job says how it ended in `nest jobs`, on the Costs page and on the status page, such as "drafted by an agent and accepted", with its pull request or branch when recorded (the status page names only the pull request's number).

**Drafters of a Lead** (with `nest.drafting` = `sessions`, as are the next two paragraphs). The app lets a new Lead start sessions on its first turn, and not on a turn another session's message began, so a Lead opens its Drafters on that first turn: one per job in its brief, up to `nest.parallel_drafters` (3 by default). When that gives fewer than `nest.standing_drafters` (1 by default), it also opens a spare. This is the default for every plugin and project, and the brief says how many of each. A brief with no job is refused. Only one Drafter works at a time, and one that waited meets newer work when, after accepting its work, the Lead merges in the branch the work lands on (`origin/main`, unless the project's release skill names another). A Drafter is drafted from that same branch.

**Spares.** A spare is a Drafter with no job yet (`nest spare --from <branch>`). It has no file area and can edit nothing. A job added later goes to a free Drafter, a spare or an accepted one, with `nest hand-over`, on a new branch from the current base, so no session has to be started. Before a spare gets its area, its worktree is checked as `place` checks one and as a hand-over does: the session matches, it is a worktree of this repository apart from the main checkout and no other Drafter's, it is on the named branch at the job's base, and it is clean. No context figure or number of jobs retires a spare by default. With `nest.keep_drafters_strict` on as well as `nest.keep_drafters`, a Lead opens its spares besides one Drafter per known job, and a spare takes a later job once. On any later turn where the app lets it start sessions, a Lead opens enough Drafters for all the jobs it has, up to `nest.parallel_drafters`. `nest jobs` lists the waiting spares. When a Lead has no Drafter left and is refused a start, it says so to the conductor, which asks you one question with a button.

**The next job, same session.** Once a Drafter's work is accepted and committed, the Lead can also hand the same session the next job with `nest hand-over`. Each job still gets its own branch (which the Lead makes in the Drafter's folder), file area, checks and review, and rounds, checks and approvals start again at zero. `accept` and `drop` take the Drafter's file area and extra tools away, so between jobs it can edit nothing; `hand-over` gives it the new job's and no other. It is refused unless the Drafter is this Lead's and accepted, its work is committed on its branch (a later commit there may move or remove a file), the folder is clean and on the new branch at the job's base, and the app still has the session. By default no context figure or number of jobs stops a hand-over. Where `nest.lead_refresh_percent` is set below 100, a long history needs a new Drafter: at that much of its context, or after 3 jobs when its context is not given. A Drafter that was moved up goes back to the default model. A finished Drafter is archived, never deleted unless you ask. `nest drafters` lists a session for archiving only when every job it held is safe, and keeps the sessions that can take the next job (as many as may be open at once). A spare that has had no job is kept while its Lead may get jobs; it is listed once it is dropped or a later Lead was briefed. With `nest.keep_drafters` on (a project may turn it on), no Drafter session is listed; a later job goes to an unused spare first, and to a finished Drafter when none is left. With `nest.keep_drafters_strict` on as well, a used Drafter is not handed another job: each new job gets a spare that has had none, or a new Drafter. A folder the app reuses is taken for a new Drafter only when the earlier Drafter is finished and its session is archived or deleted. On the Costs page a reused session's cost is split by job, and its totals count the session once.

**More jobs for a Lead,** at work or with all its jobs done. `nest add-jobs --plugin <p> --jobs <file>` (the jobs file of `lead-brief`) adds jobs to the current Lead's batch and prints the message the Conductor sends that Lead. The batch and its Lead stay as they are, so the Lead takes and hands over the new jobs like the briefed ones, within the same limits. It is refused for an id already in the jobs file, before any Lead has been briefed, and for a caller other than the batch's Conductor.

**Rounds.** The Lead judges the diff and the check's output, not the Drafter's explanation alone. Where they disagree, it records the problems with `nest round` and sends its questions to the same Drafter by message, at most `nest.max_rounds` times.

**Moving up to Sonnet.** A Haiku Drafter's job moves up at the round limit, or earlier: the same finding twice, two failed checks in a row, a false claim, an edit tried outside the area, or the Drafter saying it cannot. `nest move-up` then records the job's Drafter as Sonnet, and its rounds start again at zero. A Drafter session stays the same, with its worktree: the Lead moves it to the Lead's own model, gives it the title with `(Sonnet)` that `move-up` prints, and sends it the findings. A drafting agent keeps its model, so it is replaced: the Lead commits what its worktree holds, runs `nest draft --replace`, calls the Agent tool, places the new agent and sends it the findings. When the same happens to a Drafter of another family, the Lead asks the conductor.

**Noticing app changes.** A hook records each `start_session` attempt in `nest/starts.jsonl` in the data folder: the app and Claude Code versions, what began the turn, Remote Control and the app's answer. `nest starts` shows the latest, and says when the app's version has changed (until a start works on it, a Lead tries at most 3 session starts there, and a new Lead opens at most 3 Drafters for its jobs, besides its spares; a free Drafter takes jobs as before) or when a start that used to work was refused. `nest fallback` says what to do about refusals, keeping every Drafter under its Lead or stopping to tell you. `nest stalled` lists unfinished jobs with no working Lead or Drafter.

**Being worked on now.** Charter's page in the app lists the running jobs of the picked project's Leads, of every plugin (with all projects picked, project by project): the job's name or ticket number (never its task; a name that is only the job's id counts as none), its ticket, what is happening and since when `nest` recorded the start. A ticket, here and in the flagged list, links to the built atlas opened at that ticket, or at its start when the atlas does not have it. It reads the jobs files and only the file times of the transcripts, again every few seconds. A Drafter written to in the last 3 minutes is **Writing**; only the Lead, **Being checked**; neither, **Waiting**. When a session's transcript cannot be found it says **Can't tell**. A job is no longer listed once every transcript there is has been quiet for 45 minutes, or there is none and the jobs file has not been written for 45 minutes. A job that is done (accepted, or merged elsewhere) is not listed, also while its Lead is still testing or merging. Under the list are the tickets the project's built atlas has in progress, as of its last build. It is read only, served on this Mac alone (`/api/nest/live`, not on the phone address), and none of it goes into the atlas.

**Cost.** The Costs page shows Conductor, Lead, job and its agents or Drafter sessions with dollars, tokens and time (from a session's first model call to its last), and totals per level. Each session is counted once. An agent is part of its Lead's session: its row and its job show what it cost, and the totals, which count the Lead's session, do not add it again. Orchestra keeps the figures in `nest/costs.json` in the data folder, so a deleted session still counts. A figure it cannot work out shows as unknown.

A Drafter session handed several jobs has a row under each, with that job's share: the model calls before a hand-over was recorded belong to the job before it, and time is cut at the same moments, so the shares add up to the session's dollars, tokens and time. A share that cannot be told shows as unknown: a hand-over recorded without its time (and the job before it), a call with no readable time, or a session deleted before its split was kept in `costs.json`. The totals per Lead, Conductor and level still count the whole session once, so they can be more than the job rows that are known.

| Setting | Default | Meaning |
| --- | --- | --- |
| `nest.enabled` | `true` | Leads that draft with agents or Drafter sessions; `false` conducts with one session per unit |
| `nest.conductor_family` | `opus` | The model family the conductor is meant to run on |
| `nest.lead_family` | `sonnet` | The model family of a Lead |
| `nest.drafter_family` | `sonnet` | The model family of a Drafter |
| `nest.drafting` | `agents` | How a Lead drafts: `agents`, with its own agents; `sessions`, with nested Drafter sessions ([below](#drafting-with-agents)) |
| `nest.workflows` | `off` | `on` lets a Lead draft a large job that splits well with one Workflow of at most 10 agents ([below](#drafting-with-agents)) |
| `nest.agent_rules` | none | Paragraphs every drafting agent's prompt holds word for word; a project adds to yours and drops none |
| `nest.haiku_kinds` | none | Kinds of work, such as `foundry:implement`, whose Drafters run on Haiku |
| `nest.drafter_permission_mode` | `acceptEdits` | `acceptEdits`, `default` or `bypassPermissions` ([below](#drafter-permission-mode)) |
| `nest.max_rounds` | `2` | Rounds of fixes a Lead sends one Drafter |
| `nest.parallel_drafters` | `3` | Drafters a Lead may have open at once; one works at a time |
| `nest.standing_drafters` | `1` | Drafters a Lead opens on its first turn at the least, spares making up the number; `0` for no spare. No effect when drafting with agents |
| `nest.batch_max_jobs` | `50` | The most jobs one Lead takes, those added to it included |
| `nest.lead_refresh_percent` | `100` | From this much of its auto-compact number, a Lead or a Drafter takes no new job; at 100 no figure stops one |
| `nest.compact_tokens.conductor`, `.lead`, `.drafter` | `400000` each | Where that role's session auto-compacts ([below](#auto-compact-per-role)) |
| `nest.keep_drafters` | `false` | Leave finished Drafter sessions open: none is offered for archiving; a later job goes to an unused spare first, then to a finished Drafter. No effect when drafting with agents |
| `nest.keep_drafters_strict` | `false` | With `nest.keep_drafters` on, a used Drafter takes no other job: each new job gets a spare that has had none, or a new Drafter |

### Drafting with agents

By default (`nest.drafting` = `agents`) a Lead drafts with agents of its own, not with Drafter sessions: one agent for a normal job, a few single agents when its parts are different folders. With `nest.workflows` = `on`, which is off by default, a large job that splits well may also be drafted by one Workflow of at most 10 drafting agents; turning it on asks you to confirm. A Workflow's agent cannot be placed before it edits, so `nest draft --workflow` leaves a pending record for the Drafter gate, which binds the agent at its first edit only when its prompt names a record of that Lead's session and holds every `nest.agent_rules` paragraph, and its worktree is new, clean and at the record's start; one record binds one agent, and anything unreadable is refused. Afterwards `nest place --record` (no `--agent-id`) records each part. Such a draft needs the base to be at the main checkout's `HEAD`, where a Workflow's worktrees start, and is limited to 10 open records for a job, not by `nest.parallel_drafters`. A Workflow agent cannot be continued, so a round of fixes goes to a single agent with `nest draft --replace`. The app gives each agent its own worktree. `nest draft` prints the Agent call, and `nest place --agent-id` checks that worktree, brings it to the job's base and binds it: Orchestra's Drafter gate then lets that agent read, and edit inside its one folder, and nothing else. An agent cannot be given an activity's extra tools (such as web search), so `nest draft` refuses such a job: the Lead does that part itself, or the job is drafted with `nest.drafting` = `sessions`. What this section and [Drafter sessions](#drafter-sessions) say about sessions, spares, `hand-over` and archiving is for `nest.drafting` = `sessions` and for jobs already under way with a session; no session is archived or deleted by the change. The steps are in [references/nest.md](skills/conduct/references/nest.md).

### Auto-compact per role

A Conductor, a Lead and a Drafter each compact at their own number of tokens, 400,000 by default, for all projects or one (Settings page, group **Compact at**). The number is 100,000 or more (Claude Code's own limit), or 0 for Claude's own, which leaves the role alone; over the model's context window, the window is used. Compaction starts a little before the number (about 33,000 tokens before it).

Orchestra's mod puts the number in the session's own `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, so no settings file of Claude Code is written and two roles can differ even in one folder on one model. It is set at the session's start and again on each prompt, and a changed number reaches a running session within seconds. A `CLAUDE_CODE_AUTO_COMPACT_WINDOW` you set yourself wins; otherwise the role's number stands over `autoCompactWindow`, `modelSettings` and `--autocompact`. The mod keeps what it set in `ORCHESTRA_AUTO_COMPACT_SET`, so that a session started from a Lead's shell, which inherits both, drops it if it has no role. A session's own `orchestra.py settings` may lower a role's number, not raise or reset it. A Conductor is known once it has read the conductor's rules or briefed a Lead, a Lead once it has run its first `nest` command, a Drafter once it is marked. An ordinary session is left alone. Without the mod nothing is set.

### Drafter permission mode

Choosing `bypassPermissions` means a Drafter is not asked before any action, so the app's permission prompts no longer stop it. Orchestra's [Drafter gate](#drafter-sessions) still limits it to its allowed tools, and its edits to its file area (reading is not limited to the area).

A project's `.claude/orchestra.json` cannot turn this on by itself: its `bypassPermissions` is ignored until you say yes. To say yes, accept it on the app's Gates page on your Mac, or add `<project folder>:nest.drafter_permission_mode` (the folder's full, resolved path) to the list `gates.accepted_project_overrides` in your own `settings.json` in the data folder.

## Autonomous Mode

A switch for one project, so agents wait for you only at the stops you choose. It is off for every project until you turn it on. Ask for it (`/orchestra:create autonomous mode on`) or, in your own terminal, run `orchestra.py --project <folder> autonomous on`.

**The four stops.** All are ticked when you first turn it on; you can change each, down to none.

| Stop | Command name | Gate |
| --- | --- | --- |
| Spending over a limit | `spending` | Budget |
| Can't be undone | `irreversible` | Destructive, without its worktree allowance while ticked |
| Leaves your control | `outward` | Outward |
| Merging and releasing | `merging` | Merging |

A ticked stop holds its gate at Ask at least, and a gate at Block stays Block. An unticked stop lowers Ask to Warn (the action runs and is logged); Off and Block stay as you saved them. Unticked merging keeps the Merging gate's own rules: only the question of who may merge is dropped, and a merge whose checks are not met still asks. With the mode on and merging unticked, a pull request merge also asks unless the checks of its latest commit are green: no check, a check still running or failed, or one that cannot be read all ask. The merge must be the whole command, on its own or after `cd <folder> &&`; any other command that names a pull request merge asks, except a single `grep`, `rg`, `echo` or `git log`, and a `git commit` or `gh pr create` that only quotes the words. Commands written in the usual ways are read; a merge written some other way may not be seen. This holds with the Merging gate at Warn too; a gate you set to Off stays off. Other gates act as saved, and an Ask from one of them waits for you. Your saved gate settings are never changed, and the Settings and Gates pages keep showing them.

**What each stop names.** While the mode is on, the gates recognise more than they do otherwise, and where a gate cannot tell which kind an action is, it asks.

| Stop | What waits when it is ticked |
| --- | --- |
| Can't be undone | Permanent deletes, force pushes and remote deletes, and writing over work saved nowhere else (uncommitted, untracked or ignored) |
| Leaves your control | Publishing to a public place, a package registry, the App Store or TestFlight; posting or messaging as you; other repositories and machines |
| Merging and releasing | Merges, tags, repository releases, and publishing to a store or package registry |

**Routine steps that run without asking.** While the mode is on, four routine steps that a ticked stop would ask about run and are logged instead. A gate at Block still blocks, and other gates still decide as they did.

| Step | Runs without asking | Still asks |
| --- | --- | --- |
| Cleaning up (`rm -r` or `-f`, or `find` for one folder name) | `__pycache__`, `node_modules`, `.pytest_cache`, `.mypy_cache` and `.ruff_cache` folders in this project that Git ignores and tracks nothing in; files in the session's own scratch folder | Any other file or folder, and a scratch folder that holds a Git repository |
| Deleting a branch on GitHub (`git push origin --delete <branch>`) | One branch of this project whose work is all in the main branch | The main branch, a tag, several branches, or work not in the main branch |
| Removing a job's worktree (`git worktree remove --force`) | A finished job's worktree under `.claude/worktrees/` with everything saved in Git | Uncommitted or untracked files, ignored files other than the folders above, a locked or still open worktree, or one no job made |
| Updating the atlas page | The project's existing atlas page, while it is private to you, with files from the folder the atlas is built into (`out` in `atlas.json`, as on the main branch), and removing files from it | A new page, another page, a shared page, or any other file |

The step must be the whole command, on its own or after `cd <folder> &&`. Anything unclear asks. Writing the atlas's Library card was not asked about before and still is not.

A file tool counts too: an edit that would write over uncommitted, untracked or ignored changes last made before the session began, outside the session's own worktree, asks first. What the session changed itself, by a file tool or a shell, is not asked about.

For the Outward gate, a file edit in a working folder that Git lists for the project's own repository, such as a linked worktree, counts as this project and not as another repository.

A store or package registry falls under two stops, and either one asks. Opening a pull request in your own repository (its only remote is `origin`) is not posting; comments and issues are. With a stop unticked, such an action runs and is logged, and unticked merging still follows the Merging gate's own rules. While the mode is on, everything the gates recognise without it is still recognised, except that opening a pull request in your own repository is not posting.

**Choices.** While the mode is on, an agent that would have asked you to choose decides itself where it would have marked one option recommended and the others have no lasting cost, carries on, and records it: what it chose, the other options, why and the ticket. A choice with no clear best answer, or one that changes people's saved data, still comes to you, and a gate that asks still asks: a choice is never a yes. Read the list with `orchestra.py --project <folder> autonomous choice list`. To reverse one, send the words to the session; it is new work (a new pull request if the first was merged), not an undo. Leads and Conductors are told this in their briefs. The list is kept in your own data folder, with your yeses, and is only added to. Outside the mode, choices are asked as before, and the Questions gate is unchanged.

**The release limit** is $50 a release unless you say otherwise. Orchestra adds up what every session of the project has cost since the current release began: the Conductor, Leads, Drafters, conducted sessions and your own sessions in the repository or a worktree of it, with their sub-agents, at the prices in [config/rates.json](config/rates.json). Each model call counts once, and a session stays counted after its transcript is gone.

Before a new session, stage or ticket starts, the total is compared with the limit. So is it before a message that gives another session work, `claude` run from a shell, a general-purpose sub-agent, `nest add-jobs` and each stage of a job pack; a report to your own Lead or Conductor is not held. A session working in a folder outside the repository and its worktrees is not counted unless a jobs file names it. At the limit nothing new starts and you are asked; work already running finishes, so a release can end a little over. A cost that cannot be read counts as at the limit. You can say yes to that one start, raise the limit, or start a new release. With "spending over a limit" unticked, reaching the limit is logged and work goes on. With the mode off, nothing is added up and nothing changes.

A release is what you name with `orchestra.py --project <folder> autonomous release start --name <name>`. Before the first one, the count runs from when the mode was first turned on. Starting a release starts the count again, so it needs your yes, as raising the limit does; turning the mode off and on does not restart it. `autonomous release` shows the total, the limit and the sessions counted. The check reads only the transcripts that changed since the last one; the first in a release reads all of them.

**Stop everything** holds all autonomous work at once: run `orchestra.py autonomous stop`, or ask any session to. While it is on, no agent in a project in Autonomous Mode takes a new step, including a session that starts afterwards. An agent can still tell you, ask you a question, show the state (`autonomous stopped`) and end its turn; everything else is refused. Orchestra's own runs wait before their next stage, and no job is taken. A command already running finishes. Work stays in its branches: nothing is deleted or undone. Projects not in the mode are unaffected. A job pack with no project waits too. A project whose Claude settings switch the Orchestra plugin or its hooks off cannot be held; the Autonomous page and `autonomous stop` name it. The sessions that were held, or ended their turn, during the stop are listed with their ids when you resume and by `autonomous stopped`, so that you or a Conductor can tell them to go on.

Only you resume. In your own terminal run `orchestra.py autonomous resume`, or send the line `approve <id>` that any stopped session gives you (or answer its question). Turning the mode off and on does not resume. Orchestra's waiting runs then go on by themselves; a session that ended its turn goes on when you tell it to. A stage that was running when you stopped is run again.

**To the end of the release.** The run takes every ready ticket of the release you started. The list of set-aside tickets is written only by Orchestra's commands. A ticket that waits for you, or is stuck (a check still failing, no fix rounds left, over its scope), is set aside with its reason and the others go on; a ticket that depends on it waits. With merging ticked, the pull request is got ready first. Setting a ticket aside is never a yes, and no limit changes. `orchestra.py autonomous waiting` lists what waits for you over every project, `autonomous aside list` one project's, and `autonomous aside clear --name <ticket>` takes a ticket up again after you have answered.

Where the app refuses to start a session, you are asked for that one start and the other work goes on; nothing switches to another way of working by itself. After a usage-limit stop, the Plan limit gate has decided and the run does not resume until you say go. At the end there is one report (`autonomous report`): tickets done, tickets set aside, cost and choices you have not read. `autonomous choice read`, from your own terminal, marks the choices read. The mode then stays on and idle until you start another release.

**Fewer needless stops.** Sessions in the mode are told to run a push, a pull request, a merge, a branch delete and a worktree removal each as a call of its own with literal full paths and names, to fetch before deleting a merged branch, and to write new files in the scratch folder rather than overwrite. Where the form of a command kept a routine step from being checked, the question says so and how to write it. No gate decides differently for it.

**Only you can loosen it.** Turning it on, unticking a stop and raising the limit need your yes: your message, your answer to a session's question, or your own terminal (the command typed there, with its input and output not redirected). Turning it off needs your yes too, given the same way; your whole message `turn it off` or `turn off Autonomous Mode` in a project in the mode also counts as that yes, once the session has answered you at least once. In a project in the mode a session cannot put those words, as a whole prompt, or an `approve <id>` line into a wakeup, a scheduled or remote task, or a new session's prompt. Before the yes you are shown what runs without asking and what still asks. Every change is listed with your yeses on the Gates page.

**Touch ID or your password.** Turning it on, unticking a stop and raising the limit then also ask on the Mac, with Touch ID or your Mac password, whether you typed the command yourself or a session ran it after your yes. Turning it off, ticking a stop and lowering the limit ask nothing. With no dialog possible (not a Mac, no screen), or one cancelled or left for a minute, nothing changes and a yes you gave in chat is kept.

**In the app.** The Autonomous page shows every project's mode in one place. Its switch shows the state and changes nothing itself. For a project that is off it opens what would run without asking and what would still ask; for either, it gives the words to send to a session or the command to run in your terminal. The page records no yes and has no way to resume. It can stop everything, and mark a choice read. A project in the mode is marked "Autonomous" wherever the app lists projects, and the Gates page shows which stop covers which gate and what each gate does now. On a phone the page only looks.

`autonomous status | plan | on [--stops spending,merging|none] [--limit 50] | off | tick <stop> | untick <stop> | limit <dollars> | release [show] | release start --name <name> | stop | resume | stopped | choice list | choice read | aside add --file <json> | aside list | aside clear --name <ticket> | waiting | report`. The mode is kept in Orchestra's record of your yeses in the data folder, not in the project. Worktrees of one repository share it; a separate clone of it is only ever held more tightly until you turn it on there. If that record cannot be trusted, every stop is held until you turn the mode on or off again.

**A time limit for the gate's checks.** The checks for one call have 50 seconds together, and 6 for a file edit. A call whose checks do not finish in that asks, or stays blocked where that is what you set.

**When its files cannot load.** If a file of Orchestra's own is missing or damaged (a half-finished update, a merge conflict where the plugin runs from a checkout), the gates cannot check everything, or anything: a check that can still be made still stops what it would stop, and every other call goes on, with a warning that says so. Repair or update the files; any session can. If the plugin itself is what is in the way, you can turn it off in a terminal with `claude plugin disable orchestra` and then restart open sessions (that they need a restart is assumed, not tested). Any other failure of a check stops the call and asks.

## Switch one part off

`digest.enabled` and `gatekeeper.enabled` (both `true` by default) turn Digest or Gatekeeper off on their own, in `<data folder>/settings.json` or `<project>/.claude/orchestra.json`. `/orchestra:info status` shows every threshold in force and where it comes from. All settings, with their reasons, are in [config/settings.default.json](config/settings.default.json). The measured result is in [REPORT.md](REPORT.md).

## Flavor

Flavor is a short, structured memory of how you like work done: UI, architecture, code style, process. Entries are one to three sentences, each a `rule` (always) or a `lean` (usually), kept in `<data folder>/flavor/` (`global.json`, `projects/<project key>.json`, `suggestions.json`; mode 0600). A project entry can override a global one or switch it off there. At a session start Orchestra gives the session a digest (rules first, within `flavor.max_chars`); with no entries, or `flavor.enabled` off, it prints nothing. The digest asks the session to record a correction with `orchestra.py flavor suggest`; a suggestion changes nothing until you `accept` it, and a dismissed one is not suggested again. Manage it with `orchestra.py flavor list | add | edit | rm | suggest | accept | dismiss | preview` (`--project` for this project's flavor, `--json` for `list` and `preview`). Entries never hold code or file contents.

`orchestra.py flavor import-memory [--root <dir>]` (or **Import from Claude memory** on the Flavor tab) reads the `feedback` and `user` notes under `<root>/projects/*/memory/` (root default `~/.claude`) and queues each as a pending suggestion for you to accept or dismiss; notes already known are skipped. The memory files are only read, never changed.

## Switch it off

- For one session: start Claude Code with `ORCHESTRA=off` in the environment, for example `ORCHESTRA=off claude`.
- Until changed: put `{"enabled": false}` in `settings.json` in the data folder (`/orchestra:info status` shows where it is).
- Completely: `claude plugin disable orchestra@orchestra-local --scope local`.

## Settings

A wrong setting costs only itself: a project's falls back to your own value, else the default; a file that is not a JSON object is skipped whole. You are told once a session, and again if the file changes and is still wrong; `/orchestra:info status` and the Settings page show it until it is fixed. A paid run does not start while a spending limit is wrong, unless it is given `--max-usd`.

`/orchestra:create settings` opens the app at its Settings page, with every setting in groups (switches, read gate, Digest, output filter, playbook, conductor, status line names, display, tuning): switches for on/off, number fields, model and choice menus and text fields, each with what it does. In the desktop app it opens in Claude's browser pane; in a terminal, in your browser. Each setting shows its value in force and where it comes from. **Save to** picks the file for all projects or for this project. **Remove the … value** drops that file's own value, and **Save** writes every change at once. A value of the wrong kind, such as text in a number field, is refused, and nothing is saved. Changes apply on the next tool call; the status line picks up new names within 5 seconds. The two playbook model settings are shown for reference only, because the agent files name those models' families (see [Which model each family means](#which-model-each-family-means)). The page is served by `scripts/page_server.py`, which the mod starts on `127.0.0.1` at the app's short address (see [The app](#the-app)); it saves through the same checks as `orchestra.py settings`. If the mod isn't loaded, the same command prints the settings as text.

Every setting, with its default and what it does, is in [config/settings.default.json](config/settings.default.json). You can also override them by hand with flat `{"key": value}` pairs in:

- `<data folder>/settings.json` for all projects
- `<project>/.claude/orchestra.json` for one project

## Layout

| Path | Holds |
| --- | --- |
| `.claude-plugin/plugin.json` | Plugin manifest |
| `.claude-plugin/marketplace.json` | Local marketplace entry for installing from this folder |
| `skills/` | The three slash commands (`conduct`, `create`, `info`, each a router with `references/`), the hidden skills (`build`, `port`, `routines`, `run`) |
| `hooks/` | Gatekeeper hooks (Task 04), and the mod (`register.tsx`): status line, the **◆ Orchestra** button (the shared button row), and starting the settings page |
| `src/` | The mod's pure logic: `statusline.ts`, `mobile.ts`, `settings.ts`, `oldnames.ts` |
| `scripts/` | Local scripts: settings, ledger, cache, controller, the settings page's server, and the job pack engine (`orchestra_core/packs.py`: `pack-start`, `pack-wait` and `pack-stop`: agents in parallel, a sign-in check, `cost_usd` in the result; nothing calls it yet, see `docs/job-packs-design.md`). A session start writes `<hub>/engine.json`. Flavor's store, digest and suggestions are `orchestra_core/flavor.py`. No model calls. |
| `app/` | The app's source (React 19 + TypeScript, built by Vite into the committed `app/dist/`) |
| `app/vendor/ink/` | Ink's tokens and components, copied by `node Ink/scripts/sync.mjs Plugins/orchestra/app`; never edited by hand |
| `vendor/ink-mod/` | Ink's shared button row (`buttonRow.tsx`), copied by `node Ink/scripts/sync.mjs --mod Plugins/orchestra`; never edited by hand |
| `assets/` | The conductor's brief. |
| `config/` | Default settings |
| `tests/` | Unit tests: `python3 -m unittest discover -s tests`; the mod's: `claude plugin test .` |
| `bench/` | Benchmark tasks on a pinned llama.cpp copy, with acceptance checks and `run.sh` to measure a run |
| `NOTES.md` | Build notes: what was read and decided |

Data (run records, digest cache, logs) lives outside the repository in Claude Code's plugin data folder, `~/.claude/plugins/data/orchestra-orchestra-local/`.

**Project key.** From 0.11.0 each new event, playbook run state and run record carries a `project_key` beside the `project` path (old records are not changed). The key names the repository, not the folder: two clones or worktrees with one `origin` remote share it, and a fork has its own. It is worked out by `scripts/orchestra_core/project_key.py`, a copy of `Shared/projects/project_key.py` (see `Shared/projects/README.md`), which reads git's files and runs no command.

**Registry.** Orchestra writes `~/.claude/hub/projects/<key>/orchestra.json` (the folder beside `plugins/`, or `CLAUDE_HUB_DIR`) at the first event in a project, when a playbook run starts or ends, and on `record`. It holds the project's key, name, remote and folders, when it was first and last used, and two counts (playbook runs and measured runs in this data folder). Never job text, code or file contents. It stays on this machine, mode 0600. Nothing is written when the data folder is not under `plugins/data/` and `CLAUDE_HUB_DIR` is unset.
