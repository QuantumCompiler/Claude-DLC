# ADR {{NNNN}} — A capability lives once and reaches every surface

**Status:** Accepted · **Date:** {{DATE}}

## Context

{{APP_TITLE}} has several surfaces — {{SURFACES}}. A decision implemented in one surface either cannot be reached from another or is reimplemented there, and two copies of a decision diverge.

## Decision

**Behavior lives once, in Business; every surface renders it.** A second copy of a decision chain for another surface is the defect. **Every capability is classified on every surface** — reachable, or deliberately absent with the reason — in one table, `{{PARITY_TABLE_PATH}}`.

## Consequences

- A change to a capability lands in Business and propagates to every surface in the same change.
- A surface that lacks a capability says so (its row's reason), rather than silently lacking it.

## Enforcement

{{PARITY_TEST}} holds the table to the registered capabilities: a capability added without a row on every surface fails.
