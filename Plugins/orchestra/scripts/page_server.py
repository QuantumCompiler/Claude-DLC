#!/usr/bin/env python3
"""The Orchestra app's local server (/orchestra:open and /orchestra:settings).

Serves assets/app.html on 127.0.0.1, at a random port, behind a random token, reads what its pages show
through orchestra_core.views, and reads and saves the
settings through orchestra_core.settings, which checks every value and writes a scope's file all or nothing.

It prints one JSON line, {"port", "token", "url"}, once it listens. It answers only requests that carry the
token and name 127.0.0.1 or localhost as their host, and it exits by itself once the page has not checked in
for IDLE_SECONDS (the tab was closed). Standard library only.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import orchestra  # noqa: E402
from orchestra_core import ledger, views  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

IDLE_SECONDS = 120
MAX_BODY = 1 << 20


def make_handler(token: str, page: str, port_box: list, data_dir: Path, project: Path | None, seen: list):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet: stdout is the mod's channel
            pass

        def _allowed(self) -> bool:
            host = (self.headers.get('Host') or '').lower()
            port = port_box[0]
            if host not in (f'127.0.0.1:{port}', f'localhost:{port}'):
                return False
            q = parse_qs(urlparse(self.path).query)
            given = self.headers.get('X-Token') or (q.get('t') or [''])[0]
            return secrets.compare_digest(given, token)

        def _send(self, code: int, body: bytes, kind: str = 'application/json') -> None:
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if kind.startswith('text/html'):
                self.send_header('Content-Security-Policy',
                                 "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                 "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, value) -> None:
            self._send(code, json.dumps(value).encode())

        def _describe(self):
            try:
                return self._json(200, cfg.describe(data_dir, project))
            except cfg.SettingsError as exc:  # a broken settings file: the page says so
                return self._json(400, {'error': str(exc)})

        def _view(self, path: str, query: dict):
            """A read-only page's data, or None when the path is none of them."""
            def one(name):
                return (query.get(name) or [''])[0]

            def describe(event):
                return orchestra.describe_event(event, cfg.load(data_dir, project)['values'])

            makers = {
                '/api/home': lambda: views.home(data_dir, project),
                '/api/runs': lambda: {'runs': views.list_runs(data_dir)},
                '/api/run': lambda: views.run_detail(data_dir, one('session'), one('run')),
                '/api/costs': lambda: views.costs(data_dir),
                '/api/measurements': lambda: views.measurements(data_dir),
                '/api/activity': lambda: {'events': views.activity(data_dir, describe)},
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

        def do_GET(self):
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            seen[0] = time.monotonic()
            path = urlparse(self.path).path
            if path == '/':
                return self._send(200, page.replace('__TOKEN__', token).encode(), 'text/html; charset=utf-8')
            if path == '/api/ping':
                return self._json(200, {'ok': True})
            if path == '/api/settings':
                return self._describe()
            return self._view(path, parse_qs(urlparse(self.path).query))

        def do_POST(self):
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            seen[0] = time.monotonic()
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
    p.add_argument('--page', default=str(Path(__file__).resolve().parent.parent / 'assets' / 'app.html'))
    p.add_argument('--idle', type=float, default=IDLE_SECONDS)
    a = p.parse_args(argv)
    try:
        data_dir = cfg.resolve_data_dir(a.data)
    except cfg.SettingsError as exc:
        print(json.dumps({'error': str(exc)}), flush=True)
        return 1
    page = Path(a.page).read_text()
    token = secrets.token_urlsafe(24)
    port_box, seen = [0], [time.monotonic()]
    server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(
        token, page, port_box, data_dir, Path(a.project) if a.project else None, seen))
    server.daemon_threads = True
    port_box[0] = server.server_address[1]
    print(json.dumps({'port': port_box[0], 'token': token,
                      'url': f'http://127.0.0.1:{port_box[0]}/?t={token}'}), flush=True)

    def watch_idle():
        while True:
            time.sleep(min(5.0, a.idle))
            if time.monotonic() - seen[0] > a.idle:
                server.shutdown()
                return
    threading.Thread(target=watch_idle, daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
