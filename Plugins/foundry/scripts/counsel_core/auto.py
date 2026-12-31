"""Automatic reviews: your standing permission for counsel-review to review PRs/MRs that ask for your review,
and post as you, within rules you set.

A policy (auto/<name>.toml in the data folder, never in git) says where it applies (repositories, authors),
what runs (a routine, on a clone, the diff or a local folder), what may be posted (from which level, how
many) and what decision to make (approve when clean, request changes on a level, else comment). A policy is
switched on only from the app; a new one starts in draft mode, where the review waits for your click.

While Claude Code runs, the request checker hands each new request to consider(): one that a policy
covers, within the day's limits, gets a review on Orchestra's engine (run()), and then plain code, not
Claude, picks the findings, sets the decision, generates the report and, in post mode, posts it. Every
step goes in auto/log.jsonl.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

from . import LEVELS, coverage, engine, forge, paths

NAME = re.compile(r'^[a-z0-9][a-z0-9-]{0,47}$')
COPIES = ('clone', 'diff', 'local')
# When a request the policy already reviewed is reviewed again: its head commit changed, the author asked for
# your review again, or an approval you posted was dismissed, reset or withdrawn.
AGAIN = ('commits', 'rerequested', 'revoked')
EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
USER = re.compile(r'^@?[A-Za-z0-9][A-Za-z0-9._-]{0,99}$')
MODES = ('draft', 'post')
# When a review approves: nothing found; only Low findings; only Medium or Low; no finding gets a comment (clean);
# always; never; or never, requesting changes on every review instead. always and request_changes win over
# request_changes_on.
APPROVE = ('none_found', 'low', 'medium', 'clean', 'always', 'never', 'request_changes')
REQUEST_CHANGES = ('critical', 'medium', 'low', 'never')
COMMENT_FROM = ('critical', 'medium', 'low', 'none')  # post_min_level; none: every finding is in the summary only
DAILY_MAX = 100
COMMENTS_MAX = 50
RUN_SECONDS = 60 * 60  # a review that takes longer than this is stopped
DEFAULTS = {
    'name': '', 'title': '', 'on': False, 'repos': [], 'authors': [], 'skip_drafts': True,
    'routine': 'default', 'copy': 'clone', 'keep_clone': False, 'folder': '', 'post_min_level': 'medium', 'max_comments': 10,
    'include_fixes': True, 'approve_when': 'never', 'request_changes_on': 'never', 'review_again': ['rerequested', 'revoked'],
    'daily_limit': 0, 'mode': 'draft',
    # How it posts: each comment written by Claude to a length, a voice and your guidance, or the finding's own text
    'comments': 'generated', 'comment_length': 'standard', 'comment_human': 70, 'comment_guidance': '',
    'sign': 'settings', 'signature': '',
}
WRITES = ('generated', 'finding')
SIGNS = ('settings', 'own', 'none')
GUIDANCE_MAX = 2000
ORDER = list(DEFAULTS)


class Busy(Exception):
    pass


# ---------- policies ----------

def folder() -> Path:
    d = paths.local_dir('auto')
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file(name: str) -> Path:
    if not isinstance(name, str) or not NAME.match(name):
        raise ValueError('a policy name is lowercase letters, digits and dashes, like billing-auto')
    return folder() / f'{name}.toml'


def repo_key(text: str) -> str | None:
    """A repository as host/owner/name, from that or from a link to it or to one of its PRs/MRs."""
    t = (text or '').strip().rstrip('/')
    if not t:
        return None
    t = re.sub(r'^[a-z]+://', '', t)
    t = re.sub(r'\.git$', '', t)
    t = re.split(r'/-/|/pull/|/merge_requests/', t)[0]
    parts = [p for p in t.split('/') if p]
    if len(parts) < 3 or '.' not in parts[0]:
        return None
    return '/'.join(parts).lower()


def problems(raw) -> list:
    """What is wrong with a policy, as sentences a person can act on; none when it can be saved."""
    from . import routines
    if not isinstance(raw, dict):
        return ['a policy is a table of settings']
    out = []
    raw = _migrate(raw)
    unknown = sorted(set(raw) - set(DEFAULTS))
    if unknown:
        out.append(f"unknown setting{'s' if len(unknown) > 1 else ''}: {', '.join(unknown)}")
    p = DEFAULTS | raw
    if not isinstance(p['name'], str) or not NAME.match(p['name']):
        out.append('name: lowercase letters, digits and dashes, like billing-auto')
    if not isinstance(p['title'], str) or len(p['title']) > 100 or '\n' in p['title']:
        out.append('title: one line of at most 100 characters')
    ra = p['review_again']
    if not isinstance(ra, list) or not all(x in AGAIN for x in ra):
        out.append(f"review_again: any of {', '.join(AGAIN)}")
    for key in ('on', 'skip_drafts', 'include_fixes', 'keep_clone'):
        if not isinstance(p[key], bool):
            out.append(f'{key}: true or false')
    if not isinstance(p['repos'], list) or not p['repos'] or len(p['repos']) > 50:
        out.append('repos: at least one repository, like github.com/acme/billing-service (at most 50)')
    else:
        bad = [r for r in p['repos'] if not isinstance(r, str) or repo_key(r) is None]
        if bad:
            out.append(f"repos: {', '.join(map(str, bad))} {'is' if len(bad) == 1 else 'are'} not a repository; "
                       'write host/owner/name, like github.com/acme/billing-service, or paste its link')
    if not isinstance(p['authors'], list) or len(p['authors']) > 100 or not all(
            isinstance(a, str) and (USER.match(a.strip()) or EMAIL.match(a.strip())) for a in p['authors']):
        out.append('authors: user names, like sam, or email addresses, like sam@acme.com (empty: anyone who asks you)')
    if not isinstance(p['routine'], str) or not p['routine']:
        out.append('routine: the routine to run')
    else:
        try:
            routines.load(p['routine'])
        except Exception:
            out.append(f"routine: there is no routine {p['routine']!r}")
    if p['copy'] not in COPIES:
        out.append(f"copy: one of {', '.join(COPIES)}")
    elif p['copy'] == 'local':
        f = p['folder']
        if not isinstance(f, str) or not f.strip():
            out.append('folder: the local copy of the repository, when copy is local')
        elif not Path(os.path.expanduser(f)).is_dir():
            out.append(f'folder: {f} is not a folder on this computer')
    if p['post_min_level'] not in COMMENT_FROM:
        out.append(f"post_min_level: one of {', '.join(COMMENT_FROM)}")
    m = p['max_comments']
    if not isinstance(m, int) or isinstance(m, bool) or not 0 <= m <= COMMENTS_MAX:
        out.append(f'max_comments: a whole number from 0 to {COMMENTS_MAX}')
    if p['approve_when'] not in APPROVE:
        out.append(f"approve_when: one of {', '.join(APPROVE)}")
    if p['request_changes_on'] not in REQUEST_CHANGES:
        out.append(f"request_changes_on: one of {', '.join(REQUEST_CHANGES)}")
    dl = p['daily_limit']
    if not isinstance(dl, int) or isinstance(dl, bool) or not 0 <= dl <= DAILY_MAX:
        out.append(f'daily_limit: a whole number from 0 (no limit of its own) to {DAILY_MAX}')
    if p['mode'] not in MODES:
        out.append(f"mode: one of {', '.join(MODES)}")
    from . import triage
    if p['comments'] not in WRITES:
        out.append(f"comments: one of {', '.join(WRITES)}")
    if p['comment_length'] not in triage.LENGTHS:
        out.append(f"comment_length: one of {', '.join(triage.LENGTHS)}")
    h = p['comment_human']
    if not isinstance(h, int) or isinstance(h, bool) or not 0 <= h <= 100:
        out.append('comment_human: a whole number from 0 (machine-like) to 100 (human)')
    g = p['comment_guidance']
    if not isinstance(g, str) or len(g) > GUIDANCE_MAX:
        out.append(f'comment_guidance: text of at most {GUIDANCE_MAX} characters')
    if p['sign'] not in SIGNS:
        out.append(f"sign: one of {', '.join(SIGNS)}")
    sg = p['signature']
    if not isinstance(sg, str) or '\n' in sg or len(sg) > triage.SIGNATURE_MAX:
        out.append(f'signature: one line of at most {triage.SIGNATURE_MAX} characters')
    elif p['sign'] == 'own' and not sg.strip():
        out.append('signature: write the signature, or choose Settings’ one or none')
    return out


def _migrate(raw):
    """A policy from before 0.8.17: rereview (true or false) became review_again. One saved before 0.8.24 keeps
    posting each finding's own text, as it did."""
    if isinstance(raw, dict) and raw.get('name') and 'comments' not in raw:
        raw = raw | {'comments': 'finding'}
    if isinstance(raw, dict) and 'rereview' in raw:
        old = raw['rereview']
        raw = {k: v for k, v in raw.items() if k != 'rereview'}
        raw.setdefault('review_again', ['commits'] if old is True else [])
    return raw


