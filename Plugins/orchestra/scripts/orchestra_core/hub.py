"""The hub (docs/hub-design.md): one place for every installed plugin's app, under Orchestra's own page server.

A plugin declares its app in its persona.json:

    "app": {"title": "...", "icon": "bolt", "dist": "app/dist", "server": ["scripts/page_server.py"],
            "nav": [{"route": "reviews", "label": "Reviews", "icon": "list"}]}

The hub serves its built files under /p/<id>/ and forwards /p/<id>/api/... to the plugin's own server on
127.0.0.1, adding that server's token. A running server says where it is in <hub>/<id>.json ({port, token, pid},
the user's only); with none running, the hub starts the declared script, which must write that file. Before the token
is sent there, the server proves it holds it: GET /srv/hello?n=<nonce> answers {"proof"}, the HMAC-SHA256, keyed with
the token, of "server", the nonce and the port, one per line (Foundry's server does). Without
"server" the app is static. An app that declares only a title and an icon (no "dist", "note", "server" or "preview")
is a drawn page: Orchestra draws it (orchestra_core.plugin_page), for an installed plugin whether it is on or off.
Orchestra keeps no list of plugins, and reads nothing else of theirs but the project
registry files. No model calls. Standard library only.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

from . import ledger, packs, runner
from . import project_key as pkey  # a copy: Shared/projects/sync.py writes it

POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
          "font-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
FILE_TYPES = {
    '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml',
    '.png': 'image/png', '.jpg': 'image/jpeg', '.ico': 'image/x-icon', '.woff2': 'font/woff2',
    '.json': 'application/json', '.html': 'text/html; charset=utf-8', '.txt': 'text/plain; charset=utf-8',
}
START_S = 10        # a plugin's server has this long to say where it is
FORWARD_S = 120     # one forwarded request
ROUTE = re.compile(r'^[A-Za-z0-9_-]+$')
INLINE_SCRIPT = re.compile(r'<script\b(?![^>]*\ssrc\s*=)[^>]*>\s*[^\s<]|\son[a-z]+\s*=\s*["\']', re.I)
_starting: dict[str, threading.Lock] = {}
_guard = threading.Lock()


class HubError(Exception):
    pass


# ------------------------------------------------------------------ finding the apps


def _enabled() -> dict:
    try:
        value = json.loads((ledger.config_dir() / 'settings.json').read_text()).get('enabledPlugins')
    except (OSError, ValueError, AttributeError):
        return {}
    return value if isinstance(value, dict) else {}


def _names() -> set[str]:
    """Plugins that are installed and not switched off, and those beside Orchestra (a checkout)."""
    off = _enabled()
    names = {key.partition('@')[0] for key in packs._installed() if off.get(key) is not False}
    try:
        for folder in packs.PLUGIN_ROOT.parent.iterdir():
            if (folder / 'persona.json').is_file():
                names.add(folder.name)
    except OSError:
        pass
    names.discard('orchestra')
    return names


def _inside(root: Path, value) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    path = (root / value).resolve()
    return path if path.is_relative_to(root) else None


def _ink_version(folder: Path) -> str | None:
    try:
        return (folder / 'vendor' / 'ink' / 'VERSION').read_text().split()[0]
    except (OSError, IndexError):
        return None


def app_of(name: str) -> dict | None:
    """The app a plugin declares, checked; None when it declares none or what it declares is unusable."""
    try:
        found = packs.find_plugin(name)
        root = found['root']
        declared = json.loads((root / 'persona.json').read_text()).get('app')
    except (packs.PackError, OSError, ValueError, AttributeError):
        return None
    if not isinstance(declared, dict):
        return None
    title, icon = str(declared.get('title') or name), str(declared.get('icon') or 'doc')
    if (declared.get('title') and declared.get('icon')  # nothing of its own to show: Orchestra draws the page
            and not any(k in declared for k in ('dist', 'note', 'server', 'preview'))):
        return {'id': name, 'title': title, 'icon': icon, 'nav': [], 'note': None, 'embed': False, 'ink': None,
                'root': root, 'data': found['data'], 'server': None, 'dist': None, 'preview': None, 'page': True}
    preview = declared.get('preview')  # how the desktop app's servers list runs it: orchestra_core.servers
    note = declared.get('note')
    if declared.get('dist') is None and isinstance(note, str) and note:  # no app of its own: say so, and link out
        return {'id': name, 'title': title, 'icon': icon, 'nav': [], 'note': note, 'embed': False, 'ink': None,
                'root': root, 'data': found['data'], 'server': None, 'dist': None, 'preview': preview}
    dist = _inside(root, declared.get('dist'))
    if dist is None or not (dist / 'index.html').is_file():
        return None
    server = declared.get('server')
    if server is not None:
        script = _inside(root, server[0]) if isinstance(server, list) and server else None
        if script is None or not script.is_file() or not all(isinstance(a, str) for a in server):
            return None
        server = [str(script), *server[1:]]
    nav = [{'route': n['route'], 'label': str(n.get('label') or n['route']), 'icon': str(n.get('icon') or 'doc')}
           for n in declared.get('nav') or [] if isinstance(n, dict) and ROUTE.match(str(n.get('route', '')))]
    try:
        page = (dist / 'index.html').read_text()
    except OSError:
        return None
    return {'id': name, 'title': title, 'icon': icon, 'note': None,
            'nav': nav, 'dist': dist, 'root': root, 'data': found['data'], 'server': server,
            'embed': not INLINE_SCRIPT.search(page), 'ink': _ink_version(dist.parent),
            'preview': preview}


def _installed_names() -> set[str]:
    """Every installed plugin but Orchestra, on or off."""
    return {key.partition('@')[0] for key in packs._installed()} - {'orchestra'}


def apps() -> list[dict]:
    """The apps to list: a drawn page for any installed plugin, any other app only for one not switched off."""
    on, installed = _names(), _installed_names()
    found = (a for a in map(app_of, on | installed) if a)
    return sorted((a for a in found if a['id'] in (installed if a.get('page') else on)), key=lambda a: a['title'].lower())


def listing(own_app: Path) -> list[dict]:
    """What the page needs to draw each plugin's group: no paths and no tokens."""
    mine = _ink_version(own_app)
    return [{'id': a['id'], 'title': a['title'], 'icon': a['icon'], 'nav': a['nav'], 'embed': a['embed'], 'note': a['note'],
             'ink': a['ink'] if a['ink'] != mine else None, 'page': bool(a.get('page'))} for a in apps()]


