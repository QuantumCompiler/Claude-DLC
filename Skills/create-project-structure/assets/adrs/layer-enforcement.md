# ADR 0001 — Four layers, dependencies point down, regardless of language and framework

**Status:** Accepted · **Date:** {{DATE}}

## Context

{{CONTEXT}}
<!-- guide: why the law now — for a new project: "Structure drifts first when nothing holds it, and coding agents take the shortest import that compiles; a law with a mechanical check keeps every later change honest (the user's call, {{DATE}})." For adoption: the measured conformance (modules, edges, % conforming, violating edge types by root cause). For a later application: cite the first application's ADR 0001 as precedent. Delete this comment. -->

## Decision

{{APP_TITLE}} is four layers, lowest to highest:

1. **Infrastructure** — {{INFRASTRUCTURE_MEANING}}
2. **Data** — {{DATA_MEANING}}
3. **Business** — {{BUSINESS_MEANING}}
4. **Presentation** — {{PRESENTATION_MEANING}}

**A module may depend only on modules in its own layer or in any layer below it.** Dependencies point down, never up. The UI framework's (or web/request framework's) own types are confined to Presentation. The entry point is the composition root, not a module, and nothing depends on it.

## Consequences

- Adding a module means declaring its layer first; the directory states the declaration, whatever the language's module system.
- Shared types sink: anything two layers need lives at the lower one's floor.
- A framework that wants to own the application's structure gets its wishes granted inside Presentation and nowhere else.
- A change that would point an edge upward is an architecture change: a new ADR through the planning docs, never a clever import.

## Enforcement

{{ENFORCEMENT}}
<!-- guide: name the mechanism exactly — the build's per-module units, the check's file/command, what it fails on (upward edge, undeclared edge, cycle, UI framework below Presentation, entry point imported), where it runs (test command, CI) — and the proof: "every rule verified against a planted violation, {{DATE}}". Delete this comment. -->
