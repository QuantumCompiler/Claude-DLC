# {{APP_TITLE}} — Spec

The product spec: what {{APP_TITLE}} is, what it is for, and the principles that shape it. The plan is in [ROADMAP.md](ROADMAP.md); the work queue is Jira ([`backlog/README.md`](../../backlog/README.md) says how to reach it); shipped work is in [MILESTONES.md](MILESTONES.md).

---

## One-liner

**{{APP_TITLE}}** is {{ONE_LINER}}.

## Background

{{BACKGROUND}}
<!-- guide: the problem, who has it, why this exists. Then the foundational choices, each dated and attributed: "Three foundational choices shape it (decided YYYY-MM-DD): 1. ... 2. ..." Delete this comment. -->

## Surfaces

{{SURFACES}}
<!-- guide: how users and integrators reach it — screens, endpoints, commands, the device's faces, the public API. One numbered line each. Delete this comment. -->

## Scope

{{SCOPE}}

## Non-goals

- {{NON_GOAL}}
<!-- guide: what it deliberately will not do, each with its reason. These are load-bearing: a later idea that collides with one is raised with the user before any item is written. Delete this comment. -->

## Principles

- **Layered, and the law is mechanical.** Four layers, dependencies pointing down, enforced by a check — see [ADR 0001](../../adrs/{{APP}}/layer-enforcement.md).
- {{PRINCIPLE}}

## Success criteria

_TODO:_ {{SUCCESS_CRITERIA}}
<!-- guide: observable outcomes that mean the product works for its users. Leave the TODO until they are genuinely known — never invented. Delete this comment. -->

---

*Revisions are dated notes inline where the text changed ("Revised YYYY-MM-DD (the user's call): …").*
