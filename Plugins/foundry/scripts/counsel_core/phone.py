"""Counsel Review on your phone: the app's pages, read only, on the local network, behind a code.

A second listener, on a fixed port, serves the same page to a phone on the same Wi-Fi. The phone types the
address and a 6-digit code shown on the Mac once, then keeps a cookie. It can only read: every request that
changes anything (a review, a post, a verdict, a setting, a token, an install) is refused by the server, and
the Git tokens are never served. Plain HTTP. Standard library only.
"""
import json
import os
import secrets
import socket
import subprocess
import threading
import time

from . import paths

FILE = 'phone.json'
COOKIE = 'counsel_review_phone'
COOKIE_AGE = 30 * 24 * 3600
TRIES = 5
LOCKED_S = 300
PORT = '8378'  # Orchestra's phone port is 8377

# The only requests a phone may make: reads of what the app shows. Anything else, every POST included, is
# refused. Left out on purpose: tokens (/api/tokens), the file system (/api/folders, /api/repo, /api/repos), forge look-ups
# made with your tokens (/api/pr, /api/auto/people), GETs that change things (/api/store/missing,
# /api/store/update), and the mod's and server's own channels (/mod/*, /srv/*).
READS = frozenset({
    '/api/ping', '/api/state', '/api/overview', '/api/search', '/api/reviews', '/api/review',
    '/api/review/markdown', '/api/review/preview', '/api/starter', '/api/routines', '/api/routine',
    '/api/skill', '/api/settings', '/api/inbox', '/api/auto', '/api/store', '/api/store/item', '/api/create/kinds', '/api/projects',
    '/api/builds', '/api/build', '/api/library',
})
REFUSED = 'Read only on your phone: do this on your Mac.'
# Never from a phone, even when it may change things: the Git tokens, the app's own channels with the mod
# and between servers, and the Phone settings (so a phone can't widen or keep its own access).
NEVER = frozenset({'/api/tokens', '/api/bye', '/api/build/start'})  # a build writes code: the Mac only
NEVER_UNDER = ('/mod/', '/srv/', '/api/phone/')
PHONE_KEYS = frozenset({'phone_access', 'phone_port', 'phone_writes'})
SECRET = 'Not from your phone: builds are started, and Git tokens and the Phone settings changed, on your Mac.'


def writes() -> bool:
    """Whether a phone may change things (Settings → Phone → What the phone can do), from the data folder's
    settings.toml only. A broken file means look only."""
    from . import settings
    try:
        return settings.load()['phone_writes'] == 'on'
    except (OSError, ValueError):
        return False


def allowed(method: str, path: str, may_write: bool) -> str | None:
    """None when a phone may make this request; otherwise what to tell it."""
    if path in NEVER or path.startswith(NEVER_UNDER):
        return SECRET
    if may_write:
        return None
    return None if method == 'GET' and path in READS else REFUSED


def wanted() -> tuple[bool, int]:
    """(on, port), from settings.toml in the data folder: never from a repository, which must not be able to
    open your network. A broken settings file keeps it off."""
    from . import settings
    try:
        s = settings.load()
    except (OSError, ValueError):
        return False, 0
    return s['phone_access'] == 'on', int(s['phone_port'])


def secret() -> dict:
    """The code and the cookie's value, made once and kept in the data folder, readable by you only."""
    f = paths.data_dir() / FILE
    try:
        found = json.loads(f.read_text())
        if isinstance(found, dict) and found.get('code') and found.get('cookie'):
            return found
    except (OSError, ValueError):
        pass
    made = {'code': f'{secrets.randbelow(10 ** 6):06d}', 'cookie': secrets.token_urlsafe(32)}
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(made, out)
    os.chmod(tmp, 0o600)
    os.replace(tmp, f)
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


