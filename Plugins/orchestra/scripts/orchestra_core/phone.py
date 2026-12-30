"""The app on your phone: the sign-in for requests that come over the local network.

A second listener, on a fixed port, serves the same pages read only, except for Stop everything while the
app.phone_stop setting is on. A phone types the address, then a 6-digit code shown on the Mac once, and keeps a
cookie. Standard library only. No model calls.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from ink_server import phone as shared

from . import settings as cfg

FILE = "phone.json"
TRIES = shared.Attempts.TRIES
LOCKED_S = shared.Attempts.LOCKED_S


def wanted(data_dir: Path) -> tuple[bool, int]:
    """(on, port). Read from the all-projects settings only: a repository must not open your network."""
    try:
        values = cfg.load(data_dir, None)["values"]
    except cfg.SettingsError:
        return False, 0
    return values["app.phone_access"], values["app.phone_port"]


def stop_wanted(data_dir: Path) -> bool:
    """Whether the phone's page has its one button, Stop everything. All-projects settings only, like `wanted`."""
    try:
        return cfg.load(data_dir, None)["values"]["app.phone_stop"] is True
    except (cfg.SettingsError, OSError):
        return False


def secret(data_dir: Path) -> dict:
    """The code and the cookie value, made once and kept, readable by you only."""
    return shared.secret(data_dir / FILE)


def page_key(data_dir: Path) -> str:
    """The second half of the phone's sign-in, made once and kept like the code. The page is handed it when it signs
    in and keeps it where only this address's own page can read it; a request needs it and the cookie both, since a
    cookie is sent to every port of this computer."""
    file = data_dir / "phone-page.key"
    try:
        found = file.read_text().strip()
        if len(found) >= 32:
            return found
    except OSError:
        pass
    made = secrets.token_urlsafe(32)
    file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as out:
        out.write(made)
    return made


def names() -> list[str]:
    """What the Mac is called on the local network: its .local name, then its address."""
    return shared.names()


def listening(port: int) -> bool:
    return shared.listening(port)


def info(data_dir: Path, desktop: str | None) -> str:
    """What /orchestra:info says: where to open the app on this computer and on a phone."""
    lines = ["Orchestra app", ""]
    lines.append(f"This computer: {desktop}" if desktop else "This computer: run /orchestra:info open (the app's mod did not answer)")
    if desktop:
        lines.append("  The first time in a browser, open it with /orchestra:info open.")
    on, port = wanted(data_dir)
    if not on:
        lines.append("Phone: off. Turn on 'Open on your phone' in /orchestra:create settings.")
    else:
        lines += [f"Phone (same Wi-Fi): http://{name}:{port}" for name in names()]
        lines.append(f"Code: {secret(data_dir)['code']}")
        if not listening(port):
            lines.append("The phone address is not up yet: give it a few seconds, then try again.")
    return "\n".join(lines)


Attempts = shared.Attempts
Listener = shared.Listener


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