def normalized(raw: dict) -> dict:
    raw = _migrate(raw)
    p = DEFAULTS | raw
    p['review_again'] = [x for x in AGAIN if x in p['review_again']]
    p['repos'] = list(dict.fromkeys(repo_key(r) for r in p['repos']))
    p['authors'] = list(dict.fromkeys(a.strip().lstrip('@').lower() for a in p['authors'] if a.strip()))
    p['folder'] = p['folder'].strip() if p['copy'] == 'local' else ''
    p['keep_clone'] = bool(p['keep_clone']) and p['copy'] == 'clone'
    p['comment_guidance'] = p['comment_guidance'].strip()
    p['signature'] = p['signature'].strip() if p['sign'] == 'own' else ''
    return {k: p[k] for k in ORDER}


def to_toml(p: dict) -> str:
    lines = ['# A Foundry automatic review policy. Switch it on in the app’s Settings.']
    for k in ORDER:
        lines.append(f'{k} = {json.dumps(p[k], ensure_ascii=False)}')
    return '\n'.join(lines) + '\n'


def load(name: str) -> dict:
    f = _file(name)
    if not f.exists():
        raise ValueError(f'there is no automatic review policy {name!r}')
    with f.open('rb') as fh:
        raw = tomllib.load(fh)
    bad = problems(raw)
    if bad:
        raise ValueError(f'{f.name}: ' + '; '.join(bad))
    return normalized(raw)


