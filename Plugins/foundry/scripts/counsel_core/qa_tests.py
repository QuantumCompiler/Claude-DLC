"""The saved QA tests of every project, for the app's Tests page, and Run, Remove and Bring back on them.

A request names a project by the id of its test folders and a ticket by a name the library lists: no path from a
request is used as a path. A run is `qa.py tests run` in a process of its own, which replays and calls no model; it
holds a lock for as long as it lives, so there is never a second one. What is read from disk is data."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from qa_core import QaError, library, problems, record, replay, source

CLI = Path(__file__).resolve().parent.parent / 'qa.py'
ID = re.compile(r'[0-9a-f]{16}')
MAX_SHOT = 32 << 20
YES = {'run': '--asked', 'network': '--allow-network'}
SECRET_FIELD = re.compile(r'pass|secret|token|key|\bpin\b|code', re.I)
_guard = threading.Lock()


def _json(file: Path, default=None):
    try:
        return json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return default


# --- the projects

def _ids() -> list:
    found = set()
    for kind in ('replays', 'screens', 'problems'):
        with contextlib.suppress(OSError):
            found |= {d.name for d in (record.qa_dir() / kind).iterdir() if d.is_dir() and ID.fullmatch(d.name)}
    # a clone with only the project's tests has no folder of its own yet
    found |= {f.stem for f in (record.qa_dir() / 'projects').glob('*.json') if ID.fullmatch(f.stem)}
    return sorted(found)


def _candidates(id: str) -> list:
    """Folders that may be the project of this id, the main checkout first; nothing is run in them yet."""
    found = []
    note = _json(record.qa_dir() / 'projects' / f'{id}.json')
    shared = []
    if isinstance(note, dict):
        if isinstance(note.get('common'), str):
            shared.append(Path(note['common']))
        if isinstance(note.get('root'), str):
            found.append(Path(note['root']))
    consented = _json(record.qa_dir() / 'consent-repos.json', [])
    shared += [Path(s) for s in consented if isinstance(s, str) and replay.digest(s)[:16] == id]
    found = [s.parent for s in shared if s.name == '.git'] + found
    for root in _json(record.qa_dir() / 'consent.json', []):
        if isinstance(root, str):
            found.append(Path(root))
    return list(dict.fromkeys(p for p in found if p.is_absolute()))


def _project(id: str) -> tuple:
    """`(root or None, the folder it is or was at or None)` of a project id."""
    seen = _candidates(id)
    for folder in seen:
        if folder.is_dir():
            try:
                root = library._root(folder)
                if library._id(root) == id:
                    return root, str(root)
            except (QaError, OSError, subprocess.SubprocessError):
                continue
    note = _json(record.qa_dir() / 'projects' / f'{id}.json')
    was = note.get('root') if isinstance(note, dict) else None
    if not was:
        was = next((str(p) for p in seen if replay.digest(str(p / '.git'))[:16] == id), None)
    return None, was if isinstance(was, str) else None


def _removed(root) -> list:
    """The tickets whose tests were removed and can be brought back."""
    folder = library._removed(root)
    here = set(library._own_names(root))
    found = set()
    with contextlib.suppress(OSError):
        for d in folder.iterdir():
            key, mark, number = d.name.rpartition('~')
            if mark and number.isdigit() and library.NAME.fullmatch(key) and key not in here and any(d.iterdir()):
                found.add(key)
    return sorted(found)


# --- in plain words

def _named(sel) -> str:
    if not isinstance(sel, dict):
        return 'something'
    label = sel.get('label') or sel.get('id') or '?'
    kind = {'Button': 'button', 'TextField': 'field', 'SecureTextField': 'field', 'Link': 'link', 'Heading': 'heading',
            'StaticText': 'text', 'Switch': 'switch', 'Cell': 'row'}.get(sel.get('type'))
    return f'the {kind} “{label}”' if kind else f'“{label}”'


def _step(step) -> str:
    if isinstance(step, dict):
        if 'tap' in step:
            return f'Tap {_named(step["tap"])}'
        typed = step.get('type')
        if isinstance(typed, dict):
            into = typed.get('into')
            hidden = isinstance(into, dict) and (into.get('type') == 'SecureTextField' or SECRET_FIELD.search(
                f'{into.get("label", "")} {into.get("id", "")}'))
            said = 'a hidden value' if hidden else f'“{typed.get("text", "")}”'
            return f'Type {said} into {_named(into)}'
        if step.get('swipe') in library.drive.DIRECTIONS:
            return f'Swipe {step["swipe"]}'
    return 'A step this page cannot put into words'


def _seen(obs) -> str:
    if isinstance(obs, dict):
        if 'visible' in obs:
            return f'{_named(obs["visible"])} is on screen'
        if 'gone' in obs:
            return f'{_named(obs["gone"])} is gone'
        if 'equals' in obs:
            return f'{_named(obs.get("value"))} reads “{obs["equals"]}”'
        if 'contains' in obs:
            return f'{_named(obs.get("value"))} contains “{obs["contains"]}”'
        if 'running' in obs:
            return 'the app is running'
        if 'same_screen' in obs:
            return 'the screen is the one it started on'
    return 'something this page cannot put into words'


def _list(value) -> list:
    return value if isinstance(value, list) else []


def words(saved: dict) -> list:
    """The steps of a saved criterion, in the order they are done."""
    out = [_step(s) for s in _list(saved.get('go'))]
    out += [f'Check that {_seen(o)}' for o in _list(saved.get('start'))]
    if saved.get('action') == 'launch':
        out.append('Open the app')
    out += [_step(s) for s in _list(saved.get('action'))]
    out += [f'Expect that {_seen(o)}' for o in _list(saved.get('expect'))]
    return out


def screen_words(test: dict) -> list:
    known = ', '.join(f'{str(p[0]).lower()} “{p[1]}”' for p in _list(test.get('known'))
                      if isinstance(p, list) and len(p) == 2)
    return [_step(s) for s in _list(test.get('way'))] + [f'Check that the screen shows: {known}']


# --- the list

def _shot(root, key: str) -> Path | None:
    """The newest kept screenshot of a ticket's results: a plain .png file under the reports."""
    reports = os.path.realpath(record.qa_dir() / 'reports')
    for result in library.results(root, key):
        name = result.get('shot')
        if not isinstance(name, str) or '\0' in name or not name.endswith('.png'):
            continue
        file = os.path.normpath(os.path.join(reports, name))  # before the checks: `..` must not pass them
        if file.startswith(reports + os.sep) and os.path.realpath(file) == file and os.path.isfile(file):
            return Path(file)
    return None


