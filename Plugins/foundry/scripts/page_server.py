#!/usr/bin/env python3
"""Foundry's local web app: Home, Reviews (running and archived, each review in full), Routines & Skills,
Create and Settings.

One server for the session, started by the mod. It serves app/dist/index.html (the React app, built from app/)
on 127.0.0.1, with its files from app/dist/assets/ at /assets/<name>. It serves them always at the same
address: the port and token kept in app.json in the data folder (made once, readable by you only), so a
bookmark or an open tab keeps working across sessions. When a server of an earlier session (or a reload of
this one) still holds the port, the new one asks it to step aside; when another live session's server holds
it, the new one takes a free port and says so ("fixed": false). It:
  - answers the read-only views itself through counsel_core (every saved review, across repositories;
    the routines and review skills; the settings), so they work without the mod;
  - serves the QA runs in the data folder and their screenshots, read only (counsel_core.qa_runs);
  - keeps your verdict, note and "added" on each finding of a review (counsel_core.triage);
  - deletes a saved review when the page asks (the page confirms first; a running one is refused);
  - saves the settings through counsel_core.settings, which checks every value and writes all or nothing;
  - starts a review on Orchestra's job-pack engine (counsel_core.engine);
  - relays between the page and the mod for what needs Claude Code: the creator's chat (the mod runs the
    model), sending a review (the mod runs the send skill), and which view the page shows (the mod
    sends the page to a view when a command names one). The mod posts its state (POST /mod/state), the
    page long-polls it (GET /api/state); the page queues events (POST /api/event), the mod long-polls
    them (GET /mod/events).

It prints one JSON line, {"port", "token", "url", "home", "fixed"}, once it listens. url is the token link: it
gives the page its token, which the page keeps; home, http://127.0.0.1:<port>/foundry, then works by
itself in that browser. The address before it, /counsel-review, leads there. It answers only requests that carry
the token and name 127.0.0.1 or localhost as their host, and it exits by itself once the mod has not
asked for anything for IDLE_SECONDS (its session ended or reloaded). Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sys
import threading
import time
from collections import deque
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from counsel_core import phone as phone_mod  # noqa: E402  (counsel_core puts vendor/ink-server on sys.path)
from counsel_core import page_fresh  # noqa: E402
from counsel_core import paths  # noqa: E402
from counsel_core import phone_port  # noqa: E402
from ink_server import http as ink_http  # noqa: E402

IDLE_SECONDS = 120
DEFAULT_PORT = 47823
# A server whose mod hasn't asked for anything in this long, and isn't waiting on it now, belongs to a
# session that ended: a new server may take its port.
GONE_SECONDS = 30
HUB_IDLE_SECONDS = 600  # a server the hub started stops after this long without a request
HOME = '/foundry'
OLD_HOME = '/counsel-review'  # bookmarks and links from before: they lead to HOME
COOKIE = 'counsel_review'
COOKIE_AGE = 400 * 24 * 3600  # the longest browsers keep one
ASSET_TYPES = ink_http.ASSET_TYPES
# The new page loads its own script and styles from /assets/ and runs no inline script.
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
LINK_SECONDS = 600  # a link that opens the page works once, and only this long
WAIT_SECONDS = 25
MAX_BODY = 1 << 20
CHAT_EVENTS = {'say', 'pick', 'save', 'saved', 'talk', 'close', 'new_chat'}
REVIEW_FIELDS = ('mode', 'target', 'routine', 'base', 'repo')


class Relay:
    def __init__(self):
        self.cond = threading.Condition()
        self.state: dict = {}
        self.version = 0
        self.events: list = []
        self.mod_seen = time.monotonic()
        self.mod_heard = False  # a mod has asked for events at least once
        self.mod_waiting = 0  # the mod's long polls open now
        self.page_seen: float | None = None

    def set_state(self, state: dict) -> int:
        with self.cond:
            self.state = state
            self.version += 1
            self.cond.notify_all()
            return self.version

    def wait_state(self, since: int, wait: float) -> dict:
        end = time.monotonic() + wait
        with self.cond:
            # since above ours: the page was talking to an earlier server at this address; answer now
            while since >= 0 and self.version == since and (left := end - time.monotonic()) > 0:
                self.cond.wait(left)
            return {'version': self.version, 'state': self.state}

    def add_event(self, event: dict) -> None:
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()

    def take_events(self, wait: float) -> list:
        end = time.monotonic() + wait
        with self.cond:
            while not self.events and (left := end - time.monotonic()) > 0:
                self.cond.wait(left)
            out, self.events = self.events, []
            return out


def valid_event(body) -> bool:
    if not isinstance(body, dict):
        return False
    kind = body.get('kind')
    if kind in CHAT_EVENTS:
        att = body.get('attach', [])
        return isinstance(att, list) and len(att) <= 20 and all(isinstance(x, str) and x.startswith('/') for x in att)
    if kind == 'start_review':
        ctx = body.get('context', [])
        skills = body.get('skills', [])
        prev = body.get('from', '')
        from counsel_core import archive
        if not (isinstance(skills, list) and len(skills) <= 40 and all(isinstance(x, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*', x) for x in skills)):
            return False
        if not (prev == '' or (isinstance(prev, str) and archive.RUN_ID.match(prev))):
            return False
        if body.get('others', '') not in ('', 'read', 'judge') or not isinstance(body.get('carry', False), bool):
            return False
        return (all(isinstance(body.get(k, ''), str) for k in REVIEW_FIELDS)
                and all(isinstance(body.get(k, False), bool) for k in ('save', 'clone', 'diff', 'keep_clone'))
                and isinstance(ctx, list) and len(ctx) <= 20 and all(isinstance(x, str) and x for x in ctx))
    if kind == 'send_review':
        from counsel_core import archive
        return (isinstance(body.get('id'), str) and bool(archive.RUN_ID.match(body['id']))
                and body.get('what', 'post') in ('post', 'report'))
    return False


START_WAIT = 25  # seconds the page's Start review waits to hear that the run is prepared, or why not


def start_build(body: dict, cwd: str | None, hub: bool, relay) -> dict:
    """The New implementation form. An implementation runs in a Claude Code session, so the command is handed to the one behind this
    server (its mod hears it); with none listening, the person gets the command to run."""
    from counsel_core import builds
    command = builds.command(body, cwd)
    listening = not hub and (relay.mod_waiting > 0 or (relay.mod_heard and time.monotonic() - relay.mod_seen < 60))
    if listening:
        relay.add_event({'kind': 'start_build', 'args': command.removeprefix('/foundry:run ')})
    return {'ok': True, 'sent': bool(listening), 'command': command}


def start_review(body: dict, cwd: str | None, owner: str, relay) -> dict:
    """The page's Start review, on Orchestra's engine. A server a Claude Code session started (owner is its
    transcript) runs it as that session's, signed in as it is; one started from a terminal signs in by itself."""
    from counsel_core import auto, engine, settings
    mode = 'peer' if body.get('mode') == 'peer' else 'self'
    text = lambda k: body.get(k, '').strip()  # noqa: E731
    want = engine.want(mode, repo=text('repo') or cwd or str(Path.home()), context=body.get('context'),
                       target=text('target') if mode == 'peer' else None, routine=text('routine') or 'default',
                       base=text('base') if mode == 'self' else None, clone=body.get('clone'),
                       keep_clone=body.get('clone') and body.get('keep_clone'), diff_only=body.get('diff'),
                       skills=body.get('skills'), previous=body.get('from'), carry=body.get('carry'),
                       others=body.get('others'))
    if body.get('save'):
        settings.save_defaults(mode, text('routine') or 'default')
    session = Path(owner).stem if owner.endswith('.jsonl') else None
    env = None if session else auto.clean_env()
    run, out = engine.begin(want, session=session, env=env, wait_s=START_WAIT)
    if out['status'] in ('fail', 'stopped', 'empty'):
        raise ValueError(out.get('error') or 'the review did not start')
    # elsewhere: not this session's folder, so the mod follows the newest review anywhere
    relay.add_event({'kind': 'review_started', 'elsewhere': bool(text('repo') or body.get('clone') or body.get('diff'))})
    if out['status'] == 'running':
        threading.Thread(target=watch_review, args=(run, relay), daemon=True).start()
    return {'ok': True, 'run_id': engine.review_id(out)}


