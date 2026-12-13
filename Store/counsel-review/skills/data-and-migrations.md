---
name: data-and-migrations
applies: Database schemas, migrations, serialisation formats, data transformations
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Data and migrations

Find changes to stored data or its shape that could lose data, lock production, or fail to roll back.

## Investigate

- Migrations: dropping or renaming columns/tables still read by running code (deploys aren't atomic: old code runs against the new schema), adding `NOT NULL` without a default to a populated table, changing types with lossy casts.
- Locking: operations that rewrite or lock large tables (adding an index without `CONCURRENTLY`, column type changes) on tables the codebase treats as big.
- Rollback: is there a down migration, and does it restore data or just the shape? Irreversible steps should be called out.
- Backfills: run in one transaction over millions of rows, not batched, or not idempotent if re-run.
- Serialisation: changed field names or types in stored JSON, cache entries, queue messages or files — what happens to data written by the old version?
- Transformations: unit conversions, time zones, rounding, encoding, truncation.

## Levels

- **Critical** — data loss or corruption, or a migration that will break the running app or lock production.
- **Medium** — a migration that can't be rolled back cleanly, or old stored data read wrongly by new code.
- **Low** — risky but contained (a small-table lock, a missing down migration for an additive change).

## Not a finding

- Additive, nullable columns and new tables.
- Schema changes on tables the project clearly treats as tiny, unless they lose data.

## Example

```json
{
  "level": "critical",
  "title": "Column dropped while the running app still reads it",
  "file": "db/migrations/0042_drop_legacy_email.py",
  "start_line": 9,
  "end_line": 9,
  "blurb": "This drops `users.legacy_email` in the same release that stops reading it. During the deploy, old app servers are still running and will error on every query that selects it.",
  "beyond_diff": "`UserSerializer` in `api/serializers.py:22` still lists `legacy_email` on the current main branch.",
  "confidence": "medium"
}
```
