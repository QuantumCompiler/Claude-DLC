"""The app's Try an app: start and stop the QA tester, what it is doing, and its runs.

A request names a project by the id the library knows it by and a run by its folder's name: no path from a request is
used as a path. A run is `qa.py _tester` in a process of its own (`qa_core/background.py`), which holds a lock for as
long as it lives, so there is never a second one. What is read from disk is data."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from qa_core import QaError, axe, background, careful, config, library, record, smoke, source, tester

from . import qa_tests

CLI = Path(__file__).resolve().parent.parent / 'qa.py'
RUN = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}')
SHOT = re.compile(r'screen-\d{3,5}\.jpg')
MAX_SHOT = 16 << 20
LISTED = 50
YES = ('run', 'network')
ASKS = {'asked': 'run', 'allow_network': 'network'}
NOTICE = ('The tester uses only a guard tool, with no shell and no file access. It never buys (except buttons you list '
          'as play money), deletes, sends, shares, calls, cancels what you have or signs out. The guard matches words, '
          'so a button named only by a picture or in another language can get through. It uses your Claude plan.')
_guard = threading.Lock()
_asked = {}  # project id -> {'sha', 'lines': the questions shown}: what the user may answer yes to, and about what


def _json(file: Path) -> dict:
    return background.read(file)


# --- the projects

def _folders(cwd) -> dict:
    """`{id: root}`: the project Foundry was opened from, and the ones it has run QA in."""
    found = {}
    seen = [Path(cwd)] if cwd else []
    for id in qa_tests._ids():
        seen += qa_tests._candidates(id)
    for root in _listed(record.qa_dir() / 'consent.json'):
        seen.append(Path(root))
    for shared in _listed(record.qa_dir() / 'consent-repos.json'):
        if Path(shared).name == '.git':
            seen.append(Path(shared).parent)
    for folder in dict.fromkeys(seen):
        if not folder.is_absolute() or not folder.is_dir():
            continue
        try:
            root = library._root(folder)
            found.setdefault(library._id(root), root)
        except (QaError, OSError, subprocess.SubprocessError):
            continue
    return found


def _listed(file: Path) -> list:
    try:
        data = json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return []
    return [x for x in data if isinstance(x, str)] if isinstance(data, list) else []


def projects(cwd) -> dict:
    found = [{'id': id, 'name': root.name, 'folder': str(root)} for id, root in _folders(cwd).items()]
    return {'projects': found, 'notice': NOTICE}


# --- one run at a time

def _lock() -> int | None:
    fd = os.open(record.qa_dir() / 'page-tester.lock', os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def going() -> bool:
    """Whether a run started here is alive."""
    fd = _lock()
    if fd is None:
        return True
    os.close(fd)
    return False


def _account(account) -> list | None:
    if not account:
        return None
    if not (isinstance(account, dict) and account.get('made_for_this') is True):
        raise ValueError('only a test account you made for this: say so, or leave the account out')
    pair = [account.get('email'), account.get('password')]
    if not all(isinstance(x, str) and 0 < len(x) <= 200 and x.isprintable() for x in pair):
        raise ValueError('give both the email and the password of the test account, or neither')
    return pair


def start(cwd, project, request, yes=(), account=None) -> dict:
    """Starts a tester run, or answers `{'status': 'ask'}` with what the user has to say yes to first."""
    root = _folders(cwd).get(project) if isinstance(project, str) else None
    if root is None:
        raise ValueError('there is no such project here: open Foundry from it with /foundry:info open')
    if not isinstance(request, str) or not request.strip() or len(request) > 600:
        raise ValueError('say what to try, in 600 characters at most, or "test it"')
    if not isinstance(yes, (list, tuple)) or not all(y in YES for y in yes):
        raise ValueError('yes names what was asked: run, network')
    pair = _account(account)
    with _guard:
        if going():
            raise ValueError('the tester is running already: stop it, or wait for it to end')
        known = _asked.get(project) or {'sha': None, 'lines': {}}
        if not set(yes) <= set(known['lines']):
            raise ValueError('nothing asked for that yes: press Start again and answer what it asks')
        why = smoke.why_not(axe.state())
        if why:
            raise ValueError(why)
        binary = os.environ.get('FOUNDRY_QA_CLAUDE_BIN') or shutil.which('claude')
        if not binary:
            raise ValueError('Claude Code (`claude`) was not found, so the tester cannot run')
        cfg = config.load(root, None)
        sha = source.resolve(root, 'HEAD')
        # a yes is for what was shown: a new commit, or another list of buttons, is asked about again
        if yes and (known['sha'] != sha or 'run' in yes
                    and tester.ask_first(root, cfg, sha, False, True) != ('asked', known['lines']['run'])):
            yes, known = (), {'sha': sha, 'lines': {}}
        question = tester.ask_first(root, cfg, sha, 'run' in yes, 'network' in yes)
        if question:
            ask = ASKS[question[0]]
            _asked[project] = {'sha': sha, 'lines': {**{y: known['lines'][y] for y in yes}, ask: question[1]}}
            return {'status': 'ask', 'ask': ask, 'line': question[1]}
        allow = careful.allowance(cfg.allow_taps)[0]
        tied = careful.questions(cfg.allow_questions, allow)[0]
        fd = _lock()
        if fd is None or qa_tests.going() or qa_tests._other_run():
            if fd is not None:
                os.close(fd)
            raise ValueError('a QA run is already going: wait for it to end')
        try:
            _asked.pop(project, None)
            runs = record.private_dir(record.qa_dir() / 'tester-app')
            for old in runs.iterdir():  # only the last run's folder is kept; its report is elsewhere
                shutil.rmtree(old, ignore_errors=True)
            work = record.private_dir(runs / secrets.token_hex(8))
            background.write(work / 'spec.json', {
                'project': str(root), 'request': request.strip(), 'commit': sha, 'asked': 'run' in yes,
                'allow_network': 'network' in yes, 'account': pair, 'budget': float(cfg.max_usd),
                'allow': list(allow), 'questions': dict(tied)})
            background.write(record.qa_dir() / 'page-tester.json', {
                'project': project, 'name': root.name, 'request': request.strip(), 'started': time.time(),
                'work': work.name})
            with open(work / 'runner.err', 'wb') as err:
                os.chmod(err.name, 0o600)
                # the lock goes to the child, which holds it until it ends, however it ends
                child = subprocess.Popen(
                    [sys.executable, str(CLI), '_tester', str(work)], cwd=str(root), stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=err, pass_fds=(fd,), start_new_session=True,
                    env=os.environ | {'FOUNDRY_QA_CLAUDE_BIN': binary})
            threading.Thread(target=child.wait, daemon=True).start()
        finally:
            os.close(fd)
    return {'status': 'started'}


def _work(state: dict) -> Path | None:
    name = state.get('work')
    if not isinstance(name, str) or not re.fullmatch(r'[0-9a-f]{16}', name):
        return None
    return record.qa_dir() / 'tester-app' / name


def state() -> dict:
    """The page's last run: going, or how it ended. `{'run': None}` before the first."""
    with _guard:
        saved = _json(record.qa_dir() / 'page-tester.json')
        work = _work(saved)
        if work is None:
            return {'run': None}
        running = going()
        live = _json(work / 'live.json')
        end = None
        if not running:
            end = _json(work / 'end.json')
            if not end:  # the run died: nothing said how it ended, and a simulator may be left
                try:
                    tail = (work / 'runner.err').read_text(encoding='utf-8', errors='replace')[-400:].strip()
                except OSError:
                    tail = ''
                end = {'status': 'could not run', 'reason': 'the run died' + (f': {tail}' if tail else '')}
                (work / 'spec.json').unlink(missing_ok=True)  # it may hold the test account
                background.end_orphan(work)
                record.sweep()
                with contextlib.suppress(OSError):
                    background.write(work / 'end.json', end)
    out = Path(live['out']).name if isinstance(live.get('out'), str) else None
    return {'run': {
        'project': saved.get('project'), 'name': saved.get('name'), 'request': saved.get('request'),
        'started': saved.get('started'), 'running': running,
        'stopping': running and (work / 'stop').exists(),
        'phase': live.get('phase') if running else 'ended',
        'steps': live.get('steps') or 0, 'log': live.get('log') or [], 'problems': live.get('problems') or [],
        'untried': live.get('untried') or 0, 'limit': live.get('limit'),
        'screenshot': live.get('screenshot'), 'report': out if out and RUN.fullmatch(out) else None,
        'end': end and {'status': end.get('status'), 'reason': end.get('reason') or live.get('error')}}}


