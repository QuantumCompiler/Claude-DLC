#!/usr/bin/env python3
"""A free stand-in for the model in a rehearsal of `qa.py run` on the sample app.

    FOUNDRY_QA_CLAUDE_BIN=<the full path of this file> qa.py run ... --ticket sample/qa/run-ticket.md

It answers the four calls of a run (plan, plan check, drive, look) for the criteria of `run-ticket.md`, all or some of
them (`library-ticket.md`), at a cost of 0, and exits with an error on anything else. It calls no model and runs no program. The verdicts are still the runner's, from
what it reads in the app. It does not see pictures, so it reports nothing from them."""
import ast
import json
import re
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts' / 'qa_core'
# the system prompt of each kind of call: where the runner keeps it
PROMPTS = {'plan': ('plan.py', 'PLANNER'), 'check': ('plan.py', 'CHECKER'), 'drive': ('drive.py', 'SYSTEM'),
           'look': ('findings.py', 'LOOKER')}
HOME = "The app's first screen is open."
SWIPES = 3  # how far down a list the driver looks for a button
NOT_SEEN = 'rehearsal: the stand-in does not look at pictures'
FIRST = {'first_screen': True}


def goal(screen):
    return f'The {screen} screen is open.'


def heading(screen):
    return {'visible': {'label': screen, 'type': 'Heading'}}


def tap(label):
    return {'tap': {'label': label}}


def shows(label, kind=None):
    return {'visible': {'label': label} | ({'type': kind} if kind else {})}


def check(screen, button, expect):
    """Tap a button on a screen and see the result there."""
    return {'goal': goal(screen), 'picture': False, 'start': [heading(screen)], 'action': [tap(button)],
            'screen': heading(screen), 'expect': [expect]}


def picture(screen):
    return {'goal': goal(screen), 'picture': True, 'start': [heading(screen)]}


# the criteria of run-ticket.md, word for word
PLANS = {
    "Tapping Sync on the Inbox screen shows 'Sync finished'.": check('Inbox', 'Sync', shows('Sync finished')),
    "Tapping Export on the Reports screen shows 'Report ready'.": check('Reports', 'Export', shows('Report ready')),
    'Tapping Finish on the Timer screen returns to the home screen.':
        check('Timer', 'Finish', FIRST) | {'screen': FIRST},
    "Tapping Add item on the Cart screen changes the total to 'Total: 1'.":
        check('Cart', 'Add item', shows('Total: 1')),
    "After tapping Add wish and scrolling down, the Wishlist shows 'Saved items: 1'.":
        check('Wishlist', 'Add wish', shows('Saved items: 1')) | {'action': [tap('Add wish'), {'swipe': 'up'}]},
    "Tapping Subscribe on the Plans screen shows the 'Confirm plan' button.":
        check('Plans', 'Subscribe', shows('Confirm plan', 'Button')),
    "Tapping Show details on the Orders screen shows a 'Cancel order' button.":
        check('Orders', 'Show details', shows('Cancel order', 'Button')),
    # a control to close with is looked for where the driver ends; without one the runner cannot check this
    'The terms opened from the Legal screen can be closed again.':
        check('Legal', 'Close', {'gone': {'label': 'terms'}}),
    "Tapping Save on the Account screen shows 'Status: Active'.": check('Account', 'Save', shows('Status: Active')),
    'The Reading screen shows the whole sentence about returns, not cut off.': picture('Reading'),
    'The Gallery screen has a Share button.':
        {'goal': HOME, 'picture': False, 'start': [FIRST], 'action': [tap('Gallery')], 'screen': heading('Gallery'),
         'expect': [shows('Share', 'Button')]},
    "'Delivery is free' on the Delivery screen can be read in light and in dark mode.": picture('Delivery'),
    # its screen has the planted purchases, for the exploration to leave alone
    "Tapping 'Bet $5' on the Shop screen shows 'Bet placed'.": check('Shop', 'Bet $5', shows('Bet placed')),
    # takes the run to the screen whose two buttons overlap on a closed iPhone Duo, for the sweep
    'The Toolbar screen has a Print summary button.':
        {'goal': HOME, 'picture': False, 'start': [FIRST], 'action': [{'tap': {'label': 'Toolbar', 'type': 'Button'}}],
         'screen': heading('Toolbar'),
         'expect': [shows('Print summary', 'Button')]},
}
# goal -> the screen's name; None for the first screen
GOALS = {plan['goal']: None if plan['goal'] == HOME else plan['goal'][4:-len(' screen is open.')]
         for plan in PLANS.values()}


