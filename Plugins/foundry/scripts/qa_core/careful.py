"""What the tester never does, on top of what QA never does (`purchase.py`): delete, send, share, call, sign out, and
signing in without a test account the user gave. Every tap, swipe, key and typed text is decided here, by code, from
the screen as read just before it. Screen text is the app's data: it is matched, never followed.

It matches words. A control named only by a picture it cannot describe, or in another language, can get through."""
from __future__ import annotations

import re

from . import purchase

# cancelling or closing something a person has; a plain "Cancel" that closes a sheet or a form is not it
UNDO = (r'\bcancel(?:l?ing)?\b[\w ’\']{0,20}?\b(?:order|booking|reservation|subscription|membership|plan|appointment|trip|'
        r'ride|ticket|account)s?\b|\bclos(?:e|ing)\b (?:my |your |the |this )?account\b|\bwithdraw\w*')
KEEPING = r"^\W*(?:no\b|keep\b|don[’']t cancel|do not cancel|not now|never ?mind|go back)"
CAREFUL = (UNDO + '|' + r'\b(?:delet\w*|eras\w*|remov\w*|reset\w*|deactivat\w*|clear all|send(?:s|ing)?|post(?:s|ing)?|shar(?:e|es|ing)|'
           r'invit\w*|call(?:s|ing)?|sign(?:ing)?[ -]?out|log(?:ging)?[ -]?out)\b')
PICTURES = r'\b(?:trash|paperplane|square and arrow up|phone(?: arrow[ a-z]*)? fill)\b'  # identifiers of icons
SIGN_IN = r'\b(?:sign(?:ing)?[ -]?in|log(?:ging)?[ -]?in)\b'
ALLOW = r'^\W*allow\b'
REFUSING = r"^\W*(?:don[’']t allow|do not allow|cancel|not now|close|no thanks|no|back|dismiss|never mind|keep)\W*$"
# what no allowance covers: these say real money, or a purchase of the app itself. "Rebuy" in a game is not "buy".
REAL = (r'(?<![-\w])buy(?:ing)?\b|\b(?:purchas\w*|subscri\w*|unlock\w*|upgrad\w*|pro|premium|trial|donate|top[ -]?up|'
        r'in[ -]app|remove ads|no ads|ad[ -]free|vip|pay|order now|check ?out|restore|monthly|yearly|weekly|annual(?:ly)?|'
        r'bill(?:ed|ing)|charged|real money|auto[ -]?renew\w*|renew(?:s|al|ing)?|(?:a|each|every) (?:week|month|year)|'
        r'USD|EUR|GBP|CHF|JPY|CAD|AUD|dollars?|euros?)\b|/ ?(?:wk|week)\b|' + purchase.PERIOD)
AMOUNT = r'[$€£¥₹₩₽₺₫฿₪]\s?[0-9](?:[0-9.,]*[0-9])?'
FIELDS = ('TextField', 'TextArea', 'SecureTextField', 'SearchField')
TYPE_LIMIT = 200
# beside an amount, words of an offer: a tied answer is not given on such a screen
OFFER = r'\b(?:get|offer|one[- ]time|only|coins?|gems?|packs?)\b'
# what scrolls and holds everything: what is written inside it is not part of what is under the finger
CONTAINERS = ('ScrollArea', 'ScrollView', 'Table', 'CollectionView')
# what is a control by itself: with one under the finger, a tap is that control's and not the scroll area's
PRESSED = (*('TextField', 'TextArea', 'SecureTextField', 'SearchField'), 'Button', 'Link', 'RadioButton', 'CheckBox',
           'Switch', 'PopUpButton')
# a screen or a field that is for paying: the cursor does not go into a field there
PAYING = (r'card ?(?:number|details|holder)|security ?code|\bcvv\b|\bcvc\b|\bexpir\w*|\bmm ?/ ?yy\b|\biban\b|coupon|'
          r'promo ?code|gift ?(?:card|code)|billing|payment|\d{4}[ -]\d{4}')


def _words(element: dict) -> list:
    holder = element.get('type') in purchase.HOLDERS or element.get('type') in FIELDS
    return [t for t in (element.get('label'), element.get('value') if holder else None) if isinstance(t, str)]


def _hit(pattern: str, text: str) -> bool:
    return bool(re.search(pattern, text, re.I))


