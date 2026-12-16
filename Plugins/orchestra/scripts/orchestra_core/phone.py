"""The app on your phone: the sign-in for requests that come over the local network.

A second listener, on a fixed port, serves the same pages read only. A phone types the address, then a
6-digit code shown on the Mac once, and keeps a cookie. Standard library only. No model calls.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import settings as cfg

FILE = "phone.json"
TRIES = 5
LOCKED_S = 300


def wanted(data_dir: Path) -> tuple[bool, int]:
    """(on, port). Read from the all-projects settings only: a repository must not open your network."""
    try:
        values = cfg.load(data_dir, None)["values"]
    except cfg.SettingsError:
        return False, 0
    return values["app.phone_access"], values["app.phone_port"]


def secret(data_dir: Path) -> dict:
    """The code and the cookie value, made once and kept, readable by you only."""
    path = data_dir / FILE
    try:
        found = json.loads(path.read_text())
        if found.get("code") and found.get("cookie"):
            return found
    except (OSError, ValueError):
        pass
    made = {"code": f"{secrets.randbelow(10**6):06d}", "cookie": secrets.token_urlsafe(32)}
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(made, fh)
    return made


def names() -> list[str]:
    """What the Mac is called on the local network: its .local name, then its address."""
    out = []
    try:
        name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        name = ""
    name = name or socket.gethostname().split(".")[0]
    if name:
        out.append(f"{name}.local".lower())
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing; picks the interface that would
            out.append(s.getsockname()[0])
        except OSError:
            pass
    return out


def listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except (OSError, OverflowError):
        return False


def info(data_dir: Path, desktop: str | None) -> str:
    """What /orchestra:info says: where to open the app on this computer and on a phone."""
    lines = ["Orchestra app", ""]
    lines.append(f"This computer: {desktop}" if desktop else "This computer: run /orchestra:info open (the app's mod did not answer)")
    on, port = wanted(data_dir)
    if not on:
        lines.append("Phone: off. Turn on 'Open on your phone' in /orchestra:create settings.")
    else:
        lines += [f"Phone (same Wi-Fi): http://{name}:{port}" for name in names()]
        lines.append(f"Code: {secret(data_dir)['code']}")
        if not listening(port):
            lines.append("The phone address is not up yet: give it a few seconds, then try again.")
    return "\n".join(lines)


class Attempts:
    """Wrong codes, counted for everyone together: five, then nothing is accepted for five minutes."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.wrong, self.until, self.lock = clock, 0, 0.0, threading.Lock()

    def check(self, given: str, code: str) -> str:
        """'ok', 'wrong' or 'locked'."""
        with self.lock:
            if self.clock() < self.until:
                return "locked"
            if secrets.compare_digest(given.encode(), code.encode()):
                self.wrong = 0
                return "ok"
            self.wrong += 1
            if self.wrong >= TRIES:
                self.wrong, self.until = 0, self.clock() + LOCKED_S
            return "wrong"


SIGN_IN = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Orchestra</title>
<style>
  :root { color-scheme: light dark; }
  body { font: 16px/1.5 -apple-system, sans-serif; max-width: 320px; margin: 15vh auto; padding: 0 20px; text-align: center; }
  input, button { font: inherit; font-size: 22px; width: 100%; box-sizing: border-box; padding: 10px; margin-top: 12px; border-radius: 999px; border: 1px solid #888; text-align: center; }
</style></head><body>
<h1>Orchestra</h1>
<p>__MESSAGE__</p>
<form method="post" action="/signin">
  <input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" aria-label="Code" autofocus>
  <button>Open</button>
</form>
</body></html>"""
