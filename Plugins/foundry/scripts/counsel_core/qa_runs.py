"""The QA runs in <data>/qa/reports, for the page server. Read only: nothing here creates, changes or deletes a file
of a run.

A run is one folder holding result.json, report.md and its screenshots. A request names a run by the folder's name
and a screenshot by its file name; neither can reach outside that folder, and no symlink is followed. result.json is
data from a run: its types are checked, and a path in it is only ever turned into a file name of the run's own."""
from __future__ import annotations

import json
import math
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path

from . import paths, qa_words

RUN_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
SHOT = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,120}\.png')
VERDICTS = ('pass', 'fail', 'could not check')
MAX_RESULT = 4 << 20
MAX_SHOT = 32 << 20
STEP_LENGTH = 200


class QaRunError(ValueError):
    """What a request cannot be answered with, and the HTTP status that says so."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class _Damaged(Exception):
    """A result.json that is there and cannot be used."""


def _reports() -> Path:
    return paths.data_dir() / 'qa' / 'reports'


@contextmanager
def _folder(run_id: str):
    """The run's folder, held open, so that what is read is in it. OSError when it is not a real folder."""
    fd = os.open(_reports() / run_id, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def _read(folder: int, name: str, most: int) -> tuple:
    """`(bytes, mtime)` of a regular file directly in the folder. OSError when it is anything else or too large."""
    # O_NONBLOCK: a pipe of that name must not hold the request
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    try:
        about = os.fstat(fd)
        if not stat.S_ISREG(about.st_mode):
            raise OSError(f'{name} is not a file')
        with os.fdopen(fd, 'rb', closefd=False) as f:
            data = f.read(most + 1)
    finally:
        os.close(fd)
    if len(data) > most:
        raise OSError(f'{name} is too large')
    return data, about.st_mtime


def _no_constant(name: str):
    raise ValueError(f'{name} is not JSON')


# What a value in result.json may be. Each returns what the page is given, or raises _Damaged.

def _text(value, what: str, default: str = '') -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise _Damaged(f'{what} is not text')
    return value


def _maybe(value, what: str) -> str | None:
    return None if value is None else _text(value, what)


def _list(value, what: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise _Damaged(f'{what} is not a list')
    return value


def _texts(value, what: str) -> list:
    return [_text(v, what) for v in _list(value, what)]


def _objects(value, what: str) -> list:
    found = _list(value, what)
    if not all(isinstance(v, dict) for v in found):
        raise _Damaged(f'{what} holds something that is not an object')
    return found


def _flag(value, what: str) -> bool | None:
    if value is not None and not isinstance(value, bool):
        raise _Damaged(f'{what} is not true or false')
    return value


def _number(value, what: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise _Damaged(f'{what} is not a number')
    return value


def _shot_name(value, run_id: str) -> str | None:
    """The file name of a screenshot path that points into the run's own folder and at a regular file; else None."""
    if not isinstance(value, str) or '\0' in value or not os.path.isabs(value) or '..' in value.split('/'):
        return None
    path = Path(value)
    if not SHOT.fullmatch(path.name):
        return None
    try:
        own = os.path.realpath(_reports() / run_id)
        if os.path.realpath(path.parent) != own or not stat.S_ISREG(os.lstat(path).st_mode):
            return None
    except (OSError, ValueError):
        return None
    return path.name


def _step(step) -> str:
    """A step in a few words: `tap Go`, `type "milk" into Name`, `swipe up`."""
    if isinstance(step, str):
        return step[:STEP_LENGTH]
    if not isinstance(step, dict):
        raise _Damaged('a step is not an object')

    def named(sel):
        return str(sel.get('label') or sel.get('id')) if isinstance(sel, dict) else '?'

    if 'tap' in step:
        said = f'tap {named(step["tap"])}'
    elif isinstance(step.get('type'), dict):
        said = f'type {json.dumps(step["type"].get("text"), ensure_ascii=False)} into {named(step["type"].get("into"))}'
    elif 'swipe' in step:
        said = f'swipe {step["swipe"]}'
    elif isinstance(step.get('tap_at'), list):
        said = 'tap at ' + ', '.join(map(str, step['tap_at']))
    else:
        said = json.dumps(step, ensure_ascii=False)
    return said[:STEP_LENGTH]


def _criterion(c: dict, run_id: str) -> dict:
    if c.get('verdict') not in VERDICTS:
        raise _Damaged('a criterion has no known verdict')
    observed = c.get('observed')
    if observed is not None and not isinstance(observed, str):
        observed = json.dumps(observed, ensure_ascii=False)
    return {'id': _text(c.get('id'), 'a criterion id'), 'text': _text(c.get('text'), 'a criterion'),
            'verdict': c['verdict'], 'reason': _maybe(c.get('reason'), 'a reason'), 'observed': observed,
            'opinion': _maybe(c.get('opinion'), 'an opinion'),
            'steps': [{'phase': _text(s.get('phase'), 'a phase'), 'step': _step(s.get('step')),
                       'done': bool(_flag(s.get('done'), 'done'))} for s in _objects(c.get('steps'), 'steps')],
            'evidence': [qa_words.criterion(e) for e in _texts(c.get('evidence'), 'evidence')],
            'screenshot': _shot_name(c.get('screenshot'), run_id)}


def _finding(f: dict, run_id: str) -> dict:
    said = {k: _text(f.get(k), f'a finding\'s {k}') for k in ('status', 'level', 'kind', 'screen', 'what', 'evidence')}
    return said | {
        'evidence': qa_words.finding(said['evidence']),
        'variants': _texts(f.get('variants'), 'variants'), 'also': _texts(f.get('also'), 'also'),
        'screenshot': _shot_name(f.get('screenshot'), run_id)} | (
        {'screens': _texts(f['screens'], 'screens')} if f.get('screens') else {})  # only where there are several


def _sweep(value, run_id: str) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _Damaged('the sweep is not an object')
    return {'off': bool(_flag(value.get('off'), 'off')),
            'checked': [{'screen': _text(c.get('screen'), 'a screen'), 'variant': _text(c.get('variant'), 'a variant'),
                         'screenshot': _shot_name(c.get('screenshot'), run_id), 'looked': _flag(c.get('looked'), 'looked')}
                        for c in _objects(value.get('checked'), 'checked')],
            'not_checked': [{'screen': _maybe(n.get('screen'), 'a screen'),
                             'variant': _text(n.get('variant'), 'a variant'), 'reason': _text(n.get('reason'), 'a reason')}
                            for n in _objects(value.get('not_checked'), 'not_checked')]}


def _cost(value) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _Damaged('the cost is not an object')
    return {k: _number(value.get(k), k) for k in ('cap', 'reserve', 'spent')} | {
        'calls': [{'stage': _text(c.get('stage'), 'a stage'), 'error': _maybe(c.get('error'), 'an error')}
                  | {k: _number(c.get(k), k) for k in ('limit', 'cost', 'over')}
                  for c in _objects(value.get('calls'), 'calls')],
        'unknown_cost': bool(_flag(value.get('unknown_cost'), 'unknown_cost')),
        'stopped_at_cap': bool(_flag(value.get('stopped_at_cap'), 'stopped_at_cap'))}


def _replayed(value) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _Damaged('replayed is not an object')
    return {'file': _text(value.get('file'), 'the replay file'), 'commit': _maybe(value.get('commit'), 'its commit')}


def _parse(data: bytes, run_id: str) -> dict:
    """The run as the page is given it, but for `id` and `at`."""
    try:
        r = json.loads(data.decode('utf-8'), parse_constant=_no_constant)
        if not isinstance(r, dict):
            raise _Damaged('result.json is not an object')
        if not isinstance(r.get('status'), str):
            raise _Damaged('result.json has no status')
        return {'ticket': _text(r.get('ticket'), 'the ticket'), 'project': _text(r.get('project'), 'the project'),
                'commit': _maybe(r.get('commit'), 'the commit'), 'status': r['status'],
                'reason': _maybe(r.get('reason'), 'the reason'), 'replayed': _replayed(r.get('replayed')),
                'criteria': [_criterion(c, run_id) for c in _objects(r.get('criteria'), 'criteria')],
                'findings': [_finding(f, run_id) for f in _objects(r.get('findings'), 'findings')],
                'sweep': _sweep(r.get('sweep'), run_id), 'problems': _texts(r.get('problems'), 'problems'),
                'cost': _cost(r.get('cost'))}
    except (ValueError, RecursionError, OverflowError):
        raise _Damaged('result.json is not JSON') from None


def _load(run_id: str) -> dict | None:
    """The run, or None when there is no such run: no real folder of that name, or no result.json in it (a run that
    is still going). Raises _Damaged, with `at` set, for one that cannot be used."""
    at = 0.0
    try:
        with _folder(run_id) as folder:
            at = os.stat('result.json', dir_fd=folder, follow_symlinks=False).st_mtime
            data, at = _read(folder, 'result.json', MAX_RESULT)
        return {'id': run_id, 'at': at} | _parse(data, run_id)
    except FileNotFoundError:
        return None
    except OSError as e:
        try:
            real = stat.S_ISDIR(os.lstat(_reports() / run_id).st_mode)
        except OSError:
            real = False
        if not real:
            return None
        damaged = _Damaged(f'result.json could not be read: {e.strerror or e}')
    except _Damaged as e:
        damaged = e
    damaged.at = at
    raise damaged


def listing() -> dict:
    """`{runs}`, newest first. A damaged run is listed as one."""
    try:
        names = os.listdir(_reports())
    except (FileNotFoundError, NotADirectoryError):
        return {'runs': []}
    found = []
    for name in names:
        if not RUN_ID.fullmatch(name):
            continue
        counts = dict.fromkeys(VERDICTS, 0)
        try:
            run = _load(name)
        except _Damaged as e:
            found.append({'id': name, 'at': e.at, 'ticket': '', 'project': '', 'commit': None, 'status': '',
                          'counts': counts, 'findings': 0, 'damaged': True, 'reason': str(e)})
            continue
        if run is None:
            continue
        for c in run['criteria']:
            counts[c['verdict']] += 1
        found.append({k: run[k] for k in ('id', 'at', 'ticket', 'project', 'commit', 'status', 'reason')}
                     | {'counts': counts, 'findings': len(run['findings']), 'damaged': False})
    return {'runs': sorted(found, key=lambda r: (r['at'], r['id']), reverse=True)}


def _check_id(run_id: str) -> str:
    if not RUN_ID.fullmatch(run_id):
        raise QaRunError(400, 'that is not a QA run id')
    return run_id


def detail(run_id: str) -> dict:
    """One run. QaRunError: 400 for an id that cannot be one, 404 for no such run, 422 for a damaged one."""
    try:
        run = _load(_check_id(run_id))
    except _Damaged as e:
        raise QaRunError(422, f'the QA run {run_id} is damaged: {e}') from None
    if run is None:
        raise QaRunError(404, f'there is no QA run {run_id}')
    return run


def shot(run_id: str, name: str) -> bytes:
    """A screenshot's bytes. QaRunError: 400 for a name that is not a plain .png name, 404 for no such file."""
    _check_id(run_id)
    if not SHOT.fullmatch(name) or '..' in name:
        raise QaRunError(400, 'that is not a screenshot\'s file name')
    try:
        with _folder(run_id) as folder:
            return _read(folder, name, MAX_SHOT)[0]
    except OSError:
        raise QaRunError(404, f'the QA run {run_id} has no screenshot {name}') from None
