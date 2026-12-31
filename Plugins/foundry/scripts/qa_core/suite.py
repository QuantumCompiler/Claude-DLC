"""`qa tests run all`: every saved test of a project on one build and one simulator, with one report that says what
broke since each test last passed. No model is called.

A test here is one saved criterion or one screen test. Each starts clean (`clean`): the app is ended, its privacy
answers and the simulator's keychain are reset, and it is uninstalled and installed again, which empties its container.
What an app keeps on a server stays. Each has a time limit (`limit`); one that runs over it is `could not check`, and
the simulator it may have left stuck is replaced. A stop by the user ends everything."""
from __future__ import annotations

import contextlib
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import (QaError, Stopped, axe, config, findings, library, plan, purchase, record, replay, report, session, sim,
               smoke, source, verdict)
from .run import Run

ERRORS = (QaError, OSError, subprocess.SubprocessError)


class TimeUp(BaseException):
    """A test ran over its limit. Not an Exception: nothing that carries on after one failure may swallow it."""


@contextlib.contextmanager
def limit(seconds: float):
    """Raises TimeUp in the work inside after `seconds`, also out of a program that is being waited for (which is then
    killed). Signals reach the main thread alone; in another one there is no limit."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def up(number, frame):
        raise TimeUp

    old = signal.signal(signal.SIGALRM, up)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def clean(one, bundle: str, app) -> None:
    """The app as on first launch, on the same simulator. A failure of what empties it is raised."""
    for tidy, args in ((sim.terminate, (bundle,)), (sim.reset_privacy, (bundle,))):
        with contextlib.suppress(*ERRORS):  # it was not running, or never asked for anything
            one.on_device(tidy, *args)
    one.on_device(sim.uninstall, bundle)
    one.on_device(sim.reset_keychain)
    one.on_device(sim.install, app)
    with contextlib.suppress(*ERRORS):
        one.on_device(sim.appearance, 'light')


def _renew(one, built) -> None:
    """Another simulator of the run's own, with a tap tried on it and the app installed."""
    one.release_simulator()
    session._simulator(one, built)


# --- the tests of a ticket

def _peek(read, file: Path) -> dict | None:
    try:
        return read(file) if file.is_file() else None
    except QaError:
        return None


def _newer(*passes) -> dict | None:
    found = [p for p in passes if isinstance(p, dict) and isinstance(p.get('when'), str)]
    return max(found, key=lambda p: p['when']) if found else None


def _saved_at(data: dict | None) -> dict | None:
    """A test that was saved passed, or was reached, when it was saved."""
    return {'when': data.get('saved_at') or '', 'commit': data['commit']} if data else None


def _load(root: Path, cfg, key: str) -> dict:
    """One ticket's tests, each with its entry in the report and when it last passed; what can run is in `walks` and
    `replays`. Everything read from a file goes through the guards of a single run."""
    files, passed = library._files(root, key), library.last_passes(root, key)
    ticket = {'ticket': key, 'file': None, 'reason': None, 'criteria': [], 'screens': None, 'replays': [], 'walks': [],
              'last_pass': passed['ticket']}
    if files[library.SCREENS].is_file():
        try:
            tests = library.read_screens(files[library.SCREENS])
        except QaError as e:
            ticket['reason'] = str(e)
        else:
            ticket['screens'] = []
            for test in tests['screens']:
                name, why = str(test.get('screen')), library.refused_screen(test)
                out = {'screen': name, 'verdict': verdict.UNSURE, 'reason': f'not run: {why}' if why else None,
                       'last_pass': _newer(passed['screens'].get(name), _saved_at(tests))}
                ticket['screens'].append(out)
                if not why:
                    ticket['walks'].append((tests['bundle_id'], test, out))
    given = library._ticket_of(root, key, None)
    if given is None:
        ticket['reason'] = "the ticket's file is not known: run `qa tests run <the ticket's file>`"
        return ticket
    try:
        ticket['file'] = plan.ticket_path(root, given)
        words = plan.ticket_criteria(ticket['file'])
    except QaError as e:
        ticket['file'], ticket['reason'] = None, str(e)
        return ticket
    ticket['criteria'] = [{'id': f'c{n:02d}', 'text': text, 'verdict': verdict.UNSURE, 'reason': None, 'evidence': [],
                           'screenshot': None, 'steps': [], 'observed': None, 'opinion': None, 'saved': False,
                           'last_pass': passed['criteria'].get(text)} for n, text in enumerate(words, 1)]
    if not files[library.CRITERIA].is_file():
        for out in ticket['criteria']:
            out['reason'] = replay.NO_FILE
        return ticket
    stale = _peek(replay.peek, files[library.CRITERIA])
    try:
        data = replay.load(root, ticket['file'], words, files[library.CRITERIA])
    except QaError as e:
        was = {c['id']: c.get('text') for c in stale['criteria']} if stale else {}
        for out in ticket['criteria']:
            out['reason'] = str(e)
            if was.get(out['id']) == out['text']:  # it was a saved test, and now cannot run
                out['saved'] = True
                out['last_pass'] = _newer(out['last_pass'], _saved_at(stale))
        return ticket
    for out in ticket['criteria']:
        saved = data['saved'].get(out['id'])
        if saved is None:
            out['reason'] = f'not in the replay file: {data["left_out"][out["id"]]}'
            continue
        out['saved'] = True
        out['last_pass'] = _newer(out['last_pass'], _saved_at(stale))
        why = replay.refused(saved, cfg.max_steps)
        if why:
            out['reason'] = f'not run: {why}'
        else:
            ticket['replays'].append((data['bundle_id'], saved, out))
    return ticket