def _group(kind: str, file, passed: dict) -> dict | None:
    """The tests of one file, for the page; None when there is no file."""
    if file is None or not os.path.lexists(file):
        return None
    out = {'commit': None, 'saved_at': None, 'problem': None, 'tests': [], 'left_out': []}
    try:
        data = replay.peek(file) if kind == library.CRITERIA else library.read_screens(file)
        out['commit'], out['saved_at'] = data['commit'], str(data.get('saved_at') or '') or None
        if kind == library.CRITERIA:
            out['tests'] = [{'id': c['id'], 'text': c['text'], 'steps': words(c),
                             'last_pass': passed['criteria'].get(c['text'])} for c in data['criteria']]
            out['left_out'] = [{k: str(c.get(k) or '') for k in ('id', 'text', 'reason')} for c in data['left_out']]
        else:
            out['tests'] = [{'screen': str(t.get('screen')), 'steps': screen_words(t),
                             'last_pass': passed['screens'].get(str(t.get('screen')))} for t in data['screens']]
    except (QaError, OSError, RecursionError, TypeError, ValueError, KeyError) as e:
        out['problem'] = str(e)
    return out


def _ticket(root, key: str) -> dict:
    results = library.results(root, key)
    passed = library.last_passes(root, key)
    gone = isinstance(root, library.Saved)
    files = library._own(root, key) if gone else library._files(root, key)
    differs = [] if gone else library._differing(root, key)
    out = {'ticket': key, 'shot': _shot(root, key) is not None,
           'criteria': _group(library.CRITERIA, files[library.CRITERIA], passed),
           'screens': _group(library.SCREENS, files[library.SCREENS], passed),
           'mine': any(os.path.lexists(f) for f in library._own(root, key).values()),
           'from_project': not gone and library.unrun(root, key),
           'differs': bool(differs), 'use': library.choice(root, key) if differs else None, 'other': None,
           'last': {k: results[0].get(k) for k in ('when', 'commit', 'kind', 'status', 'pass', 'fail',
                                                   'could_not_check', 'screens')} if results else None}
    if differs:  # both are shown: the one not in use beside the one that is
        copies, spare = library._copies(root, key), 0 if out['use'] == 'project' else 1
        out['other'] = {name: _group(kind, copies[kind][spare], passed) if kind in differs else None
                        for name, kind in (('criteria', library.CRITERIA), ('screens', library.SCREENS))}
    return out


