# Design: personas, a suite of agentic plugins that works like a company

Status: decided, 2026-12-15, and revised the same day, twice: **Foundry is Foundry renamed**, and **Charter is
Project Atlas renamed** (done: `Plugins/charter`), with the product work added. Digest's cache and hooks [stay in Orchestra](#decisions) (13). **Revised 2026-12-26:** a Product persona, Compass, takes the
product work and Charter becomes Program; Atelier grows and owns Ink ([product-and-atelier-design](product-and-atelier-design.md),
decisions 14 to 18). Design only: no plugin code
changes with this document.

## Goal

Several plugins, each one role in a small software company, that hand work to each other through the project's own
files: an idea becomes a spec, a spec becomes tickets, tickets get built, builds get reviewed, and status is published.
Each role runs routines, and a routine can call another role's routine.

**The direction, accepted by the user:** separate plugins per persona. Orchestra is the engine they run on (staged
agents on cheaper models, routines and skills, nested sessions, the ledger, gates) and the Engineering Manager, not the
home of other roles. Coding itself moves out of Orchestra into Foundry, which
begins as Foundry: [first it moves onto Orchestra](#step-a-orchestra-drives-counsel-review), then
[it is renamed and takes the code work](#step-b-the-rename-and-the-code-work). A persona plugs in
the way Foundry does through `review_gate`: it ships routines and skills, and Orchestra runs them.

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
| Example | Foundry, Charter, Atelier | None planned |

A content plugin may ship scripts its stages and checks run, and its own app. **Foundry and Charter are content plugins
with a lot of their own code.** Orchestra drives the models; Foundry's helper keeps the review runs, checks findings and
serves the app and the forge; Charter's builds the atlas and runs its publish gate. **So no capability plugin is left.**
The kind stays possible, and nothing is built for it until a plugin needs it. A content plugin without Orchestra, or with Orchestra off for the session, does no model work and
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
| Product Manager | `compass` (`Plugins/compass`) | What to build and why: research, strategy and roadmap, specs, launch and results | Ideas, feedback, research, the queue, releases, git | `SPEC.md`, `ROADMAP.md`, `docs/specs/**`, `docs/product/**` | `/compass:run` | built in `Plugins/compass` ([design](product-and-atelier-design.md)), with the [idea-to-results flow](product-and-atelier-design.md#the-company-flow-idea-to-results) |
| Program Manager | `charter` (`Plugins/charter`, was `project-atlas`) | Tickets, priorities and releases; builds and publishes the atlas, the Library and cross-project status | SPEC, ROADMAP, the queue, releases, MILESTONES, git, `docs/product/priorities.md` | Tickets (header, body, priority), `releases.md`, the atlas, the Library | `/charter:run` | renamed; atlas commands and Library built; button, Sovereign and the narrowing to Program to come |
| Design | `atelier` (`Plugins/atelier`) | Design specs, mockups, UX flows and reviews; the UI gate; owns Ink's design layers | Tickets, specs, Ink, the apps | A ticket's `## Design` section, `docs/design/**`, Ink's tokens, components and gallery | `/atelier:design` (was `review`) | ships; growth [designed](product-and-atelier-design.md) |

**Foundry is the engineering team:** the engineer and Counsel, the reviewers, in one plugin on Orchestra.

**Charter is Program, and Product is a separate persona** (decision 9, revised 2026-12-26): Compass decides what to build
and why, and Charter keeps the record and the atlas. One persona is one plugin, and each keeps the three commands of
[plugin-commands-design](plugin-commands-design.md).

### Names

The user chose company-style names, in the spirit of Orchestra and Foundry. Each name is the plugin's id and
folder. The name Foundry stays for the review side: Foundry's reviewers are Counsel.

| Persona | Plugin | Commands | Why |
| --- | --- | --- | --- |
| Engineer and reviewers | **Foundry** (`foundry`) | `/foundry:create`, `info`, `run` | Where things are made to a drawing and tested before they leave |
| Product Manager | **Compass** (`compass`) | `/compass:create`, `info`, `run` | Which way to go, and when you have drifted |
| Program Manager | **Charter** (`charter`) | `/charter:create`, `info`, `run` | A charter says what is to be built and what counts as done |
| Design | **Atelier** (`atelier`) | `/atelier:create`, `info`, `design` | A design studio where work is made and critiqued |

A day in the company:

```
idea → compass (research, strategy, spec) → charter (tickets) → atelier (design) → foundry (build) → foundry (Counsel's gate)
                                                                                           ↓
                                                        charter (publish the atlas) ← ticket closed
```

Every arrow is a file in the repository or a routine step. No arrow is one plugin calling into another's code.

## Charter: the Program Manager and the atlas

**Revised 2026-12-26:** Charter was both the Product Manager and the Program Manager. Product now belongs to **Compass**
([design](product-and-atelier-design.md)), which takes the spec work. The rest of this section describes Charter as it
is today; as Compass lands, the rows that say "specs" and "talks about the product" move there, and Charter keeps the
queue, the releases, the atlas and the Library.

One plugin holds both the conversation about the product and the record of it.

| Charter does | With |
| --- | --- |
| Talks about the product: ideas, scope, what matters next | The session, reading the queue, SPEC, ROADMAP and MILESTONES |
| Writes specs and tickets with acceptance criteria | A job pack on Orchestra; a flow stops and asks before tickets are built |
| Sets priorities and releases | A ticket's `priority` and `release`; `releases.md` |
| Builds the atlas and publishes it behind its gate | Today's builder and gate, moved as they are |
| Keeps the Library and cross-project status | Today's design, unchanged |

**The ticket files are Charter's own record.** Charter creates them and keeps their order and gates. Orchestra and
Foundry update them as they build: flags, comments, the commit, closing ([who writes what](#the-shared-ticket-file)).
The atlas then shows what happened, and Charter republishes it.

**Publishing stays in a session.** Only a session can call the artifact tools, so no headless stage and no flow step can
publish. A flow builds and checks the page, then hands back to the session to publish it.

[project-atlas-design](project-atlas-design.md) describes the atlas under Charter's names. The
page keeps the name **Project Atlas** and the Library stays the **Project Atlas Library**.

### The rename

**Done:** the plugin is `Plugins/charter`. It happened after the builder was matched to Sovereign's look and before the
publish gate, so nothing had to be carried over: no project had its config and Sovereign had not moved. A project's
config is `.claude/charter/atlas.json`, the script and builder kept their names, and the Orchestra routine is
`charter`. `/charter:create`, `info` and `run` are built, and so are the publish gate and the Library. Orchestra becomes a
dependency when the first job pack arrives.

## The persona contract

### Layout

```
Plugins/<id>/                       a content plugin
  .claude-plugin/{plugin.json, marketplace.json}    plugin.json depends on orchestra
  persona.json                      what the engine needs to know (below)
  skills/{create,info,<verb>}/      the three visible commands; anything else user-invocable: false
  routines/*.toml                   the persona's routines
  implementation-skills/*.md        the skills its routines name (build-skills/ is still read)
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
  "verb": "design",
  "routines": {"ui-spec": "Writes a ticket's design section", "ui-review": "Reviews a built screen"},
  "gates": ["ui-review"],
  "owns": ["docs/design/**"],
  "activities": {"ui-spec": {"word": "Designing"}, "ui-review": {"word": "Reviewing"}}
}
```

`activities` gives each job and routine the word Orchestra puts in a Drafter's title, with any extra `tools`
([nested-roles-design](nested-roles-design.md), "Titles"). A capability plugin would add `"run": "scripts/<id>.py"`. Orchestra reads this file and, for a content plugin, its
`routines/` and `implementation-skills/` (or `build-skills/`), nothing else. It finds personas among the installed plugins (as it finds
Foundry today) and runs only those the user has switched on (`personas.enabled`).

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
same reply formats as today. A build routine names a pack, such as `pack = "foundry:implement"` (`foundry:build` still works); one that names none
uses `foundry:implement` for two releases, so existing project routines keep working.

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

This is Foundry's `gate` command, generalised, for capability plugins, of which there are now none. **It is not
built until there is one.** A
content plugin has no `run`: Orchestra runs its routines itself. That includes Foundry's review gate after step A, so
`review_gate` names a persona and a routine, not a script.

### Files a persona owns

One writer per file or field. Anyone may read.

| File or field | Writer |
| --- | --- |
| `SPEC.md`, `ROADMAP.md`, `docs/specs/**`, `docs/product/**` | compass (revised 2026-12-26; charter until Compass lands) |
| `tickets/<n>.md` header and body, `priority`, `release` | charter creates; see [Tickets](#the-shared-ticket-file) for who changes what later |
| `releases.md`, the atlas, the Library | charter |
| Design documents, a ticket's `## Design`, `docs/design/**`, Ink's tokens, components and gallery (not a plugin's app) | atelier |
| Code, `MILESTONES.md`, a ticket's flags and close | foundry |
| Review runs and reports | foundry (its own data folder, plus a ticket comment through the build) |
| `.claude/<id>/` | that persona |

### Projects

Every persona names a project the same way and records that it worked there in a shared registry, which is how one
persona learns what another has touched without reading its files: [projects-design](projects-design.md).

### UI

[hub-design](hub-design.md) makes Orchestra's app the one place for every plugin's app.
Ink only. A capability plugin with its own app vendors it with `Ink/scripts/sync.mjs` and its hash check, as Orchestra
does; `Ink/server` and `Ink/mod` (planned in [ink-design](ink-design.md)) come before another plugin writes a page
server and mod of its own. A content plugin with no app of its own shows its runs in Orchestra's.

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
run = "charter:atlas"             # builds and checks; a session publishes
```

| Step | Does |
| --- | --- |
| `run = "<persona>:<routine>"` | Runs that persona's routine: itself for a content plugin, through `run` for a capability plugin. A flow may run more flows: this is the sub-routine tree |
| `agent = "<skill>"`, `tier = "cheap\|strong"` | One headless agent following that skill |
| `check = [...]` | Commands; the first failure fails the step |
| `ask = "..."` | A question for the user |

The engine runs flows the way it runs one-turn builds today: a detached script starts each step's process and reads its
result. **Flows nest by script recursion, never by agents or sessions starting more agents or sessions**, so they do
not depend on how deep Claude Code lets agents go.

Sessions are separate from flows. With `nest.enabled` on there are three levels of them: the Conductor, a Lead per
plugin, and the Lead's Drafters, which only edit files and start nothing
([nested-roles-design](nested-roles-design.md)). With it off there is one level, as before.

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

## Step A: Orchestra drives Foundry

Foundry becomes a plugin Orchestra drives, under the [persona contract](#the-persona-contract), still under its
own name. It starts after its React move, Orchestra 0.9.0 and the three-command rollout have landed.

### Who does what

Today the review skill has the session start a hunter, one reviewer per skill in parallel and a judge, around calls to
`counsel.py`; automatic and gate reviews are a headless session doing the same. After step A:

| Part | Today | After |
| --- | --- | --- |
| Order of stages, parallel reviewers, retries, limits, stopping | The review skill's prose | Orchestra's engine, from Foundry's `review` job pack |
| Starting agents | The session's Agent tool | Orchestra's runner, one headless stage each |
| Hunter, reviewer and judge prompts | `agents/counsel-*.md` | The same files, named by the pack |
| Models | Foundry's settings | The routine and settings, read by the pack; the engine applies them |
| Cost | Not tracked by Orchestra | In Orchestra's ledger, per run and stage |
| Review routines and skills, the store, finding checks, triage, report, posting, the inbox, automatic-review policy, the app, the MCP server | Its own code | **Unchanged, its own code** |

So the hunter, reviewers and judge stay Foundry's: their prompts, skills and file formats. Orchestra only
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
Orchestra missing, Foundry does not load at all; with Orchestra switched off, its app, reports and posting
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
| `scripts/orchestra_core/digest.py`, `gate.py` | Stay | The cache, read gate and output filter are hooks in the engine (decision 13) |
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

### As built (B1)

Done: the rename, the data move, the old names, and the build and port packs. Where it differs from the tables above:

- `record` and `compare` stay in `/orchestra:conduct`: they measure Orchestra's ledger and call its scripts.
- The benchmarks stay in `Plugins/orchestra/bench`.
- Most engine tests run against Foundry's pack, its neighbour in the repository; `tests/test_stages.py` uses a made-up one.
- `digest` and its readers moved in B2, as `foundry:digest` and `foundry:digest-deep`. Orchestra's hooks offer Digest
  only where Foundry is installed.

## Order

**Foundry's React move, then step A, then step B.** Step A proves the contract on a plugin that already works,
and step B then moves code into a plugin that is already on the engine. **Charter is the first new persona work**: its
rename runs beside this, on its own [timing](#the-rename), and its product work follows job packs
(A1). Without it the tickets every other persona reads are written by hand.

## Step plan

Each step is one build job or a few, ships on its own, and waits on what is listed.

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| 0 | (scratch) | The two-marketplace dependency install. **Done**, 2026-12-15 | |
| 0a | install.sh | Keep plugin data across a reinstall. **Done**, 2026-12-15 | |
| — | counsel-review, orchestra | The React move; Orchestra 0.9.0; the command rollout | |
| P1 | orchestra, counsel-review | [Project identity](projects-design.md#steps): new records carry the project's key, and each plugin writes the shared registry | the React move |
| A1 | orchestra | Job packs with their own stages, parallel stages, pack permissions, runs by id, a start with no session; build runs on its own pack unchanged | P1 |
| A2 | counsel-review | The `review` pack; depends on Orchestra; command, app and automatic reviews run on the engine | A1 |
| A3 | orchestra, counsel-review | `review_gate` runs the pack | A2 |
| H1 | Ink, orchestra | [The hub](hub-design.md): one navigation for every plugin's app | A3, the apps in React |
| H2 | counsel-review | Its app opens inside the hub | H1 |
| B1 | foundry, orchestra | The rename, the data move, old names; the build pack and code skills arrive, all but `digest` | A3, H2, 0a |
| B2 | orchestra, foundry | **Ask the user where Digest's cache and hooks live**, then move `digest` and its readers | B1, the answer |
| 2 | orchestra | `persona.json` discovery, `personas.enabled`, `<id>:<routine>` from any persona plugin. **Done** | B1 |
| C0 | charter | The builder matched to Sovereign's look. **Done** | |
| C1 | charter | The rename. **Done** | C0 |
| C2 | charter | Atlas migration steps 3 to 7: gate, commands and Library **done**; the button and Sovereign left | C1 |
| 4 | charter | Product work: its pack; `idea-to-spec` and `spec-to-tickets`; `## Design` in the checks and page. **Done** | 2, C1 |
| 6 | orchestra | `flow` routines; limits; the cost tree | 2 |
| 7 | orchestra, charter | The first end-to-end flow, idea to publish. **Done**: `Plugins/charter/routines/idea-to-publish.toml` (`charter:idea-to-publish`) | 4, 6, C2 |
| 8 | Ink | `Ink/server`, `Ink/mod` | |
| 9 | atelier, orchestra | The Atelier persona and its UI gate. **Done**: `Plugins/atelier` (`atelier:ui-spec`, `atelier:design-then-build`, the `atelier ui-review` gate); Orchestra 0.74.0 lets `review_gate` name a persona's gate after Foundry's (`foundry sovereign` then `atelier ui-review`); the gate is static, no screenshots | 6 |
| 10 | orchestra | `persona` and `units` in conduct routines | 2 |

Separately, between releases: Sovereign moves to the new names, on the user's yes.

## Not verified

- That a headless step can carry everything a persona's in-session skill does; Foundry's gate shows it for one.
- The cost and time of a deep flow. Step 6 measures it before limits are settled.
- That `## Design` passes the atlas's page rendering unchanged.
- That the stage prompts can become templates without changing what the agents are told; step B1 compares them.
- That a review run by the engine, stage by stage, finds what one run by a session finds; step A2 compares them.

## Decisions

Made by the user, 2026-12-15.

1. **Company-style names:** Foundry (engineering), Charter (product), Atelier (design).
2. **Charter is the first new persona.**
3. **Personas need Orchestra installed.**
4. **Flows are limited to depth 3 and a dollar budget per run.**
5. **Coding leaves Orchestra first, into Foundry, and Foundry is Foundry renamed:** React move, then Orchestra
   drives Foundry, then the rename and the code work. The review side keeps the name Counsel.
6. **A flow that writes tickets stops and asks** before they are built.
7. **One verb:** `/foundry:run`, which asks build or review.
8. **Data moves on first run**, and old names keep working for two releases.
9. **Charter owns the atlas.** Project Atlas becomes part of Charter. *Revised 2026-12-26: Charter is the Program persona, and Product is a new plugin, Compass ([decision 14](#decisions)).*
10. **`scripts/install.sh` is fixed now**, in its own change.

11. **`project-atlas` is renamed to `charter` after the builder's look-matching merges**, before step 3, the gate. Done.
12. **Charter's verb is `/charter:run`**, which asks what you are after, as Foundry's does.

The hub's decisions, including that it lands after step A, are in [hub-design](hub-design.md#decisions).

13. **Digest's cache and hooks stay in Orchestra**, with the read gate and output filter. Its reader agents and skill
    are Foundry's. Decided 2026-12-16.

Made by the user, 2026-12-26 ([product-and-atelier-design](product-and-atelier-design.md#decided)):

14. **Product is its own plugin, Compass.** Charter becomes Program: tickets, releases, status, the atlas and the Library. Compass decides what to build and why, in one plugin: research, strategy and roadmap, specs, launch and results. Charter's `idea-to-spec` moves to it, with old names kept for two releases.
15. **Atelier grows** with mockups and prototypes, UX flows and research, and the design system. It does not review screenshots of the running app.
16. **Atelier owns Ink.** It changes tokens, components and the gallery itself, through a job pack, and never edits a plugin's app. Safeguards: contrast, Ink's tests and gallery build, a version bump and changelog, a pull request with CI, and an independent review by Foundry's Counsel gate.
17. **Atelier's verb is `design`**; `/atelier:review` keeps working for two releases.
18. **Research runs in the live session**; there is no headless web stage.
