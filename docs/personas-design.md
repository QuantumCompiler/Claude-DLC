# Design: personas, a suite of agentic plugins that works like a company

Status: proposed. The decisions the user still has to make are [at the end](#decisions-for-the-user). Design only:
no plugin code changes with this document.

## Goal

Several plugins, each one role in a small software company, that hand work to each other through the project's own
files: an idea becomes a spec, a spec becomes tickets, tickets get built, builds get reviewed, and status is published.
Each role runs routines, and a routine can call another role's routine.

**The direction, accepted by the user:** separate plugins per persona. Orchestra is the engine they run on (staged
agents on cheaper models, routines and skills, nested sessions, the ledger, gates), not their home. A persona plugs in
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
| Orchestra | A declared dependency | Optional: it works alone |
| Example | Product, Design | Counsel Review, through `review_gate`; Project Atlas, its builder and gate |

A persona is a content plugin unless it needs code Orchestra should not hold: Counsel Review's hunter, reviewers and
app, or Atlas's page builder. A content plugin may still ship scripts that its checks run.

`plugin.json` takes a `dependencies` list, and `claude plugin validate` accepts `"orchestra@orchestra-local"` in it.
Every plugin here is its own marketplace, so the depending one also has to allow Orchestra's
(`allowCrossMarketplaceDependenciesOn` in its `marketplace.json`). An install across the two is not tested yet.

## The persona map

| Persona | Plugin (id) | Job | Reads | Writes | Verb | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Product Manager | `product` (new) | Ideas into specs, tickets and acceptance criteria | Ideas, SPEC, ROADMAP, the queue, MILESTONES | SPEC, ROADMAP, ticket files (header and body) | `/product:spec` | to build |
| Program Manager | `project-atlas` | Roadmaps, releases, cross-project status, the Library | The queue, releases, documents, git | `releases.md`, the atlas, the Library | `/project-atlas:publish` | being built |
| Design | `design` (new) | Design specs and reviews; maybe a UI gate | Tickets, Ink, the app | A ticket's `## Design` section, design docs, gate findings | `/design:review` | later |
| Engineering Manager | `orchestra` | Assigns work to cheaper engineers, runs builds and conductors | Tickets, build routines and skills | Code; a ticket's flags, comments and close | `/orchestra:conduct` | ships |
| Staff and Principal reviewer | `counsel-review` | Reviews changes | The diff, tickets, review routines | Findings, the report, PR comments | `/counsel-review:run` | ships |

Names (`product`, `design`) and the two new verbs are proposals. One persona is one plugin, and each keeps the three
commands of [plugin-commands-design](plugin-commands-design.md).

A day in the company:

```
idea → product (spec, tickets) → design (design section) → orchestra (build) → counsel-review (gate)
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
  agents/                           agent prompts, where a stage needs its own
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
| Code, `MILESTONES.md`, a ticket's flags and close | orchestra |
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
run = "orchestra:ticket"              # a flow of its own: build, then gate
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

## The later split: a core, with EM as one persona on it

Today Orchestra is both the engine and the Engineering Manager. The split would make the engine a plugin of its own
(a core: runner, stages, gates, ledger, conductor, flows, its app) and turn Engineering Manager into a content plugin
on it like the rest. The core stays one installed plugin that others depend on; it is never copied into them.

**Not now.** The boundary is drawn now so the split stays cheap: personas reach the engine only through routine
files, `persona.json` and `run`, never `orchestra_core` imports.

**What triggers it.** Any one of:

- the user wants a persona without EM's build features and commands installed;
- a change made for EM breaks another persona's runs a second time;
- the engine's settings and pages (flows, runs, ledger) no longer fit beside EM's in one app without confusing;
- a second persona needs an engine change that only makes sense if it is not about code.

**What it costs.**

| Cost | Detail |
| --- | --- |
| A new plugin and a version contract | Every content plugin depends on the core's version; an engine change means releasing in order |
| Every persona's manifest | `dependencies` moves from `orchestra` to the core |
| User data | The ledger, runs, settings and routines in Orchestra's data folder move to the core's, once, without loss |
| Names | `/orchestra:conduct`, `review_gate`, agent names and `.claude/orchestra/` are in projects and briefs: keep them or answer the old ones for two releases |
| Code and tests | `orchestra_core`, the mod and the app are divided, and each half tested alone |

The cheapest time is after two content plugins exist, when what they share is known, and before outside users
depend on the names.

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
| orchestra | `in-progress`, `in-review`; a comment naming the commit; `state: closed` | The acceptance criteria |
| counsel-review | Nothing directly: the build adds a comment with the review's run id and verdict | |
| project-atlas | Nothing in tickets: it reads them and keeps `releases.md` | |

Every writer re-reads the file, edits it, and runs the check (`atlas.py check`), as Sovereign's rules say. A project
without Project Atlas can still keep the files; the check needs the plugin. GitHub and Jira queues stay readable by the
atlas, but personas write tickets only to the `files` source at first.

A flow passes tickets as their numbers, so `for_each = "spec.outputs"` is a list such as `[42, 43]`.

## Which persona first

**Product.** It is the front of the line: without it the tickets every other persona reads are written by hand. It is a
content plugin with no UI, and it can be built from what Orchestra already runs: writing a ticket file is a change to
the repository, so `spec-to-tickets` is a build routine (skills, then `atlas.py check` as its check). Orchestra only
has to learn to read routines from a dependent plugin. Design depends on Ink maturing and on a UI to review; Program is
already being built as Project Atlas.

## Step plan

Each step is one `/orchestra:build` job or a few, ships on its own, and waits on what is listed.

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| 1 | project-atlas | The `files` source and `check` (underway); `## Design` in its checks and page | |
| 2 | orchestra | `persona.json` discovery, `personas.enabled`, `<id>:<routine>` routines and skills from a persona plugin | |
| 3 | product | Content plugin: `create`, `info`, `spec`; build routines `idea-to-spec` and `spec-to-tickets`; test the cross-marketplace dependency install | 1, 2 |
| 4 | orchestra | The `run` contract; `review_gate` for any persona | 2 |
| 5 | counsel-review | `run` as a name for `gate`, `persona.json` | 4 |
| 6 | orchestra | Runs keyed by run id; `flow` routines with `run`, `agent`, `check`, `ask`; limits; the cost tree | 4 |
| 7 | orchestra, product | An `orchestra:ticket` flow; the first end-to-end flow, idea to publish | 3, 5, 6 |
| 8 | Ink | `Ink/server`, `Ink/mod` | |
| 9 | design | The Design persona and its UI gate | 6 |
| 10 | orchestra | `persona` and `units` in conduct routines | 2 |

## Not verified

- That a headless step can carry everything a persona's in-session skill does; counsel-review's gate shows it for one.
- The cost and time of a deep flow. Step 6 measures it before limits are settled.
- That `## Design` passes the atlas's page rendering unchanged.

## Decisions for the user

1. **New plugin names:** `product` and `design` (recommended: plain role names) or company-style names.
2. **First persona:** Product (recommended) or Design.
3. **Product as a content plugin:** it declares Orchestra as a dependency and Orchestra runs it (recommended), or it
   is a capability plugin that also works alone, with its own engine to write and keep.
4. **Flow limits:** depth 3 and a per-run dollar budget, stopping the run when spent (recommended), or depth only.
5. **Engine split:** later, on the triggers above (recommended), or now.
6. **Where the user approves:** a flow stops to ask before building the tickets it wrote (recommended), or runs
   straight through under its budget.