def all_policies() -> list:
    """Every policy, by name, each with its problems when its file can't be used (it then never runs)."""
    out = []
    for f in sorted(folder().glob('*.toml')):
        try:
            with f.open('rb') as fh:
                raw = tomllib.load(fh)
            bad = problems(raw)
        except (OSError, tomllib.TOMLDecodeError) as e:
            raw, bad = {'name': f.stem}, [f'can’t read it: {e}']
        p = normalized({k: v for k, v in raw.items() if k in DEFAULTS}) if not bad else DEFAULTS | {'name': f.stem}
        out.append(p | {'problems': bad})
    return out


def save(raw: dict, old_name: str | None = None) -> dict:
    """Writes a policy, all or nothing: refused with its problems, or when the name belongs to another one.
    A new policy is saved off and in draft mode unless the form says otherwise (the app's own form only)."""
    bad = problems(raw)
    if bad:
        raise ValueError('; '.join(bad))
    p = normalized(raw)
    f = _file(p['name'])
    if old_name != p['name'] and f.exists():
        raise ValueError(f"there is already a policy named {p['name']}; choose another name")
    if old_name is not None and old_name != p['name']:
        old = _file(old_name)
        if not old.exists():
            raise ValueError(f'there is no policy {old_name!r} to rename')
    tmp = f.with_suffix('.tmp')
    tmp.write_text(to_toml(p))
    os.replace(tmp, f)
    if old_name is not None and old_name != p['name']:
        _file(old_name).unlink(missing_ok=True)
    return p


def delete(name: str) -> dict:
    f = _file(name)
    if not f.exists():
        raise ValueError(f'there is no policy {name!r}')
    f.unlink()
    return {'deleted': name}


def switch_many(names: list, on: bool) -> dict:
    """Switches several policies on or off. Every one is read first (it exists and can be used): if any
    can't, none changes. Only the switch changes; nothing else in the policy."""
    names = list(dict.fromkeys(names))
    policies = [load(n) for n in names]  # raises, naming it, for a missing or unusable one
    for p in policies:
        if p['on'] != on:
            f = _file(p['name'])
            tmp = f.with_suffix('.tmp')
            tmp.write_text(to_toml(p | {'on': on}))
            os.replace(tmp, f)
    return {'switched': names, 'on': on}


def delete_many(names: list) -> dict:
    """Deletes several policies; if any is missing, none is deleted. Their log stays."""
    names = list(dict.fromkeys(names))
    for n in names:
        if not _file(n).exists():
            raise ValueError(f'there is no policy {n!r}')
    return {'deleted': [delete(n)['deleted'] for n in names]}


# ---------- the log and the day's limits ----------

def _log_file() -> Path:
    return folder() / 'log.jsonl'


def log(entry: dict) -> dict:
    e = {'at': time.time()} | entry
    with _log_file().open('a') as fh:
        fh.write(json.dumps(e) + '\n')
    return e


def read_log(limit: int = 200) -> list:
    """The newest entries first."""
    try:
        lines = _log_file().read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
        if len(out) >= limit:
            break
    return out


def _today_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def started_today(now: float | None = None, policy: str | None = None) -> int:
    now = time.time() if now is None else now
    since = _today_start(now)
    return sum(1 for e in _starts() if e.get('at', 0) >= since and (policy is None or e.get('policy') == policy))


def daily_limit() -> int:
    from . import settings
    try:
        return int(settings.load()['auto_daily_limit'])
    except (ValueError, KeyError):
        return int(settings.DEFAULTS['auto_daily_limit'])


def _starts() -> list:
    """The log's reviews that started, newest first: not the ones Orchestra was not ready for, which are tried
    again and don't count against the day."""
    out, unready = [], {}
    for e in read_log(5000):
        who = (e.get('policy'), e.get('key'))
        if e.get('unready'):
            unready[who] = unready.get(who, 0) + 1
        elif e.get('event') == 'started':
            if unready.get(who):
                unready[who] -= 1
            else:
                out.append(e)
    return out


def _done_before(key: str, head_sha: str, policy: str) -> dict | None:
    """The last time this policy started on this request: any commit, or this commit when given."""
    for e in _starts():
        if e.get('key') == key and e.get('policy') == policy:
            if not head_sha or e.get('head_sha') == head_sha:
                return e
    return None


# ---------- what a policy picks up ----------

