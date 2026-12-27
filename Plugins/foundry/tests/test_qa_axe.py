"""AXe's states and fallbacks, the closed list of commands, and the reading of a screen."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fixtures'))

from qa_stubs import QaCase  # noqa: E402
from qa_core import QaError, axe, smoke  # noqa: E402

UDID = 'AAAAAAAA-0000-0000-0000-000000000000'


class StateTest(QaCase):
    def test_every_state(self):
        for version, state in (('2.3.0', 'ok'), ('2.3.9', 'ok'), ('2.2.9', 'old'), ('3.0.0', 'too new'),
                               ('fail', 'broken'), ('no version here', 'broken')):
            with self.subTest(version=version):
                self.stubs.switch(axe_version=version)
                found = axe.state()
                self.assertEqual(found['state'], state)
                self.assertIsNone(found['warning'])
                self.assertIsNone(found['install'])

    def test_newer_minor_warns(self):
        self.stubs.switch(axe_version='2.4.0')
        found = axe.state()
        self.assertEqual(found['state'], 'ok')
        self.assertIn('2.4.0', found['warning'])

    def test_missing_says_how_to_install(self):
        (self.stubs.bin / 'axe').unlink()
        found = axe.state()
        self.assertEqual(found['state'], 'missing')
        self.assertEqual(found['install'], 'brew install cameroncooke/axe/axe')

    def assert_fallback(self, result):
        self.assertEqual((result['status'], result['driver'], result['can_tap']), ('ok', 'simctl', False),
                         result['reason'])
        self.assertEqual([Path(p).name for p in result['screenshots']], ['light.png', 'dark.png'])
        self.assertEqual(self.left_over(), [])

    def test_unusable_axe_falls_back(self):
        for version in ('2.0.0', '3.1.0', 'fail'):
            with self.subTest(version=version):
                self.stubs.switch(axe_version=version)
                self.stubs.change(log=[])
                self.assert_fallback(smoke.run(self.project))
                self.assertEqual(self.stubs.log('axe'), [['axe', '--version']])

    def test_missing_axe_falls_back(self):
        (self.stubs.bin / 'axe').unlink()
        result = smoke.run(self.project)
        self.assert_fallback(result)
        self.assertIn('brew install', result['reason'])

    def test_dead_tap_or_failing_doctor_never_taps_the_app(self):
        for switches in ({'tap_dead': True}, {'fail': ['doctor']}):
            with self.subTest(**switches):
                self.stubs.switch(**switches)
                self.stubs.change(taps=[])
                result = smoke.run(self.project)
                self.assert_fallback(result)
                self.assertEqual(result['reason'], "the tap on Foundry's check app had no effect")
                self.assertEqual([t for t in self.stubs.state()['taps'] if t[0] != 'dev.foundry.qacheck'], [])

    def test_only_listed_commands_on_the_created_simulator(self):
        result = smoke.run(self.project)
        self.assertEqual((result['status'], result['driver']), ('ok', 'axe'), result['reason'])
        created = self.stubs.state()['created']
        self.assertEqual(len(created), 1)
        lines = [line for line in self.stubs.log('axe') if line[1] != '--version']
        self.assertTrue(lines)
        for line in lines:
            self.assertIn(line[1], axe.ALLOWED)
            self.assertEqual(line[line.index('--udid') + 1], created[0])
        self.assertEqual([e['label'] for e in result['screen']], ['App', 'Go', 'Off screen'])
        self.assert_users_untouched()


class ArgvTest(unittest.TestCase):
    def build(self, command, *args, owns=lambda u: u == UDID):
        return axe.argv(command, args, UDID, owns)

    def test_udid_is_appended(self):
        self.assertEqual(self.build('tap', '--label=-x'), ['axe', 'tap', '--label=-x', '--udid', UDID])
        self.assertEqual(self.build('list-simulators'), ['axe', 'list-simulators'])
        self.assertEqual(self.build('button', 'home')[:3], ['axe', 'button', 'home'])

    def test_refused(self):
        for command in ('agent', 'remote', 'init', 'serve', 'shutdown', 'batch'):
            with self.subTest(command=command), self.assertRaises(QaError):
                self.build(command)
        for args in (('button', 'lock'), ('button',), ('doctor', '--restart-device-service'),
                     ('tap', '--udid'), ('tap', '--udid=other'), ('describe-ui', '--device-set=/x'),
                     ('type', '--file', 'x'), ('tap', '--agent'), ('type', '--input-mode=x')):
            with self.subTest(args=args), self.assertRaises(QaError):
                self.build(*args)
        with self.assertRaises(QaError):
            self.build('tap', owns=lambda u: False)


class ElementsTest(unittest.TestCase):
    def test_flattens_and_marks_off_screen(self):
        def node(kind, label, frame, children=()):
            return {'type': kind, 'AXLabel': label, 'frame': dict(zip(('x', 'y', 'width', 'height'), frame)),
                    'children': list(children)}

        tree = [node('Application', 'App', (0, 0, 100, 200), [
            node('Group', None, (0, 0, 100, 200), [node('Button', 'Go', (1, 1, 10, 10))]),
            node('Cell', 'Hidden', (0, 0, 0, 0)), node('Cell', 'Below', (0, 500, 10, 10)),
            node('Image', None, (1, 1, 5, 5))])]
        found = axe.elements(tree)
        self.assertEqual([(e['label'], e['on_screen']) for e in found],
                         [('App', True), ('Go', True), ('Hidden', False), ('Below', False), (None, True)])
        self.assertEqual(len(axe.find(found, label='Go')), 1)
        self.assertEqual(axe.find(found, label='Hidden'), [])


if __name__ == '__main__':
    unittest.main()
