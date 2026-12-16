# Design: personas, a suite of agentic plugins that works like a company

Status: decided, 2026-12-15, and revised the same day: **Foundry is Counsel Review renamed**, not a new plugin. One
question is still open, [where Digest's cache and hooks live](#decisions), and the revision raises
[two more](#decisions). Design only: no plugin code changes with this document.

## Goal

Several plugins, each one role in a small software company, that hand work to each other through the project's own
files: an idea becomes a spec, a spec becomes tickets, tickets get built, builds get reviewed, and status is published.
Each role runs routines, and a routine can call another role's routine.

**The direction, accepted by the user:** separate plugins per persona. Orchestra is the engine they run on (staged
agents on cheaper models, routines and skills, nested sessions, the ledger, gates) and the Engineering Manager, not the
home of other roles. Coding itself moves out of Orchestra into Foundry, which
begins as Counsel Review: [first it moves onto Orchestra](#step-a-orchestra-drives-counsel-review), then
[it is renamed and takes the code work](#step-b-the-rename-and-the-code-work). A persona plugs in
the way Counsel Review does through `review_gate`: it ships routines and skills, and Orchestra runs them.

**The main risk is coupling.** A persona never imports another's code or reads another's data folder. It talks only
through three things: **files in the project**, **routines run through one command contract**, and **gates**.

## What "Orchestra is the engine" means

**Other plugins plug into Orchestra. Its machinery is never copied into them.** No persona carries its own runner,
ledger or conductor. There are two ways to plug in.

| | Content plugin | Capability plugin |
| --- | --- | --- |
| Holds | Routines, skills and agent prompts | Its own engine, for work Orchestra's stages cannot do |
| Run by | Orchestra's runner, stages, gates and ledger | Itself; Orchestra calls it as a flow step or a build's gate |
| Orchestra | **Required**, a declared dependency | Optional: it works alone |
| Example | Foundry, Charter, Atelier | Project Atlas, its builder and gate |

A persona is a content plugin unless it needs code Orchestra should not hold, such as Atlas's page builder. A content
plugin may ship scripts its stages and checks run, and its own app. **Foundry is a content plugin in this sense, with
a lot of its own code**: Orchestra drives its models; its helper keeps the runs, checks the findings, and serves the
app and the forge. A content plugin without Orchestra, or with Orchestra off for the session, does no model work and
says so. **The dependency only points one way:** Orchestra never depends on a persona. The one exception is the
temporary stand-in for `/orchestra:build` ([below](#compatibility-for-two-releases)).

### Declaring the dependency

`plugin.json` takes a `dependencies` list, and `claude plugin validate` accepts `"orchestra@orchestra-local"` in it.
Every plugin here is its own marketplace, so the depending one also has to allow Orchestra's
(`allowCrossMarketplaceDependenciesOn` in its `marketplace.json`). Tested on 2026-12-15 (CLI 2.1.345, scratch plugins, a
throwaway config folder): **it works when that list is there and both marketplaces are added.** Also found:

- Without either, the install still reports success and the dependent plugin does not load.
- A dependency cannot be disabled from the CLI while a dependent is enabled. A settings file that turns it off anyway
  unloads the dependent, with no commands left to say why; `claude plugin list` says it.
- Orchestra's own off switch is not a plugin disable, so a dependent plugin has to check it.
- `claude plugin uninstall` without `--keep-data`, and `marketplace remove`, delete a plugin's data folder.

## The persona map

| Persona | Plugin (id) | Job | Reads | Writes | Verb | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Engineering Manager | `orchestra` (engine and EM) | Assigns work, runs routines and conductors, checks claims | Tickets, routines | Nothing of its own: the sessions it starts write | `/orchestra:conduct` | ships |
| Engineer, Staff and Principal reviewer | `foundry` (today `counsel-review`) | Builds, ports and reviews code; its reviewers stay **Counsel** | Tickets, the code, the diff, routines | Code, `MILESTONES.md`, ticket comments, findings, reports, PR comments | `/foundry:run` | steps A and B |
| Product Manager | `charter` (new) | Ideas into specs, tickets and acceptance criteria | Ideas, SPEC, ROADMAP, the queue, MILESTONES | SPEC, ROADMAP, ticket files | `/charter:spec` | to build |
| Program Manager | `project-atlas` | Roadmaps, releases, cross-project status, the Library | The queue, releases, documents, git | `releases.md`, the atlas, the Library | `/project-atlas:publish` | being built |
| Design | `atelier` (new) | Design specs and reviews; maybe a UI gate | Tickets, Ink, the app | A ticket's `## Design` section, design docs, gate findings | `/atelier:review` | later |

**Foundry is the engineering team:** the engineer and Counsel, the reviewers, in one plugin on Orchestra.

One persona is one plugin,
and each keeps the three commands of [plugin-commands-design](plugin-commands-design.md).

### Names

The user chose company-style names, in the spirit of Orchestra and Counsel Review. Each name is the plugin's id and
folder. The name Counsel Review stays for the review side: Foundry's reviewers are Counsel.

| Persona | Plugin | Commands | Why |
| --- | --- | --- | --- |
| Engineer and reviewers | **Foundry** (`foundry`) | `/foundry:create`, `info`, `run` | Where things are made to a drawing and tested before they leave |
| Product Manager | **Charter** (`charter`) | `/charter:create`, `info`, `spec` | A charter says what is to be built and what counts as done |
| Design | **Atelier** (`atelier`) | `/atelier:create`, `info`, `review` | A design studio where work is made and critiqued |

A day in the company:

```
idea → charter (spec, tickets) → atelier (design section) → foundry (build) → foundry (Counsel's gate)
                                                                      ↓
                                    project-atlas (publish status) ← ticket closed
```

Every arrow is a file in the repository or a routine step. No arrow is one plugin calling into another's code.

## The persona contract

### Layout

```
Plugins/<id>/                       a content plugin
  .claude-plugin/{plugin.json, marketplace.json}    plugin.json depends on orchestra
  persona.json                      what the engine needs to know (below)
  skills/{create,info,<verb>}/      the three visible commands; anything else user-invocable: false
  routines/*.toml                   the persona's routines
  build-skills/*.md                 the skills its routines name
  agents/                           its stage agents
  prompts/                          the text each stage is given
  scripts/                          only what its checks run
  tests/
```

A capability plugin adds its engine (`scripts/<id>.py` with `run`) and any UI. Scripts are Python 3, standard library
only, as today. A project's own routines and skills go in `<project>/.claude/orchestra/`, where Orchestra already
looks; a project's wins over the user's, which wins over a plugin's. A persona's routines are named `<id>:<routine>`,
so two personas cannot collide.

### `persona.json`

```json
{
  "schema": 1,
  "id": "atelier",
  "title": "Atelier",
  "verb": "review",
  "routines": {"ui-spec": "Writes a ticket's design section", "ui-review": "Reviews a built screen"},
  "gates": ["ui-review"],
  "owns": ["docs/design/**"]
}
```

A capability plugin adds `"run": "scripts/<id>.py"`. Orchestra reads this file and, for a content plugin, its
`routines/` and `build-skills/`, nothing else. It finds personas among the installed plugins (as it finds
Counsel Review today) and runs only those the user has switched on (`personas.enabled`).

### Job packs: how a content plugin feeds the stage machine

Orchestra's build stages stay generic; what each stage is told comes from the persona that owns the job. `persona.json`
declares it:

```json
{"jobs": {"build": {
  "agents": {"inventory": "inventory", "draft": "draft", "draft_strong": "draft-strong", "review": "review"},
  "prompts": "prompts/build",
  "check": "required"
}}}
```

The prompts are templates with named slots (the job, the files, the diff, the check's output, the review's issues). The
engine decides which stage and mode runs, fills the slots, guards that only its runs start these agents, and reads the
same reply formats as today. A build routine names a pack, such as `pack = "foundry:build"`; one that names none
uses `foundry:build` for two releases, so existing project routines keep working.

A persona's skill starts a run through a hidden Orchestra skill (`orchestra:run --pack … --routine …`), so it never
needs the path to Orchestra's scripts.

### `run`: the one call between personas

```
python3 <plugin>/scripts/<id>.py run --routine <name> --repo <root> [--input <file.json>] [--model m] [--session-id u]
```

It waits, and prints one JSON object:

```json
{"status": "pass | fail | needs_user", "outputs": ["docs/design/42.md"], "findings": [], "questions": [],
 "session_ids": ["..."], "cost_usd": null, "summary": "..."}
```

This is Counsel Review's `gate` command, generalised, and only capability plugins have it (Project Atlas's builder). A
content plugin has no `run`: Orchestra runs its routines itself. That includes Foundry's review gate after step A, so
`review_gate` names a persona and a routine, not a script.

### Files a persona owns

One writer per file or field. Anyone may read.

| File or field | Writer |
| --- | --- |
| `SPEC.md`, `ROADMAP.md` | charter |
| `tickets/<n>.md` header and body | charter creates; see [Tickets](#the-shared-ticket-file) for who changes what later |
| `releases.md` | project-atlas |
| Design documents, a ticket's `## Design` | atelier |
| Code, `MILESTONES.md`, a ticket's flags and close | foundry |
| Review runs and reports | foundry (its own data folder, plus a ticket comment through the build) |
| `.claude/<id>/` | that persona |

### UI

Ink only. A capability plugin with its own app vendors it with `Ink/scripts/sync.mjs` and its hash check, as Orchestra
does; `Ink/server` and `Ink/mod` (planned in [ink-design](ink-design.md)) come before another plugin writes a page
server and mod of its own. A content plugin has no app: its runs show in Orchestra's.

## Routines that nest

### A third kind of routine: `flow`

Today a routine is `build` (skills plus a check) or `conduct` (sessions). Add `flow`: ordered steps, each one of four
things.

```toml
name = "feature"
kind = "flow"
description = "An idea to a reviewed change"
budget_usd = 15

[[step]]
id = "spec"
run = "charter:idea-to-tickets"      # another persona's routine
input = { idea = "{idea}" }

[[step]]
id = "approve"
ask = "Build these tickets?"          # stops for the user
needs = ["spec"]

[[step]]
id = "design"
run = "atelier:ui-spec"
for_each = "spec.outputs"

[[step]]
id = "build"
run = "foundry:ticket"            # a flow of its own: build, then gate
for_each = "spec.outputs"

[[step]]
id = "publish"
run = "project-atlas:build"
```

| Step | Does |
| --- | --- |
| `run = "<persona>:<routine>"` | Runs that persona's routine: itself for a content plugin, through `run` for a capability plugin. A flow may run more flows: this is the sub-routine tree |
| `agent = "<skill>"`, `tier = "cheap\|strong"` | One headless agent following that skill |
| `check = [...]` | Commands; the first failure fails the step |
| `ask = "..."` | A question for the user |

The engine runs flows the way it runs one-turn builds today: a detached script starts each step's process and reads its
result. **Nesting is script recursion, never agents or sessions starting more agents or sessions**, so it does not
depend on how deep Claude Code lets agents go.

### What Orchestra needs for it

1. **Runs keyed by run id, not by session.** Today one session holds one playbook state, so a child run would replace
   its parent. Each run gets its own folder, `run_id` and `parent_id`.
2. **Limits, checked before anything runs.** The call graph is read from the routine files: a cycle is an error.
   Depth is at most 3 (`flows.max_depth`), steps at most 50 per root run, and `budget_usd` stops the tree before the
   next step once spent. A child cannot raise a limit of its parent.
3. **Questions.** A headless step cannot ask. It returns `needs_user` with its questions; the whole tree pauses with
   its state on disk; the session asks with the question tool (a nested session sends them to its conductor) and
   resumes.
4. **One writer at a time.** Steps run one after another. Running read-only steps side by side can come later.
5. **Failure.** A failed step fails the run unless it says `on_fail = "continue"`. A resumed run skips passed steps.
6. **Cost roll-up.** Every step records its headless session ids; the ledger prices them (it already does for runner
   stages and the gate) and reports the tree: each node's own cost and its subtree's. Runs in the app show as a tree.
7. **Gates** stay a property of build routines: `review_gate = "<persona> <routine>"` for any persona that lists the
   routine under `gates`.

### Conductors per persona

A conduct routine gains `persona = "design"` (the session is titled for it and builds with its routines) and a
`units` table giving each unit's persona and build routine, which also closes the gap
[`.claude/orchestra/projects.md`](../.claude/orchestra/projects.md) fills today. The one-level rule stays: a conductor
starts persona sessions; those sessions start none, and use flows for depth.

## Step A: Orchestra drives Counsel Review

Counsel Review becomes a plugin Orchestra drives, under the [persona contract](#the-persona-contract), still under its
own name. It starts after its React move, Orchestra 0.9.0 and the three-command rollout have landed.

### Who does what

Today the review skill has the session start a hunter, one reviewer per skill in parallel and a judge, around calls to
`counsel.py`; automatic and gate reviews are a headless session doing the same. After step A:

| Part | Today | After |
| --- | --- | --- |
| Order of stages, parallel reviewers, retries, limits, stopping | The review skill's prose | Orchestra's engine, from Counsel Review's `review` job pack |
| Starting agents | The session's Agent tool | Orchestra's runner, one headless stage each |
| Hunter, reviewer and judge prompts | `agents/counsel-*.md` | The same files, named by the pack |
| Models | Counsel Review's settings | The routine and settings, read by the pack; the engine applies them |
| Cost | Not tracked by Orchestra | In Orchestra's ledger, per run and stage |
| Review routines and skills, the store, finding checks, triage, report, posting, the inbox, automatic-review policy, the app, the MCP server | Its own code | **Unchanged, its own code** |

So the hunter, reviewers and judge stay Counsel Review's: their prompts, skills and file formats. Orchestra only
decides when each runs and counts what it cost. `counsel.py` commands (`start`, `check`, `render`, `judged`,
`cleanup`) become the pack's script steps.

```json
{"jobs": {"review": {
  "prepare": "counsel.py start",
  "stages": [
    {"id": "hunt",   "agent": "counsel-hunter",   "writes": "plan.json"},
    {"id": "review", "agent": "counsel-reviewer", "for_each": "plan.json:run", "also": "counsel-judge"},
    {"id": "check",  "run": "counsel.py check"}
  ],
  "finish": ["counsel.py render", "counsel.py cleanup"]
}}}
```

### What Orchestra needs

- **A pack that declares its own stages.** Build's stages are fixed today; `review` has different ones.
- **Parallel stages** (`for_each`), with a limit on how many run at once. Orchestra's runner runs one at a time.
- **Stage permissions from the pack.** Its runner starts a stage with `acceptEdits` and the agent's tools. A review
  stage must keep today's limits: read, git, `counsel.py`, and writes only in its run folder, everything else refused.
- **Runs keyed by run id**, not by session: an automatic review and a build can run at once.
- **A start with no session**, for the app, the inbox, automatic reviews and the MCP server.
- **The gate as a pack call.** `review_gate` runs the `review` job on the same engine, not a second Claude Code session.

Orchestra becomes **required**: `dependencies` in the plugin's manifest and the allow list in its marketplace. With
Orchestra missing, Counsel Review does not load at all; with Orchestra switched off, its app, reports and posting
still work and a new review says what to turn on.

**Done when:** the same sample change, routine and models give the same plan and comparable findings and cost before
and after, from the command, the app, an automatic review and Sovereign's gate.

## Step B: the rename, and the code work

`counsel-review` becomes `foundry`, and takes Orchestra's code parts. **Orchestra keeps the engine and the EM role**:
the staged runner, routines and skills, the check, review gates, conducting (nested sessions, verify, units), the
ledger and tune, the app, settings and status line. Its id and data folder do not change.

### Commands

`/foundry:create`, `/foundry:info` and `/foundry:run`. `run` asks **build or review** when the request does not say.
Its review side is what `/counsel-review:run` does; its build side is what `/orchestra:build` does.

### What leaves Orchestra, file by file (`Plugins/orchestra`)

| Files | Where | Note |
| --- | --- | --- |
| `agents/orchestra-inventory.md`, `orchestra-build.md`, `-build-strong.md`, `-build-review.md`, `-draft.md`, `-draft-strong.md`, `-review.md` | **Move** | Renamed to `inventory`, `build`, ... in Foundry |
| `agents/orchestra-digest.md`, `-digest-deep.md` | **Move** | The readers; step B2 |
| `skills/build`, `port`, `record`, `compare`, `digest` | **Move** | `build` and `port` become Foundry's `run`; `record` and `compare` hidden; `digest` in step B2 |
| `skills/conduct`, `cost`, `info`, `open`, `routines`, `settings`, `status`, `tune`, `why` | Stay | As the command rollout leaves them; `conduct` no longer offers "build one change here" |
| `scripts/orchestra_core/playbook.py` | **Split** | Stays: the stage machine, state, checks, rounds, gate verdict, report. Moves, as templates: `inventory_prompt`, `change_inventory_prompt`, `draft_prompt`, `change_draft_prompt`, `review_prompt`, `change_review_prompt`, `build_brief`, `build_change_brief`, `target_files` |
| `scripts/orchestra_core/runner.py` | Stays, changed | Agents and stages from packs; `run_gate` and `counsel_script` go once the gate is a pack call |
| `scripts/hook.py`, `hooks/hooks.json` | Stay, changed | Guard the packs' agent names; offer Digest only where its readers are installed |
| `scripts/orchestra_core/digest.py`, `gate.py` | Stay | The cache, read gate and output filter are hooks in the engine (decision 9) |
| `scripts/orchestra_core/conduct.py`, `assets/conduct-brief.md` | Stay, changed | Name the routine's pack instead of `orchestra:build` |
| `scripts/orchestra_core/routines.py`, `docs/routines-design.md` | Stay, changed | The `pack` key |
| `scripts/orchestra_core/{controller,events,ledger,phone,runs,settings,statusbar,views}.py`, `scripts/{orchestra,page_server,playbook_check,statusline}.py` | Stay | `orchestra.py` keeps `build-*` and `playbook-*` as engine commands |
| `app/`, `src/`, `types/`, `hooks/register.tsx` | Stay | The mod gains the old-name entries |
| `config/settings.default.json`, `rates.json` | Stay | Settings keys keep their names |
| `bench/` | **Move** | Port and code benchmarks; `digest-*` and `filter-logs` stay with the code they measure |
| `tests/` | Split | Engine tests run against a fake pack; prompt and agent tests move |
| `README.md`, `CHANGELOG.md`, `docs/counsel-gate-design.md`, `NOTES.md`, `REPORT.md` | Stay | README points to Foundry |

The folder `Plugins/counsel-review` becomes `Plugins/foundry`; `counsel.py`, `counsel_core` and the `counsel-*`
agents keep their names, since Counsel stays the review side's name and the paths are in people's allow rules.

### Data moves on first run

Foundry's data folder is `foundry-foundry-local`. On its first run it **copies** `counsel-review-counsel-review-local`
(reviews, routines, skills, settings, store, automatic-review policies, inbox, phone and app settings) into it, and
leaves the old folder untouched as the way back.

- It waits while a review is running; temporary worktrees are not copied, and kept clones and saved paths
  (`repos.json`, run state) are rewritten to the new folder.
- It copies once, marks both folders, and after that the old name writes nowhere: one writer.
- **The old folder must still exist.** Uninstalling `counsel-review` without `--keep-data`, or removing its
  marketplace, deletes it. `scripts/install.sh` uninstalls before it installs, without `--keep-data`: it has to be
  fixed before step B, and must never remove the old plugin's data. Removing the old plugin is the user's own step,
  after Foundry shows the reviews.

### Compatibility for two releases

| Old | How it keeps working |
| --- | --- |
| `/counsel-review`, `/counsel-review:<anything>`, `/cr` forms | Foundry's mod answers the typed names and hands them to the new commands, naming the new one |
| `/orchestra:build`, `port`, `record`, `compare` | A hidden Orchestra skill and its old-name table hand them to Foundry, or say to install it |
| `review_gate = "counsel-review <routine>"` (Sovereign, the routines here) | Orchestra reads `counsel-review` as `foundry`; the files change later, between releases |
| `counsel.py` and its path | Same name in Foundry; allow rules that name the old folder are asked for again |
| The `Counsel-Review-MCP` server and its `counsel_*` tools | Same server name and tool names; a small `mcp_server.py` stays at the old path and starts Foundry's, so a registration made with the old path still works |
| `Store/counsel-review` | **Stays where it is.** Installed copies fetch it from this repository's `main` by that path; Foundry reads the same store. A move would be its own step, later |
| The above-prompt button | Same button from Foundry, opening the same app; the old plugin is disabled after the move so there is only one |
| `COUNSEL_*` environment variables | Kept |

### A customised work copy

The user has a customised copy of Counsel Review at work. This repository knows nothing of it, so this is what would
hold, not what was checked:

- **It keeps working as it is.** It is its own copy, with its own data. Nothing here reaches it unless changes are
  pulled into it.
- **It keeps its store** as long as `Store/counsel-review` stays on `main` and new items do not require a newer plugin
  (`min-plugin`). Items written for Foundry should say so there.
- **Pulling later changes gets hard at step A** (Orchestra becomes required and the review flow moves into the engine)
  and harder at step B (the folder is renamed). If it must keep receiving fixes, or cannot install Orchestra, the
  moment to branch a maintained standalone version is before step A: see [decision 11](#decisions).

## The shared ticket file

The base is Project Atlas's `files` queue ([project-atlas-design](project-atlas-design.md), reader in
`Plugins/project-atlas/scripts/atlas_core/backlog.py`), which is Sovereign's: `tickets/<n>.md` and `releases.md`.

**The header does not change.** Its eleven keys (`number`, `title`, `type`, `priority`, `release`, `state`, `flags`,
`blocked_by`, `parent`, `created`, `closed`) are fixed, and the reader rejects any other key. Personas put what they
add in the **body**, in Sovereign's layout: the Description, Acceptance criteria, Constraints and Notes callouts; the
Evidence, Technical approach, Testing, Open questions and Decision log sections; `## Comments` last. Personas add one
optional section, `## Design`, before Testing, which the reader already accepts.

| Persona | Writes | Never |
| --- | --- | --- |
| charter | New tickets: header and whole body; answers moved from Open questions to the Decision log | Changes a ticket someone has `in-progress` |
| atelier | `## Design`; `[user]` rows in Open questions, with `needs-decision`; a comment | The header otherwise |
| foundry | `in-progress`, `in-review`; a comment naming the commit; `state: closed` | The acceptance criteria |
| foundry (Counsel) | Nothing directly: the build adds a comment with the review's run id and verdict | |
| project-atlas | Nothing in tickets: it reads them and keeps `releases.md` | |

Every writer re-reads the file, edits it, and runs the check (`atlas.py check`), as Sovereign's rules say. A project
without Project Atlas can still keep the files; the check needs the plugin. GitHub and Jira queues stay readable by the
atlas, but personas write tickets only to the `files` source at first.

A flow passes tickets as their numbers, so `for_each = "spec.outputs"` is a list such as `[42, 43]`.

## Order

**Counsel Review's React move, then step A, then step B.** Step A proves the contract on a plugin that already works,
and step B then moves code into a plugin that is already on the engine. **Charter is the first new persona** after that:
without it the tickets every other persona reads are written by hand.

## Step plan

Each step is one build job or a few, ships on its own, and waits on what is listed.

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| 0 | (scratch) | The two-marketplace dependency install. **Done**, 2026-12-15 | |
| 0a | install.sh | Keep plugin data across a reinstall | decision 10 |
| — | counsel-review, orchestra | The React move; Orchestra 0.9.0; the command rollout | |
| A1 | orchestra | Job packs with their own stages, parallel stages, pack permissions, runs by id, a start with no session; build runs on its own pack unchanged | the line above |
| A2 | counsel-review | The `review` pack; depends on Orchestra; command, app and automatic reviews run on the engine | A1 |
| A3 | orchestra, counsel-review | `review_gate` runs the pack | A2 |
| B1 | foundry, orchestra | The rename, the data move, old names; the build pack and code skills arrive, all but `digest` | A3, 0a |
| B2 | orchestra, foundry | **Ask the user where Digest's cache and hooks live**, then move `digest` and its readers | B1, the answer |
| 2 | orchestra | `persona.json` discovery, `personas.enabled`, `<id>:<routine>` from any persona plugin | B1 |
| 3 | project-atlas | The `files` source and `check` (underway); `## Design` in its checks and page | |
| 4 | charter | Content plugin: `create`, `info`, `spec`; its pack; `idea-to-spec` and `spec-to-tickets` | 2, 3 |
| 5 | orchestra, project-atlas | The `run` contract for capability plugins | 2 |
| 6 | orchestra | `flow` routines; limits; the cost tree | 5 |
| 7 | orchestra, charter | The first end-to-end flow, idea to publish | 4, 6 |
| 8 | Ink | `Ink/server`, `Ink/mod` | |
| 9 | atelier | The Atelier persona and its UI gate | 6 |
| 10 | orchestra | `persona` and `units` in conduct routines | 2 |

Separately, between releases: Sovereign moves to the new names, on the user's yes.

## Not verified

- That a headless step can carry everything a persona's in-session skill does; Counsel Review's gate shows it for one.
- The cost and time of a deep flow. Step 6 measures it before limits are settled.
- That `## Design` passes the atlas's page rendering unchanged.
- That the stage prompts can become templates without changing what the agents are told; step B1 compares them.
- That a review run by the engine, stage by stage, finds what one run by a session finds; step A2 compares them.
- What the work copy of Counsel Review has changed.

## Decisions

Made by the user, 2026-12-15.

1. **Company-style names:** Foundry (engineering), Charter (product), Atelier (design).
2. **Charter is the first new persona.**
3. **Personas need Orchestra installed.**
4. **Flows are limited to depth 3 and a dollar budget per run.**
5. **Coding leaves Orchestra first, into Foundry, and Foundry is Counsel Review renamed:** React move, then Orchestra
   drives Counsel Review, then the rename and the code work. The review side keeps the name Counsel.
6. **A flow that writes tickets stops and asks** before they are built.
7. **One verb:** `/foundry:run`, which asks build or review.
8. **Data moves on first run**, and old names keep working for two releases.

Open:

- **9. Digest.** The user asked to be asked again. Its reader agents and skill move to Foundry
  either way. The cache and hooks stay in Orchestra with the read gate and output filter (recommended), or move too.
  Answer before step B2.
- **10. Keeping plugin data on reinstall.** Fix `scripts/install.sh` to pass `--keep-data` (recommended), before any
  rename, or leave it.
- **11. The work copy.** Do nothing now and port fixes to it by hand (recommended until it is known what it needs),
  or keep a standalone Counsel Review branch that still receives fixes, or bring its changes into this repository
  before step A so they survive the move.
