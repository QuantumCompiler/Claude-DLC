#!/usr/bin/env python3
"""The Orchestra app's local server (/orchestra:info open and /orchestra:create settings).

Serves app/dist/index.html (the built React app, with its files under app/dist/assets/) on 127.0.0.1, reads what
its pages show through orchestra_core.views, and reads and saves the settings through orchestra_core.settings, which
checks every value and writes a scope's file all or nothing.

The app has a short, lasting address, http://127.0.0.1:<port>/orchestra, whose port and key are kept in app.json in
the data folder (orchestra_core.address). Each session starts its own server: it takes that port when free, or from
a server that proves it holds the key and is the same session's or has had no page for 30 seconds; else it takes a
free port and says so ("fixed": false).

It prints one JSON line, {"port", "token", "url", "home", "fixed"}, once it listens. url opens the page once and
hands it the key, which the page keeps; home is the short address. It answers API calls only with the key, only
requests that name 127.0.0.1 or localhost as their host, and it exits by itself once the page has not checked in
for IDLE_SECONDS (the tab was closed), unless a session started it (--owner) and it holds the lasting port. If
<data>/ui/custom.css exists, the page links it after its own styles (served at /custom.css, no token; no other file
of ui/ is served). Standard library only.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
from collections import deque
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import orchestra  # noqa: E402
from orchestra_core import approvals, approve, discovery, flavor, gates, hub, ledger, phone, views  # noqa: E402  (orchestra_core puts vendor/ink-server on sys.path)
from orchestra_core import address  # noqa: E402
from orchestra_core import home_icon, phone_plugins, phone_port, qr  # noqa: E402
from orchestra_core import autonomous_page, stop_all  # noqa: E402
from orchestra_core import nest_tree  # noqa: E402
from orchestra_core import page_fresh  # noqa: E402
from orchestra_core import plugin_page  # noqa: E402
from orchestra_core import project_key as pkey  # noqa: E402
from orchestra_core import provenance  # noqa: E402
from orchestra_core import release_budget  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402
from ink_server import http as ink_http  # noqa: E402

IDLE_SECONDS = 600
MAX_BODY = 1 << 20
MAX_FORWARD = 32 << 20   # a plugin's request body, passed through
ASSET_TYPES = ink_http.ASSET_TYPES
CUSTOM_CSS = 'custom.css'  # <data>/ui/custom.css: the person's own look, linked after the built-in styles
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
               "connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
APP = Path(__file__).resolve().parent.parent / 'app'
ATLAS_KEY = re.compile(r'^[A-Za-z0-9_.-]+$')  # a project key of the registry: one folder name
# in the atlas's index.html. An address outside leaves the frame, in a new tab. The published atlas's "← Library" link
# (a claude.ai address, which would ask the person to sign in) is the hub's own Back to Charter here: the hub's page
# listens for the message; opened on its own, the atlas goes to the hub's Charter view itself.
ATLAS_LINKS = ("<script>document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest("
               "'a[href]');if(!a)return;if(a.classList.contains('libback')){e.preventDefault();e.stopPropagation();"
               "if(parent!==window)parent.postMessage({orchestraAtlas:'library'},location.origin);"
               "else location.href='/#/charter';return}"
               "if(/^https?:/i.test(a.getAttribute('href'))){a.target='_blank';"
               "a.rel='noopener noreferrer'}},true)</script>")


def atlas_data(files: dict) -> str:
    """The script that answers the atlas's own fetch() of its ticket files from the page: a sandboxed page has no
    origin to fetch with. It goes ahead of the atlas's scripts."""
    data = json.dumps(files).replace('<', '\\u003c')
    return (f"<script>(function(){{var f={data};window.fetch=function(u){{u=String(u);"
            "return Object.prototype.hasOwnProperty.call(f,u)?Promise.resolve(new Response(f[u])):"
            "Promise.reject(new TypeError('not in this atlas'))}})()</script>")


ARTIFACT_URL = re.compile(r'https://claude\.ai/(?:code/)?artifact/([A-Za-z0-9_-]{8,64})/?')


def artifact_id(url) -> str | None:
    """The id of an https://claude.ai/artifact/<id> (or /code/artifact/<id>) address, else None."""
    m = ARTIFACT_URL.fullmatch(url) if isinstance(url, str) else None
    return m.group(1) if m else None


def open_artifact(art_id: str) -> bool:
    """Open the artifact in the default browser (macOS only); False when it could not be opened."""
    if sys.platform != 'darwin':
        return False
    try:
        done = subprocess.run(['open', f'https://claude.ai/artifact/{art_id}'], timeout=10,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def live_work(data_dir: Path, only: str | None) -> dict:
    """What is being worked on now, and the tickets the atlas shows in progress: the picked project's, else one entry
    per project that is not hidden. A job's `anchor` is where the built atlas opens at its ticket, None when it has
    no ticket or the atlas does not have it. No folder of a project is in the answer."""
    out = []
    for row in hub.projects(pkey.hub_root(data_dir), only=None):
        if (row['key'] != only) if only else row['hidden']:
            continue
        work = nest_tree.live(data_dir, row['key'])
        anchors = hub.atlas_anchors(row['paths']) if any(job['ticket'] for job in work['jobs']) else {}
        for job in work['jobs']:
            job['anchor'] = anchors.get((job['ticket'] or '').lstrip('#'))
        out.append({'key': row['key'], 'name': row['name'], 'atlas': hub.local_atlas(row['paths']) is not None,
                    'flagged': hub.atlas_flagged(row['paths']), **work})
    return {'projects': out}


def unquote_path(path: str) -> str:
    """The forwarded path stays as the browser encoded it; only what would leave /api/ is refused."""
    if '..' in unquote(path).split('/') or any(c in path for c in '\r\n '):
        raise hub.HubError('bad path')
    return path


def log_failure(data_dir: Path) -> None:
    """Appends the traceback being handled, with the time, to <data>/logs/page-server.log; a write error is ignored."""
    try:
        folder = data_dir / 'logs'
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / 'page-server.log', 'a') as out:
            out.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}\n{traceback.format_exc()}\n")
    except OSError:
        pass


