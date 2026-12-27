"""The verdict rules, from trees and traces built by hand: above all each way a careless checker would wrongly pass."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from qa_core import verdict  # noqa: E402


def element(kind, label, y, value=None, on_screen=True, ident=None, x=20, width=100, height=30):
    return {'type': kind, 'label': label, 'value': value, 'id': ident, 'enabled': True, 'on_screen': on_screen,
            'frame': {'x': x, 'y': y, 'width': width, 'height': height}}


HEAD = element('Heading', 'Cart', 100)
BUTTON = element('Button', 'Add', 150)
OLD = element('StaticText', 'Total: 0', 200)
NEW = element('StaticText', 'Total: 1', 200)


def read(*elements, t=0, running=True, unexplained=False):
    return {'t': t, 'running': running, 'elements': list(elements), 'unexplained': unexplained,
            'seen': {str(i): {'hit': True, 'drawn': True} for i in range(len(elements))}}


def plan(**changes):
    return {'id': 'cart', 'text': 'Adding shows Total: 1.', 'go': [], 'start': [{'visible': {'label': 'Cart'}}],
            'action': [{'tap': {'label': 'Add'}}], 'screen': {'visible': {'label': 'Cart', 'type': 'Heading'}},
            'expect': [{'visible': {'label': 'Total: 1'}}]} | changes


def trace(after=None, before=None, steps=None, **changes):
    start = (HEAD, BUTTON, OLD)
    return {'problem': None, 'crashed': False, 'wait_seconds': 5,
            'before': before if before is not None else [read(*start), read(*start)],
            'steps': steps if steps is not None else [
                {'step': {'tap': {'label': 'Add'}}, 'phase': 'action', 'read': read(*start), 'done': True,
                 'problem': None}],
            'after': after if after is not None else [read(HEAD, BUTTON, NEW, t=t) for t in (1, 2, 3, 4)]} | changes


def after(*elements, times=(1, 2, 3, 4, 5, 6), **more):
    return [read(*elements, t=t, **more) for t in times]


class VerdictTest(unittest.TestCase):
    def assert_verdict(self, wanted, a_plan, a_trace):
        got = verdict.judge(a_plan, a_trace)
        self.assertEqual(got['verdict'], wanted, got['reason'])
        return got

    def not_passed(self, a_trace, a_plan=None):
        got = verdict.judge(a_plan or plan(), a_trace)
        self.assertNotEqual(got['verdict'], 'pass', got['reason'])

    def test_a_pass_prints_what_passed_it(self):
        got = self.assert_verdict('pass', plan(), trace())
        self.assertIn('Total: 1', got['evidence'][1])
        self.assertIn('StaticText', got['evidence'][1])

    def test_plans_that_can_never_pass(self):
        seen = {'visible': {'label': 'Total: 1'}}
        for changes in ({'expect': []}, {'expect': [{'running': True}]}, {'screen': None}, {'screen': seen},
                        {'screen': {'gone': {'label': 'x'}}}, {'start': []}, {'surprise': 1},
                        {'action': [{'poke': 1}]}, {'expect': [{'seen': 1}]}, {'expect': [{'visible': {'type': 'B'}}]},
                        {'action': [{'tap_at': [1, 2]}]}, {'go': [{'tap_at': [1, 2]}]},
                        {'action': 'launch', 'go': [{'tap': {'label': 'Add'}}]},
                        {'action': 'launch', 'expect': [{'gone': {'label': 'Total: 0'}}]},
                        {'action': [{'swipe': 'up'}], 'expect': [{'gone': {'label': 'Total: 0'}}]},
                        {'action': [{'type': {'into': {'label': 'Name'}, 'text': 'Bo'}}],
                         'expect': [{'value': {'label': 'Name'}, 'equals': 'Bo'}]}):
            with self.subTest(changes=changes):
                self.assertTrue(verdict.problems(plan(**changes)))
                self.assert_verdict('could not check', plan(**changes), trace())
        self.assertEqual(verdict.problems(plan()), [])
        self.assertEqual(verdict.problems(plan(action='launch', start=[])), [])

    def test_the_sample_plan(self):
        criteria = json.loads((ROOT / 'sample' / 'qa' / 'plan.json').read_text())['criteria']
        wrong = {c['id'] for c in criteria if verdict.problems(c)}
        self.assertEqual(wrong, {'legal-help'})  # it expects something gone after a swipe

    def test_match(self):
        sel = {'label': 'Add'}
        inner = element('StaticText', 'Add', 155, x=30, width=40, height=20)
        self.assertEqual(verdict.match(read(HEAD), sel), ('absent', None))
        self.assertEqual(verdict.match(read(element('Button', 'Add', 0, on_screen=False)), sel)[0], 'offscreen')
        self.assertEqual(verdict.match(read(BUTTON, inner), sel), ('yes', 0))
        self.assertEqual(verdict.match(read(BUTTON, BUTTON), sel)[0], 'ambiguous')
        self.assertEqual(verdict.match(read(BUTTON, element('StaticText', 'Add', 400)), sel)[0], 'ambiguous')
        for seen in ({}, {'0': {'hit': True, 'drawn': False}}, {'0': {'hit': False, 'drawn': True}}):
            self.assertEqual(verdict.match(read(BUTTON) | {'seen': seen}, sel)[0], 'covered')

    def test_right_text_on_the_wrong_screen(self):
        other = element('Heading', 'History', 100)
        self.assert_verdict('could not check', plan(), trace(after(other, NEW)))

    def test_already_true_before_the_action(self):
        for extra in (NEW, element('StaticText', 'Total: 1', 0, on_screen=False)):
            start = (HEAD, BUTTON, extra)
            self.assert_verdict('could not check', plan(), trace(before=[read(*start), read(*start)]))
        value = plan(expect=[{'value': {'id': 'total'}, 'equals': '1'}])
        field = element('StaticText', 'Total', 200, value='1', ident='total')
        start = (HEAD, BUTTON, field)
        self.assert_verdict('could not check', value,
                            trace(after(*start), before=[read(*start), read(*start)]))

    def test_covered_blank_or_off_screen(self):
        for spoil in ({'hit': False, 'drawn': True}, {'hit': True, 'drawn': False}):
            reads = after(HEAD, BUTTON, NEW)
            for r in reads:
                r['seen']['2'] = spoil
            self.assert_verdict('could not check', plan(), trace(reads))
        off = element('StaticText', 'Total: 1', 200, on_screen=False)
        self.assert_verdict('could not check', plan(), trace(after(HEAD, BUTTON, off)))

    def test_shows_and_goes_away(self):
        reads = after(HEAD, BUTTON, NEW, times=(1, 2)) + after(HEAD, BUTTON, OLD, times=(3, 4, 5, 6))
        got = self.assert_verdict('could not check', plan(), trace(reads))
        self.assertIn('went away', got['reason'])

    def test_true_in_a_single_read_or_too_briefly(self):
        self.not_passed(trace(after(HEAD, BUTTON, NEW, times=(9,))))
        self.not_passed(trace(after(HEAD, BUTTON, NEW, times=(1, 2, 3.9))))
        self.not_passed(trace(after(HEAD, BUTTON, OLD, times=(1, 2)) + after(HEAD, BUTTON, NEW, times=(9,))))

    def test_a_typed_text_read_back(self):
        field = element('TextField', 'Name', 150, ident='name')
        typed = {'type': {'into': {'id': 'name'}, 'text': 'Bo'}}
        a_plan = plan(action=[typed], expect=[{'value': {'label': 'Name'}, 'equals': 'Bo'}])
        start = (HEAD, field)
        steps = [{'step': typed, 'phase': 'action', 'read': read(*start), 'done': True, 'problem': None}]
        filled = element('TextField', 'Name', 150, value='Bo', ident='name')
        self.assert_verdict('could not check', a_plan,
                            trace(after(HEAD, filled), before=[read(*start), read(*start)], steps=steps))

    def test_gone(self):
        a_plan = plan(expect=[{'gone': {'label': 'Total: 0'}}])
        self.assert_verdict('pass', a_plan, trace(after(HEAD, BUTTON)))
        covered = after(HEAD, BUTTON, OLD)
        for r in covered:
            r['seen']['2'] = {'hit': False, 'drawn': True}
        self.assert_verdict('could not check', a_plan, trace(covered))
        never = (HEAD, BUTTON)
        self.assert_verdict('could not check', a_plan,
                            trace(after(HEAD, BUTTON), before=[read(*never), read(*never)],
                                  steps=[{'step': {'tap': {'label': 'Add'}}, 'phase': 'action', 'read': read(*never),
                                          'done': True, 'problem': None}]))

    def test_fail(self):
        self.assert_verdict('fail', plan(), trace(after(HEAD, BUTTON, OLD)))
        self.assert_verdict('fail', plan(), trace(crashed=True, after=[]))
        # not yet waited out, or perhaps drawn where the tree cannot see it
        self.assert_verdict('could not check', plan(), trace(after(HEAD, BUTTON, OLD, times=(1, 2))))
        self.assert_verdict('could not check', plan(), trace(after(HEAD, BUTTON, OLD, unexplained=True)))

    def test_a_crash_before_the_action_is_not_a_fail(self):
        self.assert_verdict('could not check', plan(), trace(crashed=True, after=[], steps=[], before=[]))

    def test_launch(self):
        a_plan = plan(action='launch', start=[])
        self.assert_verdict('pass', a_plan, trace(before=[], steps=[]))
        self.assert_verdict('fail', a_plan, trace(before=[], steps=[], after=[], crashed=True))

    def test_a_picture_is_never_judged(self):
        a_plan = {'id': 'chart', 'text': 'It rises.', 'picture': True, 'go': [], 'start': []}
        self.assert_verdict('could not check', a_plan, trace())

    def test_one_needed_fact_at_a_time(self):
        good = trace()
        self.assert_verdict('pass', plan(), good)
        spoiled = []
        for part in ('before', 'after'):
            for i in range(len(good[part])):
                for index in ('0', '2') if part == 'after' else ('0',):
                    for fact in ('hit', 'drawn'):
                        bad = copy.deepcopy(good)
                        bad[part][i]['seen'][index][fact] = False
                        spoiled.append((part, i, index, fact, bad))
        for fact in ('hit', 'drawn'):
            bad = copy.deepcopy(good)
            bad['steps'][0]['read']['seen']['1'][fact] = False
            spoiled.append(('steps', 0, '1', fact, bad))
        for i in range(2):
            bad = copy.deepcopy(good)
            del bad['before'][i]
            spoiled.append(('before', i, 'dropped', '', bad))
        for i in (0, 3):
            bad = copy.deepcopy(good)
            del bad['after'][i]
            spoiled.append(('after', i, 'dropped', '', bad))
        for changes in ({'steps': []}, {'problem': 'axe'}):
            spoiled.append(('trace', 0, changes, '', copy.deepcopy(good) | changes))
        bad = copy.deepcopy(good)
        bad['steps'][0]['done'] = False
        spoiled.append(('steps', 0, 'done', '', bad))
        for *what, bad in spoiled:
            with self.subTest(what=what):
                self.not_passed(bad)

    def test_combine(self):
        passed, failed, unsure = ({'verdict': v, 'reason': v, 'evidence': []}
                                  for v in ('pass', 'fail', 'could not check'))
        for results, wanted, again in (([passed], 'pass', False), ([unsure], 'could not check', False),
                                       ([failed], 'could not check', True), ([failed, failed], 'fail', False),
                                       ([failed, passed], 'could not check', False),
                                       ([failed, unsure], 'could not check', False)):
            got = verdict.combine(results)
            self.assertEqual((got['verdict'], got['again']), (wanted, again))


if __name__ == '__main__':
    unittest.main()
