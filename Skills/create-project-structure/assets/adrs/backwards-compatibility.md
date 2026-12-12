# ADR {{NNNN}} — Older versions' state keeps working

**Status:** Accepted · **Date:** {{DATE}}

## Context

{{APP_TITLE}} persists state its users own — {{PERSISTED_STATE}}. An upgrade that cannot read it, or silently rewrites it, costs the user their data or their trust.

## Decision

**State written by an older version is read compatibly, or migrated by a named, tested step.** Formats and protocols change additively: new fields are optional, unknown fields are tolerated, nothing is renamed or removed without a migration and a superseding record.

## Consequences

- Every format change ships with a fixture of the previous version's state and a test reading it.
- A breaking change is a new ADR with its migration, never a silent edit.

## Enforcement

{{COMPAT_TESTS}} read the recorded fixtures of every released version's state.
