"""A base request handler and helpers for a plugin's local page server. Standard library only."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ASSET_TYPES = {
    '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.woff2': 'font/woff2',
}


class Handler(BaseHTTPRequestHandler):
    """Subclass it inside the plugin's `make_handler`, set `page_policy`, and add the routes and rules."""

    page_policy = "default-src 'none'"  # the Content-Security-Policy of an HTML answer that names none

    def log_message(self, *args):  # quiet: stdout is the mod's channel
        pass

    def send(self, code: int, body: bytes, kind: str = 'application/json', policy: str | None = None) -> None:
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if kind.startswith('text/html'):
            self.send_header('Content-Security-Policy', policy or self.page_policy)
        self.end_headers()
        self.wfile.write(body)

    def json(self, code: int, value) -> None:
        self.send(code, json.dumps(value).encode())

    def host(self) -> str:
        """The Host header, lower-cased ('' when there is none)."""
        return (self.headers.get('Host') or '').lower()

    def local_host(self, port: int) -> bool:
        """Whether the request names this computer at this port: 127.0.0.1 or localhost."""
        return self.host() in (f'127.0.0.1:{port}', f'localhost:{port}')

    def token_given(self) -> str:
        """The token the request carries: X-Token, else the first ?t= ('' when none)."""
        q = parse_qs(urlparse(self.path).query)
        return self.headers.get('X-Token') or (q.get('t') or [''])[0]

    def cookie(self, name: str) -> str | None:
        """The value of the first cookie called `name` in the Cookie header, else None. Each cookie is one
        `name=value` between semicolons, exactly: no quoting or other unwrapping."""
        for part in (self.headers.get('Cookie') or '').split(';'):
            key, eq, value = part.strip().partition('=')
            if eq and key == name:
                return value
        return None

    def redirect(self, code: int, location: str, set_cookie: str | None = None, no_store: bool = False) -> None:
        """A 302 or 303 with no body: Location, then Set-Cookie and Cache-Control: no-store when given."""
        self.send_response(code)
        self.send_header('Location', location)
        if set_cookie is not None:
            self.send_header('Set-Cookie', set_cookie)
        if no_store:
            self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', '0')
        self.end_headers()


def asset(assets_dir: Path | None, name: str) -> tuple[bytes, str] | None:
    """(bytes, content type) of one plain file name of a known type inside `assets_dir`, else None: no `/`, `\\`,
    `..` or NUL in the name, and the file resolves inside the folder."""
    kind = ASSET_TYPES.get(Path(name).suffix.lower())
    if assets_dir is None or kind is None or not name or any(c in name for c in ('/', '\\', '\0')) or '..' in name:
        return None
    file = assets_dir / name
    try:
        if not file.is_file() or file.resolve().parent != assets_dir.resolve():
            return None
        return file.read_bytes(), kind
    except OSError:
        return None


def with_custom_css(page: str, present: bool, href: str = 'custom.css') -> str:
    """The page with a stylesheet link before the first `</head>` (at the end when there is none), when `present`."""
    if not present:
        return page
    link = f'<link rel="stylesheet" href="{href}">'
    return page.replace('</head>', link + '</head>', 1) if '</head>' in page else page + link


def serve_background(server) -> threading.Thread:
    """Serves in a daemon thread (and the server's own request threads are daemons too)."""
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread
