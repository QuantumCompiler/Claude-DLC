import json
import unittest

from support import DataDirCase

from counsel_core import change, comments, findings, report, runs

DIFF = """diff --git a/src/total.ts b/src/total.ts
index 1..2 100644
--- a/src/total.ts
+++ b/src/total.ts
@@ -10,5 +10,6 @@ export function total(lines) {
   const a = 1
-  return lines.map(round)
+  return lines
+    .map(round)
   // done
 }
 
diff --git a/old.txt b/old.txt
deleted file mode 100644
--- a/old.txt
+++ /dev/null
@@ -1 +0,0 @@
-bye
"""
PR = {'number': 482, 'url': 'https://github.com/acme/app/pull/482', 'title': 'Fix totals', 'body': '',
      'author': {'login': 'sam'}, 'headRefOid': 'abc123', 'baseRefName': 'main', 'headRefName': 'fix', 'comments': []}


def runner(calls):
    def run(args, cwd=None, stdin=None):
        calls.append(args)
        if args[:3] == ['gh', 'pr', 'view']:
            return json.dumps(PR)
        if args[:3] == ['gh', 'pr', 'diff']:
            return DIFF
        if args[:2] == ['gh', 'api'] and '--method' not in args:
            return '[]'
        return '{"html_url": "u"}'
    return run


class DiffOnlyTest(DataDirCase):
    def test_reads_the_lines_a_diff_shows(self):
        shown = change.diff_lines(DIFF)
        self.assertEqual(list(shown), ['src/total.ts'])
        self.assertEqual(shown['src/total.ts']['changed'], [11, 12])
        self.assertEqual(shown['src/total.ts']['lines'][12], '    .map(round)')
        self.assertEqual(sorted(shown['src/total.ts']['lines']), [10, 11, 12, 13, 14, 15])

    def start(self, calls):
        orig = change.forge.run_cli
        change.forge.run_cli = runner(calls)
        try:
            return runs.start(str(self.tmp), mode='peer', target='https://github.com/acme/app/pull/482',
                              routine='default', output='pr', base=None, diff_only=True)
        finally:
            change.forge.run_cli = orig

    def test_nothing_is_cloned_and_only_the_diff_is_fetched(self):
        calls = []
        out = self.start(calls)
        self.assertTrue(out['change']['diff_only'])
        self.assertIsNone(out['change']['review_root'])
        self.assertTrue(out['change']['diff_file'].endswith('pr.diff'))
        self.assertIn(['gh', 'pr', 'diff', '482', '-R', 'acme/app'], calls)
        self.assertFalse(any('clone' in a for a in calls))
        st = runs.load_state(out['run_id'])
        self.assertEqual((st['repo_root'], st['inputs']['diff_only']), ('github.com/acme/app', True))
        ch = json.loads((runs.runs_dir() / out['run_id'] / 'change.json').read_text())
        self.assertEqual([(f['path'], f['ranges']) for f in ch['files']], [('src/total.ts', [[11, 12]]), ('old.txt', [])])

    def test_findings_must_point_at_shown_lines_and_post_names_the_repository(self):
        calls = []
        out = self.start(calls)
        d = runs.runs_dir() / out['run_id']
        base = {'level': 'medium', 'blurb': 'b', 'confidence': 'high'}
        (d / 'findings' / 'bugs.json').write_text(json.dumps({'findings': [
            base | {'title': 'Rounds each line', 'file': 'src/total.ts', 'start_line': 11, 'end_line': 12},
            base | {'title': 'Unseen line', 'file': 'src/total.ts', 'start_line': 40, 'end_line': 40},
            base | {'title': 'Not in the diff', 'file': 'src/other.ts', 'start_line': 1, 'end_line': 1}]}))
        got = findings.check(d, 'low')
        self.assertEqual([f['title'] for f in got['findings']], ['Rounds each line'])
        self.assertEqual(len(got['rejected']), 2)
        sn = got['findings'][0]['snippet']
        self.assertEqual((sn['start'], sn['flagged'], sn['lines'][2]), (10, [11, 12], '    .map(round)'))
        comments.build(d, runner=runner(calls))
        calls.clear()
        comments.post(d, yes=True, runner=runner(calls))
        self.assertEqual(calls[0][:5], ['gh', 'api', '--method', 'POST', 'repos/acme/app/pulls/482/reviews'])
        path = report.write_md(d)
        self.assertEqual(path.parent, d / 'reports')

    def test_a_number_alone_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'link'):
            runs.start(str(self.tmp), mode='peer', target='482', routine='default', output='session', base=None, diff_only=True)
        with self.assertRaisesRegex(ValueError, 'peer'):
            runs.start(str(self.tmp), mode='self', target=None, routine='default', output='session', base=None, diff_only=True)


if __name__ == '__main__':
    unittest.main()
