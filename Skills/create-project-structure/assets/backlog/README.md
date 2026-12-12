# Backlog

**The work queue lives in Jira, not in this repository.** Every pending item of every application is an issue in the Jira space **{{JIRA_KEY}}** at [{{JIRA_SITE}}](https://{{JIRA_SITE}}/jira/software/projects/{{JIRA_KEY}}/boards). This page is all the repository keeps of the backlog: how an agent reads and changes the queue. The [documentation router](../CLAUDE.md) says which application a change belongs to.

<!-- guide: this file is written to {{DOCS_DIR}}/backlog/README.md, and it is the only file under backlog/: no per-application folder, no ticket file, no index, no overview. {{JIRA_SITE}} is the Atlassian site's host (e.g. acme.atlassian.net) and {{JIRA_KEY}} the space's key (e.g. ACME); both come from the user, and the space exists before this page is written. The ROADMAP and MILESTONES links in the next paragraph name one application's files: with several applications, link each one's (or say "each application's ROADMAP.md" and link the process home's). {{FIRST_VERSION}}, in the Epic row, is the first release's version, as an example of a release epic's title. Keep the six section headings below exactly as they are: the contributor guides, the router and every lifecycle skill link to them by anchor, and the docs check looks for them. A project brought over from a markdown backlog dates the move in the first paragraph ("the markdown tickets, the per-application indexes and the overview were migrated there on YYYY-MM-DD and deleted on YYYY-MM-DD; the user's call"). Delete this comment. -->

Jira is the **only authority** on what is pending, what is ready, what blocks what, what is being built and in what order. Nothing in the repository restates it: each application's [ROADMAP.md](../assistant/{{APP}}/ROADMAP.md) tells each release's story and its [MILESTONES.md](../assistant/{{APP}}/MILESTONES.md) records what shipped, and both name a pending item by its Jira key. Never answer "what is next?" from a document; ask Jira.

## Reaching the queue

Use the **Atlassian MCP server** (its tools are named `mcp__atlassian__*`, or as the session lists them), with `cloudId` `{{JIRA_SITE}}` and the project key `{{JIRA_KEY}}`.

| To do this | Call |
|---|---|
| Find issues | `searchJiraIssuesUsingJql` |
| Read one issue (description, links, attachments) | `getJiraIssue` |
| Create an issue | `createJiraIssue` |
| Change fields (description, labels, parent, summary) | `editJiraIssue` |
| Change status | `transitionJiraIssue` |
| Comment | `addOrEditJiraIssueComment` |
| Anything else (issue links, rank, attachments, deletes) | `discover`, then the `execute*` tool it names |

If the server is missing or its calls fail for authorization, **stop and tell the user** (it is re-authorized with `/mcp`). Never fall back on a document, a memory or git history to decide what to build.

## How the queue is shaped

| In Jira | Means |
|---|---|
| **Epic** | One of two kinds. **A release**, titled by its version and nothing else (`{{FIRST_VERSION}}`): all the feature work planned for that version, across every application; its description tells the release's story (its themes, where each came from, what was measured, how it split). **An application's maintenance**, titled {{MAINTENANCE_EPIC_TITLES}}: bugs and upkeep that belong to no release. A maintenance epic is standing: it never moves to Done. They are {{MAINTENANCE_EPIC_KEYS}}. |
| **Story**, **Task**, **Bug** under an epic | One item, sized for one focused session. Story for a new capability, Task for upkeep with no user-visible change, Bug for behaviour that is wrong today. Feature work sits under its release's epic; a bug or upkeep sits under its application's maintenance epic (one that touches two applications sits under the one that owns the fix and carries both `queue-` labels). |
| **Subtask** | One piece of an item that was split (see `split-first`). |
| **Status** | `To Do` (pending), `In Progress` (a session is building it), `Done` (shipped, or cancelled when it also carries `cancelled`). |
| **"Blocks" link** | The gate. `A blocks B` means B cannot start until A is Done. Gates name only pending work, never a cycle. |
| **Rank** | The build order. Higher on the backlog builds first. |
| **Key** | `{{JIRA_KEY}}-<n>` is an item's identity, everywhere: in commits, ROADMAP, MILESTONES and other tickets. |
| **Summary** | The plain title, nothing in front of it: no id, no track number, no application prefix. The application is the `queue-` label. |
| **Assignee** | The user, on every issue and epic. A new issue is assigned to them when it is created; the assignee says who owns the work, not which session is building it (that is `In Progress`). |

<!-- guide: {{MAINTENANCE_EPIC_TITLES}} is one title per application, each `Maintenance: <Application>` in backticks (e.g. `Maintenance: Backend`, `Maintenance: Web`); {{MAINTENANCE_EPIC_KEYS}} names each one's Jira key once it is created (e.g. "ACME-1 (Backend) and ACME-2 (Web)"). A new application adds its title and key here and its label below. Delete this comment. -->

Labels carry what the space's fields do not:

| Label | Means |
|---|---|
| {{QUEUE_LABELS}} | The application, and so which contributor docs bind the work (`{{DOCS_DIR}}/assistant/<app>/CLAUDE.md`). An item spanning two carries both. |
| `fix-v<x.y.z>` | The release the item is planned for, the same version as its epic's title, kept as a label so a release can be searched. An item under a maintenance epic carries none: it belongs to no release and can be taken any time. |
| `needs-decision` | The description's Open questions table holds a `[user]` question. The item cannot be built until the user answers it. |
| `split-first` | Too big for one session. It is groomed into Subtasks before anyone builds it; the label comes off when the Subtasks exist, and the item is Done when they all are. |
| `cancelled` | Closed without being built. A comment says why and whose call it was. |

<!-- guide: {{QUEUE_LABELS}} is one `queue-<app>` label per application, in backticks, `<app>` being the application's folder name (e.g. `queue-backend`, `queue-web`). Only for a project brought over from a markdown backlog, add two rows: "`backlog-<old-id>`, `epic-<queue>-track-<n>` | The id an item or track had in the markdown backlog. SPEC, ROADMAP and MILESTONES entries written before the move cite those ids; find one with `labels = backlog-<old-id>`. New issues do not get them." and "`backlog-sync` | Left by the migration. Harmless." Delete this comment. -->

## What is ready for work

An item is **ready** when all of these hold: it is `To Do`; it is not an Epic; it carries neither `needs-decision` nor `split-first`; and every issue that blocks it is Done.

1. List the candidates in build order:

   ```
   project = {{JIRA_KEY}} AND issuetype != Epic AND statusCategory = "To Do" AND (labels is EMPTY OR labels not in (needs-decision, split-first)) ORDER BY Rank ASC
   ```

   Narrow it with `AND labels = queue-<app>` (an application), `AND labels = "fix-v<x.y.z>"` (a release) or `AND parent = {{JIRA_KEY}}-<n>` (one epic).
2. For each candidate from the top, read its links (`getJiraIssue`, or ask the search for the `issuelinks` field). It is ready when no "is blocked by" link points at an issue that is not Done.
3. **The next item** is the first ready one. When the user names a release, an application or maintenance, it is the first ready one inside that.

Other questions:

| Question | JQL |
|---|---|
| What is being built now? | `project = {{JIRA_KEY}} AND status = "In Progress"` |
| What waits on the user? | `project = {{JIRA_KEY}} AND labels = needs-decision AND statusCategory != Done` |
| What must be groomed first? | `project = {{JIRA_KEY}} AND labels = split-first AND statusCategory != Done` |
| What is left in a release? | `project = {{JIRA_KEY}} AND labels = "fix-v<x.y.z>" AND statusCategory != Done ORDER BY Rank ASC` |
| What shipped in a release? | `project = {{JIRA_KEY}} AND labels = "fix-v<x.y.z>" AND statusCategory = Done` |
| The releases and maintenance queues | `project = {{JIRA_KEY}} AND issuetype = Epic AND statusCategory != Done` |
| An application's maintenance | `project = {{JIRA_KEY}} AND parent = <its maintenance epic> AND statusCategory != Done ORDER BY Rank ASC` |

## Lifecycle

1. **Discussed.** A feature is discussed in chat and gets a line in its application's ROADMAP.md (and a dated SPEC.md revision if it changes product shape).
2. **Specced.** It becomes a Jira issue under its release's epic, or its application's maintenance epic (a release with no epic yet gets one first, titled by its version), written in the [ticket format](#ticket-format), with its labels, its "Blocks" links and its rank. The ROADMAP line names the new key.
3. **Taken.** Before anything else, the session that takes it transitions it to `In Progress`, so no other session takes it. Then it confirms the Open questions with the user and builds, one item at a time. A session that stops without shipping moves it back to `To Do` and comments on what was left.
4. **Shipped.** The work is recorded in the application's MILESTONES.md. The issue gets a comment naming the milestone entry and the commit, then moves to `Done`. It is never deleted: Done issues are the record, and boards hide them. A release's epic moves to Done when the release ships; a maintenance epic never does.
5. **Cancelled.** Label `cancelled`, a comment with the reason and whose call it was, then `Done`.

Changes made while building go on the ticket, in the same pass: an answered question leaves the Open questions table and becomes a Decision-log row (and `needs-decision` comes off with the last `[user]` question); a new gate is a new "Blocks" link; a moved release is a changed parent epic and `fix-` label.

## Ticket format

Every description is laid out in Jira's **coloured panels**, so a reader finds the same thing in the same colour on every ticket. It is still the **working spec** an agent builds from without asking anyone: the layout never thins the evidence.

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
- **Links to the repository** are full URLs on the default branch (`{{REPO_FILE_URL}}/…`). A link to another ticket is a smart link, which shows its key, title and status live: `<a href="https://{{JIRA_SITE}}/browse/{{JIRA_KEY}}-<n>" data-card-appearance="inline"></a>`. Line references into source code are fine; a reference into another ticket names its section, never a line.

<!-- guide: {{REPO_FILE_URL}} is the address a file of the default branch is browsed at on the repository's host (e.g. https://github.com/<owner>/<repo>/blob/main). A repository with no host yet writes the path from the repository root in a code span instead, and says so here. A project that sets the panel layout as the user's dated preference may say so in this section's first sentence ("the user's preference, YYYY-MM-DD"). Delete this comment. -->

## What stays in the repository

| Document | Holds |
|---|---|
| `assistant/<app>/SPEC.md` | What the application is, with dated revisions. |
| `assistant/<app>/ROADMAP.md` | Each release's story and its items by key; ideas not yet specced. |
| `assistant/<app>/MILESTONES.md` | What shipped, entry by entry. |
| `adrs/<app>/` | Decisions that bind the code. |

None of them carries a status, a gate or a build order.
