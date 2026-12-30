# Design: one place for every plugin's app

Status: decided, 2026-12-15. Part of [personas-design](personas-design.md). Design only: no plugin code changes with
this document.

## Goal

Orchestra's app is the one place to look across the plugins installed with it: each is a navigation path under one root
(`#/foundry/...`, `#/charter/...`). Each plugin's app still runs on its own. Reaching the apps from outside the local
network is not part of this design. Telling projects apart, and seeing a plugin across all of them, is
[projects-design](projects-design.md).

## What exists today

| | Orchestra | Foundry (Foundry) | Charter |
| --- | --- | --- | --- |
| App | React on Ink, built to `app/dist` | React on Ink, built to `app/dist` | A built page per project, published as an artifact |
| Server | `127.0.0.1`, random port, token in `X-Token`, exits when idle | `127.0.0.1`, a lasting port and token (`app.json`), lives with its mod | A local preview (`atlas.py serve`) |
| Phone | LAN listener, port 8377, 6-digit code, read only | LAN listener, port 8378, code or QR, read only or writes if switched on | Through claude.ai |
| Page rules | `script-src 'self'` | `script-src 'self'` | Its own page |

Each server answers only to `127.0.0.1` or `localhost` as the `Host` (the phone listeners also to the Mac's `.local`
name and address). There is no shared code between them yet; `Ink/server` and `Ink/mod` are planned.

## The hub

### Three ways to do it

| | (a) Proxy the APIs, import the views into Orchestra's app | (b) Serve each built app under a prefix | (c) Links or frames to each server |
| --- | --- | --- | --- |
| Adding a plugin | **Orchestra is rebuilt** with its views; installed plugins cannot run Node | Nothing changes in Orchestra | Nothing changes in Orchestra |
| Dependency direction | Orchestra depends on every persona | Orchestra reads a declaration | Orchestra reads an address |
| One navigation | Yes | Yes, in the hub's shell | Weak: separate pages |
| Ports and tokens in the browser | One | One | One of each per plugin |
| Each app alone | Needs care | Unchanged | Unchanged |

**Decided: (b).** (a) breaks the rule that Orchestra never depends on a persona. (c) multiplies the ports and tokens the
browser has to hold.

### How (b) works

```
browser ──> hub (Orchestra's page server, one port)
              /                     Orchestra's app: its own views, and one frame per plugin
              /p/foundry/…          Foundry's built files, from its installed folder
              /p/foundry/api/…      forwarded to Foundry's own server on 127.0.0.1, with Foundry's token added
```

- The hub's route `#/foundry/reviews/123` shows a frame of `/p/foundry/#/reviews/123`, inside the hub's side
  navigation. The app tells the hub when its own route changes, so the address can be bookmarked.
- The browser holds **one** credential, the hub's. Plugin tokens never reach it: the hub adds them as it forwards.
- A plugin's server keeps listening on `127.0.0.1` with its own token and keeps working by itself.

### How a plugin declares itself

In [`persona.json`](personas-design.md#personajson):

```json
"app": {
  "title": "Foundry",
  "icon": "bolt",
  "dist": "app/dist",
  "server": ["scripts/page_server.py"],
  "nav": [{"route": "reviews", "label": "Reviews", "icon": "list"}]
}
```

**Finding them:** the hub lists the installed and enabled plugins (as Orchestra finds Foundry today) and keeps
those whose `persona.json` has an `app`. No list is kept in Orchestra. A drawn page (below) is listed for any installed
plugin, switched off too.

**Finding a server:** a plugin's server writes `{port, token, pid}` to `~/.claude/hub/<id>.json`, readable by the user
only, when it starts: a neutral folder, so neither plugin reads the other's data. The hub uses a running server and
starts one from the declaration when there is none. A server the hub started has no session behind it, so actions that
need one (starting a review from the page) say so.

A plugin with no server declares `"static"` in place of `"server"`. **Charter** starts that way: its entry shows each
project's built atlas and the Library's link. The atlas keeps its own look, as already decided, so it sits in a frame
with its own page rules.

### One look and one navigation

- `AppShell` gains an **embedded** mode: no brand or side bar of its own; its `nav` is what the hub draws as that
  plugin's group. Alone, the app looks as it does now.
- Theme and density follow the hub (same origin, same stored choice).
- Each plugin carries its own copy of Ink. The repository's sync check keeps the copies the same; the hub shows a
  plugin's Ink version when it differs.
- **Two rules for every app:** API calls and assets use **relative** addresses (`api/reviews`, not `/api/reviews`), and
  no inline script. Foundry's app meets both; Orchestra's still calls absolute addresses.

### Tokens, page rules and trust

The hub and the framed apps share one origin, so one app's script could call the others. Installed plugins already run
code on this Mac, so the new risk is **content**: a PR comment or ticket that managed to inject script into one app
would reach every plugin and Orchestra's settings. Therefore every app served by the hub gets `script-src 'self'`,
`connect-src 'self'` and `frame-ancestors 'self'`, set by the hub and not by the plugin, and an app that needs inline
script is not embedded (it gets a link). The stronger alternative, a sandboxed frame per plugin with its own scoped
token, isolates them but costs cross-origin handling and breaks stored choices; it is not recommended for a
single-user tool.

### Scale

Adding a plugin adds a folder to serve and a server started on first open. Servers exit when idle. The side navigation
groups by plugin; past a handful, groups fold.

### The button above the prompt

The queued button plan lets each plugin add its own button without editing another, and the hub fits it: a plugin's
button opens `hub#/<id>` when the hub is running and its own app otherwise. No button names another plugin. How rows
from several mods can share one line without naming each other is that plan's to prove; it is not verified here.

## The contract, as built (H1)

- `persona.json`'s `app`: `title`, `icon`, `dist` (inside the plugin), `server` (a script inside the plugin, then its
  arguments; left out for a static app) and `nav` (`route`, `label`, `icon`).
