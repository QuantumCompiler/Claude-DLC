# The documentation system

The documentation is split **by kind, then by application**: each kind of document sits in one place, with one folder per application inside it. A change to one application touches one folder per kind; a fact about every application has one obvious home. The one kind with no folders is the backlog: **the work queue lives in Jira**, and the repository keeps a single page about it.

```
documentation/
  CLAUDE.md                      # the router (claude-md-network.md)
  assistant/
    README.md                    # one row per application's contributor docs
    <app>/
      CLAUDE.md                  # how to work here (claude-md-network.md)
      SPEC.md                    # what and why: scope, non-goals, principles
      ROADMAP.md                 # each release's story, its items by Jira key; ideas; non-goals
      MILESTONES.md              # the record of finished work
      DEVELOPER.md               # module-by-module reference, build/test commands, recipes
  backlog/
    README.md                    # THE QUEUE PAGE, and nothing else: how an agent reaches and changes the Jira queue
  adrs/
    README.md                    # one row per application's records
    <app>/
      README.md                  # format + index
      layer-enforcement.md  module-map.md  granular-modules.md  tests-mirror-architecture.md  …
  reference/
    README.md
    <app>/                       # integrator-facing contracts, when one exists
```

A project with one application still uses this shape, with one folder per kind: adding the second application later costs a folder per kind, a router row, a `queue-` label and a maintenance epic, not a restructure. An application with per-OS work (one codebase for several operating systems) keeps one label and one maintenance epic; an item for one OS says so in its ticket.

Links climb by kind: from `assistant/<app>/CLAUDE.md`, the queue page is `../../backlog/README.md` and the ADRs `../../adrs/<app>/…`. A Jira issue is outside the repository, so it links into it with full URLs on the default branch, and the repository names an issue by its key.

## Each document's one job

