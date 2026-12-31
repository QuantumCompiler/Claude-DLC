"""The saved tests of a project: the criterion tests (`replay`'s files), the screen tests, their last results, and
the commands on them (`qa tests`). All of it is in Foundry's data folder. No model is called here.

A screen test is the way to one screen the sweep reached and the elements it is known by. Passing means only that the
screen could be reached and showed them: it is never a criterion passed. It keeps no value of any element, and only
headings, buttons, tabs and links whose words are steady (`steady`); it carries no allowance, launch argument or
environment. What is read back is data from disk and goes through `refused_screen` before anything of it runs.

Nothing here deletes a test: a replaced version and a removed one are moved, and `back` brings them back."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import QaError, drive, findings, observe, record, replay, sim, source, verdict

FORMAT, VERSION = 'foundry-qa-screens', 1
KNOWN = ('Heading', 'Button', findings.TAB, 'Link')
MOST_KNOWN, LONGEST = 12, 40
MOST_STEPS = 60  # a way holds the driver's steps, a criterion's own and a tap of the exploration
KEPT_RESULTS = 10
PASSED = 'the screen was reached and showed its known elements'
OLD = 'test out of date?'
NAME = re.compile(r'[A-Za-z0-9_-]+')
# the files a removal moves, by their names in its folder
CRITERIA, SCREENS = 'replay', 'screens'
NO_TESTS = 'there are no saved tests of this ticket'


def _root(project) -> Path:
    return source.toplevel(Path(project).resolve())


class Saved:
    """A project known only by the id of its test folders: its own folder is gone. Its tests can still be listed."""

    def __init__(self, id: str, name: str):
        self.id, self.name = id, name


def _id(root) -> str:
    if isinstance(root, Saved):
        return root.id
    return replay.digest(str(source.common_dir(root)))[:16]


def _folder(root: Path, kind: str) -> Path:
    """`replays`, `screens` or `results` of this project."""
    return record.qa_dir() / kind / _id(root)


def _files(root: Path, key: str) -> dict:
    return {CRITERIA: _folder(root, 'replays') / f'{key}.json', SCREENS: _folder(root, 'screens') / f'{key}.json'}


def _names(root: Path) -> list:
    """The tickets with a saved test, by the name of their files: older replay files are among them."""
    found = {f.stem for kind in ('replays', 'screens') for f in _folder(root, kind).glob('*.json')
             if NAME.fullmatch(f.stem)}
    return sorted(found, key=lambda n: (not n.isdigit(), int(n) if n.isdigit() else 0, n))


def key_of(root: Path, ticket) -> str:
    """The name of a ticket's files. `ticket` is a number, a name `qa tests` lists, or the ticket's file."""
    text = str(ticket)
    if re.fullmatch(r'[0-9]+', text):
        return str(int(text))
    if NAME.fullmatch(text) and (text in _names(root) or list(_removed(root).glob(f'{text}~*'))):
        return text
    return replay._ticket_key(root, Path(text))


# --- which way, and what a screen is known by

def steady(label) -> bool:
    """Whether a label can be kept: no number (it changes), no address, not long, and not a row of several texts."""
    return (isinstance(label, str) and 0 < len(label.strip()) and len(label) <= LONGEST
            and not any(c.isdigit() for c in label) and '@' not in label and ',' not in label)


def _private(text: str) -> bool:
    """Whether a label of a step may be someone's data or a secret."""
    return '@' in text or len(text) > LONGEST


def way_refused(way) -> str | None:
    """Why a way must not be saved or taken: only swipes and taps by name, and none that may not be undone."""
    if not isinstance(way, list) or len(way) > MOST_STEPS:
        return f'the way to the screen is not a list of at most {MOST_STEPS} steps'
    for step in way:
        if not isinstance(step, dict) or len(step) != 1:
            return 'the way has a step of a form it must not'
        if 'tap_at' in step:
            return replay.BY_POSITION
        if 'type' in step:
            return 'the way types text'
        if 'swipe' in step:
            if step['swipe'] not in drive.DIRECTIONS:
                return 'the way has a step of a form it must not'
            continue
        sel = step.get('tap')
        if not (isinstance(sel, dict) and set(sel) <= set(verdict.SELECTOR_KEYS)
                and all(isinstance(v, str) for v in sel.values()) and (sel.get('label') or sel.get('id'))):
            return 'the way has a step of a form it must not'
        if any(findings.RISKY.search(sel.get(k, '')) for k in ('label', 'id')):
            return 'the way taps what may not be undone'
        if any(_private(sel.get(k, '')) for k in ('label', 'id')):
            return 'the way taps a button whose name may be private'
    return None


