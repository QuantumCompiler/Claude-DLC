---
name: atlas-plugin
applies: Changes to the charter plugin
when: ["Plugins/charter/**"]
---
# Charter: the atlas plugin

## Rules
- The design is `docs/project-atlas-design.md`; a change that departs from it changes it too.
- The project's own files or its tracker are the authority and the page is a copy: it is built in one pass, nothing on it is typed by hand, and a source that cannot be read stops the build with the reason.
- Python 3, standard library only. The atlas is one self-contained HTML page with its own look, not Ink and not React.
- Every new or changed behaviour has a test that fails without the change. Tests use `tests/fixtures/` and temporary folders only: no network, no tracker, no real project.
- The fixtures `jira-1.json`, `jira-2.json` and `github.model.json` are written by `tests/make_fixtures.py`: change that script and run it rather than editing them by hand.
- The page's shape, look, settings and sources are `Plugins/charter/references/`; a change to them changes the reference too.

## Files
- docs/project-atlas-design.md

## Inventory
- The functions in `scripts/` the job touches, and the tests that cover them, by their printed names.

## Review
- No test was loosened or removed to make the check pass.
- The light theme stays the default for a reader with no preference.