def card() -> dict | None:
    """For Settings on the Mac: the phone's addresses and the code, while phone access is on."""
    on, port = wanted()
    if not on:
        return None
    return {'urls': [f'http://{n}:{port}' for n in names()], 'code': secret()['code'], 'up': listening(port), 'writes': writes()}


def info(desktop: str | None) -> str:
    """What /foundry:info says: where to open the app on this computer and on a phone."""
    lines = ['Counsel Review app', '']
    lines.append(f'This computer: {desktop}' if desktop else 'This computer: run /foundry:info open, or counsel-review open in a terminal')
    on, port = wanted()
    if not on:
        lines.append('Phone: off. Turn on "Open on your phone" in Settings (/foundry:create settings).')
    else:
        lines += [f'Phone (same Wi-Fi): http://{n}:{port}' for n in names()]
        lines.append(f"Code: {secret()['code']}")
        lines.append('It can look and change things (not Git tokens or the Phone settings).' if writes() else
                     'Look only: reviews, findings, reports, routines, policies and settings.')
        if not listening(port):
            lines.append("The phone address is not up yet: it opens while the app's server runs. Open the app, "
                         'or run counsel-review start, then try again.')
    return '\n'.join(lines)


LINK_S = 600  # a QR code's sign-in link works once, for ten minutes
JOIN = '/join'


class Links:
    """One-time sign-in links for the QR code on the Mac's Settings, kept in memory only: the Mac's server and
    the phone's listener run in one process. A restart forgets them all."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.keys, self.lock = clock, {}, threading.Lock()

    def make(self) -> str:
        with self.lock:
            now = self.clock()
            self.keys = {k: t for k, t in self.keys.items() if t > now}
            while len(self.keys) >= 5:  # only the newest few stay usable
                del self.keys[min(self.keys, key=self.keys.get)]
            key = secrets.token_urlsafe(18)
            self.keys[key] = now + LINK_S
            return key

    def use(self, key: str) -> bool:
        """True once for a key made here in the last ten minutes; then never again."""
        with self.lock:
            until = self.keys.pop(key, None) if isinstance(key, str) else None
            return until is not None and self.clock() < until


LINKS = Links()


def qr_link(desktop_ok: bool = True) -> dict:
    """A fresh one-time sign-in link for the phone, and its QR code, while phone access is on. The address
    is the Mac's on the network (phones without .local names reach it too), else its .local name."""
    from . import qr
    on, port = wanted()
    if not on:
        raise ValueError('Phone access is off: turn on "Open on your phone" first.')
    hosts = names()
    if not hosts:
        raise ValueError('This Mac has no address on a network: join a Wi-Fi network, then try again.')
    host = next((h for h in hosts if h[:1].isdigit()), hosts[0])
    url = f'http://{host}:{port}{JOIN}?k={LINKS.make()}'
    return {'url': url, 'rows': qr.encode(url), 'seconds': LINK_S}


class Attempts:
    """Wrong codes, counted for everyone together: five, then nothing is accepted for five minutes."""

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
            if self.wrong >= TRIES:
                self.wrong, self.until = 0, self.clock() + LOCKED_S
            return 'wrong'


SIGN_IN = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Foundry</title>
<style>
  :root { color-scheme: dark; }
  body { font: 16px/1.5 -apple-system, system-ui, sans-serif; background: #16181d; color: #e6e8ec; max-width: 320px; margin: 15vh auto; padding: 0 20px; text-align: center; }
  p { color: #9aa1ad; }
  input, button { font: inherit; font-size: 22px; width: 100%; box-sizing: border-box; padding: 10px; margin-top: 12px; border-radius: 999px; border: 1px solid #3a3f49; background: #23262d; color: inherit; text-align: center; }
  button { background: #4c8dff; border-color: #4c8dff; color: #fff; font-weight: 600; }
</style></head><body>
<h1>Foundry</h1>
<p>__MESSAGE__</p>
<form method="post" action="/signin">
  <input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" aria-label="Code" autofocus>
  <button>Open</button>
</form>
</body></html>"""
