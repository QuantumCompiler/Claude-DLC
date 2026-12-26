# Charter

Charter is the Program Manager. It keeps a project's tickets, releases and status, and builds the Project Atlas, one page
published as a Claude artifact, from the project's own files or its tracker, and keeps the Library of every project's
atlas. Writing a spec from an idea is Product's job and now belongs to the Compass plugin. The design and its step-by-step plan are in
[docs/project-atlas-design.md](../../docs/project-atlas-design.md).

## Commands

| Command | Does |
| --- | --- |
| `/charter:create` | A new atlas for this project; adopt an atlas built with an older copied builder; add or change a ticket or release; change settings. Bare: asks which (a project with no atlas goes straight to a new one) |
| `/charter:run` | Pull, gate, build and publish; build and preview; status; answer the artifact's comments; write a spec from an idea; turn a spec into tickets. Bare: asks what you are after |
| `/charter:info` | Prints the artifact link and the local preview address, then ends |

A hidden skill, `backlog`, lets the model answer "what is next?" and write tickets and releases without a menu entry.
Another, `apply-priorities`, applies a `priorities.md` (Compass writes one) to the tickets' `priority` and `release`:
it shows each old and new value and writes only after you say "apply".
A project's settings are one file, `.claude/charter/atlas.json`; the builder stays in the plugin.

## Specs and tickets

**Deprecated (Charter 0.5.0):** writing a spec from an idea (`charter:idea-to-spec`, the `spec-format` skill and
`atlas.py draft-check specs`) moved to Compass (`/compass:run`, `compass:idea-to-spec`). Charter keeps its own copies for
two releases, so a project without Compass loses nothing; they are then removed. Tickets stay with Charter.

Charter writes specs and tickets on Orchestra's engine, as Foundry implements code on it, so it needs the Orchestra plugin
(0.20.0 or later; a dependency in the manifest). `/charter:run` talks an idea through, then runs the routine
`charter:idea-to-spec`, which writes `docs/specs/<name>.md` (a goal, a scope, testable acceptance criteria and open
questions), or `charter:spec-to-tickets`, which writes the queue's next tickets from a spec (it needs the atlas config
with a files queue). Both run the stage pack `charter:write`, and each round is checked by `atlas.py draft-check`.
You are shown what was written and asked whether it is right; nothing is built from the tickets without your yes.
A ticket may have a `## Design` section, which the page shows as a Design panel after the description.

The flow `charter:idea-to-publish` (`routines/idea-to-publish.toml`, Orchestra 0.76.0 or later) takes its first step from Compass when `compass` is in `personas.enabled` (`compass:idea-to-spec`), else from Charter's own copy (`else_run`); later steps read the spec from the step's outputs, wherever it was written. It runs the two routines
in one go: spec, a question, tickets, a question, each ticket implemented by the project's own `ticket` implementation routine
(`.claude/orchestra/routines/ticket.toml`; Charter cannot know how a project builds and checks), then `atlas.py check`.
Start it from `/charter:run` ("build this idea end to end"). A flow cannot publish: the session does that afterwards.

## The Atlas button

In the desktop app, a project with `.claude/charter/atlas.json` gets a `◆ Atlas` button in the shared row above the
prompt (the row Orchestra's and Foundry's buttons share; `vendor/ink-mod/buttonRow.tsx`, never edited here). It
reads `◆ Atlas · stale` when `atlas.py status` prints a line starting `stale`. A press runs `atlas.py serve
--background` and opens the printed `http://127.0.0.1` address in the browser pane with no model call; without a browser
pane the address is shown in a toast, and a failure (no built `index.html`, no Python) is a toast with the reason. The
status is read at session start, every two minutes and after a press, never during a render. The mod registers no
command. Outside a project with an `atlas.json` there is no button.

## Installing

```
claude plugin marketplace add <path to Claude-DLC>/Plugins/charter
claude plugin install charter@charter-local
```

Then run `/charter:create` in the project.

## The script

The skills call `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py" <command> --config <atlas.json> [--root <dir>]`:

