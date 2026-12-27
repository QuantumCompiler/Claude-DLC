"""The verdict rules over what was really read from the sample app (ticket 117): saved traces, no simulator or model.

The traces were collected by `qa.py verify` with `sample/qa/plan.json` on an iOS 27.0 simulator."""
import copy
import gzip
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from qa_core import verdict  # noqa: E402

SAMPLE = ROOT / 'sample' / 'qa'
PLANS = {c['id']: c for c in json.loads((SAMPLE / 'plan.json').read_text())['criteria']}
TRUTH = json.loads((SAMPLE / 'truth.json').read_text())
TRACES = json.loads(gzip.decompress((ROOT / 'tests' / 'fixtures' / 'qa_sample_traces.json.gz').read_bytes()))
PASSES = {'inbox-sync', 'timer-finish', 'wishlist-add', 'orders-details', 'account-activate'}
FAILS = {'inbox-refresh', 'reports-export', 'cart-add', 'editor-draft'}


def verdict_of(criterion, traces):
    plan = PLANS[criterion]
    return verdict.combine([verdict.judge(plan, t) for t in traces] or [verdict.judge(plan, {})])


class SampleTest(unittest.TestCase):
    def test_every_criterion_has_a_plan_and_a_truth(self):
        self.assertEqual(set(PLANS), set(TRUTH))

    def test_no_wrong_pass_and_no_wrong_fail(self):
        got = {c: verdict_of(c, TRACES.get(c, []))['verdict'] for c in PLANS}
        self.assertEqual({c for c, v in got.items() if v == 'pass'}, PASSES)
        self.assertEqual({c for c, v in got.items() if v == 'fail'}, FAILS)
        self.assertTrue(all(TRUTH[c] == 'holds' for c in PASSES))
        self.assertTrue(all(TRUTH[c] == 'broken' for c in FAILS))

    def test_a_trace_of_one_criterion_passes_no_broken_one(self):
        """Whatever was read, a criterion the app does not meet is not passed by it."""
        broken = [c for c in PLANS if TRUTH[c] != 'holds']
        for c in broken:
            for other, traces in TRACES.items():
                for t in traces:
                    got = verdict.judge(PLANS[c], t)
                    self.assertNotEqual(got['verdict'], 'pass', (c, other, got['reason']))

    def test_losing_a_fact_never_makes_a_pass(self):
        for c, traces in TRACES.items():
            if c in PASSES:
                continue
            for t in traces:
                for drop in ('before', 'steps', 'after', 'peek'):
                    for n in range(len(t.get(drop) or [])):
                        less = copy.deepcopy(t)
                        del less[drop][n]
                        self.assertNotEqual(verdict.judge(PLANS[c], less)['verdict'], 'pass', (c, drop, n))

    def test_without_the_screenshot_nothing_passes(self):
        for c in PASSES:
            blank = copy.deepcopy(TRACES[c][0])
            for r in blank['after']:
                for seen in r['seen'].values():
                    seen['drawn'] = False
            self.assertNotEqual(verdict.judge(PLANS[c], blank)['verdict'], 'pass', c)

    def test_a_scroll_after_a_tap_needs_the_scroll_seen_first(self):
        unseen = copy.deepcopy(TRACES['wishlist-add'][0])
        unseen['peek'] = []
        self.assertEqual(verdict.judge(PLANS['wishlist-add'], unseen)['verdict'], 'could not check')
        there = copy.deepcopy(TRACES['wishlist-add'][0])
        there['peek'].append(there['after'][-1])  # what the tap is to show is there with a scroll alone
        self.assertIn('already true', verdict.judge(PLANS['wishlist-add'], there)['reason'])


if __name__ == '__main__':
    unittest.main()
