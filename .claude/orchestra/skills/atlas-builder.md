---
name: atlas-builder
applies: Changes to create-project-atlas's builder, its page or its tests
when: ["Skills/create-project-atlas/**"]
---
# create-project-atlas: the builder and its tests

## Rules
- The tracker is the authority and the page is a copy: the page is built in one pass from the tracker as it is now. Nothing on it is typed by hand or carried over from an older build, and if the tracker cannot be read the build stops with the reason.
- The builder in `assets/atlas/` is Python 3, standard library only, and the page it writes is one self-contained HTML file.
- Every new or changed behaviour has a check in `tests/run.py`, which fails without the change. Tests build from `tests/fixtures/` only: no network, no tracker, no real project.
- The fixtures `jira-1.json`, `jira-2.json` and `github.model.json` are written by `tests/make_fixtures.py`: change that script and run it (`python3 tests/make_fixtures.py`) rather than editing them by hand; say in the reply when they were regenerated.
- A change to the page's look follows `references/design.md`; a change to what it shows follows `references/page.md`; a change to a source follows `references/sources.md`. The reference changes with the code.

## Files
- Skills/create-project-atlas/tests/run.py
- Skills/create-project-atlas/references/page.md

## Inventory
- The functions in `assets/atlas/` the job touches, and the `tests/run.py` checks that cover them, by their printed names.

## Review
- No test was loosened or removed to make the check pass.
- The light theme stays the default for a reader with no preference.