- `check` checks a queue of ticket files (the `files` source).
- `draft-check specs|tickets [--root <dir>]` checks the specs (`docs/specs/*.md`) or the tickets that are new or changed
  against git HEAD, one line per problem and a count, exit 1 on any; `tickets` needs `--config` of a files queue.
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
- `queue priorities [--file F]` writes nothing: it prints what a priorities file would change (old and new priority and
  release, and the reason) and a token. `queue apply-priorities --token <hex> [--file F]` writes only those two fields of
  the tickets the file names, all or nothing, and only while the file, `releases.md` and those tickets are as listed.
  `--file` defaults to `docs.priorities` of `.claude/compass/compass.json`, else `docs/product/priorities.md`.

- `entry` prints this atlas's Library row as JSON, `{"path": "atlases/<id>", "data": {name, url, published, closed, total,
  building, needs_you}, "replaces": [paths of older ids]}`, from the config's `project` and `artifact.url` and the build record's summary; it stops when
  there is no url, no build, or no summary. `<id>` is the project key.
- `library [--data <dir>]` prints the recorded Library as `{"slug", "url"}` or `none`; `library --set --slug S --url U`
  records it in `<data>/library.json`; `library --page` prints the path and version of the Library page. It takes no `--config`.

A build writes `tickets/built-files.json` as `{"plugin": <version>, "commit": <HEAD sha, "" outside git>, "files": [...],
"summary": {"closed", "total", "building", "needs_you"}}`; the old bare list of files, and a record with no summary, are
still read. The summary is what the home page shows; the Library lists it.

The **Library** is one private artifact, *Project Atlas Library* (`assets/library.html`), with one card per project, read
live from its own database (`atlases/<id>`). `/charter:run` and `/charter:create` write the row after a publish;
`/charter:create` removes one; `/charter:info` prints the Library's link. See the design's "The Library".

## Layout

| Path | What it holds |
| --- | --- |
| `.claude-plugin/` | The plugin and marketplace manifests |
| `persona.json`, `packs/`, `agents/`, `prompts/write/` | The stage pack `charter:write`: its agents and prompts |
| `routines/`, `implementation-skills/` | The persona routines `idea-to-spec` and `spec-to-tickets`, the flow `idea-to-publish`, and the implementation skills `spec-format` and `ticket-format` |
| `scripts/atlas.py` | The entry point: `check`, `draft-check`, `gate`, `plan`, `published`, `status`, `build`, `serve`, `entry`, `library`, `queue` |
| `scripts/atlas_core/` | The builder: `build.py`, `render.py`, `sources.py`, and `backlog.py` (reads and checks the queue of ticket files); `queue.py` (queue next, init, new, priorities, apply-priorities); `serve.py` (the local preview server); `gate.py` (the publish gate, the build record); `plan.py` (plan, published, status); `library.py` (entry, library); `drafts.py` (draft-check) |
| `skills/` | `create`, `run` and `info` (visible) and `backlog` and `apply-priorities` (hidden), each a `SKILL.md`; `create` and `run` have `references/` |
| `references/` | The settings, the sources, the page and the design, which the skills point to |
| `assets/` | `style.css`, `library.html` (the Library page) and `atlas.example.json` |
| `hooks/` | `hooks.json` (modules only) and `register.tsx`, the Atlas button; every use of `$` stays there |
| `src/atlas.ts` | The button's pure helpers: the label, the commands' arguments, the address, the toasts, the browser pane's tools |
| `vendor/ink-mod/` | The shared button row, copied by `Ink/scripts/sync.mjs --mod`; never edited here |
| `tests/` | `mod/register.test.tsx` (the button; run by `claude plugin test`), `run.py` (builder tests), `test_library.py` (the summary, entry, library, the page), `test_files_source.py` (the files source), `test_releases.py`, `test_ticket_sections.py`, `test_gate.py` (the gate, the build record), `test_draft_check.py` (draft-check, `## Design`, the routines and pack), `test_plan.py` (plan, published, status), `test_serve_queue.py` (serve, queue), `test_apply_priorities.py` (queue priorities, apply-priorities), `test_skills.py` (the skills' front matter, links and commands), `test_plugin.py` (manifests), `make_fixtures.py`, `fixtures/` |

## Test

```
python3 tests/run.py
python3 -m unittest discover -s tests
claude plugin test Plugins/charter   # from the repository root: the mod
```
