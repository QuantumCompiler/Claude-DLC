# Charter

Charter is the Program Manager. It keeps a project's tickets, releases and status, and builds the Project Atlas, one page
published as a Claude artifact, from the project's own files or its tracker, and keeps the Library of every project's
atlas. Writing a spec from an idea is Product's job and belongs to the Compass plugin. The design and its step-by-step plan are in
[docs/project-atlas-design.md](../../docs/project-atlas-design.md).

## Commands

| Command | Does |
| --- | --- |
| `/charter:create` | A new atlas for this project; adopt an atlas built with an older copied builder; add or change a ticket or release; change settings. Bare: asks which (a project with no atlas goes straight to a new one) |
| `/charter:run` | Pull, gate, build and publish; build and preview; status; answer the artifact's comments; turn a spec into tickets (writing a spec is `/compass:run`). Bare: asks what you are after |
| `/charter:info` | Prints the artifact link and the local preview address, then ends |

A hidden skill, `backlog`, lets the model answer "what is next?" and write tickets and releases without a menu entry.
Another, `apply-priorities`, applies a `priorities.md` (Compass writes one) to the tickets' `priority` and `release`:
it shows each old and new value and writes only after you say "apply".
A project's settings are one file, `.claude/charter/atlas.json`; the builder stays in the plugin.

## Specs and tickets

**Removed in 0.7.0:** Charter's own spec writer. Writing a spec from an idea is Compass's (`/compass:run`,
`compass:idea-to-spec`). The old name `charter:idea-to-spec` is an alias for `compass:idea-to-spec` and needs Compass on
(`compass` in the setting `personas.enabled`). Tickets stay with Charter.

Charter writes tickets on Orchestra's engine, as Foundry implements code on it, so it needs the Orchestra plugin
(a dependency in the manifest). `/charter:run` runs the routine `charter:spec-to-tickets`, which writes the queue's next
tickets from a spec (it needs the atlas config with a files queue). It runs the stage pack `charter:write`, and each
round is checked by `atlas.py draft-check tickets`. You are shown what was written and asked whether it is right; nothing
is built from the tickets without your yes. A ticket may have a `## Design` section, which the page shows as a Design
panel after the description.

The flow `charter:idea-to-publish` (`routines/idea-to-publish.toml`) goes from an idea to tickets and code in one go: a
spec written by `compass:idea-to-spec` (so Compass must be on, or the flow stops at its start), a question, tickets from
the spec, a question, each ticket implemented by the project's own `ticket` implementation routine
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
- `draft-check tickets [--root <dir>]` checks the tickets that are new against git HEAD, one line per problem and a
  count, exit 1 on any; it needs `--config` of a files queue.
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
  there is no url, no build, or no summary. `<id>` is the project key. `data` also has `cancelled` when any ticket is.
- `library [--data <dir>]` prints the recorded Library as `{"slug", "url"}` or `none`; `library --set --slug S --url U`
  records it in `<data>/library.json`; `library --page` prints the path and version of the Library page. It takes no `--config`.

A build writes `tickets/built-files.json` as `{"plugin": <version>, "commit": <HEAD sha, "" outside git>, "files": [...],
"summary": {"closed", "total", "building", "needs_you"}}`; the old bare list of files, and a record with no summary, are
still read. The summary is what the home page shows; the Library lists it. Cancelled tickets are in neither `closed` nor
`total`; the summary has `"cancelled"` only when there are some.

**When a release has shipped** (`releases.shipped_by` "closed", ticket files in git): every ticket is closed and the merge
shows, as a section of `releases.md` closed (`state: closed` or `shipped`) on the default branch, or a tag that names that
release as written (`v1.0` is not `v1.0.0`) and no other. A ticked roadmap is not enough. Until then it is under review.
With no git, no default branch, or a GitHub or Jira queue, closed tickets are enough. With `shipped_by` "tag", only a tag
counts. A tag that names no release is ignored, unless its version is below every release's.

The **Library** is one private artifact, *Project Atlas Library* (`assets/library.html`), with one card per project, read
live from its own database (`atlases/<id>`). `/charter:run` and `/charter:create` write the row after a publish;
`/charter:create` removes one; `/charter:info` prints the Library's link. See the design's "The Library".

## Layout

| Path | What it holds |
| --- | --- |
| `.claude-plugin/` | The plugin and marketplace manifests |
| `persona.json`, `packs/`, `agents/`, `prompts/write/` | The stage pack `charter:write`: its agents and prompts |
| `routines/`, `implementation-skills/` | The persona routine `spec-to-tickets`, the flows `idea-to-publish`, `apply-priorities` and `atlas-check`, and the implementation skill `ticket-format` |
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