def covers(p: dict, item: dict) -> bool:
    """Whether the request is in the policy's scope: its repository and, when the policy names some, author."""
    repo = f"{item.get('host', '')}/{item.get('repo', '')}".lower()
    if repo not in p['repos']:
        return False
    who = {(item.get('author') or '').lower(), (item.get('author_email') or '').lower()} - {''}
    return not p['authors'] or bool(who & set(p['authors']))


def emails_wanted() -> bool:
    """Whether a policy names someone by email, so the inbox reads each request's author email."""
    try:
        return any('@' in a for p in all_policies() for a in p.get('authors') or [])
    except Exception:
        return False


def again(p: dict, item: dict) -> str | None:
    """Why a request this policy reviewed before is reviewed again now, one of AGAIN; None when it isn't."""
    key, name = item.get('key') or '', p['name']
    last = _done_before(key, '', name)
    if last is None:
        return None
    rv = (item.get('revoked') or {}).get('run_id')
    if 'revoked' in p['review_again'] and rv and not any(
            e.get('event') == 'started' and e.get('key') == key and e.get('policy') == name and e.get('revoked') == rv
            for e in read_log(5000)):
        return 'revoked'
    asked = _when(item.get('requested_at'))
    if 'rerequested' in p['review_again'] and asked and asked > last.get('at', 0):
        return 'rerequested'
    if 'commits' in p['review_again'] and not _done_before(key, item.get('head_sha') or '', name):
        return 'commits'
    return None


def _when(iso):
    """Seconds since the epoch for a forge's ISO time, or None."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(iso).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


AGAIN_WHY = {'commits': 'it has new commits', 'rerequested': 'your review was asked for again',
             'revoked': 'your approval was revoked'}


def why_not(p: dict, item: dict, me: str | None, now: float | None = None) -> str | None:
    """Why a covered request won't be reviewed now, in words; None when it will be."""
    if not p['on']:
        return 'the policy is off'
    if p['skip_drafts'] and item.get('draft'):
        return 'it is a draft'
    if me and (item.get('author') or '').lower() == me.lower():
        return 'it is your own'
    key = item.get('key') or ''
    if _done_before(key, '', p['name']) and again(p, item) is None:
        if _done_before(key, item.get('head_sha') or '', p['name']):
            failed = any(e.get('event') == 'failed' and e.get('key') == key and e.get('head_sha') == item.get('head_sha')
                         and e.get('policy') == p['name'] for e in read_log(5000))
            # A failed try isn't repeated by itself (it would use up the day's limit): the log says why.
            return 'the last try at this commit failed; see the log' if failed else 'already reviewed at this commit'
        return 'already reviewed (the policy doesn’t review new commits)'
    if started_today(now) >= daily_limit():
        return f'today’s limit of {daily_limit()} automatic reviews is reached'
    if p['daily_limit'] and started_today(now, p['name']) >= p['daily_limit']:
        return f"the policy’s limit of {p['daily_limit']} a day is reached"
    return None


def plan(items: list, me: dict | None = None, now: float | None = None) -> dict:
    """For each request a policy covers: which policy, and whether it will be reviewed now or why not.
    me: your user name per forge host. The first usable policy that covers a request is the one used."""
    usable = [p for p in all_policies() if not p['problems']]
    out = {}
    for it in items:
        for p in usable:
            if covers(p, it):
                why = why_not(p, it, (me or {}).get(it.get('host')), now)
                out[it['key']] = {'policy': p['name'], 'mode': p['mode'], 'why_not': why}
                break
    return out


# ---------- one run ----------

def _lock() -> Path:
    return folder() / 'running.json'


def running() -> dict | None:
    """The run going on now, if any (a lock left by a run that died is cleared)."""
    try:
        r = json.loads(_lock().read_text())
    except (OSError, ValueError):
        return None
    try:
        os.kill(int(r.get('pid', 0)), 0)
    except (OSError, ValueError, TypeError):
        _lock().unlink(missing_ok=True)
        return None
    return r


def _take_lock(key: str, policy: str) -> None:
    if running():
        raise Busy('another automatic review is running')
    tmp = _lock().with_suffix('.tmp')
    tmp.write_text(json.dumps({'pid': os.getpid(), 'key': key, 'policy': policy, 'at': time.time()}))
    os.replace(tmp, _lock())


def review_input(p: dict, item: dict) -> dict:
    """What a review of this request under this policy is started with (engine.want)."""
    kind = {'clone': {'clone': True, 'keep_clone': p['keep_clone']}, 'diff': {'diff_only': True}}.get(p['copy'])
    repo = str(paths.data_dir()) if kind else os.path.expanduser(p['folder'])
    return engine.want('peer', repo=repo, target=item['url'], routine=p['routine'], **(kind or {}))