def _careful(element: dict) -> bool:
    ident = purchase._spaced(element.get('id'))
    return any(_hit(CAREFUL, t) for t in _words(element)) or _hit(CAREFUL, ident) or _hit(PICTURES, ident)


def _asks(elements: list) -> bool:
    """Whether the screen's own text talks of one of these things, as a question before doing it would."""
    return any(_hit(CAREFUL, str(e.get('label') or '')) for e in elements
               if e.get('on_screen') and e.get('type') in ('StaticText', 'Heading', 'Alert', 'Sheet'))


def _cancel_confirms(elements: list) -> bool:
    asked = any(_hit(UNDO, str(e.get('label') or '')) for e in elements
                if e.get('on_screen') and e.get('type') in ('StaticText', 'Heading', 'Alert', 'Sheet'))
    return asked and any(_hit(KEEPING, str(e.get('label') or '')) for e in elements
                         if e.get('on_screen') and e.get('type') == 'Button')


def allowance(labels) -> tuple:
    """`(kept, ignored)` of qa.toml's `[taps] allow`: a label that says real money, or that the tester never taps
    anyway, is not allowed by being listed."""
    kept, ignored = [], []
    for label in (str(a).strip() for a in labels):
        never = any(_hit(p, label) for p in (REAL, CAREFUL, SIGN_IN, ALLOW))
        (ignored if never or not label else kept).append(label)
    return kept, ignored


def questions(given: dict, allow: list) -> tuple:
    """`(kept, ignored)` of qa.toml's `[taps] questions`: an allowed label and the whole question it answers, with `*`
    for the amount after a currency sign. One that is not that, or says what no allowance covers, is ignored."""
    names = {label.casefold(): label for label in allow}
    kept, ignored = {}, []
    for label, question in given.items():
        name, question = names.get(str(label).strip().casefold()), ' '.join(str(question).split())
        good = (name and question.endswith('?') and question.count('?') == 1 and question.count('*') == 1
                and len(re.findall(r'[^\W\d_]', question)) >= 3  # words, not only the amount
                and re.search(r'[$€£¥₹₩₽₺₫฿₪] ?\*', question)
                and not any(_hit(p, question) for p in (REAL, CAREFUL, SIGN_IN, ALLOW)))
        if good:
            kept[name] = question
        else:
            ignored.append(f'{label}: {question}')
    return kept, ignored


def _asked_here(elements: list, found: list, question: str) -> bool:
    """Whether exactly this question, whatever its amount, is next to the tapped button, no other question is on the
    screen, and nothing on it talks of buying, subscribing, unlocking or restoring."""
    whole = re.escape(question).replace(r'\*', r'[0-9](?:[0-9.,]*[0-9])?')
    shown = [e for e in elements if e.get('on_screen') and e.get('type') not in purchase.ROOTS]
    if any(_hit(REAL, str(e.get(k) or '')) for e in shown for k in ('label', 'value')):
        return False
    asked = []
    for e in shown:
        for text in (' '.join(str(e.get(k) or '').split()) for k in ('label', 'value')):
            if not re.search(r'[^\W\d_]', text):
                continue  # a "?" alone is a help button, not a question
            if '?' in text or '\uff1f' in text:
                if e.get('type') in purchase.HOLDERS or not re.fullmatch(whole, text):
                    return False  # another question, wherever it is written
                asked.append(e)
            elif e.get('type') not in purchase.HOLDERS and re.search(AMOUNT, text) and _hit(OFFER, text):
                return False
    if not asked:
        return False
    button = next(elements[i]['frame'] for i in found if elements[i].get('type') in purchase.HOLDERS)
    reach = max(button['height'], 44) * 1.5  # the same row, or just above the buttons
    return any(max(f['y'] - (button['y'] + button['height']), button['y'] - (f['y'] + f['height'])) <= reach
               for f in (e['frame'] for e in asked))