def watch_review(run: str, relay) -> None:
    """Says why a review started here failed: nothing else would."""
    from counsel_core import engine
    try:
        out = engine.wait(run)
        while out['status'] == 'running':
            out = engine.wait(run, 30)
    except ValueError as e:
        out = {'status': 'fail', 'error': str(e)}
    if out['status'] == 'fail':
        relay.add_event({'kind': 'review_failed', 'why': out.get('error') or 'the review failed'})


def inbox_view(v: dict | None = None) -> dict:
    """Review requests waiting for you, with whether checking is on and how often."""
    from counsel_core import inbox, settings
    try:
        s = settings.load()
    except ValueError:
        s = settings.DEFAULTS
    v = dict(v or inbox.view())
    v.pop('new', None)
    from counsel_core import auto
    try:
        plan = auto.plan(v['items'], inbox._read()['me'])
        if any(a['why_not'] is None for a in plan.values()):
            signin = auto.signed_in()
            if not signin['ok']:
                plan = {k: a | {'why_not': a['why_not'] or signin['why']} for k, a in plan.items()}
    except Exception:  # a broken policy file never hides the list
        plan = {}
    v['items'] = [it | {'auto': plan.get(it['key'])} for it in v['items']]
    return v | {'on': s['inbox'] == 'on', 'every': int(s['inbox_every'])}


def check_inbox(relay) -> dict:
    """Asks the forges now; tells the mod about requests new since the last check, for a toast and its
    status line."""
    from counsel_core import inbox
    v = inbox.check()
    relay.add_event({'kind': 'inbox', 'count': len(v['items']), 'new': v['new']})
    return inbox_view(v)


def auto_state() -> dict:
    """The Automatic reviews part of Settings: every policy, the day's limit and count, the run going on
    now, the log, and the routines a policy can use."""
    from counsel_core import auto, routines
    return {'policies': auto.all_policies(), 'daily_limit': auto.daily_limit(), 'started_today': auto.started_today(),
            'running': auto.running(), 'log': auto.read_log(100), 'routines': routines.names(),
            'claude': auto.signed_in() if any(p['on'] for p in auto.all_policies()) else None,
            'defaults': auto.DEFAULTS, 'signature_default': _signature_default()}


def _signature_default() -> str:
    from counsel_core import settings
    try:
        return settings.load()['signature'].strip()
    except ValueError:
        return settings.DEFAULTS['signature']


def save_auto(body) -> dict:
    from counsel_core import auto
    if not isinstance(body, dict):
        raise ValueError('expected {"do": "save", "policy": {...}} or {"do": "delete", "name": ...}')
    if body.get('do') == 'save':
        old = body.get('old_name')
        if old is not None and not isinstance(old, str):
            raise ValueError('old_name must be text')
        auto.save(body.get('policy'), old_name=old or None)
    elif body.get('do') == 'delete':
        auto.delete(body.get('name'))
    elif body.get('do') in ('switch-on', 'switch-off', 'delete-many'):
        names = body.get('names')
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            raise ValueError('expected {"do": "%s", "names": ["<policy>", ...]}' % body.get('do'))
        if body['do'] == 'delete-many':
            auto.delete_many(names)
        else:
            auto.switch_many(names, body['do'] == 'switch-on')
    else:
        raise ValueError('do must be save, delete, switch-on, switch-off or delete-many')
    return auto_state()


def watch_auto(relay, every_seconds: float = 20.0) -> None:
    """While the server runs: starts the next request a policy will review (one at a time), and tells the
    mod when an automatic review is ready, posted or failed, for a toast."""
    from counsel_core import auto, inbox
    seen = time.time()
    while True:
        try:
            for e in reversed(auto.read_log(50)):
                if e.get('at', 0) > seen and e.get('event') in ('ready', 'posted', 'failed'):
                    relay.add_event({'kind': 'auto', 'entry': e})
                    seen = e['at']
            v = inbox.view()
            if v['items']:
                auto.consider(v['items'], inbox._read()['me'])
        except Exception as e:
            print(f'auto: {e}', file=sys.stderr, flush=True)
        time.sleep(every_seconds)


def watch_inbox(relay, every_seconds: float = 30.0) -> None:
    """While the server runs: checks for review requests when Settings has it on and it's due."""
    from counsel_core import inbox, settings
    while True:
        try:
            s = settings.load()
            if s['inbox'] == 'on' and inbox.due(int(s['inbox_every'])):
                check_inbox(relay)
        except Exception as e:  # a bad settings file or a forge hiccup: try again next round
            print(f'inbox: {e}', file=sys.stderr, flush=True)
        time.sleep(every_seconds)


def set_triage(body) -> dict:
    """Your verdict, note and whether a finding is added, for one finding of a review."""
    from counsel_core import archive, triage
    if not isinstance(body, dict):
        raise ValueError('expected {"id", "finding", and any of "verdict", "note", "added"}')
    d = archive._check_id(body.get('id'))
    kw = {k: body[k] for k in ('verdict', 'note', 'attach', 'added', 'anchor', 'include_fix', 'custom', 'write', 'length', 'human', 'sign', 'signature', 'auto') if k in body}
    data = triage.save(d, body.get('finding'), **kw)
    return {'triage': data['findings'], 'review': data['review'], 'summary': triage.summary(d)}


def set_review(body) -> dict:
    """Your overall review of the PR/MR: comment, approve or request changes, and its comment."""
    from counsel_core import archive, triage
    if not isinstance(body, dict):
        raise ValueError('expected {"id", and any of "decision", "comment"}')
    d = archive._check_id(body.get('id'))
    data = triage.save_review(d, **{k: body[k] for k in ('decision', 'comment', 'stage') if k in body})
    return {'review': data['review'], 'summary': triage.summary(d)}


# The read-only views, through counsel_core. Each returns JSON-ready data or raises ValueError.

def overview(cwd: str | None) -> dict:
    from counsel_core import routines, runs, settings
    s = settings.load()
    return {
        'state': runs.state_for(cwd) if cwd else None,
        'defaults': {'mode': s['mode'], 'routine': s['routine']},
        'routines': routines.names(),
    }


def routines_and_skills() -> dict:
    from counsel_core import catalog, routines, settings
    out = []
    for n in routines.names():
        r = routines.load(n)
        out.append({'name': n, 'title': r.get('title', n), 'skills': r['skills'], 'hunter': r['hunter'], 'min_level': r['min_level'],
                    'source': routines.source(n)})
    skills = [{'name': k['name'], 'applies': k['applies'], 'local': k['local'], 'source': k['source']} for k in catalog.skills().values()]
    return {'routines': out, 'skills': skills, 'default_routine': settings.load()['routine']}


def starter() -> dict:
    """Whether reviews can run yet: the plugin ships no skills or routines, so a new install (or a routine whose
    skills were removed) needs some from the Store. {needed, why, routine, missing}."""
    from counsel_core import catalog, routines, settings
    name = settings.load()['routine']
    try:
        r = routines.load(name)
    except ValueError:
        none = not routines.names()
        return {'needed': True, 'routine': name, 'missing': [],
                'why': 'Nothing is installed yet: Foundry gets its review skills and routines from the Store.' if none
                       else f'The default routine, {name}, isn’t installed.'}
    if r['skills'] != 'all':
        have = catalog.skills()
        missing = [s for s in r['skills'] if s not in have]
        if missing:
            return {'needed': True, 'routine': r['name'], 'missing': missing,
                    'why': f"The default routine, {r['name']}, names review skills that aren’t installed: {', '.join(missing)}."}
    elif not catalog.pool(r):
        return {'needed': True, 'routine': r['name'], 'missing': [], 'why': 'No review skill is installed.'}
    return {'needed': False, 'routine': r['name'], 'missing': [], 'why': ''}


