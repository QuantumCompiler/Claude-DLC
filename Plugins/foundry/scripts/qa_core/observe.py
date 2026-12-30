"""Collects what a verdict needs from the simulator, and runs a hand-written plan. Screen text is the app's data: it
is compared, never interpreted."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from collections import deque
from pathlib import Path

from . import QaError, Stopped, axe, config, pixels, purchase, sim, smoke, source, verdict
from .run import Run

ID = re.compile(r'[a-z0-9-]{1,60}')
SETTLE = 1.0  # seconds after a step before the next read
INTERVAL = 0.7  # seconds between the reads that wait for a result
BACK = {'up': 'down', 'down': 'up', 'left': 'right', 'right': 'left'}


def selectors(plan: dict) -> list:
    """Every selector the plan names."""
    action = plan.get('action')
    steps = list(plan.get('go') or []) + (action if isinstance(action, list) else [])
    named = [verdict.target(s) for s in steps]
    observations = list(plan.get('start') or []) + list(plan.get('expect') or [])
    if plan.get('screen'):
        observations.append(plan['screen'])
    named += [o.get(k) for o in observations for k in ('visible', 'gone', 'value')]
    # a screen known by all it shows: its buttons have to be hit and drawn, too
    named += [{'label': label, 'type': kind} for o in observations for kind, label, _ in o.get('same_screen') or []
              if kind == 'Button' and label]
    found = []
    for sel in named:
        if sel and sel not in found:
            found.append(sel)
    return found


def _centre(frame: dict) -> tuple:
    return round(frame['x'] + frame['width'] / 2, 1), round(frame['y'] + frame['height'] / 2, 1)


def _hit(driver, element: dict, screen: dict) -> bool:
    """Whether a hit test at the element's centre answers with the element."""
    x, y = _centre(element['frame'])
    if not (screen['x'] <= x < screen['x'] + screen['width'] and screen['y'] <= y < screen['y'] + screen['height']):
        return False
    try:
        there = axe.elements(driver.describe(point=(x, y)))
    except QaError:
        return False  # covered
    if not there:
        return False
    first = there[0]
    return (all(first[k] == element[k] for k in ('type', 'label', 'id'))
            and all(abs(first['frame'][k] - v) <= 1 for k, v in element['frame'].items()))


def read(driver, plan: dict, running: bool, t: float, shot, keep=None) -> dict:
    """One look: the tree, a screenshot to `shot`, and for each element the plan names whether it can be hit and
    whether anything is drawn there. With `keep`, `unexplained` is left True (which can only block a fail) and what
    is needed to work it out later is appended to it."""
    shot = Path(shot)
    elements = axe.elements(driver.describe())
    shot.unlink(missing_ok=True)  # an older picture must not stand in for this one
    driver.screenshot(shot)
    image = pixels.read_png(shot)
    seen, unexplained = {}, True
    screen = elements[0]['frame'] if elements else None
    if screen and screen['width'] > 0:
        scale = image[0] / screen['width']
        wanted = selectors(plan)
        for i, e in enumerate(elements):
            if e['on_screen'] and any(all(e.get(k) == v for k, v in sel.items()) for sel in wanted):
                f = e['frame']
                box = tuple(f[k] * scale for k in ('x', 'y', 'width', 'height'))
                seen[str(i)] = {'hit': _hit(driver, e, screen), 'drawn': pixels.drawn(image, box, scale)}
        if keep is None:
            unexplained = pixels.unexplained(image, elements, scale)
    found = {'t': t, 'running': running, 'elements': elements, 'seen': seen, 'unexplained': unexplained}
    if keep is not None and screen and screen['width'] > 0:
        keep.append((found, image, elements, scale))
    return found


