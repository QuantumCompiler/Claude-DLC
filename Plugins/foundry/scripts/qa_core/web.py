"""`qa.py web`: a ticket's criteria, or a written plan, on a web page served from a folder. The verdicts are the
ones of the simulator runner (`observe`, `verdict`); where a page tells less than an app, a fail is held back."""
from __future__ import annotations

import argparse
import contextlib
import functools
import json
import secrets
import signal
import sys
import time
from pathlib import Path

from . import (QaError, Stopped, drive, gate, model, observe, plan, purchase, record, report, session, smoke, verdict,
               web_device, web_install, web_server)

APP = 'web'  # where a run of an app has its bundle id
WAIT, STEPS = 10, 25


def _folder(out) -> Path:
    if out is None:
        record.private_dir(record.qa_dir() / 'reports')
        out = record.qa_dir() / 'reports' / secrets.token_hex(8)
    out = Path(out).absolute()
    if not out.exists():
        record.private_dir(out)
    return out


@contextlib.contextmanager
def opened(folder, out: Path):
    """The server, the browser and the run; all gone afterwards."""
    why = web_install.problem()
    if why:
        raise QaError(why)
    with web_server.served(folder) as origin:
        device = web_device.Browser(origin)
        try:
            yield web_device.WebRun(device, out, WAIT)
        finally:
            device.stop()


def held_back(answer: dict, notes) -> dict:
    """A fail says something is not there: that needs a page whose elements tell all it shows. A crash stays."""
    if answer['verdict'] != verdict.FAIL or not notes or answer['reason'] == 'the app crashed':
        return answer
    return answer | {'verdict': verdict.UNSURE, 'evidence': [],
                     'reason': f'{"; ".join(sorted(notes))}, so it cannot be told failed: {answer["reason"]}'}


def _criterion(one, run_plan: dict, driver=None) -> dict:
    one.device.notes.clear()
    return held_back(observe.criterion(one, APP, run_plan, driver=driver), one.device.notes)


def _status(entries: list, reason) -> str:
    verdicts = [e['verdict'] for e in entries]
    if verdict.FAIL in verdicts:
        return verdict.FAIL
    if verdicts and all(v == verdict.PASS for v in verdicts) and not reason:
        return verdict.PASS
    return verdict.UNSURE


def _thrown(one) -> list:
    return [f'the page threw: {e}' for e in sorted(one.device.errors)]


def verify(folder, plan_file, out=None) -> dict:
    """Judges a written plan. No model. Every error becomes `could not check` with a reason."""
    result = {'run': secrets.token_hex(8), 'status': verdict.UNSURE, 'reason': None, 'results': [], 'problems': [],
              'report': None}
    try:
        criteria = observe.load_plan(plan_file)
        result['results'] = [{'id': c['id'], 'verdict': verdict.UNSURE, 'reason': None, 'evidence': [],
                              'screenshot': None} for c in criteria]
        out = _folder(out)
        with opened(folder, out) as one:
            for run_plan, entry in zip(criteria, result['results']):
                entry.update(_criterion(one, run_plan))
            result['problems'] += _thrown(one)
            result['taps'] = one.taps.summary()
    except (Stopped, KeyboardInterrupt):
        raise
    except purchase.SheetUp as e:
        result['reason'] = str(e)
    except Exception as e:  # whatever went wrong, what has no verdict yet was not checked
        result['reason'] = str(e) or type(e).__name__
    for entry in result['results']:
        entry['reason'] = entry['reason'] or result['reason']
    result['status'] = _status(result['results'], result['reason'])
    smoke.report(result, out)
    return result


def run(folder, ticket, max_usd=None, out=None) -> dict:
    """A ticket's criteria: planned, checked, driven and judged as in an app. No sweep, no findings, no replay."""
    started = time.monotonic()
    result = {'run': secrets.token_hex(8), 'commit': None, 'project': Path(folder).resolve().name,
              'ticket': str(ticket), 'status': verdict.UNSURE, 'reason': None, 'criteria': [], 'findings': [],
              'unnamed': [], 'cost': None, 'problems': [], 'seconds': 0, 'report': None, 'checkable': None}
    budget = None
    try:
        out = _folder(out)
        words = plan.ticket_criteria(plan.ticket_path(Path.cwd(), ticket))
        result['criteria'] = [{'id': f'c{n:02d}', 'text': text, 'verdict': verdict.UNSURE, 'reason': None,
                               'evidence': [], 'screenshot': None} for n, text in enumerate(words, 1)]
        cap = session._cap(5 if max_usd is None else max_usd)
        with opened(folder, out) as one:  # nothing is paid for when nothing can run
            budget = model.Budget(cap)
            ask = functools.partial(model.call, model=gate.model_id(Path(folder).resolve()))
            _ticket(result, one, budget, ask, words)
            result['problems'] += _thrown(one)
            result['taps'] = one.taps.summary()
    except (Stopped, KeyboardInterrupt):
        raise
    except purchase.SheetUp as e:
        result['reason'] = str(e)
    except Exception as e:
        result['reason'] = str(e) or type(e).__name__
    for entry in result['criteria']:
        entry['reason'] = entry['reason'] or result['reason'] or 'it was not reached'
    result['status'] = _status(result['criteria'], result['reason'])
    if budget:
        result['cost'] = budget.summary()
    result['seconds'] = round(time.monotonic() - started, 1)
    report.write(result, out or _folder(None))
    return result


