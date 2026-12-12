# CLAUDE.md

Project context for coding agents working on **{{APP_TITLE}}**. Read this before making changes. The root [`README.md`]({{PATH_TO_ROOT_README}}) is the public-facing overview; this file and the rest of `{{DOCS_DIR}}/assistant/{{APP}}/` are the contributor-facing detail. You arrived here from the [documentation router](../../CLAUDE.md). This file tells you **how to work here**; the sibling documents tell you **what** and **why**.

## Reading order & the docs system

`{{DOCS_DIR}}/assistant/{{APP}}/` is a docs-as-source-of-truth system — work is discussed in chat, written up here, then handed to a coding session to build. Read in this order, then pick the one that matches your intent:

| Doc | Purpose |
|---|---|
| **CLAUDE.md** (this file) | The contributor entry point: how to work, the hard rules, the codebase map. |
| [**SPEC.md**](SPEC.md) | The product spec — what {{APP_TITLE}} is, its scope, non-goals and principles. The "why". |
| [**ROADMAP.md**](ROADMAP.md) | The running board — each release at the theme level, plus ideas and explicit non-goals. |
| [**backlog/**](../../backlog/README.md) | **The work queue, which lives in Jira** (the space `{{JIRA_KEY}}`), not in this repository. The one page there says how an agent reaches the queue with the Atlassian MCP server, how it is shaped, what is ready for work, the lifecycle and the ticket format. An agent takes an issue and implements it straight from its description; on ship the work is recorded in MILESTONES.md and the issue moves to Done. |
| [**MILESTONES.md**](MILESTONES.md) | The record of finished work — what shipped and how it was built. |
| [**DEVELOPER.md**](DEVELOPER.md) | The module-by-module reference: directories, files, interfaces, build/test commands, recipes. |
| [**adrs/**](../../adrs/{{APP}}/README.md) | The standing architecture rules, each with its reason and its enforcement. |

**How work flows:** discussed in chat → a line in ROADMAP.md (and SPEC.md if product shape changes) → its own Jira issue once specced, written as a ticket → an agent takes the issue (In Progress) and builds it straight from its description → folded into MILESTONES.md, and the issue moved to Done. There is no separate TODO file and no queue in the repository: the ticket *is* the working spec, and Jira is the only authority on what is pending, ready or next ([backlog/README.md](../../backlog/README.md)).

<!-- guide: with several applications, add: "**Repo-wide process is <home>'s to record** (the router's rule): versioning, CI and release live in <link>. This file states {{APP_TITLE}}'s own rules and deltas." — or, in the home that records it, say it is recorded here. Delete this comment. -->

---

## What this is

{{WHAT_THIS_IS}}
<!-- guide: in the header above, {{DOCS_DIR}} is the documentation root from the repo root (default: documentation) and {{PATH_TO_ROOT_README}} the path from this file to the root README (default: ../../../README.md); {{JIRA_KEY}} is the Jira space's key, as on the queue page. Here, 2–4 sentences: what the application is, who uses it, its major capabilities; "See SPEC.md for scope and MILESTONES.md for what has shipped." Delete this comment. -->

## Stack & environment

- **Language / framework:** {{LANGUAGE_AND_FRAMEWORK}}
- **Build:** {{BUILD_SYSTEM_AND_ENTRY_COMMAND}}
- **Tests:** {{TEST_FRAMEWORK_AND_COMMAND}}
- **Platforms / devices:** {{PLATFORMS}}
- **Key dependencies:** {{KEY_DEPENDENCIES}}
<!-- guide: an undecided choice is "_TODO:_ decided by <item>" — never invented. Name anything third-party that must never be edited. Delete this comment. -->

---

## The architecture

Four layers, lowest to highest — **Infrastructure → Data → Business → Presentation** — and **a module depends only on its own layer or the layers below it** ([ADR 0001](../../adrs/{{APP}}/layer-enforcement.md)). The module map in `{{MODULE_MAP_PATH}}` is the one declaration of which module sits where ([ADR 0002](../../adrs/{{APP}}/module-map.md)); one concern per module ([ADR 0003](../../adrs/{{APP}}/granular-modules.md)); tests mirror the source tree ([ADR 0004](../../adrs/{{APP}}/tests-mirror-architecture.md)). Each layer root carries a short `CLAUDE.md` card with its modules and rules.

**Enforced by:** {{LAYERING_CHECK}} and {{LAYER_CONTEXT_CHECK}}, run by `{{TEST_COMMAND}}` and in CI — an upward or undeclared edge fails the run.

---

## Invariants

<!-- guide: one `### ⚠ <Rule>` section per hard, project-specific rule, in this shape:

### ⚠ <The rule, stated as the rule>

**Rule.** <what must always / never happen>

**Why.** <what broke, or would break, without it>

**Sub-rules.**
- <concrete do / never-do>

**Enforcement.** <the test or check, by file name>

The layer law above is always the first. If there are no others yet, write one line: "No further invariants recorded yet; a hard rule earns a ⚠ section here when its enforcement lands (until then it is a Constraint on the Jira tickets that own it)." Never pad with generic advice. Delete this comment. -->

---

## Codebase Map

| Layer | Module | Concern |
|---|---|---|
| Infrastructure | `{{MODULE}}` | {{ONE_PHRASE}} |
| Data | | |
| Business | | |
| Presentation | | |

The entry point `{{ENTRY_POINT}}` is the composition root, not a module. Detail per module lives in the layer cards and [DEVELOPER.md](DEVELOPER.md).

---

## Working process

### Where new work is written down

- **A new feature or theme** → first a line in [ROADMAP.md](ROADMAP.md) (and [SPEC.md](SPEC.md) if it changes scope or principles).
- **Specced** (design decided) → its own **Jira issue** under its release's epic (a release with none yet gets one first, titled by its version) or {{APP_TITLE}}'s maintenance epic, with its labels (`queue-{{APP}}` among them), its "Blocks" links and its rank, and the ROADMAP line names its key. **The work queue is Jira, and only Jira**: the space `{{JIRA_KEY}}`, for every application, reached with the Atlassian MCP server. No document in the repository holds a pending item, a status, a gate or a build order, and "what is next?" is never answered from a document, a memory or git history: an agent asks Jira, and stops and tells the user when it cannot reach it. [`backlog/README.md`](../../backlog/README.md) is the one page that defines all of it: [Reaching the queue](../../backlog/README.md#reaching-the-queue), [How the queue is shaped](../../backlog/README.md#how-the-queue-is-shaped), [What is ready for work](../../backlog/README.md#what-is-ready-for-work), the [Lifecycle](../../backlog/README.md#lifecycle) and the [Ticket format](../../backlog/README.md#ticket-format).

  **Written as a ticket**: the issue's description follows the [Ticket format](../../backlog/README.md#ticket-format), laid out in Jira's coloured panels: blue for the Description (what the item delivers, a user story — steps to reproduce, actual and expected for a bug — and the background), green for the Acceptance criteria, yellow for the constraints and anything that blocks the build (a decision waiting on the user, the Subtasks of an item labelled `split-first`), then the plain sections a panel cannot hold (numbered Evidence, Technical approach with its files table, Testing, and tables for Open questions and the Decision log), then purple for Notes (out of scope, links). A description is written as HTML (`contentFormat: "html"`) and, because the connector reads it back as markdown with the panels flattened, never patched in place: every edit rebuilds the whole description as HTML, checked with `expand: "renderedFields"`. Comments are plain text. It is still the working spec, built from without asking anyone, so the evidence and `file:line` detail stay; the ticket shape never thins them. Jira's own fields carry the type, status, parent, release and gates, so the description does not restate them.
- **Being built** → the session that takes the issue transitions it to **In Progress** before anything else, so parallel sessions see it is taken, and works straight from the ticket. Changes made while building go on the ticket in the same pass. A session that stops without shipping moves it back to To Do and comments on what was left.
- **Completed** → recorded in [MILESTONES.md](MILESTONES.md); the issue gets a comment naming the milestone entry and the commit, then moves to **Done** (see **Documentation and Status**). It is never deleted: Done issues are the record.

### Working a backlog item

When asked to work on the next item, ask Jira for **the first ready item** ([What is ready for work](../../backlog/README.md#what-is-ready-for-work): To Do, not an Epic, neither `needs-decision` nor `split-first`, every issue that blocks it Done, in Rank order), inside the release, application or maintenance epic the user names, or take the issue the user names, and transition it to In Progress at once (**Being built** above). Read its description — it is the working spec. Before writing code, resolve its **Open questions**: every `[user]` question answered by the user, every `[default]` taken and recorded as a dated Decision-log row. One item at a time; when it ships, stop and wait to be asked to continue. A bare "Continue" means: re-read this file, then take the first ready item Jira names.

### Decisions and questions

Decisions are dated and attributed ("the user's call, YYYY-MM-DD"). Open questions are tagged by owner in their table's Status cell — `[user]` blocks the build, `[default]` is taken and veto-able, `(consumed decision)` is owned elsewhere; an answered one becomes a Decision-log row, and the issue's `needs-decision` label comes off with its last `[user]` question. Ask only what is genuinely the user's, in plain language.

<!-- guide: when the project installs onto the user's own machine (a CLI, a desktop app), add, in the process home: "### Development runs on the dev channel" — the installed copy (its binary, its data directory, its settings) is the user's production install, changed only by what a release ships, so its updaters are tested for real; every development build installs and runs on its own channel (its own binary name, data directory and settings; e.g. `make install MODE=dev` → `<name>-dev` over `~/.<name>-dev`), and tests and probes use temporary homes. Name the command that builds and installs the dev channel. Delete this comment. -->

<!-- guide: when the repository enables the Superpowers skills (obra/superpowers), add a "### Superpowers fits the docs-first lifecycle" subsection here, in the process home's guide only (the other guides link it). Its parts: the setting that enables it and the one-time install command per collaborator; that the project's lifecycle governs and Superpowers works inside it (its own using-superpowers rule ranks project instructions above skills); then a table, | Lifecycle step | The project's skill | Superpowers at that step | Where the project's rule wins |, with these rows:
- A new idea discussed → create-item (create-spike for a spike's split) → brainstorming → its written design is a Jira issue, written as a ticket, where the user places it (never docs/superpowers/specs/); the brainstorm ends when the user approves the created issue, and brainstorming's hand-off to writing-plans gives way: building waits for execute-item. A throwaway build it offers is a probe in the scratchpad.
- A design question → investigate-spike → brainstorming, dispatching-parallel-agents for probes → a spike stays an evidence-only report; nothing is written until "execute the spike".
- A bug reported → investigate-bug → systematic-debugging Phases 1–3 → Phase 4 (the fix) becomes the queued item, the reproduction its failing test.
- Building an item → execute-item / execute-group → test-driven-development; for several tasks writing-plans then subagent-driven-development, in a worktree from using-git-worktrees → the ticket is the approved design (brainstorming does not run again); the plan is a session-only file outside the repository, never committed; every ruling made while building becomes a Decision-log row in the item's issue before the item ships; a ruling that would reverse a [user] decision stops the build.
- Checking the work → the ticket's Testing and Acceptance criteria → verification-before-completion, requesting-/receiving-code-review → "done" is the acceptance criteria and the docs flow, each checked by running it.
- Landing it → the documentation-and-status flow → finishing-a-development-branch → one landing: squash the item branch into the release branch as one commit per shipped item, staging only the item's own paths; never a merge into the default branch mid-release; pushing on the user's word.
- Writing a skill → .claude/skills/ → writing-skills → no push or upstream pull request without the user's word.
Close with: Superpowers' working files (.superpowers/, .claude/worktrees/, .claude/settings.local.json) are git-ignored, and a research subagent that starts without this file is given these rules in its prompt. Delete this comment. -->

### Versioning

{{VERSIONING_SCHEME}}
<!-- guide: e.g. "Feature releases are v0.x.0, patches v0.x.y; development on a branch named for the release, merged into main when done; a release is <what>." Delete this comment. -->

---

## Implementing a Feature

Every change satisfies this before merge:

- [ ] Tests for the new behavior pass and existing tests stay green: `{{TEST_COMMAND}}`.
- [ ] Format and lint are clean: `{{LINT_COMMAND}}`.
- [ ] New tests are **hermetic** — no network, no real user state, nothing written outside the test's own temporary directory; {{REAL_RESOURCE_RULE}}.
- [ ] **The layer law holds**: a new module is a directory in its layer, a row in the module map, its own build unit, a line on its layer card, a row in ADR 0002's table and a test directory in `tests/<layer>/<module>/` — all in the same change (the layer-context check fails on any one alone).
- [ ] <!-- guide: one line per invariant that needs a per-change action, and per surface-parity or compatibility rule. Delete this comment. -->
- [ ] The affected docs are updated in the same change (see **Documentation and Status**) — run `/{{PREFIX}}-maintenance-update-documents` before opening a pull request.

## Code Style

- {{STYLE_RULE}}
- Match the surrounding code's conventions; when in doubt, find the closest existing analogue and follow it.
<!-- guide: only rules no formatter or linter enforces — naming, error handling, ownership/memory, where shared helpers live. Date each rule that was a user decision. Delete this comment. -->

## Documentation and Status

When a work item ships, in the same change:

1. **Extend [MILESTONES.md](MILESTONES.md)** — goal, what was built, trade-offs, how it was verified, naming the item's Jira key.
2. **Close the Jira issue**: a comment naming the MILESTONES entry and the commit, then the transition to **Done** ([Lifecycle](../../backlog/README.md#lifecycle)). It is never deleted, and nothing else needs touching: an item it blocked becomes ready by that transition alone, and its epic is left alone (a release's moves to Done when the release ships; a maintenance epic never does).
3. **Update [ROADMAP.md](ROADMAP.md)** — tick the line, in that file's own style. ROADMAP carries no status of its own: Jira does.
4. **Update the [Codebase Map](#codebase-map), [DEVELOPER.md](DEVELOPER.md)**, and for a module added, moved or retired: its layer card, the module map and ADR 0002's table.
5. **Update [SPEC.md](SPEC.md)** only if scope, non-goals or principles changed — with a dated note.
6. **A new standing rule** gets an ADR (a changed one, a superseding ADR) and, once enforced, a `⚠` section above.

---

## Release and Install

{{RELEASE_PROCESS}}
<!-- guide: how a release is cut and delivered (tags, CI, store submission, firmware image, deploy). Two honest lines for a young project. Delete this comment. -->
