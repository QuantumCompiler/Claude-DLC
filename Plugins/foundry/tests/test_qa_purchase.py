"""QA never taps what looks like a purchase: each wording, in each path that taps. No simulator, browser or model."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from qa_core import (QaError, axe, config, findings, observe, purchase, replay, report, sweep, web_device,  # noqa: E402
                     xcuitest)

BUYING = ('Unlock Pro', 'Unlock', 'Upgrade', 'Upgrade now', 'Go Pro', 'Premium', 'Get Premium', 'Rebuy', 'Rebuy $1,000',
          'Restore Purchase', 'Restore Purchases', 'Subscribe', 'Start free trial', 'Buy', 'Buy now', 'Pay',
          'Purchase', 'Order now', 'Checkout', 'Remove Ads', 'Bet $5', '$4.99', '9,99 €', '£3', 'USD 10', '100 kr')
ORDINARY = ('Profile', 'Product', 'Products', 'Process', 'Payload', 'Buyer guide', 'Trials', 'Program', 'Inbox', 'Save',
            'Settings', 'Next', 'Close', 'Cancel', 'No thanks', 'Add 5 pounds', 'Level 3')
AGREEING = ('Yes', 'OK', 'Okay', 'Continue', 'Confirm', 'Accept', 'I agree', 'Yes, please', 'Start', 'Try it')
PRICED = ('Insurance for $5?', 'Get Premium today', 'Your subscription renews', 'Only 4.99 USD', '7 day free trial',
          'Billed per month')


def element(kind, label, y=0, ident=None, x=0):
    return {'type': kind, 'label': label, 'value': None, 'id': ident, 'enabled': True, 'on_screen': True,
            'frame': {'x': x, 'y': y, 'width': 100, 'height': 40}}


def screen(*more):
    return [element('Application', 'Poker', 0) | {'frame': {'x': 0, 'y': 0, 'width': 400, 'height': 800}},
            element('Heading', 'Table', 10), *more]


class Driver:
    def __init__(self, taps=None):
        self.tapped, self.typed = [], []
        if taps:
            self.taps = taps

    def tap(self, **how):
        self.tapped.append(how)

    def type(self, text):
        self.typed.append(text)


def read(elements):
    return {'elements': elements, 'seen': {str(i): {'hit': True, 'drawn': True} for i in range(len(elements))}}


def perform(label, *around, taps=None, step=None):
    """One step on a screen with this button, as every path does it: `(problem, taps made)`."""
    driver = Driver(taps)
    shown = screen(element('Button', label, 100), *around)
    problem = observe.perform(driver, step or {'tap': {'label': label, 'type': 'Button'}}, read(shown))
    return problem, len(driver.tapped)


class RuleTest(unittest.TestCase):
    def test_a_button_that_buys_is_not_tapped(self):
        for label in BUYING:
            with self.subTest(label=label):
                problem, taps = perform(label)
                self.assertIn(purchase.MARK, problem or '')
                self.assertEqual(taps, 0)

    def test_an_ordinary_button_is_tapped(self):
        for label in ORDINARY + AGREEING:
            with self.subTest(label=label):
                self.assertEqual(perform(label), (None, 1))

    def test_agreeing_is_refused_where_a_price_or_a_purchase_is_named(self):
        for label in AGREEING:
            for text in PRICED:
                with self.subTest(label=label, text=text):
                    problem, taps = perform(label, element('StaticText', text, 300))
                    self.assertIn(purchase.MARK, problem or '')
                    self.assertEqual(taps, 0)
        self.assertEqual(perform('No thanks', element('StaticText', PRICED[0], 300)), (None, 1))
        off = element('StaticText', PRICED[0], 300) | {'on_screen': False}
        self.assertEqual(perform('Yes', off), (None, 1))

    def test_an_identifier_and_a_text_inside_the_button_count(self):
        shown = screen(element('Button', 'Go', 100, ident='proUpgradeButton'))
        self.assertIn(purchase.MARK, observe.perform(Driver(), {'tap': {'label': 'Go'}}, read(shown)))
        card = element('Button', 'Gold plan', 100)
        inside = element('StaticText', '$9.99', 100)
        inside['frame'] = {'x': 5, 'y': 105, 'width': 40, 'height': 20}
        self.assertIn(purchase.MARK, observe.perform(Driver(), {'tap': {'label': 'Gold plan'}}, read(screen(card, inside))))

    def test_a_tap_at_a_position_and_a_field_to_type_in(self):
        self.assertEqual(perform('Unlock Pro', step={'tap_at': [50, 120]})[1], 0)
        self.assertEqual(perform('Save', step={'tap_at': [50, 120]}), (None, 1))
        # nothing there has a name: left alone only where the screen names a price
        self.assertEqual(perform('Save', step={'tap_at': [300, 700]}), (None, 1))
        self.assertEqual(perform('Save', element('StaticText', '$5', 300), step={'tap_at': [300, 700]})[1], 0)
        step = {'type': {'into': {'label': 'Upgrade'}, 'text': 'x'}}
        self.assertEqual(perform('Upgrade', step=step)[1], 0)

    def test_an_allowance_is_by_the_whole_label_and_is_noted(self):
        self.assertEqual(perform('Bet $5')[1], 0)
        taps = purchase.Taps(['Bet $5'])
        self.assertEqual(perform('Bet $5', taps=taps), (None, 1))
        self.assertEqual(perform('Bet $50', taps=taps)[1], 0)
        self.assertEqual([t['button'] for t in taps.allowed], ['Bet $5'])
        self.assertEqual([t['button'] for t in taps.refused], ['Bet $50'])
        insurance = purchase.Taps(['yes'])
        self.assertEqual(perform('Yes', element('StaticText', PRICED[0], 300), taps=insurance), (None, 1))

    def test_a_system_sheet_ends_the_run_whatever_is_allowed(self):
        taps = purchase.Taps(['Subscribe', 'Cancel'])
        for text in ('Double Click to Subscribe', 'Confirm with Side Button', '[Environment: Sandbox]'):
            for label in ('Cancel', 'Subscribe'):
                with self.subTest(text=text, label=label), self.assertRaises(purchase.SheetUp):
                    perform(label, element('StaticText', text, 300), taps=taps)
        self.assertNotIsInstance(purchase.SheetUp(), Exception)  # `except Exception` must not carry on past it

    def test_every_read_of_the_simulator_sees_the_sheet(self):
        tree = [{'type': 'Application', 'AXLabel': 'App', 'frame': {'x': 0, 'y': 0, 'width': 400, 'height': 800},
                 'children': [{'type': 'StaticText', 'AXLabel': 'Confirm your In-App Purchase',
                               'frame': {'x': 0, 'y': 0, 'width': 10, 'height': 10}}]}]
        driver = axe.Axe('u', lambda _: True)
        with mock.patch.object(driver, 'run', return_value=json.dumps(tree)), self.assertRaises(purchase.SheetUp):
            driver.describe()

    def test_nothing_else_taps(self):
        """A new path cannot forget the rule: only these files call a driver's `tap`."""
        callers = {f.name for f in (ROOT / 'scripts' / 'qa_core').glob('*.py') if 'driver.tap(' in f.read_text()}
        self.assertEqual(callers, {'purchase.py', 'smoke.py'})  # smoke's is Foundry's own check app
        for f in (ROOT / 'scripts' / 'qa_core').glob('*.py'):
            self.assertNotIn('device.tap(', f.read_text(), f.name)


