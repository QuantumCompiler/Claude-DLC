---
name: create-project-structure
description: Construct and maintain a project for agentic, docs-first development: a four-layer architecture (Infrastructure, Data, Business, Presentation) with mechanically enforced downward dependencies; a network of structured CLAUDE.md files; docs split by kind then by application (SPEC, ROADMAP, MILESTONES, DEVELOPER, ADRs, reference, and a backlog kept in Jira — the work queue is a Jira space reached with the Atlassian MCP server, the only authority on what is pending, ready, blocked and in what order, with one queue page in the repository saying how agents read and change it); and project-local lifecycle skills that read and write that queue. Language-, framework- and platform-agnostic. Flags: `create` (set up a new repo, adopt an existing codebase, or add an application), `update` (bring a constructed project up to this skill's spec), `sync` (carry a project's refinements back into this skill). Use when the user runs /create-project-structure with or without a flag, or asks to scaffold a project "the agentic way", adopt the docs-first scheme, add an application, bring a project up to date with the scheme, or update the skill from a project.
---

# Create Project Structure

This skill builds the scaffolding that lets coding agents develop a project **reliably, over many sessions, without the chat as memory**. It has three pillars, and they only work together:

1. **A layered architecture with teeth.** Four layers — Infrastructure, Data, Business, Presentation — with dependencies that point down only, one concern per module, tests mirroring the source tree, and a **mechanical check** that fails the build/tests on an upward or undeclared edge. Agents drift; a check does not.
2. **A network of structured `CLAUDE.md` files.** A root pointer → a documentation router → each application's contributor guide → a short *card* at every layer root of the source and test trees. An agent gets the right context for free wherever it lands, and each card points to depth (ADRs) instead of repeating it.
3. **A docs-first lifecycle.** Work is discussed in chat → a line on the ROADMAP (and SPEC on shape changes) → a **Jira issue**, written as a ticket in coloured panels, that *is* the working spec → taken (In Progress first) and built from that ticket → recorded in MILESTONES, the issue commented and moved to Done. **The backlog lives in Jira**, reached with the Atlassian MCP server: Jira alone says what is pending, ready, blocked, being built and in what order, and the repository keeps one page about it, the queue page. Decisions are dated and attributed; open questions are tagged by who owns them; ADRs carry the standing rules and their enforcement. Project-local skills run each step of the lifecycle.