def clean_env() -> dict:
    """The environment for a Claude Code run of its own: without the variables of the session that started
    the page server (a desktop app session signs in through the app, which a run of its own can't)."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith('CLAUDE') or k.startswith('ANTHROPIC'))
           or k in ('CLAUDE_PLUGIN_DATA', 'CLAUDE_CONFIG_DIR', 'CLAUDE_HUB_DIR')}  # where things are, not who
    return env | {'COUNSEL_AUTO': '1', 'COUNSEL_WORK_DIR': str(paths.default_work_dir())}


_signin = {'at': 0.0, 'ok': None, 'why': None}
SIGNIN_SECONDS = 300


def signed_in(claude: str | None = None, fresh: bool = False, runner=subprocess.run) -> dict:
    """Whether Claude Code's command line can run a review on its own: installed and signed in. Asked at
    most every five minutes."""
    if not fresh and _signin['ok'] is not None and time.time() - _signin['at'] < SIGNIN_SECONDS:
        return {'ok': _signin['ok'], 'why': _signin['why']}
    exe = claude or shutil.which('claude')
    ok, why = False, None
    if not exe:
        why = 'Claude Code’s command line (claude) is not installed or not on the PATH'
    else:
        try:
            p = runner([exe, 'auth', 'status'], capture_output=True, text=True, timeout=30, env=clean_env(),
                       cwd=str(paths.data_dir()))
            ok = bool(json.loads(p.stdout or '{}').get('loggedIn'))
        except (OSError, ValueError, subprocess.SubprocessError):
            ok = False
        if not ok:
            why = 'Claude Code’s command line isn’t signed in: run `claude auth login` in a terminal once'
    _signin.update(at=time.time(), ok=ok, why=why)
    return {'ok': ok, 'why': why}


def _launch(cmd: list, cwd: str, timeout: float) -> tuple[int, str]:
    env = clean_env()
    folders = [cmd[i + 1] for i, a in enumerate(cmd[:-1]) if a == '--add-dir']
    env['COUNSEL_GIT_ROOTS'] = os.pathsep.join([cwd, *folders])
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError:
        return 127, f'{cmd[0]} is not installed or not on the PATH'
    except subprocess.TimeoutExpired:
        return 124, f'the review took longer than {int(timeout / 60)} minutes and was stopped'
    return p.returncode, (p.stdout or '')[-20000:] + ('\n' + p.stderr[-20000:] if p.stderr else '')


def _keep_output(out: str) -> str:
    """Keeps what the headless run printed, for the log: the newest 20 runs' output, in auto/output/."""
    d = folder() / 'output'
    d.mkdir(exist_ok=True)
    f = d / (time.strftime('%Y%m%d-%H%M%S') + f'-{os.getpid()}.txt')
    f.write_text(out or '(nothing printed)')
    for old in sorted(d.glob('*.txt'))[:-20]:
        old.unlink(missing_ok=True)
    return str(f)


def runs_folder(run_id: str) -> Path:
    from . import runs
    return runs.run_dir(run_id)


def _upto(level: str) -> list:
    """The levels at or above one: critical first. Empty for none or never."""
    return LEVELS[:LEVELS.index(level) + 1] if level in LEVELS else []


def decide(p: dict, found: list) -> str:
    """comment, approve or request_changes, from the policy's rules and every finding the review kept."""
    lv = {x['level'] for x in found}
    aw = p['approve_when']
    if aw in ('always', 'request_changes'):  # no matter what was found
        return 'approve' if aw == 'always' else 'request_changes'
    if lv & set(_upto(p['request_changes_on'])):
        return 'request_changes'
    commented = _upto(p['post_min_level'])
    ok = {'none_found': not lv, 'low': lv <= {'low'}, 'medium': lv <= {'medium', 'low'},
          # no finding gets a comment; when no level is commented on, that means nothing was found at all
          'clean': not (lv & set(commented) if commented else lv)}.get(aw, False)
    return 'approve' if ok else 'comment'


def _best_spot(f: dict) -> int:
    from . import triage
    for i, x in enumerate(triage.locations(f)):
        if x.get('in_diff', True):
            return i
    return 0


def _summary(p: dict, posted: list, found: list, decision: str, partial: bool = False) -> str:
    where = ' in the files read' if partial else ''  # the files not read are listed under it when posted
    def counts(xs):
        bits = [f"{sum(1 for x in xs if x['level'] == lv)} {lv.capitalize()}" for lv in LEVELS
                if any(x['level'] == lv for x in xs)]
        return ', '.join(bits)
    commented = _upto(p['post_min_level'])
    level = p['post_min_level'].capitalize()
    below = [x for x in found if x['level'] not in commented]  # Summary only: counted here, no comment of their own
    if not commented:
        return f'Found {counts(below)}, not commented on.' if below else f'No problems found{where}.'
    if not posted:
        text = f'No problems at {level} or above{where}.' if p['post_min_level'] != 'low' else f'No problems found{where}.'
    else:
        text = f'{len(posted)} comment{"" if len(posted) == 1 else "s"} below ({counts(posted)}).'
        more = sum(1 for x in found if x['level'] in commented) - len(posted)
        if more > 0:
            text += f' {more} more at {level} or above are left out.'
    if below:
        text += f' Also found {counts(below)}, not commented on.'
    return text


