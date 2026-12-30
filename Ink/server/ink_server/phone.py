"""The phone's sign-in plumbing: the code and cookie, the Mac's names, wrong-code counting, the listener."""
from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import http


def secret(path: Path) -> dict:
    """The code and the cookie value, made once and kept in `path`, readable by you only (written atomically)."""
    try:
        found = json.loads(path.read_text())
        if isinstance(found, dict) and found.get('code') and found.get('cookie'):
            return found
    except (OSError, ValueError):
        pass
    made = {'code': f'{secrets.randbelow(10 ** 6):06d}', 'cookie': secrets.token_urlsafe(32)}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(made, out)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return made


def names() -> list:
    """What the Mac is called on the local network: its .local name, then its address."""
    out = []
    try:
        name = subprocess.run(['scutil', '--get', 'LocalHostName'], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        name = ''
    name = name or socket.gethostname().split('.')[0]
    if name:
        out.append(f'{name}.local'.lower())
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1', 9))  # sends nothing; picks the interface that would
            out.append(s.getsockname()[0])
        except OSError:
            pass
    return out


def listening(port: int) -> bool:
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=1):
            return True
    except (OSError, OverflowError):
        return False


class Attempts:
    """Wrong codes, counted for everyone together: five, then nothing is accepted for five minutes."""

    TRIES = 5
    LOCKED_S = 300

    def __init__(self, clock=time.monotonic):
        self.clock, self.wrong, self.until, self.lock = clock, 0, 0.0, threading.Lock()

    def check(self, given: str, code: str) -> str:
        """'ok', 'wrong' or 'locked'."""
        with self.lock:
            if self.clock() < self.until:
                return 'locked'
            if secrets.compare_digest(given.encode(), code.encode()):
                self.wrong = 0
                return 'ok'
            self.wrong += 1
            if self.wrong >= self.TRIES:
                self.wrong, self.until = 0, self.clock() + self.LOCKED_S
            return 'wrong'


SOCKET_TIMEOUT_S = 60  # how long one read, or the sending of one answer, may wait on a phone's connection


def _timed(server) -> None:
    """Every connection `server` accepts gets the timeout. It bounds waiting on the socket, not a request's work."""
    accept = getattr(server, 'get_request', None)
    if accept is None:
        return

    def get_request():
        connection, address = accept()
        connection.settimeout(SOCKET_TIMEOUT_S)
        return connection, address

    server.get_request = get_request


class Listener:
    """The phone's listener, held while the setting says so. `server` is None while it is closed."""

    def __init__(self):
        self.server = None

    def update(self, on: bool, port: int, make_server) -> bool:
        """Closes the listener when the setting is off or names another port, and opens it (`make_server(port)`
        returns the server, not yet serving) when it is on and none is open. Another session may hold the
        port: then nothing opens and the caller tries again later. Returns `on`."""
        if self.server is not None and (not on or self.server.server_address[1] != port):
            self.close()
        if on and self.server is None:
            try:
                found = make_server(port)
            except (OSError, OverflowError):
                return on
            _timed(found)
            http.serve_background(found)
            self.server = found
        return on

    def close(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
