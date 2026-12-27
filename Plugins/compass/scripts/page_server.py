#!/usr/bin/env python3
"""Compass's own page server: what page_data reads from a project, for the built page. Read only: it answers GET
only, starts no job and writes nothing in any project. Standard library, and Ink's server code (vendor/ink-server).

    page_server.py --hub              started by the Orchestra hub: a free port, the record <hub>/compass.json
                                      ({port, token, pid}, yours only), and it stops when idle
    page_server.py --preview PORT     until stopped, the page needing no token link
    page_server.py                    a free port until stopped; the printed link carries the token

`--sample` (with --preview) shows the made-up sample instead of real projects. `<hub>` is $CLAUDE_HUB_DIR, else
~/.claude/hub. It listens on 127.0.0.1 only and prints one JSON line, {"port", "token", "url"}, once it does.

    /api/projects                                     the projects, for use outside the hub
    /api/listing?project=<key>                        page_data.listing
    /api/item?project=<key>&kind=<kind>&id=<id>       page_data.item

A project is named by its registry key, or "here" for the --cwd folder; a path is never taken from a request. With no
project the answer is {"picked": false}.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / 'vendor' / 'ink-server'))
sys.path.insert(0, str(PLUGIN / 'scripts'))
from ink_server import http as ink_http  # noqa: E402
import page_data  # noqa: E402

HUB_IDLE_SECONDS = 600
MAX_ENTRY_BYTES = 1_000_000  # one registry file
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
               "font-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
SAMPLE = 'sample'
HERE = 'here'


def hub_folder() -> Path:
    given = os.environ.get('CLAUDE_HUB_DIR')
    if given:
        return Path(given)
    return Path(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')) / 'hub'


# ------------------------------------------------------------------ the projects


def _registered(folder: Path) -> tuple[str, str | None, str]:
    """(name, project folder or None, last used) of one <hub>/projects/<key>: its files' "project"."paths", the first
    that is a folder."""
    name, root, last = '', None, ''
    for file in sorted(folder.glob('*.json')):
        try:
            if not file.is_file() or file.stat().st_size > MAX_ENTRY_BYTES:
                continue
            d = json.loads(file.read_text(encoding='utf-8'))
            project = d['project']
            paths, given = project.get('paths'), project.get('name')
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
        name = name or (given if isinstance(given, str) else '')
        last = max(last, str(d.get('last_used') or ''))
        for path in paths if isinstance(paths, list) else []:
            if root is None and isinstance(path, str) and os.path.isabs(path) and os.path.isdir(path):
                root = path
    return name or folder.name, root, last


def _keys() -> dict[str, Path]:
    """{key: registry folder}. A requested key is only ever looked up here, never joined to a path."""
    try:
        return {f.name: f for f in (hub_folder() / 'projects').iterdir() if f.is_dir()}
    except OSError:
        return {}


class Projects:
    """The real projects: the hub's registry, and the --cwd folder as "here"."""

    def __init__(self, cwd: str | None):
        self.here = str(Path(cwd).resolve()) if cwd and os.path.isdir(cwd) else None

    def listing(self) -> list[dict]:
        found = []
        for key, folder in _keys().items():
            name, root, last = _registered(folder)
            if root is not None and not (folder / 'hidden').is_file():
                found.append((last, {'key': key, 'name': name}))
        out = [row for _, row in sorted(found, key=lambda t: t[0], reverse=True)]
        if self.here:
            out.insert(0, {'key': HERE, 'name': Path(self.here).name})
        return out

    def find(self, key: str) -> tuple[str, dict] | None:
        """(key, what page_data takes) of a project; None when there is none with this key."""
        if key == HERE:
            return (key, {'root': self.here}) if self.here else None
        folder = _keys().get(key)
        root = None if folder is None else _registered(folder)[1]
        return None if root is None else (key, {'root': root})


class Sample:
    """The made-up project, the only one: shown with no project picked too."""

    def __init__(self, where: dict):
        self.where = where

    def listing(self) -> list[dict]:
        return [{'key': SAMPLE, 'name': 'Sample'}]

    def find(self, key: str) -> tuple[str, dict] | None:
        return (SAMPLE, self.where) if key in ('', SAMPLE) else None


# ------------------------------------------------------------------ the server


def _proof(token: str, nonce: str, port: int) -> str:
    """What the hub checks before it sends the token here (orchestra_core.hub._holds)."""
    text = f'server\n{nonce}\n{port}\n'
    return hmac.new(token.encode(), text.encode(), hashlib.sha256).hexdigest()


def _same(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode('utf-8', 'replace'), b.encode('utf-8', 'replace'))