def perform(driver, step: dict, read: dict) -> str | None:
    """Does one step on what `read` shows. The problem when it cannot, else None."""
    if 'tap_at' in step:
        x, y = step['tap_at'][0], step['tap_at'][1]
        return purchase.tap(driver, read['elements'], None, position=(x, y), x=x, y=y)
    if 'swipe' in step:
        if not read['elements']:
            return 'there is no screen to swipe on'
        screen = read['elements'][0]['frame']
        x, y = _centre(screen)
        across = [round(screen['x'] + screen['width'] * p, 1) for p in (0.2, 0.8)]
        down = [round(screen['y'] + screen['height'] * p, 1) for p in (0.25, 0.75)]
        line = {'up': (x, down[1], x, down[0]), 'down': (x, down[0], x, down[1]),
                'left': (across[1], y, across[0], y), 'right': (across[0], y, across[1], y)}[step['swipe']]
        driver.swipe(*line)
        return None
    sel = verdict.target(step)
    state, index = verdict.match(read, sel)
    if state != 'yes':
        return f'{json.dumps(sel, ensure_ascii=False)} is {state}'
    if 'type' in step and 'Secure' in str(read['elements'][index].get('type')):
        return 'QA does not type into a password field'
    x, y = _centre(read['elements'][index]['frame'])
    why = purchase.tap(driver, read['elements'], [index], x=x, y=y)
    if why:
        return why
    if 'type' in step:
        driver.type(step['type']['text'])
    return None


class _Ended(Exception):
    """The attempt goes no further; the trace says why."""


def settled(device, cfg) -> list:
    """The elements once two reads agree, or as they are when the wait is over."""
    deadline, previous = time.monotonic() + cfg.wait_seconds, None
    while True:
        elements = axe.elements(device.describe())
        if (elements and elements == previous) or time.monotonic() >= deadline:
            return elements
        previous = elements
        time.sleep(INTERVAL)


def _fresh(run, bundle: str, cfg) -> None:
    try:
        run.on_device(sim.terminate, bundle)
    except QaError:
        pass  # it was not running
    run.on_device(sim.launch, bundle, cfg.launch_args, cfg.launch_env)


def first_screen(run, bundle: str, cfg) -> list:
    """The elements of the first screen of a fresh launch."""
    _fresh(run, bundle, cfg)
    return settled(run.axe(), cfg)


def attempt(run, bundle: str, cfg, plan: dict, folder, driver=None, shoot=None) -> dict:
    """One attempt at one criterion, from a fresh launch: its trace. With `driver`, the way to the screen is chosen
    step by step and recorded in `plan['go']`; else `plan['go']` is replayed. `shoot(read, way)` is called at the end,
    while the screen is still up; `way` is the steps from a fresh launch to what `read` shows."""
    trace = {'problem': None, 'before': [], 'peek': [], 'steps': [], 'after': [], 'crashed': False,
             'wait_seconds': cfg.wait_seconds}
    shot = Path(folder) / f'{plan["id"]}.png'
    rebooted = getattr(run, '_rebooted', False)
    try:
        _attempt(run, bundle, cfg, plan, shot, trace, driver)
    except _Ended:
        pass
    except Stopped:
        raise
    except (QaError, OSError, subprocess.SubprocessError) as e:
        trace['problem'] = str(e) or type(e).__name__
    # a simulator that went down takes the app with it, which says nothing about the app
    if getattr(run, '_rebooted', False) and not rebooted:
        trace['problem'] = 'the simulator went away'
    reads = trace['after'] or trace['before'] or [s['read'] for s in trace['steps']]
    if shoot and reads and not trace['crashed']:
        try:
            # before the action: the way there; with no read but a step's, the last one was made before it was taken
            taken = trace['steps'] if trace['after'] else (
                [s for s in trace['steps'] if s['phase'] == 'go'] if trace['before'] else trace['steps'][:-1])
            shoot(reads[-1], [s['step'] for s in taken if s['done']])
        except (QaError, OSError, subprocess.SubprocessError):
            pass  # a picture that cannot be taken changes no verdict
    return trace