def _saved_problems(root) -> list:
    """The tester's problems saved as tests, without their file paths."""
    return [{k: p.get(k) for k in ('name', 'title', 'source', 'expects', 'steps', 'commit', 'saved_at', 'problem')}
            | {'last': {k: p['last'].get(k) for k in ('when', 'status', 'reason')} if p.get('last') else None}
            for p in problems.listing(root)]


def projects() -> dict:
    found, means = [], 'passing means only that the screen could be reached and showed its known elements'

    for id in _ids():
        root, was = _project(id)
        name = root.name if root else Path(was).name if was else 'A project Foundry can’t find'
        where = root or library.Saved(id, name)
        entry = {'id': id, 'name': name, 'folder': was, 'gone': root is None, 'tickets': [], 'removed': [],
                 'saved_problems': [], 'problem': None}
        try:
            entry['problem'] = library.folder_problem(where)
            entry['tickets'] = [_ticket(where, key) for key in library._names(where)]
            entry['removed'] = _removed(where)
            entry['saved_problems'] = _saved_problems(where)
        except Exception as e:  # one project that cannot be read leaves the others
            entry['problem'] = str(e) or type(e).__name__
        if entry['tickets'] or entry['removed'] or entry['saved_problems'] or entry['problem']:
            found.append(entry)
    found.sort(key=lambda p: (p['gone'], p['name'].lower()))
    with _guard:
        state = run_state()
    return {'projects': found, 'screen_tests_mean': means, 'run': state}


def shot(id: str, ticket: str) -> bytes:
    """The last screenshot of a ticket. ValueError when there is none."""
    entry = _known(id)[0]
    if ticket not in library._names(entry):
        raise ValueError('there are no saved tests of this ticket')
    file = _shot(entry, ticket)
    if file is None or file.stat().st_size > MAX_SHOT:
        raise ValueError('there is no screenshot of this ticket')
    return file.read_bytes()


def _known(id) -> tuple:
    """`(where, root or None)` of a project id the library has folders for."""
    if not isinstance(id, str) or id not in _ids():
        raise ValueError('there is no such project with saved tests')
    root, was = _project(id)
    return root or library.Saved(id, Path(was).name if was else 'unknown'), root


def _here(id) -> Path:
    root = _known(id)[1]
    if root is None:
        raise ValueError('the project’s folder is gone, so nothing can be done with its tests from here')
    return root


# --- one run at a time

