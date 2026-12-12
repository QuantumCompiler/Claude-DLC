#!/usr/bin/env python3
"""counsel-review's local web pages: /counsel-review:create (--kind creator) and /counsel-review:settings (--kind settings).

Creator: the mod owns the conversation and the model. This server only:
  - serves the page (assets/creator.html) on 127.0.0.1, at a random port, behind a random token;
  - holds the latest state the mod sent (POST /mod/state), which the page long-polls (GET /api/state);
  - queues what the person does on the page (POST /api/event), which the mod long-polls (GET /mod/events).

Settings: the page reads and saves the settings here, through counsel_core.settings, which checks every
value and writes settings.toml all or nothing. The mod is not involved after it starts the server.

It prints one JSON line, {"port", "token", "url"}, once it listens. It answers only requests that carry
the token and name 127.0.0.1 or localhost as their host, and it exits by itself after IDLE_SECONDS with
no sign of life: from the mod for the creator (its session ended or reloaded), from the page for the
settings (the tab was closed). Standard library only.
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

IDLE_SECONDS = 120
WAIT_SECONDS = 25
MAX_BODY = 1 << 20
EVENT_KINDS = {'say', 'pick', 'save', 'talk', 'close'}


class Relay:
    def __init__(self):
        self.cond = threading.Condition()
        self.state: dict = {}
        self.version = 0
        self.events: list = []
        self.mod_seen = time.monotonic()

    def set_state(self, state: dict) -> int:
        with self.cond:
            self.state = state
            self.version += 1
            self.cond.notify_all()
            return self.version

    def wait_state(self, since: int, wait: float) -> dict:
        end = time.monotonic() + wait
        with self.cond:
            while self.version <= since and (left := end - time.monotonic()) > 0:
                self.cond.wait(left)
            return {'version': self.version, 'state': self.state}

    def add_event(self, event: dict) -> None:
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()

    def take_events(self, wait: float) -> list:
        end = time.monotonic() + wait
        with self.cond:
            while not self.events and (left := end - time.monotonic()) > 0:
                self.cond.wait(left)
            out, self.events = self.events, []
            return out


def make_handler(relay: Relay, token: str, page: str, port_box: list, kind: str = 'creator'):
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

        def _body(self):
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                raise ValueError('body too large')
            return json.loads(self.rfile.read(n) or b'null')

        def do_GET(self):
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            if kind == 'settings':
                relay.mod_seen = time.monotonic()  # the open page is the sign of life
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == '/':
                return self._send(200, page.replace('__TOKEN__', token).encode(), 'text/html; charset=utf-8')
            if u.path == '/api/ping':
                return self._json(200, {'ok': True})
            if kind == 'settings' and u.path == '/api/settings':
                from counsel_core import settings
                try:
                    return self._json(200, settings.describe())
                except Exception as exc:  # a broken settings.toml: the page says so
                    return self._json(400, {'error': str(exc)})
            if u.path == '/api/state':
                since = int((q.get('since') or ['0'])[0] or 0)
                return self._json(200, relay.wait_state(since, WAIT_SECONDS))
            if u.path == '/mod/events':
                relay.mod_seen = time.monotonic()
                wait = min(float((q.get('wait') or [str(WAIT_SECONDS)])[0]), WAIT_SECONDS)
                events = relay.take_events(wait)
                relay.mod_seen = time.monotonic()
                return self._json(200, {'events': events})
            return self._json(404, {'error': 'not found'})

        def do_POST(self):
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            path = urlparse(self.path).path
            if kind == 'settings':
                relay.mod_seen = time.monotonic()
            try:
                body = self._body()
            except ValueError as exc:
                return self._json(400, {'error': str(exc)})
            if kind == 'settings' and path == '/api/settings':
                from counsel_core import settings
                if not isinstance(body, dict):
                    return self._json(400, {'error': 'expected {"set": {...}, "reset": [...]}'})
                values, resets = body.get('set') or {}, body.get('reset') or []
                if not (isinstance(values, dict) and all(isinstance(v, str) for v in values.values())
                        and isinstance(resets, list) and all(isinstance(k, str) for k in resets)):
                    return self._json(400, {'error': 'set takes text values and reset takes setting names'})
                try:
                    return self._json(200, settings.save(values, resets))
                except Exception as exc:  # a refused value: nothing was saved
                    return self._json(400, {'error': str(exc)})
            if path == '/mod/state':
                relay.mod_seen = time.monotonic()
                if not isinstance(body, dict):
                    return self._json(400, {'error': 'state must be an object'})
                return self._json(200, {'version': relay.set_state(body)})
            if path == '/api/event':
                if not (isinstance(body, dict) and body.get('kind') in EVENT_KINDS):
                    return self._json(400, {'error': 'unknown event'})
                relay.add_event(body)
                return self._json(200, {'ok': True})
            return self._json(404, {'error': 'not found'})

    return Handler


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--kind', choices=('creator', 'settings'), default='creator')
    p.add_argument('--page', help='the page to serve; by default assets/<kind>.html')
    p.add_argument('--idle', type=float, default=IDLE_SECONDS)
    a = p.parse_args(argv)
    page = Path(a.page or Path(__file__).resolve().parent.parent / 'assets' / f'{a.kind}.html').read_text()
    token = secrets.token_urlsafe(24)
    relay = Relay()
    port_box = [0]
    server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(relay, token, page, port_box, a.kind))
    server.daemon_threads = True
    port_box[0] = server.server_address[1]
    print(json.dumps({'port': port_box[0], 'token': token,
                      'url': f'http://127.0.0.1:{port_box[0]}/?t={token}'}), flush=True)

    def watch_idle():
        while True:
            time.sleep(min(5.0, a.idle))
            if time.monotonic() - relay.mod_seen > a.idle:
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
