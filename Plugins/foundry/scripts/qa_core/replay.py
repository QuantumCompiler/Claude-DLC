"""The replay file of a ticket: what a good run did and expected, to be run again with no model. It is kept in Foundry's
data folder, never in the project.

A good run is one that went to its end with no failed criterion and at least one that can be saved. Only a criterion
that passed, with no step by position, is saved; every other one is named in `left_out`, so a replay cannot pass it.
Any other run leaves an earlier file as it is. A new good run keeps the version before it (`library.back`).

A file that is read back is data from disk: it must be whole and of this ticket, and each criterion in it goes through
the guards again before anything of it runs."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import QaError, drive, plan, record, source, verdict

FORMAT, VERSION = 'foundry-qa-replay', 1
KEYS = ('id', 'text', 'go', 'start', 'action', 'screen', 'expect')  # what `observe.criterion` needs to do it again
# which observations stood for the first screen: the guards need to know, since their labels are not the criterion's
MARKS = 'first_screen'
BY_POSITION = 'a step can only be done by position'
NO_FILE = 'there is no replay file of this ticket: a good `qa` run saves one'
BAD_FORM = 'the replay file does not have the form of one'


def digest(value) -> str:
    """The SHA-256 of a JSON value, however it was laid out."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(text.encode('utf-8', 'surrogatepass')).hexdigest()


def _ticket_key(root: Path, ticket: Path) -> str:
    """The number of a ticket of the project's queue, else a name made from where the file is. The same in every
    worktree of the project."""
    ticket = ticket.resolve()
    inside = ticket.relative_to(root) if ticket.is_relative_to(root) else ticket
    if inside.parent.as_posix() in ('docs/queue/tickets', 'tickets') and re.fullmatch(r'[0-9]+', inside.stem):
        return str(int(inside.stem))
    stem = re.sub(r'[^A-Za-z0-9_-]', '-', inside.stem)[:40]
    return f'{stem}-{digest(inside.as_posix())[:12]}'


def file_for(root, ticket) -> Path:
    """Where the replay file of this project's ticket is. `ticket` is the ticket's file."""
    root = Path(root).resolve()
    project = digest(str(source.common_dir(root)))[:16]
    return record.qa_dir() / 'replays' / project / f'{_ticket_key(root, Path(ticket))}.json'


def _by_position(entry) -> bool:
    for name in ('go', 'action'):
        steps = (entry or {}).get(name)
        if isinstance(steps, list) and any(isinstance(s, dict) and 'tap_at' in s for s in steps):
            return True
    return False


def _marks(planned) -> dict:
    """Where the planner's entry said `first_screen`."""
    planned, marks = planned or {}, {}
    for name in ('start', 'expect'):
        places = [i for i, o in enumerate(planned.get(name) or []) if o == plan.FIRST]
        if places:
            marks[name] = places
    if planned.get('screen') == plan.FIRST:
        marks['screen'] = True
    return marks


def _restored(entry: dict, marks) -> dict | None:
    """The entry with `first_screen` where the marks say, as the planner wrote it; None when the marks cannot be."""
    if marks is None:
        return entry
    if not isinstance(marks, dict) or not set(marks) <= {'start', 'screen', 'expect'}:
        return None
    out = copy.deepcopy(entry)

    def stood(obs, kind) -> bool:  # the forms `plan.first_screen` puts there
        if isinstance(obs, dict) and set(obs) == {'same_screen'}:
            return True  # `verdict.problems` holds it to its form
        return (isinstance(obs, dict) and set(obs) == {'visible'} and isinstance(obs['visible'], dict)
                and obs['visible'].get('type') == kind)

    for name, places in marks.items():
        if name == 'screen':
            if places is not True or not stood(out.get(name), 'Heading'):
                return None
            out[name] = dict(plan.FIRST)
            continue
        values, kind = out.get(name), 'Button' if name == 'expect' else 'Heading'
        if not (isinstance(values, list) and isinstance(places, list)
                and all(type(i) is int and 0 <= i < len(values) and stood(values[i], kind) for i in places)):
            return None
        for i in places:
            values[i] = dict(plan.FIRST)
    return out


def refused(saved: dict, max_steps: int) -> str | None:
    """Why a saved criterion must not be run, or None: the guards of a planned one, and the driver's for the way."""
    if plan.VISUAL.search(saved['text']):
        return 'only looking can settle this criterion'
    unknown = [k for k in saved if k not in (*KEYS, MARKS)]
    if unknown:
        return f'it has a key it must not: {unknown[0][:40]!r}'
    entry = _restored({k: v for k, v in saved.items() if k not in ('go', MARKS)}, saved.get(MARKS))
    if entry is None:
        return 'its first screen marks have a form they must not'
    why = plan.guard(entry)
    if why:
        return why
    go = saved.get('go', [])
    if not isinstance(go, list) or len(go) > max_steps:
        return f'the way to its screen is not a list of at most {max_steps} steps'
    if not all(drive.may_take(step, entry.get('action')) for step in go):
        return 'the way to its screen has a step the driver may not take'
    return None


def run_plan(saved: dict) -> dict:
    """What the runner and the verdicts get of a saved criterion that was not refused."""
    return {'go': []} | copy.deepcopy({k: saved[k] for k in verdict.PLAN_KEYS if k in saved})


