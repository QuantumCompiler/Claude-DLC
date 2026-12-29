# A copy of Plugins/orchestra/scripts/orchestra_core/address.py (a plugin cannot import Orchestra's code).
# Only the constants DEFAULT_PORT and HOME differ.
"""The app's short, lasting address, http://127.0.0.1:<port>/orchestra (Foundry's pattern, its page_server.py).

The port and key are kept in app.json in the plugin data folder, readable by you only. A browser gets the key once,
through a link with a signed pass that works once and for a short time; the page keeps it, and no address carries it.
A new server takes the lasting port from another only after that one proves it holds the same key, and the key is
never sent to one that cannot. Standard library only.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import secrets
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

FILE = 'app.json'
DEFAULT_PORT = 47832
HOME = '/compass'
TOKEN_VERSION = 1    # raised when every copy of the key is to stop working
LINK_SECONDS = 600   # a link that opens the page works once, and only this long
# A server no page has asked for anything in this long is not being looked at: a new server may take its port.
GONE_SECONDS = 30


def _port_ok(port) -> bool:
    return isinstance(port, int) and not isinstance(port, bool) and 1024 <= port <= 65535


def app_address(data_dir: Path, port: int | None = None) -> dict:
    """The app's lasting address, {port, token}: read from app.json, or made once and saved there. A damaged file is
    made again, keeping a valid port. port: a port to use from now on."""
    if port is not None and not _port_ok(port):
        raise ValueError('the port must be 1024 to 65535')
    file = Path(data_dir) / FILE
    old = None
    try:
        old = json.loads(file.read_text(encoding='utf-8'))
        ok = (isinstance(old, dict) and old.get('v') == TOKEN_VERSION and isinstance(old.get('token'), str)
              and len(old['token']) >= 24 and _port_ok(old.get('port')))
    except (OSError, ValueError):
        ok = False
    if ok:
        made = old
    else:
        was = old.get('port') if isinstance(old, dict) else None
        made = {'port': was if _port_ok(was) else DEFAULT_PORT, 'token': secrets.token_urlsafe(24), 'v': TOKEN_VERSION}
    if port is not None:
        made['port'] = port
    if not ok or port is not None:
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(f'.tmp{os.getpid()}')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(made, out, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, file)
    return made


def proof(token: str, role: str, nonce: str, port: int, path: str = '') -> str:
    """That a side holds the key, without saying it: bound to the other side's one-time nonce, the port the server
    listens on (so another server's answer cannot be passed off) and, from a caller, what it asks."""
    text = '\n'.join((role, nonce, str(port), path))
    return hmac.new(token.encode(), text.encode(), hashlib.sha256).hexdigest()


def link_url(port: int, token: str) -> str:
    """An address that opens the page once, within LINK_SECONDS. It carries a signed pass, never the key."""
    text = f'{int(time.time()) + LINK_SECONDS}.{secrets.token_urlsafe(9)}'
    return f'http://127.0.0.1:{port}/?k={text}.{proof(token, "link", text, port)}'


def link_ok(given: str, port: int, token: str, used: set) -> bool:
    """Whether a link's pass is this server's, unexpired and unused; it is then used."""
    text, _, sig = given.rpartition('.')
    until = text.partition('.')[0]
    if not (until.isascii() and until.isdigit() and int(until) >= time.time() and text not in used
            and hmac.compare_digest(sig.encode(), proof(token, 'link', text, port).encode())):
        return False
    used.add(text)
    return True


def ask(port: int, token: str, path: str, method: str = 'GET') -> dict | None:
    """One call to the server already at this port, if it proves it holds our key; None otherwise, and the key is
    never sent."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(url, headers, method='GET'):
        req = urllib.request.Request(f'http://127.0.0.1:{port}{url}', method=method, headers=headers,
                                     data=b'{}' if method == 'POST' else None)
        with opener.open(req, timeout=3) as r:
            return json.loads(r.read(65536))
    nonce = secrets.token_hex(16)
    try:
        hello = call(f'/srv/hello?n={nonce}', {})
        if not hmac.compare_digest(str(hello['proof']).encode(), proof(token, 'server', nonce, port).encode()):
            return None
        theirs = str(hello['nonce'])
        return call(path, {'X-Nonce': theirs, 'X-Proof': proof(token, 'client', theirs, port, path),
                           'Content-Type': 'application/json'}, method)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return None


def bind(port: int, token: str, owner: str, handler, wait: float = 5.0, gone: float = GONE_SECONDS):
    """(server, fixed): a server on the lasting port when it can be had, else on a free one. The one holding it gives
    it up when it is the same session's, or when no page has asked it for anything for `gone` seconds."""
    def at(p):
        try:
            return ThreadingHTTPServer(('127.0.0.1', p), handler)
        except OSError:
            return None
    server = at(port)
    if server is not None:
        return server, True
    who = ask(port, token, '/srv/whoami')
    try:
        ours = who is not None and bool(owner and who.get('owner') == owner or who.get('page_idle', 0) > gone)
    except (AttributeError, TypeError):
        ours = False
    if ours:
        ask(port, token, '/srv/handover', 'POST')
        end = time.monotonic() + wait
        while time.monotonic() < end:
            server = at(port)
            if server is not None:
                return server, True
            time.sleep(0.1)
    return at(0), False
