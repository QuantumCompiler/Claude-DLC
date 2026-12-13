---
name: error-handling
applies: Code that calls things that can fail: I/O, network, parsing, external processes
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Error handling

Find failures that will be hidden, mishandled, or make things worse when they happen.

## Investigate

- For every call in the change that can fail (I/O, network, parsing, database, subprocess, a function that throws or returns an error), what happens when it does?
- Swallowed errors: empty `catch`, `except: pass`, `_ = err`, a logged-and-ignored error that leaves state half-updated.
- Wrong scope: a `try` around too much (masks unrelated bugs) or too little (misses the call that fails).
- Resources: files, connections, locks, temp files, subscriptions released on every path, including the error path (`finally`, `defer`, `with`, `using`).
- Retries: unbounded, without backoff, retrying non-idempotent operations, or retrying errors that will never succeed.
- Error information: errors that lose the cause, or leak internals to users.
- Follow the callers: does anything upstream rely on this function throwing, which it now no longer does (or vice versa)?

## Levels

- **Critical** — a failure that will silently lose or corrupt data, or leave the system stuck (leaked lock, half-applied transaction).
- **Medium** — a failure that is hidden from users or operators, or a resource leaked on a realistic error path.
- **Low** — error messages that lose context, or handling that works but is fragile.

## Not a finding

- Letting an error propagate to a caller that handles it — check the caller first.
- Code paths that cannot fail (pure computation).

## Example

```json
{
  "level": "critical",
  "title": "Failed upload is reported as success",
  "file": "jobs/backup.go",
  "start_line": 77,
  "end_line": 80,
  "blurb": "The error from `client.Upload` is logged and then the function returns `nil`, so the job marks the backup complete and deletes the local copy even when the upload failed.",
  "beyond_diff": "`runBackup` in `jobs/scheduler.go:41` deletes `localPath` whenever `upload` returns nil.",
  "fix": "if err := client.Upload(ctx, localPath); err != nil {\n    return fmt.Errorf(\"upload %s: %w\", localPath, err)\n}",
  "fix_lang": "go",
  "confidence": "high"
}
```