def make_handler(token: str, page: str, port_box: list, data_dir: Path, project: Path | None, seen: list,
                 hosts: list | None = None, attempts=None, assets: Path | None = None, preview: bool = False,
                 plugins: bool = False, app_refusal: str = '', owner: str = '', stop=None, keeper: list | None = None,
                 fresh=None, renew=None, used_links: set | None = None):
    """With `hosts`, the handler is the phone's: it answers to those names, signs in by code, and only reads, except
    for Stop everything while app.phone_stop is on. Of the other plugins it reads what phone_plugins lists.
    `assets` is the folder /assets/<name> files are read from (the page's own assets/ folder). `plugins`: a preview
    that shows the other plugins' apps too, forwarding reads only. `owner` is the session the server is for, and
    `stop` ends it when a newer server takes its address. `keeper` holds the server's phone_port.Keeper once there is
    one. `fresh` (page_fresh.Fresh) is asked at each load of the page; `renew(script)` restarts an out-of-date
    server."""
    remote = hosts is not None
    closed = preview and not plugins
    nonces: deque = deque(maxlen=64)  # given out by /srv/hello, each good for one call
    used_links = set() if used_links is None else used_links  # the caller's, to hand on at a restart
    # A framed plugin page is loaded by its address, which must not carry the lasting key: it gets this one, which
    # opens only /p/ and lasts as long as this server.
    frame_key = secrets.token_urlsafe(24)

    class Handler(ink_http.Handler):
        page_policy = PAGE_POLICY
        _send = ink_http.Handler.send
        _json = ink_http.Handler.json

        def _local_name(self) -> bool:
            """Whether a phone's request names this Mac: by its names on this network, or its own on Tailscale."""
            if self.host() in [f'{name}:{port_box[0]}' for name in hosts]:
                return True
            return self.host() in [f'{name}:{port_box[0]}' for name in phone.anywhere(data_dir)]

        def _signed_in(self) -> bool:
            return phone.signed_in(data_dir, self.cookie('orchestra'))

        def _sign_in_page(self, message: str, code: int = 200):
            self._send(code, phone.SIGN_IN.replace('__MESSAGE__', message).encode(), 'text/html; charset=utf-8',
                       "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; form-action 'self'; "
                       "frame-ancestors 'none'")

        def _sign_in(self):
            n = int(self.headers.get('Content-Length') or 0)
            if not 0 < n <= 200:
                return self._sign_in_page('Type the code shown on your Mac.', 400)
            given = (parse_qs(self.rfile.read(n).decode('ascii', 'replace')).get('code') or [''])[0].strip()
            secret = phone.secret(data_dir)
            answer = attempts.check(given, secret['code'])
            if answer == 'locked':
                return self._sign_in_page('Too many wrong codes. Wait five minutes.', 429)
            if answer == 'wrong':
                return self._sign_in_page('That code is not right.', 403)
            if self._held():
                return None
            # The cookie alone opens nothing: the page's key is handed over here, once, and kept by the page.
            self.set_cookie = (f"orchestra={phone.sign_in_cookie(data_dir)}; Max-Age={phone.SIGNED_IN_S}; Path=/; "
                               "HttpOnly; SameSite=Strict")
            self._send(200, self._page(phone.page_key(data_dir), keep=True), 'text/html; charset=utf-8')

        def end_headers(self):
            if getattr(self, 'set_cookie', None):
                self.send_header('Set-Cookie', self.set_cookie)
                self.set_cookie = None
            super().end_headers()

        def _allowed(self, need_token: bool = True, framed: bool = False) -> bool:
            if remote:
                if not (self._local_name() and self._signed_in()):
                    return False
                if not need_token:
                    return True
                given = self.token_given().encode()
                return (secrets.compare_digest(given, phone.page_key(data_dir).encode())
                        or framed and secrets.compare_digest(given, frame_key.encode()))
            if not self.local_host(port_box[0]):
                return False
            if not need_token:
                return True
            given = self.token_given().encode()
            return (secrets.compare_digest(given, token.encode())
                    or framed and secrets.compare_digest(given, frame_key.encode()))

        def _proven(self) -> bool:
            """A /srv call carrying a proof for a nonce given out here, which is then spent."""
            nonce, given = self.headers.get('X-Nonce') or '', self.headers.get('X-Proof') or ''
            if nonce not in nonces:
                return False
            nonces.remove(nonce)
            want = address.proof(token, 'client', nonce, port_box[0], urlparse(self.path).path)
            return hmac.compare_digest(given.encode(), want.encode())

        def _srv(self, path: str):
            """What another server asks: /srv/hello, then /srv/whoami or /srv/phone."""
            if not self.local_host(port_box[0]):
                return self._json(403, {'error': 'forbidden'})
            if path == '/srv/hello':
                theirs = (parse_qs(urlparse(self.path).query).get('n') or [''])[0][:64]
                mine = secrets.token_hex(16)
                nonces.append(mine)
                return self._json(200, {'proof': address.proof(token, 'server', theirs, port_box[0]), 'nonce': mine})
            if path == '/srv/whoami' and self._proven():
                return self._json(200, {'owner': owner, 'page_idle': time.monotonic() - seen[0]})
            if path == phone_port.ASK and keeper and self._proven():
                return self._json(200, {'version': keeper[0].version})
            return self._json(403, {'error': 'forbidden'})

        def _held(self) -> bool:
            """For a load of the page by someone let in: True when the server is out of date and a holding page (no
            key in it) was sent instead. The restart, when the new copy is ready, comes after the whole answer."""
            if fresh is None or renew is None:
                return False
            state, script = fresh.look()
            if state == 'current':
                return False
            self._send(200, page_fresh.HOLDING, 'text/html; charset=utf-8', page_fresh.HOLDING_POLICY)
            if state == 'restart':
                self.wfile.flush()
                renew(script)
            return True

        def _home(self, path: str):
            """The page, at /orchestra. A link from address.link_url (/?k=…) gets it with the key, which the page
            keeps; without one it comes with none and uses the kept key. / without a link goes to /orchestra."""
            if not self.local_host(port_box[0]):
                return self._json(403, {'error': 'forbidden'})
            if self._held():  # before the link is read: it is not spent, and works after the restart
                return None
            given = (parse_qs(urlparse(self.path).query).get('k') or [''])[0]
            linked = bool(given) and address.link_ok(given, port_box[0], token, used_links)
            if path == '/' and not linked:
                return self.redirect(302, address.HOME, no_store=True)
            if linked or preview:
                seen[0] = time.monotonic()
            # A preview server (--preview) hands its page, its own key included, to anything on this computer.
            body = self._page(token if linked or preview else '', keep=linked)
            return self._send(200, body, 'text/html; charset=utf-8')

        def _describe(self):
            try:
                described = cfg.describe(data_dir, project)
                if remote:
                    described = cfg.for_phone(described)
                return self._json(200, {**described, 'remote': remote})
            except cfg.SettingsError as exc:  # a broken settings file: the page says so
                return self._json(400, {'error': str(exc)})

        def _view(self, path: str, query: dict):
            """A read-only page's data, or None when the path is none of them."""
            def phone_card():
                on, fixed = phone.wanted(data_dir)
                if not on:
                    return None
                urls = [f'http://{name}:{fixed}' for name in phone.names()]
                away = phone.anywhere_url(data_dir, fixed)
                shown = away or (urls[0] if urls else '')
                try:
                    picture = qr.data_url(shown) if shown else ''  # the address only, never the code
                except ValueError:  # too long for one
                    picture = ''
                return {'urls': urls, 'anywhere': away, 'qr': picture, 'code': phone.secret(data_dir)['code']}

            def one(name):
                return (query.get(name) or [''])[0]

            def describe(event):
                return orchestra.describe_event(event, cfg.load(data_dir, project)['values'])

            def hub_view():
                # a preview without --plugins shows Orchestra's own views only
                folder = pkey.hub_root(data_dir)
                here = pkey.identify(project).get('key') if project else None
                listed = [] if closed else hub.listing(APP)
                only = {'orchestra'} if closed else {'orchestra', *phone_plugins.SHOWN} if remote else None
                rows = autonomous_page.marked(data_dir, hub.projects(folder, only=only))
                if remote:  # no folder reaches the phone beyond those of Orchestra's own project rows
                    # a "create" page makes and changes things, so the phone gets no tab for one
                    listed = [{**p, 'nav': [n for n in p['nav'] if n['route'] != 'create']}
                              for p in listed if p['id'] in phone_plugins.SHOWN]
                    own = {r['key']: r['paths'] for r in hub.projects(folder, only={'orchestra'})}
                    folders = self._folders()
                    rows = [{**phone_plugins.clean({k: v for k, v in r.items() if k != 'paths'}, folders),
                             'paths': own.get(r['key'], [])} for r in rows]
                return {'plugins': listed, 'here': here, 'projects': rows, 'frame': '' if closed else frame_key}

            def plugin_view():
                if closed or remote and one('id') not in phone_plugins.SHOWN:
                    return None
                value = plugin_page.describe(data_dir, one('id'), one('project') or None)
                return phone_plugins.clean(value, self._folders()) if remote and value is not None else value

            def autonomous_gates():
                key = one('project')
                folder = autonomous_page.folder_of(data_dir, key) if key else project
                return autonomous_page.gates(data_dir, folder or None)

            def gate_log():
                try:
                    limit = min(max(int(one('limit') or 50), 1), 200)
                except ValueError:
                    limit = 50
                lines = gates.read_lines(data_dir / 'gates' / 'log.jsonl')
                keep = ('t', 'gate', 'action', 'tool')
                return {'entries': [
                    {**{k: str(e.get(k, '')) for k in keep},
                     'subject': str(e.get('subject', ''))[:200],
                     'reason': str(e.get('reason', ''))[:300],
                     'session': str(e.get('session', ''))[:8]}
                    for e in reversed(lines[-limit:]) if isinstance(e, dict)]}

            def release_view():
                if not project:
                    return {}
                cap = cfg.load(data_dir, project)['values'].get('gates.budget.release_cap_usd', 0)
                return release_budget.shown(data_dir, project, cap if type(cap) is int and cap > 0 else 0)

            def plan_limits_view():
                try:
                    minutes = cfg.load(data_dir, project)['values'].get('gates.plan_limit.stale_minutes', 15)
                    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes < 0:
                        minutes = 15
                except (cfg.SettingsError, OSError):
                    minutes = 15
                return views.plan_limits(data_dir, stale_minutes=minutes)

            if path == '/api/approvals' and remote:
                return self._json(403, {'error': 'approvals are only shown on the Mac'})
            if path == '/api/nest/live' and remote:
                return self._json(403, {'error': 'work in progress is only shown on the Mac'})
            if path == '/api/gates/log' and remote:
                return self._json(403, {'error': 'decisions are only shown on the Mac'})
            only = one('project') or None
            makers = {
                '/api/gates/log': gate_log,
                '/api/gates/release': release_view,
                '/api/approvals': lambda: approvals.listing(data_dir),
                '/api/hub': hub_view,
                '/api/autonomous': lambda: autonomous_page.page(data_dir, remote),
                '/api/autonomous/gates': autonomous_gates,
                '/api/plugin': plugin_view,
                '/api/home': lambda: {**views.home(data_dir, project, only), 'phone': None if remote else phone_card()},
                '/api/runs': lambda: {'runs': views.list_runs(data_dir, only)},
                '/api/run': lambda: views.run_detail(data_dir, one('session'), one('run')),
                '/api/costs': lambda: views.costs(data_dir, only),
                '/api/nest': lambda: nest_tree.tree(data_dir, only, project=project),
                '/api/nest/live': lambda: live_work(data_dir, only),
                '/api/plan-limits': plan_limits_view,
                '/api/measurements': lambda: views.measurements(data_dir),
                '/api/activity': lambda: {'events': views.activity(data_dir, describe, only)},
                '/api/models': lambda: discovery.status(data_dir, project),
            }
            if path not in makers:
                return self._json(404, {'error': 'not found'})
            try:
                value = makers[path]()
            except (cfg.SettingsError, ledger.LedgerError, OSError) as exc:
                return self._json(400, {'error': str(exc)})
            if value is None:
                return self._json(404, {'error': 'no such plugin page' if path == '/api/plugin' else 'no such run'})
            return self._json(200, value)

        def _asset(self, path: str):
            """A file of the app's assets/ folder: no data in it, so no token (the host check and sign-in still apply)."""
            found = ink_http.asset(assets, unquote(path[len('/assets/'):]))
            if found is None:
                return self._json(404, {'error': 'not found'})
            return self._send(200, found[0], found[1])

        def _atlas(self, path: str):
            """/atlas/<project key>/<file>: the atlas Charter built inside that project, read only. No token (the page
            is loaded in a frame and fetches relative files); the host check and sign-in still apply."""
            key, _, rel = unquote(path[len('/atlas/'):]).partition('/')
            if not ATLAS_KEY.match(key):
                return self._json(404, {'error': 'not found'})
            row = next((p for p in hub.projects(pkey.hub_root(data_dir), only=None) if p['key'] == key), None)
            found = hub.atlas_file(row['paths'], rel) if row else None
            if found is None:
                return self._json(404, {'error': 'not found'})
            body, kind = found
            if rel in ('', 'index.html'):
                text = body.decode('utf-8', 'replace')
                at = text.rfind('</body>')
                text = text + ATLAS_LINKS if at < 0 else text[:at] + ATLAS_LINKS + text[at:]
                data = atlas_data(hub.atlas_tickets(row['paths']))
                at = text.find('<script')
                text = data + text if at < 0 else text[:at] + data + text[at:]
                body = text.encode()
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', hub.ATLAS_POLICY)  # every file of the atlas, not only html
            self.end_headers()
            self.wfile.write(body)

        def _custom_css(self) -> bytes | None:
            """The person's own look, <data>/ui/custom.css, or None when there is none. No other file of ui/ is read."""
            try:
                file = data_dir / 'ui' / CUSTOM_CSS
                return file.read_bytes() if file.is_file() else None
            except OSError:
                return None

        def _page(self, key: str = '', keep: bool = False) -> bytes:
            """The built page, with `key` for it to use (and keep, with `keep`), and a link to custom.css after the
            built-in styles when the file exists."""
            text = page.replace('__TOKEN__', key).replace('__KEEP__', '1' if keep else '')
            if remote:
                text = text.replace('</head>', phone.HOME_HEAD + '</head>', 1)
            return ink_http.with_custom_css(text, self._custom_css() is not None, CUSTOM_CSS).encode()

        def _folders(self) -> list:
            """[(folder, name)] of every registered project, for phone_plugins.clean."""
            rows = hub.projects(pkey.hub_root(data_dir), only=None)
            return [(path, row['name']) for row in rows for path in row['paths']]

        def _plugin(self, method: str):
            """/p/<plugin>/...: that plugin's built files, and its API forwarded to its own server."""
            url = urlparse(self.path)
            name, slash, rest = url.path[len('/p/'):].partition('/')
            folder = pkey.hub_root(data_dir)
            if remote and method != 'GET':  # nothing of a plugin's is changed or started from the phone
                try:  # a short body left unread can reset the connection before the answer arrives
                    self.rfile.read(min(max(int(self.headers.get('Content-Length') or 0), 0), 1 << 16))
                except (OSError, ValueError):
                    pass
                return self._json(403, {'error': phone_plugins.READ_ONLY})
            if closed or folder is None:
                return self._json(404, {'error': 'not found'})
            if preview and method != 'GET':  # its token is anyone's on this computer: nothing is changed or started
                return self._json(403, {'error': 'a preview of the hub only reads: open the app with '
                                                 '/orchestra:info open'})
            api = rest.startswith('api/')
            if not self._allowed(need_token=api or rest == '', framed=True):
                return self._json(403, {'error': 'forbidden'})
            if remote and not phone_plugins.listed(name, rest):
                return self._json(404, {'error': 'not found'})
            seen[0] = time.monotonic()
            try:
                app = hub.find(name)
                if api:
                    body = None
                    if method != 'GET':
                        n = int(self.headers.get('Content-Length') or 0)
                        if not 0 <= n <= MAX_FORWARD:
                            return self._json(400, {'error': 'body too large'})
                        body = self.rfile.read(n)
                    code, kind, out = hub.forward(app, folder, method, '/' + unquote_path(rest), url.query, body,
                                                  self.headers.get('Content-Type'))
                    if remote:
                        out = phone_plugins.answer(name, rest, kind, out, self._folders())
                        if out is None:
                            return self._json(502, {'error': phone_plugins.NOT_READ})
                        kind = 'application/json'
                    return self._send(code, out, kind, hub.POLICY)
                if method != 'GET' or not slash:
                    return self._json(404, {'error': 'not found'})
                if rest == '':
                    if not app['embed']:
                        return self._json(404, {'error': 'this app uses inline script, so it is not shown here'})
                    return self._send(200, hub.page(app, frame_key, hub.custom_css(app) is not None, phone=remote),
                                      'text/html; charset=utf-8', hub.POLICY)
                if rest == CUSTOM_CSS:
                    found = hub.custom_css(app)
                    return (self._send(200, found, ASSET_TYPES['.css']) if found is not None
                            else self._json(404, {'error': 'not found'}))
                file = hub.asset(app, unquote(rest))
                if file is None:
                    return self._json(404, {'error': 'not found'})
                return self._send(200, file[0], file[1], hub.POLICY)
            except ValueError:  # an address that names no file, such as one with a zero byte
                return self._json(404, {'error': 'not found'})
            except (hub.HubError, OSError) as exc:  # its words name folders, so the phone gets its own
                return self._json(502, {'error': phone_plugins.NOT_READ if remote else str(exc)})

        def _guarded(self, handle):
            """Runs a GET or POST; an unexpected error in an /api/ view answers 500 and is logged, not a dropped connection."""
            try:
                return handle()
            except Exception as exc:
                if not urlparse(self.path).path.startswith('/api/'):
                    raise
                log_failure(data_dir)
                return self._json(500, {'error': f"Orchestra could not build this page ({type(exc).__name__}: {exc})."})

        def do_GET(self):
            return self._guarded(self._get)

        def do_POST(self):
            return self._guarded(self._post)

        def _get(self):
            # iOS asks for the home screen picture without the cookie: the one fixed picture, to this Mac's names only
            if remote and urlparse(self.path).path in phone.ICON_PATHS and self._local_name():
                return self._send(200, home_icon.png(), ASSET_TYPES['.png'])
            if urlparse(self.path).path.startswith('/p/'):
                return self._plugin('GET')
            if remote and self._local_name() and (urlparse(self.path).path == '/signin'
                                                  or not self._signed_in() and urlparse(self.path).path == '/'):
                return self._sign_in_page('Type the code shown on your Mac.')
            if urlparse(self.path).path == f'/{CUSTOM_CSS}':
                if not self._allowed(need_token=False):
                    return self._json(403, {'error': 'forbidden'})
                seen[0] = time.monotonic()
                body = self._custom_css()
                if body is None:
                    return self._json(404, {'error': 'not found'})
                return self._send(200, body, ASSET_TYPES['.css'])
            if urlparse(self.path).path.startswith('/assets/'):
                if not self._allowed(need_token=False):
                    return self._json(403, {'error': 'forbidden'})
                seen[0] = time.monotonic()
                return self._asset(urlparse(self.path).path)
            if urlparse(self.path).path.startswith('/atlas/'):
                if not self._allowed(need_token=False):
                    return self._json(403, {'error': 'forbidden'})
                seen[0] = time.monotonic()
                return self._atlas(urlparse(self.path).path)
            path = urlparse(self.path).path
            if not remote and path.startswith('/srv/'):
                return self._srv(path)
            if not remote and path in ('/', address.HOME):
                return self._home(path)
            # The phone's page itself holds no key, so its cookie is enough; its API calls need both.
            if not self._allowed(need_token=not (remote and path == '/')):
                return self._json(403, {'error': 'forbidden'})
            seen[0] = time.monotonic()
            if path == '/':  # the phone's
                if self._held():
                    return None
                return self._send(200, self._page(), 'text/html; charset=utf-8')
            if path == '/api/link' and not remote:  # a fresh address that opens the page once
                return self._json(200, {'url': address.link_url(port_box[0], token)})
            if path == '/api/ping':  # pid: which server this is, as another may take its address with the same key
                return self._json(200, {'ok': True} if remote else {'ok': True, 'pid': os.getpid()})
            if path == '/api/settings':
                return self._describe()
            if path == '/api/flavor':
                return self._flavor_get(parse_qs(urlparse(self.path).query))
            return self._view(path, parse_qs(urlparse(self.path).query))

        def _flavor_state(self, scope: str) -> dict:
            """One scope of the flavor as the Flavor tab shows it, through orchestra_core.flavor."""
            values = cfg.load(data_dir, project)['values']
            key = None if scope == flavor.GLOBAL else scope
            mine = flavor.entries(data_dir, scope)
            rows = [dict(e, inherited=False, overrides_text=None) for e in mine]
            if key:
                glob = flavor.entries(data_dir, flavor.GLOBAL)
                by_id = {g.get('id'): g for g in glob}
                replaced = {e['overrides'] for e in mine if e.get('overrides')}
                for row in rows:
                    if row.get('overrides'):
                        row['overrides_text'] = (by_id.get(row['overrides']) or {}).get('text', '')
                rows += [dict(g, inherited=True, overrides_text=None) for g in glob if g.get('id') not in replaced]
            order = {c: i for i, c in enumerate(flavor.CATEGORY_ORDER)}
            names = sorted({r.get('category', '') for r in rows}, key=lambda c: (order.get(c, len(order)), c))
            categories = [{'category': c, 'label': flavor.label(c),
                           'entries': sorted((r for r in rows if r.get('category') == c),
                                             key=lambda r: (r.get('strength') != 'rule', r.get('created', '')))}
                          for c in names]
            text = flavor.digest(data_dir, key, values['flavor.max_chars'], values['flavor.suggest_from_session'])
            folder = pkey.hub_root(data_dir)
            listed = hub.projects(folder, only={'orchestra'} if closed or remote else None)
            return {'scope': scope, 'categories': categories,
                    'suggestions': flavor.suggestions(data_dir, scope, 'pending'),
                    'digest': text, 'chars': len(text),
                    'settings': {'flavor.enabled': values['flavor.enabled'], 'flavor.max_chars': values['flavor.max_chars']},
                    'projects': [{'key': p['key'], 'name': p.get('name', p['key'])} for p in listed if not p.get('hidden')],
                    'remote': remote}

        def _flavor_get(self, query: dict):
            scope = (query.get('scope') or [flavor.GLOBAL])[0] or flavor.GLOBAL
            try:
                flavor.entries(data_dir, scope)  # refuses a scope that is not a project key
                return self._json(200, self._flavor_state(scope))
            except (flavor.FlavorError, cfg.SettingsError, OSError) as exc:
                return self._json(400, {'error': str(exc)})

        def _flavor_post(self, path: str):
            """The Flavor tab's changes, each answered with the scope's new state."""
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                return self._json(400, {'error': 'body too large'})
            try:
                body = json.loads(self.rfile.read(n) or b'null')
            except ValueError:
                return self._json(400, {'error': 'not JSON'})
            if not isinstance(body, dict):
                return self._json(400, {'error': 'expected a JSON object'})
            action = path[len('/api/flavor/'):]
            if action not in ('add', 'edit', 'delete', 'accept', 'dismiss', 'override', 'switch-off',
                              'import-memory'):
                return self._json(404, {'error': 'not found'})
            if action == 'import-memory':
                # reads the Claude memory folder (read only) and queues suggestions; "root" is optional
                root = body.get('root')
                try:
                    if root is not None and not isinstance(root, str):
                        raise flavor.FlavorError('root must be text')
                    queued, skipped = flavor.import_memory(data_dir, Path(root) if root else None)
                    return self._json(200, {'queued': queued, 'skipped': skipped})
                except (flavor.FlavorError, cfg.SettingsError, OSError) as exc:
                    return self._json(400, {'error': str(exc)})
            scope = body.get('scope', flavor.GLOBAL)

            def text_of(name, required=False):
                value = body.get(name)
                if value is None and not required:
                    return None
                if not isinstance(value, str):
                    raise flavor.FlavorError(f'{name} must be text')
                return value

            try:
                if not isinstance(scope, str):
                    raise flavor.FlavorError('scope must be "global" or a project key')
                entry_id = None if action == 'add' else text_of('id', True)
                if action == 'add':
                    flavor.add(data_dir, scope, text_of('category', True), text_of('text', True),
                               text_of('strength') or 'lean', evidence=text_of('evidence') or '')
                elif action == 'edit':
                    flavor.edit(data_dir, scope, entry_id, text_of('text'), text_of('category'), text_of('strength'))
                elif action == 'delete':
                    flavor.remove(data_dir, scope, entry_id)
                elif action == 'accept':
                    target = text_of('scope')
                    flavor.accept(data_dir, entry_id, text_of('text'), text_of('category'), text_of('strength'), target)
                    scope = target or scope
                elif action == 'dismiss':
                    flavor.dismiss(data_dir, entry_id)
                else:  # override / switch-off: a project's change to a global entry
                    if scope == flavor.GLOBAL:
                        raise flavor.FlavorError('only a project can override a global entry')
                    base = next((g for g in flavor.entries(data_dir, flavor.GLOBAL) if g.get('id') == entry_id), None)
                    if base is None:
                        raise flavor.FlavorError(f'there is no global entry {entry_id} to override')
                    off = action == 'switch-off'
                    flavor.add(data_dir, scope, text_of('category') or base.get('category', ''),
                               '' if off else (text_of('text') or base.get('text', '')),
                               text_of('strength') or base.get('strength', 'lean'), overrides=entry_id)
                return self._json(200, self._flavor_state(scope))
            except (flavor.FlavorError, cfg.SettingsError, OSError) as exc:
                return self._json(400, {'error': str(exc)})

        def _hide(self):
            """{"key", "hidden"}: a project out of the lists, or back. Nothing is deleted."""
            n = int(self.headers.get('Content-Length') or 0)
            try:
                body = json.loads(self.rfile.read(n) if 0 < n <= 1000 else b'null')
                hub.hide(pkey.hub_root(data_dir), str(body['key']), bool(body['hidden']))
            except (ValueError, KeyError, TypeError, OSError, hub.HubError) as exc:
                return self._json(400, {'error': str(exc)})
            return self._json(200, {'ok': True})

        def _phone_may_stop(self) -> bool:
            """The one write the phone has, on top of its sign-in: exactly POST /api/autonomous/stop, sent by its own
            page, while the app.phone_stop setting is on."""
            return (self.path == '/api/autonomous/stop'
                    and (self.headers.get('Origin') or '').lower() == f'http://{self.host()}'
                    and phone.stop_wanted(data_dir))

        def _stop_everything(self):
            """Stop everything, from the Mac's page or the phone's button. There is no way here to resume."""
            n = int(self.headers.get('Content-Length') or 0)
            if not 0 <= n <= MAX_BODY:
                return self._json(400, {'error': 'body too large'})
            self.rfile.read(n)  # nothing in it is used
            try:
                # a phone's press writes nothing when the stop is already on and its markers are in place
                if not (remote and stop_all.state(data_dir)['stopped'] and stop_all.marked(data_dir)):
                    stop_all.stop(data_dir, how='phone' if remote else 'app')
            except OSError as exc:
                return self._json(400, {'error': str(exc)})
            return self._json(200, autonomous_page.page(data_dir, remote))

        def _sign_out_phones(self):
            """Ends every phone's sign-in. From the Mac's page only."""
            n = int(self.headers.get('Content-Length') or 0)
            if not 0 <= n <= MAX_BODY:
                return self._json(400, {'error': 'body too large'})
            self.rfile.read(n)  # nothing in it is used
            try:
                phone.sign_out_all(data_dir)
            except OSError as exc:
                return self._json(400, {'error': str(exc)})
            return self._json(200, {'ok': True})

        def _choice_read(self):
            """{"key", "choice"}: the user has read one choice."""
            if preview:
                return self._json(403, {'error': 'a preview does not mark choices read'})
            n = int(self.headers.get('Content-Length') or 0)
            try:
                body = json.loads(self.rfile.read(n) if 0 < n <= 1000 else b'null')
                key, choice = body['key'], body['choice']
            except (ValueError, KeyError, TypeError):
                key = choice = None
            if not (isinstance(key, str) and isinstance(choice, str)):
                return self._json(400, {'error': 'expected {"key", "choice"}'})
            try:
                if not autonomous_page.mark_read(data_dir, key, choice):
                    return self._json(400, {'error': 'no such choice'})
            except OSError as exc:
                return self._json(400, {'error': str(exc)})
            return self._json(200, autonomous_page.page(data_dir))

        def _open_artifact(self):
            """{"url"}: an atlas artifact, opened in the default browser (the desktop app stays as it is). Nothing else is ever run."""
            n = int(self.headers.get('Content-Length') or 0)
            try:
                body = json.loads(self.rfile.read(n) if 0 < n <= 1000 else b'null')
                art_id = artifact_id(body['url'])
            except (ValueError, KeyError, TypeError):
                art_id = None
            if art_id is None:
                return self._json(400, {'error': 'not an artifact address'})
            return self._json(200, {'ok': open_artifact(art_id)})

        def _withdraw(self):
            try:
                number = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length') or 0), MAX_BODY))
                                    or b'null')['n']
            except (ValueError, KeyError, TypeError):
                number = None
            if not isinstance(number, int) or isinstance(number, bool):
                return self._json(400, {'error': 'expected {"n": number}'})
            approvals.withdraw(data_dir, number)
            return self._json(200, approvals.listing(data_dir))

        def _gates_accept(self):
            """{"keys": [...], "revoke": false}: the user's yes (or take-back) for pending project overrides."""
            if project is None:
                return self._json(400, {'error': 'no project'})
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                return self._json(400, {'error': 'body too large'})
            try:
                body = json.loads(self.rfile.read(n) or b'null')
            except ValueError:
                return self._json(400, {'error': 'not JSON'})
            keys = body.get('keys') if isinstance(body, dict) else None
            revoke = body.get('revoke', False) if isinstance(body, dict) else None
            if not (isinstance(keys, list) and keys and all(isinstance(k, str) for k in keys)
                    and isinstance(revoke, bool)):
                return self._json(400, {'error': 'expected {"keys": [setting names], "revoke": true or false}'})
            try:
                (cfg.revoke_overrides if revoke else cfg.accept_overrides)(data_dir, project, keys)
            except cfg.SettingsError as exc:
                return self._json(400, {'error': str(exc)})
            return self._describe()

        def _models_check(self):
            """"Check now": reads the pages for new models, whatever the weekly setting says. Switches nothing."""
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                return self._json(400, {'error': 'body too large'})
            self.rfile.read(n)  # nothing in it is used
            try:
                discovery.check(data_dir)
                return self._json(200, discovery.status(data_dir, project))
            except (cfg.SettingsError, OSError) as exc:
                return self._json(400, {'error': str(exc)})

        def _models_answer(self, action):
            """{"family", "model"} (undo: {"family"}): the person's yes, "not now" or way back, from the Settings page."""
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                return self._json(400, {'error': 'body too large'})
            try:
                body = json.loads(self.rfile.read(n) or b'null')
            except ValueError:
                return self._json(400, {'error': 'not JSON'})
            keys = ('family',) if action == 'undo' else ('family', 'model')
            if not (isinstance(body, dict) and set(body) == set(keys)
                    and all(isinstance(body[k], str) and body[k] for k in keys)):
                return self._json(400, {'error': 'expected {%s}' % ', '.join(f'"{k}"' for k in keys)})
            try:
                if action == 'approve':
                    approve.approve(data_dir, project, body['family'], body['model'], os.environ, app=app_refusal)
                elif action == 'dismiss':
                    approve.dismiss(data_dir, body['family'], body['model'])
                else:
                    approve.undo(data_dir, body['family'], project, os.environ, app=app_refusal)
                return self._json(200, discovery.status(data_dir, project))
            except (approve.Refused, cfg.SettingsError, OSError) as exc:
                return self._json(400, {'error': str(exc)})

        def _post(self):
            if remote and self._local_name() and urlparse(self.path).path == '/signin':
                return self._sign_in()
            if urlparse(self.path).path.startswith('/p/'):
                return self._plugin('POST')
            if not remote and urlparse(self.path).path == '/srv/handover':  # a newer server takes this address
                if not (self.local_host(port_box[0]) and self._proven()):
                    return self._json(403, {'error': 'forbidden'})
                self._json(200, {'stopping': True})
                if stop is not None:
                    threading.Thread(target=stop, daemon=True).start()
                return None
            path = urlparse(self.path).path
            if not remote and path.startswith(phone_port.RELEASE):  # a newer server takes the phone's port only
                if not (keeper and self.local_host(port_box[0]) and self._proven()):
                    return self._json(403, {'error': 'forbidden'})
                return self._json(200, {'released': keeper[0].release(path[len(phone_port.RELEASE):])})
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            seen[0] = time.monotonic()
            if remote:
                if self._phone_may_stop():
                    return self._stop_everything()
                return self._json(403, {'error': 'settings can only be changed on the Mac'})
            if urlparse(self.path).path == '/api/phone/signout':
                return self._sign_out_phones()
            if urlparse(self.path).path == '/api/hide':
                return self._hide()
            if urlparse(self.path).path == '/api/autonomous/stop':
                return self._stop_everything()
            if urlparse(self.path).path == '/api/autonomous/read':
                return self._choice_read()
            if urlparse(self.path).path == '/api/open-artifact':
                return self._open_artifact()
            if urlparse(self.path).path.startswith('/api/flavor/'):
                return self._flavor_post(urlparse(self.path).path)
            if urlparse(self.path).path == '/api/approvals/withdraw':  # takes a yes back; nothing here grants one
                return self._withdraw()
            if urlparse(self.path).path == '/api/gates/accept':
                return self._gates_accept()
            if urlparse(self.path).path == '/api/models/check':
                return self._models_check()
            if urlparse(self.path).path in ('/api/models/approve', '/api/models/dismiss', '/api/models/undo'):
                return self._models_answer(urlparse(self.path).path.rsplit('/', 1)[1])
            if urlparse(self.path).path != '/api/settings':
                return self._json(404, {'error': 'not found'})
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                return self._json(400, {'error': 'body too large'})
            try:
                body = json.loads(self.rfile.read(n) or b'null')
            except ValueError:
                return self._json(400, {'error': 'not JSON'})
            if not isinstance(body, dict):
                return self._json(400, {'error': 'expected {"scope", "set": {...}, "reset": [...]}'})
            scope, values, resets = body.get('scope'), body.get('set') or {}, body.get('reset') or []
            if not (isinstance(values, dict) and all(isinstance(v, str) for v in values.values())
                    and isinstance(resets, list) and all(isinstance(k, str) for k in resets)):
                return self._json(400, {'error': 'set takes text values and reset takes setting names'})
            try:
                cfg.save(data_dir, project, str(scope), values, resets)
            except cfg.SettingsError as exc:  # a refused value: nothing was saved
                return self._json(400, {'error': str(exc)})
            return self._describe()

    return Handler


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--data', help='the plugin data folder; CLAUDE_PLUGIN_DATA by default')
    p.add_argument('--project', help='the project whose .claude/orchestra.json is "This project"')
    p.add_argument('--page', default=str(Path(__file__).resolve().parent.parent / 'app' / 'dist' / 'index.html'))
    p.add_argument('--idle', type=float, default=IDLE_SECONDS)
    p.add_argument('--owner', default='', help='the session this server is for: a newer server of the same session '
                   'takes its address at once, and it does not stop for idleness while it holds the lasting port')
    p.add_argument('--port', type=int, help='use this port from now on (saved in app.json)')
    p.add_argument('--gone', type=float, default=address.GONE_SECONDS, help=argparse.SUPPRESS)
    p.add_argument('--preview', type=int, metavar='PORT', help='serve on this port until stopped, the page needing no '
                   'token: any program on this computer can then read and change what the app can')
    p.add_argument('--plugins', action='store_true', help='with --preview: show the other plugins\' apps too; '
                   'what they are asked is only ever read')
    a = p.parse_args(argv)
    try:
        data_dir = cfg.resolve_data_dir(a.data)
    except cfg.SettingsError as exc:
        print(json.dumps({'error': str(exc)}), flush=True)
        return 1
    if not os.environ.get('CLAUDE_PLUGIN_DATA'):  # where ledger.load_rates looks for found models
        os.environ['CLAUDE_PLUGIN_DATA'] = str(data_dir)
    again_port = os.environ.pop(page_fresh.AGAIN, None)  # set when this process restarted itself
    used_links = page_fresh.handed_links(os.environ.pop(page_fresh.SPENT, None))
    page = Path(a.page).read_text()
    assets = Path(a.page).resolve().parent / 'assets'
    fresh = page_fresh.Fresh(Path(a.page), page, page_fresh.version())
    lasting = None
    if a.preview is None:
        try:
            lasting = address.app_address(data_dir, a.port)
        except (OSError, ValueError) as exc:
            print(json.dumps({'error': f'the app’s address cannot be kept: {exc}'}), flush=True)
            return 1
    elif a.preview == address.DEFAULT_PORT:
        print(json.dumps({'error': f'port {a.preview} is the app’s own: preview on another'}), flush=True)
        return 1
    # A preview server gives its key away, so never the lasting one.
    token = lasting['token'] if lasting else secrets.token_urlsafe(24)
    port_box, seen = [0], [time.monotonic()]
    box: list = []
    keeper: list = []
    again: list = []  # set by renew(): the page_server.py this process becomes once it has stopped serving
    once = threading.Lock()

    def renew(script):
        with once:
            if again:
                return
            again.append(str(script))
        threading.Thread(target=box[0].shutdown, daemon=True).start()

    handler = make_handler(
        token, page, port_box, data_dir, Path(a.project) if a.project else None, seen, assets=assets,
        preview=a.preview is not None, plugins=a.plugins,
        app_refusal=provenance.app_refusal() or '', owner=a.owner, stop=lambda: box[0].shutdown(), keeper=keeper,
        fresh=fresh, renew=renew, used_links=used_links)
    if lasting:
        server = page_fresh.same_port(again_port, lasting['port'], handler)
        fixed = False
        if server is None:
            server, fixed = address.bind(lasting['port'], token, a.owner, handler, gone=a.gone)
    else:
        server, fixed = ThreadingHTTPServer(('127.0.0.1', a.preview), handler), False
    box.append(server)
    server.daemon_threads = True
    port_box[0] = server.server_address[1]
    home = f'http://127.0.0.1:{port_box[0]}{address.HOME}'
    if again_port is None:  # a restarted server says nothing: the line holds the key, and was read the first time
        print(json.dumps({'port': port_box[0], 'token': token, 'fixed': fixed, 'home': home, 'pid': os.getpid(),
                          'url': address.link_url(port_box[0], token) if lasting else home}), flush=True)

    project = Path(a.project) if a.project else None
    if a.preview is None:
        try:
            phone.signins(data_dir)  # an earlier version's sign-ins are timed from here
        except OSError:
            log_failure(data_dir)
    attempts = phone.Attempts()
    lan = phone.Listener()  # the phone's listener, while this process holds the fixed port
    keeper.append(phone_port.Keeper(
        data_dir, token, phone_port.own_version(), port_box[0], lan,
        lambda p: ThreadingHTTPServer(('0.0.0.0', p), make_handler(
            token, page, [p], data_dir, project, [0.0], phone.names(), attempts, assets, fresh=fresh, renew=renew))))

    def phone_listener():
        """Opens or closes it as the setting says. Another session may hold the port: a newer version gets it from an
        older one, else try again later."""
        return keeper[0].update(*phone.wanted(data_dir))

    def watch_idle():
        keep = False
        while True:
            try:
                keep = phone_listener()
            except Exception:  # one failed turn is logged; the next one is tried
                log_failure(data_dir)
            time.sleep(min(5.0, a.idle))
            if a.owner and fixed:  # the session's server at the short address: a bookmark keeps working
                continue
            if not keep and time.monotonic() - seen[0] > a.idle:
                server.shutdown()
                return
    if a.preview is None:  # a preview server runs until stopped and opens nothing on the network
        threading.Thread(target=watch_idle, daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
        if lan.server is not None:
            lan.server.server_close()
    if again:  # an out-of-date server: the same process, pid, stdout, port and key, on the new code
        os.environ[page_fresh.AGAIN] = str(port_box[0])
        os.environ[page_fresh.SPENT] = page_fresh.links_to_hand(used_links)
        args = list(sys.argv[1:] if argv is None else argv)
        os.execv(sys.executable, [sys.executable, again[0], *args])
    return 0


if __name__ == '__main__':
    sys.exit(main())
