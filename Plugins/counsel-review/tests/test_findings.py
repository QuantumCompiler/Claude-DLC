import json
import unittest
from pathlib import Path

from support import DataDirCase

from counsel_core import findings

SOURCE = ''.join(f'line {i}\n' for i in range(1, 21))  # 20 lines


def finding(**over):
    f = {'level': 'critical', 'title': 'Token check skipped when header missing', 'file': 'src/auth.py',
         'start_line': 8, 'end_line': 9, 'blurb': 'A request with no header gets through.',
         'confidence': 'high'}
    f.update(over)
    return f


class CheckTest(DataDirCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'repo'
        (self.root / 'src').mkdir(parents=True)
        (self.root / 'src' / 'auth.py').write_text(SOURCE)
        (self.root / 'src' / 'other.py').write_text(SOURCE)
        self.run = self.tmp / 'run'
        (self.run / 'findings').mkdir(parents=True)
        change = {'review_root': str(self.root),
                  'files': [{'path': 'src/auth.py', 'old_path': None, 'status': 'modified', 'ranges': [[7, 10]]}]}
        (self.run / 'change.json').write_text(json.dumps(change))

    def put(self, skill, items):
        (self.run / 'findings' / f'{skill}.json').write_text(json.dumps({'skill': skill, 'findings': items}))

    def test_valid_finding_gets_snippet(self):
        self.put('security', [finding()])
        out = findings.check(self.run, 'low')
        [f] = out['findings']
        self.assertEqual(f['skills'], ['security'])
        self.assertEqual(f['snippet']['start'], 5)
        self.assertEqual(f['snippet']['lines'], [f'line {i}' for i in range(5, 13)])
        self.assertEqual(f['snippet']['flagged'], [8, 9])
        self.assertEqual(out['counts'], {'critical': 1, 'medium': 0, 'low': 0})
        self.assertTrue((self.run / 'findings.json').exists())

    def test_snippet_clipped_at_file_edges(self):
        self.put('bugs', [finding(start_line=1, end_line=1), finding(title='Last line', start_line=20, end_line=20)])
        out = findings.check(self.run, 'low')
        starts = sorted((f['snippet']['start'], len(f['snippet']['lines'])) for f in out['findings'])
        self.assertEqual(starts, [(1, 4), (17, 4)])

    def test_rejects_line_past_eof(self):
        self.put('bugs', [finding(start_line=19, end_line=25)])
        out = findings.check(self.run, 'low')
        self.assertEqual(out['findings'], [])
        [r] = out['rejected']
        self.assertEqual(r['skill'], 'bugs')
        self.assertIn('20 lines', r['reason'])

    def test_rejects_missing_file_and_escape(self):
        self.put('bugs', [finding(file='src/nope.py'), finding(file='../outside.py')])
        out = findings.check(self.run, 'low')
        self.assertEqual(len(out['rejected']), 2)
        self.assertIn('does not exist', out['rejected'][0]['reason'])
        self.assertIn('outside', out['rejected'][1]['reason'])

    def test_rejects_unknown_level(self):
        self.put('bugs', [finding(level='severe')])
        out = findings.check(self.run, 'low')
        self.assertIn('level', out['rejected'][0]['reason'])

    def test_rejects_missing_fields_and_bad_lines(self):
        bad = finding()
        del bad['blurb']
        self.put('bugs', [bad, finding(start_line=9, end_line=8), finding(start_line='8')])
        out = findings.check(self.run, 'low')
        self.assertEqual(len(out['rejected']), 3)
        self.assertIn('blurb', out['rejected'][0]['reason'])

    def test_malformed_file_isolated(self):
        (self.run / 'findings' / 'perf.json').write_text('not json {')
        self.put('security', [finding()])
        out = findings.check(self.run, 'low')
        self.assertEqual(len(out['findings']), 1)
        self.assertEqual(out['rejected'][0]['skill'], 'perf')
        self.assertIn('JSON', out['rejected'][0]['reason'])

    def test_in_diff(self):
        self.put('bugs', [finding(), finding(title='Elsewhere', file='src/other.py', start_line=2, end_line=2),
                          finding(title='Same file outside range', start_line=15, end_line=16)])
        by_title = {f['title']: f for f in findings.check(self.run, 'low')['findings']}
        self.assertTrue(by_title['Token check skipped when header missing']['in_diff'])
        self.assertFalse(by_title['Elsewhere']['in_diff'])
        self.assertFalse(by_title['Same file outside range']['in_diff'])

    def test_min_level_drops_low(self):
        self.put('bugs', [finding(level='low', title='Minor thing', start_line=2, end_line=2),
                          finding(level='medium', title='Medium thing', start_line=4, end_line=4)])
        out = findings.check(self.run, 'medium')
        self.assertEqual([f['level'] for f in out['findings']], ['medium'])
        self.assertEqual(out['counts'], {'critical': 0, 'medium': 1, 'low': 0})

    def test_dedupe_merges(self):
        self.put('security', [finding(level='medium', title='Token check skipped for missing header')])
        self.put('bugs', [finding(level='critical', title='Missing header skips token check', start_line=9, end_line=10)])
        out = findings.check(self.run, 'low')
        [f] = out['findings']
        self.assertEqual(f['level'], 'critical')
        self.assertEqual(sorted(f['skills']), ['bugs', 'security'])

    def test_same_lines_and_level_merge_despite_different_wording(self):
        # From the trial run: bugs and security described one bypass in their own words.
        self.put('bugs', [finding(level='critical', title='Prefix check lets non-admins and expired sessions through require_admin',
                                  start_line=8, end_line=9)])
        self.put('security', [finding(level='critical', title='Any token starting with "admin-" passes the admin check, no session needed',
                                      start_line=8, end_line=9)])
        [f] = findings.check(self.run, 'low')['findings']
        self.assertEqual(sorted(f['skills']), ['bugs', 'security'])

    def test_same_lines_same_level_unrelated_titles_kept(self):
        self.put('bugs', [finding(title='Off-by-one in page count', start_line=8, end_line=9)])
        self.put('performance', [finding(title='Regex compiled on every request', start_line=8, end_line=9)])
        self.assertEqual(len(findings.check(self.run, 'low')['findings']), 2)

    def test_distinct_problems_on_same_lines_kept(self):
        self.put('security', [finding(title='Token check skipped when header missing')])
        self.put('performance', [finding(level='low', title='Regex compiled on every request')])
        self.assertEqual(len(findings.check(self.run, 'low')['findings']), 2)

    def test_sorted_by_level_then_file_then_line(self):
        self.put('bugs', [finding(level='low', title='A low one', start_line=1, end_line=1),
                          finding(level='critical', title='Other file', file='src/other.py', start_line=3, end_line=3),
                          finding(level='critical', title='Auth', start_line=8, end_line=8)])
        out = findings.check(self.run, 'low')
        self.assertEqual([f['title'] for f in out['findings']], ['Auth', 'Other file', 'A low one'])
        self.assertEqual([f['id'] for f in out['findings']], ['F1', 'F2', 'F3'])

    def test_findings_of_a_level_follow_the_routines_skill_order(self):
        (self.run / 'state.json').write_text(json.dumps({'inputs': {'order': ['security', 'bugs']}}))
        self.put('bugs', [finding(title='Bugs critical', start_line=1, end_line=1), finding(level='low', title='Bugs low')])
        self.put('security', [finding(title='Security critical', file='src/other.py', start_line=3, end_line=3)])
        self.put('stray', [finding(title='Not in the order', start_line=2, end_line=2)])
        out = findings.check(self.run, 'low')
        self.assertEqual([f['title'] for f in out['findings']], ['Security critical', 'Bugs critical', 'Not in the order', 'Bugs low'])


if __name__ == '__main__':
    unittest.main()