def _attempt(run, bundle: str, cfg, plan: dict, shot: Path, trace: dict, driver=None) -> None:
    _fresh(run, bundle, cfg)
    device = run.axe()
    launch = plan.get('action') == 'launch'
    acted = time.monotonic() if launch else None
    app = None  # the root element's label once the app is up
    kept = deque(maxlen=2)  # of the last reads, to work out `unexplained`

    def alive():
        if not run.on_device(sim.alive, bundle):
            trace['crashed'] = True
            raise _Ended

    def look(keep=None):
        nonlocal app
        running = run.on_device(sim.alive, bundle)
        t = 0 if acted is None else time.monotonic() - acted
        seen = read(device, plan, running, t, shot, [] if keep is None else keep)
        if running and seen['elements']:
            label = seen['elements'][0].get('label')
            if app is not None and label != app:
                trace['problem'] = 'another app came to the front'
                raise _Ended
            if launch:
                app = label
        return seen

    def running_look():
        seen = look()
        if not seen['running']:
            trace['crashed'] = True
            raise _Ended
        return seen

    def step(what, phase):
        nonlocal acted
        seen = running_look()
        problem = perform(device, what, seen)
        if phase == 'action':
            acted = time.monotonic()
        trace['steps'].append({'step': what, 'phase': phase, 'read': seen, 'done': problem is None,
                               'problem': problem})
        if problem:
            raise _Ended
        time.sleep(SETTLE)
        alive()

    if not launch:
        deadline, previous = time.monotonic() + cfg.wait_seconds, None
        while True:
            seen = running_look()
            if seen['elements'] and seen['elements'] == previous:
                break
            previous = seen['elements']
            if time.monotonic() >= deadline:
                if not previous:
                    trace['problem'] = 'the app showed nothing'
                    return
                break  # it never holds still; the starting state still has to be confirmed
            time.sleep(INTERVAL)
        app = previous[0].get('label') if previous else None
        if driver is None:
            for what in plan.get('go') or []:
                step(what, 'go')
        else:
            plan['go'] = []
            while True:
                what = driver.next(plan, running_look())
                if what == 'done':
                    break
                if what is None:
                    trace['problem'] = driver.why or 'the driver gave up'
                    return
                plan['go'].append(what)  # named before the read, so that its target is hit-tested
                taken = len(trace['steps'])
                try:
                    step(what, 'go')
                finally:
                    if len(trace['steps']) == taken or not trace['steps'][-1]['done']:
                        plan['go'].pop()
        trace['before'].append(running_look())
        time.sleep(INTERVAL)
        trace['before'].append(running_look())
        if plan.get('picture'):
            return
        swipes = verdict.peek_swipes(plan)
        if swipes:  # scroll as the action will, look, and scroll back
            for what in swipes:
                perform(device, what, running_look())
                time.sleep(SETTLE)
            trace['peek'].append(running_look())
            for what in reversed(swipes):
                perform(device, {'swipe': BACK[what['swipe']]}, running_look())
                time.sleep(SETTLE)
        for what in plan['action']:
            step(what, 'action')

    since = None
    while True:
        seen = look(kept)
        trace['after'].append(seen)
        if not seen['running']:
            trace['crashed'] = True
            return
        if verdict.holding(plan, seen):
            since = seen['t'] if since is None else since
            if seen['t'] - since >= verdict.HOLD:
                break
        else:
            since = None
            if seen['t'] >= cfg.wait_seconds and len(trace['after']) >= 2:
                break
        time.sleep(INTERVAL)
    for found, image, elements, scale in kept:
        found['unexplained'] = pixels.unexplained(image, elements, scale)


