# Design: one place for every plugin's app, and reaching it away from home

Status: proposed, 2026-12-15. Part of [personas-design](personas-design.md). Design only: nothing is installed, exposed
or changed by this document.

## Goal

Orchestra's app is the one place to look across the plugins installed with it: each is a navigation path under one root
(`#/foundry/...`, `#/charter/...`). Each plugin's app still runs on its own. And the whole thing can be reached from the
phone when away from the local network, without opening the Mac to the internet.

## What exists today

| | Orchestra | Counsel Review (Foundry) | Project Atlas (Charter) |
| --- | --- | --- | --- |
| App | React on Ink, built to `app/dist` | One HTML page, moving to React on Ink | A built page per project, published as an artifact |
| Server | `127.0.0.1`, random port, token in `X-Token`, exits when idle | `127.0.0.1`, a lasting port and token (`app.json`), lives with its mod | A local preview, planned |
| Phone | LAN listener, port 8377, 6-digit code, read only | LAN listener, port 8378, code or QR, read only or writes if switched on | Through claude.ai |
| Page rules | `script-src 'self'` | `script-src 'unsafe-inline'` | Its own page |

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
| Outside access | One thing to expose | One thing to expose | Every plugin's server to expose |
| Each app alone | Needs care | Unchanged | Unchanged |

**Recommended: (b).** (a) breaks the rule that Orchestra never depends on a persona. (c) multiplies what has to be
opened to the phone.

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
  "nav": [{"route": "reviews", "label": "Reviews", "icon": "list"}],
  "remote": {"read": ["/api/reviews", "/api/review"], "write": []}
}
```

`remote` lists what may be asked from outside; anything not listed is refused.

**Finding them:** the hub lists the installed and enabled plugins (as Orchestra finds Counsel Review today) and keeps
those whose `persona.json` has an `app`. No list is kept in Orchestra.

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
- **Two rules for every app, to hold now, during the React move:** API calls and assets use **relative** addresses
  (`api/reviews`, not `/api/reviews`; Orchestra's `api.ts` uses absolute ones today), and no inline script.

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

## Reaching it outside the local network

These apps can change settings and start work on the Mac.

| | Tailscale Serve (private mesh) | Cloudflare Tunnel with Access | A public tunnel (ngrok) | Claude artifacts |
| --- | --- | --- | --- | --- |
| Who can reach the address | Only devices in the user's tailnet | Anyone reaches Cloudflare; Access decides | Anyone reaches the tunnel | The user, signed in to Claude |
| Sign-in | Tailnet membership, plus identity headers | An identity provider at Cloudflare's edge | The app's code, or ngrok's OAuth | Claude |
| TLS ends | On the Mac | At Cloudflare, which sees the traffic | At ngrok | At Claude |
| Needs | The Tailscale app on the Mac and the phone | An account and a domain | An account | Nothing running |
| Live, and can act | Yes | Yes | Yes | No: read-only snapshots |
| Mac asleep | Unreachable | Unreachable | Unreachable | Still readable |

**Recommended: Tailscale Serve**, never Funnel (its public form, which also sends no identity). Nothing is exposed
publicly, and it works the same on the home Wi-Fi. Keep artifacts for what is only read, as the atlas and Library
already do. Cloudflare is the choice only if a device that cannot join the tailnet must reach the apps; checking its
signed token without third-party libraries would mean hand-written signature checking. A public tunnel is not
recommended.

Enabling HTTPS in Tailscale publishes the Mac's machine name and tailnet name to the public certificate log, so the
machine should not be named after anything private.

### What the apps must change for it

1. **A separate remote listener**, on its own `127.0.0.1` port, is what `tailscale serve` forwards to. This matters
   most: forwarded requests arrive from this computer, so sent to the normal port they would look local and be allowed
   everything.
2. **Host and Origin:** the remote listener accepts exactly the configured `<machine>.<tailnet>.ts.net` name, and a
   write also needs that `Origin`. The local listener's checks do not change.
3. **Sign-in:** the identity header must name the configured user, **and** the device signs in once with the code. Any
   process on the Mac could forge the header on the loopback port, so it is never enough alone. The cookie is `Secure`,
   `HttpOnly`, `SameSite=Strict`, expires, and can be revoked for all devices.
4. **What is allowed:** the hub refuses anything not in the plugin's `remote` list, and tells the plugin's server the
   request is remote so it refuses it too.
5. **Settings** for all of this are changed on the Mac only, and read from the user's settings, never a repository's.
6. **A log** of remote requests that changed something.

**Look only at first.** Later, a short list of actions per plugin (mark a finding, edit a comment, stop a run) can be
switched on. Never from outside: tokens, settings, remote-access settings, installs, browsing or attaching files. Whether
starting a review or build and posting to a PR are ever allowed is the user's separate call.

### Keeping it up

Today servers live with a session or exit when idle. With remote access on, Orchestra's mod starts the hub detached and
it stays until switched off or the Mac restarts. Surviving a restart would need a login item (`launchd`), which can be
added later. A sleeping Mac is unreachable either way.

The LAN phone mode of each app stays as it is.

## Steps

| Step | Where | Does | Waits on |
| --- | --- | --- | --- |
| H0 | counsel-review, orchestra | The two app rules (relative addresses, no inline script), held during the React move | |
| H1 | Ink, orchestra | `AppShell` embedded mode; the hub: discovery, prefixes, forwarding, one navigation | H0, step A |
| H2 | counsel-review | Declares its `app` and registers its server; opens inside the hub | H1 |
| H3 | orchestra | The remote listener, sign-in and allow list, look only; the user sets up Tailscale themselves | H2 |
| H4 | project-atlas / charter | Its static entry | H1, the rename |
| H5 | orchestra, plugins | Chosen remote actions | H3, the user's list |

**Recommended place: H1 to H3 after step A and before step B.** After A, Counsel Review depends on Orchestra and has a
`persona.json`; before B, the rename is one change of id in a hub that already works. Step A and H1 both change
Orchestra, so they run one after the other.

## Not verified

- That Tailscale Serve forwards the original `Host` name to the local server, and what its current free plan includes.
- Cloudflare's requirements for a domain and plan.
- That every view works inside a frame in the desktop app's browser pane.
- How several mods' buttons can share one line.

## Decisions

Open, each with the recommendation first:

1. **The hub:** serve built apps under prefixes (b); or import views (a); or links and frames (c).
2. **Outside access:** Tailscale Serve; or Cloudflare Tunnel with Access; or read-only artifacts only; or not yet.
3. **From outside:** look only at first; or look plus a short list of actions; or everything the LAN phone mode can do.
4. **When:** after step A, before step B; or before step A; or after step B and the rename.
5. **Across restarts:** up until the Mac restarts; or a login item that brings it back.

## Sources

[Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) ·
[Tailscale HTTPS certificates](https://tailscale.com/docs/how-to/set-up-https-certificates) ·
[Cloudflare Access token validation](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/) ·
[ngrok free plan limits](https://ngrok.com/docs/pricing-limits/free-plan-limits)