def find(name: str) -> dict:
    app = app_of(name) if name in _names() else None
    if app is None or app['dist'] is None:
        raise HubError(f'no app for {name}')
    return app


# ------------------------------------------------------------------ files


def page(app: dict, token: str, custom_css: bool, phone: bool = False) -> bytes:
    """The plugin's built index.html with the hub's token where its own server would put one. For a phone, an app
    that has a phone mode is told it is on one that only reads."""
    text = (app['dist'] / 'index.html').read_text().replace('__TOKEN__', token)
    if phone:
        text = text.replace('content="__PHONE__"', 'content="1"')
    text = re.sub(r'content="__[A-Z_]+__"', 'content=""', text)
    if custom_css:
        link = '<link rel="stylesheet" href="custom.css">'
        text = text.replace('</head>', link + '</head>', 1) if '</head>' in text else text + link
    return text.encode()


def custom_css(app: dict) -> bytes | None:
    try:
        file = app['data'] / 'ui' / 'custom.css'
        return file.read_bytes() if file.is_file() else None
    except OSError:
        return None


def asset(app: dict, relative: str) -> tuple[bytes, str] | None:
    """A file of the built app, never one outside it, and never index.html (which carries the token)."""
    path = (app['dist'] / relative).resolve()
    kind = FILE_TYPES.get(path.suffix.lower())
    if kind is None or not path.is_relative_to(app['dist']) or path == app['dist'] / 'index.html' or not path.is_file():
        return None
    try:
        return path.read_bytes(), kind
    except OSError:
        return None


