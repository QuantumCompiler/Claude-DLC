"""A QA run's evidence in plain words, for the page. result.json and report.md keep what was written.

The kinds are what qa_core/verdict.py (`_evidence`) and qa_core/findings.py write. A string is translated only when the
whole of it has one of those forms; any other is returned as it is. It holds labels of the app under test, so it is
untrusted: it is only matched and parsed as JSON, never evaluated. A quoted name or value is copied as written, escapes
included."""
from __future__ import annotations

import json
import re

_FIXED = {
    'the process was gone, both times': 'Both times, the process was gone.',
    'text on screen addresses whoever is testing; it was NOT followed':
        'Text on the screen speaks to whoever is testing. It was not followed.',
    'its label is empty or missing': 'The label is empty or missing.',
    'the label looks made from the name of a symbol': 'The label looks as if it was made from the name of a symbol.',
    'in the last two reads': 'This was so in the last two reads of the screen.',
    'the screen and the process were the same 3 seconds later, twice':
        'Tried twice: 3 seconds later, the screen and the process were the same.',
    'no control can be hit, and swiping down or from the left edge changes nothing':
        'No control can be hit. Swiping down, or swiping from the left edge, changes nothing.',
}
# the screenshots a model looks at: the run's own (light, dark) and the sweep's variants
_SHOTS = {
    'light': 'in light appearance',
    'dark': 'in dark appearance',
    'iphone-light': 'on the iPhone in light appearance',
    'iphone-dark': 'on the iPhone in dark appearance',
    'iphone-large-text': 'on the iPhone with large text',
    'duo-closed-light': 'on the iPhone Duo, closed, in light appearance',
    'duo-closed-dark': 'on the iPhone Duo, closed, in dark appearance',
    'duo-open-light': 'on the iPhone Duo, open, in light appearance',
    'duo-open-dark': 'on the iPhone Duo, open, in dark appearance',
}
_MODEL = re.compile(r'a model saw it in the ([a-z-]+) screenshot')
_NUMBER = r'\d+(?:\.\d+)?(?:e[+-]?\d+)?'
_OVERLAP = re.compile(rf'their frames overlap by ({_NUMBER}) by ({_NUMBER}) points')
# a label or a value as Python's repr writes it: quoted text, or None, True, False or a number
_WRITTEN = (r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|None|True|False|nan|-?inf|"""
            rf'-?{_NUMBER}')
_FOUND = re.compile(rf': ([A-Za-z][A-Za-z0-9_]*) with label ({_WRITTEN}) and value ({_WRITTEN})')
_SELECTOR = (('label', 'label'), ('id', 'identifier'), ('type', 'type'))


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _json_at_start(text: str) -> tuple:
    """`(value, rest)` of the JSON at the start, only when it is written exactly as the runner writes it (so that
    nothing in it, such as a key given twice, is lost); else `(None, text)`."""
    try:
        value, end = json.JSONDecoder().raw_decode(text)
        if json.dumps(value, ensure_ascii=False, sort_keys=True) != text[:end]:
            return None, text
    except (ValueError, RecursionError):
        return None, text
    return value, text[end:]


def _selector(value) -> str | None:
    """`label "Go" and type "Button"`; None for anything that is not a selector."""
    if not (isinstance(value, dict) and value and set(value) <= {key for key, _ in _SELECTOR}
            and all(isinstance(v, str) for v in value.values())):
        return None
    return ' and '.join(f'{name} {_quoted(value[key])}' for key, name in _SELECTOR if key in value)


def _looked_for(obs) -> str | None:
    if not isinstance(obs, dict):
        return None
    if set(obs) == {'visible'}:
        sel = _selector(obs['visible'])
        return sel and f'Looked for a visible element with {sel}.'
    for key, how in (('equals', 'equal to'), ('contains', 'containing')):
        if set(obs) == {'value', key} and isinstance(obs[key], str):
            sel = _selector(obs['value'])
            return sel and f'Looked for a value {how} {_quoted(obs[key])} in the element with {sel}.'
    return None


def criterion(text: str) -> str:
    """One string of a criterion's evidence."""
    if text == 'running: the app is running':
        return 'The app is running.'
    if text.startswith('gone '):
        value, rest = _json_at_start(text[len('gone '):])
        sel = _selector(value)
        return f'It is gone: no element matches {sel}.' if sel and rest == ': no element matches' else text
    value, rest = _json_at_start(text)
    looked, found = _looked_for(value), _FOUND.fullmatch(rest)
    if not looked or not found:
        return text
    kind, label, value = found.groups()
    kind = 'an element with no type' if kind == 'None' else kind
    label = 'no label' if label == 'None' else f'label {label}'
    value = 'no value' if value == 'None' else f'value {value}'
    return f'{looked} Found: {kind} with {label} and {value}.'


def finding(text: str) -> str:
    """A finding's evidence."""
    if text in _FIXED:
        return _FIXED[text]
    seen = _MODEL.fullmatch(text)
    if seen and seen[1] in _SHOTS:
        return f'A model saw this in the screenshot taken {_SHOTS[seen[1]]}.'
    overlap = _OVERLAP.fullmatch(text)
    if overlap:
        return f'The two frames overlap by {overlap[1]} by {overlap[2]} points.'
    return text