def peek(file: Path) -> dict:
    """A replay file as it is on disk, whole, unchanged and of the form of one; whose ticket it is, it does not ask."""
    try:
        if file.is_symlink():
            raise QaError('the replay file is a link')
        data = json.loads(file.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise QaError(NO_FILE) from None
    except (OSError, ValueError, RecursionError) as e:
        raise QaError(f'the replay file could not be read: {e}') from None
    if not isinstance(data, dict) or data.get('format') != FORMAT:
        raise QaError(BAD_FORM)
    if type(data.get('version')) is not int or data['version'] != VERSION:
        raise QaError(f'the replay file is of another version than {VERSION}: run `qa` to save a new one')
    try:
        whole = data.pop('sha256', None) == digest(data)
    except RecursionError:
        raise QaError(BAD_FORM) from None
    if not whole:
        raise QaError('the replay file was changed or is damaged: its sha256 does not match')
    saved, left_out = data.get('criteria'), data.get('left_out')
    if not (isinstance(saved, list) and saved and isinstance(left_out, list)
            and all(isinstance(data.get(k), str) and data[k] for k in ('bundle_id', 'commit'))
            and all(isinstance(e, dict) and isinstance(e.get('id'), str) and isinstance(e.get('text'), str)
                    for e in saved + left_out)
            and all(isinstance(e.get('reason'), str) for e in left_out)):
        raise QaError(BAD_FORM)
    return data


def load(root, ticket, words: list, file: Path | None = None) -> dict:
    """The replay file of this ticket as `{file, bundle_id, commit, saved: {id: entry}, left_out: {id: reason}}`. A
    file that is missing, damaged, changed, of another version or of other criteria than `words` is a QaError.
    `file`: the copy that counts, when the project has one (`library._files`)."""
    file = file or file_for(root, ticket)
    data = peek(file)
    if data.get('criteria_sha256') != digest(words):
        raise QaError("the ticket's criteria changed since the replay file was saved: run `qa` to save a new one")
    saved, left_out = data['criteria'], data['left_out']
    # every criterion of the ticket is in one of the two lists, once: none can drop out of a replay unseen
    wanted = {f'c{n:02d}': text for n, text in enumerate(words, 1)}
    found = saved + left_out
    if sorted(e['id'] for e in found) != sorted(wanted) or any(e.get('text') != wanted[e['id']] for e in found):
        raise QaError("the replay file does not name each of the ticket's criteria once")
    return {'file': str(file), 'bundle_id': data['bundle_id'], 'commit': data['commit'],
            'saved': {e['id']: e for e in saved}, 'left_out': {e['id']: e['reason'] for e in left_out}}


def _write_bytes(file: Path, data: bytes) -> None:
    """A file only you can read, whole or not at all."""
    record.private_dir(file.parent.parent)
    record.private_dir(file.parent)
    temporary = file.with_name(f'{file.name}.{secrets.token_hex(4)}.tmp')
    try:
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
            f.write(data)
        os.replace(temporary, file)
    finally:
        temporary.unlink(missing_ok=True)


def _write(file: Path, data) -> None:
    _write_bytes(file, json.dumps(data, indent=2).encode('ascii'))


def previous_of(file: Path) -> Path:
    """Where the version before a test file is kept."""
    return file.parent / 'previous' / file.name


def keep_previous(file: Path) -> None:
    """Before `file` is written anew: it becomes the previous version, and the one that was that is moved to `older`."""
    if not file.is_file():
        return
    previous = previous_of(file)
    if previous.is_file():
        older = file.parent / 'older'
        record.private_dir(older)
        os.replace(previous, older / f'{file.stem}~{time.time_ns()}.json')
    _write_bytes(previous, file.read_bytes())


def ticket_name(root: Path, ticket) -> str:
    """The ticket's file as a test file keeps it: from the project's folder, when it is in it."""
    root, ticket = Path(root).resolve(), Path(ticket).resolve()
    return (ticket.relative_to(root) if ticket.is_relative_to(root) else ticket).as_posix()


def save(result: dict, root, ticket, words: list, bundle: str | None, planned: dict, ran: dict) -> dict:
    """Writes the replay file of a run when it is a good one. `planned` and `ran` are the plans by criterion id: as the
    planner wrote them, and as they were run. Returns `{file, saved, left_out, why}`; `file` is None when nothing was
    written, and `why` then says why."""
    saved, left_out = [], []
    for entry in result['criteria']:
        taken = ran.get(entry['id'])
        if _by_position(taken) or _by_position(planned.get(entry['id'])):
            why = BY_POSITION
        elif entry['verdict'] != verdict.PASS:
            why = f'its verdict was {entry["verdict"]}'
        elif not taken:
            why = 'there is no plan of it to run again'
        else:
            marks = _marks(planned.get(entry['id']))
            saved.append({k: taken[k] for k in KEYS if k in taken} | {'id': entry['id'], 'text': entry['text']}
                         | ({MARKS: marks} if marks else {}))
            continue
        left_out.append({'id': entry['id'], 'text': entry['text'], 'reason': why})

    out = {'file': None, 'saved': [], 'left_out': [{k: e[k] for k in ('id', 'reason')} for e in left_out],
           'why': None}
    if result['reason']:
        out['why'] = 'the run did not go to its end'
    elif any(entry['verdict'] == verdict.FAIL for entry in result['criteria']):
        out['why'] = 'a criterion failed'
    elif not saved:
        out['why'] = 'no criterion can be saved'
    elif not bundle:
        out['why'] = 'the app is not known'
    if out['why']:
        return out

    data = {'format': FORMAT, 'version': VERSION, 'bundle_id': bundle, 'commit': result['commit'],
            'criteria_sha256': digest(words), 'criteria': saved, 'left_out': left_out,
            'ticket': ticket_name(root, ticket), 'saved_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    data['sha256'] = digest(data)  # of all the rest: a file that was changed or damaged does not match
    file = file_for(root, ticket)
    keep_previous(file)
    _write(file, data)
    return out | {'file': str(file), 'saved': [e['id'] for e in saved]}
