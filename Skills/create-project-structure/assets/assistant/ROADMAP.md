# {{APP_TITLE}} — Roadmap

How we work: features are discussed in chat, written up here (and in [SPEC.md](SPEC.md)), given their own Jira issue when specced, written as a ticket, then an agent takes the issue and builds it straight from its description (there is no separate TODO file — the queue is Jira, the space `{{JIRA_KEY}}`, and only Jira: [`backlog/README.md`](../../backlog/README.md)). A pending item is named here by its Jira key; this file carries no status, gate or build order. When work ships it is recorded in [MILESTONES.md](MILESTONES.md); this file stays high-level.

**Version scheme:** {{VERSIONING_SCHEME}}

---

## In progress

### {{FIRST_VERSION}} — {{FIRST_THEME}}

{{RELEASE_INTRO}}
<!-- guide: one paragraph: the release's theme and where it came from. Then one checkbox line per item, each naming its Jira key, linked to the issue: `- [ ] **Title** — one line ([{{JIRA_KEY}}-12](https://{{JIRA_SITE}}/browse/{{JIRA_KEY}}-12))`. ({{JIRA_KEY}} and {{JIRA_SITE}} are the space's key and the Atlassian site, as on the queue page.) The line tells the item's story only: no status, no gate, no order. Ticked lines link the milestone instead. Delete this comment. -->

## Maintenance

<!-- guide: bugs and upkeep that belong to no release, the items under {{APP_TITLE}}'s maintenance epic, one line each naming its Jira key; structural work (the carve measured at adoption) sits here too. Story only. "Nothing queued." when there is none. There is no "Decisions needed" section: what waits on the user is asked of Jira (the `needs-decision` label). Delete this comment. -->
Nothing queued.

## Ideas

<!-- guide: the parking lot — loose ideas not yet specced. Delete this comment. -->

## Non-goals

See [SPEC.md → Non-goals](SPEC.md#non-goals).