It is agnostic to language, framework and platform: the *shape* is fixed, and each project supplies its mechanical analog (its build system, its import checker, its UI framework's view-model seam).

**Read the references as you reach their step** — they hold the depth this file only summarizes:

| Reference | Read at |
|---|---|
| [references/architecture.md](references/architecture.md) | Step 3 — the four layers, what they mean for each project type, module rules, Presentation's inner shape |
| [references/enforcement.md](references/enforcement.md) | Step 4 — the module map, the layering check per ecosystem, the layer-context check, proving each rule |
| [references/claude-md-network.md](references/claude-md-network.md) | Step 5 — every `CLAUDE.md` in the network, the card and invariant formats |
| [references/docs-system.md](references/docs-system.md) | Step 6 — the docs layout, the queue in Jira (epics, labels, gates, rank, what is ready), the ticket format (coloured panels, written as HTML), the queue page, question tags, ADRs, validation |
| [references/lifecycle-skills.md](references/lifecycle-skills.md) | Step 7 — the project-local skill set and each skill's contract |
| [references/update-and-sync.md](references/update-and-sync.md) | `update` and `sync` — the inventory, bringing a project up to the spec, carrying a project's refinements into this skill |

Templates live in [assets/](assets/) (placeholders `{{LIKE_THIS}}`; `<!-- guide: … -->` comments are instructions to you — act on them, then delete them). The docs validator is [scripts/validate_docs.py](scripts/validate_docs.py).

---

## 0. Which mode?

The first word of the arguments picks the mode; the words after it are the request (`create add an iOS app`, `sync ~/code/acme`). When the first word is not a flag, the whole argument is the request (`/create-project-structure add an iOS app`):

| Invocation | Mode | What it changes |
|---|---|---|
| `/create-project-structure create` | **Create** — construct a project: a new repo, an existing codebase adopted, or one more application added (below) | the repository |
| `/create-project-structure update` | **Update** — bring this project up to the skill's current spec, keeping its own content and deliberate divergences | the repository |
| `/create-project-structure sync [<path>]` | **Sync** — carry a project's refinements (the path, or the current repository) back into this skill | this skill |

**No flag:** infer the mode from the request and the repository, and say which. No documentation router → create. A router whose docs lag the spec (an old layout, a backlog still kept as markdown tickets and indexes, no queue page) → update: run its inventory and show its plan (with any **unclear** rows asked in the same message); start only on a yes. A router that matches → say the project is current and ask what is wanted (add an application?). A lagging project with a request of its own (`add an iOS app`) → do what was asked, in the project's current shape, and say that an update is due rather than running one unasked. **Sync is never inferred from the repository**: it edits this global skill, so it runs only when the user types the flag or plainly asks in words for this skill to take in a project's refinements. A request that only might mean that gets one AskUserQuestion — sync (change the skill) or update (change the project)? — before anything is touched.

### Create

Decide which of three from the repository, and say which you chose; then run steps 1–9:

- **New project** — an empty or near-empty repo. Construct everything; the first modules come from what step 1 gathers, written into the SPEC.
- **Adopt** — an existing codebase. Never move code silently. Construct the docs, the map and the check, **measure** how far the code is from the layer law (a spike: the real import graph, not an impression), and record the carve as **architecture Tasks in Jira** (under the application's maintenance epic, each with its measured edges as evidence) for later sessions to execute. Moving code in this session only when the user asks for it.
- **Add an application** — the project is already constructed (a documentation router exists). Add one application's code root, its folder in each docs kind but the backlog, its router row, its `queue-<app>` label and its standing maintenance epic (`Maintenance: <Application>`, created in Jira with the user's go-ahead, its key written into the queue page), cards and check; reuse the project's existing skills (extend their "Which application?" ladder) rather than generating a second set.

### Update and sync

Follow [references/update-and-sync.md](references/update-and-sync.md): both run its **inventory** (the project against this skill's spec, every aspect measured), then move in opposite directions. **Update** shows its plan and changes the project only on a yes; it never moves code (an architecture gap becomes a Task in Jira), brings a project still on a markdown backlog over to Jira — migrating with the `backlog-to-jira` skill, then retiring the markdown, which deletes files and so needs the user's go-ahead of its own — re-lays Jira descriptions still written as plain sections into the coloured panels, on the user's go-ahead, and validates with step 8. **Sync** backs this skill up first, classifies every difference (a generic refinement to port, project-specific content to leave, the project lagging, a conflict to ask about), ports only what the user confirms in generic words, and proves the change by watching a fresh agent fail before it and pass after it. Neither runs steps 1–7 as a whole: update borrows their templates and recipes for what the project is missing, and sync edits the templates themselves.

## 1. Gather the facts

Establish each of these from the conversation and the repo first; ask only for what is genuinely unknown, with **AskUserQuestion**, in plain language (what the choice decides and what each option costs — no jargon the user hasn't used), recommended option first. Batch up to four questions per round.

- **Project name** and a **one-liner**.
- **The applications.** One or several (e.g. a backend + a web app + a mobile app; a firmware + a desktop companion; a training pipeline + a serving API). For each: its **kind** (from the table in architecture.md), **platforms/devices**, **language**, **framework**, **build tool**, **test framework**. A choice the user hasn't made yet stays open — recorded as `_TODO:_` and as a `[user]` call, never invented.
- **How the applications relate** — which one owns which capability, and which are clients of which (e.g. "every other application is a client of the backend's API"). This becomes the router's cross-boundary facts and, often, an invariant.
- **Repository layout.** Honor an existing convention. Defaults: code at `src/<app>/` (with `source/` and `tests/` inside when the ecosystem allows), docs split by kind then by application — `documentation/{assistant,adrs,reference}/<app>/` — with the router at `documentation/CLAUDE.md` and the queue page, the backlog's one file, at `documentation/backlog/README.md`. A single-application project still gets a per-application folder in each kind — adding the second application later then costs a folder per kind, a row, a label and an epic, not a restructure.
- **The process home** — which application's contributor guide records repo-wide process (versioning, CI, release, the working process, the Superpowers mapping); default: the application the others are clients of. The other guides state only their deltas and link it.
- **The Jira site and space key** — where the work queue lives: the Atlassian site's host (`<name>.atlassian.net`) and the space's short uppercase key (e.g. `ACME`). **Always ask the user for both**; never guess them from the project's name. **The space must exist**: creating a Jira space is the user's to do, in Jira, so when there is none yet, say so and wait. Confirm the Atlassian MCP server reaches the space (a search of it answers); if the server is missing or refuses, stop and tell the user. One space holds every application's work.
- **Each application's queue label** — `queue-<app>`, `<app>` being its docs folder's name — and its maintenance epic's title, `Maintenance: <Application>`.
- **Whether the repo uses the Superpowers skills** (obra/superpowers) — then the process guide gets the mapping section and the skills name their Superpowers step.
- **Whether the project installs onto the user's own machine** (a CLI, a desktop app) — then development runs on a dev channel that never touches the user's installed copy (the operating principles).
- **Versioning and release** — the version scheme, the branch model, what a release is (a tag, a merge, a store submission, a firmware image).
- **The skill prefix** for the project-local skills (default: the project's name in kebab case, e.g. `acme-backlog-create-item`).

## 2. Show the construction plan, then build it

Before writing anything, present the plan in one message and get a yes (AskUserQuestion when there is a real choice to make in it):

- the tree: code roots, layer roots, each layer's first modules, the docs folders per kind;
- the layer→module map per application, with one phrase per module;
- the enforcement mechanism per application (step 4's table), and where it runs (test command, CI);
- Presentation's inner shape per application (MVVM + `styles` for UI apps; thin surfaces for the rest);
- the Jira site and space key, each application's `queue-<app>` label, and **what will be created in Jira**: one standing maintenance epic per application (`Maintenance: <Application>`), the first release's epic (titled by its version alone) when the first items are known, and in adopt mode the architecture Tasks of the measured carve. Writing to Jira is outward-facing: it happens only on the user's go-ahead to this plan, which names each issue to be created;
- the starting invariants and ADRs;
- the skill set to install (core, or core + optional).

Then build it in the order below. Every file you write states facts as of today (use the real date, `YYYY-MM-DD`) — a visible `_TODO:_` beats plausible filler, because these docs are what every later agent builds from.

## 3. Lay the architecture

Per [references/architecture.md](references/architecture.md):

- Create each application's layer roots — `source/infrastructure/`, `source/data/`, `source/business/`, `source/presentation/` (or the ecosystem's idiomatic equivalent: Gradle modules, Cargo crates, Swift packages/targets, Python subpackages, TS workspaces) — and the mirrored `tests/<layer>/`.
- Create the first modules **only where real content is known** (from the SPEC, or from existing code in adopt mode) — one concern per module, nameable in a phrase. No empty module scaffolding; a layer root with a card and no modules yet is fine.
- For a UI application, Presentation gets the `styles` module (design tokens, typography, colors, spacing, shared components) and every other Presentation module is `Views/` + `ViewModels/` (named in the framework's idiom where it has one). The view-model files import no UI framework. **When the `create-mvvm-architecture` skill is installed, follow its procedure for the Presentation layer's context** (its laws, framework mapping, ADRs, card fields, checklist lines and recipes) in steps 5 and 6, instead of this skill's shorter `presentation-mvvm.md` template.
- Wire the build so each module is its own unit (library, target, package, crate, project) wherever the ecosystem allows: dependency edges then become declared, reviewable facts.

## 4. Enforce it

Per [references/enforcement.md](references/enforcement.md):

1. **One declaration** — the module map: which module sits in which layer and which modules it may depend on. Prefer the build's own declaration when it can carry it (CMake module list, Gradle settings, Cargo workspace, `Package.swift`, Nx project tags); otherwise a single map file.
2. **The layering check** — the ecosystem's tool (import-linter, dependency-cruiser, ArchUnit/Konsist, go-arch-lint, NetArchTest, a link policy, …) or a small script, failing on: an upward edge, an undeclared edge, a cycle, a UI framework below Presentation, a UI framework inside `ViewModels/`, `styles` depending on a sibling.
3. **The layer-context check** — the cards' **Modules** lines and the module-map ADR's table equal the map, so the docs cannot drift from the code.
4. **Prove every rule**: plant a violation, watch the check fail naming it, remove the plant. Record that it was done (in MILESTONES or the ADR's Enforcement section). A rule never seen to fail is unverified.
5. Run both checks in the project's normal test command and in CI.

## 5. Write the CLAUDE.md network

Per [references/claude-md-network.md](references/claude-md-network.md), from the templates in [assets/](assets/):

- **Root `CLAUDE.md`** — a short pointer to the router (merge into an existing one; never overwrite it).
- **The router** `documentation/CLAUDE.md` — the kinds table, one row per application in dependency order (what it is, code root, start-at link, its Jira label, ADRs), and the facts that cross the boundary (ownership, the work queue is Jira, where repo-wide process lives, Superpowers and the dev channel where they apply).
- **Each application's `assistant/<app>/CLAUDE.md`** — reading order, what this is, stack, the architecture (layers, map, ADR links, checks), the `⚠` invariants, the codebase map, the working process (the work queue is Jira and only Jira, with the **Written as a ticket** rule, and in the process home **Superpowers fits the docs-first lifecycle** when enabled), the per-change checklist, code style, the documentation-and-status flow, release.
- **A card at every layer root** of `source/` and `tests/` — the fixed fields (Position, Modules, Shape, May depend on, Enforced by, Changing this layer, Depth). Cards summarize and point; only ADRs carry rationale.

## 6. Write the docs

Per [references/docs-system.md](references/docs-system.md), the docs split by kind, each kind but the backlog holding one folder per application:

- `assistant/README.md`, `adrs/README.md` (and `reference/README.md` once a contract exists) — one row per application ([assets/kind-README.md](assets/kind-README.md)).
- `assistant/<app>/` — `CLAUDE.md`, `SPEC.md`, `ROADMAP.md`, `MILESTONES.md`, `DEVELOPER.md`.
- `backlog/README.md` — **the queue page** ([assets/backlog/README.md](assets/backlog/README.md)), and nothing else under `backlog/`: Reaching the queue (the Atlassian MCP server, the site, the space key), How the queue is shaped (release epics and maintenance epics, issue types, statuses, "Blocks" links, rank, the labels), What is ready for work (the JQL and the link check), Lifecycle, Ticket format (the coloured panels, and the HTML a description is written in), What stays in the repository. Written even with one application. No per-application index, no ticket file, no overview, no build-order table, no status rows.
- **In Jira, on the go-ahead step 2 got:** one maintenance epic per application, titled `Maintenance: <Application>`, its description (in the epic's panel layout) saying which application it serves, left open for good; each one's key written into the queue page. A release's epic (titled by its version alone, its description the release's story) is created with the release's first item, not before. In adopt mode, the measured carve lands as architecture Tasks under the application's maintenance epic, in the ticket format. **Every description is HTML in the panel layout** (`contentFormat: "html"`: blue Description, green Acceptance criteria, yellow constraints and blockers, the table sections plain, purple Notes). Read every created issue back before reporting it, with `expand: "renderedFields"` to see the panels.
- `adrs/<app>/` — the index and the starting records: **0001 layer enforcement**, **0002 module map**, **0003 one concern per module**, **0004 tests mirror the architecture**, plus **Presentation MVVM + styles** for UI apps, and **surface parity** / **backwards compatibility** where the project has several surfaces or persisted state. Each with its Enforcement section naming the real check.
- `reference/<app>/` — integrator-facing contracts (an API, a protocol, a file format), created when the first one exists. When one application is a client of another from the start (an app over a backend's API), that contract exists at construction: create its document with what is decided and honest `_TODO:_`s, and link it from the router's ownership fact.

## 7. Install the lifecycle skills

Per [references/lifecycle-skills.md](references/lifecycle-skills.md), write the project-local skills into `<repo>/.claude/skills/<prefix>-…/SKILL.md`, with this project's real paths, Jira site and space key, labels, epic titles and commands substituted in. The **core set** (always): investigate-spike, create-spike, create-item, investigate-bug, execute-item, execute-call-resolution, maintenance-update-documents. The **optional set** (ask): execute-group, swap-item, swap-version, summarize-pull-request, summarize-release, update-release. Every skill opens by saying the queue is Jira and that it stops and tells the user when the Atlassian server cannot be reached; with more than one application, that opening carries the **"Which application?"** ladder (arguments → conversation → ask). Every skill that touches the backlog reads and writes Jira by the same rules (the reference's "What every skill that touches the backlog keeps true"): claim first, close with a comment and Done, write descriptions as HTML in the panel layout and rebuild them whole on every edit (verified through `renderedFields`), validate by reading back, restate nothing in the repository.

## 8. Validate

- `python3 <this skill>/scripts/validate_docs.py <docs-root> --repo <repo>` — every relative link in the docs, cards and skills resolves (so nothing links a ticket file or a per-application index), the queue page exists with its six sections, and `backlog/` holds nothing else. Fix until clean. (On a project not yet brought over to Jira it still runs the old index checks, and says they are legacy.)
- **Jira, read back:** each maintenance epic exists under its title and is open; every issue created during construction has its type, parent, labels and whole description, its panels rendered (`expand: "renderedFields"`); the queue page's ready-for-work search runs against the space and answers.
- The layering and layer-context checks pass, and each was seen to fail on its planted violation.
- The project builds and its (possibly empty) test suite runs green through the normal command.

## 9. Report

Tell the user: the mode; the tree created; each application's layer→module map and enforcement mechanism (and that each rule was proven against a plant); the docs written and which sections are honest `_TODO:_`s; the ADRs; the invariants; the Jira site and space, and every issue created there by key (the maintenance epics; in adopt mode, the measured conformance number and the architecture Tasks it produced); the skills installed and how to start (`/<prefix>-backlog-investigate-spike` or `/<prefix>-backlog-create-item`); every `[user]` call recorded; and the validation results.

---

## The operating principles the scheme encodes

Write these into the generated docs where they belong (CLAUDE.md's working process, the skills), and follow them while constructing:

- **The docs are the source of truth.** A later agent builds faithfully from what is written; wrong or thin content propagates into software. Honest gaps (`_TODO:_`) over invention.
- **Decisions are dated and attributed** — "the user's call, 2026-10-20" / "the default, confirmed …". A decision recorded but not propagated to the constraints, files and criteria that branched on it is drift wearing a date.
- **Questions are tagged by owner**, in the Status cell of a ticket's Open questions table: `[user]` blocks the build until answered (and the issue carries `needs-decision`); `[default]` the agent takes, records as a Decision-log row, and the user may veto; `(consumed decision)` is owned by another item and never reopened. Ask only what is genuinely the user's — with AskUserQuestion, in plain language (what the choice decides and what each option costs), the recommendation first.
- **The backlog is Jira, and Jira is its only authority.** Every pending item is a Jira issue written as a ticket, its description laid out in coloured panels (blue Description, green Acceptance criteria, yellow constraints and whatever blocks the build, purple Notes; Evidence, Technical approach, Testing, Open questions and the Decision log plain between yellow and purple, because a panel cannot hold a table). A description is written as HTML and rebuilt whole on every edit, never patched: the connector reads it back as markdown with the panels flattened. Comments are plain. Its identity is its key, its summary a plain title; its release is its parent epic and `fix-v<x.y.z>` label, its application its `queue-<app>` label, its gates "Blocks" links, its order its rank. No document restates a status, a gate or a build order: ROADMAP names pending items by key and tells the story only. References between tickets name the key and the section, never a line number.
- **No Jira, no guessing.** If the Atlassian server is missing or its calls fail, an agent stops and tells the user. It never infers what is pending, ready or next from a document, a memory or git history.
- **Spikes produce reports, never code, documents or issues.** "Execute the spike" means create the Jira issues. Building is a separate, later step, one item at a time.
- **A shipped item is closed, never deleted** — recorded in MILESTONES, its issue commented (the milestone entry and the commit) and moved to Done; what it blocked becomes ready by that transition alone. A cancelled item is labelled `cancelled`, commented and Done. A release's epic closes when the release ships; a maintenance epic never does.
- **ADRs are append-only.** A changed decision is a new record that supersedes the old one. A rule without enforcement is a suggestion — every ADR names its check.
- **Tests are hermetic**: no network, no real user state, nothing written outside the test's own temp directory; probes run in a sandbox (scratch directory, temp home); real external runs (paid APIs, real hardware, real model weights, store submissions) are the user's to start.
- **Parallel sessions share the checkout and the queue.** Transition an item to In Progress before anything else when taking it, so no other session takes it, and move it back with a comment if the build stops; stage only your own paths at commit time (a file another session also edits is staged hunk by hunk); re-read a live file, and a live issue, before writing it back.
- **Superpowers works inside the lifecycle, never beside it** (when the repo enables it): a brainstorm's written design is the Jira ticket; plans are session-only files in the session's scratchpad (or a `mktemp -d` directory), never in the repository; the ticket is the approved design at build time; one commit per shipped item. An item built in a git worktree lands back in the shared main checkout as one squash commit, staging only its paths — the worktree isolates the build, the shared checkout still holds the docs everyone edits.
- **Development never touches the user's own install** (for software installed onto the user's machine): a development build runs on its own channel — its own binary name, data directory and settings — so the production install changes only by what a release ships, and its updaters are tested for real.
- **Small, reviewable diffs.** No drive-by rewrites of untouched areas.