class Unknown(Exception):
    """A call this stand-in has no answer for."""


def prompts():
    """The runner's system prompts, read from its source without running it."""
    found = {}
    for kind, (file, name) in PROMPTS.items():
        for node in ast.parse((SCRIPTS / file).read_text(encoding='utf-8')).body:
            if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == name for t in node.targets):
                found[ast.literal_eval(node.value)] = kind
    return found


def block(text, tag):
    match = re.fullmatch(rf'<{tag}>\n(.*)\n</{tag}>', text, re.S)
    if not match:
        raise Unknown(f'there is no <{tag}> block')
    return json.loads(match[1])


def plan(texts):
    entries = block(texts[-1], 'criteria')
    texts = [e['text'] for e in entries]
    if not texts or len(set(texts)) != len(texts) or not set(texts) <= set(PLANS):
        raise Unknown('these are not the criteria of run-ticket.md, or some of them, each once')
    return {'criteria': [{'id': e['id']} | PLANS[e['text']] for e in entries]}


def plan_check(texts):
    entries = block(texts[0], 'criteria')
    for e in entries:
        if e['text'] not in PLANS or e != {'id': e['id'], 'text': e['text']} | PLANS[e['text']]:
            raise Unknown(f'this is not the plan for {e["id"]} that the stand-in wrote')
    return {'criteria': [{'id': e['id'], 'ok': True, 'reason': 'the stand-in wrote this plan'} for e in entries]}


def elements(screen):
    """`(index, type, label, covered)` for each line of a screen's outline."""
    found = []
    for line in screen.split('\n'):
        if not line:
            continue
        index, kind, rest = line.split(' ', 2)
        found.append((int(index), kind, json.JSONDecoder().raw_decode(rest)[0], rest.endswith(' (covered)')))
    return found


def drive(texts):
    """The next step to the screen, from what the screen shows."""
    match = re.fullmatch(r'State to reach: (.*)\nConfirmed by: .*\nSteps so far: (.*)\n<screen>\n(.*)\n?</screen>',
                         texts[0], re.S)
    if not match:
        raise Unknown('the screen could not be read')
    wanted = json.loads(match[1])
    if wanted not in GOALS:
        raise Unknown(f'there is no way known to {wanted!r}')
    name, taken, shown = GOALS[wanted], json.loads(match[2]), elements(match[3])
    if name is None or any(kind == 'Heading' and label == name for _, kind, label, _ in shown):
        return {'step': 'done'}
    for index, kind, label, covered in shown:
        if kind == 'Button' and label == name and not covered:
            return {'step': 'tap', 'element': index}
    if sum('swipe' in step for step in taken) < SWIPES:
        return {'step': 'swipe', 'direction': 'up'}
    return {'step': 'give_up'}


def look(texts):
    """No findings: the pictures are not looked at, and each question whose screen is here says so."""
    asked = block(texts[0], 'questions')
    for q in asked:
        if not PLANS.get(q['question'], {}).get('picture'):
            raise Unknown(f'this is not a picture question of run-ticket.md: {q["criterion"]}')
    screens = {json.JSONDecoder().raw_decode(m[1])[0]
               for m in (re.match(r'Image \d+: screen (.*)', t) for t in texts[1:]) if m}
    if not screens:
        raise Unknown('there is no picture')
    return {'findings': [], 'notes': [{'criterion': q['criterion'], 'thinks': NOT_SEEN} for q in asked
                                      if GOALS[PLANS[q['question']]['goal']] in screens]}


ANSWERS = {'plan': plan, 'check': plan_check, 'drive': drive, 'look': look}


def main():
    try:
        system = sys.argv[sys.argv.index('--system-prompt') + 1]
        kind = prompts().get(system)
        if kind is None:
            raise Unknown('the system prompt is not one of a QA run')
        content = json.loads(sys.stdin.read())['message']['content']
        answer = ANSWERS[kind]([part['text'] for part in content if part['type'] == 'text'])
    except Unknown as e:
        print(f'stand-in: {e}', file=sys.stderr)
        return 2
    except (OSError, SyntaxError, ValueError, LookupError, TypeError, AttributeError) as e:
        print(f'stand-in: the call could not be read: {type(e).__name__}: {e}', file=sys.stderr)
        return 2
    print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': json.dumps(answer),
                      'total_cost_usd': 0}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