def _status(ticket: dict, result: dict) -> str:
    said = [c['verdict'] for c in ticket['criteria']]
    if verdict.FAIL in said and result['reason'] != purchase.SHEET_UP:
        return verdict.FAIL
    if said and all(v == verdict.PASS for v in said) and not result['reason'] and not ticket['reason']:
        return verdict.PASS
    return verdict.UNSURE


def _finish(root: Path, result: dict, ticket: dict) -> None:
    """The ticket's entry of the report, and its last results, as a single run keeps them."""
    screens = ticket['screens']
    for entry in ticket['criteria'] + (screens or []):
        if entry['verdict'] == verdict.UNSURE:
            entry['reason'] = entry['reason'] or result['reason'] or ticket['reason'] or 'it was not reached'
    entry = {'ticket': ticket['ticket'], 'status': _status(ticket, result), 'reason': ticket['reason'],
             'criteria': library.counts(ticket['criteria']),
             'screens': library.counts(screens) if screens is not None else None,
             'last_pass': ticket['last_pass'], 'tests': ticket['criteria'], 'screen_tests': screens or []}
    result['tickets'].append(entry)
    if ticket['file'] and ticket['criteria']:
        try:
            library.note({'commit': result['commit'], 'status': entry['status'], 'replayed': True,
                          'criteria': ticket['criteria'], 'screens': screens}, root, ticket['file'])
        except Exception as e:  # the verdicts stand without it
            result['problems'].append(f'the result of ticket {ticket["ticket"]} could not be noted: {e}')


# --- the run

def _one_test(one, bundle: str, kind: str, test: dict, out: dict) -> None:
    if kind == 'screen':
        out['verdict'], out['reason'] = library.walk(one, bundle, one.cfg, test, one.out / 'screen-test.png')
    else:
        seen = findings.Visits(findings.Findings(), one.out)
        session._saved_criterion(one, bundle, test, seen, out, [])


def _each(one, built: dict, root: Path, result: dict, tickets: list) -> None:
    """Every test, one after another, each from a clean start and within its limit."""
    bundle, base, used, stuck = session._simulator(one, built), one.out, False, False
    for ticket in tickets:
        tests = ([('criterion', b, test, out, out['id']) for b, test, out in ticket['replays']]
                 + [('screen', b, test, out, f'screen-{n}') for n, (b, test, out) in enumerate(ticket['walks'], 1)])
        for kind, expected, test, out, name in tests:
            if expected != bundle:
                out['reason'] = f'not run: it is of the app {expected}, and this one is {bundle}'
                continue
            if stuck:
                _renew(one, built)
            elif used:
                try:
                    clean(one, bundle, built['app'])
                except ERRORS as e:
                    result['problems'].append(f'a new simulator was made, as the app could not be reset: {e}')
                    _renew(one, built)
            used, stuck = True, False
            folder = base / ticket['ticket'] / name
            record.private_dir(folder.parent)
            record.private_dir(folder)
            one.out, started = folder, time.monotonic()
            try:
                with limit(one.cfg.test_seconds):
                    _one_test(one, bundle, kind, test, out)
            except Stopped:
                raise
            except TimeUp:
                stuck = True
                out['verdict'] = verdict.UNSURE
                out['reason'] = f'it took longer than {one.cfg.test_seconds:g} s and was ended'
            except Exception as e:  # one that fails leaves the others
                out['verdict'], out['reason'] = verdict.UNSURE, str(e) or type(e).__name__
            finally:
                one.out = base
                out['seconds'] = round(time.monotonic() - started, 1)
        _finish(root, result, ticket)