NEAR_LINES = 5      # duplicates sit within this many lines of each other, in the same file
SAME_WORDS = 0.2    # and share at least two words, and this much, of their titles' words
_STOP = {'the', 'a', 'an', 'and', 'or', 'of', 'to', 'in', 'on', 'for', 'is', 'are', 'it', 'its', 'with', 'from',
         'any', 'now', 'off', 'by', 'as', 'at', 'be', 'that', 'this', 'not', 'no', 'every', 'all', 'when', 'than'}


def _words(title: str) -> set:
    out = set()
    for w in re.findall(r"[a-z0-9][a-z0-9_.-]*", (title or '').lower().replace('`', '')):
        w = re.sub(r"'s$", '', w).strip('.-_')
        if len(w) > 4 and w.endswith('s') and not w.endswith('ss'):
            w = w[:-1]
        if len(w) > 2 and w not in _STOP:
            out.add(w)
    return out


def _alike(a: dict, b: dict) -> bool:
    """Whether two findings make the same point: the same file, near lines, and titles sharing their words."""
    if a.get('file') != b.get('file'):
        return False
    gap = max(a['start_line'], b['start_line']) - min(a['end_line'], b['end_line'])
    if gap > NEAR_LINES:
        return False
    wa, wb = _words(a['title']), _words(b['title'])
    shared = wa & wb
    return len(shared) >= 2 and len(shared) / len(wa | wb) >= SAME_WORDS


def merge_duplicates(found: list) -> tuple[list, dict]:
    """The findings with near-duplicates folded into one: the most severe of each group is kept (the first
    one the review listed, on a tie). Returns the kept findings, in order, and {kept id: [merged ids]}."""
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    order = sorted(range(len(found)), key=lambda i: (rank.get(found[i]['level'], 9), i))
    kept, merged = [], {}
    for i in order:
        f = found[i]
        home = next((k for k in kept if _alike(k, f)), None)
        if home is None:
            kept.append(f)
        else:
            merged.setdefault(home['id'], []).append(f['id'])
    pos = {f['id']: n for n, f in enumerate(found)}
    return sorted(kept, key=lambda f: pos[f['id']]), merged


def apply(run_dir, p: dict) -> dict:
    """Plain code, not Claude: folds near-duplicate findings into one, adds the findings the policy posts (on a
    changed line when it has one), sets the decision and the summary, and generates the report. With comments
    generated, each comment's brief (length, voice, guidance, signature) is set and the report waits for
    Claude to write them (write_comments): writing is True."""
    from . import generated, triage
    d = Path(run_dir)
    found = json.loads((d / 'findings.json').read_text()).get('findings', [])
    keep = _upto(p['post_min_level'])
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    distinct, merged = merge_duplicates(found)
    chosen = sorted([f for f in distinct if f['level'] in keep], key=lambda f: rank[f['level']])[:p['max_comments']]
    write = p['comments'] == 'generated' and bool(chosen)
    for f in chosen:
        fix = p['include_fixes'] and bool(f.get('fix'))
        if write:
            sign = {'sign': p['sign'] != 'none'}
            if p['sign'] == 'own':
                sign['signature'] = p['signature']
            triage.save(d, f['id'], added=True, custom=True, write='generated', length=p['comment_length'],
                        human=p['comment_human'], note=p['comment_guidance'], anchor=_best_spot(f),
                        include_fix=fix, **sign)
        else:
            triage.save(d, f['id'], added=True, custom=False)
            triage.written(d, f['id'], f.get('blurb') or f['title'], anchor=_best_spot(f), include_fix=fix)
    decision = decide(p, found)
    unread = coverage.of(d)
    held = bool(unread) and decision == 'approve'  # never approve what was not read, whatever the policy says
    if held:
        decision = 'comment'
    summary = _summary(p, chosen, distinct, decision, bool(unread))
    if held:
        summary += f' Not approved: {coverage.headline(len(unread), coverage.total(d))}.'
    triage.save_review(d, decision=decision, stage='ready', comment=summary)
    rep = None if write else generated.generate(d)
    (d / 'auto.json').write_text(json.dumps({'policy': p['name'], 'mode': p['mode'], 'at': time.time(),
                                             'merged': merged}))
    return {'decision': decision, 'comments': len(chosen), 'report': rep['n'] if rep else None, 'writing': write,
            'merged': sum(len(v) for v in merged.values()), **({'unread': len(unread)} if unread else {})}


def write_command(run_id: str, claude: str = 'claude') -> list:
    """The headless Claude Code run that writes the comments a policy left to it and generates the report, as
    Generate report does: send's report step, which never posts. It may read the reviewed code and the run's
    own folder, and write through Foundry's script only (see sandbox)."""
    from . import sandbox
    steps = (paths.PLUGIN_ROOT / 'skills' / 'run' / 'references' / 'send.md').read_text()
    prompt = f'Arguments: `{run_id} report`\n\n' + steps.replace('<root>', str(paths.PLUGIN_ROOT))
    folders = [str(paths.PLUGIN_ROOT), *_reviewed(paths.local_dir('runs') / run_id)]
    return sandbox.command(claude, prompt, ['Read', 'Grep', 'Glob', 'Bash'], folders)