def known(elements: list) -> list:
    """`[type, label]` of what a screen is known by. No value of any element is taken."""
    found = []
    for e in (elements or [])[1:]:
        pair = [e.get('type'), e.get('label')]
        if pair[0] in KNOWN and e.get('on_screen') and steady(pair[1]) and pair not in found:
            found.append(pair)
    found.sort(key=lambda p: p[0] != 'Heading')  # the headings first, so the cap keeps them
    return found[:MOST_KNOWN]


def _enough(pairs: list) -> bool:
    return any(p[0] == 'Heading' for p in pairs) or len(pairs) >= 2


def refused_screen(test) -> str | None:
    """Why a saved screen test must not be run, or None."""
    if not isinstance(test, dict) or set(test) != {'screen', 'way', 'known'} or not isinstance(test['screen'], str):
        return 'it has a form it must not'
    pairs = test['known']
    if not (isinstance(pairs, list) and all(
            isinstance(p, list) and len(p) == 2 and p[0] in KNOWN and isinstance(p[1], str) and p[1] for p in pairs)
            and _enough(pairs)):
        return 'what the screen is known by has a form it must not'
    return way_refused(test['way'])


# --- the screen tests of a run

def save_screens(result: dict, root, ticket, saving: dict, seen) -> dict | None:
    """Saves the screen tests of a run that went to its end. `saving['bundle']` is the app and `seen.swept` the screens
    the sweep reached. `{file, saved, left_out}`, or None when there is nothing to say; a run that reached no screen
    that can be saved leaves an earlier file as it is."""
    bundle = saving.get('bundle')
    if result['reason'] or not bundle or not seen.swept:
        return None
    tests, left_out = [], []
    for n, screen in enumerate(seen.swept, 1):
        name = screen['name'] if steady(screen.get('title', screen['name'])) else f'screen {n}'
        pairs = known(screen['elements'])
        why = way_refused(screen['way'])
        if not why and not _enough(pairs):
            why = 'too little on it is steady enough to know it by'
        if why:
            left_out.append({'screen': name, 'reason': why})
        else:
            tests.append({'screen': name, 'way': screen['way'], 'known': pairs})
    if not tests:
        return {'file': None, 'saved': [], 'left_out': left_out}
    root = Path(root).resolve()
    key = replay._ticket_key(root, Path(ticket))
    data = {'format': FORMAT, 'version': VERSION, 'bundle_id': bundle, 'commit': result['commit'],
            'ticket': replay.ticket_name(root, ticket), 'saved_at': now(), 'screens': tests}
    data['sha256'] = replay.digest(data)
    file = _files(root, key)[SCREENS]
    replay.keep_previous(file)
    replay._write(file, data)
    return {'file': str(file), 'saved': [t['screen'] for t in tests], 'left_out': left_out}


def read_screens(file: Path) -> dict:
    """A file of screen tests, whole and unchanged; a QaError else. Each test is checked again before it runs."""
    try:
        if file.is_symlink():
            raise QaError('the screen test file is a link')
        data = json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError) as e:
        raise QaError(f'the screen test file could not be read: {e}') from None
    if not isinstance(data, dict) or data.get('format') != FORMAT or data.get('version') != VERSION:
        raise QaError('the screen test file does not have the form of one')
    if data.pop('sha256', None) != replay.digest(data):
        raise QaError('the screen test file was changed or is damaged: its sha256 does not match')
    tests = data.get('screens')
    if not (isinstance(tests, list) and tests and all(isinstance(t, dict) for t in tests)
            and all(isinstance(data.get(k), str) and data[k] for k in ('bundle_id', 'commit'))):
        raise QaError('the screen test file does not have the form of one')
    return data | {'file': str(file)}


def screen_tests(root, ticket) -> dict | None:
    """The screen tests of this ticket, None when there are none."""
    root = Path(root).resolve()
    file = _files(root, replay._ticket_key(root, Path(ticket)))[SCREENS]
    return read_screens(file) if os.path.lexists(file) else None


