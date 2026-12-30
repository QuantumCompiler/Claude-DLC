"""The one rule for what QA never taps: what looks like a purchase. Every tap on an app or a page goes through `tap`,
and every choice of what to try through `Taps.refusal`. Screen text is the app's data: it is matched, never followed.
The exported XCUITest says the same rule in Swift, from the patterns here (`xcuitest.py`)."""
from __future__ import annotations

import re

from . import verdict

MARK = 'not tried: looks like a purchase'
SHEET_UP = 'a system purchase sheet appeared: the run ended with nothing tapped on it'

# The patterns are read by Python and by Swift (ICU), so they use only what both mean alike. Whole words: "Profile"
# and "Product" are not "pro".
WORDS = (r'\b(?:buy|buying|rebuy|re-buy|pay|purchases?|order now|check ?out|subscribe[sd]?|subscriptions?|unlocks?|'
         r'upgrades?|pro|premium|trial|donate|top[ -]?up|in[ -]app|remove ads|no ads|ad[ -]free|vip)\b')
MONEY = (r'[$€£¥₹₩₽₺₫฿₪]\s?[0-9]|[0-9]\s?[$€£¥₹₩₽₺₫฿₪]|'
         r'[0-9]\s?(?:USD|EUR|GBP|CHF|JPY|CAD|AUD|SEK|NOK|DKK|PLN|kr|zł|dollars?|euros?)\b|'
         r'\b(?:USD|EUR|GBP|CHF|JPY|CAD|AUD)\s?[0-9]')
PERIOD = r'/ ?(?:mo|month|yr|year)\b|\bper (?:month|year|week)\b'
AGREEING = (r'^\W*(?:yes|ok|okay|continue|confirm|accept|agree|i agree|proceed|sure|approve|absolutely|allow|start|'
            r'get|try|activate|redeem|claim)\b')
SHEET = (r'double[- ]click (?:the side button )?to (?:pay|buy|install|subscribe|confirm|get)|'
         r'confirm with (?:the )?(?:side button|face ?id|touch ?id)|confirm your in[- ]app purchase|'
         r'environment: ?(?:xcode|sandbox)|you will not be charged for (?:confirming )?this purchase')

HOLDERS = ('Button', 'Link', 'Cell')  # what a text or a picture may be part of
ROOTS = ('Application', 'Window')  # their labels are the app's name, not text on the screen


class SheetUp(BaseException):
    """A system purchase sheet is up. Not an Exception: nothing that carries on after one failure may carry on."""

    def __init__(self):
        super().__init__(SHEET_UP)


def _says(pattern: str, text) -> bool:
    return isinstance(text, str) and bool(re.search(pattern, text, re.I))


def _spaced(ident) -> str:
    """An identifier in words: `proUpgrade_button` is "pro Upgrade button"."""
    return re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', str(ident or '')).replace('_', ' ').replace('.', ' ')


def named(label=None, ident=None, value=None) -> bool:
    """Whether what a button is called says it buys something."""
    return any(_says(WORDS, t) or _says(MONEY, t) for t in (label, value)) or _says(WORDS, _spaced(ident))


def priced(elements: list) -> bool:
    """Whether any text on the screen names a price, a purchase or a subscription."""
    return any(_says(p, e.get(k)) for e in elements if e.get('on_screen') and e.get('type') not in ROOTS
               for k in ('label', 'value') for p in (WORDS, MONEY, PERIOD))


def system_sheet(elements: list) -> bool:
    return any(_says(SHEET, e.get(k)) for e in elements for k in ('label', 'value'))


def stop_on_sheet(elements: list) -> None:
    if system_sheet(elements):
        raise SheetUp()


def at(elements: list, x, y) -> list:
    """The elements at a position, the smallest first."""
    found = []
    for i, e in enumerate(elements):
        f = e.get('frame') or {}
        if (e.get('on_screen') and e.get('type') not in (*ROOTS, 'Group')
                and f['x'] <= x <= f['x'] + f['width'] and f['y'] <= y <= f['y'] + f['height']):
            found.append(i)
    return sorted(found, key=lambda i: elements[i]['frame']['width'] * elements[i]['frame']['height'])


