#!/usr/bin/env python3
"""Atelier's own page server: what page_data reads from a project, for the built page. Read only: it answers GET
only (and, opened on its own, a newer server's handover), starts no job, records no choice and writes nothing in any
project. Standard library, and Ink's server code (vendor/ink-server).

    page_server.py --hub              started by the Orchestra hub: a free port, the record <hub>/atelier.json
                                      ({port, token, pid}, yours only), and it stops when idle
    page_server.py --preview PORT     until stopped, the page needing no token link; never the app's own port
    page_server.py                    the app on its own, at its short address, until stopped

On its own the app is at http://127.0.0.1:<port>/atelier, whose port and key are kept in app.json in the plugin data
folder (address.py): --data, else $CLAUDE_PLUGIN_DATA, else plugins/data/atelier-atelier-local under
$CLAUDE_CONFIG_DIR or ~/.claude. It takes that port when free, or from a server that proves it holds the key and is the
same session's (--owner) or has had no page for 30 seconds; else it takes a free port and says so ("fixed": false).
It prints one JSON line, {"port", "fixed", "home", "url", "pid"}, without the key: url opens the page once and hands
it the key, which the page keeps; home is the short address.

`<hub>` is $CLAUDE_HUB_DIR, else ~/.claude/hub. It listens on 127.0.0.1 only. With --hub or --preview the line it
prints once it does is {"port", "token", "url"}.

    /api/ping                                         {"ok", "pid"}: the page, on its own, is still open
    /api/projects                                     the projects, for use outside the hub
    /api/listing?project=<key>                        page_data.listing
    /api/item?project=<key>&kind=<kind>&id=<id>       page_data.item

A project is named by its registry key, or "here" for the --cwd folder; a path is never taken from a request. With no
project the answer is {"picked": false}. A project's mockups are only ever a string inside a JSON answer: no address
here shows one as a page.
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
import threading
import time
from collections import deque
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.dont_write_bytecode = True
PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / 'vendor' / 'ink-server'))
sys.path.insert(0, str(PLUGIN / 'scripts'))
from ink_server import http as ink_http  # noqa: E402
import address  # noqa: E402
import page_data  # noqa: E402

HUB_IDLE_SECONDS = 600
MAX_ENTRY_BYTES = 1_000_000  # one registry file
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
               "font-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
HERE = 'here'
NOT_BUILT = 'the page is not built: app/dist/index.html is missing'
DATA_NAME = 'atelier-atelier-local'


def _config_folder() -> Path:
    return Path(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'))


def hub_folder() -> Path:
    given = os.environ.get('CLAUDE_HUB_DIR')
    if given:
        return Path(given)
    return _config_folder() / 'hub'


def data_folder(given: str | None) -> Path:
    given = given or os.environ.get('CLAUDE_PLUGIN_DATA')
    return Path(given) if given else _config_folder() / 'plugins' / 'data' / DATA_NAME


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


# ------------------------------------------------------------------ the server


def _proof(token: str, nonce: str, port: int) -> str:
    """What the hub checks before it sends the token here (orchestra_core.hub._holds)."""
    text = f'server\n{nonce}\n{port}\n'
    return hmac.new(token.encode(), text.encode(), hashlib.sha256).hexdigest()


def _same(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode('utf-8', 'replace'), b.encode('utf-8', 'replace'))


def make_handler(token: str, page: Path, port_box: list, projects, preview: bool = False, seen: list | None = None,
                 lasting: bool = False, owner: str = '', stop=None):
    """With `lasting` the server is the app on its own, at its short address: `token` is the kept key, `owner` the
    session the server is for, and `stop` ends it when a newer server takes its address."""
    assets = page.resolve().parent / 'assets'
    nonces: deque = deque(maxlen=64)  # given out by /srv/hello, each good for one call
    used_links: set = set()

    class Handler(ink_http.Handler):
        page_policy = PAGE_POLICY

        def __getattr__(self, name):  # every method but GET and POST, whatever its name
            if name.startswith('do_'):
                return self._refuse
            raise AttributeError(name)

        def _drain(self) -> None:
            try:  # a short body left unread can reset the connection before the answer arrives
                self.rfile.read(min(max(int(self.headers.get('Content-Length') or 0), 0), 1 << 16))
            except (OSError, ValueError):
                pass

        def _refuse(self) -> None:
            self._drain()
            self._not_answered()

        def _not_answered(self) -> None:
            body = b'' if self.command == 'HEAD' else json.dumps({'error': 'only GET is answered'}).encode()
            self.send(405, body)

        def _proven(self) -> bool:
            """A /srv call carrying a proof for a nonce given out here, which is then spent."""
            nonce, given = self.headers.get('X-Nonce') or '', self.headers.get('X-Proof') or ''
            try:
                nonces.remove(nonce)
            except ValueError:
                return False
            want = address.proof(token, 'client', nonce, port_box[0], urlparse(self.path).path)
            return hmac.compare_digest(given.encode(), want.encode())

        def do_POST(self):
            """One POST is answered, and only on its own: a newer server takes this address."""
            self._drain()
            try:
                path = urlparse(self.path).path
            except ValueError:
                path = ''
            if not (lasting and path == '/srv/handover'):
                return self._not_answered()
            if not (self.local_host(port_box[0]) and self._proven()):
                return self.json(403, {'error': 'forbidden'})
            self.json(200, {'stopping': True})
            if stop is not None:
                threading.Thread(target=stop, daemon=True).start()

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
                if not lasting:
                    return self.json(200, {'proof': _proof(token, one('n')[:64], port_box[0])})
                mine = secrets.token_hex(16)
                nonces.append(mine)
                return self.json(200, {'proof': address.proof(token, 'server', one('n')[:64], port_box[0]),
                                       'nonce': mine})
            if lasting and u.path == '/srv/whoami':
                if not self._proven():
                    return self.json(403, {'error': 'forbidden'})
                return self.json(200, {'owner': owner, 'page_idle': time.monotonic() - seen[0]})
            if lasting and u.path in ('/', address.HOME):
                return self._home(u.path, one('k'))
            if preview and u.path in ('/', address.HOME):  # its own key, to anything on this computer
                return self._page(token)
            if u.path == '/':
                return self._page(token if _same(one('t'), token) else '')
            if u.path.startswith('/assets/'):  # they hold no data, so no token
                found = ink_http.asset(assets, unquote(u.path[len('/assets/'):]))
                if found is None:
                    return self.json(404, {'error': 'not found'})
                if lasting:
                    seen[0] = time.monotonic()
                return self.send(200, found[0], found[1])
            if not _same(self.token_given(), token):
                return self.json(403, {'error': 'forbidden'})
            if seen is not None:
                seen[0] = time.monotonic()
            try:
                return self._api(u.path, one)
            except Exception as exc:  # the page says what could not be read
                return self.json(500, {'error': f'could not be read: {exc}'})

        def _home(self, path: str, given: str) -> None:
            """The page, at /atelier. A link from address.link_url (/?k=…) gets it with the key, which the page
            keeps; without one it comes with none and uses the kept key. / without a link goes to /atelier."""
            linked = path == '/' and bool(given) and address.link_ok(given, port_box[0], token, used_links)
            if path == '/' and not linked:
                return self.redirect(302, address.HOME, no_store=True)
            if linked:
                seen[0] = time.monotonic()
            return self._page(token if linked else '', keep=linked)

        def _page(self, key: str, keep: bool = False) -> None:
            """The built page, with `key` for it to use (and keep, with `keep`)."""
            try:
                text = page.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                return self.json(404, {'error': NOT_BUILT})
            text = text.replace('__TOKEN__', key).replace('__KEEP__', '1' if keep else '')
            text = re.sub(r'content="__[A-Z_]+__"', 'content=""', text)
            return self.send(200, text.encode(), 'text/html; charset=utf-8')

        def _api(self, path: str, one) -> None:
            if path == '/api/ping':  # an open page on its own asks, so its address is not taken (address.bind)
                return self.json(200, {'ok': True, 'pid': os.getpid()})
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
    """Says where this server is, for the hub: <hub>/atelier.json, readable by you only. The newest server wins."""
    folder = hub_folder()
    folder.mkdir(parents=True, exist_ok=True)
    record, tmp = folder / 'atelier.json', folder / f'atelier.json.{os.getpid()}'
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
    kept = None  # the app on its own: its lasting port and key. No other mode reads or makes app.json
    if not a.hub and a.preview is None:
        try:
            kept = address.app_address(data_folder(a.data), a.port)
        except (OSError, ValueError) as exc:
            print(json.dumps({'error': f'the app’s address cannot be kept: {exc}'}), flush=True)
            return 1
    elif a.preview == address.DEFAULT_PORT:  # a preview gives its key to anyone, and a browser may hold the app's
        print(json.dumps({'error': f'port {a.preview} is the app’s own: preview on another'}), flush=True)
        return 1
    token = kept['token'] if kept else secrets.token_urlsafe(24)
    port_box, seen, box = [0], [time.monotonic()], []
    handler = make_handler(token, Path(a.page), port_box, projects, preview=a.preview is not None, seen=seen,
                           lasting=kept is not None, owner=a.owner, stop=lambda: box[0].shutdown())
    fixed = False
    try:
        if kept:
            server, fixed = address.bind(kept['port'], token, a.owner, handler, gone=a.gone)
        else:
            server = ThreadingHTTPServer(('127.0.0.1', a.preview or 0), handler)
    except (OSError, OverflowError) as e:
        print(f'cannot listen: {e}', file=sys.stderr)
        return 1
    if server is None:
        print('cannot listen: no free port', file=sys.stderr)
        return 1
    box.append(server)
    server.daemon_threads = True
    port = port_box[0] = server.server_address[1]
    record = None
    try:
        if a.hub:
            record = register_in_hub(port, token)
        if kept:
            line = {'port': port, 'fixed': fixed, 'home': f'http://127.0.0.1:{port}{address.HOME}',
                    'url': address.link_url(port, token), 'pid': os.getpid()}
        else:
            link = '' if a.preview is not None else f'?t={token}'
            line = {'port': port, 'token': token, 'url': f'http://127.0.0.1:{port}/{link}'}
        print(json.dumps(line), flush=True)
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
    p = argparse.ArgumentParser(description="Atelier's page server")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--hub', action='store_true', help='started by the Orchestra hub: a free port, and it stops when idle')
    mode.add_argument('--preview', type=int, metavar='PORT', help='serve on this port until stopped, the page needing no '
                      'token link: any program on this computer can then read what the page shows')
    p.add_argument('--cwd', help='a project folder, shown as "here"')
    p.add_argument('--page', default=str(PLUGIN / 'app' / 'dist' / 'index.html'))
    p.add_argument('--idle', type=float, help=f'with --hub: stop after this many idle seconds (default {HUB_IDLE_SECONDS}); 0: never')
    p.add_argument('--data', help='the plugin data folder, for app.json; CLAUDE_PLUGIN_DATA by default')
    p.add_argument('--owner', default='', help='the session this server is for: a newer server of the same session '
                   'takes its address at once')
    p.add_argument('--port', type=int, help='on its own: use this port from now on (saved in app.json)')
    p.add_argument('--gone', type=float, default=address.GONE_SECONDS, help=argparse.SUPPRESS)
    a = p.parse_args(argv)

    def stop(*_):  # so the hub record is removed
        raise SystemExit(0)
    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)

    return serve(a, Projects(a.cwd))


if __name__ == '__main__':
    sys.exit(main())