def one_routine(name: str) -> dict:
    from counsel_core import catalog, routines
    r = routines.load(name)
    r['pool'] = [s['name'] for s in catalog.pool(r)]
    r['source'] = routines.source(name)
    from pathlib import Path
    r['attach_items'] = [{'path': p, 'kind': 'folder' if Path(p).expanduser().is_dir() else 'file',
                          'exists': Path(p).expanduser().exists()} for p in r.get('attach') or []]
    return r


def file_about(kind: str, text: str) -> dict:
    """What the Store shows of a file before its text: a skill's title and what it applies to; a routine's
    title, skills, who picks, minimum level and notes."""
    import re
    import tomllib
    if kind == 'skill':
        from counsel_core import catalog
        m = re.search(r'^# (.+)$', text, re.M)
        return {'title': m.group(1).strip() if m else '', 'applies': catalog.frontmatter(text).get('applies', '')}
    try:
        r = tomllib.loads(text)
    except ValueError:
        return {}
    return {'title': r.get('name', ''), 'skills': r.get('skills', []), 'hunter': r.get('hunter', True),
            'min_level': r.get('min-level', 'low'), 'notes': r.get('notes', '')}


def _with_about(plan: list) -> list:
    return [p | {'about': file_about(p['kind'], p['text'])} for p in plan]


def store_item(kind: str, name: str) -> dict:
    """One store item for the Store view: its whole text, and either what installing it would write (every
    file's text) or, when installed, what removing it would do."""
    from counsel_core import store
    out = store.show(kind, name)
    out['about'] = file_about(kind, out['text'])
    if out['item']['installed']:
        out['removal'] = store.removal(kind, name)
    else:
        try:
            pre = store.install(kind, name, commit=out['commit'])
            out['plan'], out['kept'] = _with_about(pre['plan']), pre['kept']
        except ValueError as e:
            out['refused'] = str(e)
    return out


def _store_target(body, need_name=True):
    """(kind, name) from a Store request, or None when it isn't one."""
    from counsel_core import store, validate
    if not isinstance(body, dict) or body.get('kind') not in store.KINDS:
        return None
    if not (isinstance(body.get('name'), str) and validate.NAME.match(body['name'])):
        return None
    return body['kind'], body['name']


def _commit(v) -> bool:
    return v is None or (isinstance(v, str) and re.fullmatch(r'[0-9a-f]{40}|folder-[0-9a-f]{40}', v) is not None)


def one_skill(name: str) -> dict:
    from counsel_core import create
    return create.show_skill(name)


TOKEN_VERSION = 2  # raised when every copy of the token is to stop working


def app_address(port: int | None = None) -> dict:
    """The app's lasting address, {port, token}: read from app.json in the data folder, or made once and saved
    there (readable by you only). port: a port to use from now on."""
    import os
    from counsel_core import paths
    f = paths.data_dir() / 'app.json'
    old = None
    try:
        d = old = json.loads(f.read_text())
        ok = isinstance(d, dict) and d.get('v') == TOKEN_VERSION and isinstance(d.get('token'), str) and len(d['token']) >= 24 \
            and isinstance(d.get('port'), int) and 1024 <= d['port'] <= 65535
    except (OSError, ValueError):
        ok = False
    if not ok:
        was = old.get('port') if isinstance(old, dict) else None
        d = {'port': was if isinstance(was, int) and 1024 <= was <= 65535 else DEFAULT_PORT,
             'token': secrets.token_urlsafe(24), 'v': TOKEN_VERSION}
    if port is not None:
        if not 1024 <= port <= 65535:
            raise ValueError('the port must be 1024 to 65535')
        d['port'] = port
    if not ok or port is not None:
        tmp = f.with_suffix(f'.tmp{os.getpid()}')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as out:
            json.dump(d, out, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, f)
    return d


def _proof(token: str, role: str, nonce: str, port: int, path: str = '') -> str:
    """That a side holds the token, without saying it: bound to the other side's one-time nonce, the port the
    server listens on (so another server's answer cannot be passed off) and, from a caller, what it asks."""
    text = '\n'.join((role, nonce, str(port), path))
    return hmac.new(token.encode(), text.encode(), hashlib.sha256).hexdigest()


def link_url(port: int, token: str) -> str:
    """An address that opens the page once, within LINK_SECONDS. It carries a signed pass, never the token."""
    text = f'{int(time.time()) + LINK_SECONDS}.{secrets.token_urlsafe(9)}'
    return f'http://127.0.0.1:{port}/?k={text}.{_proof(token, "link", text, port)}'


def _link_ok(given: str, port: int, token: str, used: set) -> bool:
    text, _, sig = given.rpartition('.')
    until = text.partition('.')[0]
    if not (until.isdigit() and int(until) >= time.time() and text not in used
            and hmac.compare_digest(sig.encode(), _proof(token, 'link', text, port).encode())):
        return False
    used.add(text)
    return True


def _ask(port: int, token: str, path: str, method: str = 'GET') -> dict | None:
    """One call to the server already at this port, if it proves it holds our token; None otherwise, and the
    token is never sent. An older server cannot prove it, so it keeps the address and we take a free one."""
    import urllib.request
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(url, headers, method='GET'):
        req = urllib.request.Request(f'http://127.0.0.1:{port}{url}', method=method, headers=headers,
                                     data=b'{}' if method == 'POST' else None)
        with opener.open(req, timeout=3) as r:
            return json.loads(r.read(65536))
    nonce = secrets.token_hex(16)
    try:
        hello = call(f'/srv/hello?n={nonce}', {})
        if not hmac.compare_digest(str(hello['proof']).encode(), _proof(token, 'server', nonce, port).encode()):
            return None
        theirs = str(hello['nonce'])
        return call(path, {'X-Nonce': theirs, 'X-Proof': _proof(token, 'client', theirs, port, path),
                           'Content-Type': 'application/json'}, method)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, http.client.HTTPException):
        return None


def bind(port: int, token: str, owner: str, handler, wait: float = 5.0, gone: float = GONE_SECONDS):
    """(server, fixed): a server on the lasting port when it can be had, else on a free one."""
    def at(p):
        try:
            return ThreadingHTTPServer(('127.0.0.1', p), handler)
        except OSError:
            return None
    srv = at(port)
    if srv is not None:
        return srv, True
    who = _ask(port, token, '/srv/whoami')
    if who is not None and (who.get('owner') == owner and owner or
                            (not who.get('mod_waiting') and who.get('mod_idle', 0) > gone)):
        _ask(port, token, '/srv/handover', 'POST')
        end = time.monotonic() + wait
        while time.monotonic() < end:
            srv = at(port)
            if srv is not None:
                return srv, True
            time.sleep(0.1)
    return at(0), False


def own_look() -> bytes | None:
    """<data>/ui/custom.css, when the person has changed the look; no other file of ui/ is served."""
    from counsel_core import kinds
    try:
        f = kinds.look_file()
        return f.read_bytes() if f.is_file() else None
    except OSError:
        return None


def with_look(page: str) -> bytes:
    """The page, linking the person's own look after its own styles when there is one."""
    return ink_http.with_custom_css(page, own_look() is not None, '/custom.css').encode()


def register_in_hub(port: int, token: str) -> Path | None:
    """Says where this server is, for the Orchestra hub: <hub>/foundry.json, readable by you only. The
    newest server wins. None when there is no hub folder."""
    from counsel_core import paths, project_key
    folder = project_key.hub_root(paths.data_dir())
    if folder is None:
        return None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / 'foundry.json'
        tmp = folder / f'foundry.json.{os.getpid()}'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as out:
            json.dump({'port': port, 'token': token, 'pid': os.getpid()}, out)
        os.replace(tmp, f)
        return f
    except OSError:
        return None


