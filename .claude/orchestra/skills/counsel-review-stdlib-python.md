---
name: counsel-review-stdlib-python
applies: Any Python change in counsel-review
when: ["Plugins/counsel-review/scripts/**", "Plugins/counsel-review/tests/**", "Plugins/counsel-review/sample/**"]
---
# counsel-review: standard-library Python

## Rules
- Python imports only the standard library and the plugin's own modules: an installed plugin needs Python 3 and nothing else (no Node, no pip).
- Tests use `unittest` and run with `cd Plugins/counsel-review/tests && python3 -m unittest discover -s .`; they write only in temporary folders.

## Review
- No third-party import in `scripts/` or `tests/`.
