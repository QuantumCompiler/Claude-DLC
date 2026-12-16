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
Plugins/<id>/
  .claude-plugin/{plugin.json, marketplace.json}
  persona.json                   what the engine needs to know (below)
  skills/{create,info,<verb>}/   the three visible commands; anything else user-invocable: false
  routines/*.toml                the persona's own routines
  review-skills/ or job-skills/  the skills its routines name
  scripts/<id>.py                one entry point, with `run` (below)
  app/ or assets/                any UI: Ink only
  tests/
```

Python 3, standard library only, as the three plugins are today. A project's own routines and skills go in
`<project>/.claude/<id>/routines` and `skills`; the user's in the plugin's data folder; a project's wins over the user's,
which wins over the plugin's.

### `persona.json`

```json
{
  "schema": 1,
  "id": "design",
  "title": "Design",
  "verb": "review",
  "run": "scripts/design.py",
  "routines": {"ui-spec": "Writes a ticket's design section", "ui-review": "Reviews a built screen"},
  "gates": ["ui-review"],
  "owns": ["docs/design/**"]
}
```

The engine reads nothing else of another plugin. It finds personas among the installed plugins (as it finds
counsel-review today) and runs only those the user has switched on (`personas.enabled`), because running one executes its
script.

### `run`: the one call between personas

```
python3 <plugin>/scripts/<id>.py run --routine <name> --repo <root> [--input <file.json>] [--model m] [--session-id u]
```

It waits, and prints one JSON object:

```json
{"status": "pass | fail | needs_user", "outputs": ["docs/design/42.md"], "findings": [], "questions": [],
 "session_ids": ["..."], "cost_usd": null, "summary": "..."}
```

This is counsel-review's `gate` command, generalised. Counsel Review adds `run` as another name for `gate` and keeps
`gate`; `review_gate = "counsel-review <routine>"` keeps working.

A persona with no runner of its own writes its routines as **flows** (next section) and `run` hands them to
Orchestra. A persona must not be required to have Orchestra for its own verb: its skill can carry the steps out in the
session, as Counsel Review's does. Orchestra adds cheap staged running and nesting.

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

Ink only, vendored into the plugin with `Ink/scripts/sync.mjs` and its hash check, as Orchestra does. `Ink/server` and
`Ink/mod` (planned in [ink-design](ink-design.md)) come before a second new persona with a UI, so the page server and
mod are not written a fourth time.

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
| `run = "<persona>:<routine>"` | Calls that persona's `run`. A flow there may run more flows: this is the sub-routine tree |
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

## Whether the engine splits from the EM persona

**Not now.** Orchestra is both, and one repository with three plugins costs less than a fourth package with a version
to keep in step. The boundary is drawn now so a split stays cheap: other personas reach the engine only through
`run` and routine files, never `orchestra_core` imports.

Split when any one of these is true:

- someone wants a persona's flows without installing Orchestra's build and cost features;
- a change to Orchestra's build side breaks another persona's runs a second time;
- the engine's settings and pages (flows, runs, ledger) no longer fit beside the EM's in one app without confusing;
- a second program has to copy part of `orchestra_core` to work.

The split would then follow Ink: an `Engine/` source folder vendored into each plugin with a hash check, not a plugin
that other plugins depend on.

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

**Product.** It is the front of the line: without it the tickets every other persona reads are written by hand. It
needs no UI and no nesting to be useful, and it tests the contract on the smallest surface. Design depends on Ink
maturing and on a UI to review; Program is already being built as Project Atlas.

## Step plan

Each step is one `/orchestra:build` job or a few, ships on its own, and waits on what is listed.

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| 1 | project-atlas | The `files` source and `check` (underway); `## Design` in its checks and page | |
| 2 | product | Plugin with `create`, `info`, `spec`; routines `idea-to-spec` and `spec-to-tickets` run in the session; no engine change | 1 |
| 3 | orchestra | `persona.json` discovery, `personas.enabled`, the `run` contract; `review_gate` for any persona | |
| 4 | counsel-review | `run` as a name for `gate`, `persona.json` | 3 |
| 5 | orchestra | Runs keyed by run id; `flow` routines with `run`, `agent`, `check`, `ask`; limits; the cost tree | 3 |
| 6 | product, orchestra | `run` for product; an `orchestra:ticket` flow; the first end-to-end flow, idea to publish | 2, 4, 5 |
| 7 | Ink | `Ink/server`, `Ink/mod` | |
| 8 | design | The Design persona and its UI gate | 5, 7 |
| 9 | orchestra | `persona` and `units` in conduct routines | 3 |

## Not verified

- That a headless step can carry everything a persona's in-session skill does; counsel-review's gate shows it for one.
- The cost and time of a deep flow. Step 6 measures it before limits are settled.
- That `## Design` passes the atlas's page rendering unchanged.

## Decisions for the user

1. **New plugin names:** `product` and `design` (recommended: plain role names) or company-style names.
2. **First persona:** Product (recommended) or Design.
3. **Do personas need Orchestra?** Each works alone for its verb, and Orchestra adds cheap runs and nesting
   (recommended), or Orchestra is required and personas ship only routines.
4. **Flow limits:** depth 3 and a per-run dollar budget, stopping the run when spent (recommended), or depth only.
5. **Engine split:** later, on the triggers above (recommended), or now.
6. **Where the user approves:** a flow stops to ask before building the tickets it wrote (recommended), or runs
   straight through under its budget.