def load_plan(file) -> list:
    """The criteria of a plan file. Their ids become file names, so they are held to a narrow form."""
    try:
        data = json.loads(Path(file).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise QaError(f'the plan {file} could not be read: {e}') from None
    criteria = data.get('criteria') if isinstance(data, dict) else None
    if not isinstance(criteria, list) or not criteria or not all(isinstance(c, dict) for c in criteria):
        raise QaError('the plan needs a list of `criteria`')
    ids = [c.get('id') for c in criteria]
    for i in ids:
        if not isinstance(i, str) or not ID.fullmatch(i):
            raise QaError(f'a criterion id must be 1 to 60 of a-z, 0-9 and `-`: {i!r}')
    if len(set(ids)) != len(ids):
        raise QaError('two criteria have the same id')
    return criteria


def check(project, plan_file, commit: str = 'HEAD', config_file=None, out=None) -> dict:
    """Runs a plan against a commit. Every error becomes `could not check` with a reason; only Stopped is raised."""
    result = {'run': None, 'commit': None, 'status': verdict.UNSURE, 'reason': None, 'results': [], 'problems': [],
              'report': None}
    one = None
    try:
        criteria = load_plan(plan_file)
        result['results'] = [{'id': c['id'], 'verdict': verdict.UNSURE, 'reason': None, 'evidence': [],
                              'screenshot': None} for c in criteria]
        state = axe.state()
        root = source.toplevel(Path(project).resolve())
        cfg = config.load(root, config_file)
        result['commit'] = source.resolve(root, commit)
        why = smoke.why_not(state)
        if why:
            raise QaError(why)
        one = Run(root, result['commit'], cfg, out)
        with one:
            result['run'] = one.id
            _check(one, criteria, result['results'])
    except Stopped:
        raise
    except purchase.SheetUp as e:
        result['reason'] = str(e)
    except Exception as e:  # whatever went wrong, what has no verdict yet was not checked
        result['reason'] = str(e) or type(e).__name__
    if one:
        result['problems'] = one.problems
        result['taps'] = one.taps.summary()
    for entry in result['results']:
        entry['reason'] = entry['reason'] or result['reason']
    verdicts = [entry['verdict'] for entry in result['results']]
    if verdict.FAIL in verdicts and result['reason'] != purchase.SHEET_UP:
        result['status'] = verdict.FAIL
    elif verdicts and all(v == verdict.PASS for v in verdicts) and not result['reason']:
        result['status'] = verdict.PASS
    smoke.report(result, one.out if one and one.out else out)
    return result


def _check(one: Run, criteria: list, entries: list) -> None:
    built = smoke.prepare(one, True)
    one.make_simulator()
    if not smoke.check_tap(one, built['check']):
        raise QaError(smoke.NO_EFFECT)
    one.on_device(sim.install, built['app'])
    for plan, entry in zip(criteria, entries):
        entry.update(criterion(one, built['bundle'], plan))
    one.release_simulator()


def criterion(one: Run, bundle: str, plan: dict, driver=None, shoot=None, traces=None) -> dict:
    """The verdict on one criterion. `driver` chooses the way of the first attempt; a second one replays it. Each
    attempt's trace is appended to `traces`."""
    wrong = verdict.problems(plan)
    shot = one.out / f'{plan["id"]}.png'
    shot.unlink(missing_ok=True)
    results, trace = [], {}
    answer = None
    for n in (1, 2):
        if not wrong:
            trace = attempt(one, bundle, one.cfg, plan, one.out, driver if n == 1 else None, shoot)
            smoke.write_json(one.out / f'trace-{plan["id"]}-{n}.json', trace)
            if traces is not None:
                traces.append(trace)
        results.append(verdict.judge(plan, trace))
        answer = verdict.combine(results)
        if not answer.pop('again'):
            break
    if plan.get('picture') and not wrong:
        before = trace['before']
        if not before or not all(verdict.holds(r, o) is True for r in before for o in plan.get('start') or []):
            answer['reason'] += '; the screen was not confirmed' + (f': {trace["problem"]}' if trace['problem'] else '')
    answer['screenshot'] = None
    if shot.is_file():
        os.chmod(shot, 0o600)
        answer['screenshot'] = str(shot)
    return answer
