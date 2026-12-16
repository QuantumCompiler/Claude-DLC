# Charter

Charter is a Claude Code plugin that builds a project's Project Atlas, one page published as a Claude artifact, from
the project's own files or its tracker. The design and its step-by-step plan are in
[docs/project-atlas-design.md](../../docs/project-atlas-design.md).

## Commands

| Command | Does |
| --- | --- |
| `/charter:create` | A new atlas for this project; adopt an atlas built with an older copied builder; add or change a ticket or release; change settings. Bare: asks which (a project with no atlas goes straight to a new one) |
| `/charter:run` | Pull, gate, build and publish; build and preview; status; answer the artifact's comments. Bare: asks what you are after |
| `/charter:info` | Prints the artifact link and the local preview address, then ends |

A hidden skill, `backlog`, lets the model answer "what is next?" and write tickets and releases without a menu entry.
A project's settings are one file, `.claude/charter/atlas.json`; the builder stays in the plugin.

## Installing

```
claude plugin marketplace add <path to Claude-DLC>/Plugins/charter
claude plugin install charter@charter-local
```

Then run `/charter:create` in the project.

## The script

The skills call `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py" <command> --config <atlas.json> [--root <dir>]`:

- `check` checks a queue of ticket files (the `files` source).
- `gate [--live <built-files.json>] [--diverged] [--tickets <file>...]` refuses (one `refuse:` line, exit 1) unless the
  build may be published: on a branch with a fetchable upstream, not behind it, `gate.clean` paths unchanged, the plugin
  not older than `requires` or than the live page's, the live page's commit an ancestor of HEAD, the build passing.
- `plan [--live-files <json>]` prints the files to send (in batches that fit one publish call) and to remove, as JSON.
- `published --version <id> [--data <dir>]` records what went out, in `--data` (default `$CLAUDE_PLUGIN_DATA`).
- `status [--data <dir>]` prints `current`, `stale: <what changed>` or `never published`.
- `build [--tickets <file>...]` builds into `<root>/<out>`, printing the builder's report; exits with its code.
- `serve [--port N] [--background] [--data <dir>]` serves the built folder on 127.0.0.1 only and prints
  `http://127.0.0.1:<port>/index.html`; `--background` returns at once and reuses a server already running for the folder.
- `queue next` lists the ready tickets in build order; `queue init` writes an empty queue; `queue new --title T --type X
  [--release R] [--priority p1|p2|p3] [--body-file F]` writes the next ticket and prints its path. A github or jira
  source's queue belongs to the tracker.

A build writes `tickets/built-files.json` as `{"plugin": <version>, "commit": <HEAD sha, "" outside git>, "files": [...]}`;
the old bare list of files is still read.

## Layout

| Path | What it holds |
| --- | --- |
| `.claude-plugin/` | The plugin and marketplace manifests |
| `scripts/atlas.py` | The entry point: `check`, `gate`, `plan`, `published`, `status`, `build`, `serve`, `queue` |
| `scripts/atlas_core/` | The builder: `build.py`, `render.py`, `sources.py`, and `backlog.py` (reads and checks the queue of ticket files); `queue.py` (queue next, init, new); `serve.py` (the local preview server); `gate.py` (the publish gate, the build record); `plan.py` (plan, published, status) |
| `skills/` | `create`, `run` and `info` (visible) and `backlog` (hidden), each a `SKILL.md`; `create` and `run` have `references/` |
| `references/` | The settings, the sources, the page and the design, which the skills point to |
| `assets/` | `style.css` and `atlas.example.json` |
| `tests/` | `run.py` (builder tests), `test_files_source.py` (the files source), `test_releases.py`, `test_ticket_sections.py`, `test_gate.py` (the gate, the build record), `test_plan.py` (plan, published, status), `test_serve_queue.py` (serve, queue), `test_skills.py` (the skills' front matter, links and commands), `test_plugin.py` (manifests), `make_fixtures.py`, `fixtures/` |

## Test

```
python3 tests/run.py
python3 -m unittest discover -s tests
```
