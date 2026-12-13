import json

from support import DataDirCase
import test_comments
from test_comments import Runner, f

from counsel_core import comments, findings, generated, history, report, triage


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
        self.assertEqual(triage.summary(d), {'total': 2, 'judged': 1, 'added': 0, 'auto': 0, 'decision': 'comment', 'has_comment': False})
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
        triage.save(d, 'F2', verdict='valid', note='Seen this in prod.', added=True, write='typed')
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
        triage.save(d, 'F1', added=True, write='typed')
        p = comments.build(d, runner=Runner(), picked=True)
        self.assertTrue(p['summary'].startswith('**Changes requested.**\n\nLooks good to me.'))
        run = Runner([(['gh', 'api'], '{}')])
        comments.post(d, yes=True, runner=run)
        self.assertEqual(run.calls[0]['stdin']['event'], 'REQUEST_CHANGES')

    def test_you_choose_the_spot_and_whether_the_fix_goes(self):
        d = self.run_dir([f(fix='deny()', locations=[
            {'file': 'src/x.py', 'start_line': 3, 'end_line': 4, 'why': '', 'in_diff': True, 'snippet': {'start': 1, 'lines': ['a'], 'flagged': [3]}},
            {'file': 'src/x.py', 'start_line': 7, 'end_line': 7, 'why': 'the caller', 'in_diff': True, 'snippet': {'start': 6, 'lines': ['b'], 'flagged': [7]}}])])
        triage.save(d, 'F1', added=True, write='typed')
        g = triage.picked(d)['findings'][0]
        self.assertEqual((g['file'], g['start_line']), ('src/x.py', 3))  # the top spot by default
        self.assertNotIn('fix', g)  # the fix goes only if you include it
        with self.assertRaisesRegex(ValueError, 'anchor'):
            triage.save(d, 'F1', anchor=2)
        triage.save(d, 'F1', anchor=1, include_fix=True)
        g = triage.picked(d)['findings'][0]
        self.assertEqual((g['file'], g['start_line'], g['fix']), ('src/x.py', 7, 'deny()'))
        body = comments.build(d, runner=Runner(), picked=True)['inline'][0]
        self.assertEqual((body['path'], body['line']), ('src/x.py', 7))
        self.assertIn('deny()', body['body'])
        d2 = self.run_dir([f()])
        with self.assertRaisesRegex(ValueError, 'no suggested fix'):
            triage.save(d2, 'F1', include_fix=True)

    def test_the_preview_is_what_send_would_post(self):
        d = self.review()
        self.assertTrue(comments.preview(d)['empty'])
        triage.save(d, 'F1', added=True, note='Seen this in prod.', write='typed')
        p = comments.preview(d)
        self.assertFalse(p['empty'])
        self.assertEqual([c['id'] for c in p['inline']], ['F1'])
        self.assertIn('Seen this in prod.', p['inline'][0]['body'])
        self.assertIn('snippet', p['inline'][0])
        built = comments.build(d, runner=Runner(), picked=True)
        self.assertEqual((p['summary'], [c['body'] for c in p['inline']]), (built['summary'], [c['body'] for c in built['inline']]))
        triage.save(d, 'F1', added=False)
        triage.save_review(d, decision='approve')
        self.assertFalse(comments.preview(d)['empty'])  # an approval alone is something to send

    def test_generated_comments_wait_for_claude(self):
        d = self.run_dir([f(fix='deny()', locations=[
            {'file': 'src/x.py', 'start_line': 3, 'end_line': 4, 'why': '', 'in_diff': True, 'snippet': {'start': 1, 'lines': ['a'], 'flagged': [3]}},
            {'file': 'src/x.py', 'start_line': 7, 'end_line': 7, 'why': 'caller', 'in_diff': True, 'snippet': {'start': 6, 'lines': ['b'], 'flagged': [7]}}])])
        triage.save(d, 'F1', added=True, note='Mention the outage.', length='concise', human=90)
        self.assertIn('Claude writes this comment', comments.preview(d)['inline'][0]['body'])
        with self.assertRaisesRegex(ValueError, 'write the comments first: F1'):
            comments.build(d, runner=Runner(), picked=True)
        with self.assertRaisesRegex(ValueError, 'human'):
            triage.save(d, 'F1', human=101)
        triage.written(d, 'F1', 'This bit us in the March outage; please guard it.')
        body = comments.build(d, runner=Runner(), picked=True)['inline'][0]['body']
        self.assertIn('This bit us in the March outage', body)
        self.assertNotIn('Mention the outage.', body)  # the note was context, not the comment
        triage.save(d, 'F1', length='verbose')  # a changed setting drops Claude's text
        self.assertTrue(triage.picked(d)['findings'][0]['pending'])
        # You decide off: Claude picks the spot and the fix, and writes it.
        triage.save(d, 'F1', custom=False)
        triage.written(d, 'F1', 'Guard the caller.', anchor=1, include_fix=True)
        g = triage.picked(d)['findings'][0]
        self.assertEqual((g['start_line'], g['fix'], g['text']), (7, 'deny()', 'Guard the caller.'))

    def test_generated_comments_carry_the_signature(self):
        from counsel_core import settings
        d = self.run_dir([f()])
        triage.save(d, 'F1', added=True)
        triage.written(d, 'F1', 'Please guard this.')
        body = comments.preview(d)['inline'][0]['body']
        self.assertIn('Please guard this.\n\n🤖 Generated by Claude\n\n<sub>', body)
        settings.save({'signature': '🤖 Generated By Taylor-Bot'}, [])
        self.assertIn('🤖 Generated By Taylor-Bot', comments.preview(d)['inline'][0]['body'])
        triage.save(d, 'F1', signature='— sent by Taylor’s bot')
        self.assertIn('— sent by Taylor’s bot', comments.preview(d)['inline'][0]['body'])
        triage.save(d, 'F1', sign=False)
        self.assertNotIn('Taylor', comments.preview(d)['inline'][0]['body'])
        self.assertFalse(triage.picked(d)['findings'][0]['pending'])  # the signature doesn't make Claude rewrite it
        triage.save(d, 'F1', sign=True, write='typed', note='My own words.')
        self.assertNotIn('Taylor', comments.preview(d)['inline'][0]['body'])  # typed comments are never signed

    def test_auto_leaves_the_call_to_claude_and_the_report_waits_for_it(self):
        d = self.review()
        triage.save(d, 'F1', added=True, verdict='valid')
        triage.save(d, 'F1', auto=True)
        t = triage.load(d)['findings']['F1']
        self.assertEqual((t['added'], t['verdict'], t['custom']), (False, None, False))
        self.assertEqual(triage.undecided(d), ['F1'])
        with self.assertRaises(generated.NeedsClaude) as e:
            generated.generate(d)
        self.assertEqual(e.exception.decide, ['F1'])
        triage.decided(d, 'F1', True, 'The handler really runs before the token check.')
        self.assertEqual(triage.undecided(d), [])
        [g] = triage.picked(d)['findings']
        self.assertTrue(g['pending'] and g['brief']['decides'])  # Claude writes the comment too
        triage.written(d, 'F1', 'Check the token first.')
        self.assertEqual(generated.generate(d)['n'], 1)
        with self.assertRaisesRegex(ValueError, 'not left to Claude'):
            triage.decided(d, 'F2', True)
        triage.save(d, 'F1', verdict='unsure', added=False)  # your own call takes Auto off
        t = triage.load(d)['findings']['F1']
        self.assertFalse(t.get('auto') or t.get('decided'))
        self.assertTrue(t['custom'])  # the spot, fix and comment are yours again
        triage.save(d, 'F2', auto=True)
        triage.save(d, 'F2', auto=False)
        self.assertTrue(triage.load(d)['findings']['F2']['custom'])

    def test_markdown_and_posting_come_from_a_generated_report(self):
        import subprocess
        subprocess.run(['git', 'init', '-q', str(self.tmp)], check=True)  # the Markdown file goes in the repository
        d = self.review()
        triage.save_review(d, comment='Solid change overall.', decision='approve', stage='ready')
        triage.save(d, 'F1', added=True)
        with self.assertRaisesRegex(ValueError, 'generate a report first'):
            report.write_md(d, from_report=True)
        with self.assertRaises(generated.NeedsClaude):  # F1's comment is Claude's to write
            generated.generate(d)
        triage.written(d, 'F1', 'Check the token before the handler runs.')
        rep = generated.generate(d)
        self.assertEqual((rep['n'], rep['decision'], rep['summary']), (1, 'approve', 'Solid change overall.'))
        self.assertEqual(rep['fingerprint'], generated.fingerprint(d))
        md = report.write_md(d, from_report=True).read_text()
        self.assertIn('**Decision:** Approved', md)
        self.assertIn('Check the token before the handler runs.', md)
        self.assertEqual(generated.load(d)['exports'][0]['report'], 1)
        # Post it: the draft is the report's, and the post is recorded with it.
        p = comments.build(d, runner=Runner(), from_report=True)
        self.assertEqual(([c['id'] for c in p['inline']], p['decision']), (['F1'], 'approve'))
        comments.post(d, yes=True, runner=Runner([(['gh', 'api'], '{"html_url": "https://example/r/1"}')]))
        self.assertEqual(generated.load(d)['posts'][0]['ids'], ['F1'])
        # A fresh report with nothing new can't be posted again.
        generated.generate(d)
        self.assertFalse(generated.post_check(d)['ok'])
        with self.assertRaisesRegex(ValueError, 'already posted'):
            comments.build(d, runner=Runner(), from_report=True)
        # With a new finding, only that one goes.
        triage.save(d, 'F2', added=True, write='typed', note='Add a backoff.')
        self.assertNotEqual(generated.fingerprint(d), generated.latest(d)['fingerprint'])  # the page offers a fresh report
        generated.generate(d)
        p = comments.build(d, runner=Runner(), from_report=True)
        self.assertEqual([c['id'] for c in p['inline']], ['F2'])
        view = comments.report_view(d)
        self.assertEqual({c['id']: c['posted'] for c in view['inline']}, {'F1': True, 'F2': False})

    def test_history_keeps_every_report_and_post_with_its_replies(self):
        d = self.review()
        triage.save(d, 'F1', added=True, write='typed', note='Check the token first.')
        triage.save_review(d, comment='Overall fine.', stage='ready')
        generated.generate(d)
        comments.build(d, runner=Runner(), from_report=True)
        comments.post(d, yes=True, runner=Runner([(['gh', 'api'], '{"html_url": "https://example/r/1", "id": 77}')]))
        triage.save(d, 'F2', added=True, write='typed', note='Add a backoff.')
        generated.generate(d)
        p1 = generated.load(d)['posts'][0]
        self.assertEqual((p1['refs'], [c['id'] for c in p1['sent']['inline']]), ({'review': 77}, ['F1']))
        body = p1['sent']['inline'][0]['body']
        h = history.bundles(d)
        self.assertEqual([b['n'] for b in h['reports']], [2, 1])  # newest first
        self.assertEqual({t['id']: t['posted'] for t in h['reports'][0]['threads']}, {'F1': True, 'F2': False})
        self.assertEqual((h['reports'][1]['posts'], h['posts'][0]['report'], h['posts'][0]['summary'] != ''), ([1], 1, True))
        # Replies: the thread under the comment this post made, and the PR's conversation after it.
        pulls = json.dumps([
            {'id': 5, 'pull_request_review_id': 77, 'path': 'src/x.py', 'body': body, 'created_at': '2026-12-12T10:00:00Z'},
            {'id': 6, 'in_reply_to_id': 5, 'user': {'login': 'sam'}, 'body': 'Good catch, fixing.', 'created_at': '2026-12-12T11:00:00Z'},
            {'id': 7, 'in_reply_to_id': 99, 'user': {'login': 'kim'}, 'body': 'Unrelated.', 'created_at': '2026-12-12T11:00:00Z'}])
        convo = json.dumps([{'user': {'login': 'sam'}, 'body': 'Thanks for the review!', 'created_at': '2999-01-01T00:00:00Z'}])
        runner = Runner([(['gh', 'api', '--paginate', 'repos/{owner}/{repo}/pulls/482/comments'], pulls + '\n[]'),
                         (['gh', 'api', '--paginate', 'repos/{owner}/{repo}/issues/482/comments'], convo)])
        self.assertEqual(history.fetch_replies(d, runner=runner), {'fetched': 2})
        post = history.bundles(d)['posts'][0]
        self.assertEqual([(x['author'], x['body']) for x in post['threads'][0]['replies']], [('sam', 'Good catch, fixing.')])
        self.assertEqual(post['summary_replies'][0]['body'], 'Thanks for the review!')
        self.assertIsNotNone(post['replies_at'])

    def test_a_post_from_before_reports_stays_in_the_history(self):
        d = self.run_dir([f(), f(id='F2', level='medium', title='Retry never backs off', start_line=7, end_line=7)], kind='gitlab')
        old = comments.build(d, runner=Runner())  # the old way: every finding, no report
        old['posted'] = [c['id'] for c in old['inline']] + ['summary']
        (d / 'comments.json').write_text(json.dumps(old))
        self.assertEqual([(p['n'], p['legacy']) for p in history.bundles(d)['posts']], [(1, True)])
        triage.save(d, 'F2', added=True, write='typed', note='Add a backoff.')
        generated.generate(d)
        with self.assertRaisesRegex(ValueError, 'already posted'):  # F2 went out with the earlier post
            comments.build(d, runner=Runner(), from_report=True)
        self.assertEqual([p['legacy'] for p in history.bundles(d)['posts']], [True])  # kept once, not twice

    def test_gitlab_replies_come_from_the_discussions_it_opened(self):
        d = self.run_dir([f()], kind='gitlab')
        triage.save(d, 'F1', added=True, write='typed', note='Check the token first.')
        generated.generate(d)
        comments.build(d, runner=Runner(), from_report=True)
        comments.post(d, yes=True, runner=Runner([(['glab', 'api', '--method', 'POST', 'projects/:id/merge_requests/482/discussions'], '{"id": "disc1"}'),
                                                  (['glab', 'api', '--method', 'POST', 'projects/:id/merge_requests/482/notes'], '{"id": 900}')]))
        self.assertEqual(generated.load(d)['posts'][0]['refs'], {'threads': {'F1': 'disc1'}, 'summary': 900})
        discussions = json.dumps([
            {'id': 'disc1', 'notes': [{'id': 1, 'body': 'ours'}, {'id': 2, 'author': {'username': 'sam'}, 'body': 'Done.', 'created_at': '2026-12-12T11:00:00Z'},
                                      {'id': 3, 'system': True, 'body': 'resolved'}]},
            {'id': 'disc2', 'notes': [{'id': 900, 'body': 'summary'}, {'id': 901, 'author': {'username': 'kim'}, 'body': 'Thanks!'}]}])
        history.fetch_replies(d, runner=Runner([(['glab', 'api', '--paginate'], discussions)]))
        post = history.bundles(d)['posts'][0]
        self.assertEqual([x['body'] for x in post['threads'][0]['replies']], ['Done.'])
        self.assertEqual([x['author'] for x in post['summary_replies']], ['kim'])

    def test_gitlab_approves_after_the_comments(self):
        d = self.run_dir([f()], kind='gitlab')
        triage.save(d, 'F1', added=True, write='typed')
        triage.save_review(d, decision='approve')
        comments.build(d, runner=Runner(), picked=True)
        run = Runner()
        comments.post(d, yes=True, runner=run)
        self.assertEqual([c['args'][4].rsplit('/', 1)[1] for c in run.calls], ['discussions', 'notes', 'approve'])
        comments.post(d, yes=True, runner=run)  # a retry approves only once
        self.assertEqual(len(run.calls), 3)

    def test_the_picked_report_has_your_notes_not_the_evidence(self):
        d = self.review()
        triage.save(d, 'F2', note='Seen this in prod.', added=True, write='typed')
        md = report.render(d, picked=True)
        self.assertIn('Seen this in prod.', md)  # typed: your words are the comment
        self.assertNotIn('Token check skipped', md)
        self.assertNotIn('Traced the loop', md)
        self.assertIn('**Evidence:**\n- Traced the loop', report.render(d))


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
        self.assertEqual(out['findings'][0]['evidence'], ['I read the caller.'])

    def test_other_code_spots_are_checked_one_by_one(self):
        root = self.tmp / 'repo'
        root.mkdir()
        (root / 'a.py').write_text('one\ntwo\nthree\n')
        (root / 'b.py').write_text('caller()\n')
        run = self.tmp / 'run'
        (run / 'findings').mkdir(parents=True)
        (run / 'change.json').write_text(json.dumps({'review_root': str(root), 'files': [{'path': 'a.py', 'ranges': [[2, 2]]}]}))
        (run / 'findings' / 'bugs.json').write_text(json.dumps({'findings': [
            {'level': 'medium', 'title': 'Two', 'file': 'a.py', 'start_line': 2, 'end_line': 2, 'blurb': 'b',
             'confidence': 'high', 'why': 'the bad line', 'evidence': ['- I read the caller.', 'The test is missing.'],
             'also': [{'file': 'b.py', 'start_line': 1, 'end_line': 1, 'why': 'passes the raw value'},
                      {'file': 'b.py', 'start_line': 9, 'end_line': 9, 'why': 'no such line'},
                      {'file': 'zzz.py', 'start_line': 1}]}]}))
        f = findings.check(run, 'low')['findings'][0]
        self.assertEqual(f['evidence'], ['I read the caller.', 'The test is missing.'])
        self.assertEqual([(x['file'], x['start_line'], x['why'], x['in_diff']) for x in f['locations']],
                         [('a.py', 2, 'the bad line', True), ('b.py', 1, 'passes the raw value', False)])
        self.assertEqual(f['locations'][1]['snippet']['lines'], ['caller()'])
