"""The ticket, the guards, the plan check and `first_screen`."""
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

from qa_core import QaError, model, plan  # noqa: E402

TEXT = "Tapping Save on the Account screen shows 'Status: Active'."
GOOD = {'id': 'c01', 'text': TEXT, 'goal': 'the Account screen', 'picture': False,
        'start': [{'visible': {'label': 'Account', 'type': 'Heading'}}],
        'action': [{'tap': {'label': 'Save'}}], 'screen': {'visible': {'label': 'Account', 'type': 'Heading'}},
        'expect': [{'visible': {'label': 'Status: Active'}}]}


def answers(data):
    return lambda system, content, limit: model.Answer(json.dumps(data), Decimal('0.01'), None)


class TicketTest(unittest.TestCase):
    def ticket(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file = Path(folder.name) / 't.md'
        file.write_text(text)
        return file

    def test_bullets(self):
        file = self.ticket('# T\n- not this\n\n## Acceptance criteria\n\n- One\n  that wraps\n2. Two\n- [ ] Three\n'
                           '  - with a part\n\n## Next\n- not this\n')
        self.assertEqual(plan.ticket_criteria(file), ['One that wraps', 'Two', 'Three - with a part'])

    def test_none_or_too_many(self):
        for text in ('# T\n- x\n', '## Acceptance criteria\n' + '- x\n' * 21):
            with self.assertRaises(QaError):
                plan.ticket_criteria(self.ticket(text))


class GuardTest(unittest.TestCase):
    def test_a_good_plan(self):
        self.assertIsNone(plan.guard(GOOD))

    def test_weakened_plans(self):
        for change in ({'expect': [{'visible': {'label': 'Status'}}]},  # the quoted words are gone
                       {'expect': [{'visible': {'label': 'Saved'}}]},  # not the ticket's words
                       {'action': [{'tap': {'label': 'Reset'}}]},
                       {'action': [{'tap_at': [1, 2]}]},
                       {'expect': [{'visible': {'id': 'status'}}]},
                       {'expect': [{'running': True}]},
                       {'expect': []},
                       {'go': []},
                       {'screen': {'visible': {'label': 'Status: Active'}}}):
            self.assertIsNotNone(plan.guard(GOOD | change), change)

    def test_apostrophes_are_not_quotes(self):
        entry = GOOD | {'text': "Tapping Save shows the user's Status: Active on Account's screen."}
        self.assertIsNone(plan.guard(entry))

    def test_the_first_screen_only_when_asked_for(self):
        self.assertIsNotNone(plan.guard(GOOD | {'screen': plan.FIRST, 'expect': [plan.FIRST]}))

    def test_what_only_looking_can_settle_is_never_decided(self):
        for text in ("'Delivery is free' can be read in light and in dark mode.",
                     'The Reading screen shows the whole sentence, not cut off.', 'The chart shows a rising line.'):
            said = {'criteria': [{'id': 'c01', 'goal': 'there', 'picture': False, 'action': GOOD['action'],
                                  'screen': GOOD['screen'], 'expect': GOOD['expect'], 'start': GOOD['start']}]}
            entries, why = plan.make_plan(model.Budget(Decimal(5)), answers(said), [text], 'App')
            self.assertIsNone(why)
            self.assertTrue(entries[0]['picture'], text)
            self.assertNotIn('expect', entries[0])

    def test_first_screen(self):
        entry = GOOD | {'text': 'Tapping Finish returns to the home screen.', 'action': [{'tap': {'label': 'Finish'}}],
                        'screen': plan.FIRST, 'expect': [plan.FIRST]}
        self.assertIsNone(plan.guard(entry))
        elements = [{'type': 'Heading', 'label': 'Home', 'on_screen': True},
                    {'type': 'Button', 'label': 'Start', 'on_screen': True}]
        done = plan.first_screen(entry, elements)
        self.assertEqual(done['screen'], {'visible': {'label': 'Home', 'type': 'Heading'}})
        self.assertEqual(done['expect'], [{'visible': {'label': 'Start', 'type': 'Button'}}])
        self.assertIsNone(plan.first_screen(entry, elements[:1]))
        self.assertIsNone(plan.first_screen(entry, elements[1:]))


class CheckTest(unittest.TestCase):
    def test_what_can_be_checked_is_counted(self):
        entries = [GOOD, GOOD | {'id': 'c02', 'picture': True}, GOOD | {'id': 'c03'},
                   GOOD | {'id': 'c04', 'picture': True}]
        said = plan.checkable(entries, {'c03': 'no', 'c04': 'no'})
        self.assertEqual((said['criteria'], said['of'], said['picture'], said['ruled_out']), (1, 4, 1, 2))
        self.assertEqual(said['line'], 'QA can check 1 of 4 criteria; 1 only a look can settle, with no verdict; '
                                       '2 ruled out by the plan')
        self.assertEqual(plan.checkable([GOOD], {})['line'], 'QA can check 1 of 1 criterion')

    def test_it_can_only_veto(self):
        budget = model.Budget(Decimal(5))
        entries = [GOOD, GOOD | {'id': 'c02'}, GOOD | {'id': 'c03'}]
        said = {'criteria': [{'id': 'c01', 'ok': True}, {'id': 'c02', 'ok': False, 'reason': 'a part is missing'}]}
        vetoed = plan.check_plan(budget, answers(said), entries)
        self.assertEqual(sorted(vetoed), ['c02', 'c03'])
        self.assertIn('a part is missing', vetoed['c02'])
        vetoed = plan.check_plan(model.Budget(Decimal('0.5')), answers(said), entries)
        self.assertEqual(sorted(vetoed), ['c01', 'c02', 'c03'])
        self.assertIn('cap', vetoed['c01'])

    def test_a_planner_that_fails(self):
        entries, why = plan.make_plan(model.Budget(Decimal(5)), answers('nonsense'), [TEXT], 'App')
        self.assertIn('planner', why)
        self.assertFalse(plan.planned(entries[0]))


if __name__ == '__main__':
    unittest.main()
