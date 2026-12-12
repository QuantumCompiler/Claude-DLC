# Documentation router

The documentation is split **by kind, then by application**, so each kind of document sits in one place:

| Kind | Holds |
|---|---|
| [`assistant/`](assistant/README.md) | Contributor docs: how to work on each application. Start at its `CLAUDE.md`, then SPEC, ROADMAP, MILESTONES and DEVELOPER |
| [`backlog/`](backlog/README.md) | The work queue is **Jira** (the space `{{JIRA_KEY}}`), not files here. One page, `backlog/README.md`, says how an agent reaches the queue, finds what is ready and moves an item through its lifecycle |
| [`adrs/`](adrs/README.md) | The architecture decision records, dated and append-only |
| `reference/` | Integrator-facing contracts, created with the first one |

Inside each kind but the backlog, one folder per application:

| Working on | Code | Start at | Backlog | ADRs |
|---|---|---|---|---|
| **{{APP_TITLE}}**: {{APP_PHRASE}} | `{{APP_CODE_ROOT}}` | [`assistant/{{APP}}/CLAUDE.md`](assistant/{{APP}}/CLAUDE.md) | [Jira](backlog/README.md), label `queue-{{APP}}` | [`adrs/{{APP}}/`](adrs/{{APP}}/README.md) |

<!-- guide: {{PROCESS_GUIDE}} is the path from here to the process home's guide (assistant/<app>/CLAUDE.md of the application that records repo-wide process). One row per application, in dependency order: an application others are clients of comes first. Code root is the path from the repo root. {{JIRA_KEY}} is the Jira space's key, as on the queue page; the Backlog cell names the application's label, `queue-` and its folder name. A row with no code yet (an application not built) has no label: write `-`. Delete this comment. -->

Facts that cross the boundary:

- **{{OWNERSHIP_FACT}}** <!-- guide: which application owns which capability, and which applications are clients of which over what published contract (e.g. "The web and mobile apps are clients of the backend's HTTP API, reference/backend/http-api.md; neither reimplements a rule the backend owns"). With one application, say "One application today; a second gets its own folder in each kind and a row here." Delete this comment. -->
- **Every application follows the same architecture law**: four layers — Infrastructure, Data, Business, Presentation — dependencies pointing down, regardless of language and framework (each application's ADR 0001).
- **The work queue is Jira.** Every pending item of every application is an issue in the Jira space `{{JIRA_KEY}}`, written as a ticket: a user story, the evidence, the acceptance criteria and tables for the files, the open questions and the decisions. Agents use the Atlassian MCP server to find what is ready ([What is ready for work](backlog/README.md#what-is-ready-for-work)), and Jira is the only authority on status, gates and order: no document here restates them, and an agent that cannot reach Jira stops and tells the user. [`backlog/README.md`](backlog/README.md) is the one page on reaching the queue, its shape, the lifecycle and the ticket format; the repo-wide rule is [Where new work is written down]({{PROCESS_GUIDE}}#where-new-work-is-written-down).
- **Repo-wide process lives in [`{{PROCESS_GUIDE}}`]({{PROCESS_GUIDE}}).** Versioning, the release pipeline, CI and the working process are recorded there once; the other applications' guides state their own deltas rather than repeating them.
<!-- guide: when the repository enables the Superpowers skills, add: "- **Superpowers works inside the lifecycle**: the repository enables the Superpowers skills, and [Superpowers fits the docs-first lifecycle]({{PROCESS_GUIDE}}#superpowers-fits-the-docs-first-lifecycle) maps each one onto the project's steps for every application -- the Jira ticket is the spec, plans stay out of the repo, one commit per item." When the project installs onto the user's own machine, add: "- **Development runs on the dev channel**: the installed copy is the user's production install, changed only by what a release ships; every application's development build runs on its own channel -- the rule is [Development runs on the dev channel]({{PROCESS_GUIDE}}#development-runs-on-the-dev-channel)." Delete this comment. -->
