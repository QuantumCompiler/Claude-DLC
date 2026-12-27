# Design: a Product persona, Charter as Program, and a bigger Atelier

Status: **decided**, 2026-12-26: the user chose the name, Ink ownership, the verb and the research setting, and approved
the plan (see [Decided](#decided)). Design only: no plugin code comes with this document. The persona map and decision 9
in [personas-design](personas-design.md) were updated with it; the tickets are added in the next change. It builds on that
document's [persona contract](personas-design.md#the-persona-contract) and [job packs](job-packs-design.md).

## Goal

The user began these plugins to make Orchestra work like a software company: Engineering (Foundry), Program (Charter),
Atelier (UX). Two things are missing:

1. **Product.** Today Charter is both the Product Manager and the Program Manager
   ([decision 9](personas-design.md#decisions): "there is no Program persona"). A new plugin decides **what to build and
   why**, and Charter narrows to **Program**: tickets, releases, status, the atlas and the Library.
2. **A bigger Atelier.** It writes a ticket's `## Design` section and gates UI code today. It should also make mockups
   and prototypes, work out UX flows, and own Ink.

## Decided

By the user, 2026-12-26 (relayed by the conductor):

| # | Decision |
| --- | --- |
| 1 | **Split Charter.** Charter becomes Program. A new Product plugin writes the specs; Charter's `idea-to-spec` routine moves to it. This replaces the "no Program persona" part of decision 9. Charter still owns the atlas. |
| 2 | **Product does four jobs:** research, strategy and roadmap, specs, launch and results. |
| 3 | **Atelier adds three:** mockups and prototypes, UX flows and research, owning the design system. **Not** looking at real screens: no screenshot review of the running app. |
| 4 | **One plugin** for Product, with several routines. |
| 5 | **The name is Compass.** |
| 6 | **Atelier edits Ink's design layers:** tokens, components, the gallery, brands and Ink's docs, directly. Ink's shared code (server, mod, scripts, templates, package files) stays with Foundry's `ink` build routine, and Atelier may propose changes to it. [How that is kept safe](#atelier-owns-ink). |
| 7 | **Atelier's verb is `design`:** `/atelier:design`, and `/atelier:review` keeps working for two releases. |
| 8 | **Research runs in the live session.** No headless web stage. |
| 9 | **The plan is approved**, Compass first: Orchestra's small changes and Compass, then Atelier. |

Decision 6 was narrowed by the user the same day: "all of Ink" means Ink's **design layers**, not its shared code (the
user's answer: "Design layers only"). See [Atelier owns Ink](#atelier-owns-ink).

## The company, after the split

```
            Product            Program             Design              Engineering
            (Compass)          (Charter)           (Atelier)           (Foundry)
research ─▶ strategy ─▶ spec ─▶ tickets ─▶ design (mockups, flows) ─▶ build ─▶ review gates
                                    │                                        │
                                    ▼                                        ▼
                      atlas, Library, releases ◀──────────────── ticket closed
                                    │
                      launch notes, then results check (Product)
```

Orchestra stays the engine and the Engineering Manager. Every arrow is a file in the project or a routine step; no
persona imports another's code or reads its data folder.

## Product

### Name

One word, in the style of Orchestra, Foundry, Charter and Atelier: a thing that belongs to the craft, and says what the
role is for.

| Option | Says | Commands | Against |
| --- | --- | --- | --- |
| **Compass** (chosen) | Which way to go, and when you have drifted. Product's work is direction. | `/compass:create`, `info`, `run` | The word is common (other products carry it); inside this suite it is unambiguous. |
| **Lodestar** | The fixed star you steer by: the goal. | `/lodestar:create`, `info`, `run` | Longer; less plain. |
| **Almanac** | What is known and what is ahead: research, plan, record of results. | `/almanac:create`, `info`, `run` | Suggests a reference book, not a decision-maker. |

The rest of this document says **Compass**. Its folder is `Plugins/compass`, its branch prefix `compass` (a new plugin
gets its own prefix, [CLAUDE.md](../CLAUDE.md)), its marketplace `compass-local`, its data folder
`compass-compass-local`.

### Commands

Three, as [plugin-commands-design](plugin-commands-design.md) says; everything else is `user-invocable: false`.

| Command | Does |
| --- | --- |
| `/compass:create` | Makes or changes anything Compass holds: routines, skills, the spec format, the project's `compass.json`. Asks what, with no arguments. |
| `/compass:info` | Which routines exist, what Compass wrote in this project, and whether Orchestra can run them. Asks nothing. |
| `/compass:run` | The main job. With no arguments it asks: research, strategy and roadmap, a spec, a launch, or a results check. |

### Routines and job packs

Compass is a content plugin ([personas-design](personas-design.md#what-orchestra-is-the-engine-means)): Orchestra runs
its routines. Routines are named `compass:<routine>`.

| Routine | Kind | Where it runs | Writes |
| --- | --- | --- | --- |
| `research` | skill in the session, then a `check` | **Live session** (needs web access; see [cost](#what-needs-the-web-a-model-or-a-live-session)) | `docs/product/research/<topic>.md` |
| `feedback-digest` | pack `compass:write` | Headless, on the files the user supplies | `docs/product/research/feedback-<date>.md` |
| `strategy` | pack `compass:write`, then an `ask` | Headless draft, user decides | `docs/product/strategy.md`, the roadmap, `docs/product/priorities.md` |
| `idea-to-spec` | pack `compass:write` (moved from Charter) | Headless, from a conversation | `docs/specs/<name>.md` |
| `spec-review` | pack `compass:challenge` | Headless, strong model | Findings in the run; fixes to the spec |
| `release-notes` | pack `compass:write` | Headless, from tickets and git | `docs/product/launch/<release>.md` |
| `results` | pack `compass:write`, then an `ask` | Headless over files the user names; asks for what is missing | `docs/product/results/<release>.md` |
| `idea-to-results` | flow | Mixed; [below](#the-company-flow-idea-to-results) | the files above |

**Packs.** Two. Both copy the shape Charter's `write` pack already has (agents `inventory`, `draft`, `draft-strong`,
`review`; prompts as templates). Compass **copies** them rather than importing Charter's, since personas never import
each other (Atelier already did the same: its own `design` pack and four agents).

- `compass:write`: the existing four stages, with Compass's own prompts and its own format skills.
- `compass:challenge`: a reviewer that does not write. It reads a spec and the project's files and returns findings
  on a fixed list: a requirement with no source, a criterion nobody can test, a success measure with no way to
  measure it, scope that contradicts the goal, an unanswered open question. The same finding shape Foundry's gate and
  Atelier's `ui-review` use, so a flow can run a fix round.

**Format skills** (`implementation-skills/`): `spec-format` (moved, then extended with a **success measures**
section), `research-format`, `strategy-format`, `launch-format`, `results-format`.

### Files Compass owns

One writer per file. Paths come from the project's config, so a project like Sovereign keeps its own layout.

| File | Meaning |
| --- | --- |
| `SPEC.md` and `ROADMAP.md` (at the project's configured paths) | The goal and the roadmap. Charter's atlas reads them. |
| `docs/specs/<name>.md` | One spec each. |
| `docs/product/research/**` | Research findings, each claim with a source. |
| `docs/product/feedback/**` | **Input:** feedback and interview notes the user puts here. Compass only reads it. |
| `docs/product/strategy.md` | Goals, the bets weighed, what is next, what is dropped and why. |
| `docs/product/priorities.md` | The proposed order of open tickets: a hand-off file ([below](#who-writes-what-afterwards)). |
| `docs/product/launch/**`, `docs/product/results/**` | Release notes and announcement drafts; the check of a release against its goal. |
| `.claude/compass/compass.json` | Optional config: the docs paths. With none, Compass reads the `docs` block of `.claude/charter/atlas.json` (reading a file is allowed), then uses the defaults above. |

`persona.json` declares `"owns": ["SPEC.md", "ROADMAP.md", "docs/specs/**", "docs/product/**"]`.

## The split

### What moves, what stays

| Item | Today | After | Notes |
| --- | --- | --- | --- |
| Routine `idea-to-spec` | Charter | **Compass** | Copy first; Charter keeps its copy for two releases. |
| Skill `spec-format` | Charter | **Compass** | Extended with success measures. |
| `atlas.py draft-check specs` | Charter | **Compass** (its own `compass.py draft-check`) | A small standard-library copy; Charter keeps its own during the window. |
| "Write a spec from an idea" in `charter:run` | Charter | **Compass** (`/compass:run`) | Charter's row becomes a pointer for two releases. |
| Pack `write` (agents, prompts) | Charter | Both | Charter keeps it for `spec-to-tickets`; Compass has its copy. |
| Routine `spec-to-tickets`, skill `ticket-format`, `draft-check tickets` | Charter | **Charter** | Ticket files are Program's record. |
| Skill `backlog`, `atlas.py queue`, ticket and release writes | Charter | **Charter** | |
| Atlas, Library, status, the publish gate, `releases.md` | Charter | **Charter** | |
| Flow `idea-to-publish` | Charter | **Charter**, first step changed | Keeps its name; step `spec` runs `compass:idea-to-spec`. |
| New company flow `idea-to-results` | n/a | **Compass** | It starts and ends with Product. |

### Who writes what, afterwards

| File or field | Writer before | Writer after |
| --- | --- | --- |
| `SPEC.md`, `ROADMAP.md` | charter | **compass** |
| `docs/specs/**` | charter | **compass** |
| Ticket files: header, body, `priority`, `release`, flags | charter | **charter** (Foundry and Orchestra still update flags, comments and close, as today) |
| `releases.md` | charter | **charter** |
| The atlas, the Library | charter | **charter** |
| `docs/product/**` | n/a | **compass** |

**Ticket priority.** Compass does not edit tickets. `strategy` writes a proposed order to `docs/product/priorities.md`
(one line per ticket: number, proposed priority, reason). A new small Charter routine, `charter:apply-priorities`,
reads that file and writes the `priority` field through Charter's own `queue` code, after an `ask`. The same hand-off
carries release assignment. So the writer of `priority` and of `releases.md` stays Charter, and Compass's decision
travels as a file.

**The atlas reads Compass's files.** The atlas already reads `SPEC.md` and `ROADMAP.md`
([project-atlas-design](project-atlas-design.md)); it keeps reading them. Charter's builder does not change.

### Existing projects and flows keep working

*2026-12-27, Charter 0.7.0: the two-release window described here and in [the split](#the-split) is over. Charter's
copies are removed: the `idea-to-spec` routine, the `spec-format` skill, `atlas.py draft-check specs`, the spec path of
`/charter:run` and `idea-to-publish`'s fallback. `charter:idea-to-spec` is now an alias, declared in Charter's
`persona.json`, for `compass:idea-to-spec`. It needs `compass` in `personas.enabled`; with Compass off, the old name and
the flow stop and say to turn it on. Tickets stay with Charter.*

- **Nothing was to break the day Compass shipped.** For two releases Charter kept `idea-to-spec` and its copy of the
  spec format, marked deprecated in its `description`, so a project that never installed Compass lost nothing then.
- **Old names.** A persona alias maps `charter:idea-to-spec` to
  `compass:idea-to-spec` and says so ([what Orchestra needs](#what-orchestra-itself-needs)). It is the same pattern as
  the `counsel-review` and `orchestra:build` old names.
- **`charter:idea-to-publish`** keeps its name and its `ask` steps. Its first step runs `compass:idea-to-spec`.
- **Sovereign.** Its `.claude/charter/atlas.json` and its `ROADMAP.md` path do not move. Compass reads the `docs` block
  from it, so `SPEC.md` and `ROADMAP.md` resolve to the same files. Sovereign's `/charter:run` publishing and its
  upkeep rule are untouched. Using Compass there is the user's own step: enable the persona. This plan edits nothing in
  Sovereign.
- **This repository.** Its roadmap is `releases.md` (Charter's), so `strategy` here writes `docs/product/strategy.md`
  and `priorities.md` and leaves `releases.md` to `charter:apply-priorities`.
- **After two releases** Charter's copies and old-name rows are removed (step 13), and `charter:run`'s description no
  longer mentions specs. Charter's README says it is the Program Manager.

### Charter after the split

Charter's three commands stay. Its description becomes: tickets, releases, status, the atlas and the Library; it builds
the page, runs its publish gate and keeps the queue. The name stays: a charter still says what is to be built and what
counts as done, and the atlas is its record.

## Atelier, bigger

Atelier keeps its three commands, its `## Design` section, its `ui-review` gate and its static, no-screenshot checking.
It adds the routines below. All run on Orchestra. Every routine writes only under `docs/design/**`, which Atelier
already owns (`persona.json` `owns`), **except `ink-change`, which writes Ink** ([below](#atelier-owns-ink)).

| Job | Routine | Pack or kind | Reads | Writes |
| --- | --- | --- | --- | --- |
| Mockups and prototypes | `mockups` | pack `atelier:mockup` (strong drafts) | The ticket, its `## Design`, Ink's tokens and components, the app's existing screens | `docs/design/<n>/direction-a.html`, `-b.html`, optional `-c.html`; `docs/design/<n>/README.md` (what each direction is for) |
| | `design-then-build` (existing flow) | flow | | gains a `choose` step before `approve` |
| UX flows | `flows` | pack `atelier:design` | Specs, tickets, existing screens' code | `docs/design/flows/<name>.md`: journeys, the screen map, the states each screen needs |
| Usability review | `usability-review` | pack with the `ui-review` shape, no write | A flow document or a screen's code | Findings, as `ui-review` returns them; a summary in `docs/design/reviews/<name>.md` |
| Interface wording | `copy` | pack `atelier:design` | The strings in a screen's code | `docs/design/copy/<name>.md`: each string, the proposed wording, the reason. It never edits code. |
| Design system | `ink-drift` | script step plus a review pack | The plugins' apps (`app/**`), Ink's tokens and components | `docs/design/drift/<date>.md`: file and line of each raw colour, size or font, and each hand-rolled part Ink already has |
| | `gallery-check` | script step | `Ink/react/src` exports, `Ink/gallery/src` pages | Findings: an exported part with no gallery page, a token with no swatch |
| | `ink-propose` | pack `atelier:design` | The drift reports, the apps | `docs/design/ink-proposals/<n>.md`: the need, the screens, the component or token, its props, its states and a mockup. The user's approval is asked later, after the build, from the real diff ([below](#atelier-owns-ink)). |
| | `ink-change` | flow, pack `atelier:ink` for the build | A file saying what is asked, the files it touches and a summary for the changelog | **Ink's design layers** ([below](#atelier-owns-ink)), by the safeguards there |

### Mockups: how the user chooses between directions

1. `mockups` drafts **two directions by default, three on request**, each a standalone HTML file that uses Ink's
   tokens (`tokens.css` copied beside it) and no raw values. Clickable means plain links between states and a few
   lines of inline script, not a React build.
2. A check script refuses a direction with a raw colour, size or font, a missing state (empty, loading, error,
   filled), or a link that goes nowhere.
3. The flow stops at a `choose` step. The session lists the directions with a one-line difference each, **opens them
   in the browser pane**, and asks which to take: A, B, C, "none, change this", or "stop". This needs a live session:
   nobody can look at a page headlessly.
4. The choice is recorded in the ticket's `## Design` (a `**Chosen:**` line and one sentence of why). The other
   directions stay in `docs/design/<n>/` as the record of what was rejected.
5. Build proceeds from the chosen direction. The build routine's gate is the existing `atelier ui-review`.

### Atelier owns Ink

The user chose that Atelier **edits Ink's design layers**. Ink changes ship to every plugin, so the designer now writes
shared design code, and Atelier must not be the only judge of its own Ink change. This is how that works.

**What Atelier writes.** Ink's design layers: `Ink/tokens/**`, `Ink/react/**`, `Ink/gallery/**`, `Ink/brands/**`,
`Ink/README.md` and `docs/ink-design.md`. **Decided by the user:** Ink's plumbing (`Ink/mod/**`,
`Ink/server/**`, `Ink/templates/**`, `Ink/scripts/**`, the `package.json` files and the lockfile) is shared runtime and
build code, not design. It stays with the existing `ink` build routine, built by Foundry; Atelier may propose a change to
it and Foundry builds it. `persona.json` then declares `"owns": ["docs/design/**", "Ink/tokens/**", "Ink/react/**",
"Ink/gallery/**", "Ink/brands/**", "Ink/README.md", "docs/ink-design.md"]`. If the user later wants plumbing too, the list
grows and the safeguards below are unchanged.

**The route for an Ink change: the `ink-change` flow** (Atelier 1.7.0). It has `owns = "enforce"` and a budget of $20.

| # | Step | Who | Stops to ask? |
| --- | --- | --- | --- |
| 1 | Make the proposal file, `docs/design/ink-proposals/<name>.md`, when it is missing | script | No |
| 2 | `ink-propose` writes it: the need, the screens, the new or changed component or token, props, states, a mockup. Left out when the run says the proposal is already written | atelier | No |
| 3 | Build: `atelier:ink` writes the design layers. Its check is `npm ci` and `npm run build` in `Ink/` (tokens, contrast, the React type check, the gallery build) and Ink's server tests (`Ink/server/tests`). Its **independent review** is Foundry's gate (`review_gate = "foundry ink"`, `review_required = true`, `gate_fix_levels = ["medium"]`): the run fails if the review does not happen, and medium findings go back to a fix round too. The pack's cap is $8 | atelier, reviewed by **foundry** | No |
| 4 | Approval: a script reads the real diff and lists what needs it; one question then names all of it | script, then the user | **Yes**, for a new token or export, a changed token or brand value, a changed prop or signature, a changed token build script, or a removed token or export. Not for a gallery-only change or a bug fix |
| 5 | Check that the diff needs nothing beyond what was approved, and whether it breaks | script | No |
| 6 | Version and changelog: the project's routine `ink-version` raises `Ink/package.json` by a patch step, or a minor step when breaking, and writes `Ink/CHANGELOG.md` | script, no model | No |
| 7 | Sync the carriers: the project's flow `ink-carriers` ([below](#who-syncs-ink-into-the-plugins)) | each plugin's own routine | No |
| 8 | `/atelier:design` opens one PR after the flow passes | the session | Merge follows the project's rule |

**The safeguards, all required:** `npm run contrast`; the type check and the gallery build; Ink's tests; a version
bump and a changelog entry; a PR that passes the [local checks](local-checks.md); and a review by someone other than
Atelier.

- **Atelier is never the only judge.** Foundry's review (step 3) covers every Ink change. Atelier's own
  `ui-review` is **not** used on an Ink change: it checks UI code against Ink, so it would be grading itself. The user
  is the third judge, at step 4: after the build, and before the version step and the carriers.
- **Local checks.** The `ink` check of [`scripts/ci.py`](local-checks.md) applies to a pull request that changes Ink or
  a vendored copy: the build (tokens, contrast, type check, gallery), Ink's tests and every `sync.mjs --check`.
- **Atelier never edits a plugin's app.** The user's answer covers Ink, not the apps. Fixing drift in an app is a build
  job in that plugin's own routine (`orchestra`, `foundry`), by that plugin's rules.

#### Who syncs Ink into the plugins

Plugins carry generated copies of Ink: `<plugin>/app/vendor/ink/` (tokens and React source), and
`<plugin>/vendor/ink-mod/` and `vendor/ink-server/` (shared mod and server code). `Ink/scripts/sync.mjs` writes them
and `--check` fails when one is out of date; each plugin's own build routine already runs it. So:

1. **One branch, one PR.** The `ink-change` flow's step 7 runs the project's flow `ink-carriers`, which has a fixed
   list of routines, one `ink-sync-<plugin>` per carrier. Its first step fails if `sync.mjs --list` names a plugin
   that has none. Each routine runs `sync.mjs`, raises the plugin's version and CHANGELOG as the repository's rule
   requires, and passes its own checks. Atelier writes none of the copies.
2. The vendored copies are generated: nobody edits them by hand, and a hand edit fails `--check`.
3. Atelier's PR therefore touches Ink and each carrier's `vendor/` folders and version files, as Ink changes have
   always landed (for example "ink 0.13.0 + orchestra 0.25.0").

#### A breaking change

A change is **breaking** when it removes or renames a token or a component export, or changes what a prop means.

- **Prefer not to break.** The pack keeps the old token as an alias to the new one, and the old export as a re-export,
  for two Ink releases, and marks it deprecated in the gallery.
- **A removed token or export** is asked about at step 4, with the places that use the old name (found by search, so
  the list is a fact and not a guess).
- **Where no alias can be kept** (a prop's meaning changes, for example), the writer is told to stop and record why in
  the proposal; the run then fails and shows it to the user.
- Each carrier's build in step 7 migrates its own uses, since fixing an app is that plugin's job; the PR is opened only
  when the flow passes.
- Ink's version rises by a minor step for a breaking change and a patch for the rest (it is 0.x).

#### What `ink-propose` is for

It keeps what was asked for, and how it was meant to look, in `docs/design/ink-proposals/`. The build works from it. It
is not the approval: that comes from the real diff, at step 4.

### Verb

Decided: the third command is **`/atelier:design`**. It asks which job: a ticket's design, mockups, flows, usability
review, copy, or an Ink change. `/atelier:review` keeps working for two releases and names the new command. The gate's
name, `atelier ui-review`, does not change.

## The company flow: idea to results

`compass:idea-to-results` is a [flow](personas-design.md#routines-that-nest): depth at most 3, a dollar budget per run,
steps one after another; a headless step that needs the user returns `needs_user` and the session asks. It starts and
ends with Product, so Compass owns it. `charter:idea-to-publish` stays for projects that only want the middle.

| # | Step | Persona | Stops to ask? |
| --- | --- | --- | --- |
| 1 | Research (optional: `skip_research`) | compass | **Yes.** It runs in the session; the user sees the sources and says what to keep. |
| 2 | Strategy: weigh the idea against the goals; propose what is next and what is dropped | compass | **Yes.** The user decides the bets. |
| 3 | Spec: `idea-to-spec` | compass | No. |
| 4 | Challenge: `spec-review`, then a fix round | compass | No. Findings that need a decision go to the spec's open questions. |
| 5 | Approve the spec ("Write tickets from this spec?") | | **Yes.** Already a rule: [decision 6](personas-design.md#decisions). |
| 6 | Tickets: `spec-to-tickets` | charter | No. |
| 7 | Apply priorities and releases: `apply-priorities` | charter | **Yes**, once, with the list. |
| 8 | Design: `atelier:flows` if the spec has screens, then `atelier:mockups` | atelier | **Yes.** The user chooses a direction. |
| 9 | Approve building ("Implement these tickets?") | | **Yes.** |
| 10 | Build: the project's `ticket` routine, for each ticket, with its gates | foundry | No. |
| 11 | Atlas: build and check | charter | No. A session publishes it, as today. |
| 12 | Launch: `release-notes` and the announcement draft | compass | **Yes.** The user reads it. Nothing is sent. |
| 13 | Results: `results`, at the release's measure date | compass | **Yes**, for any measure with no data source. |

How step 8 works today: the flow runs `atelier:screen-design` for each ticket when that routine exists, else
`atelier:ui-spec`, which writes a written UI spec and no flows or mockups. With neither, the step is reported as not run.
`atelier:screen-design` now writes the UI spec, then the flows (Atelier 1.4.0), then the mockups, then asks for your
choice of a direction.

Step 13 happens **later**: a flow does not wait for days. The flow ends at step 12 and records the measure date in the
spec's success measures; `/compass:run results` is the user's later command, or a scheduled session if the user sets
one up. That scheduling is outside this plan.

## What needs the web, a model or a live session

| Job | Web | Model | Live session | Runs headless? | Paid |
| --- | --- | --- | --- | --- | --- |
| Research | **Yes** | Yes | **Yes** (a pack's agents have file tools only today) | No | Yes: web calls and a model |
| Feedback digest | No | Yes (cheap) | No | Yes | Yes, small |
| Strategy | No | Yes (strong) | Only for the `ask` | Draft yes | Yes |
| Spec, spec review | No | Yes (cheap draft, strong review) | No | Yes | Yes, as Charter's `idea-to-spec` is today |
| Release notes | No | Yes (cheap) | No | Yes | Yes, small |
| Results | No | Yes | Only for the `ask` | Draft yes | Yes, small |
| Mockups | No | Yes (strong, 2 to 3 drafts) | **Yes**, to look and choose | Draft yes, choosing no | Yes: the dearest job here |
| Flows, copy, usability review | No | Yes | No | Yes | Yes |
| Ink drift, gallery check | No | Review only; the scan is a script | No | Yes | Scan free, review small |

Cost is **not measured**. Each flow carries `budget_usd`, which stops the tree before the next step. These figures are
proposals for the first build to measure and replace: `idea-to-results` 20, `mockups` 8, `research` 5.

### Research: sources, and no invented users

Rules the `research-format` skill and `compass.py research-check` enforce:

1. **Every claim carries a source:** a URL and the date it was read, or a path to a file in the project. A claim with
   none is deleted or listed under "Not known".
2. **Sources are recorded as read.** The session's web reads are written to `docs/product/research/<topic>.sources.md`
   (URL, date, the passage that supports the claim, at most one short quote); the check fails a claim whose URL is not
   in that file.
3. **No invented users, quotes, numbers or market sizes.** A user description comes only from files in
   `docs/product/feedback/`, and says how many items it rests on. With none, the document says "no user data" and the
   question is the user's to answer. A persona that data does not back is not written.
4. **What a source says is not what is true.** Each finding has a confidence line (stated by one source; stated by
   several; inferred by Compass), and an inferred one says so.
5. **Not verified headlessly.** The check can see that a source is cited and logged; it cannot see that the page says
   what the claim says. That is the session's job and the reviewer's, with the page open.

## What Orchestra itself needs

All small; none blocks Compass's first steps.

| Need | For | Size |
| --- | --- | --- |
| **Persona aliases:** `persona.json` `aliases` maps an old routine name to a new one (`charter:idea-to-spec` to `compass:idea-to-spec`), and the notice names the new one | The split's old names | S |
| **A choice in `ask`:** an `ask` step that offers named options and gives the chosen one to later steps | Mockups, strategy bets, Ink proposals | S to M. **Not verified** whether `ask` has it today; step 1b checks first. |
| Whether `owns` is read | A persona that writes outside its files; now matters more, since Atelier writes `Ink/**` | **Built** (ticket 89, Orchestra 0.94.0): a run reports, and when required fails, a change outside it; the `ink-change` flow requires enforcement. Before that, nothing read `owns`. |

The user chose live-session research, so no web tool for a pack stage is needed. Nothing else: flows, packs, gates, cost roll-up and nesting exist. `personas.enabled` gains `compass`, off until the
user turns it on.

### Left out

- Screenshot review of the running app (the user did not pick it).
- Sending anything: announcements are drafts, never posted.
- A tracker source (GitHub, Jira) for Compass: files only, as the queue is here.
- Analytics, A/B testing, pricing, sales and marketing work.
- Scheduling the results check.
- Real user research beyond reading files the user supplies: no interviews, surveys or scraping.
- Moving the atlas, the Library or `releases.md`.
- Atelier editing a plugin's app (it edits Ink, not the apps).
- Ink's plumbing (`mod`, `server`, `templates`, `scripts`) as Atelier's files, unless the user says so ([above](#atelier-owns-ink)).
- A headless web stage for research (the user chose the live session).

## Not verified

- That a flow `ask` can offer options.
- That the copied `write` pack, with Compass's prompts, gives the same specs as Charter's: step 2 compares them on one
  existing spec.
- That a standalone HTML mockup can use Ink's tokens without a build, in the browser pane, in light and dark.
- The cost of any job here.
- That Sovereign's `docs` block resolves for Compass the way it does for the atlas.
- That a headless `atelier:ink` stage can run `npm ci` and `npm run build` (it needs Node and the package cache); today only the `ink` build routine has done it.
- That Foundry's Counsel gate, given a review routine `ink`, finds a missed contrast pair or a breaking change; step 12d tests it on a seeded change.

(Since built: `sync.mjs --list` names every folder in `Plugins/`, app copies included, that holds a vendored copy.)

## Step plan

Approved by the user, 2026-12-26, **Compass first**: Orchestra's small changes and Compass, then Atelier. Small units in
build order, each mergeable alone. Size: **S** one build job, **M** a few, **L** several. "Waits on" is what must be
merged first. Each step's branch uses its plugin's prefix (`compass/...`, `orchestra/...`, `charter/...`,
`atelier/...`, `ink/...`, `repo/...`), and each plugin change bumps its version and CHANGELOG. The tickets are added to
the queue in the change that follows this one.

| Step | Plugin | Size | Does | Waits on |
| --- | --- | --- | --- | --- |
| 1a | orchestra | S | Persona aliases | |
| 1b | orchestra | S | Check `ask` choices (build them if missing); read how `owns` is used | |
| 2 | compass | M | The plugin: manifest, persona, commands, `write` pack copy, `idea-to-spec` and `spec-format` copied, `draft-check specs`, config | |
| 3 | charter | S | Deprecate the spec side: pointer rows, `idea-to-publish` step 1 uses `compass:idea-to-spec` when enabled, description says Program | 1a, 2 |
| 4 | compass | M | Spec challenge: `challenge` pack, `spec-review`, the success measures section | 2 |
| 5 | compass | M | Research: format skill, sources log, `research-check`, `feedback-digest` | 2 |
| 6 | compass, charter | M | Strategy and roadmap; `priorities.md`; `charter:apply-priorities` | 2, 3 |
| 7 | compass | M | Launch and results | 4 |
| 8 | compass | M | The `idea-to-results` flow | 1b, 3, 4, 5, 6, 7 |
| 9 | atelier | S | The verb: `/atelier:design`, with `review` as an old name | |
| 10 | atelier | L | Mockups: `mockup` pack, check script, `choose` step in `design-then-build` | 1b, 9 |
| 11 | atelier | M | Flows, usability review, copy | 9 |
| 12a | ink | S | CI for Ink: a workflow that runs `npm ci`, `npm run build`, Ink's tests and every `sync.mjs --check` on a pull request | |
| 12b | atelier | M | `ink-drift` and `gallery-check` (report only) | 9 |
| 12c | atelier | L | Atelier owns Ink: the `atelier:ink` pack, `ink-propose`, the `ink-change` flow, `sync.mjs --list`, ownership in `persona.json`, `docs/ink-design.md` | 1b, 9, 12a, 12d, 15 |
| 15 | orchestra | S | Enforce a persona's `owns`: report by default, fail when a run requires it; the `ink-change` flow does (ticket 89) | |
| 12d | repo | S | Foundry's review routine `ink` (project-local) and its review skills, tested on a seeded Ink change | 12a |
| 13 | charter | S | Remove Charter's copies and old-name rows | 3, and two releases after it |
| 14 | repo | S | `install.sh` and the README name Compass (the persona map and decision 9 were updated with this document) | 2 |

| Step | Ticket | Release |
| --- | --- | --- |
| 1a | 71 | Product 1.0 |
| 1b | 72 | Product 1.0 |
| 2 | 73 | Product 1.0 |
| 3 | 74 | Product 1.0 |
| 4 | 75 | Product 1.0 |
| 5 | 76 | Product 1.0 |
| 6 | 77 | Product 1.0 |
| 7 | 78 | Product 1.0 |
| 8 | 79 | Product 1.0 |
| 14 | 80 | Product 1.0 |
| 13 | 81 | Product 1.1 |
| 9 | 82 | Atelier 1.1 |
| 10 | 83 | Atelier 1.1 |
| 11 | 84 | Atelier 1.1 |
| 12a | 85 | Atelier 1.1 |
| 12b | 86 | Atelier 1.1 |
| 12d | 87 | Atelier 1.1 |
| 12c | 88 | Atelier 1.1 |
| 15 | 89 | Atelier 1.1 |

Steps 4 to 7, 10 to 11 and 12b are independent of each other once their dependencies land, so they can go in any order
or in parallel on different files. Atelier's steps wait for the Compass steps by plan, not by dependency.

## Draft tickets

The drafts below are the tickets' text, in the queue's ticket format. The tickets themselves are in `docs/queue/tickets/`,
one per step, in the releases **Product 1.0** (Compass and Orchestra's small changes, built first), **Atelier 1.1**, and **Product 1.1**, which holds only step 13 (it waits two releases, so it cannot sit in a release that must ship first).

### 1a. Orchestra: persona aliases

type story, priority p2, release Product 1.0.

Let a persona's `persona.json` map old routine names to new ones, so a project that names `charter:idea-to-spec` keeps
working once `compass:idea-to-spec` exists. When an alias is used, the run's notice names the new routine.

Acceptance criteria
- `persona.json` accepts `"aliases": {"charter:idea-to-spec": "compass:idea-to-spec"}`; a bad alias is reported by `routines check`.
- Running an aliased name runs the new routine and says which name replaces it.
- An alias to a persona that is not enabled or installed fails with the persona's name and what to enable.
- A routine with the old name that still exists wins over an alias to it (the deprecation window).
- Tests cover each.

### 1b. Orchestra: choices in `ask`, and what `owns` does

type story, priority p2, release Product 1.0.

Find out whether a flow `ask` step can offer named options and pass the answer on; if not, add it. Read how
`persona.json` `owns` is used and report it.

Acceptance criteria
- A flow step can `ask` with `options = ["A", "B", "stop"]`, and a later step can read the answer.
- An answer outside the options is refused; "stop" ends the run.
- What `owns` does is written in `docs/routines-design.md`, with a ticket if it is not enforced.
- Tests cover each.

### 2. Compass: the plugin

type story, priority p2, release Product 1.0.

Create `Plugins/compass`: manifest (depends on Orchestra), `persona.json`, `create`, `info` and `run`, the `write` pack
copied with its own prompts, `idea-to-spec` and `spec-format`, a standard-library `compass.py` with
`draft-check specs`, optional `.claude/compass/compass.json`, tests, README, CHANGELOG, a marketplace, and the branch
prefix in CLAUDE.md.

Acceptance criteria
- `claude plugin validate` passes and the plugin loads with Orchestra.
- `compass:idea-to-spec` writes the same four-section spec as Charter's on one existing project idea, and the spec check passes.
- The three commands are the only visible ones; `/compass:run` with no arguments asks which job.
- Compass reads docs paths from `.claude/compass/compass.json`, else the atlas config, else the defaults.
- Compass imports nothing from Charter and reads no other plugin's data folder.
- It is off in `personas.enabled` until the user enables it.
- The context budget stays within 600 tokens.

### 3. Charter: deprecate the spec side

type task, priority p2, release Product 1.0.

Mark `idea-to-spec` and the spec rows deprecated; `idea-to-publish` runs `compass:idea-to-spec` when Compass is
enabled; Charter's description says Program.

Acceptance criteria
- With Compass off, `charter:idea-to-publish` runs exactly as before.
- With Compass on, step 1 runs `compass:idea-to-spec`.
- The `charter:run` spec row points to `/compass:run`; the old routine name still works.
- README and `charter:info` describe Charter as the Program Manager.

### 4. Compass: spec challenge

type story, priority p2, release Product 1.0.

Add the `challenge` pack and `spec-review`; extend `spec-format` with `## Success measures`; run a fix round from the
findings.

Acceptance criteria
- `spec-review` reports each of: a requirement with no source, an untestable criterion, a success measure with no way to measure it, scope against goal, an unanswered open question.
- A fix round edits only the spec, and runs at most the settings' round limit.
- A spec with no success measures fails `draft-check specs`.
- The reviewer writes nothing outside the run.

### 5. Compass: research

type story, priority p2, release Product 1.0.

A `research` skill for the live session, the sources log, `compass.py research-check`, and `feedback-digest` for files
the user supplies.

Acceptance criteria
- Every claim in a research file has a source (URL and date, or a project path) or is listed under "Not known".
- `research-check` fails a claim whose URL is not in the sources log, and a user description with no `feedback/` file behind it.
- With no feedback files, research says "no user data" and writes no persona.
- Nothing runs a web call headlessly; the live session does the reading.
- The run's report says it needs web access and a model.

### 6. Compass and Charter: strategy, roadmap, priorities

type story, priority p2, release Product 1.0.

`strategy` weighs ideas against the goals and writes `strategy.md`, the roadmap and `priorities.md`;
`charter:apply-priorities` reads `priorities.md` and writes `priority` and `release` through Charter's queue code after
an `ask`.

Acceptance criteria
- `strategy` states what is next, what is dropped and why, each with a source in the project's files.
- Compass writes no ticket file and no `releases.md`.
- `apply-priorities` shows the list, asks, then writes; a ticket not in the file is untouched; the queue check passes after.
- The atlas reads the new `ROADMAP.md` unchanged.

### 7. Compass: launch and results

type story, priority p3, release Product 1.0.

`release-notes` from a release's closed tickets and git; an announcement draft; `results` compares a release with the
success measures of its specs.

Acceptance criteria
- Release notes name only closed tickets of that release.
- Nothing is sent or posted.
- `results` states for each measure: met, not met, or not measured, with its data source; a measure with no source is not measured, never guessed.
- The results file `docs/product/results/<release>.md` links the specs.

### 8. Compass: the `idea-to-results` flow

type story, priority p3, release Product 1.0.

The flow in the table above, with its `ask` steps and `budget_usd`.

Acceptance criteria
- It runs steps 1 to 12 in order and stops at each step marked "Yes".
- A rejected step ends the run cleanly and keeps the files written so far.
- It stays within its budget or stops before the next step.
- `skip_research` skips step 1.
- Step 13 is documented as the later command.

### 9. Atelier: the verb

type task, priority p3, release Atelier 1.1.

Decided: `/atelier:design` replaces `/atelier:review` as the third command; `review` stays two releases as an old name.

Acceptance criteria
- The menu shows `create`, `info`, `design`; `/atelier:design` with no arguments asks which job (a ticket's design, mockups, flows, usability review, copy, or an Ink change, as each exists).
- Typing `/atelier:review` still works and names the new command.
- The `ui-review` gate name and `persona.json`'s `verb` and routines are updated and unchanged in behaviour.
- The context budget stays within 600 tokens.

### 10. Atelier: mockups

type story, priority p2, release Atelier 1.1.

The `mockup` pack, the `mockups` routine, a check script, and a `choose` step in `design-then-build`.

Acceptance criteria
- Two directions by default, three on request; each a standalone HTML file with Ink's tokens.
- The check fails a raw colour, size or font, a missing state, or a dead link.
- The flow asks which direction to take, with the options; the choice lands in the ticket's `## Design`, and the others stay in `docs/design/<n>/`.
- Files are written under `docs/design/**` only.
- Direction files open in the browser pane in light and dark.

### 11. Atelier: flows, usability review, copy

type story, priority p3, release Atelier 1.1.

Three routines, as in the table.

Acceptance criteria
- `flows` writes a journey, a screen map and each screen's states, from the spec and the code, and invents no user.
- `usability-review` returns findings in the gate's shape and writes only under `docs/design/reviews/`.
- `copy` lists each string with proposed wording and edits no code.

### 12a. Ink: CI

type task, priority p2, release Atelier 1.1.

*2026-12-27: the GitHub workflows were removed; the [local checks](local-checks.md) run these now.*

Nothing runs `npm run build` on a pull request today; only the vendored mod and server copies are checked
(`.github/workflows/ink-mod.yml`). Add a workflow that runs, when `Ink/**` or any vendored copy changes: `npm ci` and
`npm run build` in `Ink/` (tokens, contrast, type check, gallery build), Ink's server tests, and every
`sync.mjs --check` (apps, mod, server).

Acceptance criteria
- A pull request that changes `Ink/tokens/tokens.json` so that a text pair fails contrast fails the workflow.
- A pull request that changes Ink without refreshing a plugin's vendored copy fails the workflow.
- A pull request that touches neither does not run it.
- The workflow has `contents: read` and no secrets.

### 12b. Atelier: drift and gallery reports

type story, priority p3, release Atelier 1.1.

`ink-drift` and `gallery-check`, report only.

Acceptance criteria
- `ink-drift` names the file and line of each raw colour, size or font and each hand-rolled part Ink has; its scan is a script.
- `gallery-check` lists each Ink export with no gallery page and each token with no swatch.
- Reports are written under `docs/design/` only; no file under `Ink/**` or a plugin's `app/**` changes.

### 12c. Atelier: owning Ink

type story, priority p2, release Atelier 1.1.

Atelier becomes the writer of Ink's design layers (`Ink/tokens`, `react`, `gallery`, `brands`, `README.md`,
`docs/ink-design.md`) through the `atelier:ink` job pack and the `ink-change` flow described in this design:
`ink-propose` with the user's approval where required, the build, the check, Foundry's independent review, a version
bump and changelog, and a sync of every carrier by that plugin's own routine in the same PR. Add `sync.mjs --list`.
Update `persona.json` `owns` and `docs/ink-design.md`.

Acceptance criteria
- A new component or token, a change to a token's value, or a breaking change stops for the user's approval; a gallery-only change or a bug fix does not.
- The build fails if `npm run build` (including contrast) or Ink's tests fail.
- The flow runs `review_gate = "foundry ink"`, and Atelier's `ui-review` is not used on an Ink change.
- Ink's version and `Ink/CHANGELOG.md` change in every Ink PR.
- After an Ink change, every carrier (app, mod and server copies) is refreshed by its own plugin's routine in the same PR, each with its version and CHANGELOG bumped, and every `sync.mjs --check` passes.
- A breaking change keeps the old token or export as a deprecated alias for two Ink releases, or stops and asks with the places that use it.
- No plugin's `app/**` is edited by Atelier.
- Ink's plumbing (`mod`, `server`, `templates`, `scripts`, `package.json`) is not edited by the flow, unless the user has said otherwise.

### 12d. Repo: Foundry's `ink` review routine

type task, priority p2, release Atelier 1.1.

Add a project-local Foundry review routine `ink` (`.claude/foundry/routines/ink.toml`) and its review skills: the rules in
`ink-rules` (tokens only, no raw values, light and dark, gallery coverage), breaking changes, and contrast pairs that a
change touches.

Acceptance criteria
- `counsel.py routines list` shows `ink` with source `project`.
- On a seeded change with a raw colour, a missing gallery page and a renamed export, the review reports all three.
- On a clean change it reports no critical or medium finding.

### 13. Charter: remove the deprecated copies

type task, priority p3, release Product 1.1.

Waits for step 3 **and for two releases after it**, so it is not built with the rest of its release: remove Charter's `idea-to-spec`, `spec-format` and spec check, and the `write` pack's spec
path.

Acceptance criteria
- The old name works through the alias.
- `charter:idea-to-publish` runs with Compass on.
- Charter's tests pass.

### 14. Repo: install and README name Compass

type task, priority p3, release Product 1.0.

The persona map and decision 9 in `personas-design.md` were updated with this design. Update `scripts/install.sh` and
the README to name Compass.

Acceptance criteria
- `install.sh --plugins` installs Compass with its `--keep-data` rules intact and adds nothing to the user's settings beyond what installing a plugin does.
- The README lists Compass and Charter as Program.
