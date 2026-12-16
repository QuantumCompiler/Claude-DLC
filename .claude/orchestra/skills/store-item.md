---
name: store-item
applies: Any change to the counsel-review store (Store/counsel-review/)
when: ["Store/counsel-review/**"]
---
# The counsel-review store: shared review skills and routines

## Rules
- `skills/<name>.md` are counsel-review review skills and `routines/<name>.toml` its routines, in the plugin's formats (`Plugins/counsel-review/review-skills/`, `Plugins/counsel-review/routines/default.toml`).
- Every item carries `version`, `author` and `min-plugin`. A changed item raises its `version` above the one on `main`; `min-plugin` is the oldest plugin version that reads every key it uses.
- Names are unique across the store, and every skill a routine names is in the store.
- `store.json` is generated, never edited by hand: rebuild it with `python3 Plugins/counsel-review/scripts/counsel.py store build-index Store/counsel-review` after any change.
- A review skill is a prompt that a reviewer with shell access follows: no web addresses, network commands, paths outside the review, encoded text, or lines that try to change the reviewer's instructions.
- Nothing here changes the plugin itself (`Plugins/counsel-review/`); a change the store needs from the plugin is a follow-up for the Counsel Review session.

## Files
- Store/counsel-review/store.json
- Store/counsel-review/README.md

## Review
- Each changed file's `version` is higher than on `main`, and `store.json` lists the new checksum.
- No flagged line (see Rules) unless the job asks for it and says why.
