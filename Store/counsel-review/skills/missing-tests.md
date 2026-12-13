---
name: missing-tests
applies: Any change to behaviour in non-test code
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.4.0
---
# Missing tests

Find behaviour this change adds or alters that no test would catch breaking.

## Investigate

- List the behaviours the change adds or alters (new branches, new error paths, changed return values, new public functions).
- Find the project's tests for that code: same name under `tests/`, `__tests__/`, `*_test.*`, `*.spec.*`, `*Tests.swift`, or grep the test tree for the function name.
- For each behaviour, is there a test that would fail if the new code were reverted or broken? A test that calls the function but doesn't assert the changed outcome doesn't count.
- Removed or weakened tests in the diff (deleted asserts, `skip`, `xit`, loosened expectations): why, and is the behaviour still covered elsewhere?
- Error paths and edge cases introduced by the change (the new `if (!x)` branch) are the most often untested.
- Respect the project's conventions: if the repo has no tests at all, report once (Low), not per file.

## Levels

- **Critical** — a security-, money- or data-critical behaviour changed with no test, or an existing test for it removed or disabled.
- **Medium** — a new or changed behaviour with no test that would catch it breaking.
- **Low** — an edge case or error path of tested code left untested.

## Not a finding

- Trivial code (plain getters, re-exports, constants) or generated code.
- Code a test does exercise indirectly — name the test if you checked.
- Demanding a specific test style the project doesn't use.

## Example

```json
{
  "level": "medium",
  "title": "New rate-limit branch has no test",
  "file": "src/api/limits.py",
  "start_line": 54,
  "end_line": 61,
  "blurb": "The new branch returns 429 once a key passes 100 requests a minute, but nothing exercises it: `tests/api/test_limits.py` only covers keys under the limit, so a broken counter would ship unnoticed.",
  "beyond_diff": "`tests/api/test_limits.py` has `test_under_limit` and `test_reset`, neither crossing the threshold.",
  "confidence": "high"
}
```