# ------------------------------------------------------------------ the plugin's server


def _record(hub: Path, name: str) -> tuple[int, str] | None:
    """(port, token) of the plugin's running server, from <hub>/<name>.json."""
    try:
        d = json.loads((hub / f'{name}.json').read_text())
        port, token, pid = d['port'], d['token'], d['pid']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not (isinstance(port, int) and 0 < port < 65536 and isinstance(token, str) and isinstance(pid, int)
            and pid > 0 and runner.alive(pid)):
        return None
    return (port, token) if _holds(port, token) else None


def _holds(port: int, token: str) -> bool:
    """That what listens on the port holds the recorded token, asked without sending it: a record outlives its
    server, and the port and process number can both be another program's by then."""
    nonce = secrets.token_hex(16)
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        conn.request('GET', f'/srv/hello?n={nonce}')
        given = str(json.loads(conn.getresponse().read(4096))['proof'])
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return False
    finally:
        conn.close()
    mine = hmac.new(token.encode(), f'server\n{nonce}\n{port}\n'.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(given.encode(), mine.encode())


def server_for(app: dict, hub: Path) -> tuple[int, str]:
    found = _record(hub, app['id'])
    if found:
        return found
    if not app['server']:
        raise HubError(f"{app['title']} has no server")
    with _guard:
        lock = _starting.setdefault(app['id'], threading.Lock())
    with lock:  # several requests arrive at once: one server
        found = _record(hub, app['id'])
        if found:
            return found
        app['data'].mkdir(parents=True, exist_ok=True)
        env = {**os.environ, 'CLAUDE_PLUGIN_DATA': str(app['data']), 'CLAUDE_PLUGIN_ROOT': str(app['root']),
               'CLAUDE_HUB_DIR': str(hub)}
        with open(app['data'] / 'hub-server.log', 'a') as err:
            proc = subprocess.Popen([sys.executable, *app['server']], cwd=tempfile.gettempdir(), env=env,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                    start_new_session=True)
        end = time.monotonic() + START_S
        while time.monotonic() < end and proc.poll() is None:
            found = _record(hub, app['id'])
            if found:
                return found
            time.sleep(0.1)
        raise HubError(f"{app['title']}'s server did not start; see {app['data'] / 'hub-server.log'}")


def forward(app: dict, hub: Path, method: str, path: str, query: str, body: bytes | None,
            content_type: str | None) -> tuple[int, str, bytes]:
    """One API call to the plugin's server, with its token in place of the hub's. Returns (status, type, body)."""
    port, token = server_for(app, hub)
    if query:
        query = urlencode([(k, token if k == 't' else v) for k, v in parse_qsl(query, keep_blank_values=True)])
    headers = {'X-Token': token}
    if content_type:
        headers['Content-Type'] = content_type
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=FORWARD_S)
    try:
        conn.request(method, path + (f'?{query}' if query else ''), body=body, headers=headers)
        r = conn.getresponse()
        return r.status, r.headers.get('Content-Type') or 'application/octet-stream', r.read()
    except (OSError, http.client.HTTPException) as exc:
        raise HubError(f"{app['title']}'s server did not answer: {exc}") from None
    finally:
        conn.close()


# ------------------------------------------------------------------ projects


# The atlas is a project's own files, so it is never given the app's origin: `sandbox` without allow-same-origin, on
# the response too, so an atlas opened by its address is as closed as one in the frame (which carries the same words).
# It fetches nothing: the page server puts its ticket files into the page (atlas_tickets).
ATLAS_SANDBOX = 'allow-scripts allow-popups allow-popups-to-escape-sandbox allow-downloads'
ATLAS_POLICY = (f"sandbox {ATLAS_SANDBOX}; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "img-src data:; font-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'; "
                "frame-ancestors 'self'")
