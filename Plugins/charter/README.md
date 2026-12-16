# Charter

Charter is a Claude Code plugin that will build a project's Project Atlas, one page published as a Claude artifact, from
the project's own files or its tracker. The design and its step-by-step plan are in
[docs/project-atlas-design.md](../../docs/project-atlas-design.md).

It is being built. Its commands so far, all `python3 scripts/atlas.py <command> --config <atlas.json> [--root <dir>]`:

- `check` checks a queue of ticket files (the `files` source).
- `gate [--live <built-files.json>] [--diverged] [--tickets <file>...]` refuses (one `refuse:` line, exit 1) unless the
  build may be published: on a branch with a fetchable upstream, not behind it, `gate.clean` paths unchanged, the plugin
  not older than `requires` or than the live page's, the live page's commit an ancestor of HEAD, the build passing.
- `plan [--live-files <json>]` prints the files to send (in batches that fit one publish call) and to remove, as JSON.
- `published --version <id> [--data <dir>]` records what went out, in `--data` (default `$CLAUDE_PLUGIN_DATA`).
- `status [--data <dir>]` prints `current`, `stale: <what changed>` or `never published`.

A build writes `tickets/built-files.json` as `{"plugin": <version>, "commit": <HEAD sha, "" outside git>, "files": [...]}`;
the old bare list of files is still read. `/create-project-atlas` (the skill in `Skills/create-project-atlas`) is
still the way to make an atlas. This plugin holds its own copy of the builder.

## Layout

| Path | What it holds |
| --- | --- |
| `.claude-plugin/` | The plugin and marketplace manifests |
| `scripts/atlas.py` | The entry point: `check`, `gate`, `plan`, `published`, `status` |
| `scripts/atlas_core/` | The builder: `build.py`, `render.py`, `sources.py`, and `backlog.py` (reads and checks the queue of ticket files); `gate.py` (the publish gate, the build record); `plan.py` (plan, published, status) |
| `assets/` | `style.css` and `atlas.example.json` |
| `tests/` | `run.py` (builder tests), `test_files_source.py` (the files source), `test_gate.py` (the gate, the build record), `test_plan.py` (plan, published, status), `test_plugin.py` (manifests), `make_fixtures.py`, `fixtures/` |

## Test

```
python3 tests/run.py
python3 -m unittest discover -s tests
```