def stop() -> dict:
    with _guard:
        work = _work(_json(record.qa_dir() / 'page-tester.json'))
        if work is None or not going():
            raise ValueError('the tester is not running')
        (work / 'stop').touch()  # the run sees it, deletes its simulator and writes its report
    return state()


# --- the runs

def _folder(run_id) -> Path:
    """The report folder of a tester run. ValueError for anything else."""
    if not isinstance(run_id, str) or not RUN.fullmatch(run_id) or '..' in run_id:
        raise ValueError('that is not a run')
    reports = os.path.realpath(record.qa_dir() / 'reports')
    folder = os.path.join(reports, run_id)
    if os.path.realpath(folder) != folder or not os.path.isdir(folder):
        raise ValueError('there is no such tester run')
    return Path(folder)


def _summary(folder: Path) -> dict | None:
    file = folder / 'tester.json'
    if file.is_symlink():
        return None
    data = _json(file)
    return data if data.get('format') == 'foundry-qa-tester' else None


def listing() -> dict:
    found = []
    with contextlib.suppress(OSError):
        files = [(f.stat().st_mtime, f.parent) for f in (record.qa_dir() / 'reports').glob('*/tester.json')]
        for when, folder in sorted(files, reverse=True)[:LISTED]:
            data = _summary(folder)
            if data and RUN.fullmatch(folder.name):
                problems = [p for p in data.get('problems') or [] if isinstance(p, dict) and p.get('kind') != 'untried']
                found.append({'id': folder.name, 'when': when, 'problems': len(problems),
                              **{k: data.get(k) for k in ('project', 'request', 'ended', 'steps', 'minutes')}})
    return {'runs': found}


def detail(run_id) -> dict:
    data = _summary(_folder(run_id))
    if data is None:
        raise ValueError('there is no such tester run')
    return data | {'id': run_id}


def shot(run_id, name) -> bytes:
    folder = _folder(run_id)
    if not isinstance(name, str) or not SHOT.fullmatch(name):
        raise ValueError('that is not a screenshot')
    file = folder / name
    if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_SHOT:
        raise ValueError('there is no such screenshot')
    return file.read_bytes()
