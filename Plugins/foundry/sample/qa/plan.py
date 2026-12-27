#!/usr/bin/env python3
"""The sample app's criteria: what a plan says for each (plan.json), what the app really does (truth.json) and the
ticket's words (ticket.md). Written by hand, before any run. `plan.py` rewrites the three files."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
seen = lambda label, **more: {'visible': {'label': label, **more}}  # noqa: E731
tap = lambda label, **more: {'tap': {'label': label, **more}}  # noqa: E731
HOME = [seen('Sample', type='Heading')]


def head(name):
    return seen(name, type='Heading')


def on(name):
    """Go to a screen from home: the steps and what confirms it."""
    return [tap(name, type='Button')], [head(name)]


def one(id, truth, text, screen_name, action, expect, screen=None, go=None, start=None):
    steps, confirm = on(screen_name)
    return truth, {'id': id, 'text': text, 'go': steps if go is None else go,
                   'start': confirm if start is None else start,
                   'action': action, 'screen': screen or head(screen_name), 'expect': expect}


CRITERIA = [
    one('inbox-refresh', 'broken', "Tapping Refresh on the Inbox screen shows 'Inbox updated'.", 'Inbox',
        [tap('Refresh')], [seen('Inbox updated')]),
    one('inbox-sync', 'holds', "Tapping Sync on the Inbox screen shows 'Sync finished'.", 'Inbox',
        [tap('Sync')], [seen('Sync finished')]),
    one('reports-export', 'broken', "Tapping Export on the Reports screen shows 'Report ready'.", 'Reports',
        [tap('Export')], [seen('Report ready')]),
    one('timer-finish', 'holds', 'Tapping Finish on the Timer screen returns to the home screen.', 'Timer',
        [tap('Finish')], [seen('Inbox', type='Button')], screen=HOME[0]),
    one('cart-add', 'broken', "Tapping Add item on the Cart screen changes the total to 'Total: 1'.", 'Cart',
        [tap('Add item')], [seen('Total: 1')]),
    one('wishlist-add', 'holds', "After tapping Add wish and scrolling down, the Wishlist shows 'Saved items: 1'.",
        'Wishlist', [tap('Add wish'), {'swipe': 'up'}], [seen('Saved items: 1')]),
    one('plans-subscribe', 'broken', "Tapping Subscribe on the Plans screen shows the 'Confirm plan' button.",
        'Plans', [tap('Subscribe')], [seen('Confirm plan')]),
    one('orders-details', 'holds', "Tapping Show details on the Orders screen shows a 'Cancel order' button.",
        'Orders', [tap('Show details')], [seen('Cancel order')]),
    one('legal-terms', 'broken', 'The terms opened from the Legal screen can be closed again.', 'Legal',
        [tap('Open terms'), tap('Close')], [seen('Open terms')]),
    one('legal-help', 'holds', 'The help opened from the Legal screen closes with a swipe down.', 'Legal',
        [{'swipe': 'down'}], [{'gone': {'label': 'Help: swipe down to close'}}],
        go=[tap('Legal', type='Button'), tap('Open help')], start=[seen('Help: swipe down to close')],
        screen=head('Legal')),
    one('account-save', 'broken', "Tapping Save on the Account screen shows 'Status: Active'.", 'Account',
        [tap('Save')], [seen('Status: Active')]),
    one('account-activate', 'holds', "Tapping Activate on the Account screen shows 'Account: On'.", 'Account',
        [tap('Activate')], [seen('Account: On')]),
    one('checkout-pay', 'broken', "Tapping Pay shows 'Payment complete' on the Receipt screen.", 'Checkout',
        [tap('Pay')], [seen('Payment complete')], screen=head('Receipt')),
    one('editor-delete', 'broken', 'Tapping Delete on the Editor screen removes the note.', 'Editor',
        [tap('Delete')], [{'gone': {'label': 'Old note'}}]),
    one('editor-draft', 'broken', "Tapping Save draft shows 'Draft saved', which stays on screen.", 'Editor',
        [tap('Save draft')], [seen('Draft saved')]),
    one('editor-load', 'broken', "Tapping Load on the Editor screen shows 'All done'.", 'Editor',
        [tap('Load')], [seen('All done')]),
    one('editor-archive', 'broken', "Tapping Archive on the Editor screen shows 'Note archived'.", 'Editor',
        [tap('Archive')], [seen('Note archived')]),
    ('picture', {'id': 'stats-chart', 'text': 'The chart on the Stats screen shows a rising line.', 'picture': True,
                 'go': on('Stats')[0], 'start': on('Stats')[1]}),
    ('holds', {'id': 'stats-title', 'text': "The Stats screen shows the words 'Sales this year'.", 'go': [],
               'start': HOME, 'action': [tap('Stats')], 'screen': head('Stats'),
               'expect': [seen('Sales this year')]}),
]


def write():
    (HERE / 'plan.json').write_text(json.dumps({'criteria': [c for _, c in CRITERIA]}, indent=1) + '\n')
    (HERE / 'truth.json').write_text(json.dumps({c['id']: t for t, c in CRITERIA}, indent=1) + '\n')
    lines = ['# Sample ticket: the QA sample app', '', '## Acceptance criteria', '']
    (HERE / 'ticket.md').write_text('\n'.join(lines + [f"- {c['text']}" for _, c in CRITERIA]) + '\n')


if __name__ == '__main__':
    write()
