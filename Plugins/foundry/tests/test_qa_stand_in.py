"""The free stand-in for the model in `sample/qa/`, through the runner's own callers."""
import functools
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from qa_core import drive, findings, model, plan  # noqa: E402

STAND_IN = ROOT / 'sample' / 'qa' / 'stand_in.py'
WORDS = plan.ticket_criteria(ROOT / 'sample' / 'qa' / 'run-ticket.md')


def element(kind, label):
    return {'type': kind, 'label': label, 'value': None, 'id': None, 'on_screen': True}


HOME = element('Heading', 'Sample')


class StandInTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        # run through a launcher, so the test does not need the file's executable bit
        launcher = self.tmp / 'claude'
        launcher.write_text(f'#!{sys.executable}\nimport runpy\n'
                            f'runpy.run_path({str(STAND_IN)!r}, run_name="__main__")\n')
        launcher.chmod(0o755)
        patched = mock.patch.dict(os.environ, {'FOUNDRY_QA_CLAUDE_BIN': str(launcher),
                                               'FOUNDRY_QA_SIPS': '/usr/bin/false'})
        patched.start()
        self.addCleanup(patched.stop)
        self.budget = model.Budget(Decimal(5))
        self.ask = functools.partial(model.call, model='stand-in')

    def planned(self):
        entries, failed = plan.make_plan(self.budget, self.ask, WORDS, 'Sample')
        self.assertIsNone(failed)
        return entries

    def step(self, entry, elements, history):
        driver = drive.Driver(self.budget, self.ask, 25)
        read = {'elements': elements, 'seen': {}, 'running': True}
        step = driver.next_step(entry['goal'], entry, read, history)
        return step, driver.why

    def assert_free(self):
        self.assertEqual(self.budget.spent, 0)
        self.assertFalse(self.budget.unknown)
        self.assertEqual([c['error'] for c in self.budget.calls if c['error']], [])

    def test_it_is_a_program(self):
        self.assertTrue(STAND_IN.read_text().startswith('#!/usr/bin/env python3\n'))

    def test_the_plan_passes_the_guards(self):
        entries = self.planned()
        self.assertEqual(len(entries), 14)
        truth = json.loads((ROOT / 'sample' / 'qa' / 'run-truth.json').read_text())
        self.assertEqual(len(truth['criteria']), len(entries))
        for entry in entries:
            self.assertTrue(plan.planned(entry), entry['text'])
            self.assertIsNone(plan.guard(entry), entry['text'])
        self.assertEqual([e['id'] for e in entries if e['picture']], ['c10', 'c12'])
        self.assert_free()

    def test_the_library_ticket_is_planned(self):
        words = plan.ticket_criteria(ROOT / 'sample' / 'qa' / 'library-ticket.md')
        entries, failed = plan.make_plan(self.budget, self.ask, words, 'Sample')
        self.assertIsNone(failed)
        for entry in entries:
            self.assertTrue(plan.planned(entry), entry['text'])
            self.assertIsNone(plan.guard(entry), entry['text'])
        self.assertEqual(plan.check_plan(self.budget, self.ask, entries), {})
        # it has no picture question, and the screens are still looked at with nothing to report
        shot = self.tmp / 'shot.png'
        shot.write_bytes(b'PNG')
        looked = findings.look(self.budget, self.ask, [{'screen': 'Inbox', 'mode': 'light', 'file': str(shot)}], [])
        self.assertEqual((looked['findings'], looked['notes'], looked['missed']), ([], {}, []))
        step, _ = self.step(entries[0], [HOME, element('Button', 'Inbox')], [])
        self.assertEqual(step, {'tap': {'label': 'Inbox', 'type': 'Button'}})
        self.assert_free()

    def test_a_criterion_twice_or_another_one_is_not_planned(self):
        for words in ([WORDS[0], WORDS[0]], [WORDS[0], 'Other.'], []):
            with self.subTest(words=words):
                _, failed = plan.make_plan(model.Budget(Decimal(5)), self.ask, words, 'Sample')
                self.assertIn('not the criteria', failed)

    def test_the_plan_check(self):
        entries = [e for e in self.planned() if not e['picture']]
        self.assertEqual(plan.check_plan(self.budget, self.ask, entries), {})
        self.assert_free()

    def test_a_changed_plan_is_not_accepted(self):
        changed = self.planned()[0] | {'expect': [{'visible': {'label': 'Sync'}}]}
        for entry in (changed, {'id': 'c01', 'text': 'Another criterion.'}):
            budget = model.Budget(Decimal(5))  # a failed call's cost is unknown, which stops a budget
            self.assertIn('not the plan', plan.check_plan(budget, self.ask, [entry])['c01'])

    def test_the_driver_chooses_from_what_is_shown(self):
        entry = self.planned()[0]
        other = element('Button', 'Cart')
        self.assertEqual(self.step(entry, [HOME, other, element('Button', 'Inbox')], [])[0],
                         {'tap': {'label': 'Inbox', 'type': 'Button'}})
        self.assertEqual(self.step(entry, [HOME, other], [])[0], {'swipe': 'up'})
        self.assertEqual(self.step(entry, [element('Heading', 'Inbox')], [])[0], 'done')
        step, why = self.step(entry, [HOME, other], [({'swipe': 'up'}, str(n)) for n in range(3)])
        self.assertEqual((step, why), (None, 'the driver gave up'))
        self.assert_free()

    def test_the_look_reports_nothing_it_did_not_see(self):
        shot = self.tmp / 'shot.png'
        shot.write_bytes(b'PNG')
        pictures = [e for e in self.planned() if e['picture']]
        looked = findings.look(self.budget, self.ask, [{'screen': 'Reading', 'mode': 'light', 'file': str(shot)}],
                               pictures)
        self.assertEqual((looked['findings'], looked['not_looked'], looked['instructions']), ([], [], []))
        self.assertEqual(list(looked['notes']), ['c10'])
        self.assertIn('does not look', looked['notes']['c10'])
        self.assert_free()

    def test_the_look_at_the_sweep_asks_nothing(self):
        shot = self.tmp / 'shot.png'
        shot.write_bytes(b'PNG')
        looked = findings.look(self.budget, self.ask, [{'screen': 'Toolbar', 'mode': 'duo-closed-light',
                                                        'variant': 'duo-closed-light', 'file': str(shot)}], [])
        self.assertEqual((looked['findings'], looked['notes'], looked['missed']), ([], {}, []))
        self.assert_free()

    def test_the_run_is_taken_to_the_toolbar(self):
        entry = self.planned()[-1]
        self.assertEqual(entry['screen'], {'visible': {'label': 'Toolbar', 'type': 'Heading'}})

    def test_the_toolbar_tap_names_the_button(self):
        # iOS has a system group labelled "Toolbar" too, so the label alone is ambiguous
        entry = {e['text']: e for e in self.planned()}['The Toolbar screen has a Print summary button.']
        self.assertEqual(entry['action'], [{'tap': {'label': 'Toolbar', 'type': 'Button'}}])

    def test_an_unknown_call_fails(self):
        for system, text, said in (('You are something else.', 'hello', 'system prompt'),
                                   (plan.PLANNER, '<criteria>\n[{"id":"c01","text":"Other."}]\n</criteria>',
                                    'not the criteria'),
                                   (plan.PLANNER, 'no block', 'no <criteria> block'),
                                   (drive.SYSTEM, 'nonsense', 'could not be read')):
            with self.subTest(said=said):
                answer = model.call(system, [{'type': 'text', 'text': text}], Decimal(1), model='stand-in')
                self.assertIsNone(answer.text)
                self.assertIn(said, answer.error)


if __name__ == '__main__':
    unittest.main()