def as_page(system: str) -> str:
    """A prompt of an app's run, said of a web page."""
    return system.replace('an iOS app', 'a web page').replace("the app's first screen", "the page's first screen")


def _ticket(result, one, budget, ask, words: list) -> None:
    asked = ask

    def ask(system, content, most):
        return asked(as_page(system), content, most)

    entries, failed = plan.make_plan(budget, ask, words, result['project'])
    reasons = {}
    for entry in entries:
        why = failed or (plan.guard(entry) if plan.planned(entry) else 'there is no plan for it')
        if why:
            reasons[entry['id']] = why
    reasons |= plan.check_plan(budget, ask, [e for e in entries if e['id'] not in reasons and not e.get('picture')])
    smoke.write_json(one.out / 'plan.json', {'criteria': [e | {'reason': reasons.get(e['id'])} for e in entries]})
    result['checkable'] = plan.checkable(entries, reasons)  # said before anything is driven
    print(f'qa: {result["checkable"]["line"]}', file=sys.stderr, flush=True)
    driver, first = drive.Driver(budget, ask, STEPS), None
    for entry, found in zip(entries, result['criteria']):
        found['reason'] = reasons.get(entry['id'])
        if found['reason']:
            continue
        try:
            run_plan = plan.run_plan(entry)
            if plan.uses_first_screen(run_plan):
                first = first or observe.first_screen(one, APP, one.cfg)
                run_plan = plan.first_screen(run_plan, first)
                if run_plan is None:
                    found['reason'] = 'the first screen has no heading or no button to know it by'
                    continue
            driver.begin(entry.get('goal') or '', entry.get('action'))
            found.update(_criterion(one, run_plan, driver))
        except Stopped:
            raise
        except Exception as e:  # one that fails leaves the others
            found['verdict'], found['reason'] = verdict.UNSURE, str(e) or type(e).__name__


def _stop(*_):
    raise Stopped


def main(argv: list) -> int:
    parser = argparse.ArgumentParser(prog='qa.py web', description='Try a web page served from a folder.')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('install', help="install Playwright and its browser, with the user's yes").add_argument(
        '--yes', action='store_true', help='the user said yes')
    v = sub.add_parser('verify', help="judge a plan's criteria, with no model")
    v.add_argument('--plan', required=True, help='the criteria, as JSON')
    r = sub.add_parser('run', help="test a ticket's acceptance criteria")
    r.add_argument('--ticket', required=True, help='a ticket number or a file')
    r.add_argument('--max-usd', type=float, help="the run's cap for model calls")
    for p in (v, r):
        p.add_argument('--dir', required=True, help='the folder to serve: the pages and their sample data')
        p.add_argument('--out', help='where the report, traces and screenshots go')
    args = parser.parse_args(argv)
    try:
        if args.command == 'install':
            if not args.yes:
                print(json.dumps(web_install.plan(), indent=2))
                return 3
            result = web_install.install()
        else:
            why = web_install.problem()
            if why:
                print(json.dumps({'status': verdict.UNSURE, 'reason': why}, indent=2))
                return 2
            for name in (signal.SIGTERM, signal.SIGHUP):
                signal.signal(name, _stop)
            if args.command == 'verify':
                result = verify(args.dir, args.plan, args.out)
            else:
                result = run(args.dir, args.ticket, args.max_usd, args.out)
    except (Stopped, KeyboardInterrupt):
        print('qa: stopped', file=sys.stderr)
        return 130
    except (QaError, OSError) as e:
        print(f'qa: {e}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return {'ok': 0, verdict.PASS: 0, verdict.FAIL: 1}.get(result['status'], 2)
