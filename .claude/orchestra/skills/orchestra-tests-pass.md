---
name: orchestra-tests-pass
applies: Every Orchestra change
when: ["Plugins/orchestra/**"]
---
# Orchestra: every test passes, and the docs stay true

## Rules
- Every existing test keeps passing: `cd Plugins/orchestra && python3 -m unittest discover -s tests` and the mod's `claude plugin test .`. A test that reads something the change replaces is pointed at what replaces it, not deleted.
- New behaviour gets a test in `tests/` (`unittest`, writing only in temporary folders) or `tests/mod/` for the mod's pure logic.
- `README.md` stays true: a changed command, setting, page, file or folder is changed there in the same change (its "Layout" table lists every top-level folder). A user-visible change gets a line in `CHANGELOG.md` under the version being built, in the file's style; a release bumps `.claude-plugin/plugin.json` and the CHANGELOG together.
- No stray files: nothing left beside the changed ones (`*.tmp*`, backups, scratch notes).

## Files
- Plugins/orchestra/README.md
- Plugins/orchestra/CHANGELOG.md

## Review
- Every new behaviour has a test; the README and CHANGELOG say what changed.