| Document | Job | Never |
|---|---|---|
| **SPEC.md** | One-liner, background, the foundational choices (dated), surfaces, scope, **non-goals**, principles, success criteria. Revised with a dated note. | a task list |
| **ROADMAP.md** | Version scheme; each release at the theme level (`- [ ]`/`- [x]` lines, each naming its Jira key or its milestone); a Maintenance section; ideas parking lot; explicit non-goals. It tells the story only. | a status, a gate, a build order, implementation detail |
| **backlog/README.md** | The queue page, the one statement of how the queue works: reaching it, how it is shaped, what is ready for work, the lifecycle, the ticket format, what stays in the repository. | an item, a status, a gate, an order: those are Jira's |
| **Jira** (not a document) | Pending work, and the record of what was done with it: one issue per item, written in the ticket format (its description HTML, laid out in coloured panels). The only authority on what is pending, ready, blocked, in progress and in what order. | a copy of itself in the repository |
| **MILESTONES.md** | Finished work, lettered milestones: goal, what was built (naming the item's key), trade-offs, how it was verified, decisions consumed. Append-mostly history. | pending work |
| **DEVELOPER.md** | Directory tree, one section per module (files, interfaces), the build/test/lint commands, the test table, "Adding a new X" recipes for every extension point. | rationale (ADRs) |
| **adrs/<app>/** | The standing rules and why, each with its enforcement. Append-only. | history of what happened when |
| **reference/<app>/** | Contracts an integrator builds against (an API, a protocol, a file format, a CLI's machine mode), pinned by conformance tests where possible. | internals |

**The lifecycle:** idea in chat → **discussed**: a ROADMAP line (+ a dated SPEC revision if product shape changes) → **specced**: a Jira issue in the ticket format, under its release's epic or its application's maintenance epic, with its labels, its "Blocks" links and its rank, and the ROADMAP line names its key → **taken**: transitioned to `In Progress` before anything else → built from the ticket → **shipped**: recorded in MILESTONES, a comment on the issue naming the milestone entry and the commit, then `Done`. A **cancelled** item gets the `cancelled` label, a comment saying why and whose call it was, then `Done`. An issue is never deleted: Done issues are the record. A release's epic closes when the release ships.

## The queue in Jira

The backlog is one **Jira space**, reached with the **Atlassian MCP server**. Two facts name it, and the user supplies both: the **site** (`<name>.atlassian.net`, which is also the `cloudId`) and the **space key** (a short uppercase key, e.g. `ACME`). The space exists before the project is constructed: creating one is the user's to do, in Jira. Everything below is written into the project's queue page ([assets/backlog/README.md](../assets/backlog/README.md)), which is the one statement of it; the guides, the router and the skills point at its sections and never restate them.

**Jira is the only authority.** What is pending, what is ready, what blocks what, what is being built and in what order are answered by asking Jira, at the moment the answer is needed. No document carries a status, a gate or a build order; ROADMAP and MILESTONES name an item by its key and tell its story. **If the Atlassian server is missing or its calls fail, an agent stops and tells the user** (it is re-authorized with `/mcp`). It never infers the queue from a document, a memory, an earlier answer in the conversation or git history.

### How the queue is shaped

| In Jira | Means |
|---|---|
| **Epic** | One of two kinds. **A release**, titled by its version alone (`v0.3.0`): all the feature work planned for that version, across every application; its description tells the release's story. **An application's maintenance**, titled `Maintenance: <Application>`: one per application, standing, never Done; bugs and upkeep that belong to no release. |
| **Story**, **Task**, **Bug** under an epic | One item, sized for one focused session: Story for a new capability, Task for upkeep with no user-visible change, Bug for behaviour that is wrong today. Feature work sits under its release's epic; a bug or upkeep under its application's maintenance epic. |
| **Subtask** | One piece of an item that was split. |
| **Status** | `To Do` (pending) · `In Progress` (a session is building it) · `Done` (shipped, or cancelled when it also carries `cancelled`). |
| **"Blocks" link** | The gate: `A blocks B` means B cannot start until A is Done. Gates name only pending work; no cycles. An item useful alone carries no gate just to mirror a narrative. |
| **Rank** | The build order: higher on the backlog builds first. |
| **Key** | `<SPACE>-<n>`, the item's identity everywhere: commits, ROADMAP, MILESTONES, other tickets. Jira assigns it; nothing is numbered by hand and nothing is ever renumbered. |
| **Summary** | The plain title: no id, no track number, no application prefix. |

Labels carry what the space's fields do not:

| Label | Means |
|---|---|
| `queue-<app>` | The application (its docs folder's name), and so which contributor docs bind the work. An item spanning two applications carries both, or is split into sibling issues linked with "Blocks" in the direction the work must be built. |
| `fix-v<x.y.z>` | The release the item is planned for, mirroring its epic's title, kept as a label so a release can be searched. An item under a maintenance epic carries none: it can be taken any time. |
| `needs-decision` | The Open questions table holds a `[user]` question; the item cannot be built until it is answered. On exactly when such a row exists. |
| `split-first` | Too big for one session: groomed into Subtasks before anyone builds it. The label comes off when the Subtasks exist; the item is Done when they all are. |
| `cancelled` | Closed without being built, with a comment saying why and whose call it was. |

There is no per-application index, no version table, no standing Architecture table and no track number. A theme inside a release is told in the release epic's description (a dated paragraph: where it came from, its headline evidence, how it split, which calls are recorded where), never a new epic. Structural reshaping measured at adoption is a Task like any other upkeep: under the application's maintenance epic, or under a release's epic when the user plans the carve for that release.

### What is ready for work

An item is **ready** when it is `To Do`, is not an Epic, carries neither `needs-decision` nor `split-first`, and every issue that blocks it is Done. The procedure, written into the queue page with the space's own key:

1. the candidates in rank order — `project = <SPACE> AND issuetype != Epic AND statusCategory = "To Do" AND (labels is EMPTY OR labels not in (needs-decision, split-first)) ORDER BY Rank ASC` — narrowed by `labels = queue-<app>`, `labels = "fix-v<x.y.z>"` or `parent = <an epic>`;
2. each candidate's links read from the top: it is ready when no "is blocked by" link points at an issue that is not Done;
3. **the next item** is the first ready one, inside the release, application or maintenance the user names. The bare-"Continue" convention takes it.

The same page lists the other questions as JQL: what is being built now (`status = "In Progress"`), what waits on the user (`labels = needs-decision`), what must be groomed first, what is left in a release, what shipped in one, the open epics, an application's maintenance.

### Taking, shipping, changing

- **Taking** an item is one transition, made first: re-read the issue (another session may have just taken it), then `In Progress`. A session that stops without shipping moves it back to `To Do` and comments on what was left.
- **Shipping** is a MILESTONES entry, a comment on the issue naming that entry and the commit, then `Done`. Nothing else is edited for the gates: an item that waited only on this one is ready the moment it is Done. The epic is left alone.
- **Changes made while building go on the ticket, in the same pass:** an answered question becomes a Decision-log row (and `needs-decision` comes off with the last `[user]` row); a new gate is a new "Blocks" link; a moved release is a changed parent epic and `fix-` label; work that belongs elsewhere is a new issue.
- **A move changes fields, never identity:** the parent epic, the `fix-` label and the rank. The key stays; no file moves; nothing slides.
- **Read back, never trust what was sent.** After any write, the issue is read again and checked: type, summary, parent, labels, links pointing the right way, rank, and the description whole — read with `expand: "renderedFields"` after a description write, so its panels are seen to be there.

## The ticket format

The description of every Story, Task and Bug is laid out in Jira's **coloured panels**, so a reader finds the same thing in the same colour on every ticket. It is still the **working spec** an agent builds from without asking anyone — the layout never thins the evidence. This is the same format as [assets/backlog/README.md](../assets/backlog/README.md)'s Ticket format (the panel table, the HTML skeleton and the rules); change both together:

| Panel | Jira's name | Holds |
|---|---|---|
| **Blue** | info | **Description**: what is wrong or missing today and what this item delivers, then the user story (a Bug: steps to reproduce, actual result, expected result, from what was actually seen), then the background. |
| **Green** | success | **Acceptance criteria**: observable outcomes, **Given** … **when** … **then** …; a criterion that is not a behaviour (a suite green, a doc updated) stays a plain line. |
| **Yellow** | warning | **Warnings and very important context**: the constraints (the repository invariants the item touches, and its own), and anything that blocks the build. A ticket with a `[user]` question opens this panel by saying it needs a decision; an item labelled `split-first` lists here the Subtasks its grooming must produce. |
| **Purple** | note | **Notes**: out of scope, links (milestones, ADRs, related tickets), and where the ticket came from. |

Between the yellow and the purple panel sit the plain sections, with no panel, because they hold tables and a Jira panel cannot contain one: **Evidence** (numbered: every measurement with its number, probe output, quote and `file:line`, each dated with its method, "measured, not guessed"; root cause, blast radius, what already works and a spike's walls are bold-led items), **Technical approach** (a table: File | Change; prose the table cannot hold; a **Reference.** paragraph for precedents; **Docs when it ships:**), **Testing** (what each suite pins, and the **Gate:** command), **Open questions** (a table: Question | Status | Answer; one row, `None open`, when empty) and **Decision log** (a table: Date | Decision | Whose call). Jira's own fields carry the type, status, parent, release and gates, so the description does not restate them.

A description is written as **HTML** (`editJiraIssue` / `createJiraIssue` with `contentFormat: "html"`), because markdown cannot express a panel. A Bug's blue panel carries `<h3>Steps to reproduce</h3>`, `<h3>Actual result</h3>` and `<h3>Expected result</h3>` in place of the user story; the yellow panel's "Needs a decision" paragraph is there only while a `[user]` question is open:

```html
<div data-type="panel-info"><h2>Description</h2><p>…</p><h3>User story</h3><p><strong>As</strong> … <strong>I want</strong> … <strong>so that</strong> …</p><h3>Background</h3><p>…</p></div>
<div data-type="panel-success"><h2>Acceptance criteria</h2><ul><li><strong>Given</strong> … <strong>when</strong> … <strong>then</strong> …</li></ul></div>
<div data-type="panel-warning"><h2>Constraints</h2><p><strong>Needs a decision:</strong> …</p><ul><li><strong>Short name.</strong> …</li></ul></div>
<h2>Evidence</h2><ol><li>…</li></ol>
<h2>Technical approach</h2><table><tr><th>File</th><th>Change</th></tr><tr><td><code>path/to/file</code></td><td>…</td></tr></table><p><strong>Reference.</strong> …</p>
<h2>Testing</h2><ul><li><strong>Suite or check.</strong> …</li><li><strong>Gate:</strong> <code>…</code></li></ul>
<h2>Open questions</h2><table><tr><th>Question</th><th>Status</th><th>Answer</th></tr><tr><td>…</td><td><code>[user]</code></td><td>…</td></tr></table>
<h2>Decision log</h2><table><tr><th>Date</th><th>Decision</th><th>Whose call</th></tr><tr><td>YYYY-MM-DD</td><td>…</td><td>the user</td></tr></table>
<div data-type="panel-note"><h2>Notes</h2><h3>Out of scope</h3><ul><li>…</li></ul><h3>Links</h3><ul><li>…</li></ul></div>
```

- **What a panel may hold**: paragraphs, headings, lists, code blocks (`<pre><code class="language-…">`). Never a table, a quote or another panel: close the panel, place the table, open the panel again.
- **Reading a ticket back** through the connector returns markdown with the panels flattened: each panel shows only as its heading (`## Description`, `## Acceptance criteria`, …), even though Jira still holds the colours. So a description is never patched in place. To change one, read the current description (never a copy read before another session's edit), make the change in that text, rebuild the **whole** description as HTML in the panel layout above, and send it with `contentFormat: "html"`; sending the markdown back would erase the panels. To check the panels took, read the issue with `expand: "renderedFields"`: the rendered description has one `<div class="panel"` per panel (blue `#deebff`, green `#e3fcef`, yellow `#fffae6`, purple `#eae6ff`).
- **Plain HTML only.** Jira refuses attributes it does not know (`<ol type="1">`, `id`, `style`, a `class` other than a code block's `language-…`): write bare tags.
- **An open question's Status** is `[user]` (a decision only the user can make: it blocks the build, the issue carries `needs-decision`, and the yellow panel opens by saying so), `[default]` (the Answer is the recorded default: the builder takes it and logs it as a dated Decision-log row; the user may veto) or `(consumed decision)` (owned by another ticket, named by key). An answered question leaves the table and becomes a Decision-log row.
- **Nothing the fields carry is written twice.** The type, the status, the release, the parent epic and the gates are Jira's fields, labels and links; scheduling is never written in the description (the release is the `fix-` label, the gates are "Blocks" links, the order is rank). Nothing is invented either: no priority, estimate or assignee.
- **Long tickets.** A description that would pass about 30,000 characters keeps every panel and section but moves its Evidence into an attached file, named in the Evidence section.
- **An Epic's description** uses the same colours. Blue: what the release is, its themes, and for each one when it was opened and from what (a spike, a report, the user's call), the headline measurements and how it split; a maintenance epic's says which application it serves. Green, a release only: done when every item under it is Done and the release is published. Yellow: what a reader must not miss (a cancelled or reversed decision, a decision waiting on the user; for a maintenance epic, that it never moves to Done). Purple: history and the list of items.
- **A comment** is plain text; panels are for descriptions.
- **Whose call** in the Decision log says "the user", never a name.
- **Links to the repository** are full URLs on the default branch. A link to another ticket is a smart link, which shows its key, title and status live: `<a href="https://<site>/browse/<KEY>-<n>" data-card-appearance="inline"></a>`. Line references into source code stay as `file:line`; a reference into another ticket names its section, never a line.
- **The fields are Jira's.** The **type** (Bug for behaviour that is wrong today, Story for a new capability, Task for upkeep with no user-visible change); the **summary** the plain title, short enough to make a commit subject from; the **parent** its epic; the **labels** as above; the gates "Blocks" links; the order its rank.
- **Why HTML, and why whole.** The connector's markdown has no panel, and its read of a description drops them, so the markdown a session reads is never what it sends: every edit, however small (one Decision-log row, one key replaced), is a rebuild of the whole description as HTML. A skill that patched a fragment, or sent the markdown back, would silently turn a ticket back into plain sections; the `renderedFields` read is what catches it.

### Open-question semantics

The Status cell of an open question is one of three tags:

- `` `[user]` `` — only for decisions genuinely the user's (product shape, taste, cost, risk appetite, anything irreversible). It **blocks** that item's build until answered, and the issue carries `needs-decision`. The Answer carries the recommendation.
- `` `[default]` `` — the Answer is the recorded default: the builder takes it, records it as a dated Decision-log row, and the user may veto.
- `` `(consumed decision)` `` — decided in another ticket or shipped; the Answer names the owner by key.

When a question is answered, it leaves the table and becomes a dated **Decision-log** row (with whose call it was), and every constraint, file row, test and criterion that branched on it is rewritten to the decided form in the same pass — one rebuild of the whole description as HTML in the panel layout; `needs-decision` and the yellow panel's "Needs a decision" line come off with the last `[user]` row; any ROADMAP line or epic description that told of it as open is updated ("answered YYYY-MM-DD").

## The queue page (`backlog/README.md`)

The one page the repository keeps of the backlog, and the only file under `backlog/`. Template: [assets/backlog/README.md](../assets/backlog/README.md). Its sections, in order, with these exact headings (everything else links to them by anchor):

1. **Intro** — the queue lives in Jira: the space's key and site; Jira is the only authority; ROADMAP and MILESTONES name items by key.
2. **`## Reaching the queue`** — the Atlassian MCP server, the `cloudId` and project key, the call for each job, and the stop-and-tell-the-user rule.
3. **`## How the queue is shaped`** — the two kinds of epic (with each application's maintenance epic named by title and key), the issue types, statuses, "Blocks" links, rank, key, summary, and the labels table (one `queue-<app>` label per application).
4. **`## What is ready for work`** — the ready rule, the candidate JQL, the link check, "the next item", and the table of other questions as JQL.
5. **`## Lifecycle`** — discussed, specced, taken, shipped, cancelled.
6. **`## Ticket format`** — the coloured panels and what each holds, the plain sections between them, the HTML a description is written in, and its rules (what a panel may hold, reading a ticket back, plain HTML only, an epic's description, a comment).
7. **`## What stays in the repository`** — SPEC, ROADMAP, MILESTONES, ADRs; none carries a status, a gate or a build order.

**Adding an application** adds one `queue-<app>` label to the labels table and one maintenance epic (`Maintenance: <Application>`, created in Jira with the user's go-ahead) to the epic row, with its key. Nothing else on the page changes.

**A project brought over from a markdown backlog** keeps two more label rows (`backlog-<old-id>` and `epic-<queue>-track-<n>`, the ids its items and tracks had, which older SPEC, ROADMAP and MILESTONES entries still cite) and dates the move in its intro. [update-and-sync.md](update-and-sync.md) has the migration.

## ADRs

Format (template [assets/adrs/adr-template.md](../assets/adrs/adr-template.md)):

```markdown
# ADR NNNN — <The rule, stated as the rule>

**Status:** Accepted · **Date:** YYYY-MM-DD

## Context
<The evidence that forced the decision.>

## Decision
<The rule, stated so a change can be judged against it.>

## Consequences
<What follows — for contributors, for the code, for the trade-offs accepted.>

## Enforcement
<Where the rule is mechanical: the test, the build step, the pipeline gate — by name. "Until X lands, review holds the line" when not yet.>
```

- Filenames name the decision alone (`layer-enforcement.md`); the number lives in the title and the index.
- **Append-only:** a changed decision is a new record naming the one it supersedes ("Superseded by NNNN", or "Accepted, with <part> superseded by NNNN"). A renamed term or section gets a dated note appended, never a rewrite of the old text.
- The starting set for every application: **0001** four layers, dependencies point down (regardless of language and framework); **0002** the module map is the layer law's one declaration (with the layer → modules → may-depend-on table); **0003** one concern per module; **0004** tests live in the layer of what they test. Add **Presentation MVVM + styles** for UI apps; **surface parity** (every capability classified on every surface) when there are several surfaces; **backwards compatibility** (persisted state is read compatibly or migrated by a named step) when the application persists user state; and whatever the project's own laws demand. Rules that bind every GUI app alike, whatever its language, may live in a shared `adrs/gui/` folder.
- With several applications, each has its own ADRs; a later application's 0001 cites the first's as precedent and restates the law for its own language.

## Validation

`scripts/validate_docs.py` checks:

- across the docs root plus every `CLAUDE.md` and `SKILL.md` in the repository: every relative link resolves — so a link into a deleted `backlog/<app>/` path, a ticket file or an index fails here;
- **the queue page**, when the repository has no markdown index (the Jira scheme): `backlog/README.md` exists, carries its six sections, and is the only document under `backlog/`;
- **legacy, for a project not yet brought over:** where a per-application markdown index still exists (`backlog/<app>/README.md` with an index table), the old checks still run and are reported as legacy — rows ↔ documents, ids, statuses, gates, ticket headers against rows, the overview against the indexes. `update` retires them by migrating the project.

Run it after every docs change; the lifecycle skills run it before reporting. What it cannot judge is Jira itself: a skill that writes to Jira validates by **reading back** — the issue, its labels and links, the ordered search of its epic — and checks that every key a document names exists and is the item the line describes.