def _reviewed(d: Path) -> list:
    """The folders of the code a run reviewed that are still there."""
    try:
        c = json.loads((d / 'change.json').read_text())
    except (OSError, ValueError):
        return []
    return list(dict.fromkeys(x for x in (c.get('review_root'), c.get('repo_root')) if x and Path(x).is_dir()))


_PATHS = re.compile(r'(?<![\w./:-])(?:~|\$HOME|/(?:Users|home|root|etc|var|private|tmp|opt|Volumes))/[^\s`"\'<>()\[\]{},;:\\]+')


def outside_files(d: Path, post) -> list:
    """Files on this computer, outside the reviewed repository, that the text about to be posted names."""
    roots = [Path(r).resolve() for r in _reviewed(d)]
    out = []
    for named in _PATHS.findall(json.dumps(post, ensure_ascii=False)):
        p = Path(os.path.expanduser(named.replace('$HOME', '~').rstrip('.'))).resolve()
        if p.is_file() and not any(p.is_relative_to(r) for r in roots):
            out.append(named)
    return out


def write_comments(d: Path, exe: str, launch) -> dict | None:
    """Has Claude write the comments, then reads back the report it generated; None when it didn't."""
    from . import generated
    code, out = launch(write_command(d.name, exe), str(d.resolve()), RUN_SECONDS)
    reps = generated.load(d)['reports']
    if code != 0 or not reps:
        return None
    return reps[-1]


def _review(inputs: dict) -> dict:
    """The review, on Orchestra's engine, with no session."""
    return engine.review(inputs, env=clean_env(), timeout=RUN_SECONDS)


def run(name: str, key: str, claude: str | None = None, launch=_launch, runner=forge.run_cli,
        check_signin=signed_in, review=_review) -> dict:
    """Reviews one request under one policy, start to end: the review, then the post step. What
    happened is logged and returned. Raises Busy when another automatic review is running."""
    from . import comments, inbox
    p = load(name)
    item = next((it for it in inbox.view()['items'] if it['key'] == key), None)
    if item is None:
        raise ValueError(f'{key} is not waiting for your review any more')
    if not covers(p, item):
        raise ValueError(f'the policy {name} does not cover {key}')
    why = why_not(p, item, inbox.me(item.get('host')))
    if why:
        log({'event': 'skipped', 'policy': name, 'key': key, 'url': item['url'], 'title': item['title'],
             'head_sha': item.get('head_sha'), 'why': why})
        return {'skipped': why}
    s = check_signin(claude)
    if not s['ok']:  # not tied to this commit: it is tried again once you sign in
        return log({'event': 'failed', 'policy': name, 'key': key, 'url': item['url'], 'title': item['title'],
                    'why': s['why']})
    _take_lock(key, name)
    base = {'policy': name, 'key': key, 'url': item['url'], 'title': item['title'], 'head_sha': item.get('head_sha')}
    why_again = again(p, item)
    if why_again:
        base['again'] = why_again
    if why_again == 'revoked':
        base['revoked'] = item['revoked']['run_id']
    try:
        log(base | {'event': 'started', 'mode': p['mode']})
        exe = claude or shutil.which('claude') or 'claude'
        done = review(review_input(p, item))
        output = _keep_output(json.dumps(done, indent=2))
        run_id = engine.review_id(done)
        if done['status'] in ('fail', 'stopped') or not run_id:
            why = done.get('error') or 'the engine ended without starting the review'
            return log(base | {'event': 'failed', 'why': why, 'output': output, 'run_id': run_id})
        failed = [a['id'] for a in done.get('agents') or [] if not a['ok']]
        if failed:  # part of the review is missing: nothing is decided or posted on it
            return log(base | {'event': 'failed', 'run_id': run_id, 'output': output,
                               'why': f"part of the review failed ({', '.join(failed)}); open it to see the rest"})
        d = runs_folder(run_id)
        if done['status'] == 'empty':  # no change between the branch and its base
            return log(base | {'event': 'skipped', 'run_id': run_id,
                               'why': 'nothing to review: no changes between the branch and its base'})
        st = json.loads((d / 'state.json').read_text())
        if st.get('phase') != 'done':
            return log(base | {'event': 'failed', 'run_id': d.name,
                               'why': st.get('error') or f"the review ended at {st.get('phase')}, not done"})
        result = apply(d, p)
        if result.pop('writing'):
            made = write_comments(d, exe, launch)
            if made is None:
                return log(base | {'event': 'failed', 'run_id': d.name,
                                   'why': 'Claude did not write the comments; open the review and press Generate report'})
            result['report'] = made['n']
        if p['mode'] == 'draft':
            return log(base | {'event': 'ready', 'run_id': d.name} | result)
        draft = comments.build(d, runner=runner, from_report=True)
        outside = outside_files(d, draft)
        if outside:
            return log(base | {'event': 'failed', 'run_id': d.name,
                               'why': f'not posted: the comments name a file outside the repository '
                                      f'({outside[0]}); open the review and check it'})
        posted = comments.post(d, yes=True, runner=runner)
        return log(base | {'event': 'posted', 'run_id': d.name, 'link': posted.get('url')} | result)
    except Busy:
        raise
    except engine.EngineError as e:  # Orchestra is off or missing: the request is tried again once it is back
        return log(base | {'event': 'failed', 'why': str(e), 'unready': True})
    except Exception as e:  # anything else: logged, so it shows in the app
        return log(base | {'event': 'failed', 'why': str(e)})
    finally:
        r = running()
        if r and r.get('pid') == os.getpid():
            _lock().unlink(missing_ok=True)


