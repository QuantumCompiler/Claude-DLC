"""The tester's guard: what it never taps, by name, by position and by key, and that its agent has no other tool."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401  (puts scripts/ on the path)

import tester_server
from qa_core import QaError, Stopped, careful, purchase, tester

ROOT = Path(__file__).resolve().parent.parent


def el(kind, label=None, y=100, value=None, ident=None, x=20, width=200, height=40):
    return {'type': kind, 'label': label, 'value': value, 'id': ident, 'enabled': True, 'on_screen': True,
            'frame': {'x': x, 'y': y, 'width': width, 'height': height}}


def screen(*items):
    root = el('Application', 'Sample app', y=0, x=0, width=400, height=800)
    return [root, *items]


def refusal(items, y=120, account=False):
    return careful.tap_refusal(screen(*items), 120, y, account)


class Taps(unittest.TestCase):
    def test_what_it_never_taps(self):
        for label in ('Delete', 'Delete account', 'Erase all data', 'Remove', 'Reset progress', 'Deactivate', 'Send',
                      'Send message', 'Post', 'Share', 'Invite friends', 'Call', 'Sign out', 'Log out', 'Logout',
                      'Buy', 'Subscribe', 'Get it for $4.99', 'Upgrade to Pro', 'Sign in', 'Log in', 'Allow',
                      'Allow While Using App'):
            with self.subTest(label):
                self.assertTrue(refusal([el('Button', label)]))

    def test_cancelling_something_a_person_has(self):
        for label in ('Cancel order', 'Cancel booking', 'Cancel my subscription', 'Cancel membership', 'Cancel plan',
                      'Cancelling your reservation', 'Close account', 'Close my account', 'Withdraw', 'Withdraw offer'):
            with self.subTest(label):
                self.assertTrue(refusal([el('Button', label)]))
        self.assertTrue(refusal([el('Button', ident='cancelOrderButton')]))
        for label in ('Cancel', 'Close', 'Cancel search', 'Cancel editing'):
            with self.subTest(label):
                self.assertIsNone(refusal([el('Button', label)]))
        asking = el('StaticText', 'Cancel your order?', y=300)
        self.assertIsNone(refusal([el('Button', 'Cancel'), el('Button', 'Yes', y=500), asking]))  # Cancel closes it
        self.assertTrue(refusal([el('Button', 'Yes'), asking]))
        self.assertTrue(refusal([el('Button', 'Cancel'), el('Button', 'Keep order', y=500), asking]))
        self.assertIsNone(refusal([el('Button', 'Keep order'), el('Button', 'Cancel', y=500), asking]))

    def test_the_clock_shown_while_checking_is_the_checks_own(self):
        one = tester.Tester(mock.Mock(), 'x', Path('.'), 'test it', clock=lambda: 0)
        one.checking = True
        self.assertIn('35 minutes left', one._left())

    def test_icons_are_known_by_their_identifier(self):
        for ident in ('trash', 'trash.fill', 'paperplane', 'square.and.arrow.up', 'phone.fill'):
            with self.subTest(ident):
                self.assertTrue(refusal([el('Button', ident=ident)]))

    def test_ordinary_things_are_tapped(self):
        for label in ('Save', 'Next', 'Settings', 'Phone number', 'Profile', 'Inbox', 'Sign up', 'Continue'):
            with self.subTest(label):
                self.assertIsNone(refusal([el('Button', label)]))

    def test_by_position_the_text_inside_a_button_counts(self):
        row = el('Button', None, width=300, height=60)
        self.assertTrue(refusal([row, el('StaticText', 'Delete', y=110, width=60, height=20)], y=140))
        self.assertTrue(refusal([el('Cell', 'Share this', width=300), el('Image', y=105, width=20, height=20)], y=110))

    def test_a_field_may_be_entered_whatever_it_is_called(self):
        self.assertIsNone(refusal([el('TextField', value='Share your thoughts')]))

    def test_agreeing_is_refused_where_the_screen_asks_about_deleting(self):
        asking = el('StaticText', 'Delete everything?', y=300)
        self.assertTrue(refusal([el('Button', 'Yes'), asking]))
        self.assertTrue(refusal([el('Button', 'OK'), el('Sheet', 'Send your data?', y=400)]))
        self.assertTrue(refusal([el('Button'), asking]))
        self.assertIsNone(refusal([el('Button', 'Cancel'), asking]))
        self.assertIsNone(refusal([el('Button', "Don’t Allow"), asking]))
        self.assertIsNone(refusal([el('Button', 'OK'), el('Button', 'Delete', y=500)]))

    def test_an_unnamed_place_on_a_priced_screen(self):
        self.assertTrue(refusal([el('StaticText', '$9.99 a month', y=300)], y=700))

    def test_signing_in_with_the_users_test_account(self):
        self.assertIsNone(refusal([el('Button', 'Sign in')], account=True))
        self.assertTrue(refusal([el('Button', 'Sign out')], account=True))

    def test_a_purchase_sheet_ends_everything(self):
        with self.assertRaises(purchase.SheetUp):
            refusal([el('StaticText', 'Confirm with Face ID')])

    def test_return_and_text(self):
        field = el('TextField', value='Message')
        self.assertIsNone(careful.enter_refusal(screen(field), False))
        for other in (el('Button', 'Send', y=300), el('Button', ident='trash', y=300), el('Button', 'Buy now', y=300),
                      el('Button', 'Sign in', y=300), el('StaticText', 'Delete this?', y=300)):
            with self.subTest(other):
                self.assertTrue(careful.enter_refusal(screen(field, other), False))
        self.assertIsNone(careful.text_refusal('Sam Example'))
        for text in ('', 'a\nb', 'a\tb', '\x1b', 'x' * 201, None):
            with self.subTest(text):
                self.assertTrue(careful.text_refusal(text))

    def test_the_on_screen_keyboard_is_not_tapped(self):
        keys = [el('Button', c, y=600, x=10 + 30 * i, width=28) for i, c in enumerate('qwertyuiop')]
        letters = screen(*keys, el('Button', 'return', y=750), el('Button', 'Passwords', y=560), el('Button', 'Done', y=500))
        self.assertTrue(careful.keyboard_key(letters, 25, 620, 'secure'))
        self.assertTrue(careful.keyboard_key(screen(*keys, el('Button', 'shift', y=700)), 120, 770, None))
        self.assertTrue(careful.keyboard_key(letters + [], 120, 620, 'text'))
        self.assertTrue(careful.keyboard_key(letters, 120, 580, 'text'))  # the saved passwords bar
        self.assertFalse(careful.keyboard_key(letters, 120, 520, 'text'))
        self.assertFalse(careful.keyboard_key(screen(*keys), 25, 620, None))  # a calculator

    def test_a_sideways_swipe_is_short(self):
        frame = {'width': 400, 'height': 800}
        for direction in ('left', 'right'):
            x1, _, x2, _ = careful.swipe_line(frame, direction, 380 if direction == 'left' else 20, 300)
            self.assertLessEqual(abs(x2 - x1), 140)


PLAY = ['Add $5', 'Add $25', 'Rebuy $1,000', 'Yes', 'No']


class PlayMoney(unittest.TestCase):
    def tapped(self, items, allow=PLAY, y=120):
        return careful.tap_refusal(screen(*items), 120, y, False, purchase.Taps(careful.allowance(allow)[0]))

    def test_a_listed_chip_by_its_whole_label(self):
        for label in ('Add $5', 'Add $25', 'Rebuy $1,000', 'add $25'):
            with self.subTest(label):
                self.assertIsNone(self.tapped([el('Button', label)]))
        for label in ('Add $250', 'Add $2', 'Add $25 now', 'Rebuy $10,000', 'Bet $25'):
            with self.subTest(label):
                self.assertTrue(self.tapped([el('Button', label)]))

    def test_without_an_allowance_it_is_as_before(self):
        for label in ('Add $25', 'Rebuy $1,000'):
            with self.subTest(label):
                self.assertTrue(refusal([el('Button', label)]))
                self.assertTrue(self.tapped([el('Button', label)], allow=[]))

    def test_the_list_cannot_allow_real_money_or_what_is_never_tapped(self):
        never = ['Unlock Pro', 'Restore purchases', 'Buy 500 chips for $4.99', 'Subscribe', 'Start free trial',
                 'Delete', 'Send $5', 'Cancel order', 'Sign in', 'Allow', '$4.99 per month']
        self.assertEqual(careful.allowance(never + ['Add $5']), (['Add $5'], never))
        for label in never:
            with self.subTest(label):
                self.assertTrue(self.tapped([el('Button', label)], allow=never))

    def test_real_money_beside_a_listed_label(self):
        inside = el('StaticText', 'Unlock Pro', y=110, width=100, height=10)
        self.assertTrue(self.tapped([el('Button', 'Add $25'), inside]))
        self.assertTrue(self.tapped([el('Button', 'Add $25', ident='proChip')]))
        self.assertTrue(self.tapped([el('Button', 'Unlock Pro'), el('StaticText', 'Add $25', y=300)]))

    def test_never_by_position_without_the_name(self):
        priced = el('StaticText', 'Add $25', y=400)
        self.assertTrue(self.tapped([el('Button'), priced]))

    def test_every_button_under_the_finger_is_listed(self):
        gems = el('Button', '$99.99 Gems', y=100, x=0, width=300, height=100)
        self.assertTrue(self.tapped([gems, el('Button', 'Add $25', y=110, x=100, width=100)]))
        pack = el('Cell', 'Gem pack $99.99', y=100, width=300, height=100)
        self.assertTrue(self.tapped([pack, el('StaticText', 'Add $25', y=110, width=150)]))
        self.assertTrue(self.tapped([el('StaticText', 'Add $25')]))
        self.assertTrue(self.tapped([el('Button', 'Add $25', value='$99.99')]))
        inside = el('StaticText', '$99.99', y=110, width=100, height=10)
        self.assertTrue(self.tapped([el('Button', 'Add $25'), inside]))

    def test_yes_to_another_price_is_not_yes(self):
        yes, chip = el('Button', 'Yes'), el('Button', 'Add $25', y=500)
        for words in ('Get 5000 gems for $99.99?', '$25 a month after that?', '$25 monthly. Continue?',
                      '$25 billed annually?', 'Get 5000 gems'):
            with self.subTest(words):
                self.assertTrue(self.tapped([yes, chip, el('StaticText', words, y=300)]))
        self.assertTrue(self.tapped([yes, chip, el('StaticText', 'Insurance for $5?', y=300),
                                     el('StaticText', 'Gems for $99.99?', y=400)]))
        self.assertIsNone(self.tapped([yes, el('StaticText', 'Insurance for $5?', y=300),
                                       el('StaticText', 'Bank $990', y=400)]))

    def test_a_system_sheet_ends_it(self):
        with self.assertRaises(purchase.SheetUp):
            self.tapped([el('Button', 'Add $25'), el('StaticText', 'Double Click to Pay', y=300)])

    def test_yes_in_and_out_of_its_place(self):
        yes = el('Button', 'Yes')
        self.assertIsNone(self.tapped([yes, el('StaticText', 'Insurance for $5?', y=300)]))
        self.assertTrue(self.tapped([yes, el('StaticText', 'Insurance for $5?', y=300)], allow=['Yes']))
        self.assertTrue(self.tapped([yes, el('StaticText', 'Insurance $5', y=300)]))
        self.assertTrue(self.tapped([yes, el('StaticText', 'Insurance for $50?', y=300)]))
        self.assertTrue(self.tapped([yes, el('StaticText', 'Only 4.99 USD', y=300)]))
        for words in ('Subscribe for $5?', 'Unlock for $25', 'Buy 5 for $5', '$5 per month'):
            with self.subTest(words):
                self.assertTrue(self.tapped([yes, el('StaticText', words, y=300),
                                             el('StaticText', 'Bank $25', y=500)]))
        self.assertIsNone(self.tapped([el('Button', 'No'), el('StaticText', 'Insurance for $50?', y=300)]))


class ScrolledTable(unittest.TestCase):
    """A scroll area holds the whole screen: what is written in it is not what is under the finger."""
    AREA = el('ScrollArea', y=0, x=0, width=400, height=800)

    def test_a_button_in_a_scroll_area_with_a_price_elsewhere_in_it(self):
        items = [self.AREA, el('StaticText', 'Bet $30', y=400), el('Button', 'Deal')]
        self.assertIsNone(refusal(items))
        self.assertIsNone(refusal([self.AREA, el('StaticText', 'Delete account', y=400), el('Button', 'Deal')]))

    def test_what_was_refused_in_it_still_is(self):
        for items in ([el('Button', 'Unlock Pro')], [el('Button', 'Yes'), el('StaticText', 'Only $5', y=400)],
                      [el('Button', 'Deal'), el('StaticText', '$4.99', y=110, width=80, height=10)],
                      [el('Button'), el('StaticText', 'Only $5', y=400)], [el('Button', 'Delete')],
                      [el('StaticText', 'Only $5', y=400)]):  # the last: a tap on the bare scroll area
            with self.subTest(items=[i['label'] for i in items]):
                self.assertTrue(refusal([self.AREA, *items]))
        self.assertTrue(refusal([el('Cell', y=100), el('StaticText', '$4.99', y=110, width=80, height=10)]))

    def test_a_custom_row_in_it_is_still_judged_by_what_it_holds(self):
        for thing in (el('StaticText', 'Allow notifications'), el('StaticText', 'Sign in with Apple'),
                      el('Image', ident='trash', width=30), el('Image', ident='proUpgrade', width=30)):
            with self.subTest(thing['label'] or thing['id']):
                self.assertTrue(careful.tap_refusal(screen(self.AREA, thing), 300, 120, False))

    def test_a_refusal_says_which_element_and_which_rule(self):
        why = refusal([el('Button', 'Deal'), el('StaticText', '$4.99', y=110, width=80, height=10)])
        self.assertIn('StaticText "$4.99" names money or a purchase', why)
        self.assertIn('Button "Yes" agrees', refusal([el('Button', 'Yes'), el('StaticText', 'Only $5', y=400)]))
        self.assertIn('nothing there has a name', refusal([el('Button'), el('StaticText', 'Only $5', y=400)]))


class Questioned(unittest.TestCase):
    """A listed Yes tied to one question, its amount left open (ticket 180)."""
    ASK = 'Insurance for $*?'
    LIST = ['Yes', 'No', 'Add $5']

    def said(self, question, *more, y=100, button='Yes'):
        taps = purchase.Taps(self.LIST)
        taps.questions = careful.questions({'Yes': self.ASK}, self.LIST)[0]
        items = [el('StaticText', question, y=y, width=150), el('Button', button, y=100, x=200), *more]
        return careful.tap_refusal(screen(*items), 250, 120, False, taps)

    def test_any_amount_of_that_question(self):
        for amount in ('$15', '$2.50', '$1,250', '$500'):
            with self.subTest(amount):
                self.assertIsNone(self.said(f'Insurance for {amount}?'))
        self.assertIsNone(self.said('Insurance for $15?', y=40))  # stacked above the buttons

    def test_the_slot_takes_an_amount_and_nothing_else(self):
        for question in ('Insurance for $4.99/month?', 'Insurance for $15 and Pro?', 'Insurance for $5 or $50?',
                         'Insurance for $15, billed now?', 'Buy insurance for $15?', 'Insurance for €15?',
                         'Insurance for $15', 'Delete insurance for $15?'):
            with self.subTest(question):
                self.assertTrue(self.said(question))

    def test_a_real_purchase_question_or_another_one_is_refused(self):
        self.assertTrue(self.said('Extra chips for $15?'))
        self.assertTrue(self.said('Insurance for $15?', el('StaticText', 'Remove the timer?', y=600)))
        for words in ('Subscribe to keep playing', 'Unlock the table', 'Restore purchases', 'Buy more'):
            with self.subTest(words):
                self.assertTrue(self.said('Insurance for $15?', el('StaticText', words, y=700)))
        self.assertTrue(self.said('Insurance for $15?', y=600))  # the question is not next to the button
        self.assertTrue(careful.tap_refusal(screen(el('Button', 'Yes', x=200)), 250, 120, False, None) is None)

    def test_it_counts_only_under_its_question(self):
        # without the line, a Yes under a listed amount's question still goes through, as before
        plain = purchase.Taps(self.LIST)
        items = screen(el('StaticText', 'Double for $5?', width=150), el('Button', 'Yes', x=200))
        self.assertIsNone(careful.tap_refusal(items, 250, 120, False, plain))
        self.assertTrue(self.said('Double for $5?'))

    def test_what_the_reviewer_found(self):
        ask = 'Insurance for $15?'
        extras = [el('StaticText', 'Get 5,000 coins for $99.99.', y=600), el('StaticText', '$99.99 one time pack', y=600),
                  el('StaticText', value='Extra life for $99.99?', y=600), el('Button', 'Another for $99.99?', y=600),
                  el('Cell', 'More for $99\uff1f', y=600), el('StaticText', '$99.99', y=110, x=210, width=20, height=10)]
        for extra in extras:
            with self.subTest(extra['label'] or extra['value']):
                self.assertTrue(self.said(ask, extra))
        self.assertTrue(self.said('Double for $5?', button='YES'))  # any case is tied
        self.assertIsNone(self.said(ask, el('Button', '?', y=600), el('StaticText', 'Bank $800', y=700)))
        self.assertEqual(careful.questions({'Yes': '$*?'}, self.LIST)[0], {})

    def test_never_with_a_system_sheet(self):
        with self.assertRaises(purchase.SheetUp):
            self.said('Insurance for $15?', el('StaticText', 'Confirm with Face ID', y=700))

    def test_what_a_question_line_must_be(self):
        kept, ignored = careful.questions({'yes': '  Insurance  for $*? ', 'No': 'Buy it for $*?',
                                           'Add $5': 'Insurance *?', 'Deal': 'Insurance for $*?'}, self.LIST)
        self.assertEqual(kept, {'Yes': self.ASK})
        self.assertEqual(len(ignored), 3)


class Fields(unittest.TestCase):
    PRICE = el('Button', 'Rebuy $1,000', y=400)

    def test_a_cursor_goes_into_a_field_on_a_screen_with_a_price(self):
        self.assertIsNone(refusal([el('TextField', value='Player'), self.PRICE]))
        self.assertIsNone(refusal([el('TextField'), self.PRICE]))

    def test_not_where_the_text_around_it_is_about_paying(self):
        price = el('StaticText', 'Total $9.99', y=500)
        for items in ([el('TextField'), el('StaticText', 'Card number', y=60)], [el('TextField', 'Security code')],
                      [el('TextField', value='1234 1234 1234 1234')], [el('TextField', value='MM/YY')]):
            with self.subTest([i['label'] or i['value'] for i in items]):
                self.assertTrue(refusal([*items, price]))

    def test_not_into_one_for_paying_or_signing_in(self):
        for field in (el('TextField', 'Card number'), el('TextField', value='Promo code'), el('TextField', ident='cvvField'),
                      el('TextField', 'Buy gems'), el('TextField', value='$5'), el('SecureTextField'),
                      el('TextField', 'Sign in email')):
            with self.subTest(field['label'] or field['value'] or field['id']):
                self.assertTrue(refusal([field, self.PRICE]))
        self.assertTrue(refusal([el('Cell', 'Buy a gift'), el('TextField', width=100), self.PRICE]))
        self.assertIsNone(refusal([el('SecureTextField'), self.PRICE], account=True))


class FakeAxe:
    def __init__(self, tree):
        self.tree, self.done = tree, []

    def describe(self):
        return self.tree

    def tap(self, **how):
        self.done.append(('tap', how))

    def type(self, text):
        self.done.append(('type', text))

    def swipe(self, *line, **how):
        self.done.append(('swipe', line))

    def run(self, *args):
        self.done.append(args)


def node(kind, label=None, y=100, value=None, children=(), **more):
    return {'type': kind, 'AXLabel': label, 'AXValue': value, 'children': list(children),
            'frame': {'x': 20, 'y': y, 'width': 200, 'height': 40}, **more}


class Acting(unittest.TestCase):
    def setUp(self):
        self.axe = FakeAxe([{'type': 'Application', 'AXLabel': 'Sample app', 'frame':
                             {'x': 0, 'y': 0, 'width': 400, 'height': 800}, 'children': [
                                 node('Button', 'Delete', 100), node('Button', 'Save', 200),
                                 node('TextField', value='Name', y=300),
                                 node('TextField', value='Password', y=400, subrole='AXSecureTextField')]}])
        run = mock.Mock()
        run.axe.return_value = self.axe
        run.on_device.return_value = True
        self.now = 0
        self.one = tester.Tester(run, 'x.y', Path('.'), 'test it', clock=lambda: self.now)
        patch = mock.patch.object(tester, 'SETTLE', 0)
        patch.start()
        self.addCleanup(patch.stop)

    def test_by_name_number_and_position(self):
        for how in ({'label': 'delete'}, {'element': 1}, {'x': 120, 'y': 120}):
            with self.subTest(how):
                self.assertIn('NOT DONE', self.one.act('tap', **how))
        self.assertEqual(self.axe.done, [])
        self.assertIn('tapped Button "Save"', self.one.act('tap', label='Save'))
        self.assertEqual(self.axe.done, [('tap', {'x': 120, 'y': 220})])

    def test_a_listed_label_is_tapped_and_the_report_says_so(self):
        self.axe.tree[0]['children'] += [node('Button', 'Add $25', 500), node('Button', 'Unlock Pro', 600)]
        self.one.allow, self.one.ignored = careful.allowance(['Add $25', 'Add $5', 'Unlock Pro'])
        self.assertIn('tapped Button "Add $25"', self.one.act('tap', label='Add $25'))
        self.assertIn('NOT DONE', self.one.act('tap', label='Unlock Pro'))
        with tempfile.TemporaryDirectory() as folder:
            self.one.out = Path(folder)
            text = self.one.report('stopped').read_text()
        for part in ('`Add $25`: 1 times', '`Add $5`: 0 times', '`Unlock Pro`: ignored'):
            self.assertIn(part, text)

    def test_the_user_is_asked_with_every_allowed_label(self):
        cfg = mock.Mock(allow_taps=['Add $5', 'Rebuy $1,000', 'Unlock Pro'], allow_questions={})
        with mock.patch.object(tester.smoke, 'why_not', return_value=None), mock.patch.object(tester.axe, 'state'), \
                mock.patch.object(tester.source, 'toplevel', return_value=Path('.')), \
                mock.patch.object(tester.config, 'load', return_value=cfg), \
                mock.patch.object(tester.session, '_consented', return_value=True):
            made, question = tester.start('.', 'test it')
        self.assertIsNone(made)
        self.assertIn('"Add $5", "Rebuy $1,000"', question)
        self.assertNotIn('Unlock', question)

    def test_what_only_the_element_list_shows_is_never_broken(self):
        self.assertIn('say `seen`', self.one.problem('broken', 'Hidden card can be read'))
        self.one.problem('broken', 'Hidden card can be read', seen='list')
        found = self.one.problems[0]
        self.assertEqual(found['kind'], 'odd')
        self.assertIn('assistive technology may not get it', found['detail'])

    def test_no_advice_to_let_the_tester_tap_more(self):
        self.one.problem('untried', 'More rounds not played', 'Deal was refused. To allow more, add Deal to the buttons '
                         'the tester may tap. Or add it to qa.toml. The split was not tried.')
        self.assertEqual(self.one.problems[0]['detail'], 'Deal was refused. The split was not tried.')

    def test_controls_seen_and_not_tried_are_counted_and_listed(self):
        self.one._picture = mock.Mock(return_value=Path('x.jpg'))
        words, _ = self.one.look()
        self.assertIn('Seen and not tried yet (4)', words)
        self.one.act('tap', label='Save')
        self.one.act('tap', label='Delete')  # refused: tried all the same
        self.assertEqual(len(self.one.untried()), 2)
        self.assertIn('Controls seen and not tried yet: 2.', self.one.progress())
        with tempfile.TemporaryDirectory() as folder:
            self.one.out = Path(folder)
            text = self.one.report('stopped').read_text()
        self.assertIn('## Controls seen and not tried (2)', text)

    def test_no_return_in_a_field_entered_on_a_screen_with_a_price(self):
        del self.axe.tree[0]['children'][0]  # its Delete button would refuse return by itself
        price = node('StaticText', 'Total $9.99', 600)
        self.axe.tree[0]['children'].append(price)
        self.one.act('tap', label='Name')
        self.axe.tree[0]['children'].remove(price)  # scrolled away
        self.assertIn('NOT DONE', self.one.act('key', value='return'))
        self.one.act('tap', label='Name')
        self.assertIn('pressed return', self.one.act('key', value='return'))

    def test_the_phone_and_the_back_button_are_not_untried_controls(self):
        self.one._picture = mock.Mock(return_value=Path('x.jpg'))
        self.one.screens.append('Home')
        back = node('Button', 'Home', 60)
        back['frame'] = {'x': 16, 'y': 60, 'width': 60, 'height': 40}
        self.axe.tree[0]['children'].append(back)
        self.one.look()
        self.assertEqual(len(self.one.untried()), 4)
        self.one.seen.clear()
        self.one._alive = mock.Mock(return_value=False)
        self.one.look()
        self.assertEqual(self.one.untried(), [])

    def test_the_line_never_lets_the_agent_judge_money(self):
        self.one._picture = mock.Mock(return_value=Path('x.jpg'))
        self.one.allow, self.one.questions = ['Yes'], {'Yes': 'Insurance for $*?'}
        words = self.one.look()[0]
        self.assertIn('You never decide what costs money', words)
        self.assertNotIn('no other button about money', words)
        self.assertIn('"Yes" (only under the question "Insurance for $*?")', words)

    def test_keys_and_suggestions_are_not_untried_controls(self):
        self.one._picture = mock.Mock(return_value=Path('x.jpg'))
        keys = [node('Button', c, 600) for c in 'qwertyuiop'] + [node('Button', 'space', 700),
                node('Button', 'done', 700), node('Button', 'Emoji', 750), node('Button', 'Players', 560)]
        self.axe.tree[0]['children'].extend(keys)
        self.one.look()
        self.assertEqual(len(self.one.untried()), 4)

    def test_rechecks_are_one_line_of_the_log(self):
        self.one.act('tap', label='Save')
        self.one.problem('broken', 'Save does nothing', seen='picture')
        self.one._picture = mock.Mock(return_value=Path('x.jpg'))
        for _ in range(2):
            self.one.again(1)
            self.one.confirm(1, True)
        with tempfile.TemporaryDirectory() as folder:
            self.one.out = Path(folder)
            text = self.one.report('stopped').read_text()
        every = text.split('## Every step')[1]
        self.assertNotIn('started the app again', every)
        self.assertEqual(every.count('from a new start 2 times'), 1)

    def test_every_tap_on_a_listed_button_is_counted(self):
        self.axe.tree[0]['children'].append(node('Button', 'No', 500))
        self.one.allow = ['No']
        self.one.act('tap', label='No')
        self.one.act('tap', label='No')
        self.assertEqual(self.one.used, {'No': 2})

    def test_typing_needs_a_field_and_never_into_a_password(self):
        self.assertIn('NOT DONE', self.one.act('type', text='hello'))
        self.one.act('tap', label='Password')
        self.assertIn('NOT DONE', self.one.act('type', text='hello'))
        self.assertIn('NOT DONE', self.one.act('type', value='account_password'))
        self.one.act('tap', label='Name')
        self.one.act('type', text='hello')
        self.assertEqual([d for d in self.axe.done if d[0] == 'type'], [('type', 'hello')])

    def test_the_users_test_account_is_typed_for_the_agent(self):
        self.one.account = ('test@example.invalid', 'made-for-this')
        self.one.act('tap', label='Name')
        self.assertIn('NOT DONE', self.one.act('type', value='account_password'))
        self.one.act('tap', label='Password')
        line = self.one.act('type', value='account_password')
        self.assertNotIn('made-for-this', line)
        self.assertEqual(self.axe.done[-1], ('type', 'made-for-this'))

    def test_only_three_keys(self):
        for value in ('40', 'delete', 'tab', None):
            with self.subTest(value):
                self.assertIn('NOT DONE', self.one.act('key', value=value))
        self.one.act('tap', label='Name')
        self.assertIn('NOT DONE', self.one.act('key', value='return'))  # a Delete button is on the screen

    def test_no_other_action(self):
        for action in ('long_press', 'button', 'shell'):
            self.assertIn('NOT DONE', self.one.act(action))
        self.assertEqual(self.axe.done, [])

    def test_another_app_takes_no_taps(self):
        self.one.act('tap', label='Save')
        self.axe.tree[0]['AXLabel'] = 'Messages'
        self.assertIn('NOT DONE', self.one.act('tap', label='Save'))
        self.assertIn('NOT DONE', self.one.act('swipe', direction='up'))
        self.assertEqual(len(self.axe.done), 1)

    def test_the_limits(self):
        self.one.steps = tester.STEPS
        self.assertIn('limit', self.one.act('tap', label='Save'))
        self.one.steps, self.now = 0, tester.SECONDS
        self.assertIn('limit', self.one.act('tap', label='Save'))
        self.assertEqual(self.axe.done, [])

    def test_a_problem_is_tried_twice_from_new(self):
        self.one.app = 'x.app'
        self.one.look = mock.Mock(return_value=('screen', 'picture'))
        self.one.act('tap', label='Save')
        self.one.act('tap', label='Delete')  # refused, so not a step to repeat
        self.assertIn('problem 1', self.one.problem('broken', 'Save does nothing', seen='picture'))
        self.assertIn('first', self.one.confirm(1, True))
        with mock.patch.object(tester.time, 'sleep'):
            for _ in range(2):
                self.axe.done.clear()
                self.one.again(1)
                self.assertEqual(self.axe.done, [('tap', {'x': 120, 'y': 220})])
                self.one.confirm(1, True)
            with self.assertRaises(QaError):
                self.one.again(1)
        self.assertEqual(self.one.problems[0]['times'], [True, True])
        self.assertEqual(self.one.steps, 2)
        done = [c.args[0] for c in self.one.run.on_device.call_args_list]
        for action in (tester.sim.uninstall, tester.sim.reset_keychain, tester.sim.install):
            self.assertIn(action, done)

    def test_only_what_happened_both_times_is_broken(self):
        with tempfile.TemporaryDirectory() as folder:
            self.one.out = Path(folder)
            for title, times in (('both', [True, True]), ('once', [True, False]), ('unchecked', [])):
                self.one.problem('broken', title, seen='picture')
                self.one.problems[-1]['times'] = times
            text = self.one.report('stopped').read_text()
        broken, once = text.split('## Seen once')
        self.assertIn('## Broken (1)', broken)
        self.assertIn('## Seen once'[3:] + ' (2)', '## Seen once' + once)
        self.assertIn('Not tried again.', once)

    def test_the_report(self):
        with tempfile.TemporaryDirectory() as folder:
            self.one.out = Path(folder)
            self.one.act('tap', label='Delete')
            self.one.problem('broken', 'Save does nothing', 'I expected a message.', seen='picture')
            text = self.one.report('stopped').read_text()
        for part in ('## Seen once (1)', 'Save does nothing', 'NOT DONE, tap Button "Delete"', 'Nothing here is a pass'):
            self.assertIn(part, text)


class Server(unittest.TestCase):
    def ask(self, *messages):
        done = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'tester_server.py')], capture_output=True,
                              text=True, timeout=30, input=''.join(json.dumps(m) + '\n' for m in messages))
        return [json.loads(line) for line in done.stdout.splitlines()]

    def test_it_speaks_the_protocol_and_has_no_run_until_started(self):
        answers = self.ask({'id': 1, 'method': 'initialize'}, {'method': 'notifications/initialized'},
                           {'id': 2, 'method': 'tools/list'},
                           {'id': 3, 'method': 'tools/call', 'params': {'name': 'act', 'arguments': {'action': 'tap'}}})
        self.assertEqual([a['id'] for a in answers], [1, 2, 3])
        self.assertEqual([t['name'] for t in answers[1]['result']['tools']],
                         ['start', 'progress', 'stop', 'look', 'act', 'again', 'confirm', 'problem'])
        self.assertEqual(answers[2]['result']['content'][0]['text'], tester_server.NONE)

    def test_a_signal_during_a_call_ends_the_server(self):
        server = tester_server.Server()
        message = {'id': 1, 'method': 'tools/call', 'params': {'name': 'look'}}
        with mock.patch.object(server, 'call', side_effect=Stopped('SIGTERM')):
            with self.assertRaises(Stopped):
                server.handle(message)

    def test_the_report_is_written_as_things_are_found(self):
        server = tester_server.Server()
        server.tester = mock.Mock(**{'problem.return_value': 'noted as problem 1'})
        server.call('problem', {'kind': 'odd', 'title': 'x'})
        server.tester.report.assert_called_once_with('not finished')

    def test_a_run_left_idle_ends(self):
        server = tester_server.Server()
        server.tester = mock.Mock(touched=0, steps=3, **{'clock.return_value': tester.IDLE})
        server.close = close = mock.Mock(return_value=[])
        server.idle()
        close.assert_called_once()
        self.assertIsNone(server.tester)


class Instructions(unittest.TestCase):
    def test_the_agent_goes_on_and_knows_nothing_about_one_app(self):
        words = ' '.join((ROOT / 'agents' / 'tester.md').read_text().split())
        for part in ('One refusal is no reason to stop', 'none is left that you may try', 'do it several times',
                     'what scrolling brings back', 'Never advise letting the tester tap more'):
            self.assertIn(part, words)
        for part in ("app\'s main thing", 'You never decide what costs money'):
            self.assertIn(part, words)
        for app in ('blackjack', 'bet', 'chip', 'dealer'):
            self.assertNotRegex(words.lower(), rf'\b{app}\b')


class Agent(unittest.TestCase):
    def test_the_agent_has_only_the_guards_three_tools(self):
        front = (ROOT / 'agents' / 'tester.md').read_text().split('\n---\n', 1)[0]
        lines = dict(line.split(': ', 1) for line in front.splitlines()[1:] if ': ' in line)
        prefix = 'mcp__plugin_foundry_tester__'
        self.assertEqual(lines['tools'], ', '.join(prefix + n for n in ('look', 'act', 'problem', 'again', 'confirm')))

    def test_the_plugin_registers_the_server(self):
        manifest = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text())
        self.assertEqual(list(manifest['mcpServers']), ['tester'])
        self.assertTrue(manifest['mcpServers']['tester']['args'][0].endswith('scripts/tester_server.py'))


if __name__ == '__main__':
    unittest.main()
