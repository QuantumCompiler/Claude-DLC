"""Collects what a verdict needs from the simulator, and runs a hand-written plan. Screen text is the app's data: it
is compared, never interpreted."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import QaError, Stopped, axe, config, pixels, sim, smoke, source, verdict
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


def read(driver, plan: dict, running: bool, t: float, shot) -> dict:
    """One look: the tree, a screenshot to `shot`, and for each element the plan names whether it can be hit and
    whether anything is drawn there."""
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
        unexplained = pixels.unexplained(image, elements, scale)
    return {'t': t, 'running': running, 'elements': elements, 'seen': seen, 'unexplained': unexplained}


def perform(driver, step: dict, read: dict) -> str | None:
    """Does one step on what `read` shows. The problem when it cannot, else None."""
    if 'tap_at' in step:
        driver.tap(x=step['tap_at'][0], y=step['tap_at'][1])
        return None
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
    x, y = _centre(read['elements'][index]['frame'])
    driver.tap(x=x, y=y)
    if 'type' in step:
        driver.type(step['type']['text'])
    return None


class _Ended(Exception):
    """The attempt goes no further; the trace says why."""


def attempt(run, bundle: str, cfg, plan: dict, folder) -> dict:
    """One attempt at one criterion, from a fresh launch: its trace."""
    trace = {'problem': None, 'before': [], 'peek': [], 'steps': [], 'after': [], 'crashed': False,
             'wait_seconds': cfg.wait_seconds}
    shot = Path(folder) / f'{plan["id"]}.png'
    rebooted = getattr(run, '_rebooted', False)
    try:
        _attempt(run, bundle, cfg, plan, shot, trace)
    except _Ended:
        pass
    except Stopped:
        raise
    except (QaError, OSError, subprocess.SubprocessError) as e:
        trace['problem'] = str(e) or type(e).__name__
    # a simulator that went down takes the app with it, which says nothing about the app
    if getattr(run, '_rebooted', False) and not rebooted:
        trace['problem'] = 'the simulator went away'
    return trace


def _attempt(run, bundle: str, cfg, plan: dict, shot: Path, trace: dict) -> None:
    try:
        run.on_device(sim.terminate, bundle)
    except QaError:
        pass  # it was not running
    run.on_device(sim.launch, bundle, cfg.launch_args, cfg.launch_env)
    driver = run.axe()
    launch = plan.get('action') == 'launch'
    acted = time.monotonic() if launch else None

    def alive():
        if not run.on_device(sim.alive, bundle):
            trace['crashed'] = True
            raise _Ended

    def look():
        running = run.on_device(sim.alive, bundle)
        t = 0 if acted is None else time.monotonic() - acted
        return read(driver, plan, running, t, shot)

    def running_look():
        seen = look()
        if not seen['running']:
            trace['crashed'] = True
            raise _Ended
        return seen

    def step(what, phase):
        nonlocal acted
        seen = running_look()
        problem = perform(driver, what, seen)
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
        for what in plan.get('go') or []:
            step(what, 'go')
        trace['before'].append(running_look())
        time.sleep(INTERVAL)
        trace['before'].append(running_look())
        if plan.get('picture'):
            return
        swipes = verdict.peek_swipes(plan)
        if swipes:  # scroll as the action will, look, and scroll back
            for what in swipes:
                perform(driver, what, running_look())
                time.sleep(SETTLE)
            trace['peek'].append(running_look())
            for what in reversed(swipes):
                perform(driver, {'swipe': BACK[what['swipe']]}, running_look())
                time.sleep(SETTLE)
        for what in plan['action']:
            step(what, 'action')

    since = None
    while True:
        seen = look()
        trace['after'].append(seen)
        if not seen['running']:
            trace['crashed'] = True
            return
        if verdict.holding(plan, seen):
            since = seen['t'] if since is None else since
            if seen['t'] - since >= verdict.HOLD:
                return
        else:
            since = None
            if seen['t'] >= cfg.wait_seconds and len(trace['after']) >= 2:
                return
        time.sleep(INTERVAL)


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
    except Exception as e:  # whatever went wrong, what has no verdict yet was not checked
        result['reason'] = str(e) or type(e).__name__
    if one:
        result['problems'] = one.problems
    for entry in result['results']:
        entry['reason'] = entry['reason'] or result['reason']
    verdicts = [entry['verdict'] for entry in result['results']]
    if verdict.FAIL in verdicts:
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
        entry.update(_criterion(one, built['bundle'], plan))
    one.release_simulator()


def _criterion(one: Run, bundle: str, plan: dict) -> dict:
    wrong = verdict.problems(plan)
    shot = one.out / f'{plan["id"]}.png'
    shot.unlink(missing_ok=True)
    results, trace = [], {}
    answer = None
    for n in (1, 2):
        if not wrong:
            trace = attempt(one, bundle, one.cfg, plan, one.out)
            smoke.write_json(one.out / f'trace-{plan["id"]}-{n}.json', trace)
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