- A plugin's server, on start, writes `<hub>/<id>.json`: `{"port", "token", "pid"}`, mode 0600. `<hub>` is
  `$CLAUDE_HUB_DIR`, else `~/.claude/hub`. A server the hub starts gets `CLAUDE_PLUGIN_DATA`, `CLAUDE_PLUGIN_ROOT` and
  `CLAUDE_HUB_DIR`.
- The hub serves the built `index.html` itself, at `/p/<id>/`: `__TOKEN__` becomes the hub's token and any other
  `content="__X__"` becomes empty. So an app's page must work with those empty.
- Calls under `/p/<id>/api/` go to the plugin's server with `X-Token` (and a `t=` query) swapped for its token.
- The sidebar has one entry per plugin; `nav` becomes tabs above that plugin's page. A plugin with no app declares
  `note` instead of `dist`: the hub shows it, with the `url` of each of its registry entries.
- **A drawn page.** An `app` with a `title` and an `icon` (an Ink icon name) and no `dist`, `note`, `server` or
  `preview` means Orchestra draws the page. The plugin must be installed (a folder beside Orchestra alone is not
  enough); it is listed whether it is on or off, with `page: true`, and it is left out of the desktop app's servers
  list. `GET /api/plugin?id=<id>&project=<key>` answers from the plugin's own files (version, the commands of its
  skills and command files with their `argument-hint`, its routines), the settings files (whether it is on for that
  project, and in `personas.enabled`) and Orchestra's run records (the runs whose routine or stage pack is
  `<id>:...`). It only reads, shows no skill `description`, and is not served where the hub shows no plugins (the phone,
  a preview without `--plugins`).
- "Open the atlas" (that `url`) is a plain link, `target="_blank"`. On `127.0.0.1` or `localhost` a left click is posted to
  `POST /api/open-artifact` instead: the hub's server runs `open https://claude.ai/artifact/<id>` (macOS; only for a
  `https://claude.ai/artifact/<id>` or `/code/artifact/<id>` address), so the default browser shows it and the desktop
  app is left as it is. If that
  answers `{"ok": false}` or fails, the link opens the https address in a new tab.
- A framed page is told it is embedded by its frame's name, `ink-embedded`; Ink's `AppShell` then draws the page alone.

## The servers list

`orchestra_core/servers.py` writes the desktop app's `.claude/launch.json` (`/orchestra:create servers`): a **Hub**
entry, Orchestra's, and one per installed plugin whose `app` has
`"preview": {"run": [script, args...], "port": N, "needs": "{project}/file"}` (`{port}`, `{project}` and `{data}` are
filled in; `needs` is optional). Entries it writes carry `"managedBy": "orchestra"`; all others are kept. No entry holds
a token. The Hub entry is `page_server.py --preview PORT --plugins`: it shows the other plugins' apps and forwards only
`GET`, because a preview's token is anyone's on this computer and so it must not start paid work or change anything in
another plugin.

## The phone

**The LAN phone mode of each app stays as it is today.** A request the hub forwards reaches a plugin from this computer,
so it would pass as local and skip that plugin's phone rules. Orchestra's phone listener therefore applies its own
(`orchestra_core/phone_plugins.py`): it shows Atelier, Charter, Compass and Foundry, forwards only the read routes it
names, refuses every write, and cuts folder paths out of the answers.

On the phone, a button that changes something is not meant to show (the one exception is Stop everything, while
`app.phone_stop` is on). Orchestra's own views hide theirs. A framed app with a `__PHONE__` slot in its page is told `1`,
a phone that only reads; which buttons it then hides is that app's own work. Foundry's does not yet hide all of its own.

## Steps

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| H0 | counsel-review, orchestra | The two app rules (relative addresses, no inline script). **Done** | |
| H1 | Ink, orchestra | `AppShell` embedded mode; the hub: discovery, prefixes, forwarding, one navigation. **Done** (Orchestra 0.13.1) | H0, step A |
| H2 | counsel-review | Declares its `app` and registers its server; opens inside the hub. **Done** (Foundry 0.14.0) | H1 |
| H3 | charter | Its static entry | H1 |

**H1 and H2 come after step A and before step B** (decided). After A, Foundry depends on Orchestra and has a
`persona.json`; before B, the rename is one change of id in a hub that already works. Step A and H1 both change
Orchestra, so they run one after the other.

## Not verified

- That every view works inside a frame in the desktop app's browser pane.
- How several mods' buttons can share one line.

## Decisions

Made by the user, 2026-12-15.

1. **Each built app is served under its own path**, in one navigation, with no Orchestra change per new plugin.
2. **The hub lands after step A**, once Foundry is driven by Orchestra, and before the Foundry rename.
