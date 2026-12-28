"""The sweep of sizes and appearances after a run has driven, on the stand-ins: each variant is visited or said not to
have been, with the reason."""
import json
import stat
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from qa_stubs import IPHONES, RUNTIMES  # noqa: E402
from support import write  # noqa: E402
from qa_core import QaError, Stopped, axe, config, findings, observe, sweep  # noqa: E402
import test_qa_session  # noqa: E402  (its classes are reached through it, so their tests run once)

IPHONE = {'iphone-light', 'iphone-dark', 'iphone-large-text'}
DUO = set(sweep.DUO_VARIANTS)


class SweepRunTest(test_qa_session.SessionCase):
    def setUp(self):
        super().setUp()
        self.config()  # the sweep is on unless the settings turn it off
        for module, name, value in ((sweep, 'WAIT_AFTER_MODE', 0), (sweep, 'WAIT_AFTER_HINGE', 0),
                                    (findings, 'WAIT_AFTER_MODE', 0), (observe, 'SETTLE', 0),
                                    (observe, 'INTERVAL', 0.1)):
            patcher = mock.patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def swept(self, **switches):
        self.claude()
        self.stubs.switch(verify=True, **switches)
        result = self.run_qa()
        self.assertEqual(result['status'], 'pass', result)  # the sweep changes no verdict
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()
        return result

    def checked(self, result) -> set:
        return {c['variant'] for c in result['sweep']['checked']}

    def missed(self, result) -> dict:
        return {n['variant']: n['reason'] for n in result['sweep']['not_checked']}

    def types_made(self) -> list:
        return [line[4] for line in self.stubs.log('xcrun') if line[1:3] == ['simctl', 'create']]

    def test_every_variant_of_the_screen_reached(self):
        result = self.swept()
        self.assertEqual((self.checked(result), self.missed(result)), (IPHONE | DUO, {}))
        self.assertEqual(self.types_made(), ['type.iPhone-17', 'type.iPhone-Duo'])
        self.assertEqual({c['screen'] for c in result['sweep']['checked']}, {'Home'})
        for entry in result['sweep']['checked']:
            elements = json.loads(Path(entry['elements']).read_text())
            self.assertIn('Done', [e['label'] for e in elements], entry['variant'])
            width = struct.unpack('>I', Path(entry['screenshot']).read_bytes()[16:20])[0]
            self.assertEqual(width, 720 if entry['variant'].startswith('duo-open') else 400, entry['variant'])
            for file in (entry['elements'], entry['screenshot']):
                self.assertEqual(stat.S_IMODE(Path(file).stat().st_mode), 0o600)
        report = Path(result['report']).read_text()
        self.assertIn('## Sizes and appearances', report)
        self.assertIn('duo-open-dark', report)
        self.assertNotIn('Not checked', report)

    def test_an_open_duo_is_read_in_the_shape_of_its_screen(self):
        result = self.swept()
        entry = next(c for c in result['sweep']['checked'] if c['variant'] == 'duo-open-light')
        elements = json.loads(Path(entry['elements']).read_text())
        self.assertEqual((elements[0]['frame']['width'], elements[0]['frame']['height']), (720, 560))
        self.assertTrue(next(e for e in elements if e['label'] == 'Help')['on_screen'])
        self.assertIn(('StaticText', 'Home'), [(e['type'], e['label']) for e in elements])  # the title, as plain text

    def test_another_screen_on_the_duo_is_not_taken(self):
        result = self.swept(other_duo=True)
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        for reason in self.missed(result).values():
            self.assertIn('came up instead', reason)

    def test_a_screenshot_of_another_shape_is_not_taken(self):
        result = self.swept(sideways_picture=True)
        opened = {'duo-open-light', 'duo-open-dark'}
        self.assertFalse(self.checked(result) & opened)
        for variant in opened:
            self.assertIn('not of the screen', self.missed(result)[variant])

    def test_the_screen_is_read_again_after_a_hinge_move(self):
        self.swept()
        calls = [line[1:4] for line in self.stubs.log('axe')]
        opened = calls.index(['hinge', 'set', 'open'])
        self.assertEqual(calls[opened + 1][0], 'describe-ui')

    def set_by_simctl(self) -> list:
        """The text sizes `simctl` was told to set: none while AXe takes the command."""
        return [line for line in self.stubs.log('xcrun') if line[1:3] == ['simctl', 'ui'] and len(line) == 6
                and line[4] == 'content_size']

    def test_axe_sets_the_settings_itself(self):
        self.swept()
        said = [line[1:5] for line in self.stubs.log('axe')]
        self.assertIn(['settings', 'set', '--appearance', 'dark'], said)
        self.assertIn(['settings', 'set', '--text-size', sweep.LARGE_TEXT], said)
        self.assertEqual(self.set_by_simctl(), [])

    def test_a_hinge_that_does_not_move(self):
        result = self.swept(hinge_stuck=True)
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        self.assertIn('did not move', self.missed(result)['duo-open-light'])
        self.assertIn('Not checked', Path(result['report']).read_text())

    def test_axe_without_hinge(self):
        result = self.swept(axe_lacks=['hinge'])
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        self.assertIn('Unknown subcommand', self.missed(result)['duo-closed-light'])

    def test_axe_without_settings_leaves_them_to_simctl(self):
        result = self.swept(axe_lacks=['settings'])
        self.assertEqual((self.checked(result), self.missed(result)), (IPHONE | DUO, {}))
        self.assertTrue(self.set_by_simctl())

    def test_a_text_size_that_does_not_take(self):
        result = self.swept(stuck=['content_size'])
        self.assertEqual(self.checked(result), IPHONE - {'iphone-large-text'} | DUO)
        self.assertIn('did not take', self.missed(result)['iphone-large-text'])

    def test_an_appearance_that_does_not_take(self):
        result = self.swept(stuck=['appearance'])
        dark = {'iphone-dark', 'duo-closed-dark', 'duo-open-dark'}
        self.assertEqual(self.checked(result), (IPHONE | DUO) - dark)
        self.assertEqual(set(self.missed(result)), dark)

    def test_a_screen_that_cannot_be_reached_again(self):
        result = self.swept(no_go_large=True)
        self.assertEqual(self.checked(result), IPHONE - {'iphone-large-text'} | DUO)
        self.assertIn('reached again', self.missed(result)['iphone-large-text'])

    def test_no_duo_installed(self):
        phones = [t for t in IPHONES if 'Duo' not in t['name']]
        self.stubs.change(runtimes=[r | {'supportedDeviceTypes': phones} for r in RUNTIMES])
        result = self.swept()
        self.assertEqual(self.checked(result), IPHONE)
        self.assertEqual(set(self.missed(result)), DUO)
        self.assertIn('iPhone Duo', self.missed(result)['duo-open-dark'])

    def test_settings_that_name_a_duo_still_give_an_iphone(self):
        write(self.project, '.claude/foundry/qa.toml', '[simulator]\ndevice = "type.iPhone-Duo"\n'
                                                       '[limits]\nwait_seconds = 1\nload_wait_seconds = 1\n')
        result = self.swept()
        self.assertEqual(self.types_made(), ['type.iPhone-Duo', 'type.iPhone-17', 'type.iPhone-Duo'])
        self.assertEqual(self.checked(result), IPHONE | DUO)

    def test_turned_off(self):
        self.config('sweep = false')
        result = self.swept()
        self.assertEqual(result['sweep'], {'off': True, 'checked': [], 'not_checked': []})
        self.assertEqual(self.types_made(), ['type.iPhone-17'])
        self.assertIn('the sweep is turned off', Path(result['report']).read_text())

    def test_no_model_call_is_added(self):
        fake = self.claude()
        self.config('sweep = false')
        self.run_qa()
        without = len(fake.calls())
        self.config()
        self.assertEqual(self.run_qa()['status'], 'pass')
        self.assertEqual(len(fake.calls()), 2 * without)

    def test_a_stop_in_the_sweep_leaves_nothing(self):
        self.claude()
        with mock.patch.object(sweep._Sweep, 'duo', side_effect=Stopped('SIGTERM')), self.assertRaises(Stopped):
            self.run_qa()
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()

    def test_a_part_that_breaks_is_not_checked(self):
        with mock.patch.object(sweep._Sweep, 'large', side_effect=KeyError('frame')):
            result = self.swept()
        self.assertEqual(self.checked(result), IPHONE - {'iphone-large-text'} | DUO)
        self.assertEqual(set(self.missed(result)), {'iphone-large-text'})