def _gone(read: dict, sel) -> bool:
    """Whether what `sel` names is not on the screen."""
    return bool(sel) and verdict.match(read, sel)[0] in ('absent', 'offscreen')


def not_found(run_plan: dict, trace: dict) -> bool:
    """Whether an attempt missed something the test names: the target of a step, what says it started where it should,
    or the screen of the result."""
    if any(s.get('done') is not True and _gone(s.get('read') or {}, verdict.target(s['step']))
           for s in trace.get('steps') or []):
        return True
    for reads, observations in ((trace.get('before'), run_plan.get('start')),
                                (trace.get('after'), [run_plan.get('screen')])):
        if reads and any(_gone(reads[-1], (o or {}).get('visible')) for o in observations or []):
            return True
    return False


def ask_if_old(out: dict, missing: bool) -> None:
    if missing and out['verdict'] == verdict.UNSURE:
        out['reason'] = f'{out["reason"]}; {OLD}'


def _walk_once(run, bundle: str, cfg, test: dict, shot: Path) -> tuple:
    observe.first_screen(run, bundle, cfg)
    device = run.axe()
    for step in test['way']:
        read = observe.read(device, {'go': [step]}, True, 0, shot, [])
        problem = observe.perform(device, step, read)  # every tap goes through `purchase.tap`
        if problem:
            old = f'; {OLD}' if _gone(read, verdict.target(step)) else ''
            return verdict.UNSURE, f'the screen could not be reached: {problem}{old}'
        time.sleep(observe.SETTLE)
        if not run.on_device(sim.alive, bundle):
            return verdict.FAIL, 'the app ended on the way'
    elements = observe.settled(device, cfg)
    if not run.on_device(sim.alive, bundle):
        return verdict.FAIL, 'the app ended on the way'
    shown = [[e.get('type'), e.get('label')] for e in elements if e.get('on_screen')]
    missing = [p for p in test['known'] if p not in shown]
    if not missing:
        return verdict.PASS, PASSED
    said = ', '.join(f'{kind} {label!r}' for kind, label in missing)
    # what is not found by name proves nothing either way: the screen may have changed on purpose
    return verdict.UNSURE, f'the screen does not show {said}; {OLD}'


def walk(run, bundle: str, cfg, test: dict, shot: Path) -> tuple:
    """`(verdict, reason)` of one screen test. It fails only when the app ends, and that has to happen twice."""
    first = _walk_once(run, bundle, cfg, test, shot)
    if first[0] != verdict.FAIL:
        return first
    second = _walk_once(run, bundle, cfg, test, shot)
    if second[0] == verdict.FAIL:
        return second
    return verdict.UNSURE, f'two tries disagree: {first[1]}; then {second[1]}'


# --- results

def now() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def counts(entries: list) -> dict:
    said = [e['verdict'] for e in entries]
    return {'pass': said.count(verdict.PASS), 'fail': said.count(verdict.FAIL),
            'could_not_check': said.count(verdict.UNSURE)}


