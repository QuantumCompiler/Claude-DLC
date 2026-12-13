---
name: breaking-changes
applies: Changes to public functions, types, endpoints, schemas, config or CLI flags that others call or read
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Breaking changes

Find changes that will break code, services or people relying on this code's current contract.

## Investigate

- Identify the contract surfaces the change touches: exported functions and types, HTTP/gRPC endpoints and their request/response shapes, events and message formats, database columns others read, config keys, environment variables, CLI flags, file formats.
- For each: renamed, removed, reordered, retyped, newly required, or behaving differently for the same input (including error type and status codes)?
- Find the callers: grep the repo (and sibling packages in a monorepo) for every use. Count them; name the important ones.
- Public vs internal: is it exported from the package entry point, documented, or used outside this repo (an API, an SDK)? Internal-only changes with all callers updated in the same change aren't breaking.
- Versioning: does the project version its API or keep a changelog? Is the change marked as breaking there?
- Defaults: changing a default value is a behaviour change for everyone who relied on it.

## Levels

- **Critical** — breaks existing callers or clients as written: a removed/renamed public API, a changed response shape, a required new field, with callers not updated.
- **Medium** — breaks a plausible external user, or changes behaviour (defaults, errors) without a version bump or note.
- **Low** — a deprecation or contract change that is handled but undocumented.

## Not a finding

- Internal refactors where every caller is updated in the same change.
- Additive changes: new optional fields, new endpoints, new functions.

## Example

```json
{
  "level": "critical",
  "title": "`user_id` renamed to `userId` in the orders response",
  "file": "src/api/orders/serializer.py",
  "start_line": 18,
  "end_line": 18,
  "blurb": "The orders endpoint now returns `userId` instead of `user_id`. Any client reading `user_id` gets nothing back, and there's no version bump or fallback field.",
  "beyond_diff": "The mobile app reads `user_id` in `OrderDTO.swift` (mirrored in `docs/api/orders.md`), and `reports/daily.sql` selects it from the export.",
  "confidence": "high"
}
```
