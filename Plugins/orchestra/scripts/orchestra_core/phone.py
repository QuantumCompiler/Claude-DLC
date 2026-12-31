"""The app on your phone: the sign-in for requests that come over the local network.

A second listener, on a fixed port, serves the same pages read only, except for Stop everything while the
app.phone_stop setting is on. A phone types the address, then a 6-digit code shown on the Mac once, and keeps a
cookie, good for 30 days. Sign out all phones (the Mac's Settings page) ends every sign-in at once. Standard library
only. No model calls.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

from ink_server import phone as shared

from . import settings as cfg
from . import tailnet

# What the phone's pages give Add to Home Screen; the picture is home_icon's.
ICON_PATHS = ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png")
HOME_HEAD = ('<link rel="apple-touch-icon" href="/apple-touch-icon.png">'
             '<meta name="apple-mobile-web-app-title" content="Orchestra">')
ANYWHERE_HOW = "install Tailscale on this Mac and the iPhone, signed in to the same account"

FILE = "phone.json"
KEY_FILE = "phone-page.key"
SIGNINS_FILE = "phone-signins.json"
SIGNED_IN_S = 30 * 24 * 3600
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
    """The sign-in code and the cookie secret, made once and kept, readable by you only."""
    return shared.secret(data_dir / FILE)


def _write(path: Path, text: str) -> Path:
    """`text` in a new file beside `path`, readable by you only; the caller puts it in place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(text)
    return tmp


def _read_signins(path: Path) -> dict | None:
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    good = (isinstance(found, dict) and isinstance(found.get("key"), str) and len(found["key"]) >= 32
            and type(found.get("earlier_until")) is int)
    return found if good else None


def signins(data_dir: Path) -> dict:
    """{key, earlier_until}: what signs a sign-in's cookie, and until when a sign-in made by an earlier version is
    still taken. Made when first needed; after that only `sign_out_all` replaces it. The key is never sent."""
    path = data_dir / SIGNINS_FILE
    found = _read_signins(path)
    if found:
        return found
    until = int(time.time()) + SIGNED_IN_S if (data_dir / FILE).exists() else 0
    made = {"key": secrets.token_urlsafe(32), "earlier_until": until}
    tmp = _write(path, json.dumps(made))
    try:
        os.link(tmp, path)  # the first one made stands
    except FileExistsError:
        if _read_signins(path) is None:
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return _read_signins(path) or made


def _mark(key: str, made: str) -> str:
    return hmac.new(key.encode(), made.encode(), hashlib.sha256).hexdigest()


def sign_in_cookie(data_dir: Path) -> str:
    """The cookie of a new sign-in: when it was made, signed."""
    made = str(int(time.time()))
    return f"{made}.{_mark(signins(data_dir)['key'], made)}"


def signed_in(data_dir: Path, given: str | None) -> bool:
    """Whether a cookie is a sign-in that still counts: made under SIGNED_IN_S ago, or one of an earlier version's
    until `earlier_until`."""
    if not given:
        return False
    kept = signins(data_dir)
    now = time.time()
    made, dot, mark = given.partition(".")
    if not dot:
        return now < kept["earlier_until"] and secrets.compare_digest(given.encode(),
                                                                      secret(data_dir)["cookie"].encode())
    if not secrets.compare_digest(mark.encode(), _mark(kept["key"], made).encode()):
        return False
    return now - int(made) < SIGNED_IN_S


def sign_out_all(data_dir: Path) -> None:
    """Replaces the code, the cookie secret, the page key and what signs cookies: every sign-in made before stops
    counting. No setting changes."""
    old = secret(data_dir)["code"]
    code = old
    while code == old:
        code = f"{secrets.randbelow(10 ** 6):06d}"
    for name, text in ((SIGNINS_FILE, json.dumps({"key": secrets.token_urlsafe(32), "earlier_until": 0})),
                       (FILE, json.dumps({"code": code, "cookie": secrets.token_urlsafe(32)})),
                       (KEY_FILE, secrets.token_urlsafe(32))):
        os.replace(_write(data_dir / name, text), data_dir / name)


def page_key(data_dir: Path) -> str:
    """The second half of the phone's sign-in, made once and kept like the code. The page is handed it when it signs
    in and keeps it where only this address's own page can read it; a request needs it and the cookie both, since a
    cookie is sent to every port of this computer."""
    file = data_dir / KEY_FILE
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


def anywhere(data_dir: Path) -> list[str]:
    """This Mac's own Tailscale names and address now; none while phone access is off."""
    return tailnet.current()["hosts"] if wanted(data_dir)[0] else []


def anywhere_url(data_dir: Path, port: int) -> str:
    """The address that works away from home, "" when there is none."""
    address = tailnet.current()["address"] if wanted(data_dir)[0] else ""
    return f"http://{address}:{port}" if address else ""


def listening(port: int) -> bool:
    return shared.listening(port)


def addresses(data_dir: Path) -> dict:
    """{home, away}: the addresses `info` shows for a phone, never the code; "" for each there is none of. `home` is
    the Mac's .local name, else its number on the local network. Both are "" while phone access is off."""
    on, port = wanted(data_dir)
    if not on:
        return {"home": "", "away": ""}
    found = names()
    host = next((n for n in found if n.endswith(".local")), found[0] if found else "")
    return {"home": f"http://{host.lower()}:{port}" if host else "", "away": anywhere_url(data_dir, port)}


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
        away = anywhere_url(data_dir, port)
        lines.append(f"Phone (anywhere, Tailscale): {away}" if away else f"Phone (anywhere): {ANYWHERE_HOW}.")
        lines.append(f"Code: {secret(data_dir)['code']}")
        if not listening(port):
            lines.append("The phone address is not up yet: give it a few seconds, then try again.")
    return "\n".join(lines)


Attempts = shared.Attempts
Listener = shared.Listener


SIGN_IN = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Orchestra</title>
<link rel="apple-touch-icon" href="/apple-touch-icon.png"><meta name="apple-mobile-web-app-title" content="Orchestra">
<style>
  :root { color-scheme: light dark; }
  html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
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
