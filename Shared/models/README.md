# Shared/models

`model_names.py` turns a Claude model id into the name people see ("claude-opus-5-6" -> "Opus 5.6"). It is standard
library only and imports nothing from any plugin.

- `model_name(value)`: the name, for any text a person reads. Anything that is not a Claude model comes back unchanged.
- `model_with_id(value)`: "Sonnet 5.6 (claude-sonnet-5-6)", for text where someone must type or copy the id.

Ids stay as they are in files, settings values, JSON output, run records, commands and logs.

## Adopting it in a plugin

1. Run `python3 Shared/models/sync.py <plugin's python folder>`. It writes `model_names.py` there, with a
   "do not edit" header.
2. Add `python3 Shared/models/sync.py <folder> --check` to the plugin's check.

`cases.json` lists inputs and their names. `Ink/react/src/models.ts` holds the same rules in TypeScript (`modelName`):
change both together.

Tests: `python3 -m unittest discover -s Shared/models`.