def _broke(tickets: list) -> dict:
    """The tests that passed before and do not now."""
    found = {'newly_failing': [], 'not_checked': []}
    for ticket in tickets:
        for kind, entries in (('criterion', ticket['tests']), ('screen', ticket['screen_tests'])):
            for e in entries:
                if not e['last_pass'] or e['verdict'] == verdict.PASS or (kind == 'criterion' and not e['saved']):
                    continue
                found['newly_failing' if e['verdict'] == verdict.FAIL else 'not_checked'].append(
                    {'ticket': ticket['ticket'], 'kind': kind, 'name': e['text' if kind == 'criterion' else 'screen'],
                     'reason': e['reason'], 'last_pass': e['last_pass']})
    return found


def run_all(project, commit: str = 'HEAD', config_file=None, out=None, allow_network: bool = False,
            asked: bool = False) -> dict:
    """Every saved test. What has to be asked is asked once, before anything is built."""
    started = time.monotonic()
    root = library._root(project)
    keys = library._names(root)
    if not keys:
        raise QaError('there are no saved tests in this project')
    undecided = [key for key in keys if library.undecided(root, key)]
    if undecided:
        return {'status': 'ask', 'ask': 'copy', 'line': library.copy_line(undecided)}
    why = smoke.why_not(axe.state())
    if why:
        raise QaError(why)
    if not asked and not session._consented(root):
        line = session.RUN_LINE if session._repository(root) else session.FOLDER_LINE
        return {'status': 'ask', 'ask': 'run', 'line': line.format(root)}
    cfg = config.load(root, config_file)
    resolved = source.resolve(root, commit)
    probe = {'commit': resolved}
    if session._network_asked(probe, root, cfg, allow_network):
        return {'status': 'ask'} | {k: probe[k] for k in ('ask', 'app', 'found', 'line')}

    result = {'status': verdict.UNSURE, 'project': root.name, 'commit': resolved, 'reason': None, 'broke': None,
              'tickets': [], 'gate': None, 'taps': None, 'problems': [], 'seconds': 0, 'report': None}
    tickets = [_load(root, cfg, key) for key in keys]
    folder = Path(out).absolute() if out else None
    one = None
    try:
        if any(t['replays'] or t['walks'] for t in tickets):
            one = Run(root, resolved, cfg, folder)
            with one:
                built = smoke.prepare(one, True)
                session._on_slot(one, root, result, lambda: _each(one, built, root, result, tickets))
    except Stopped:
        raise
    except purchase.SheetUp as e:
        result['reason'] = str(e)
    except Exception as e:  # whatever went wrong, what has no verdict yet was not checked
        result['reason'] = str(e) or type(e).__name__
    if one:
        result['problems'] += one.problems
        result['taps'] = one.taps.summary()
        folder = one.out or folder
    done = {t['ticket'] for t in result['tickets']}
    for ticket in tickets:
        if ticket['ticket'] not in done:
            _finish(root, result, ticket)
    result['broke'] = _broke(result['tickets'])
    screens = [s for t in result['tickets'] for s in t['screen_tests']]
    if (any(t['status'] == verdict.FAIL for t in result['tickets'])
            or any(s['verdict'] == verdict.FAIL for s in screens)):
        result['status'] = verdict.FAIL
    elif (not result['reason'] and all(t['status'] == verdict.PASS for t in result['tickets'])
          and all(s['verdict'] == verdict.PASS for s in screens)):
        result['status'] = verdict.PASS
    result['seconds'] = round(time.monotonic() - started, 1)
    try:
        report.write_set(result, session._folder({'out': folder}))
    except OSError as e:
        result['problems'].append(f'the report could not be written: {e}')
    return result
