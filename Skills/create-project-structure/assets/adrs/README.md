# Architecture Decision Records — {{APP_TITLE}}

The standing rules of {{APP_TITLE}}'s architecture, each written once, dated, and kept beside the reasons it exists. An ADR is **append-only history**: a changed decision is a *new* record that names the one it supersedes — never an edit that rewrites the old one. The planning system (the [backlog](../../backlog/README.md), which lives in Jira, and [MILESTONES](../../assistant/{{APP}}/MILESTONES.md)) records *what happened when*; an ADR records *what holds now and why*.

**Format.** One file per record, named for the decision alone (`layer-enforcement.md`) — the number lives in the title and this index. Each record carries **Status** (Accepted / Superseded by NNNN), **Date**, **Context** (the evidence that forced the decision), **Decision** (the rule, stated so a change can be judged against it), **Consequences**, and **Enforcement** (where the rule is mechanical — a rule with no teeth is a suggestion).

**Relation to the layer cards.** Each layer root in the source and test trees carries a short `CLAUDE.md` card that states its layer's law and links here. Cards summarize and point; only ADRs carry rationale.

## Index

| ADR | Rule |
|---|---|
| [0001](layer-enforcement.md) | Four layers, dependencies point down, regardless of language and framework |
| [0002](module-map.md) | The module map is the layer law's one declaration |
| [0003](granular-modules.md) | One concern per module |
| [0004](tests-mirror-architecture.md) | Tests live in the layer of what they test |
<!-- guide: add rows for presentation-mvvm (UI apps), surface-parity (several surfaces), backwards-compatibility (persisted state), and the project's own records. Delete this comment. -->
