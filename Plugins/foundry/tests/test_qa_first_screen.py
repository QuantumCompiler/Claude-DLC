"""A first screen with no heading is known by all it shows, and by nothing less."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))

from qa_core import config, observe, plan, replay, verdict  # noqa: E402

SAMPLE = HERE.parent / 'sample' / 'qa' / 'app'
ENTRY = {'id': 'c01', 'text': 'Tapping Finish on the Timer screen returns to the home screen.', 'picture': False,
         'start': [{'visible': {'label': 'Timer', 'type': 'Heading'}}], 'action': [{'tap': {'label': 'Finish'}}],
         'screen': plan.FIRST, 'expect': [plan.FIRST]}


def element(kind, label, y):
    return {'type': kind, 'label': label, 'value': None, 'id': None, 'enabled': True, 'on_screen': True,
            'frame': {'x': 0, 'y': y, 'width': 100, 'height': 40}}


def screen(*parts):
    root = element('Application', 'App', 0) | {'frame': {'x': 0, 'y': 0, 'width': 400, 'height': 800}}
    return [root, *[element(kind, label, 50 * n) for n, (kind, label) in enumerate(parts, 1)]]


HOME = screen(('Button', 'Inbox'), ('Button', 'Timer'), ('StaticText', 'Pick one'))
TIMER = screen(('Heading', 'Timer'), ('Button', 'Finish'))


def read(elements, t=0.0, hit=True):
    seen = {str(i): {'hit': hit, 'drawn': True} for i in range(len(elements))}
    return {'t': t, 'running': True, 'elements': elements, 'seen': seen, 'unexplained': False}


class UntitledTest(unittest.TestCase):
    def filled(self) -> dict:
        return plan.run_plan(plan.first_screen(ENTRY, HOME))

    def judged(self, after, **more) -> str:
        run_plan = self.filled()
        trace = {'problem': None, 'before': [read(TIMER), read(TIMER)], 'peek': [], 'crashed': False,
                 'wait_seconds': 5, 'after': [read(after, t, **more) for t in (0.0, 2.0, 4.0, 6.0)],
                 'steps': [{'step': run_plan['action'][0], 'phase': 'action', 'done': True, 'problem': None,
                            'read': read(TIMER)}]}
        return verdict.judge(run_plan, trace)['verdict']

    def test_the_return_to_a_first_screen_with_no_heading_passes(self):
        self.assertEqual(verdict.problems(self.filled()), [])
        self.assertEqual(self.judged(HOME), 'pass')

    def test_any_other_screen_does_not(self):
        others = {'still the timer': TIMER, 'blank': screen(),
                  'one more element': HOME + [element('Button', 'Back', 700)],
                  'one less': HOME[:-1],
                  'another with no heading': screen(('Button', 'Inbox'), ('Button', 'Timer'), ('StaticText', 'Done'))}
        for name, elements in others.items():
            self.assertEqual(self.judged(elements), 'could not check', name)
        self.assertEqual(self.judged(HOME, hit=False), 'could not check', 'covered')

    def test_too_little_to_know_a_screen_by_is_refused(self):
        for elements in (screen(), screen(('Button', 'Inbox'), ('Button', 'Timer')),
                         screen(('StaticText', 'a'), ('StaticText', 'b'), ('StaticText', 'c'))):
            self.assertIsNone(plan.first_screen(ENTRY, elements))

    def test_its_buttons_are_tried_for_a_hit(self):
        named = observe.selectors(self.filled())
        self.assertIn({'label': 'Inbox', 'type': 'Button'}, named)

    def test_a_planner_cannot_write_it(self):
        written = ENTRY | {'start': [{'same_screen': verdict.identity(HOME)}]}
        self.assertIn('form it must not', plan.guard(written))

    def test_a_replay_keeps_it(self):
        run_plan = self.filled()
        saved = {k: run_plan[k] for k in replay.KEYS if k in run_plan} | {replay.MARKS: replay._marks(ENTRY)}
        self.assertIsNone(replay.refused(saved, 25))

    def test_the_samples_settings_take_the_title_away(self):
        cfg = config.load(None, SAMPLE / 'qa-untitled.toml')
        self.assertEqual((cfg.launch_args, cfg.sweep), (['-fixed-data', '-untitled-home'], False))
        source = (SAMPLE / 'QASample.swift').read_text()
        self.assertIn('contains("-untitled-home")', source)
        self.assertIn('.navigationTitle(untitledHome ? "" : "Sample")', source)
        self.assertEqual(cfg.commands, config.load(None, SAMPLE / 'qa.toml').commands)


if __name__ == '__main__':
    unittest.main()
