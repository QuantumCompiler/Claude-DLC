"""GitHub and GitLab access tokens, set in Settings, for when `gh auth login` / `glab auth login` isn't what
counsel-review should use. Kept in <data>/tokens.json, readable by you alone, and never sent to the page:
it only sees whether a token is set, its last four characters and what the last check found.

gh and glab read them from the environment (GH_TOKEN, GITLAB_TOKEN), which takes the place of their own
stored sign-in for Counsel Review's calls only."""
import json
import os
import re
import subprocess
import time

from . import paths

KINDS = ('github', 'gitlab')
ENV = {'github': 'GH_TOKEN', 'gitlab': 'GITLAB_TOKEN'}
TOKEN = re.compile(r'[A-Za-z0-9_\-.]{20,255}')


def _file():
    return paths.data_dir() / 'tokens.json'


def _load() -> dict:
    try:
        d = json.loads(_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d: dict):
    f = _file()
    tmp = f.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(d, out, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, f)


def env() -> dict:
    """The environment variables gh and glab read the saved tokens from."""
    return {ENV[k]: v['token'] for k, v in _load().items() if k in ENV and isinstance(v, dict) and v.get('token')}


def status() -> dict:
    """What the page may know: per kind, whether a token is set, its end, when it was saved and the last check."""
    d = _load()
    out = {}
    for k in KINDS:
        t = d.get(k) if isinstance(d.get(k), dict) else {}
        tok = t.get('token') or ''
        out[k] = {'set': bool(tok), 'ends': tok[-4:] if tok else None, 'saved_at': t.get('saved_at'),
                  'check': t.get('check')}
    return out


def _kind(kind):
    if kind not in KINDS:
        raise ValueError('a token is for github or gitlab')


def _headers_and_body(raw: str):
    head, _, body = raw.replace('\r\n', '\n').partition('\n\n')
    headers = {}
    for line in head.split('\n')[1:]:
        name, _, value = line.partition(':')
        headers[name.strip().lower()] = value.strip()
    return headers, body


def _run(args, token_env):
    try:
        p = subprocess.run(args, capture_output=True, text=True, env={**os.environ, **token_env}, timeout=30)
    except FileNotFoundError:
        return None, f'{args[0]} is not installed, so the token could not be checked'
    except subprocess.TimeoutExpired:
        return None, f'{args[0]} took too long to answer'
    if p.returncode != 0:
        return None, (p.stderr.strip() or p.stdout.strip() or f'{args[0]} failed').splitlines()[-1]
    return p.stdout, None


def check_token(kind, token, runner=None) -> dict:
    """Asks GitHub or GitLab who the token belongs to, and what it may do where the forge says so.
    {ok, login, type, scopes, missing, note, error, at}. ok is False only when the forge refused the token."""
    _kind(kind)
    runner = runner or _run
    e = {ENV[kind]: token}
    at = time.time()
    if kind == 'github':
        raw, err = runner(['gh', 'api', '-i', '--hostname', 'github.com', 'user'], e)
        if err:
            bad = 'Bad credentials' in err or '401' in err
            return {'ok': not bad, 'error': err, 'at': at}
        headers, body = _headers_and_body(raw)
        try:
            login = json.loads(body).get('login')
        except ValueError:
            login = None
        if 'x-oauth-scopes' in headers:
            scopes = [s.strip() for s in headers['x-oauth-scopes'].split(',') if s.strip()]
            missing = [] if ('repo' in scopes or 'public_repo' in scopes) else ['repo']
            note = ('Missing the repo scope (or public_repo for public repositories only): reading and posting reviews will fail.'
                    if missing else ('public_repo reaches public repositories only.' if 'repo' not in scopes else None))
            return {'ok': True, 'login': login, 'type': 'classic', 'scopes': scopes, 'missing': missing, 'note': note, 'at': at}
        return {'ok': True, 'login': login, 'type': 'fine-grained', 'scopes': None, 'missing': [],
                'note': 'GitHub doesn’t report a fine-grained token’s permissions; a review shows any it lacks.', 'at': at}
    raw, err = runner(['glab', 'api', 'personal_access_tokens/self'], e)
    if err:
        bad = '401' in err or 'Unauthorized' in err or 'invalid_token' in err
        return {'ok': not bad, 'error': err, 'at': at}
    try:
        me = json.loads(raw)
    except ValueError:
        me = {}
    scopes = me.get('scopes') or []
    missing = [] if 'api' in scopes else ['api']
    note = None
    if missing:
        note = ('Without the api scope it can read but not post comments or approve.'
                if 'read_api' in scopes else 'Missing the api scope: Counsel Review can’t read or post merge requests.')
    login = None
    uraw, _ = runner(['glab', 'api', 'user'], e)
    if uraw:
        try:
            login = json.loads(uraw).get('username')
        except ValueError:
            pass
    return {'ok': True, 'login': login, 'type': 'personal', 'scopes': scopes, 'missing': missing, 'note': note,
            'expires': me.get('expires_at'), 'at': at}


def save(kind, token, runner=None) -> dict:
    """Checks the token, then keeps it. A token GitHub or GitLab refuses is not kept."""
    _kind(kind)
    token = (token or '').strip()
    if not TOKEN.fullmatch(token):
        raise ValueError('that doesn’t look like a token: paste it whole, with no spaces')
    c = check_token(kind, token, runner)
    if not c['ok']:
        raise ValueError(f"{'GitHub' if kind == 'github' else 'GitLab'} refused this token: {c.get('error')}")
    d = _load()
    d[kind] = {'token': token, 'saved_at': time.time(), 'check': c}
    _write(d)
    return status()


def check(kind, runner=None) -> dict:
    """Checks the saved token again."""
    _kind(kind)
    d = _load()
    t = d.get(kind) or {}
    if not t.get('token'):
        raise ValueError('no token is saved for ' + kind)
    t['check'] = check_token(kind, t['token'], runner)
    d[kind] = t
    _write(d)
    return status()


def clear(kind) -> dict:
    _kind(kind)
    d = _load()
    d.pop(kind, None)
    _write(d)
    return status()