def leave_hub(record: Path) -> None:
    """Removes this server's entry, unless a newer server has written its own."""
    try:
        if json.loads(record.read_text()).get('pid') == os.getpid():
            record.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def make_handler(relay: Relay, token: str, page: str, port_box: list, cwd: str | None, owner: str = '', stop=None,
                 restart=None, phone_hosts: list | None = None, attempts=None,
                 assets: Path | None = None, preview: bool = False, hub: bool = False, seen: list | None = None,
                 keeper: list | None = None, fresh=None, renew=None, used_links: set | None = None):
    """`fresh` (page_fresh.Fresh) is asked at each load of the page; `renew(script)` restarts an out-of-date server.
    `keeper` holds the server's phone_port.Keeper once there is one. With phone_hosts, the handler is the phone's (the listener on the local network): it answers only to
    those names, signs in with the code shown on the Mac, never takes or gives the token, and only reads
    (phone.READS); everything else is refused here, whatever the page shows."""
    from counsel_core import app_update, phone
    remote = phone_hosts is not None
    # Changes with every new version of the page: an open page reloads into it.
    build = hashlib.sha256(page.encode()).hexdigest()[:12]
    version = app_update.version()
    nonces = deque(maxlen=64)  # given out by /srv/hello, each good for one call
    used_links = set() if used_links is None else used_links  # the caller's, to hand on at a restart

    class Handler(ink_http.Handler):
        page_policy = PAGE_POLICY
        _send = ink_http.Handler.send
        _json = ink_http.Handler.json

        def _host_ok(self) -> bool:
            if remote:
                return self.host() in [f'{n}:{port_box[0]}' for n in phone_hosts]
            return self.local_host(port_box[0])

        def _has_cookie(self, name: str, want: str) -> bool:
            given = self.cookie(name)
            return given is not None and secrets.compare_digest(given.encode(), want.encode())

        def _phone_ok(self) -> bool:
            """The phone's cookie, set when it typed the right code."""
            return self._has_cookie(phone.COOKIE, phone.secret()['cookie'])

        def _sign_in_page(self, message: str, code: int = 200) -> None:
            self._send(code, phone.SIGN_IN.replace('__MESSAGE__', message).encode(), 'text/html; charset=utf-8',
                       "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")

        def _sign_in(self) -> None:
            n = int(self.headers.get('Content-Length') or 0)
            if not 0 < n <= 200:
                return self._sign_in_page('Type the code shown on your Mac.', 400)
            given = (parse_qs(self.rfile.read(n).decode('ascii', 'replace')).get('code') or [''])[0].strip()
            s = phone.secret()
            answer = attempts.check(given, s['code'])
            if answer == 'locked':
                return self._sign_in_page('Too many wrong codes. Wait five minutes.', 429)
            if answer == 'wrong':
                return self._sign_in_page('That code isn’t right. Type the code shown on your Mac.', 403)
            self._signed_in()

        def _held(self) -> bool:
            """For a load of the page by someone let in: True when the server is out of date and a holding page (no
            key in it) was sent instead. The restart, when the new copy is ready, comes after the whole answer."""
            if fresh is None or renew is None:
                return False
            state, script = fresh.look()
            if state == 'current':
                return False
            self._send(200, page_fresh.HOLDING, 'text/html; charset=utf-8', page_fresh.HOLDING_POLICY)
            if state == 'restart':
                self.wfile.flush()
                renew(script)
            return True

        def _signed_in(self) -> None:
            if self._held():
                return
            s = phone.secret()
            # The cookie alone opens nothing: the page's key is handed over here, once, and kept by the page.
            self.set_cookie = f"{phone.COOKIE}={s['cookie']}; Path=/; Max-Age={phone.COOKIE_AGE}; HttpOnly; SameSite=Strict"
            self._phone_page(phone.page_key(), '1')

        def end_headers(self) -> None:
            if getattr(self, 'set_cookie', None):
                self.send_header('Set-Cookie', self.set_cookie)
                self.set_cookie = None
            super().end_headers()

        def _phone_page(self, key: str, keep: str) -> None:
            self._send(200, with_look(page.replace('__TOKEN__', key).replace('__KEEP__', keep).replace('__BUILD__', build)
                                      .replace('__PHONE__', '2' if phone.writes() else '1')),
                       'text/html; charset=utf-8', PAGE_POLICY)

        def _phone_home(self) -> bool:
            """The phone's page, at /foundry:info open, behind the code. True when this request was for it."""
            u = urlparse(self.path)
            if u.path == phone.JOIN:  # a QR code from the Mac: signs in once, without the code
                if not self._host_ok():
                    self._json(403, {'error': 'forbidden'})
                elif phone.LINKS.good((parse_qs(u.query).get('k') or [''])[0]) and self._held():
                    pass  # the link is not spent on the holding page
                elif not phone.LINKS.use((parse_qs(u.query).get('k') or [''])[0]):
                    self._sign_in_page('That QR code has been used or has run out. Show a new one in Settings on '
                                       'your Mac, or type the code shown there.', 403)
                else:
                    self._signed_in()
                return True
            if u.path == OLD_HOME:
                return self._moved(u.query)
            if u.path not in ('/', HOME, '/signin'):
                return False
            if not self._host_ok():
                self._json(403, {'error': 'forbidden'})
            elif u.path == '/signin' or not self._phone_ok():
                self._sign_in_page('Type the code shown on your Mac.')
            elif u.path == '/':
                self.redirect(302, HOME)
            elif not self._held():
                self._phone_page('', '')
            return True

        def _asset(self) -> bool:
            """A file of the new page, at /assets/<name>: one plain file name, of a known type. They hold no data,
            so no token; the Host check and, on the phone's listener, the phone's cookie still apply."""
            u = urlparse(self.path)
            if not (u.path.startswith('/assets/') or u.path == '/custom.css'):
                return False
            if not self._host_ok() or (remote and not self._phone_ok()):
                self._json(403, {'error': 'forbidden'})
                return True
            if u.path == '/custom.css':  # the person's own look (Create, Look of the app); it holds no data
                css = own_look()
                if css is None:
                    self._json(404, {'error': 'not found'})
                else:
                    self._send(200, css, ASSET_TYPES['.css'])
                return True
            found = ink_http.asset(assets, unquote(u.path[len('/assets/'):]))
            if found is None:
                self._json(404, {'error': 'not found'})
            else:
                self._send(200, found[0], found[1])
            return True

        def _allowed(self) -> bool:
            """An API call: the right host and the token in X-Token (the page sends it on every call). On the
            phone's listener: the right host and the phone's cookie, and only a read."""
            if not self._host_ok():
                return False
            if remote:
                return self._phone_ok() and hmac.compare_digest(self.token_given().encode(), phone.page_key().encode())
            ok = secrets.compare_digest(self.token_given(), token) or self._proven()
            if ok and seen is not None:
                seen[0] = time.monotonic()
            return ok

        def _hello(self) -> bool:
            """/srv/hello: proves to a newer server that this one holds the same token, and gives it a one-time
            nonce to prove the same back. True when the request was that."""
            u = urlparse(self.path)
            if remote or u.path != '/srv/hello':
                return False
            if not self._host_ok():
                self._json(403, {'error': 'forbidden'})
                return True
            theirs, mine = (parse_qs(u.query).get('n') or [''])[0][:64], secrets.token_hex(16)
            nonces.append(mine)
            self._json(200, {'proof': _proof(token, 'server', theirs, port_box[0]), 'nonce': mine})
            return True

        def _proven(self) -> bool:
            """A /srv call carrying a proof for a nonce given out here, which is then spent."""
            nonce, proof = self.headers.get('X-Nonce') or '', self.headers.get('X-Proof') or ''
            path = urlparse(self.path).path
            if not (path.startswith('/srv/') and nonce in nonces):
                return False
            nonces.remove(nonce)
            return hmac.compare_digest(proof.encode(), _proof(token, 'client', nonce, port_box[0], path).encode())

        def _moved(self, query: str) -> bool:
            """Leads the old address to HOME. Nothing is read or spent here: the query goes along as it is, so a
            one-time pass still works, and the browser keeps the part after #. The Location is relative, so it stays
            under whatever prefix the request came through. Always True."""
            if not self._host_ok():
                self._json(403, {'error': 'forbidden'})
            else:
                self.redirect(302, HOME[1:] + (f'?{query}' if query else ''), no_store=True)
            return True

        def _home(self) -> bool:
            """The page itself, at /foundry. A link from link_url (/?k=…) gets the page with the token, which
            the page keeps in storage that only this address's own page can read: no cookie, which every port on
            127.0.0.1 would be sent. Without a link the page comes with no token and uses the one it kept. True when
            this request was for the page."""
            u = urlparse(self.path)
            if u.path == OLD_HOME:
                return self._moved(u.query)
            if u.path not in ('/', HOME):
                return False
            if not self._host_ok():
                self._json(403, {'error': 'forbidden'})
                return True
            if self._held():  # before the link is read: it is not spent, and works after the restart
                return True
            if self.cookie(COOKIE) is not None:  # the cookie an older version left: take it away, then ask again
                self.redirect(302, self.path, f'{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict', no_store=True)
                return True
            given = (parse_qs(u.query).get('k') or [''])[0]
            linked = bool(given) and _link_ok(given, port_box[0], token, used_links)
            if u.path == '/' and not linked:
                self.redirect(302, HOME)
                return True
            relay.page_seen = time.monotonic()
            self._send(200, with_look(page.replace('__TOKEN__', token if linked or preview else '')
                                      .replace('__KEEP__', '1' if linked else '').replace('__BUILD__', build)
                                      .replace('__PHONE__', '')),
                       'text/html; charset=utf-8', PAGE_POLICY)
            return True

        def _answer(self, fn, *args) -> None:
            try:
                return self._json(200, fn(*args))
            except Exception as exc:  # a missing routine, a broken settings file: the page says so
                return self._json(400, {'error': str(exc)})

        def _qa(self, path: str, q: dict) -> None:
            from counsel_core import qa_runs
            run_id = (q.get('id') or [''])[0]
            try:
                if path == '/api/qa/runs':
                    return self._json(200, qa_runs.listing())
                if path == '/api/qa/run':
                    return self._json(200, qa_runs.detail(run_id))
                return self._send(200, qa_runs.shot(run_id, (q.get('file') or [''])[0]), 'image/png')
            except qa_runs.QaRunError as exc:  # no such run, a damaged one, or a name that is refused
                return self._json(exc.status, {'error': str(exc)})
            except OSError as exc:
                return self._json(400, {'error': str(exc)})

        def _tester(self, path: str, q: dict) -> None:
            """The tester's runs, read only."""
            from counsel_core import qa_tester
            one = lambda k: (q.get(k) or [''])[0]
            if path == '/api/tester/projects':
                return self._answer(qa_tester.projects, cwd)
            if path == '/api/tester/state':
                return self._answer(qa_tester.state)
            if path == '/api/tester/runs':
                return self._answer(qa_tester.listing)
            if path == '/api/tester/run':
                return self._answer(qa_tester.detail, one('id'))
            try:
                return self._send(200, qa_tester.shot(one('id'), one('file')), 'image/jpeg')
            except (ValueError, OSError) as exc:
                return self._json(404, {'error': str(exc)})

        def _tester_change(self, path: str, body) -> None:
            from counsel_core import qa_tester
            if preview:  # it needs no token link, so it must not be able to build and run code or spend
                return self._json(403, {'error': 'a preview server can’t run the tester: use /foundry:info open'})
            if path == '/api/tester/stop':
                return self._answer(qa_tester.stop)
            if not isinstance(body, dict):
                return self._json(400, {'error': 'expected {"project": "<id>", "request": "<what to try>"}'})
            return self._answer(qa_tester.start, cwd, body.get('project'), body.get('request'), body.get('yes') or [],
                                body.get('account'))

        def _tests_shot(self, q: dict) -> None:
            from counsel_core import qa_tests
            one = lambda k: (q.get(k) or [''])[0]
            try:
                return self._send(200, qa_tests.shot(one('project'), one('ticket')), 'image/png')
            except Exception as exc:  # no such project or ticket, or no screenshot
                return self._json(404, {'error': str(exc)})

        def _tests_change(self, path: str, body) -> None:
            """The changes to saved tests: a project id and a ticket's name, never a path."""
            from counsel_core import qa_tests
            if not (isinstance(body, dict) and isinstance(body.get('project'), str)
                    and isinstance(body.get('ticket'), str)):
                return self._json(400, {'error': 'expected {"project": "<id>", "ticket": "<name>"}'})
            project, ticket = body['project'], body['ticket']
            if path == '/api/tests/run':
                if preview:  # it needs no token link, so it must not be able to build and run code
                    return self._json(403, {'error': 'a preview server can’t run tests: use /foundry:info open'})
                return self._answer(qa_tests.run, project, ticket, body.get('yes') or [])
            if path == '/api/tests/save':
                if preview:  # it writes into a project
                    return self._json(403, {'error': 'a preview server can’t save tests: use /foundry:info open'})
                return self._answer(qa_tests.save, project, ticket, body.get('yes') is True, body.get('seen'))
            if path == '/api/tests/use':
                return self._answer(qa_tests.use, project, ticket, body.get('copy'))
            if path == '/api/tests/remove':
                return self._answer(qa_tests.remove, project, ticket, body.get('yes') is True)
            return self._answer(qa_tests.back, project, ticket)

        def _body(self):
            n = int(self.headers.get('Content-Length') or 0)
            if n > MAX_BODY:
                raise ValueError('body too large')
            return json.loads(self.rfile.read(n) or b'null')

        def do_GET(self):
            with paths.project(cwd):  # the project's own .claude/foundry routines and skills are read
                return self._get()

        def _get(self):
            if self._phone_home() if remote else self._home():
                return
            if self._hello():
                return
            if not remote and urlparse(self.path).path == phone_port.ASK:  # which version: the phone's port
                if not (keeper and self._host_ok() and self._proven()):
                    return self._json(403, {'error': 'forbidden'})
                return self._json(200, {'version': keeper[0].version})
            if self._asset():
                return
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            u = urlparse(self.path)
            q = parse_qs(u.query)
            name = (q.get('name') or [''])[0]
            if remote:  # the phone: as Settings → Phone allows; it counts as no open page on the Mac
                why = phone.allowed('GET', u.path, phone.writes())
                if why:
                    return self._json(403, {'error': why})
            elif u.path.startswith('/mod/'):
                relay.mod_seen = time.monotonic()
            else:
                relay.page_seen = time.monotonic()
            if u.path == '/api/ping':  # build: the page this server serves; an open page on another reloads
                return self._json(200, {'ok': True, 'build': build, 'version': version, 'session': not hub})
            if u.path == '/api/bye':  # the page is closing: it is open no longer
                relay.page_seen = None
                return self._json(200, {'ok': True})
            if u.path == '/srv/whoami':  # a newer server at this address asks whose this one is
                return self._json(200, {'owner': owner, 'mod_idle': time.monotonic() - relay.mod_seen,
                                        'mod_waiting': relay.mod_waiting, 'pid': os.getpid(), 'port': port_box[0]})
            if u.path == '/api/state':
                since = int((q.get('since') or ['0'])[0] or 0)
                return self._json(200, relay.wait_state(since, WAIT_SECONDS))
            if u.path == '/api/overview':
                return self._answer(overview, cwd)
            if u.path == '/api/search':
                from counsel_core import search
                return self._answer(search.search, (q.get('q') or [''])[0], (q.get('scope') or ['all'])[0],
                                    (q.get('project') or [''])[0], cwd)
            if u.path in ('/api/implementations', '/api/builds'):  # the second: the old name
                from counsel_core import builds
                return self._answer(builds.runs, cwd, (q.get('project') or [''])[0])
            if u.path in ('/api/implementation', '/api/build'):
                from counsel_core import builds
                return self._answer(builds.run, (q.get('session') or [''])[0], (q.get('run') or [''])[0])
            if u.path == '/api/library':
                from counsel_core import builds
                return self._answer(builds.library, cwd, (q.get('project') or [''])[0])
            if u.path in ('/api/qa/runs', '/api/qa/run', '/api/qa/shot'):  # QA runs, read only
                return self._qa(u.path, q)
            if u.path.startswith('/api/tester/'):
                if u.path in ('/api/tester/projects', '/api/tester/state', '/api/tester/runs', '/api/tester/run',
                              '/api/tester/shot'):
                    return self._tester(u.path, q)
            if u.path == '/api/tests':
                from counsel_core import qa_tests
                return self._answer(qa_tests.projects)
            if u.path == '/api/tests/shot':
                return self._tests_shot(q)
            if u.path == '/api/reviews':
                from counsel_core import archive
                return self._answer(archive.listing, cwd, (q.get('project') or [''])[0])
            if u.path == '/api/projects':
                from counsel_core import archive, builds
                return self._answer(lambda: builds.with_builds(archive.projects(cwd), cwd))
            if u.path == '/api/review/rerun':
                from counsel_core import archive
                return self._answer(archive.rerun_options, (q.get('id') or [''])[0])
            if u.path == '/api/review/markdown':
                from counsel_core import archive
                return self._answer(archive.read_export, (q.get('id') or [''])[0], (q.get('n') or [''])[0])
            if u.path == '/api/review/preview':
                from counsel_core import archive
                return self._answer(archive.preview, (q.get('id') or [''])[0])
            if u.path == '/api/review':
                from counsel_core import archive
                return self._answer(archive.detail, (q.get('id') or [''])[0], cwd)
            if u.path in ('/api/repos', '/api/repo', '/api/folders', '/api/pr'):
                from counsel_core import repos
                arg = (q.get('path') or q.get('link') or [''])[0]
                fn = {'/api/repos': lambda: repos.known(cwd), '/api/repo': lambda: repos.describe(arg),
                      '/api/folders': lambda: repos.folders(arg or None, files=(q.get('files') or [''])[0] == '1'), '/api/pr': lambda: repos.pr_link(arg, cwd)}[u.path]
                return self._answer(fn)
            if u.path == '/api/create/kinds':
                from counsel_core import kinds
                return self._answer(lambda: {'kinds': [{k: v for k, v in x.items() if k != 'guide'} for x in kinds.listing()]})
            if u.path == '/api/starter':
                return self._answer(starter)
            if u.path == '/api/routines':
                return self._answer(routines_and_skills)
            if u.path == '/api/routine':
                return self._answer(one_routine, name)
            if u.path == '/api/skill':
                return self._answer(one_skill, name)
            if u.path == '/api/link' and not remote:  # a fresh address that opens the page once
                return self._json(200, {'url': link_url(port_box[0], token)})
            if u.path == '/api/phone/qr' and not remote:  # a QR code that signs a phone in once
                return self._answer(phone.qr_link)
            if u.path == '/api/settings':
                from counsel_core import settings
                return self._answer(lambda: settings.describe() | {'phone': None if remote else phone.card(), 'remote': remote})
            if u.path == '/api/inbox':
                return self._answer(inbox_view)
            if u.path == '/api/auto':
                return self._answer(auto_state)
            if u.path == '/api/auto/people':
                from counsel_core import auto
                one = lambda k: (q.get(k) or [''])[0]
                return self._answer(auto.find_people, one('q'), one('by') or 'user', [h for h in one('hosts').split(',') if h])
            if u.path == '/api/tokens':
                from counsel_core import tokens
                return self._answer(tokens.status)
            if u.path == '/api/manage':
                from counsel_core import manage
                kind = (q.get('kind') or [''])[0]
                if kind not in ('skill', 'routine'):
                    return self._json(400, {'error': 'expected ?kind=skill|routine&name=<name>'})
                return self._answer(manage.where, kind, name)
            if u.path == '/api/store':
                from counsel_core import store
                return self._answer(store.listing)
            if u.path == '/api/store/missing':
                from counsel_core import store
                st = starter()
                if not st['missing']:
                    return self._json(200, st | {'plan': []})
                return self._answer(lambda: (lambda x: st | x | {'plan': _with_about(x['plan'])})(store.install_skills(st['missing'])))
            if u.path == '/api/store/item':
                t = _store_target({'kind': (q.get('kind') or [''])[0], 'name': (q.get('name') or [''])[0]})
                if t is None:
                    return self._json(400, {'error': 'expected ?kind=skill|routine&name=<name>'})
                return self._answer(store_item, *t)
            if u.path == '/api/store/update':
                from counsel_core import store
                target = (q.get('target') or [''])[0] or None
                return self._answer(store.update, target)
            if u.path == '/mod/events':
                relay.mod_heard = True
                wait = min(float((q.get('wait') or [str(WAIT_SECONDS)])[0]), WAIT_SECONDS)
                relay.mod_waiting += 1
                try:
                    events = relay.take_events(wait)
                finally:
                    relay.mod_waiting -= 1
                relay.mod_seen = time.monotonic()
                return self._json(200, {'events': events})
            if u.path == '/mod/page':
                seen = relay.page_seen
                return self._json(200, {'seen_ago': None if seen is None else time.monotonic() - seen})
            return self._json(404, {'error': 'not found'})

        def do_POST(self):
            with paths.project(cwd):
                return self._post()

        def _post(self):
            if remote and urlparse(self.path).path == '/signin' and self._host_ok():
                return self._sign_in()
            path = urlparse(self.path).path
            if not remote and path.startswith(phone_port.RELEASE):  # a newer server takes the phone's port only
                if not (keeper and self._host_ok() and self._proven()):
                    return self._json(403, {'error': 'forbidden'})
                self.rfile.read(min(max(int(self.headers.get('Content-Length') or 0), 0), MAX_BODY))
                return self._json(200, {'released': keeper[0].release(path[len(phone_port.RELEASE):])})
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            if remote:  # the phone: only when Settings → Phone lets it change things, and never the secrets
                why = phone.allowed('POST', path, phone.writes())
                if why:
                    return self._json(403, {'error': why})
            if path == '/srv/handover':  # a newer server takes this address: answer, then stop
                self._json(200, {'stopping': True})
                if stop is not None:
                    threading.Thread(target=stop, daemon=True).start()
                return
            if path.startswith('/mod/'):
                relay.mod_seen = time.monotonic()
            elif not remote:
                relay.page_seen = time.monotonic()
            try:
                body = self._body()
            except ValueError as exc:
                return self._json(400, {'error': str(exc)})
            if path in phone.TESTER_CHANGES:
                return self._tester_change(path, body)
            if path in phone.TESTS_CHANGES:
                return self._tests_change(path, body)
            if path == '/mod/state':
                if not isinstance(body, dict):
                    return self._json(400, {'error': 'state must be an object'})
                return self._json(200, {'version': relay.set_state(body)})
            if path == '/api/event':
                if not valid_event(body):
                    return self._json(400, {'error': 'unknown event'})
                if body['kind'] == 'start_review':
                    if preview:  # it needs no token link, so it must not be able to spend
                        return self._json(403, {'error': 'a preview server can’t start reviews: use /foundry:info open'})
                    return self._answer(start_review, body, cwd, owner, relay)
                if hub:  # the hub started this server: no Claude Code session is behind it
                    return self._json(409, {'error': 'this needs a Claude Code session: open Foundry with /foundry:info open'})
                relay.add_event(body)
                return self._json(200, {'ok': True})
            if path in ('/api/implementation/start', '/api/build/start'):
                if preview:  # it needs no token link, so it must not be able to spend
                    return self._json(403, {'error': 'a preview server can’t start implementations: use /foundry:info open'})
                if not isinstance(body, dict):
                    return self._json(400, {'error': 'say what to implement'})
                return self._answer(start_build, body, cwd, hub, relay)
            if path in ('/api/implementation/default', '/api/build/default'):
                from counsel_core import builds
                if not isinstance(body, dict):
                    return self._json(400, {'error': 'name a routine'})
                return self._answer(builds.set_default, body.get('name'), cwd, str(body.get('project') or ''))
            if path == '/api/triage':
                return self._answer(set_triage, body)
            if path == '/api/review/decision':
                return self._answer(set_review, body)
            if path in ('/api/review/export', '/api/review/save', '/api/review/generate', '/api/review/replies'):
                from counsel_core import archive
                if not isinstance(body, dict) or not isinstance(body.get('id'), str):
                    return self._json(400, {'error': 'expected {"id": "<review id>"}'})
                act = {'export': archive.export_md, 'save': archive.save_for_later, 'generate': archive.generate_report,
                       'replies': archive.fetch_replies}
                return self._answer(act[path.rsplit('/', 1)[1]], body['id'])
            if path in ('/api/app/refresh', '/api/app/update'):
                # Settings' Refresh and Check for updates. The server restarts in its own process (same
                # address, same token, same Claude Code session), and open pages reload into what it serves.
                from counsel_core import app_update
                if restart is None:
                    return self._json(400, {'error': 'this server can’t restart itself'})
                if path.endswith('/refresh'):
                    self._json(200, {'restarting': True, 'version': app_update.version()})
                    restart(app_update.ROOT / 'scripts' / 'page_server.py')
                    return
                try:
                    out = app_update.update()
                except ValueError as exc:
                    return self._json(400, {'error': str(exc)})
                script = app_update.server_script()
                out['restarting'] = bool(out['updated']) or script != app_update.ROOT / 'scripts' / 'page_server.py'
                self._json(200, out)
                if out['restarting']:
                    restart(script)
                return
            if path == '/api/review/delete-many':
                from counsel_core import archive
                ids = body.get('ids') if isinstance(body, dict) else None
                if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
                    return self._json(400, {'error': 'expected {"ids": ["<review id>", ...]}'})
                return self._answer(archive.delete_many, ids)
            if path in ('/api/review/delete', '/api/review/delete-clone'):
                from counsel_core import archive
                if not isinstance(body, dict) or not isinstance(body.get('id'), str):
                    return self._json(400, {'error': 'expected {"id": "<review id>"}'})
                return self._answer(archive.delete if path.endswith('/delete') else archive.delete_clone, body['id'])
            if path == '/api/manage/new':
                from counsel_core import manage
                if not (isinstance(body, dict) and isinstance(body.get('name'), str) and isinstance(body.get('routine'), dict)):
                    return self._json(400, {'error': 'expected {"name": "<name>", "routine": {"title", "skills", "hunter", "min_level", "notes"}}'})
                return self._answer(manage.new_routine, body['name'], body['routine'])
            if path == '/api/manage/bulk':
                from counsel_core import manage, validate
                names = body.get('names') if isinstance(body, dict) else None
                do = body.get('do') if isinstance(body, dict) else None
                if not (do in ('add', 'take-out', 'delete') and isinstance(names, list) and 0 < len(names) <= 200
                        and all(isinstance(n, str) and validate.NAME.match(n) for n in names)
                        and (do == 'delete' or (isinstance(body.get('routine'), str) and validate.NAME.match(body['routine'])))):
                    return self._json(400, {'error': 'expected {"do": "add|take-out|delete", "names": [skill names], "routine": "<name>"}'})
                if do == 'delete':
                    return self._answer(manage.delete_skills, names)
                return self._answer(manage.add_to_routine if do == 'add' else manage.take_out_of_routine, body['routine'], names)
            if path in ('/api/manage/save', '/api/manage/delete', '/api/manage/rename'):
                from counsel_core import manage, validate
                if not (isinstance(body, dict) and body.get('kind') in ('skill', 'routine') and isinstance(body.get('name'), str)
                        and validate.NAME.match(body['name']) and (body.get('sha') is None or isinstance(body.get('sha'), str))):
                    return self._json(400, {'error': 'expected {"kind": "skill|routine", "name": "<name>", "sha": "..."}'})
                k, n, sha = body['kind'], body['name'], body.get('sha')
                new = body.get('new_name')
                if new is not None and not isinstance(new, str):
                    return self._json(400, {'error': 'new_name is the new name, as text'})
                if path.endswith('rename'):
                    return self._answer(lambda: manage.rename(k, n, new or '', sha=sha))
                if path.endswith('delete'):
                    return self._answer(lambda: manage.delete(k, n, sha=sha))
                if k == 'skill':
                    if not isinstance(body.get('text'), str) or len(body['text']) > 64 * 1024:
                        return self._json(400, {'error': 'a skill is saved as its whole text'})
                    return self._answer(lambda: manage.save_skill(n, body['text'], sha=sha, new_name=new))
                if not isinstance(body.get('routine'), dict):
                    return self._json(400, {'error': 'a routine is saved from its form: {"routine": {...}}'})
                return self._answer(lambda: manage.save_routine(n, body['routine'], sha=sha, new_name=new))
            if path.startswith('/api/store/'):
                from counsel_core import store
                act = path[len('/api/store/'):]
                if act == 'update':
                    if not (isinstance(body, dict) and _commit(body.get('commit')) and isinstance(body.get('force', False), bool)
                            and (body.get('target') is None or isinstance(body.get('target'), str))):
                        return self._json(400, {'error': 'expected {"target": "skill/<name>" or null, "commit": "...", "force": false}'})
                    return self._answer(lambda: store.update(body.get('target'), yes=True, force=body.get('force', False), commit=body.get('commit')))
                if act == 'install-skills':
                    from counsel_core import validate
                    names = body.get('names') if isinstance(body, dict) else None
                    if not (isinstance(names, list) and 0 < len(names) <= 50 and all(isinstance(n, str) and validate.NAME.match(n) for n in names)
                            and isinstance(body.get('commit'), str) and _commit(body['commit'])):
                        return self._json(400, {'error': 'expected {"names": [skill names], "commit": "the commit whose files you read"}'})
                    return self._answer(lambda: store.install_skills(names, yes=True, commit=body['commit']))
                t = _store_target(body)
                if t is None or act not in ('install', 'remove', 'copy'):
                    return self._json(400, {'error': 'expected {"kind": "skill|routine", "name": "<name>", ...}'})
                if act == 'install':
                    if not (isinstance(body.get('commit'), str) and _commit(body['commit'])):
                        return self._json(400, {'error': 'install needs the commit whose files you read'})
                    return self._answer(lambda: store.install(*t, yes=True, commit=body['commit']))
                if act == 'remove':
                    w = body.get('with_skills', [])
                    if not (isinstance(w, list) and all(isinstance(x, str) for x in w) and isinstance(body.get('force', False), bool)):
                        return self._json(400, {'error': 'with_skills is a list of skill names'})
                    return self._answer(lambda: store.remove(*t, force=body.get('force', False), with_skills=w))
                if not isinstance(body.get('new'), str):
                    return self._json(400, {'error': 'copy needs the new name'})
                return self._answer(lambda: store.copy(*t, body['new']))
            if path == '/api/tokens':
                from counsel_core import tokens
                if not (isinstance(body, dict) and body.get('kind') in tokens.KINDS and body.get('do') in ('save', 'check', 'clear')):
                    return self._json(400, {'error': 'expected {"kind": "github|gitlab", "do": "save|check|clear", "token": "..."}'})
                if body['do'] == 'save':
                    if not isinstance(body.get('token'), str) or len(body['token']) > 400:
                        return self._json(400, {'error': 'token must be text'})
                    return self._answer(tokens.save, body['kind'], body['token'])
                return self._answer(tokens.check if body['do'] == 'check' else tokens.clear, body['kind'])
            if path == '/api/auto':
                return self._answer(save_auto, body)
            if path == '/api/inbox':
                from counsel_core import inbox
                do = body.get('do') if isinstance(body, dict) else None
                if do == 'check':
                    return self._answer(check_inbox, relay)
                if do == 'restore':
                    return self._answer(lambda: inbox_view(inbox.restore()))
                if do == 'dismiss' and isinstance(body.get('key'), str):
                    return self._answer(lambda: inbox_view(inbox.dismiss(body['key'])))
                return self._json(400, {'error': 'expected {"do": "check|restore"} or {"do": "dismiss", "key": "..."}'})
            if path == '/api/settings':
                from counsel_core import settings
                if not isinstance(body, dict):
                    return self._json(400, {'error': 'expected {"set": {...}, "reset": [...]}'})
                values, resets = body.get('set') or {}, body.get('reset') or []
                if not (isinstance(values, dict) and all(isinstance(v, str) for v in values.values())
                        and isinstance(resets, list) and all(isinstance(k, str) for k in resets)):
                    return self._json(400, {'error': 'set takes text values and reset takes setting names'})
                if remote and (phone.PHONE_KEYS & (set(values) | set(resets))):
                    return self._json(403, {'error': phone.SECRET})
                return self._answer(settings.save, values, resets)
            return self._json(404, {'error': 'not found'})

    return Handler


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--cwd', help="the session's folder: its repository's latest review is the one shown")
    p.add_argument('--page', default=str(Path(__file__).resolve().parent.parent / 'app' / 'dist' / 'index.html'))
    p.add_argument('--idle', type=float, default=IDLE_SECONDS, help='stop after this many seconds without the mod; 0: never')
    p.add_argument('--owner', default='', help='the session this server is for: a newer server of the same session takes its address at once')
    p.add_argument('--port', type=int, help='use this port from now on (saved in app.json)')
    p.add_argument('--gone', type=float, default=GONE_SECONDS, help=argparse.SUPPRESS)
    p.add_argument('--no-inbox', action='store_true', help=argparse.SUPPRESS)  # tests: no forge calls
    p.add_argument('--preview', type=int, metavar='PORT', help='serve on this port until stopped, the page needing no '
                   'token link, with no phone, inbox or reviews started: any program on this computer can then '
                   'read and change what the app can')
    p.add_argument('--hub', action='store_true', help='started by the Orchestra hub: a free port, no inbox, phone or '
                   'automatic reviews, and it stops when no page has asked for anything for a while')
    a = p.parse_args(argv)
    if a.hub:
        a.no_inbox = True
    if a.preview is not None:
        a.idle, a.no_inbox = 0, True
    again_port = os.environ.pop(page_fresh.AGAIN, None)  # set when this process restarted itself
    used_links = page_fresh.handed_links(os.environ.pop(page_fresh.SPENT, None))
    page = Path(a.page).read_text()
    assets = Path(a.page).resolve().parent / 'assets'
    from counsel_core import app_update
    fresh = page_fresh.Fresh(Path(a.page), page, app_update.version())
    addr = app_address(a.port)
    # A preview server gives its token away, so never the lasting one.
    token = addr['token'] if a.preview is None and not a.hub else secrets.token_urlsafe(24)
    relay = Relay()
    port_box = [0]
    seen = [time.monotonic()]  # the last request, for a server with no session
    box = []
    again = []  # set by restart(): the page_server.py this process becomes once it has stopped serving

    once = threading.Lock()

    def restart(script):
        with once:
            if again:
                return
            again.append(str(script))
        threading.Thread(target=box[0].shutdown, daemon=True).start()
    keeper: list = []
    renew = None if a.hub else restart  # a hub server has no page loaded from it: watch_idle stops it instead
    handler = make_handler(relay, token, page, port_box, a.cwd, a.owner, stop=lambda: box[0].shutdown(), restart=restart,
                           assets=assets, preview=a.preview is not None, hub=a.hub, seen=seen, keeper=keeper,
                           fresh=fresh, renew=renew, used_links=used_links)
    if a.hub:
        server, fixed = ThreadingHTTPServer(('127.0.0.1', 0), handler), False
    elif a.preview is None:
        server = page_fresh.same_port(again_port, addr['port'], handler)
        fixed = False
        if server is None:
            server, fixed = bind(addr['port'], token, a.owner, handler, gone=a.gone)
    else:
        server, fixed = ThreadingHTTPServer(('127.0.0.1', a.preview), handler), False
    box.append(server)
    server.daemon_threads = True
    port_box[0] = server.server_address[1]
    record = register_in_hub(port_box[0], token) if a.preview is None else None
    print(json.dumps({'port': port_box[0], 'token': token, 'fixed': fixed,
                      'url': link_url(port_box[0], token),
                      'home': f'http://127.0.0.1:{port_box[0]}{HOME}'}), flush=True)

    attempts = phone_mod.Attempts()
    lan = phone_mod.Listener()  # the phone's listener, while this process holds its port

    def watch_phone():
        """Opens or closes the phone's listener as the setting says, every few seconds. Another server may hold the
        port (another session's): a newer version gets it from an older one, else try again later."""
        while True:
            try:
                keeper[0].update(*phone_mod.wanted())
            except Exception as e:  # one failed turn: the next one is tried
                print(f'phone: {e}', file=sys.stderr, flush=True)
            time.sleep(5)
    if not a.no_inbox:  # tests: no forge calls, and nothing opened on the network
        from counsel_core import app_update
        keeper.append(phone_port.Keeper(
            paths.data_dir(), token, app_update.version() or '', port_box[0], lan,
            lambda p: ThreadingHTTPServer(('0.0.0.0', p), make_handler(
                relay, token, page, [p], a.cwd, a.owner, phone_hosts=phone_mod.names(), attempts=attempts,
                assets=assets, fresh=fresh, renew=renew)), _ask))
        threading.Thread(target=watch_phone, daemon=True).start()

    def watch_idle():
        while True:
            time.sleep(min(5.0, a.idle))
            quiet = time.monotonic() - (seen[0] if a.hub else relay.mod_seen)
            # an out-of-date hub server stops: the hub starts a new one on its next request
            if (quiet > (max(a.idle, HUB_IDLE_SECONDS) if a.hub else a.idle)
                    or a.hub and fresh.look()[0] == 'restart'):
                server.shutdown()
                return
    if a.idle > 0:  # 0: started from the command line, it runs until stopped
        threading.Thread(target=watch_idle, daemon=True).start()
    if not a.no_inbox:
        threading.Thread(target=watch_inbox, args=(relay,), daemon=True).start()
        threading.Thread(target=watch_auto, args=(relay,), daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
        if record is not None and not again:
            leave_hub(record)
        if lan.server is not None:
            lan.server.server_close()
    if again:  # Refresh, an update or an out-of-date page: the same process, pid, stdout and port, new code
        os.environ[page_fresh.AGAIN] = str(port_box[0])
        os.environ[page_fresh.SPENT] = page_fresh.links_to_hand(used_links)
        args = list(sys.argv[1:] if argv is None else argv)
        os.execv(sys.executable, [sys.executable, again[-1], *args])
    return 0


if __name__ == '__main__':
    sys.exit(main())
