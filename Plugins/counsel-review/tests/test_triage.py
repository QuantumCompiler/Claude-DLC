import json

from support import DataDirCase
import test_comments
from test_comments import Runner, f

from counsel_core import comments, findings, report, triage


class TriageTest(DataDirCase):
    run_dir = test_comments.CommentsTest.run_dir  # the same made-up review, without re-running its tests

    def review(self):
        return self.run_dir([f(), f(id='F2', level='medium', title='Retry never backs off', start_line=7, end_line=7,
                                    evidence='Traced the loop; no sleep.')])

    def test_saves_your_call_and_note_per_finding(self):
        d = self.review()
        triage.save(d, 'F1', verdict='valid')
        triage.save(d, 'F1', note='Fix before Friday.')
        t = triage.load(d)['findings']['F1']
        self.assertEqual((t['verdict'], t['note'], t['added']), ('valid', 'Fix before Friday.', False))
        self.assertEqual(triage.summary(d), {'total': 2, 'judged': 1, 'added': 0, 'decision': 'comment', 'has_comment': False})
        triage.save(d, 'F1', verdict=None)
        self.assertIsNone(triage.load(d)['findings']['F1']['verdict'])

    def test_refuses_what_makes_no_sense(self):
        d = self.review()
        for kw, msg in [({'verdict': 'maybe'}, 'verdict'), ({'note': 3}, 'text'), ({'added': 'yes'}, 'true or false'),
                        ({'note': 'x' * (triage.NOTE_MAX + 1)}, 'most')]:
            with self.assertRaisesRegex(ValueError, msg):
                triage.save(d, 'F1', **kw)
        with self.assertRaisesRegex(ValueError, 'no finding'):
            triage.save(d, 'F9', verdict='valid')
        with self.assertRaisesRegex(ValueError, 'not valid'):
            triage.save(d, 'F1', verdict='invalid', added=True)
        self.assertEqual(triage.load(d)['findings'], {})

    def test_only_added_findings_reach_the_author_with_your_note(self):
        d = self.review()
        with self.assertRaisesRegex(ValueError, 'nothing to send'):
            comments.build(d, runner=Runner(), picked=True)
        triage.save(d, 'F2', verdict='valid', note='Seen this in prod.', added=True)
        p = comments.build(d, runner=Runner(), picked=True)
        self.assertEqual([c['id'] for c in p['inline']], ['F2'])
        self.assertIn('Seen this in prod.', p['inline'][0]['body'])
        self.assertNotIn('Traced the loop', p['inline'][0]['body'])
        self.assertIn('| 0 | 1 | 0 |', p['summary'])
        full = comments.build(d, runner=Runner())
        self.assertEqual(len(full['inline']), 2)

    def test_your_decision_goes_with_the_review(self):
        d = self.review()
        with self.assertRaisesRegex(ValueError, 'decision'):
            triage.save_review(d, decision='merge')
        triage.save_review(d, decision='approve', comment='Looks good to me.')
        p = comments.build(d, runner=Runner(), picked=True)  # an approval alone is something to send
        self.assertEqual((p['decision'], p['inline'], p['summary']), ('approve', [], 'Looks good to me.'))
        run = Runner([(['gh', 'api'], '{"html_url": "u"}')])
        self.assertEqual(comments.post(d, yes=True, runner=run)['decision'], 'approve')
        self.assertEqual(run.calls[0]['stdin']['event'], 'APPROVE')
        triage.save_review(d, decision='request_changes')
        triage.save(d, 'F1', added=True)
        p = comments.build(d, runner=Runner(), picked=True)
        self.assertTrue(p['summary'].startswith('**Changes requested.**\n\nLooks good to me.'))
        run = Runner([(['gh', 'api'], '{}')])
        comments.post(d, yes=True, runner=run)
        self.assertEqual(run.calls[0]['stdin']['event'], 'REQUEST_CHANGES')

    def test_gitlab_approves_after_the_comments(self):
        d = self.run_dir([f()], kind='gitlab')
        triage.save(d, 'F1', added=True)
        triage.save_review(d, decision='approve')
        comments.build(d, runner=Runner(), picked=True)
        run = Runner()
        comments.post(d, yes=True, runner=run)
        self.assertEqual([c['args'][4].rsplit('/', 1)[1] for c in run.calls], ['discussions', 'notes', 'approve'])
        comments.post(d, yes=True, runner=run)  # a retry approves only once
        self.assertEqual(len(run.calls), 3)

    def test_the_picked_report_has_your_notes_not_the_evidence(self):
        d = self.review()
        triage.save(d, 'F2', note='Seen this in prod.', added=True)
        md = report.render(d, picked=True)
        self.assertIn("**Reviewer's note:** Seen this in prod.", md)
        self.assertNotIn('Token check skipped', md)
        self.assertNotIn('Traced the loop', md)
        self.assertIn("**Why it's real:** Traced the loop", report.render(d))


class EvidenceTest(DataDirCase):
    def test_the_checker_keeps_evidence(self):
        root = self.tmp / 'repo'
        root.mkdir()
        (root / 'a.py').write_text('one\ntwo\n')
        run = self.tmp / 'run'
        (run / 'findings').mkdir(parents=True)
        (run / 'change.json').write_text(json.dumps({'review_root': str(root), 'files': [{'path': 'a.py', 'ranges': [[1, 2]]}]}))
        (run / 'findings' / 'bugs.json').write_text(json.dumps({'findings': [
            {'level': 'medium', 'title': 'Two', 'file': 'a.py', 'start_line': 2, 'end_line': 2, 'blurb': 'b',
             'confidence': 'high', 'evidence': 'I read the caller.'}]}))
        out = findings.check(run, 'low')
        self.assertEqual(out['findings'][0]['evidence'], 'I read the caller.')
