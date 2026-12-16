# Design: personas, a suite of agentic plugins that works like a company

Status: proposed. Still open: [the plugins' names](#open-names) and merging this design. The other decisions are recorded
[at the end](#decisions). Design only: no plugin code changes with this document.

## Goal

Several plugins, each one role in a small software company, that hand work to each other through the project's own
files: an idea becomes a spec, a spec becomes tickets, tickets get built, builds get reviewed, and status is published.
Each role runs routines, and a routine can call another role's routine.

**The direction, accepted by the user:** separate plugins per persona. Orchestra is the engine they run on (staged
agents on cheaper models, routines and skills, nested sessions, the ledger, gates) and the Engineering Manager, not the
home of other roles. Coding itself moves out into its own plugin, [the first step](#step-1-splitting-coding-out-of-orchestra). A persona plugs in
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
| Example | Engineering, Product, Design | Counsel Review, through `review_gate`; Project Atlas, its builder and gate |

A persona is a content plugin unless it needs code Orchestra should not hold: Counsel Review's hunter, reviewers and
app, or Atlas's page builder. A content plugin may still ship scripts that its checks run. A content plugin without
Orchestra, or with Orchestra off for the session, does nothing and says so. **The dependency only points one way:**
Orchestra never depends on a persona. The one exception is the temporary stand-in for `/orchestra:build`
([below](#old-names)).

### Declaring the dependency

`plugin.json` takes a `dependencies` list, and `claude plugin validate` accepts `"orchestra@orchestra-local"` in it.
Every plugin here is its own marketplace, so the depending one also has to allow Orchestra's
(`allowCrossMarketplaceDependenciesOn` in its `marketplace.json`). An install across the two is not tested yet, and is the first thing step 1
checks.

## The persona map

| Persona | Plugin (id) | Job | Reads | Writes | Verb | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Engineering Manager | `orchestra` (engine and EM) | Assigns work, runs routines and conductors, checks claims | Tickets, routines | Nothing of its own: the sessions it starts write | `/orchestra:conduct` | ships |
| Engineer | `engineering` (new, from Orchestra) | Builds and ports code | Tickets, the code | Code, `MILESTONES.md`, commit comments on tickets | `/engineering:build` | step 1 |
| Staff and Principal reviewer | `counsel-review` | Reviews changes | The diff, tickets, review routines | Findings, the report, PR comments | `/counsel-review:run` | ships |
| Product Manager | `product` (new) | Ideas into specs, tickets and acceptance criteria | Ideas, SPEC, ROADMAP, the queue, MILESTONES | SPEC, ROADMAP, ticket files | `/product:spec` | to build |
| Program Manager | `project-atlas` | Roadmaps, releases, cross-project status, the Library | The queue, releases, documents, git | `releases.md`, the atlas, the Library | `/project-atlas:publish` | being built |
| Design | `design` (new) | Design specs and reviews; maybe a UI gate | Tickets, Ink, the app | A ticket's `## Design` section, design docs, gate findings | `/design:review` | later |

**The engineering team** is the Engineer plugin plus Counsel Review: it works with Orchestra from the first day.

`engineering`, `product` and `design` stand in for [names still to be chosen](#open-names). One persona is one plugin,
and each keeps the three commands of [plugin-commands-design](plugin-commands-design.md).

### Open: names

The user wants company-style names, in the spirit of Orchestra and Counsel Review. The name sets the plugin's id and
folder, so the Engineer's is chosen before step 1b and Product's before step 4.

| Persona | Name | Commands | Why |
| --- | --- | --- | --- |
| Engineer | **Foundry** (recommended) | `/foundry:build` | Where things are made to a drawing and tested before they leave |
| | Shipwright | `/shipwright:build` | The builder of the thing that ships |
| | Workshop | `/workshop:build` | The bench where the hands-on work is done; plain |
| | Guild | `/guild:build` | A body of skilled makers, named like Counsel Review's counsel |
| Product | **Charter** (recommended) | `/charter:spec` | A charter says what is to be built and what counts as done |
| | Libretto | `/libretto:spec` | Orchestra's own world: the text the performance follows |
| | Commission | `/commission:spec` | A commission states the work, its terms and what counts as delivered |
| | Brief Room (`brief-room`) | `/brief-room:spec` | Where the team is briefed before work; named like Counsel Review |
| Design | **Atelier** (recommended) | `/atelier:review` | A design studio where work is made and critiqued |
| | Studio Review (`studio-review`) | `/studio-review:review` | Named like Counsel Review: who, and what they do |
| | Maquette | `/maquette:review` | The scale model made before the real thing |
| | Drafting Table (`draft-table`) | `/draft-table:review` | Where a design is drawn before it is built |

A day in the company:

```
idea → product (spec, tickets) → design (design section) → engineering (build) → counsel-review (gate)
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
  "id": "design",
  "title": "Design",
  "verb": "review",
  "routines": {"ui-spec": "Writes a ticket's design section", "ui-review": "Reviews a built screen"},
  "gates": ["ui-review"],
  "owns": ["docs/design/**"]
}
```

A capability plugin adds `"run": "scripts/<id>.py"`. Orchestra reads this file and, for a content plugin, its
`routines/` and `build-skills/`, nothing else. It finds personas among the installed plugins (as it finds
counsel-review today) and runs only those the user has switched on (`personas.enabled`).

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
same reply formats as today. A build routine names a pack, such as `pack = "engineering:build"`; one that names none
uses `engineering:build` for two releases, so existing project routines keep working.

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

This is counsel-review's `gate` command, generalised, and only capability plugins have it. Counsel Review adds `run`
as another name for `gate` and keeps `gate`; `review_gate = "counsel-review <routine>"` keeps working. A content
plugin has no `run`: Orchestra runs its routines itself.

### Files a persona owns

One writer per file or field. Anyone may read.

| File or field | Writer |
| --- | --- |
| `SPEC.md`, `ROADMAP.md` | product |
| `tickets/<n>.md` header and body | product creates; see [Tickets](#the-shared-ticket-file) for who changes what later |
| `releases.md` | project-atlas |
| Design documents, a ticket's `## Design` | design |
| Code, `MILESTONES.md`, a ticket's flags and close | engineering |
| Review runs and reports | counsel-review (its own data folder, plus a ticket comment through the build) |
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
run = "product:idea-to-tickets"      # another persona's routine
input = { idea = "{idea}" }

[[step]]
id = "approve"
ask = "Build these tickets?"          # stops for the user
needs = ["spec"]

[[step]]
id = "design"
run = "design:ui-spec"
for_each = "spec.outputs"

[[step]]
id = "build"
run = "engineering:ticket"            # a flow of its own: build, then gate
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

## Step 1: splitting coding out of Orchestra

Today Orchestra is the engine, the Engineering Manager and the engineer. Step 1 moves the engineer into a new content
plugin, called `engineering` here until it is named. **Orchestra keeps the engine and the EM role**: the staged runner,
routines and skills, the check, review gates, conducting (nested sessions, verify, units), the ledger and tune, the app,
settings and status line. The plugin keeps its id and data folder, so **no user data moves**.

It starts after Orchestra 0.9.0 and the three-command rollout have landed.

### First: the dependency install

Before any code moves, a throwaway plugin in its own local marketplace, depending on `orchestra@orchestra-local`, is
installed the way `scripts/install.sh` installs, then updated and removed. If the dependency does not resolve across
marketplaces, stop: the fallback (one marketplace for both) is the user's call.

### File by file (`Plugins/orchestra`)

| Files | Where | Note |
| --- | --- | --- |
| `agents/orchestra-inventory.md`, `orchestra-build.md`, `-build-strong.md`, `-build-review.md`, `-draft.md`, `-draft-strong.md`, `-review.md` | **Move** | Renamed to `inventory`, `build`, ... in the new plugin |
| `agents/orchestra-digest.md`, `-digest-deep.md` | **Move** | The readers |
| `skills/build`, `port`, `record`, `compare`, `digest` | **Move** | `build` becomes the new plugin's visible verb |
| `skills/conduct`, `cost`, `info`, `open`, `routines`, `settings`, `status`, `tune`, `why` | Stay | As the command rollout leaves them; `conduct` no longer offers "build one change here" |
| `scripts/orchestra_core/playbook.py` | **Split** | Stays: the stage machine, state, checks, rounds, gate verdict, report. Moves, as templates: `inventory_prompt`, `change_inventory_prompt`, `draft_prompt`, `change_draft_prompt`, `review_prompt`, `change_review_prompt`, `build_brief`, `build_change_brief`, `target_files` |
| `scripts/orchestra_core/runner.py` | Stays, changed | Finds agent files through the pack, not its own folder |
| `scripts/hook.py`, `hooks/hooks.json` | Stay, changed | Guard the packs' agent names; offer Digest only where its readers are installed |
| `scripts/orchestra_core/digest.py`, `gate.py` | Stay | The cache, read gate and output filter are hooks in the engine (decision 7) |
| `scripts/orchestra_core/conduct.py`, `assets/conduct-brief.md` | Stay, changed | Name the routine's pack instead of `orchestra:build` |
| `scripts/orchestra_core/routines.py`, `docs/routines-design.md` | Stay, changed | The `pack` key |
| `scripts/orchestra_core/{controller,events,ledger,phone,runs,settings,statusbar,views}.py`, `scripts/{orchestra,page_server,playbook_check,statusline}.py` | Stay | `orchestra.py` keeps `build-*` and `playbook-*` as engine commands |
| `app/`, `src/`, `types/`, `hooks/register.tsx` | Stay | The mod gains the old-name entries; the app's text names the new commands |
| `config/settings.default.json`, `rates.json` | Stay | Settings keys keep their names |
| `bench/` | **Move** | Port and code benchmarks; `digest-*` and `filter-logs` stay with the code they measure |
| `tests/` | Split | Engine tests run against a fake pack; prompt and agent tests move |
| `README.md`, `CHANGELOG.md`, `docs/counsel-gate-design.md`, `NOTES.md`, `REPORT.md` | Stay | README points to the new plugin |

The new plugin also gets its own manifests, `persona.json`, `create` and `info`, a build routine for this repository and
its own row in `.claude/orchestra/projects.md`.

### Old names

For two releases, `/orchestra:build`, `port`, `record` and `compare` keep working: a hidden Orchestra skill and the
mod's old-name table hand them to the new plugin, and say to install it if it is missing. Agent names in old records are
read as before.

### Sovereign

Its routines in `.claude/orchestra/` do not change. Its release skill and conductor tasks say `orchestra:build`, which
keeps working through the stand-in. **Moving Sovereign to the new names is a task of its own, between releases, on the
user's yes**, after step 1 has built something real here.

### Done when

The same build, on a sample repository, with the same rules file, passes before and after with the same stages and a
comparable cost; a Counsel Review gate run passes; a conductor session builds one item through the new plugin; and
`/orchestra:build` typed still works.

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
| product | New tickets: header and whole body; answers moved from Open questions to the Decision log | Changes a ticket someone has `in-progress` |
| design | `## Design`; `[user]` rows in Open questions, with `needs-decision`; a comment | The header otherwise |
| engineering | `in-progress`, `in-review`; a comment naming the commit; `state: closed` | The acceptance criteria |
| counsel-review | Nothing directly: the build adds a comment with the review's run id and verdict | |
| project-atlas | Nothing in tickets: it reads them and keeps `releases.md` | |

Every writer re-reads the file, edits it, and runs the check (`atlas.py check`), as Sovereign's rules say. A project
without Project Atlas can still keep the files; the check needs the plugin. GitHub and Jira queues stay readable by the
atlas, but personas write tickets only to the `files` source at first.

A flow passes tickets as their numbers, so `for_each = "spec.outputs"` is a list such as `[42, 43]`.

## Order

**The split is first.** It proves the contract on code that already works, and leaves a second content plugin's worth of
knowledge about what packs need. **Product is the first new persona.** It is the front of the line: without it the
tickets every other persona reads are written by hand. It ships its own job pack for writing (writing a ticket file is a
change to the repository, checked by `atlas.py check`).

## Step plan

Each step is one `/orchestra:build` job or a few, ships on its own, and waits on what is listed.

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| 0 | (scratch) | The two-marketplace dependency install | Orchestra 0.9.0 and the command rollout |
| 1a | orchestra | Job packs: prompts and agents read from a pack; its own pack first, behaviour unchanged | 0 |
| 1b | engineering, orchestra | The new plugin takes the pack and the skills; old names stand in | 1a, its name |
| 2 | orchestra | `persona.json` discovery, `personas.enabled`, `<id>:<routine>` from any persona plugin | 1b |
| 3 | project-atlas | The `files` source and `check` (underway); `## Design` in its checks and page | |
| 4 | product | Content plugin: `create`, `info`, `spec`; its pack; `idea-to-spec` and `spec-to-tickets` | 2, 3, its name |
| 5 | orchestra, counsel-review | The `run` contract; `review_gate` for any persona; `run` as a name for `gate` | 2 |
| 6 | orchestra | Runs keyed by run id; `flow` routines; limits; the cost tree | 5 |
| 7 | orchestra, product | The first end-to-end flow, idea to publish | 4, 6 |
| 8 | Ink | `Ink/server`, `Ink/mod` | |
| 9 | design | The Design persona and its UI gate | 6 |
| 10 | orchestra | `persona` and `units` in conduct routines | 2 |

Separately, between releases: Sovereign moves to the new names.

## Not verified

- That a headless step can carry everything a persona's in-session skill does; counsel-review's gate shows it for one.
- The cost and time of a deep flow. Step 6 measures it before limits are settled.
- That `## Design` passes the atlas's page rendering unchanged.
- That the stage prompts can become templates without changing what the agents are told; step 1a compares them.

## Decisions

Made by the user, 2026-12-15.

1. **The new plugins get company-style names**, chosen from [the shortlist](#open-names). The names are still open.
2. **Product is the first new persona.**
3. **Personas need Orchestra installed.**
4. **Flows are limited to depth 3 and a dollar budget per run.**
5. **Split now:** coding moves out of Orchestra into its own plugin, as the first step.
6. **A flow that writes tickets stops and asks** before they are built.

Open:

7. **Where Digest's code lives.** Its reader agents and skill move to the engineering plugin; its cache and hooks, with
   the read gate and output filter, stay in Orchestra (recommended: one place for hooks, settings and `tune`), or move
   with them, giving a content plugin its own hooks and data.
