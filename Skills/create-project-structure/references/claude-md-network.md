# The CLAUDE.md network

An agent reads the `CLAUDE.md` files on the path to the file it is editing, and the ones it is pointed at. The network is designed so that **wherever an agent lands, the right context arrives for free, and every summary points to its depth**. Four tiers:

```
CLAUDE.md                                   # 1. root pointer
documentation/CLAUDE.md                     # 2. the router
documentation/assistant/<app>/CLAUDE.md     # 3. the application's contributor guide
src/<app>/source/<layer>/CLAUDE.md          # 4. layer cards (source)
src/<app>/tests/<layer>/CLAUDE.md           #    layer cards (tests)
```

Rules for the whole network:

- **Each tier says only its own tier's facts** and links one level deeper. Nothing is said twice; a fact repeated in two files drifts in one of them.
- **Cards summarize and point; only ADRs carry rationale.**
- **Links are relative** and validated (the validator script sweeps them).
- **State facts as of today**; date decisions and attribute them.

## 1. The root pointer

Template: [assets/root-CLAUDE.md](../assets/root-CLAUDE.md). A few lines: what the repo is, "contributor docs live in `documentation/` — start at the router", and any repo-wide rule an agent must know before reading anything else (e.g. "never edit `third_party/`"). If the repo already has a root `CLAUDE.md`, **add** the pointer to it; never overwrite the user's content.

## 2. The router

Template: [assets/router-CLAUDE.md](../assets/router-CLAUDE.md). Two tables. First the kinds — `assistant/`, `backlog/` (the work queue is Jira; one page, the queue page, says how an agent reaches it), `adrs/`, `reference/` — then one row per application ("inside each kind but the backlog, one folder per application"), in dependency order (an application others are clients of first):

| Working on | Code | Start at | Backlog | ADRs |
|---|---|---|---|---|
| **The <app>**: what it is, in a phrase | `src/<app>/` | `assistant/<app>/CLAUDE.md` | Jira (linking `backlog/README.md`), label `queue-<app>` | `adrs/<app>/` |

Below the tables, **the facts that cross the boundary** — the few things true of more than one application: which application owns which capability, which is a client of which and over what contract; that the work queue is Jira (the space's key; reached with the Atlassian MCP server; the only authority on status, gates and order, restated by no document; the queue page the one statement of it); where repo-wide process (versioning, CI, release, the working process) is recorded (one guide records it; the others state only their deltas); and, where they apply, that Superpowers works inside the lifecycle and that development runs on a dev channel.

## 3. The application's contributor guide

Template: [assets/assistant/CLAUDE.md](../assets/assistant/CLAUDE.md). Sections, in order:

1. **Intro** — "project context for coding agents working on <app>"; arrived from the router; this file says *how to work*, the siblings say *what* and *why*.
2. **Reading order & the docs system** — the table of the application's contributor documents (`assistant/<app>/`), with links to the queue page (the work queue lives in Jira) and its ADRs, and the one-line lifecycle.
3. **What this is** — two to four sentences.
4. **Stack & environment** — language, framework, build, platforms, key dependencies, dev host; open choices as `_TODO:_` with the deciding item.
5. **The architecture** — the four layers, the module map, one concern per module, tests mirroring source (the ADR links), and the checks that enforce them.
6. **Invariants** — one `### ⚠ <Rule name>` section per hard rule (format below). A project with none yet says so in one line; never pad with generic advice.
7. **Codebase map** — one row per module (layer, module, one-concern phrase), pointing at the cards for detail.
8. **Working process** — where new work is written down (specced → a Jira issue under its release's epic or the application's maintenance epic, the ROADMAP line naming its key; **the work queue is Jira, and only Jira**, with the stop-and-tell-the-user rule; the **Written as a ticket** rule; being built → transitioned to In Progress before anything else; completed → MILESTONES, a comment, Done, never deleted); working a backlog item (the first ready item Jira names, claimed at once, its Open questions resolved first, one at a time, stop when done); the bare-"Continue" convention; decisions and questions; in the process home, **Superpowers fits the docs-first lifecycle** when the repository enables it, and **Development runs on the dev channel** when the project installs onto the user's machine; versioning.
9. **Implementing a feature** — the per-change checklist: tests green with the real command; lint/format; hermetic tests; the architecture rules (new module → map row + card + ADR table + test dir in the same change); each invariant's checklist line; docs updated in the same change.
10. **Code style** — only what no formatter/linter enforces; each rule dated when it was a user decision.
11. **Documentation and status** — the ship flow: MILESTONES extended; the Jira issue closed (a comment naming the MILESTONES entry and the commit, then Done — never deleted, and nothing else touched: an item it blocked becomes ready by that transition alone, and its epic is left alone); ROADMAP updated; codebase map/DEVELOPER/cards/module-map ADR updated for any module change; SPEC only on a scope change.
12. **Release and install** — how a release is cut and delivered.

### The invariant format

```markdown
### ⚠ <Rule name, stated as the rule>

**Rule.** <One or two bold-worthy sentences: what must always / never happen.>

**Why.** <What broke, or would break, without it — concretely.>

**Sub-rules.**
- <the concrete things a contributor must do or never do>

**Enforcement.** <The test, build step or check that fails when it's violated — by file name.>
```

An invariant earns its `⚠` by being project-specific, load-bearing, and ideally mechanically enforced. When a rule is first decided but not yet enforced, it lives in the **Constraints** of the Jira tickets that own it and is promoted to `⚠` when its enforcement lands.

## 4. Layer cards

Templates: [assets/cards/source-layer-card.md](../assets/cards/source-layer-card.md), [assets/cards/test-layer-card.md](../assets/cards/test-layer-card.md). One per layer root, in source and tests (where the ecosystem has no layer folder — one crate or target per module — the modules of a layer are grouped under a layer directory that holds the card, or, if the build forbids that, the card sits beside the module map named for its layer). Short — the context a model gets for free when it opens any file in the layer. Fixed fields:

**Source card** (`source/<layer>/CLAUDE.md`):

- **Position.** "<Nth> of the four (ADR 0001): <what this layer is for, in this application>."
- **Modules:** the backticked module names in this layer — exactly the map's (the layer-context check reads this line), each with a parenthetical phrase where it helps. Commands and paths on this line are written in plain text, not backticks.
- **Shape** *(Presentation of a UI app)*: the MVVM rule and `styles` (ADR link).
- **May depend on:** this layer and the ones below it — plus any finer rules (a module held to an allow-list; a module that must never import another).
- **Enforced by:** the build mechanism and the check, by name and path.
- **Changing this layer:** the recipe for a new module — its directory, its map row, its build unit, its test directory, its name on this card — and the layer's own rules (state compatibility, one implementation per decision).
- **Depth:** links to the ADRs, the contributor guide, DEVELOPER.md.

**Test card** (`tests/<layer>/CLAUDE.md`):

- **Mirror.** `tests/<layer>/<module>/` tests `source/<layer>/<module>/` (ADR 0004); a new module brings its test directory in the same change.
- **Builds as:** the test unit for this layer and what it may depend on — a test importing above its layer fails the check.
- **Support:** the shared fixtures and fakes available at this layer, each living at the lowest layer that needs it.
- **Conventions:** hermetic — no network, no real user state (guard the home directory, temp dirs only, random names for parallel runs), no real hardware/models/paid APIs; a cross-layer behavior is tested in the highest layer it touches.
- **Depth:** links.

### Module-level cards (optional)

A module large enough to have its own laws (a protocol engine, a renderer, a HAL) may carry its own short `CLAUDE.md` with the same fields scoped to the module. Use sparingly — one per layer is the norm.
