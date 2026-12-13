---
name: concurrency
applies: Threads, async/await, locks, shared mutable state, background jobs, queues
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Concurrency

Find problems that only appear when things run at the same time: races, deadlocks, lost updates, forgotten awaits.

## Investigate

- Shared mutable state the change reads or writes: globals, singletons, class fields, caches, module-level dicts. Who else touches it, and from which thread, task or process?
- Check-then-act sequences (`if not exists: create`) without a lock or an atomic operation, including across processes (two web workers, two job runners).
- Async: missing `await` (a promise or coroutine never awaited), `async` work fired and forgotten, blocking calls inside async code, unbounded `Promise.all`/`gather` fan-out.
- Locks: acquired in different orders on different paths (deadlock), held across slow I/O or `await`, not released on the error path.
- Language-specific: Swift actors and `@MainActor`, Go goroutines and channel closing, Kotlin coroutine scopes, Python GIL assumptions with multiprocessing.
- Database: read-modify-write without a transaction or row lock; reliance on isolation level.

## Levels

- **Critical** — a race or deadlock on a normal path that corrupts data, double-charges, or hangs the service.
- **Medium** — a race under realistic load, or an un-awaited operation whose failure is lost.
- **Low** — thread-safety that holds only by convention.

## Not a finding

- Code that only ever runs on one thread or task (show why if unsure).
- Immutable data shared freely.

## Example

```json
{
  "level": "critical",
  "title": "Two workers can redeem the same coupon",
  "file": "app/coupons.py",
  "start_line": 23,
  "end_line": 27,
  "blurb": "The code reads `coupon.used`, then sets it in a separate statement with no transaction or row lock. Two requests arriving together both see `used = False` and both get the discount.",
  "beyond_diff": "The app runs 4 gunicorn workers (`deploy/gunicorn.conf.py:3`), so concurrent requests are normal.",
  "fix": "updated = Coupon.objects.filter(pk=coupon.pk, used=False).update(used=True)\nif not updated:\n    raise CouponAlreadyUsed()",
  "fix_lang": "python",
  "confidence": "high"
}
```