def _lock() -> int | None:
    """The page's run lock, or None while a run holds it."""
    fd = os.open(record.qa_dir() / 'page-run.lock', os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def going() -> bool:
    """Whether a run started on the Tests page is alive."""
    fd = _lock()
    if fd is None:
        return True
    os.close(fd)
    return False


def _other_run() -> bool:
    """Whether a QA run started elsewhere (a terminal, a session) is alive: it holds its own lock."""
    for file in record.runs_dir().glob('*.lock'):
        if record.RUN_ID.fullmatch(file.stem):
            fd = record.lock(file.stem)
            if fd is None:
                return True
            os.close(fd)
    return False


def _outcome() -> dict:
    """What the ended run printed."""
    try:
        data = json.loads((record.qa_dir() / 'page-run.out').read_text(encoding='utf-8'))
        status = data['status']
    except (OSError, ValueError, KeyError, TypeError):
        try:
            tail = (record.qa_dir() / 'page-run.err').read_text(encoding='utf-8', errors='replace')[-600:].strip()
        except OSError:
            tail = ''
        return {'status': 'could not check', 'reason': 'the run ended without saying why'
                + (f': {tail}' if tail else '')}
    out = {'status': status, 'reason': data.get('reason'), 'ask': data.get('ask'), 'line': data.get('line'),
           'tickets': [{k: t.get(k) for k in ('ticket', 'status', 'reason', 'criteria', 'screens')}
                       for t in _list(data.get('tickets')) if isinstance(t, dict)],
           'problems': [{k: p.get(k) for k in ('name', 'title', 'status', 'reason')}
                        for p in _list(data.get('problems')) if isinstance(p, dict)]}
    return out


def run_state() -> dict | None:
    """The page's last run: going, or how it ended. None before the first."""
    state = _json(record.qa_dir() / 'page-run.json')
    if not isinstance(state, dict):
        return None
    fd = _lock()
    if fd is None:
        return state | {'running': True, 'result': None}
    os.close(fd)
    return state | {'running': False, 'result': _outcome()}


def run(id: str, ticket: str, yes=()) -> dict:
    """Starts `qa tests run` for one ticket, 'all' tickets, one saved problem or `problems` of a project. `yes`: what the user said yes to on the page, which
    must be what the last try of this same run asked."""
    root = _here(id)
    names = library._names(root)
    saved = [p['name'] for p in problems.listing(root)]
    names += [*saved, problems.ALL] if saved else []
    if not (ticket in names or ticket == 'all' and len(names) > (len(saved) + 1 if saved else 0)):
        raise ValueError('there are no saved tests of this ticket')
    if not isinstance(yes, (list, tuple)) or not all(isinstance(y, str) and y in YES for y in yes):
        raise ValueError('yes names what was asked: run, network')
    with _guard:
        before = run_state()
        allowed = set()
        if before and not before['running'] and (before.get('project'), before.get('ticket')) == (id, ticket):
            asked = before['result'].get('ask')
            if before['result'].get('status') == 'ask':
                allowed = set(before.get('yes') or []) | {asked}
        if not set(yes) <= allowed:
            raise ValueError('nothing asked for that yes: press Run again and answer what it asks')
        from . import qa_tester  # which reads this module
        fd = _lock()
        if fd is None or qa_tester.going() or _other_run():
            if fd is not None:
                os.close(fd)
            raise ValueError('a QA run is already going: wait for it to end')
        try:
            state = {'project': id, 'ticket': ticket, 'yes': list(yes), 'started': time.time()}
            replay._write(record.qa_dir() / 'page-run.json', state)
            flags = [YES[y] for y in yes]
            with open(record.qa_dir() / 'page-run.out', 'wb') as out, open(record.qa_dir() / 'page-run.err', 'wb') as err:
                os.chmod(out.name, 0o600)
                os.chmod(err.name, 0o600)
                # the lock goes to the child, which holds it until it ends, however it ends
                child = subprocess.Popen(
                    [sys.executable, str(CLI), 'tests', '--project', str(root), *flags, '--', 'run', ticket],
                    stdin=subprocess.DEVNULL, stdout=out, stderr=err, pass_fds=(fd,), start_new_session=True)
            threading.Thread(target=child.wait, daemon=True).start()  # no zombie is left
        finally:
            os.close(fd)
    return state | {'running': True, 'result': None}


@contextlib.contextmanager
def _idle():
    """No run is going while the block runs, and none can start."""
    with _guard:
        fd = _lock()
        if fd is None:
            raise ValueError('a QA run is going: wait for it to end')
        try:
            if _other_run():
                raise ValueError('a QA run is going: wait for it to end')
            yield
        finally:
            os.close(fd)


def save(id: str, ticket: str, yes: bool = False, seen=None) -> dict:
    """Shows what saving into the project would write; with a yes for what was shown, writes it."""
    root = _here(id)
    if ticket != 'all' and ticket not in library._own_names(root):
        raise ValueError('there are no saved tests of this ticket of your own')
    if yes is True and not isinstance(seen, str):
        raise ValueError('look at the files first')
    with _idle():
        return library.save(root, ticket, asked=yes is True, seen=seen if yes is True else None)


def use(id: str, ticket: str, copy) -> dict:
    root = _here(id)
    if ticket not in library._names(root):
        raise ValueError('there are no saved tests of this ticket')
    with _idle():
        return library.use(root, ticket, copy)


def remove(id: str, ticket: str, yes: bool = False) -> dict:
    root = _here(id)
    if ticket not in library._own_names(root):
        raise ValueError('there are no saved tests of this ticket')
    with _idle():
        out = library.remove(root, ticket, asked=yes is True)
    return {k: out.get(k) for k in ('status', 'line', 'removed')}


def back(id: str, ticket: str) -> dict:
    root = _here(id)
    if ticket not in _removed(root):
        raise ValueError('there is nothing of this ticket to bring back')
    with _idle():
        out = library.back(root, ticket)
    return {k: out.get(k) for k in ('status', 'restored')}
