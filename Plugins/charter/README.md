# Charter

Charter is a Claude Code plugin that will build a project's Project Atlas, one page published as a Claude artifact, from
the project's own files or its tracker. The design and its step-by-step plan are in
[docs/project-atlas-design.md](../../docs/project-atlas-design.md).

It is being built. Its one command so far is `python3 scripts/atlas.py check --config <atlas.json> [--root <dir>]`, which
checks a queue of ticket files (the `files` source). `/create-project-atlas` (the skill in `Skills/create-project-atlas`) is
still the way to make an atlas. This plugin holds its own copy of the builder.

## Layout

| Path | What it holds |
| --- | --- |
| `.claude-plugin/` | The plugin and marketplace manifests |
| `scripts/atlas.py` | The entry point: `check` |
| `scripts/atlas_core/` | The builder: `build.py`, `render.py`, `sources.py`, and `backlog.py` (reads and checks the queue of ticket files) |
| `assets/` | `style.css` and `atlas.example.json` |
| `tests/` | `run.py` (builder tests), `test_files_source.py` (the files source), `test_plugin.py` (manifests), `make_fixtures.py`, `fixtures/` |

## Test

```
python3 tests/run.py
python3 -m unittest discover -s tests
```
