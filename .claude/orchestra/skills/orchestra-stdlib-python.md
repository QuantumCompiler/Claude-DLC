---
name: orchestra-stdlib-python
applies: Any Python change in Orchestra
when: ["Plugins/orchestra/scripts/**", "Plugins/orchestra/tests/**", "Plugins/orchestra/bench/**/*.py"]
---
# Orchestra: standard-library Python

## Rules
- Python imports only the standard library and the plugin's own modules (`orchestra`, `orchestra_core`): an installed plugin needs Python 3 and nothing else (no Node, no pip). Node is needed only to build `app/`, never to run the plugin.
- Scripts make no model calls; models are reached only through agents and skills.
- Data is written only in the plugin data folder (`CLAUDE_PLUGIN_DATA` or `--data`) or the project's `.claude/orchestra.json`, never in the plugin folder.

## Review
- No third-party import in `scripts/`, `tests/` or `bench/`.