def make_handler(token: str, page: Path, port_box: list, projects, preview: bool = False, seen: list | None = None):
    assets = page.resolve().parent / 'assets'

    class Handler(ink_http.Handler):
        page_policy = PAGE_POLICY

        def __getattr__(self, name):  # every method but GET, whatever its name
            if name.startswith('do_'):
                return self._refuse
            raise AttributeError(name)

        def _refuse(self) -> None:
            try:  # a short body left unread can reset the connection before the answer arrives
                self.rfile.read(min(max(int(self.headers.get('Content-Length') or 0), 0), 1 << 16))
            except (OSError, ValueError):
                pass
            body = b'' if self.command == 'HEAD' else json.dumps({'error': 'only GET is answered'}).encode()
            self.send(405, body)

        def do_GET(self):
            try:
                u = urlparse(self.path)
                q = parse_qs(u.query)
            except ValueError:
                return self.json(400, {'error': 'bad request'})
            if not self.local_host(port_box[0]):
                return self.json(403, {'error': 'forbidden'})
            one = lambda k: (q.get(k) or [''])[0]  # noqa: E731
            if u.path == '/srv/hello':
                return self.json(200, {'proof': _proof(token, one('n')[:64], port_box[0])})
            if u.path == '/':
                return self._page(one('t'))
            if u.path.startswith('/assets/'):  # they hold no data, so no token
                found = ink_http.asset(assets, unquote(u.path[len('/assets/'):]))
                if found is None:
                    return self.json(404, {'error': 'not found'})
                return self.send(200, found[0], found[1])
            if not _same(self.token_given(), token):
                return self.json(403, {'error': 'forbidden'})
            if seen is not None:
                seen[0] = time.monotonic()
            try:
                return self._api(u.path, one)
            except Exception as exc:  # the page says what could not be read
                return self.json(500, {'error': f'could not be read: {exc}'})

        def _page(self, given: str) -> None:
            try:
                text = page.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                return self.json(404, {'error': 'the page is not built'})
            text = text.replace('__TOKEN__', token if preview or _same(given, token) else '')
            text = re.sub(r'content="__[A-Z_]+__"', 'content=""', text)
            return self.send(200, text.encode(), 'text/html; charset=utf-8')

        def _api(self, path: str, one) -> None:
            if path == '/api/projects':
                return self.json(200, {'projects': projects.listing()})
            if path not in ('/api/listing', '/api/item'):
                return self.json(404, {'error': 'not found'})
            key = one('project')
            found = projects.find(key)
            if found is None:
                if not key:
                    return self.json(200, {'picked': False, 'message': 'No project is picked'})
                return self.json(404, {'error': 'no such project'})
            key, where = found
            if path == '/api/listing':
                return self.json(200, {**page_data.listing(**where), 'picked': True, 'key': key})
            row = page_data.item(kind=one('kind'), ident=one('id'), **where)
            if row is None:
                return self.json(404, {'error': 'not found'})
            return self.json(200, {**row, 'picked': True, 'key': key})

    return Handler


def register_in_hub(port: int, token: str) -> Path:
    """Says where this server is, for the hub: <hub>/compass.json, readable by you only. The newest server wins."""
    folder = hub_folder()
    folder.mkdir(parents=True, exist_ok=True)
    record, tmp = folder / 'compass.json', folder / f'compass.json.{os.getpid()}'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as out:
        os.chmod(tmp, 0o600)
        json.dump({'port': port, 'token': token, 'pid': os.getpid()}, out)
    os.replace(tmp, record)
    return record


def leave_hub(record: Path) -> None:
    """Removes this server's record, unless a newer server has written its own."""
    try:
        if json.loads(record.read_text()).get('pid') == os.getpid():
            record.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def serve(a, projects) -> int:
    token = secrets.token_urlsafe(24)
    port_box, seen = [0], [time.monotonic()]
    handler = make_handler(token, Path(a.page), port_box, projects, preview=a.preview is not None, seen=seen)
    try:
        server = ThreadingHTTPServer(('127.0.0.1', a.preview or 0), handler)
    except (OSError, OverflowError) as e:
        print(f'cannot listen: {e}', file=sys.stderr)
        return 1
    server.daemon_threads = True
    port = port_box[0] = server.server_address[1]
    record = None
    try:
        if a.hub:
            record = register_in_hub(port, token)
        link = '' if a.preview is not None else f'?t={token}'
        print(json.dumps({'port': port, 'token': token, 'url': f'http://127.0.0.1:{port}/{link}'}), flush=True)
        idle = HUB_IDLE_SECONDS if a.idle is None else a.idle
        if a.hub and idle > 0:
            def watch_idle():
                while time.monotonic() - seen[0] <= idle:
                    time.sleep(min(5.0, idle))
                server.shutdown()
            threading.Thread(target=watch_idle, daemon=True).start()
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if record is not None:
            leave_hub(record)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Compass's page server")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--hub', action='store_true', help='started by the Orchestra hub: a free port, and it stops when idle')
    mode.add_argument('--preview', type=int, metavar='PORT', help='serve on this port until stopped, the page needing no '
                      'token link: any program on this computer can then read what the page shows')
    p.add_argument('--sample', action='store_true', help='with --preview: the made-up sample, not real projects')
    p.add_argument('--cwd', help='a project folder, shown as "here"')
    p.add_argument('--page', default=str(PLUGIN / 'app' / 'dist' / 'index.html'))
    p.add_argument('--idle', type=float, help=f'with --hub: stop after this many idle seconds (default {HUB_IDLE_SECONDS}); 0: never')
    a = p.parse_args(argv)
    if a.sample and a.preview is None:
        p.error('--sample needs --preview')

    def stop(*_):  # so the hub record and the sample's folder are removed
        raise SystemExit(0)
    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)

    if not a.sample:
        return serve(a, Projects(a.cwd))
    sys.path.insert(0, str(PLUGIN / 'sample'))
    import load
    with tempfile.TemporaryDirectory(prefix='compass-sample-') as tmp:
        return serve(a, Sample(load.load(tmp)))


if __name__ == '__main__':
    sys.exit(main())
