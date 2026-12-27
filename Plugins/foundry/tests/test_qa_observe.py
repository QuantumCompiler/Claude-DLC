"""Reading the screen, doing steps and one attempt, with a fake driver and run; and `qa.py verify` on the stand-ins."""
import contextlib
import io
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from qa_stubs import QaCase  # noqa: E402
from test_qa_pixels import BLACK, canvas, png  # noqa: E402
from qa_core import QaError, observe, sim, verdict  # noqa: E402

import qa  # noqa: E402


def node(kind, label, frame, children=()):
    return {'type': kind, 'AXLabel': label, 'AXValue': None, 'AXUniqueId': None,
            'frame': dict(zip(('x', 'y', 'width', 'height'), frame)), 'children': list(children)}


class Driver:
    """A screen of 200 by 400 points: a heading and a button; a tap brings up `Done`."""

    def __init__(self):
        self.done, self.covered, self.calls = False, (), []

    def nodes(self):
        found = [node('Heading', 'Home', (20, 80, 100, 30)), node('Button', 'Go', (20, 130, 100, 30))]
        return found + ([node('StaticText', 'Done', (20, 180, 100, 30))] if self.done else [])

    def describe(self, point=None):
        if not point:
            return [node('Application', 'App', (0, 0, 200, 400), self.nodes())]
        for n in self.nodes():
            f = n['frame']
            if f['y'] <= point[1] <= f['y'] + f['height'] and n['AXLabel'] not in self.covered:
                return n
        raise QaError('covered')

    def screenshot(self, path):
        marks = [(n['frame']['x'] + 30, n['frame']['y'] + 12, 20, 6, BLACK) for n in self.nodes()]
        png(path, canvas(200, 400, *marks))

    def tap(self, **where):
        self.calls.append(('tap', where))
        self.done = True

    def type(self, text):
        self.calls.append(('type', text))

    def swipe(self, *line):
        self.calls.append(('swipe', line))


class FakeRun:
    def __init__(self, driver, dies=False):
        self.driver, self.dies, self._rebooted = driver, dies, False

    def on_device(self, action, *args):
        if action is sim.launch:
            self.driver.done = False
        if action is sim.alive:
            return not (self.dies and self.driver.done)
        return None

    def axe(self):
        return self.driver


class Clock:
    now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


PLAN = {'id': 'go', 'text': 'Go shows Done.', 'go': [], 'start': [{'visible': {'label': 'Home'}}],
        'action': [{'tap': {'label': 'Go'}}], 'screen': {'visible': {'label': 'Home'}},
        'expect': [{'visible': {'label': 'Done'}}]}
CFG = SimpleNamespace(wait_seconds=5, launch_args=[], launch_env={})


class ObserveTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.driver = Driver()
        clock = mock.patch.object(observe, 'time', Clock())
        clock.start()
        self.addCleanup(clock.stop)

    def look(self):
        return observe.read(self.driver, PLAN, True, 0, self.folder / 'shot.png')

    def test_read(self):
        seen = self.look()
        self.assertEqual([e['label'] for e in seen['elements']], ['App', 'Home', 'Go'])
        self.assertEqual(seen['seen'], {'1': {'hit': True, 'drawn': True}, '2': {'hit': True, 'drawn': True}})
        self.assertFalse(seen['unexplained'])
        self.driver.covered = ('Go',)
        self.assertEqual(self.look()['seen']['2'], {'hit': False, 'drawn': True})

    def test_perform(self):
        seen = self.look()
        self.assertIsNone(observe.perform(self.driver, {'type': {'into': {'label': 'Go'}, 'text': 'hi'}}, seen))
        self.assertIsNone(observe.perform(self.driver, {'swipe': 'up'}, seen))
        self.assertEqual(self.driver.calls, [('tap', {'x': 70, 'y': 145}), ('type', 'hi'),
                                             ('swipe', (100, 300, 100, 100))])
        self.assertIn('absent', observe.perform(self.driver, {'tap': {'label': 'Nope'}}, seen))
        self.assertEqual(len(self.driver.calls), 3)

    def attempt(self, **more):
        return observe.attempt(FakeRun(self.driver, **more), 'app', CFG, PLAN, self.folder)

    def test_attempt_passes(self):
        trace = self.attempt()
        self.assertEqual((trace['problem'], len(trace['before']), len(trace['steps'])), (None, 2, 1))
        self.assertGreaterEqual(trace['after'][-1]['t'] - trace['after'][0]['t'], verdict.HOLD)
        self.assertEqual(verdict.judge(PLAN, trace)['verdict'], 'pass')

    def test_attempt_sees_a_crash(self):
        trace = self.attempt(dies=True)
        self.assertTrue(trace['crashed'])
        self.assertEqual(verdict.judge(PLAN, trace)['verdict'], 'fail')

    def test_an_axe_error_is_the_problem(self):
        self.driver.tap = mock.Mock(side_effect=QaError('`axe tap` did not answer'))
        trace = self.attempt()
        self.assertEqual(trace['problem'], '`axe tap` did not answer')
        self.assertEqual(verdict.judge(PLAN, trace)['verdict'], 'could not check')


class VerifyTest(QaCase):
    def test_verify_end_to_end(self):
        self.stubs.switch(verify=True)
        plan = self.tmp / 'plan.json'
        plan.write_text(json.dumps({'criteria': [PLAN | {'screen': {'visible': {'label': 'Home'}}}]}))
        out, printed = self.tmp / 'out', io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = qa.main(['verify', '--project', str(self.project), '--plan', str(plan), '--out', str(out)])
        result = json.loads(printed.getvalue())
        self.assertEqual((code, result['status']), (0, 'pass'), result)
        self.assertEqual(result['results'][0]['verdict'], 'pass')
        for name in ('result.json', 'trace-go-1.json', 'go.png'):
            self.assertEqual(stat.S_IMODE((out / name).stat().st_mode), 0o600)
        self.assertEqual(self.left_over(), [])
        self.assert_users_untouched()

    def test_without_axe_nothing_is_checked(self):
        self.stubs.switch(axe_version='1.0.0')
        plan = self.tmp / 'plan.json'
        plan.write_text(json.dumps({'criteria': [PLAN]}))
        result = observe.check(self.project, plan)
        self.assertEqual((result['status'], result['results'][0]['verdict']), ('could not check',) * 2)
        self.assertIn('AXe is old', result['results'][0]['reason'])
        self.assertEqual(self.left_over(), [])


if __name__ == '__main__':
    unittest.main()