def start(name: str, key: str) -> None:
    """Starts run() in a process of its own, apart from the page server, so a review keeps going (and its
    result is posted) even if the server stops."""
    script = Path(__file__).resolve().parent.parent / 'counsel.py'
    subprocess.Popen([sys.executable, str(script), 'auto', 'run', '--policy', name, '--key', key],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                     start_new_session=True, env=os.environ.copy())


def consider(items: list, me: dict | None = None, starter=start, check_signin=signed_in, ready=engine.find) -> list:
    """After each check: starts the first request a policy will review now (one at a time); returns
    what was started as [(policy, key)]. Nothing starts while Claude Code's command line is signed out."""
    if running():
        return []
    todo = [(k, a) for k, a in plan(items, me).items() if a['why_not'] is None]
    if not todo or not check_signin()['ok']:
        return []
    try:
        ready()
    except engine.EngineError:  # the app's inbox says why when a review is started by hand
        return []
    last = next(iter(read_log(1)), {})
    if last.get('unready') and time.time() - last.get('at', 0) < SIGNIN_SECONDS:  # Orchestra is off: not every check
        return []
    for key, a in todo:
        starter(a['policy'], key)
        return [(a['policy'], key)]
    return []


# ---------- finding people for a policy's authors ----------

PEOPLE_QUERY = '''query($q: String!) {
  search(query: $q, type: USER, first: 8) { nodes { ... on User { login name%s } } }
}'''


def find_people(q: str, by: str = 'user', hosts=None, runner=forge.run_cli) -> dict:
    """People on GitHub and GitLab matching q, by user name or by email, for a policy's Authors. hosts: the forge
    hosts of the policy's repositories (github.com when none). Uses your gh/glab sign-in or saved token. Returns
    the matches, and per host why it couldn't be searched."""
    q = (q or '').strip()
    if by not in ('user', 'email'):
        raise ValueError('by is user or email')
    if len(q) < 2 or len(q) > 100:
        return {'people': [], 'errors': []}
    hosts = [h for h in dict.fromkeys(hosts or []) if isinstance(h, str) and h] or ['github.com']
    from . import inbox
    gitlabs = {h for _, h in inbox.sources()}
    people, errors = [], []
    for host in hosts[:5]:
        try:
            if host == 'github.com':
                term = f'{q} in:email' if by == 'email' else f'{q} in:login in:name'

                def ask(fields):
                    return json.loads(forge._call(runner, ['gh', 'api', 'graphql', '-f', f'query={PEOPLE_QUERY % fields}', '-f', f'q={term}'], None) or '{}')
                try:
                    data = ask(' email')
                except forge.ForgeError as e:
                    if 'scope' not in str(e):
                        raise
                    data = ask('')  # without the user:email scope GitHub hides emails, but still finds people by them
                whole = q.lower() if EMAIL.match(q) else ''
                for n in (((data.get('data') or {}).get('search') or {}).get('nodes') or []):
                    if n and n.get('login'):
                        people.append({'host': host, 'login': n['login'], 'name': n.get('name') or '',
                                       'email': (n.get('email') or whole or '').lower()})
            elif host in gitlabs or host.startswith('gitlab.'):
                from urllib.parse import quote
                rows = json.loads(forge._call(runner, ['glab', 'api', '--hostname', host, f'users?search={quote(q)}&per_page=8'], None) or '[]')
                for u in rows:
                    if u.get('username'):
                        people.append({'host': host, 'login': u['username'], 'name': u.get('name') or '',
                                       'email': (u.get('public_email') or u.get('email') or '').lower()})
            else:
                errors.append(f'{host}: not a forge Foundry knows; add a self-hosted GitLab in Settings')
        except (forge.ForgeError, ValueError) as e:
            errors.append(f'{host}: {e}')
    if by == 'email':  # only people whose email the forge shows can be matched by email
        people = [x for x in people if x['email']]
    return {'people': people[:16], 'errors': errors}