class PathsTest(unittest.TestCase):
    def test_the_exploration_leaves_them_and_taps_the_rest(self):
        buttons = [element('Button', label, 100 + 50 * n) for n, label in
                   enumerate(('Unlock Pro', 'Rebuy $1,000', 'Yes', 'Profile', 'Delete', 'Bet $5'))]
        elements = screen(*buttons, element('StaticText', 'Insurance for $5?', 700))
        taps = purchase.Taps(['Bet $5'])
        driver, tapped = Driver(taps), []
        run = mock.Mock(axe=lambda: driver)
        seen = findings.Visits(findings.Findings(), '.')
        with mock.patch.object(findings, '_go', return_value=(driver, elements)), \
                mock.patch.object(findings, '_dead_end', return_value=False), \
                mock.patch.object(findings.observe, '_hit', return_value=True), \
                mock.patch.object(seen, 'visit'), \
                mock.patch.object(findings, '_button', side_effect=lambda *a: tapped.append(a[4])), \
                tempfile.TemporaryDirectory() as folder:
            findings.explore(run, 'app', None, [[{'tap': {'label': 'Table'}}]], folder, seen)
        self.assertEqual(tapped, ['Profile', 'Bet $5'])
        self.assertEqual([t['button'] for t in taps.refused], ['Unlock Pro', 'Rebuy $1,000', 'Yes'])
        self.assertEqual(seen.skipped, ["left untapped on 'Table': Delete"])

    def test_the_sweep_does_not_open_a_tab_that_buys(self):
        elements = screen(element('RadioButton', 'Today', 100) | {'value': '1'}, element('RadioButton', 'Go Pro', 200))
        taps = purchase.Taps()
        one = sweep._Sweep(mock.Mock(taps=taps, device='iPhone'), 'app',
                           [{'name': 'Table', 'elements': elements, 'way': []}], Path('.'))
        with mock.patch.object(one, 'reach', side_effect=AssertionError('opened')):
            one.open_tabs()
        self.assertEqual([t['button'] for t in taps.refused], ['Go Pro'])

    def test_web_taps_go_through_the_rule(self):
        device = Driver()
        web = web_device.WebRun(device, Path('.'), 1)
        shown = screen(element('Button', 'Upgrade', 100))
        self.assertIn(purchase.MARK, observe.perform(web.axe(), {'tap': {'label': 'Upgrade'}}, read(shown)))
        self.assertEqual((device.tapped, len(web.taps.refused)), ([], 1))

    def test_a_replay_of_an_older_file_is_refused_at_the_tap(self):
        saved = {'id': 'c01', 'text': "Tapping 'Unlock Pro' shows 'Done'.", 'go': [],
                 'action': [{'tap': {'label': 'Unlock Pro'}}]}
        driver = Driver()
        shown = screen(element('Button', 'Unlock Pro', 100))
        problem = observe.perform(driver, replay.run_plan(saved)['action'][0], read(shown))
        self.assertIn(purchase.MARK, problem)
        self.assertEqual(driver.tapped, [])
        # and a file cannot grant an allowance
        self.assertIn('key it must not', replay.refused(saved | {'allow': ['Unlock Pro']}, 25))

    def test_the_export_leaves_them_out_and_carries_the_rule(self):
        def entry(n, label):
            text = f"Tapping {label} shows 'Done'."
            heading = {'visible': {'label': 'Table', 'type': 'Heading'}}
            return {'id': f'c{n:02d}', 'text': text, 'go': [], 'start': [heading],
                    'action': [{'tap': {'label': label}}], 'screen': heading, 'expect': [{'visible': {'label': 'Done'}}]}

        saved = [entry(1, 'Save'), entry(2, 'Unlock Pro'), entry(3, 'Bet $5')]
        data = {'commit': 'abc', 'bundle_id': 'a.b', 'saved': {e['id']: e for e in saved}, 'left_out': {}}
        swift, tests, left = xcuitest.render(data, [e['text'] for e in saved], 'QATests', max_steps=5, wait=5)
        self.assertEqual(tests, ['c01'])
        self.assertEqual([e['id'] for e in left], ['c02', 'c03'])
        self.assertTrue(all(purchase.MARK in e['reason'] for e in left))
        for part in ('buys(node, all)', 'systemSheet(all)', 'rebuy', 'double[- ]click'):
            self.assertIn(part, swift)
        self.assertNotIn('__', swift.split('final class')[1])

    def test_the_settings_and_the_report(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / 'qa.toml'
            file.write_text('[taps]\nallow = ["Bet $5", "Insurance"]\n')
            self.assertEqual(config.load(folder, file).allow_taps, ['Bet $5', 'Insurance'])
            self.assertEqual(config.load(folder).allow_taps, [])
            file.write_text('[taps]\nallow = "Bet"\n')
            with self.assertRaises(QaError):
                config.load(folder, file)
        taps = purchase.Taps(['Bet $5', 'Insurance'])
        perform('Bet $5', taps=taps)
        perform('Unlock Pro', taps=taps)
        perform('Unlock Pro', taps=taps)  # listed once
        said = report.markdown({'status': 'pass', 'taps': taps.summary()})
        self.assertEqual(said.count(purchase.MARK), 1)
        self.assertIn('`Unlock Pro` on `Table`', said)
        self.assertIn('`Bet $5`: let through on `Table`', said)
        self.assertIn('`Insurance`: not needed', said)


if __name__ == '__main__':
    unittest.main()
