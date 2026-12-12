# ADR 0003 — One concern per module

**Status:** Accepted · **Date:** {{DATE}}

## Context

Tangles start where two concerns share a module: the dependency one of them needs becomes the other's too, and an edge that would be visible between modules hides inside one.

## Decision

**A module is one concern, and stays one.** Within every layer:

- A module owns a single responsibility, nameable in a phrase; the directory name is that phrase.
- A module that accretes a second concern **splits** — ordinary maintenance, not an architecture event.
- New capability generally means a **new module**, not a bigger one.
- Module boundaries are visible to the build wherever the ecosystem allows ({{BUILD_UNIT}} per module), so a dependency is a declared edge, never an accident of a shared target.

## Consequences

- Many small modules over few large ones — short files, per-module tests, a module a reviewer can hold in their head.
- "Where does this go?" has a checkable answer: the module whose phrase describes it, or a new one.
- Chosen trade-off: more directories and build units, accepted because the real cost sits in tangles, not file count.

## Enforcement

The module map and its checks ([ADR 0002](module-map.md)); the review rule that a module description needing "and" is a split waiting; the codebase map lists one concern per row — a row that can't be written that way fails the docs pass.
