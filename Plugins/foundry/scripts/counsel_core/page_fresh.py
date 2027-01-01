"""Whether the app's server is out of date, asked at each load of its page.

The server reads the built page once, at start, but serves app/dist/assets/ from disk. An install or a new build
changes the asset names, so the page held in memory would name files that are gone. Standard library only.
"""
from __future__ import annotations

import base64
import hashlib
import re
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from . import app_update

AGAIN = 'FOUNDRY_APP_AGAIN'  # the port a restarting server hands to the process it becomes
SPENT = 'FOUNDRY_APP_SPENT'  # and the one-time links already used, so they stay used; never the token
ASSET = re.compile(r"""\./assets/([^"'\s<>?#]+)""")
# A script reloads it: a <meta> refresh does not reload an address that has a #view, as the app's does. The page's
# own policy lets that one script run, by its hash, and loads nothing.
RELOAD = 'setTimeout(function () { location.reload() }, 2000)'
HOLDING = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Foundry</title></head>'
           f'<body><p>Starting the new version…</p><script>{RELOAD}</script></body></html>').encode()
HOLDING_POLICY = ("default-src 'none'; script-src 'sha256-"
                  + base64.b64encode(hashlib.sha256(RELOAD.encode()).digest()).decode()
                  + "'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")


def _script() -> Path:
    """app_update.server_script(), and this copy's when the installed list is not what it expects."""
    try:
        return app_update.server_script()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return app_update.ROOT / 'scripts' / 'page_server.py'


def _read(page: Path) -> str | None:
    try:
        return page.read_text()
    except (OSError, ValueError):
        return None


def _has_assets(page: Path, text: str) -> bool:
    """Whether every ./assets/<name> the page text names is beside the page."""
    return all((page.parent / 'assets' / name).is_file() for name in ASSET.findall(text))


class Fresh:
    """What a server held at start: the page's path and text, and the plugin's version."""

    def __init__(self, page: Path, text: str, version: str | None):
        self.page, self.text, self.version = Path(page).resolve(), text, version

    def look(self) -> tuple[str, Path]:
        """('current' | 'restart' | 'wait', the page_server.py that should run)."""
        root = app_update.ROOT
        here = root / 'scripts' / 'page_server.py'
        script = _script()
        now, text = app_update.version(), _read(self.page)
        served = _has_assets(self.page, self.text)
        changed = (script != here or bool(now and self.version and now != self.version)
                   or (text != self.text if text is not None else not served))
        if not changed:
            return 'current', script
        page = self.page
        if page == root / 'app' / 'dist' / 'index.html':  # the copy's own page, not one given with --page
            page = script.parent.parent / 'app' / 'dist' / 'index.html'
        new = _read(page)
        if new is not None and _has_assets(page, new):
            return 'restart', script
        return ('current' if served else 'wait'), script


def handed_links(value: str | None) -> set:
    """The used links a restarting server handed over (SPENT's value)."""
    return {text for text in (value or '').split(',') if text}


def links_to_hand(used: set) -> str:
    """SPENT's value: the used links that have not run out, as the server keeps them (expiry.random)."""
    now = time.time()
    return ','.join(text for text in list(used)
                    if text.partition('.')[0].isdigit() and int(text.partition('.')[0]) >= now)


def same_port(value: str | None, lasting: int, handler) -> ThreadingHTTPServer | None:
    """A server on the port this process had before it restarted, when that was not the lasting one. None otherwise,
    or when the port cannot be had: the usual bind is then the one to use."""
    if not (value and value.isascii() and value.isdigit()) or int(value) == lasting:
        return None
    try:
        return ThreadingHTTPServer(('127.0.0.1', int(value)), handler)
    except (OSError, OverflowError):
        return None
