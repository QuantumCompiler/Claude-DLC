---
name: bugs
applies: Any change to logic: conditions, loops, arithmetic, state, null or missing values
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Bugs

Find code that does the wrong thing: it compiles, it may even pass its tests, and it still produces a wrong result for some input or state that will really happen.

## Investigate

- Read each changed function whole, not just the changed lines. Bugs live in how the new lines meet the old ones.
- Walk the edge inputs the code will meet: empty, zero, one, many, negative, the maximum, missing/`null`/`None`/`undefined`, duplicate, unsorted, unicode.
- Check conditions: inverted checks, `&&` vs `||`, `<` vs `<=`, a check that short-circuits away the important half, an early `return` that skips required work.
- Check state: a value updated in one branch but not the other, a field set after it is read, a cache not invalidated, a flag that never resets.
- Follow the changed function's callers (grep for its name): does a caller rely on behaviour this change altered — return value, order, mutation of an argument, thrown vs returned errors?
- Look at the tests for the function to learn what it is meant to do; a test asserting the old behaviour is evidence.

## Levels

- **Critical** — wrong results, data corruption or a crash on a path that normal use reaches.
- **Medium** — wrong behaviour on a realistic but uncommon input or state.
- **Low** — a latent bug: correct today only because of something fragile (an input that is never empty *yet*).

## Not a finding

- Style, naming, or "I would have written it differently".
- A theoretical input the code can provably never receive (show where it is guaranteed, or don't report).
- Anything another skill owns better (security holes, missing tests, performance) unless it is also simply wrong.

## Example

```json
{
  "level": "critical",
  "title": "Off-by-one drops the last page of results",
  "file": "src/api/paginate.ts",
  "start_line": 31,
  "end_line": 31,
  "blurb": "`Math.floor(total / pageSize)` gives the number of *full* pages, so when `total` isn't a multiple of `pageSize` the last partial page is never requested. With 45 items and a page size of 20 the client gets 40.",
  "beyond_diff": "Used by `exportAll()` in `src/jobs/export.ts:58`, so exports silently lose rows.",
  "fix": "const pages = Math.ceil(total / pageSize)",
  "fix_lang": "ts",
  "confidence": "high"
}
```