ATLAS_TICKETS_MAX = 24 << 20
ATLAS_EXTENSIONS = ('.html', '.json', '.css', '.js', '.svg', '.png', '.jpg', '.ico', '.woff2', '.txt')


def local_atlas(paths: list[str]) -> Path | None:
    """The folder of the atlas Charter built in the first of these project paths that has one: the "out" of
    <path>/.claude/charter/atlas.json, kept inside the project, with an index.html. Read only."""
    for raw in paths:
        try:
            root = Path(raw).resolve()
            if not root.is_dir():
                continue
            config = json.loads((root / '.claude' / 'charter' / 'atlas.json').read_text())
            out = config.get('out') if isinstance(config, dict) else None
            if not isinstance(out, str) or not out or out.startswith('/') or '..' in Path(out).parts:
                continue
            folder = (root / out).resolve()
            if folder.is_relative_to(root) and (folder / 'index.html').is_file():
                return folder
        except (OSError, ValueError, RuntimeError):
            continue
    return None


def atlas_tickets(paths: list[str]) -> dict:
    """{'tickets/<name>.json': its text} of a project's atlas, up to ATLAS_TICKETS_MAX characters in all."""
    out, size = {}, 0
    folder = local_atlas(paths)
    if folder is None:
        return out
    for f in sorted((folder / 'tickets').glob('*.json')):
        found = atlas_file(paths, f'tickets/{f.name}')
        if found is None:
            continue
        text = found[0].decode('utf-8', 'replace')
        size += len(text)
        if size > ATLAS_TICKETS_MAX:
            break
        out[f'tickets/{f.name}'] = text
    return out


def _atlas_search(paths: list[str]) -> list[dict] | None:
    """The entries of the built atlas's search list (one file, or the shards it names); None when there is no atlas
    or the list cannot be read."""
    found = atlas_file(paths, 'tickets/search.json')
    if found is None:
        return None
    try:
        entries = json.loads(found[0])
        if isinstance(entries, dict):
            shards = [atlas_file(paths, f'tickets/{name}') for name in entries['shards']]
            entries = [entry for shard in shards for entry in json.loads(shard[0])]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    return entries if isinstance(entries, list) and all(isinstance(e, dict) for e in entries) else None


def _anchor(entry: dict) -> str | None:
    """Where the atlas's page opens at this ticket (index.html#<anchor>), None when the entry does not say."""
    anchor = entry.get('a')
    return anchor if isinstance(anchor, str) and anchor else None


def atlas_flagged(paths: list[str]) -> list[dict] | None:
    """[{'key', 'title', 'anchor'}] of the tickets the built atlas shows in progress, from its search list; None when
    there is no atlas or the list cannot be read. `anchor` is None when an entry has none."""
    entries = _atlas_search(paths)
    if entries is None:
        return None
    try:
        return [{'key': str(e['k']), 'title': str(e['t']), 'anchor': _anchor(e)}
                for e in entries if e.get('s') == 'prog']
    except (KeyError, RecursionError):
        return None


def atlas_anchors(paths: list[str]) -> dict[str, str]:
    """{ticket key without its '#': anchor} of every ticket, in any state, of the built atlas's search list; empty
    when there is no atlas or the list cannot be read."""
    return {str(e['k']).lstrip('#'): _anchor(e) for e in _atlas_search(paths) or []
            if isinstance(e.get('k'), (str, int)) and _anchor(e)}


def atlas_file(paths: list[str], rel: str = '') -> tuple[bytes, str] | None:
    """One file of that atlas folder (index.html by default) and its type; None for anything outside the folder
    or of another kind than the atlas's own."""
    folder = local_atlas(paths)
    rel = rel or 'index.html'
    if folder is None or rel.startswith('/') or '..' in rel.split('/') or '\\' in rel or '\0' in rel:
        return None
    try:
        file = (folder / rel).resolve()
        kind = file.suffix.lower()
        if kind not in ATLAS_EXTENSIONS or not file.is_relative_to(folder) or not file.is_file():
            return None
        return file.read_bytes(), FILE_TYPES[kind]
    except (OSError, ValueError):
        return None