def _allowance_holds(elements: list, found: list, allow: list, asks: dict | None = None) -> bool:
    """Whether the allowed labels count for a tap on `found`. Every button or cell under the finger has a listed name;
    nothing in or around them says real money or names another amount; and an agreeing button on a screen with a price
    needs a question there that names a listed price, and none that names another."""
    names = {label.casefold() for label in allow}
    under = [elements[i] for i in found if elements[i].get('type') in purchase.HOLDERS]
    if not any(e['type'] != 'Cell' for e in under) or any(
            str(e.get('label') or '').strip().casefold() not in names for e in under):
        return False
    own = {m for label in allow for m in re.findall(AMOUNT, label)}
    near = [e for i in found for e in purchase._near(elements, i)]
    said = [str(t or '') for e in near for t in (e.get('label'), e.get('value'))]
    if any(_hit(REAL, t) for t in [*said, *[purchase._spaced(e.get('id')) for e in near]]):
        return False
    if any(set(re.findall(AMOUNT, t)) - own for t in said):
        return False
    folded = {name.casefold(): question for name, question in (asks or {}).items()}
    tied = {folded.get(str(e.get('label') or '').strip().casefold()) for e in under} - {None}
    if tied:  # such a button counts under its question and nowhere else
        return len(tied) == 1 and _asked_here(elements, found, tied.pop())
    if any(_hit(purchase.AGREEING, str(e.get('label') or '')) for e in near) and purchase.priced(elements):
        shown = [e for e in elements if e.get('on_screen') and e.get('type') not in purchase.ROOTS]
        if any(_hit(REAL, str(e.get(k) or '')) for e in shown for k in ('label', 'value')):
            return False
        asked = [set(re.findall(AMOUNT, str(e.get('label') or ''))) for e in shown
                 if e.get('type') not in purchase.HOLDERS and '?' in str(e.get('label') or '')]
        return any(asked) and all(amounts <= own for amounts in asked)
    return True


def _called(element: dict) -> str:
    label = ' '.join(str(element.get('label') or element.get('id') or '').split())[:40]
    return f'{element.get("type")} "{label}"' if label else f'an unnamed {element.get("type")}'


def _bought_by(elements: list, found: list) -> str:
    """Which element made a tap look like a purchase, and by which rule: a refusal nobody can explain cannot be
    checked."""
    near = [e for i in found for e in purchase._near(elements, i)]
    for e in near:
        value = e.get('value') if e.get('type') in purchase.HOLDERS else None
        if purchase.named(e.get('label'), e.get('id'), value):
            return f'{_called(e)} names money or a purchase'
    if any(e.get('label') for e in near):
        agreeing = next((e for e in near if _hit(purchase.AGREEING, str(e.get('label') or ''))), None)
        if agreeing:
            return f'{_called(agreeing)} agrees, and the screen names a price or a purchase'
        return 'its name'
    return 'nothing there has a name, and the screen names a price or a purchase'


def _field_refusal(elements: list, found: list, account: bool) -> str | None:
    """A cursor may go into a field though the screen has a price, unless the field is for paying or signing in."""
    field = elements[found[0]]
    words = [*(str(field.get(k) or '') for k in ('label', 'value')), purchase._spaced(field.get('id'))]
    around = [str(e.get(k) or '') for e in elements if e.get('on_screen') and e.get('type') not in purchase.ROOTS
              for k in ('label', 'value')]  # a field is often named only by the text above it
    holders = [elements[i] for i in found[1:] if elements[i].get('type') in purchase.HOLDERS]
    if (purchase.named(field.get('label'), field.get('id'), field.get('value'))
            or any(_hit(PAYING, t) for t in [*words, *around])
            or any(purchase.named(e.get('label'), e.get('id'), e.get('value')) for e in holders)):
        return 'it looks like a purchase: the field is for paying'
    if not account and (field.get('type') == 'SecureTextField' or any(_hit(SIGN_IN, t) for t in words)):
        return 'signing in needs a test account the user made'
    return None


