"""Pass, fail or could not check, from what was read on screen. Pure: it runs no program and calls no model.

The one aim is no wrong pass: whatever is unclear is `could not check`."""
from __future__ import annotations

import json

PASS, FAIL, UNSURE = 'pass', 'fail', 'could not check'
HOLD = 3.0  # seconds a result must hold, to the last read, before it passes

PLAN_KEYS = ('id', 'text', 'picture', 'go', 'start', 'action', 'screen', 'expect')
SELECTOR_KEYS = ('label', 'id', 'type')
STEP_KINDS = ('tap', 'type', 'swipe', 'tap_at')
SWIPES = ('up', 'down', 'left', 'right')


def _shown(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _selector_problems(sel, where: str) -> list:
    if not isinstance(sel, dict):
        return [f'{where}: the selector is not an object']
    found = [f'{where}: unknown selector key `{k}`' for k in sel if k not in SELECTOR_KEYS]
    found += [f'{where}: `{k}` is not a string' for k in SELECTOR_KEYS if k in sel and not isinstance(sel[k], str)]
    if not sel.get('label') and not sel.get('id'):
        found.append(f'{where}: a selector needs a label or an id')
    return found


def identity(elements: list) -> list:
    """All that is on screen, as `[type, label, value]` in no order of the tree's: what a screen with no heading is
    known by. The app's own element, the first, is left out."""
    return sorted([str(e.get('type')), str(e.get('label') or ''), '' if e.get('value') is None else str(e['value'])]
                  for e in (elements or [])[1:]
                  if e.get('on_screen') and (e.get('label') or e.get('value') is not None or e.get('type') == 'Button'))


def _same_screen(read: dict, wanted: list):
    """True when exactly what `wanted` lists is on screen and its buttons can be hit and are drawn; else None, never
    False: a screen that differs in anything may still be the one, so it neither passes nor fails."""
    elements = read.get('elements') or []
    if not elements or identity(elements) != wanted:
        return None
    screen, seen, buttons = elements[0]['frame'], read.get('seen') or {}, []
    for i, e in enumerate(elements):
        if i and e.get('on_screen') and e.get('type') == 'Button' and e.get('label'):
            f = e['frame']
            x, y = f['x'] + f['width'] / 2, f['y'] + f['height'] / 2
            if (screen['x'] <= x < screen['x'] + screen['width']
                    and screen['y'] <= y < screen['y'] + screen['height']):
                buttons.append(seen.get(str(i)) or {})
    return True if buttons and all(b.get('hit') is True and b.get('drawn') is True for b in buttons) else None


def _observation_problems(obs, where: str) -> list:
    keys = set(obs) if isinstance(obs, dict) else set()
    if keys == {'same_screen'}:  # only `plan.first_screen` writes it
        listed = obs['same_screen']
        whole = (isinstance(listed, list) and listed and all(
            isinstance(e, list) and len(e) == 3 and all(isinstance(v, str) for v in e) for e in listed))
        return [] if whole else [f'{where}: `same_screen` is not a list of elements']
    if keys in ({'visible'}, {'gone'}):
        return _selector_problems(obs[next(iter(keys))], where)
    if keys == {'running'}:
        return [] if obs['running'] is True else [f'{where}: `running` can only be true']
    if keys in ({'value', 'equals'}, {'value', 'contains'}):
        found = _selector_problems(obs['value'], where)
        if 'equals' in keys and not isinstance(obs['equals'], str):
            found.append(f'{where}: `equals` is not a string')
        if 'contains' in keys and (not isinstance(obs['contains'], str) or not obs['contains']):
            found.append(f'{where}: `contains` is not a non-empty string')
        return found
    return [f'{where}: unknown observation']


def _step_problems(step, where: str) -> list:
    if not isinstance(step, dict) or len(step) != 1 or next(iter(step)) not in STEP_KINDS:
        return [f'{where}: unknown step']
    kind, what = next(iter(step.items()))
    if kind == 'tap':
        return _selector_problems(what, where)
    if kind == 'type':
        if not isinstance(what, dict) or set(what) != {'into', 'text'} or not isinstance(what['text'], str):
            return [f'{where}: `type` takes `into` and `text`']
        return _selector_problems(what['into'], where)
    if kind == 'swipe':
        return [] if what in SWIPES else [f'{where}: unknown swipe']
    return [f'{where}: a step by position (`tap_at`) never passes a criterion']


def target(step: dict):
    """The selector a step acts on; None for a swipe or a position."""
    if 'tap' in step:
        return step['tap']
    if 'type' in step:
        return step['type']['into']
    return None


def _selector(obs: dict):
    """The selector an observation reads; None for `running`."""
    for kind in ('visible', 'gone', 'value'):
        if kind in obs:
            return obs[kind]
    return None


def _overlap(a: dict, b: dict) -> bool:
    """Whether two selectors could name the same element: they share a label or an id and disagree on nothing."""
    return (any(k in a and a.get(k) == b.get(k) for k in ('label', 'id'))
            and all(a[k] == b[k] for k in a if k in b))


def problems(plan) -> list:
    """Why a plan can never pass; [] when it can."""
    if not isinstance(plan, dict):
        return ['the criterion is not an object']
    found = [f'unknown key `{k}`' for k in plan if k not in PLAN_KEYS]
    picture = bool(plan.get('picture'))
    launch = plan.get('action') == 'launch'
    lists = {}
    for name in ('go', 'start', 'action', 'expect'):
        value = plan.get(name, [])
        if name == 'action' and launch:
            value = []
        if not isinstance(value, list):
            found.append(f'`{name}` is not a list')
            value = []
        lists[name] = value
    steps, typed, swiped = [], [], False
    for name in ('go', 'action'):
        for step in lists[name]:
            wrong = _step_problems(step, name)
            found += wrong
            if not wrong:
                steps.append(step)
                if 'type' in step:
                    typed.append(step['type']['into'])
                swiped = swiped or (name == 'action' and 'swipe' in step)
    for obs in lists['start']:
        found += _observation_problems(obs, 'start')
    if picture:
        return found  # judged by a person: it needs only a way to its screen
    if not launch and not lists['action']:
        found.append('there is no action')
    if not launch and not lists['start']:
        found.append('`start` is empty')
    if launch and lists['go']:
        found.append('`launch` cannot follow `go` steps')

    expect = []
    for obs in lists['expect']:
        wrong = _observation_problems(obs, 'expect')
        found += wrong
        if not wrong:
            expect.append(obs)
    if not lists['expect']:
        found.append('`expect` is empty')
    elif all('running' in o for o in lists['expect'] if isinstance(o, dict)):
        found.append('nothing is expected but that the app runs')
    for obs in expect:
        if 'gone' in obs and swiped:
            found.append('`gone` after a swipe: what scrolled away was not removed')
        if 'gone' in obs and launch:
            found.append('`gone` after a launch: it was never seen')
        sel = _selector(obs)
        if sel and any(_overlap(sel, into) for into in typed):
            found.append(f'an expectation reads the field that was typed into: {_shown(sel)}')

    screen = plan.get('screen')
    if screen is None:
        found.append('there is no `screen`')
    elif not isinstance(screen, dict) or set(screen) not in ({'visible'}, {'same_screen'}):
        found.append('`screen` must be a `visible` observation')
    else:
        wrong = _observation_problems(screen, 'screen')
        found += wrong
        if not wrong and 'visible' in screen and any(
                _selector(o) and _overlap(screen['visible'], _selector(o)) for o in expect):
            found.append('`screen` names the same element as an expectation')
    return found


def peek_swipes(plan: dict) -> list:
    """The swipes to try alone before the action. A list does not report what is scrolled away, so where a tap or
    typing is followed by a scroll, what comes into view may have been there all along. [] when there is no such mix."""
    action = plan.get('action')
    if not isinstance(action, list) or all('swipe' in s for s in action):
        return []
    if not any(_selector(o) and 'gone' not in o for o in plan.get('expect') or []):
        return []
    return [s for s in action if 'swipe' in s]


def _fits(element: dict, sel: dict) -> bool:
    return all(element.get(k) == v for k, v in sel.items())


def _within(inner: dict, outer: dict) -> bool:
    return (inner['x'] >= outer['x'] - 1 and inner['y'] >= outer['y'] - 1
            and inner['x'] + inner['width'] <= outer['x'] + outer['width'] + 1
            and inner['y'] + inner['height'] <= outer['y'] + outer['height'] + 1)


def match(read: dict, sel: dict) -> tuple:
    """`(state, index)` of the element a selector names: yes, covered, ambiguous, offscreen or absent."""
    elements = read.get('elements') or []
    found = [i for i, e in enumerate(elements) if _fits(e, sel)]
    if not found:
        return 'absent', None
    shown = [i for i in found if elements[i].get('on_screen')]
    if not shown:
        return 'offscreen', None
    if len(shown) > 1:
        # a button and the text and picture it is made of are one thing
        buttons = [i for i in shown if elements[i].get('type') == 'Button']
        if len(buttons) != 1 or not all(
                elements[i].get('type') in ('StaticText', 'Image')
                and _within(elements[i]['frame'], elements[buttons[0]]['frame'])
                for i in shown if i != buttons[0]):
            return 'ambiguous', None
        shown = buttons
    index = shown[0]
    seen = (read.get('seen') or {}).get(str(index)) or {}
    return ('yes' if seen.get('hit') is True and seen.get('drawn') is True else 'covered'), index


def _value_holds(element: dict, obs: dict) -> bool:
    value = element.get('value')
    text = element.get('label') if value is None else value
    if text is None:
        return False
    return str(text) == obs['equals'] if 'equals' in obs else obs['contains'] in str(text)


def holds(read: dict, obs: dict):
    """True, False, or None when it cannot be told."""
    if 'running' in obs:
        running = read.get('running')
        return running if running in (True, False) else None
    if 'same_screen' in obs:
        return _same_screen(read, obs['same_screen'])
    state, index = match(read, _selector(obs))
    if 'visible' in obs:
        return {'yes': True, 'absent': False}.get(state)
    if 'gone' in obs:
        return {'absent': True, 'yes': False}.get(state)
    if state == 'yes':
        return _value_holds(read['elements'][index], obs)
    return False if state == 'absent' else None


def holding(plan: dict, read: dict) -> bool:
    """The app runs, the screen is the named one and everything expected is true."""
    return (read.get('running') is True and holds(read, plan['screen']) is True
            and all(holds(read, o) is True for o in plan['expect']))


def _answer(verdict: str, reason: str, evidence=()) -> dict:
    return {'verdict': verdict, 'reason': reason, 'evidence': list(evidence)}


def _anywhere(read: dict, obs: dict) -> bool:
    """Whether an expectation may already be true: any element in the tree counts, seen or not."""
    found = [e for e in read.get('elements') or [] if _fits(e, _selector(obs))]
    return bool(found) if 'visible' in obs else any(_value_holds(e, obs) for e in found)


def _same_element(a: dict, b: dict) -> bool:
    if a.get('type') != b.get('type'):
        return False
    return bool(a.get('id') and a.get('id') == b.get('id') or a.get('label') and a.get('label') == b.get('label')
                or a.get('frame') == b.get('frame'))


def _evidence(read: dict, obs: dict) -> str:
    if 'running' in obs:
        return 'running: the app is running'
    if 'same_screen' in obs:
        return f'same_screen: all {len(obs["same_screen"])} elements of the first screen, and no other'
    if 'gone' in obs:
        return f'gone {_shown(obs["gone"])}: no element matches'
    element = read['elements'][match(read, _selector(obs))[1]]
    return (f'{_shown(obs)}: {element.get("type")} with label {element.get("label")!r} '
            f'and value {element.get("value")!r}')


def judge(plan: dict, trace: dict) -> dict:
    """`{verdict, reason, evidence}` for one attempt at one criterion."""
    if isinstance(plan, dict) and plan.get('picture'):
        return _answer(UNSURE, 'only a picture can settle this: look at the screenshot')
    wrong = problems(plan)
    if wrong:
        return _answer(UNSURE, 'the plan can never pass: ' + '; '.join(wrong))
    if trace.get('problem'):
        return _answer(UNSURE, str(trace['problem']))

    launch = plan['action'] == 'launch'
    crashed = bool(trace.get('crashed'))
    before, done = trace.get('before') or [], trace.get('steps') or []
    after = trace.get('after') or []
    acted = [s for s in done if s.get('phase') == 'action']
    if crashed and not launch and not acted:
        return _answer(UNSURE, 'the app stopped before the action was reached')
    if not launch:
        if len(before) < 2:
            failed = next((s.get('problem') for s in done if s.get('done') is not True), None)
            return _answer(UNSURE, failed or 'the state before the action was not read twice')
        if not all(r.get('running') is True and all(holds(r, o) is True for o in plan['start']) for r in before):
            return _answer(UNSURE, 'the starting state was not confirmed')

    planned = [('go', s) for s in plan.get('go', [])] + ([] if launch else [('action', s) for s in plan['action']])
    for s in done:
        if s.get('done') is not True or s.get('problem'):
            return _answer(UNSURE, s.get('problem') or f'a step was not done: {_shown(s.get("step"))}')
    taken = [(s.get('phase'), s.get('step')) for s in done]
    if taken != planned[:len(taken)] or (len(taken) != len(planned) and not crashed):
        return _answer(UNSURE, 'not every step of the plan was done')
    for s in done:
        sel = target(s['step'])
        if sel is not None and match(s.get('read') or {}, sel)[0] != 'yes':
            return _answer(UNSURE, f'the target of a step was not clearly on screen: {_shown(sel)}')

    expect = plan['expect']
    peek = trace.get('peek') or []
    if peek_swipes(plan) and not peek:
        return _answer(UNSURE, 'what a scroll alone shows was not seen before the action')
    earlier = before + peek + [s.get('read') or {} for s in acted]
    for obs in expect:
        if 'gone' in obs:
            if not all(match(r, obs['gone'])[0] == 'yes' for r in before):
                return _answer(UNSURE, f'it was not clearly there before the action: {_shown(obs["gone"])}')
        elif 'running' not in obs and any(
                holds(r, obs) is True if 'same_screen' in obs else _anywhere(r, obs) for r in earlier):
            return _answer(UNSURE, f'already true before the action: {_shown(obs)}')

    for s in done:
        if 'type' in s['step']:
            field = s['read']['elements'][match(s['read'], s['step']['type']['into'])[1]]
            for obs in expect:
                sel = _selector(obs)
                if sel and any(_fits(e, sel) and _same_element(e, field)
                               for r in after for e in r.get('elements') or []):
                    return _answer(UNSURE, f'an expectation reads the field that was typed into: {_shown(sel)}')

    if crashed:
        return _answer(FAIL, 'the app crashed')

    trailing = 0
    while trailing < len(after) and holding(plan, after[-1 - trailing]):
        trailing += 1
    if trailing >= 2 and after[-1]['t'] - after[-trailing]['t'] >= HOLD:
        return _answer(PASS, f'it held on the named screen for {HOLD:g} seconds, to the last read',
                       [_evidence(after[-1], o) for o in [plan['screen'], *expect]])
    if trailing:
        return _answer(UNSURE, 'it was true at the end, but not for long enough')
    if any(all(holds(r, o) is True for o in expect) for r in after):
        if any(holding(plan, r) for r in after):
            return _answer(UNSURE, 'it showed and went away')
        return _answer(UNSURE, 'it was true, but not seen to hold on the named screen')

    wait = trace.get('wait_seconds')
    if len(after) < 2 or wait is None or after[-1]['t'] < wait:
        return _answer(UNSURE, 'the wait was not seen to its end')
    last = after[-2:]
    hidden = any(r.get('unexplained') is not False for r in last)
    failed = []
    for r in last:
        same = bool(before) and r.get('elements') == before[-1].get('elements')
        if r.get('running') is not True or not (holds(r, plan['screen']) is True or same):
            return _answer(UNSURE, 'the named screen was not reached')
        false = [o for o in expect if holds(r, o) is False
                 and not (hidden and _selector(o) and match(r, _selector(o))[0] == 'absent')]
        if not false:
            return _answer(UNSURE, 'it could not be told whether it is false')
        failed = false
    return _answer(FAIL, f'still false after {wait:g} seconds: ' + ', '.join(_shown(o) for o in failed))


def combine(results: list) -> dict:
    """One verdict from the attempts so far; `again` says a fail needs a second, fresh attempt."""
    if not results:
        return _answer(UNSURE, 'nothing was tried') | {'again': False}
    first = results[0]
    if first['verdict'] != FAIL:
        return first | {'again': False}
    if len(results) == 1:
        return _answer(UNSURE, f'failed once, and must fail again: {first["reason"]}', first['evidence']) | {
            'again': True}
    if results[1]['verdict'] == FAIL:
        return results[1] | {'again': False}
    return _answer(UNSURE, f'two runs disagree: {first["reason"]}; then {results[1]["reason"]}') | {'again': False}
