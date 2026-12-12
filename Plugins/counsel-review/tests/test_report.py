import json
import time
import unittest
from pathlib import Path

from support import DataDirCase, commit, make_repo, write

from counsel_core import report


def a_finding(**over):
    f = {'id': 'F1', 'level': 'critical', 'title': 'Token check skipped', 'file': 'src/x.py',
         'start_line': 3, 'end_line': 4, 'blurb': 'A request with no header gets through.',
         'confidence': 'high', 'skills': ['security'], 'in_diff': True,
         'snippet': {'start': 1, 'lines': ['a', 'b', 'c', 'd', 'e'], 'flagged': [3, 4]}}
    f.update(over)
    return f


class ReportTest(DataDirCase):
    def make_run(self, found, plan=None, rejected=None, mode='self', pr=None):
        self.n = getattr(self, 'n', 0) + 1
        self.repo = make_repo(self.tmp / f'repo{self.n}')
        write(self.repo, 'src/x.py', 'a\nb\nc\nd\ne\n')
        commit(self.repo)
        run = self.tmp / f'run{self.n}'
        run.mkdir()
        change = {'mode': mode, 'repo_root': str(self.repo), 'review_root': str(self.repo), 'base': 'main',
                  'head': 'feature/auth', 'uncommitted': False, 'stats': {'files': 12, 'added': 40, 'removed': 3},
                  'files': [], 'pr': pr}
        counts = {lv: sum(1 for f in found if f['level'] == lv) for lv in ('critical', 'medium', 'low')}
        (run / 'change.json').write_text(json.dumps(change))
        (run / 'findings.json').write_text(json.dumps({'findings': found, 'rejected': rejected or [], 'counts': counts}))
        (run / 'state.json').write_text(json.dumps({'started_at': time.mktime((2026, 12, 11, 23, 10, 0, 0, 0, -1)),
                                                    'inputs': {'routine': 'default', 'mode': mode}}))
        if plan is not None:
            (run / 'plan.json').write_text(json.dumps(plan))
        return run

    def test_header_and_counts(self):
        md = report.render(self.make_run([a_finding()], plan={'run': [{'skill': 'security'}, {'skill': 'bugs'}], 'skipped': []}))
        lines = md.splitlines()
        self.assertEqual(lines[0], '# counsel-review · feature/auth → main')
        self.assertIn('12 files changed · 2 skills run · 2026-12-11 23:10', md)
        self.assertIn('| 🔴 Critical | 🟠 Medium | 🟡 Low |', md)
        self.assertIn('| 1 | 0 | 0 |', md)

    def test_finding_block(self):
        md = report.render(self.make_run([a_finding()]))
        self.assertIn('### 🔴 Critical · Token check skipped', md)
        self.assertIn('**src/x.py:3-4** · found by security · confidence: high', md)
        self.assertIn('```py\n1   a\n2   b\n3 ▶ c\n4 ▶ d\n5   e\n```', md)
        self.assertIn('A request with no header gets through.', md)

    def test_optional_sections(self):
        md = report.render(self.make_run([a_finding()]))
        self.assertNotIn('**Reviewer context:**', md)
        self.assertNotIn('**Suggested fix:**', md)
        md = report.render(self.make_run([a_finding(beyond_diff='Guards 14 routes.', fix='if not h: deny()', fix_lang='python')]))
        self.assertIn('**Reviewer context:** Guards 14 routes.', md)
        self.assertIn('**Suggested fix:**\n\n```python\nif not h: deny()\n```', md)

    def test_single_line_and_outside_diff_and_merged_skills(self):
        md = report.render(self.make_run([a_finding(start_line=3, end_line=3, in_diff=False, skills=['bugs', 'security'],
                                                    snippet={'start': 2, 'lines': ['b', 'c', 'd'], 'flagged': [3]})]))
        self.assertIn('**src/x.py:3** · found by bugs, security · confidence: high · outside the changed lines', md)

    def test_skills_not_run_footer(self):
        md = report.render(self.make_run([a_finding()], plan={'run': [{'skill': 'security'}],
                                                              'skipped': [{'skill': 'performance', 'why': 'no loops or queries touched'}]}))
        self.assertIn('## Skills not run', md)
        self.assertIn('- `performance`: no loops or queries touched', md)

    def test_no_findings_says_so(self):
        md = report.render(self.make_run([]))
        self.assertIn('No findings.', md)
        self.assertIn('| 0 | 0 | 0 |', md)

    def test_rejected_noted(self):
        md = report.render(self.make_run([a_finding()], rejected=[{'skill': 'bugs', 'title': 'x', 'reason': 'r'}]))
        self.assertIn('1 reported finding was dropped', md)

    def test_peer_header_names_pr(self):
        pr = {'number': 482, 'url': 'https://github.com/acme/app/pull/482', 'title': 'Refactor auth', 'author': 'sam'}
        md = report.render(self.make_run([], mode='peer', pr=pr))
        self.assertIn('[#482 Refactor auth](https://github.com/acme/app/pull/482) by @sam', md)

    def test_md_written_and_excluded_once(self):
        run = self.make_run([a_finding()])
        p1 = report.write_md(run)
        p2 = report.write_md(run)
        self.assertTrue(p1.exists())
        self.assertEqual(p1.parent, self.repo / '.counsel-review' / 'reports')
        self.assertTrue(p1.name.startswith('feature-auth-'))
        exclude = (self.repo / '.git' / 'info' / 'exclude').read_text()
        self.assertEqual(exclude.count('.counsel-review/'), 1)
        self.assertTrue(p2.exists())


if __name__ == '__main__':
    unittest.main()
