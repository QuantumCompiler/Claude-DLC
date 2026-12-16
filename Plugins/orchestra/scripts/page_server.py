#!/usr/bin/env python3
"""The Orchestra app's local server (/orchestra:info open and /orchestra:create settings).

Serves app/dist/index.html (the built React app, with its files under app/dist/assets/) on 127.0.0.1, at a
random port, behind a random token, reads what its pages show
through orchestra_core.views, and reads and saves the
settings through orchestra_core.settings, which checks every value and writes a scope's file all or nothing.

It prints one JSON line, {"port", "token", "url"}, once it listens. It answers only requests that carry the
token and name 127.0.0.1 or localhost as their host, and it exits by itself once the page has not checked in
for IDLE_SECONDS (the tab was closed). If <data>/ui/custom.css exists, the page links it after its own styles
(served at /custom.css, no token; no other file of ui/ is served). Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import orchestra  # noqa: E402
from orchestra_core import hub, ledger, phone, views  # noqa: E402
from orchestra_core import project_key as pkey  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

IDLE_SECONDS = 600
MAX_BODY = 1 << 20
MAX_FORWARD = 32 << 20   # a plugin's request body, passed through
ASSET_TYPES = {
    '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.woff2': 'font/woff2',
}
CUSTOM_CSS = 'custom.css'  # <data>/ui/custom.css: the person's own look, linked after the built-in styles
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
               "connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
APP = Path(__file__).resolve().parent.parent / 'app'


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


def unquote_path(path: str) -> str:
    """The forwarded path stays as the browser encoded it; only what would leave /api/ is refused."""
    if '..' in unquote(path).split('/') or any(c in path for c in '\r\n '):
        raise hub.HubError('bad path')
    return path


def make_handler(token: str, page: str, port_box: list, data_dir: Path, project: Path | None, seen: list,
                 hosts: list | None = None, attempts=None, assets: Path | None = None, preview: bool = False,
                 plugins: bool = False):
    """With `hosts`, the handler is the phone's: it answers to those names, signs in by code, and only reads.
    `assets` is the folder /assets/<name> files are read from (the page's own assets/ folder). `plugins`: a preview
    that shows the other plugins' apps too, forwarding reads only."""
    remote = hosts is not None
    closed = remote or (preview and not plugins)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet: stdout is the mod's channel
            pass

        def _local_name(self) -> bool:
            host = (self.headers.get('Host') or '').lower()
            return host in [f'{name}:{port_box[0]}' for name in hosts]

        def _signed_in(self) -> bool:
            want = f"orchestra={phone.secret(data_dir)['cookie']}"
            given = [c.strip() for c in (self.headers.get('Cookie') or '').split(';')]
            return any(secrets.compare_digest(c.encode(), want.encode()) for c in given)

        def _sign_in_page(self, message: str, code: int = 200):
            self._send(code, phone.SIGN_IN.replace('__MESSAGE__', message).encode(), 'text/html; charset=utf-8',
                       "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")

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
            self.send_response(303)
            self.send_header('Location', '/')
            self.send_header('Set-Cookie', f"orchestra={secret['cookie']}; Max-Age=2592000; Path=/; HttpOnly; SameSite=Strict")
            self.send_header('Content-Length', '0')
            self.end_headers()

        def _allowed(self, need_token: bool = True) -> bool:
            host = (self.headers.get('Host') or '').lower()
            port = port_box[0]
            if remote:
                return self._local_name() and self._signed_in()
            if host not in (f'127.0.0.1:{port}', f'localhost:{port}'):
                return False
            if not need_token:
                return True
            q = parse_qs(urlparse(self.path).query)
            given = self.headers.get('X-Token') or (q.get('t') or [''])[0]
            return secrets.compare_digest(given, token)

        def _send(self, code: int, body: bytes, kind: str = 'application/json', policy: str | None = None) -> None:
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if kind.startswith('text/html'):
                self.send_header('Content-Security-Policy', policy or PAGE_POLICY)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, value) -> None:
            self._send(code, json.dumps(value).encode())

        def _describe(self):
            try:
                return self._json(200, {**cfg.describe(data_dir, project), 'remote': remote})
            except cfg.SettingsError as exc:  # a broken settings file: the page says so
                return self._json(400, {'error': str(exc)})

        def _view(self, path: str, query: dict):
            """A read-only page's data, or None when the path is none of them."""
            def phone_card():
                on, fixed = phone.wanted(data_dir)
                if not on:
                    return None
                return {'urls': [f'http://{name}:{fixed}' for name in phone.names()], 'code': phone.secret(data_dir)['code']}

            def one(name):
                return (query.get(name) or [''])[0]

            def describe(event):
                return orchestra.describe_event(event, cfg.load(data_dir, project)['values'])

            def hub_view():
                # the phone and a preview see Orchestra's own views only: a request forwarded from here would reach
                # another plugin as a local one, past its own phone rules and token
                folder = pkey.hub_root(data_dir)
                here = pkey.identify(project).get('key') if project else None
                return {'plugins': [] if closed else hub.listing(APP), 'here': here,
                        'projects': hub.projects(folder, only={'orchestra'} if closed else None)}

            only = one('project') or None
            makers = {
                '/api/hub': hub_view,
                '/api/home': lambda: {**views.home(data_dir, project, only), 'phone': None if remote else phone_card()},
                '/api/runs': lambda: {'runs': views.list_runs(data_dir, only)},
                '/api/run': lambda: views.run_detail(data_dir, one('session'), one('run')),
                '/api/costs': lambda: views.costs(data_dir, only),
                '/api/measurements': lambda: views.measurements(data_dir),
                '/api/activity': lambda: {'events': views.activity(data_dir, describe, only)},
            }
            if path not in makers:
                return self._json(404, {'error': 'not found'})
            try:
                value = makers[path]()
            except (cfg.SettingsError, ledger.LedgerError, OSError) as exc:
                return self._json(400, {'error': str(exc)})
            if value is None:
                return self._json(404, {'error': 'no such run'})
            return self._json(200, value)

        def _asset(self, path: str):
            """A file of the app's assets/ folder: no data in it, so no token (the host check and sign-in still apply)."""
            name = unquote(path[len('/assets/'):])
            kind = ASSET_TYPES.get(Path(name).suffix.lower())
            if assets is None or kind is None or not name or '/' in name or '\\' in name or '..' in name:
                return self._json(404, {'error': 'not found'})
            file = assets / name
            if not file.is_file():
                return self._json(404, {'error': 'not found'})
            try:
                body = file.read_bytes()
            except OSError:
                return self._json(404, {'error': 'not found'})
            return self._send(200, body, kind)

        def _custom_css(self) -> bytes | None:
            """The person's own look, <data>/ui/custom.css, or None when there is none. No other file of ui/ is read."""
            try:
                file = data_dir / 'ui' / CUSTOM_CSS
                return file.read_bytes() if file.is_file() else None
            except OSError:
                return None

        def _page(self) -> bytes:
            """The built page, with the token, and a link to custom.css after the built-in styles when the file exists."""
            text = page.replace('__TOKEN__', '' if remote else token)
            if self._custom_css() is not None:
                link = f'<link rel="stylesheet" href="{CUSTOM_CSS}">'
                text = text.replace('</head>', link + '</head>', 1) if '</head>' in text else text + link
            return text.encode()

        def _plugin(self, method: str):
            """/p/<plugin>/...: that plugin's built files, and its API forwarded to its own server."""
            url = urlparse(self.path)
            name, slash, rest = url.path[len('/p/'):].partition('/')
            folder = pkey.hub_root(data_dir)
            if closed or folder is None:
                return self._json(404, {'error': 'not found'})
            if preview and method != 'GET':  # its token is anyone's on this computer: nothing is changed or started
                return self._json(403, {'error': 'a preview of the hub only reads: open the app with '
                                                 '/orchestra:info open'})
            api = rest.startswith('api/')
            if not self._allowed(need_token=api or rest == ''):
                return self._json(403, {'error': 'forbidden'})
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
                    return self._send(code, out, kind, hub.POLICY)
                if method != 'GET' or not slash:
                    return self._json(404, {'error': 'not found'})
                if rest == '':
                    if not app['embed']:
                        return self._json(404, {'error': 'this app uses inline script, so it is not shown here'})
                    return self._send(200, hub.page(app, token, hub.custom_css(app) is not None),
                                      'text/html; charset=utf-8', hub.POLICY)
                if rest == CUSTOM_CSS:
                    found = hub.custom_css(app)
                    return (self._send(200, found, ASSET_TYPES['.css']) if found is not None
                            else self._json(404, {'error': 'not found'}))
                file = hub.asset(app, unquote(rest))
                if file is None:
                    return self._json(404, {'error': 'not found'})
                return self._send(200, file[0], file[1], hub.POLICY)
            except (hub.HubError, OSError) as exc:
                return self._json(502, {'error': str(exc)})

        def do_GET(self):
            if urlparse(self.path).path.startswith('/p/'):
                return self._plugin('GET')
            if remote and self._local_name() and not self._signed_in() and urlparse(self.path).path == '/':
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
            # A preview server (--preview) hands its page, token included, to anything on this computer.
            open_page = preview and urlparse(self.path).path == '/'
            if not self._allowed(need_token=not open_page):
                return self._json(403, {'error': 'forbidden'})
            seen[0] = time.monotonic()
            path = urlparse(self.path).path
            if path == '/':
                return self._send(200, self._page(), 'text/html; charset=utf-8')
            if path == '/api/ping':
                return self._json(200, {'ok': True})
            if path == '/api/settings':
                return self._describe()
            return self._view(path, parse_qs(urlparse(self.path).query))

        def _hide(self):
            """{"key", "hidden"}: a project out of the lists, or back. Nothing is deleted."""
            n = int(self.headers.get('Content-Length') or 0)
            try:
                body = json.loads(self.rfile.read(n) if 0 < n <= 1000 else b'null')
                hub.hide(pkey.hub_root(data_dir), str(body['key']), bool(body['hidden']))
            except (ValueError, KeyError, TypeError, OSError, hub.HubError) as exc:
                return self._json(400, {'error': str(exc)})
            return self._json(200, {'ok': True})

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

        def do_POST(self):
            if remote and self._local_name() and urlparse(self.path).path == '/signin':
                return self._sign_in()
            if urlparse(self.path).path.startswith('/p/'):
                return self._plugin('POST')
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            seen[0] = time.monotonic()
            if remote:
                return self._json(403, {'error': 'settings can only be changed on the Mac'})
            if urlparse(self.path).path == '/api/hide':
                return self._hide()
            if urlparse(self.path).path == '/api/open-artifact':
                return self._open_artifact()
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
    page = Path(a.page).read_text()
    assets = Path(a.page).resolve().parent / 'assets'
    token = secrets.token_urlsafe(24)
    port_box, seen = [0], [time.monotonic()]
    server = ThreadingHTTPServer(('127.0.0.1', a.preview or 0), make_handler(
        token, page, port_box, data_dir, Path(a.project) if a.project else None, seen, assets=assets,
        preview=a.preview is not None, plugins=a.plugins))
    server.daemon_threads = True
    port_box[0] = server.server_address[1]
    print(json.dumps({'port': port_box[0], 'token': token,
                      'url': f'http://127.0.0.1:{port_box[0]}/?t={token}'}), flush=True)

    project = Path(a.project) if a.project else None
    attempts = phone.Attempts()
    lan = [None]  # the phone's listener, while this process holds the fixed port

    def phone_listener():
        """Opens or closes it as the setting says. Another session may hold the port: try again later."""
        on, port = phone.wanted(data_dir)
        if lan[0] is not None and (not on or lan[0].server_address[1] != port):
            lan[0].shutdown()
            lan[0].server_close()
            lan[0] = None
        if on and lan[0] is None:
            try:
                found = ThreadingHTTPServer(('0.0.0.0', port), make_handler(
                    token, page, [port], data_dir, project, [0.0], phone.names(), attempts, assets))
            except (OSError, OverflowError):
                return on
            found.daemon_threads = True
            lan[0] = found
            threading.Thread(target=found.serve_forever, daemon=True).start()
        return on

    def watch_idle():
        while True:
            keep = phone_listener()
            time.sleep(min(5.0, a.idle))
            if not keep and time.monotonic() - seen[0] > a.idle:
                server.shutdown()
                return
    if a.preview is None:  # a preview server runs until stopped and opens nothing on the network
        threading.Thread(target=watch_idle, daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