class SweepRulesTest(test_qa_session.QaCase):
    def element(self, kind, label):
        return {'type': kind, 'label': label, 'on_screen': True}

    def test_what_is_not_revisited_is_said(self):
        seen = findings.Visits(findings.Findings(), self.tmp)
        seen.reached = {n: {'name': f's{n}', 'elements': [], 'way': None if n == 0 else []}
                        for n in range(sweep.MOST_SCREENS + 2)}
        screens, left = sweep._screens(seen)
        self.assertEqual(len(screens), sweep.MOST_SCREENS)
        self.assertEqual({n['screen'] for n in left}, {'s0', f's{sweep.MOST_SCREENS + 1}'})
        self.assertEqual(len(left), 2 * len(sweep.VARIANTS))

    def test_a_tap_at_a_position_is_not_taken_on_another_size(self):
        one = sweep._Sweep(None, 'b', [{'name': 'Home', 'elements': [], 'way': [{'tap_at': [1, 2]}]}], self.tmp)
        one.duo()
        self.assertEqual(one.checked, [])
        self.assertEqual({n['variant'] for n in one.not_checked}, DUO)

    def test_the_same_screen(self):
        app, heading = self.element('Application', 'App'), self.element('Heading', 'Home')
        self.assertTrue(sweep._same([app, heading], [app, self.element('Button', 'More'), heading]))
        self.assertFalse(sweep._same([app, heading], [app, self.element('Heading', 'Settings')]))
        a, b, c = (self.element('Button', x) for x in 'abc')
        self.assertTrue(sweep._same([app, a, b], [app, a]))
        self.assertFalse(sweep._same([app, a, b], [app, c]))

    def text(self, kind, label, y):
        return self.element(kind, label) | {'frame': {'x': 0, 'y': y, 'width': 100, 'height': 20}}

    def test_the_same_screen_with_its_title_as_plain_text(self):
        app, go = self.element('Application', 'App'), self.element('Button', 'Go')
        before = [app, self.text('Heading', 'Home', 100), go]
        title = self.text('StaticText', 'Home', 90)
        self.assertTrue(sweep._same(before, [app, title, go]))
        # another screen with the old title as a row or a caption, under a title of its own
        other = self.text('StaticText', 'Settings', 90)
        self.assertFalse(sweep._same(before, [app, other, go, self.text('StaticText', 'Home', 300)]))
        # another screen with a heading of its own, wherever it is
        self.assertFalse(sweep._same(before, [app, title, go, self.text('Heading', 'Settings', 300)]))
        # the same title over other contents
        self.assertFalse(sweep._same(before, [app, title, self.element('Button', 'Delete')]))
        self.assertFalse(sweep._same(before, [app, title]))
        # a section heading the screen already had is not another screen's
        section = self.text('Heading', 'Recent', 200)
        self.assertTrue(sweep._same([*before, section], [app, title, go, section]))

    def test_the_screen_has_the_size_of_the_group_turned_sideways(self):
        def node(kind, width, height, children=()):
            return {'type': kind, 'AXLabel': 'x' if kind != 'Group' else None,
                    'frame': {'x': 0, 'y': 0, 'width': width, 'height': height}, 'children': list(children)}
        button = node('Button', 80, 40)
        button['frame']['x'] = 800
        turned = axe.elements([node('Application', 669, 951, [node('Group', 951, 669, [button])])])
        self.assertEqual([(e['frame']['width'], e['on_screen']) for e in turned], [(951, True), (80, True)])
        plain = axe.elements([node('Application', 669, 951, [node('Group', 600, 400, [button])])])
        self.assertEqual([(e['frame']['width'], e['on_screen']) for e in plain], [(669, True), (80, False)])

    def test_the_setting_is_true_or_false(self):
        self.assertTrue(config.load(self.project).sweep)
        write(self.project, 'other.toml', 'sweep = "no"')
        with self.assertRaisesRegex(QaError, 'sweep'):
            config.load(self.project, self.project / 'other.toml')


if __name__ == '__main__':
    unittest.main()
