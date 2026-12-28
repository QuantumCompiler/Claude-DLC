# MCP server conventions

Step 6 of Ink's plan (`docs/ink-design.md`). These are the conventions for the servers under `MCP/`. They are written
down, not applied: each server adopts them the next time it is changed, one at a time. Start from the runnable
template, `Ink/templates/mcp-server/` (the [local checks](local-checks.md) run its
test).

## Layout

```
<server>/
  scripts/            entry points only: a thin file that adds the server folder to sys.path and calls the core
  <name>_core/        the logic; no MCP or HTTP code, so tests call it directly
  tests/              unittest (Python) or the server's own runner; one test file per core module
  config/settings.default.json   every setting, with its default
  README.md
  CHANGELOG.md
```

Standard library only where the server can manage it. Keep the MCP wiring (tool names, schemas, transport) in
`scripts/` and the behaviour in `<name>_core/`.

## Settings

One rule, the same as Orchestra's `orchestra_core/layers.py`: **built-in default < global < project**, the later layer
winning per key, and every value remembers its source (`default`, `global`, `project`).

- Default: `config/settings.default.json`, shipped with the server. It names every key; a key it does not name is
  ignored in the other layers, so a typo cannot silently do nothing.
- Global: `~/.<name>/settings.json`, moved by an environment variable (`<NAME>_HOME`) for tests.
- Project: `<project>/.<name>/settings.json`.
- A missing or unreadable file is an empty layer, never an error.
- Secrets (tokens, API keys) are never settings: read them from the environment.

The loader is `<name>_core/settings.py` in the template (about 30 lines). Ink's shared `ink_server` package does not
carry a settings loader today; it holds the HTTP handler and phone sign-in only. If two or more servers copy the
template's loader unchanged, move it into `Ink/server/ink_server/` and sync it (`Ink/scripts/sync.mjs --server`).

## README sections

In this order: a one-sentence summary; **Install** (the `claude mcp add` line or plugin entry, and requirements);
**Tools** (a table: tool, what it does); **Settings** (key, default, meaning); **Develop** (the test command);
**Changelog** (a pointer to `CHANGELOG.md`).

## Changelog style

`CHANGELOG.md`, newest version first, `## <version>` headings. One bullet per change with a bold lead saying what a
person can now do or no longer hits, then the reason in a sentence or two. Name no ticket or branch in the lead.
Match the plugins' changelogs (`Plugins/orchestra/CHANGELOG.md`).

## When a server grows a page

A server that later serves a page of its own gets, for free, from Ink:

- `ink_server.http.Handler`: quiet logging, one `send`, security headers, host and token checks, cookies, assets.
- `ink_server.phone`: the phone sign-in (code, cookie file, wrong-code counting).
- The Ink look: tokens, the React components and the mod, vendored with `Ink/scripts/sync.mjs`, in a
  `vendor/` folder of the server. Pages are React and follow `docs/ink-design.md`.

Put the page's routes in `<name>_core/` beside the logic, keep `scripts/` thin, and add its settings to
`config/settings.default.json` like any other.