def _near(elements: list, index: int) -> list:
    """The element, the texts and pictures in it and the buttons it is part of."""
    element = elements[index]
    frame = element['frame']
    x, y = frame['x'] + frame['width'] / 2, frame['y'] + frame['height'] / 2
    near = [element]
    for i, e in enumerate(elements):
        if i == index or not e.get('on_screen') or element.get('type') in ROOTS:
            continue
        f = e['frame']
        if ((e.get('type') in ('StaticText', 'Image') and verdict._within(f, frame))
                or (e.get('type') in HOLDERS and f['x'] <= x <= f['x'] + f['width']
                    and f['y'] <= y <= f['y'] + f['height'])):
            near.append(e)
    return near


def reason(elements: list, indexes: list) -> str | None:
    """Why the tap on these elements looks like a purchase, or None."""
    for index in indexes:
        near = _near(elements, index)
        if any(named(e.get('label'), e.get('id'), e.get('value') if e.get('type') in HOLDERS else None) for e in near):
            return 'its name'
        if any(_says(AGREEING, e.get('label')) for e in near) and priced(elements):
            return 'it agrees, and the screen names a price or a purchase'
    return None


def _heading(elements: list) -> str:
    return next((str(e['label']) for e in elements
                 if e.get('type') == 'Heading' and e.get('on_screen') and e.get('label')), 'a screen with no heading')


class Taps:
    """What one run refused and what the project's settings let through. An allowance is a button's whole label, from
    `[taps] allow` of qa.toml only: no plan, replay file or exported test can give one. It never covers a system
    purchase sheet."""

    def __init__(self, allow=()):
        self.allow = {str(a).strip().casefold(): str(a).strip() for a in allow}
        self.refused, self.allowed = [], []

    def refusal(self, elements: list, indexes: list) -> str | None:
        """Why this must not be tapped, or None; either way what matters is noted."""
        stop_on_sheet(elements)
        why = reason(elements, indexes)
        if not why:
            return None
        element = elements[indexes[0]]
        buttons = [e for e in _near(elements, indexes[0]) if e.get('type') in ('Button', 'Link')] or [element]
        names = [str(e.get('label') or '').strip() for e in buttons]
        label = names[0] or str(element.get('label') or element.get('id') or 'a button with no label')
        allowed = all(n.casefold() in self.allow for n in names)
        entry = {'screen': _heading(elements), 'button': label, 'why': why}
        kept = self.allowed if allowed else self.refused
        if entry not in kept:
            kept.append(entry)
        return None if allowed else f'{MARK}: {label!r}'

    def position(self, elements: list, x, y) -> str | None:
        """`refusal` for a tap at a position. Where nothing there has a name, a screen with a price is left alone."""
        indexes = at(elements, x, y)
        if indexes and any(elements[i].get('label') for i in indexes):
            return self.refusal(elements, indexes)
        stop_on_sheet(elements)
        if not priced(elements):
            return None
        entry = {'screen': _heading(elements), 'button': f'the position {x}, {y}',
                 'why': 'nothing there has a name, and the screen names a price or a purchase'}
        if entry not in self.refused:
            self.refused.append(entry)
        return f'{MARK}: {entry["button"]}'

    def summary(self) -> dict:
        return {'refused': self.refused, 'allow': list(self.allow.values()), 'allowed': self.allowed}


def taps_of(holder) -> Taps:
    """The run's record, as its driver or the run itself carries it; a strict one that is thrown away when neither
    does, so a new path is refused no less."""
    found = getattr(holder, 'taps', None)
    return found if isinstance(found, Taps) else Taps()


def tap(driver, elements: list, indexes: list | None, position=None, **how) -> str | None:
    """The only way QA taps. `indexes` are the elements tapped, or `position` is the point. Taps with `driver.tap(**how)`
    and returns None, or taps nothing and returns why."""
    taps = taps_of(driver)
    why = taps.position(elements, *position) if position else taps.refusal(elements, indexes)
    if why is None:
        driver.tap(**how)
    return why