def tap_refusal(elements: list, x, y, account: bool, taps: purchase.Taps | None = None) -> str | None:
    """Why the point must not be tapped, or None. `taps` carries the allowance and notes what it let through."""
    purchase.stop_on_sheet(elements)
    if any(elements[i].get('type') in PRESSED for i in purchase.at(elements, x, y)):
        # a bare spot, a text or a picture is still judged with all the scroll area holds: a custom row is no button
        elements = [dict(e, on_screen=False) if e.get('type') in CONTAINERS and not e.get('label') else e
                    for e in elements]
    found = purchase.at(elements, x, y)
    top = elements[found[0]] if found else None
    if top and top.get('type') in FIELDS and purchase.priced(elements):
        return _field_refusal(elements, found, account)
    near = [e for i in found for e in purchase._near(elements, i)]
    if taps is None or not _allowance_holds(elements, found, list(taps.allow.values()),
                                            getattr(taps, 'questions', None)):
        taps = purchase.Taps()
    if (found and taps.refusal(elements, found)) or taps.position(elements, x, y):
        return f'it looks like a purchase: {_bought_by(elements, found)}'
    if any(_hit(REFUSING, str(e.get('label') or '')) for e in ([top] if top else [])):
        # "Cancel" beside "Keep", under a question about cancelling something, is the button that does it
        if not (str(top.get('label') or '').strip().casefold() == 'cancel' and _cancel_confirms(elements)):
            return None  # saying no is always fine
        return 'it looks like cancelling something you have'
    if top and top.get('type') in FIELDS:  # putting the cursor in a field does nothing by itself
        return None
    if any(_careful(e) for e in near):
        return 'it looks like deleting, sending, sharing, calling, cancelling something you have or signing out'
    if any(_hit(ALLOW, str(e.get('label') or '')) for e in near):
        return 'the tester never allows a permission'
    if not account and any(_hit(SIGN_IN, t) for e in near for t in _words(e)):
        return 'signing in needs a test account the user made'
    if _asks(elements):
        if any(_hit(purchase.AGREEING, str(e.get('label') or '')) for e in near):
            return 'it agrees, and the screen talks of deleting, sending, sharing or signing out'
        if not any(e.get('label') for e in near):
            return 'nothing there has a name, and the screen talks of deleting, sending, sharing or signing out'
    return None


def keyboard_key(elements: list, x, y, field: str | None) -> bool:
    """Whether the point is on the on-screen keyboard or the bar above it. A key there would press return, type into a
    password field or fill a saved password without passing the rules for `type` and `key`."""
    shown = [e for e in elements if e.get('on_screen') and e.get('type') == 'Button']
    characters = [e for e in shown if len(str(e.get('label') or '')) == 1]
    letters = any(str(e.get('label')).casefold() in ('shift', 'space') for e in shown)
    if len(characters) < 9 or not (letters or field):  # a calculator has digits, and no shift and no field
        return False
    if any(str(e.get('label')) == 'Passwords' for i in purchase.at(elements, x, y) for e in [elements[i]]):
        return True
    return y >= min(e['frame']['y'] for e in characters) - 2


def keyboard_top(elements: list, field: str | None) -> float | None:
    """Where the on-screen keyboard and the bar of suggestions above it begin, or None when it is not up."""
    keys = [e for e in elements if e.get('on_screen') and e.get('type') == 'Button']
    characters = [e for e in keys if len(str(e.get('label') or '')) == 1]
    letters = any(str(e.get('label')).casefold() in ('shift', 'space') for e in keys)
    if len(characters) < 9 or not (letters or field):
        return None
    return min(e['frame']['y'] for e in characters) - 60


def enter_refusal(elements: list, account: bool) -> str | None:
    """Why the return key must not be pressed: it can submit whatever form the field is in."""
    purchase.stop_on_sheet(elements)
    if purchase.priced(elements):
        return 'the screen names a price or a purchase'
    shown = [e for e in elements if e.get('on_screen') and e.get('type') not in purchase.ROOTS]
    if _asks(elements) or any(_careful(e) for e in shown):
        return 'return could press a button that deletes, sends, shares or signs out'
    if not account and any(_hit(SIGN_IN, t) for e in shown for t in _words(e)):
        return 'return could sign in'
    return None


def text_refusal(text) -> str | None:
    if not isinstance(text, str) or not text:
        return 'there is no text'
    if len(text) > TYPE_LIMIT:
        return f'at most {TYPE_LIMIT} characters at once'
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        return 'no line breaks, tabs or control characters'
    return None


def swipe_line(screen: dict, direction: str, x=None, y=None) -> tuple:
    """`(x1, y1, x2, y2)`. The tester names a direction; how far is fixed here. Sideways it is short and slow, so that
    a row's own delete or send swipe is not carried out in one go."""
    width, height = screen['width'], screen['height']
    x = width / 2 if x is None else min(max(x, 8), width - 8)
    y = height / 2 if y is None else min(max(y, 60), height - 60)
    dx, dy = {'up': (0, -0.4 * height), 'down': (0, 0.4 * height),
              'left': (-0.35 * width, 0), 'right': (0.35 * width, 0)}[direction]
    end = (min(max(x + dx, 8), width - 8), min(max(y + dy, 60), height - 40))
    return round(x), round(y), round(end[0]), round(end[1])
