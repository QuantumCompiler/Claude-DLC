# Project Atlas

A Claude Code plugin that will build a project's Project Atlas, one page published as a Claude artifact, from the
project's own files or its tracker. The design and its step-by-step plan are in
[docs/project-atlas-design.md](../../docs/project-atlas-design.md).

It is being built and has no commands yet. `/create-project-atlas` (the skill in `Skills/create-project-atlas`) is
still the way to make an atlas. This plugin holds its own copy of the builder.

## Layout

| Path | What it holds |
| --- | --- |
| `.claude-plugin/` | The plugin and marketplace manifests |
| `scripts/atlas_core/` | The builder: `build.py`, `render.py`, `sources.py` |
| `assets/` | `style.css` and `atlas.example.json` |
| `tests/` | `run.py` (builder tests), `test_plugin.py` (manifests), `make_fixtures.py`, `fixtures/` |

## Test

```
python3 tests/run.py
python3 -m unittest discover -s tests
```