def results(root: Path, key: str) -> list:
    """The last results of a ticket, the newest first."""
    try:
        data = json.loads((_folder(root, 'results') / f'{key}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def last_passes(root: Path, key: str) -> dict:
    """When the ticket, each criterion (by its words) and each screen (by its name) last passed: `{when, commit}`.
    Kept apart from the last results, so that it does not drop off them."""
    try:
        data = json.loads((_folder(root, 'results') / f'{key}.passed.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    found = {'ticket': data.get('ticket') if isinstance(data.get('ticket'), dict) else None}
    for kind in ('criteria', 'screens'):
        entries = data.get(kind) if isinstance(data.get(kind), dict) else {}
        found[kind] = {k: v for k, v in entries.items() if isinstance(v, dict)
                       and all(isinstance(v.get(x), str) for x in ('when', 'commit'))}
    return found


def remember(root: Path) -> None:
    """Which project the test folders of an id belong to, for the app: the id cannot be turned back into a path."""
    record.private_dir(record.qa_dir() / 'projects')
    replay._write(record.qa_dir() / 'projects' / f'{_id(root)}.json',
                  {'root': str(root), 'common': str(source.common_dir(root))})


def _kept(path) -> str | None:
    """A screenshot among the kept reports, as its path from their folder; None for any other."""
    if not isinstance(path, str):
        return None
    reports, file = (record.qa_dir() / 'reports').resolve(), Path(path).resolve()
    return file.relative_to(reports).as_posix() if file.is_relative_to(reports) and file.is_file() else None


def note(result: dict, root, ticket) -> None:
    """Adds what a run or a replay said to the ticket's last results."""
    root = Path(root).resolve()
    key = replay._ticket_key(root, Path(ticket))
    entry = {'when': now(), 'commit': result['commit'], 'kind': 'replay' if result.get('replayed') else 'run',
             'status': result['status'], **counts(result['criteria']),
             'screens': counts(result['screens']) if result.get('screens') else None}
    shot = next(filter(None, (_kept(c.get('screenshot')) for c in reversed(result['criteria']))), None)
    if shot:
        entry['shot'] = shot
    remember(root)
    replay._write(_folder(root, 'results') / f'{key}.json', [entry, *results(root, key)][:KEPT_RESULTS])
    passed, stamp = last_passes(root, key), {'when': entry['when'], 'commit': entry['commit']}
    if entry['status'] == verdict.PASS:
        passed['ticket'] = stamp
    for kind, name, entries in (('criteria', 'text', result['criteria']), ('screens', 'screen', result.get('screens'))):
        passed[kind] |= {e[name]: stamp for e in entries or [] if e['verdict'] == verdict.PASS and e.get(name)}
    replay._write(_folder(root, 'results') / f'{key}.passed.json', passed)


# --- the commands

def listing(project) -> dict:
    """Every saved test of the project: criterion tests, and apart from them the screen tests."""
    return listed(_root(project))


def listed(root) -> dict:
    """`listing`, of a project folder or of a `Saved` one whose folder is gone."""
    criteria, screens = [], []
    for key in _names(root):
        files, last = _files(root, key), results(root, key)
        if os.path.lexists(files[CRITERIA]):
            entry = {'ticket': key, 'file': str(files[CRITERIA])}
            try:
                data = replay.peek(files[CRITERIA])
                entry |= {'commit': data['commit'],
                          'saved_at': data.get('saved_at') or time.strftime(
                              '%Y-%m-%dT%H:%M:%SZ', time.gmtime(files[CRITERIA].stat().st_mtime)),
                          'saved': [{'id': c['id'], 'text': c.get('text')} for c in data['criteria']],
                          'left_out': [{k: c.get(k) for k in ('id', 'text', 'reason')} for c in data['left_out']]}
            except (QaError, OSError) as e:
                entry['problem'] = str(e)
            entry |= {'last': last[0] if last else None, 'results': last,
                      'earlier_version': os.path.lexists(replay.previous_of(files[CRITERIA]))}
            criteria.append(entry)
        if os.path.lexists(files[SCREENS]):
            entry = {'ticket': key, 'file': str(files[SCREENS])}
            try:
                data = read_screens(files[SCREENS])
                entry |= {'commit': data['commit'], 'saved_at': data.get('saved_at'),
                          'screens': [str(t.get('screen')) for t in data['screens']]}
            except QaError as e:
                entry['problem'] = str(e)
            entry |= {'last': next((r for r in last if r.get('screens')), None),
                      'earlier_version': os.path.lexists(replay.previous_of(files[SCREENS]))}
            screens.append(entry)
    return {'status': 'ok', 'project': root.name, 'tickets': criteria, 'screen_tests': screens,
            'screen_tests_mean': 'passing means only that the screen could be reached and showed its known elements'}


def _removed(root: Path) -> Path:
    return _folder(root, 'replays') / 'removed'


def _moves(root: Path, key: str) -> dict:
    """Each file of a ticket's tests, by its name in the folder of a removal."""
    found = {}
    for kind, file in _files(root, key).items():
        found[f'{kind}.json'] = file
        found[f'{kind}.previous.json'] = replay.previous_of(file)
    return found


def remove(project, ticket, asked: bool = False) -> dict:
    """Takes a ticket's tests off the list, after a yes. They are moved, never deleted."""
    root = _root(project)
    key = key_of(root, ticket)
    there = {name: file for name, file in _moves(root, key).items() if os.path.lexists(file)}
    if not any(os.path.lexists(f) for f in _files(root, key).values()):
        raise QaError(NO_TESTS)
    folder = _removed(root) / f'{key}~{time.time_ns()}'
    if not asked:
        return {'status': 'ask', 'ask': 'remove', 'line': f'Remove the saved tests of ticket {key}? They are moved to '
                f'{folder.parent}, and `qa tests back {key}` brings them back.'}
    record.private_dir(_folder(root, 'replays'))
    record.private_dir(folder.parent)
    record.private_dir(folder)
    for name, file in there.items():
        os.replace(file, folder / name)
    return {'status': 'ok', 'removed': key, 'moved_to': str(folder)}


def _swap(file: Path, earlier: Path) -> None:
    a, b = file.read_bytes(), earlier.read_bytes()
    replay._write_bytes(earlier, a)
    replay._write_bytes(file, b)


def back(project, ticket, screens: bool = False) -> dict:
    """One step back: the version before and the one now change places, so a second `back` undoes the first. For a
    ticket whose tests were removed, the last removal comes back."""
    root = _root(project)
    key = key_of(root, ticket)
    files = _files(root, key)
    if not any(os.path.lexists(f) for f in files.values()):
        gone = sorted(_removed(root).glob(f'{key}~*'), key=lambda p: int(p.name.rsplit('~', 1)[1]))
        gone = [p for p in gone if any(p.iterdir())]
        if not gone:
            raise QaError(NO_TESTS)
        for name, file in _moves(root, key).items():
            if os.path.lexists(gone[-1] / name):
                record.private_dir(file.parent.parent)
                record.private_dir(file.parent)
                os.replace(gone[-1] / name, file)
        gone[-1].rmdir()
        return {'status': 'ok', 'restored': key, 'from': str(gone[-1])}
    kind = SCREENS if screens else CRITERIA
    file = files[kind]
    earlier = replay.previous_of(file)
    if not (os.path.lexists(file) and os.path.lexists(earlier)):
        raise QaError(f'there is no earlier version of the {"screen" if screens else "criterion"} tests of ticket {key}')
    _swap(file, earlier)
    return {'status': 'ok', 'ticket': key, 'file': str(file), 'back': 'screen tests' if screens else 'criterion tests'}


def _ticket_of(root: Path, key: str, given) -> str | None:
    """The ticket to run for `key`: the file it was saved from when that is still the ticket of this name, else the
    number, else the file that was given."""
    for kind, file in _files(root, key).items():
        try:
            data = replay.peek(file) if kind == CRITERIA else read_screens(file)
        except QaError:
            continue
        stored = data.get('ticket')
        # the name of the files is made from the path, so a path that was changed does not answer to it
        if isinstance(stored, str) and (root / stored).is_file() and replay._ticket_key(root, root / stored) == key:
            return str(root / stored)
    if key.isdigit():
        return key
    if given is not None and Path(given).is_file() and replay._ticket_key(root, Path(given)) == key:
        return str(Path(given).resolve())
    return None


def run(project, ticket, commit: str = 'HEAD', config_file=None, out=None, allow_network: bool = False,
        asked: bool = False) -> dict:
    """The saved tests of one ticket, as `replay` does it and then its screen tests; or of `all`, on one build
    (`suite`)."""
    from . import session, suite  # which save and read through this module
    if str(ticket) == 'all':
        return suite.run_all(project, commit, config_file, out, allow_network, asked)
    root = _root(project)
    key = key_of(root, ticket)
    if key not in _names(root):
        raise QaError(NO_TESTS)
    one = _ticket_of(root, key, ticket)
    if one is None:
        raise QaError("the ticket's file is not known: run `qa tests run <the ticket's file>`")
    result = session.rerun(project, one, commit, config_file, out, allow_network, asked, screens=True)
    if result['status'] == 'ask':
        return result
    screens = counts(result['screens']) if result.get('screens') else None
    status = result['status']
    if screens and screens['fail']:
        status = verdict.FAIL
    elif screens and screens['could_not_check'] and status == verdict.PASS:
        status = verdict.UNSURE
    return {'status': status, 'tickets': [{'ticket': key, 'status': result['status'], 'reason': result['reason'],
                                           'criteria': counts(result['criteria']), 'screens': screens,
                                           'report': result['report']}]}