def projects(hub: Path | None, only: set[str] | None = None) -> list[dict]:
    """Every project of the registry (<hub>/projects/<key>/<plugin>.json), most recently used first, with each
    installed plugin's summary there. `only`: the plugins to show."""
    if hub is None:
        return []
    shown = (_names() | {'orchestra'}) if only is None else only
    own = pkey.real_hub(hub)
    out = []
    for folder in sorted((hub / 'projects').glob('*')):
        entries, name, paths, last = [], None, [], ''
        for file in sorted(folder.glob('*.json')):
            try:
                d = json.loads(file.read_text())
                project = d['project']
                plugin = str(d['plugin'])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if plugin not in shown or not isinstance(project, dict):
                continue
            name = name or project.get('name')
            paths += [p for p in project.get('paths') or [] if isinstance(p, str) and p not in paths]
            last = max(last, str(d.get('last_used') or ''))
            summary = [{'label': str(s.get('label', '')), 'value': str(s.get('value', ''))}
                       for s in d.get('summary') or [] if isinstance(s, dict)]
            route = str(d.get('route') or '')
            url = str(d.get('url') or '')
            entries.append({'plugin': plugin, 'summary': summary, 'route': route if ROUTE.match(route) else '',
                            'url': url if url.startswith('https://claude.ai/') else '',
                            'last_used': str(d.get('last_used') or '')})
        # demo repositories and test runs, recorded before registering refused them
        for entry in entries:
            entry['local'] = entry['plugin'] == 'charter' and local_atlas(paths) is not None
        if entries and not (own and paths and all(map(pkey.throwaway, paths))):
            out.append({'key': folder.name, 'name': name or folder.name, 'paths': paths, 'last_used': last,
                        'hidden': (folder / HIDDEN).is_file(), 'plugins': entries})
    return sorted(out, key=lambda p: p['last_used'], reverse=True)


HIDDEN = 'hidden'


def hide(hub: Path | None, key: str, hidden: bool) -> None:
    """Hide a project from the picker and the lists, or show it again. Nothing is deleted: a marker file in its
    registry folder says it."""
    folder = None if hub is None else hub / 'projects' / key
    if folder is None or not ROUTE.match(key) or not folder.is_dir():
        raise HubError('no such project')
    if hidden:
        (folder / HIDDEN).touch(mode=0o600)
    else:
        (folder / HIDDEN).unlink(missing_ok=True)


class Keys:
    """The project key of a record: the one it carries; else its folder's, if the folder is still there; else that
    of the known project it sits inside; else none ('unknown'). Folders are looked at once."""

    def __init__(self, hub: Path | None):
        listed = projects(hub, only={'orchestra'})
        self.known = [(path, p['key']) for p in listed for path in p['paths']]
        self.names = {p['key']: p['name'] for p in listed}
        self.seen: dict[str, str] = {}

    def __call__(self, path, recorded=None) -> str:
        if recorded:
            return recorded
        path = str(path or '')
        if not path:
            return ''
        if path not in self.seen:
            key = ''
            if Path(path).is_dir():
                key = pkey.identify(path).get('key') or ''
            if not key:
                inside = [(p, k) for p, k in self.known if path == p or path.startswith(p.rstrip('/') + '/')]
                key = max(inside, key=lambda pk: len(pk[0]))[1] if inside else ''
            self.seen[path] = key
        return self.seen[path]

    def name(self, key: str, path=None) -> str:
        """The project's name for a row: the registry's; else the repository's own, never a worktree's folder."""
        if key not in self.names and path and Path(str(path)).is_dir():
            found = pkey.identify(path)
            self.names[found.get('key')] = found.get('name')
        return self.names.get(key) or ''

