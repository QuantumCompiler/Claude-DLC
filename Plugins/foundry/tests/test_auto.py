import json
import time
import unittest

from support import DataDirCase

from counsel_core import auto, engine, inbox, runs, settings

URL = 'https://github.com/acme/app/pull/482'
KEY = 'github:github.com/acme/app#482'


def finding(id_, level, **over):
    x = {'id': id_, 'level': level, 'title': f'{level} thing {id_}', 'file': 'src/x.py', 'start_line': 3, 'end_line': 4,
         'blurb': f'What is wrong in {id_}.', 'confidence': 'high', 'skills': ['bugs'], 'in_diff': True,
         'snippet': {'start': 1, 'lines': ['a', 'b', 'c', 'd'], 'flagged': [3, 4]}}
    return x | over


def policy(**over):
    return {'name': 'app-auto', 'on': True, 'repos': ['github.com/acme/app'], 'routine': 'default'} | over


class Runner:
    """Answers gh like GitHub would when a review is posted, and records the call."""

    def __init__(self):
        self.calls = []

    def __call__(self, args, cwd=None, stdin=None):
        self.calls.append({'args': args, 'body': json.loads(stdin) if stdin else None})
        return json.dumps({'html_url': URL + '#review-1', 'id': 1})


class AutoCase(DataDirCase):
    OK = staticmethod(lambda *a: {'ok': True, 'why': None})

    def waiting(self, **over):
        item = {'kind': 'github', 'host': 'github.com', 'repo': 'acme/app', 'number': 482, 'title': 'Fix totals',
                'url': URL, 'author': 'sam', 'draft': False, 'head_sha': 'HEADSHA', 'head': 'feature', 'base': 'main',
                'created_at': '2026-12-12T10:00:00Z', 'updated_at': '2026-12-12T10:00:00Z', 'first_seen': time.time()}
        item |= over
        inbox._write({'checked_at': time.time(), 'sources': [], 'items': {KEY: item}, 'dismissed': {},
                      'me': {'github.com': 'taylor'}})
        return inbox.view()['items'][0]

    def fake_review(self, found, phase='done'):
        """Stands in for the review on the engine: what it leaves behind is a finished run of this PR."""
        def review(inputs):
            self.launched = inputs
            d = runs.runs_dir() / time.strftime('%Y%m%d-%H%M%S-a1b2')
            d.mkdir()
            (d / 'state.json').write_text(json.dumps({'run_id': d.name, 'phase': phase, 'started_at': time.time(),
                                                      'inputs': {'mode': 'peer', 'target': URL, 'forge': 'github'}}))
            (d / 'change.json').write_text(json.dumps({
                'mode': 'peer', 'forge': 'github', 'repo_root': str(self.tmp), 'review_root': str(self.tmp), 'base': 'main',
                'base_sha': 'BASESHA', 'head': 'feature', 'head_sha': 'HEADSHA', 'stats': {'files': 1},
                'files': [{'path': 'src/x.py', 'ranges': [[3, 4]]}],
                'pr': {'number': 482, 'url': URL, 'title': 'Fix totals', 'author': 'sam'}}))
            counts = {lv: sum(1 for x in found if x['level'] == lv) for lv in ('critical', 'medium', 'low')}
            (d / 'findings.json').write_text(json.dumps({'findings': found, 'rejected': [], 'counts': counts}))
            return {'status': 'pass', 'result': {'run_id': d.name}, 'error': None}
        return review


class PolicyTest(AutoCase):
    def test_save_normalizes_and_refuses_what_is_wrong(self):
        p = auto.save(policy(repos=['https://github.com/Acme/App/pull/9', 'github.com/acme/app'], authors=['@Sam', 'kim']))
        self.assertEqual((p['repos'], p['authors'], p['mode'], p['post_min_level']),
                         (['github.com/acme/app'], ['sam', 'kim'], 'draft', 'medium'))
        self.assertEqual(auto.load('app-auto')['repos'], ['github.com/acme/app'])
        text = (auto.folder() / 'app-auto.toml').read_text()
        self.assertIn('mode = "draft"', text)
        with self.assertRaisesRegex(ValueError, 'already a policy named app-auto'):
            auto.save(policy())
        with self.assertRaises(ValueError) as e:
            auto.save(policy(name='Bad Name', repos=['nope'], routine='missing', max_comments=99, mode='yolo', extra=1))
        msg = str(e.exception)
        for part in ('unknown setting: extra', 'name:', 'nope is not a repository', "no routine 'missing'",
                     'max_comments', 'mode: one of draft, post'):
            self.assertIn(part, msg)
        with self.assertRaisesRegex(ValueError, 'folder: the local copy'):
            auto.save(policy(name='x', copy='local'))
        auto.save(policy(name='renamed', mode='post'), old_name='app-auto')
        self.assertEqual([p['name'] for p in auto.all_policies()], ['renamed'])
        auto.delete('renamed')
        self.assertEqual(auto.all_policies(), [])

    def test_a_broken_file_is_listed_with_its_problems_and_never_runs(self):
        (auto.folder() / 'broken.toml').write_text('name = "broken"\nrepos = []\n')
        [p] = auto.all_policies()
        self.assertIn('repos: at least one repository', p['problems'][0])
        self.assertEqual(auto.plan([self.waiting()]), {})


class ManyTest(AutoCase):
    def test_switch_and_delete_several_all_or_nothing(self):
        auto.save(policy(name='one', on=False))
        auto.save(policy(name='two', on=False, mode='post'))
        with self.assertRaisesRegex(ValueError, "no automatic review policy 'gone'"):
            auto.switch_many(['one', 'gone'], True)
        self.assertFalse(auto.load('one')['on'])
        self.assertEqual(auto.switch_many(['one', 'two', 'one'], True), {'switched': ['one', 'two'], 'on': True})
        self.assertTrue(auto.load('one')['on'] and auto.load('two')['on'])
        self.assertEqual(auto.load('two')['mode'], 'post')  # only the switch changes
        auto.switch_many(['two'], False)
        self.assertFalse(auto.load('two')['on'])
        with self.assertRaisesRegex(ValueError, "no policy 'gone'"):
            auto.delete_many(['one', 'gone'])
        self.assertEqual(auto.delete_many(['one', 'two']), {'deleted': ['one', 'two']})
        self.assertEqual(auto.all_policies(), [])


class MatchTest(AutoCase):
    def test_who_and_what_a_policy_covers_and_why_not(self):
        auto.save(policy(authors=['sam']))
        it = self.waiting()
        self.assertEqual(auto.plan([it], {'github.com': 'taylor'})[KEY], {'policy': 'app-auto', 'mode': 'draft', 'why_not': None})
        self.assertEqual(auto.plan([self.waiting(author='kim')], {}), {})
        self.assertEqual(auto.plan([self.waiting(repo='acme/other', url='https://github.com/acme/other/pull/1')], {}), {})
        self.assertEqual(auto.plan([self.waiting(draft=True)])[KEY]['why_not'], 'it is a draft')
        self.assertEqual(auto.plan([self.waiting()], {'github.com': 'SAM'})[KEY]['why_not'], 'it is your own')
        auto.save(policy(authors=['sam'], on=False), old_name='app-auto')
        self.assertEqual(auto.plan([self.waiting()])[KEY]['why_not'], 'the policy is off')

    def test_limits_and_reviewing_again(self):
        auto.save(policy(daily_limit=2))
        it = self.waiting()
        auto.log({'event': 'started', 'policy': 'app-auto', 'key': KEY, 'head_sha': 'HEADSHA'})
        self.assertEqual(auto.why_not(auto.load('app-auto'), it, None), 'already reviewed at this commit')
        moved = self.waiting(head_sha='NEWSHA')
        self.assertIn('doesn’t review new commits', auto.why_not(auto.load('app-auto'), moved, None))
        auto.save(policy(daily_limit=2, rereview=True), old_name='app-auto')
        self.assertIsNone(auto.why_not(auto.load('app-auto'), moved, None))
        auto.log({'event': 'started', 'policy': 'app-auto', 'key': 'other', 'head_sha': 'x'})
        self.assertEqual(auto.why_not(auto.load('app-auto'), moved, None), 'the policy’s limit of 2 a day is reached')
        settings.save({'auto_daily_limit': '1'}, [])
        self.assertEqual(auto.why_not(auto.load('app-auto'), moved, None), 'today’s limit of 1 automatic reviews is reached')

    def test_reviewing_again_when_asked_again_or_an_approval_is_revoked(self):
        auto.save(policy())  # new policies: again on a re-request or a revoked approval, not on new commits
        p = auto.load('app-auto')
        self.assertEqual(p['review_again'], ['rerequested', 'revoked'])
        auto.log({'event': 'started', 'policy': 'app-auto', 'key': KEY, 'head_sha': 'HEADSHA'})
        self.assertEqual(auto.why_not(p, self.waiting(head_sha='NEWSHA'), None), 'already reviewed (the policy doesn’t review new commits)')
        asked = self.waiting(requested_at='2099-01-01T00:00:00Z')  # asked after the review
        self.assertEqual(auto.again(p, asked), 'rerequested')
        self.assertIsNone(auto.why_not(p, asked, None))
        self.assertIsNone(auto.again(p, self.waiting(requested_at='2001-01-01T00:00:00Z')))  # asked before it
        gone = self.waiting(revoked={'run_id': 'R1'})
        self.assertEqual(auto.again(p, gone), 'revoked')
        auto.log({'event': 'started', 'policy': 'app-auto', 'key': KEY, 'head_sha': 'HEADSHA', 'revoked': 'R1'})
        self.assertIsNone(auto.again(p, gone))  # that revocation was answered once
        auto.save(policy(review_again=[]), old_name='app-auto')
        self.assertIsNone(auto.again(auto.load('app-auto'), asked))

    def test_old_policies_keep_their_new_commits_choice(self):
        self.assertEqual(auto.normalized(policy(rereview=True))['review_again'], ['commits'])
        self.assertEqual(auto.normalized(policy(rereview=False))['review_again'], [])
        self.assertEqual(auto.problems(policy(review_again=['sometimes'])), ['review_again: any of commits, rerequested, revoked'])

    def test_authors_by_user_name_or_email(self):
        auto.save(policy(authors=['@Sam', 'kim@acme.com']))
        p = auto.load('app-auto')
        self.assertEqual(p['authors'], ['sam', 'kim@acme.com'])
        self.assertTrue(auto.covers(p, self.waiting(author='kim', author_email='kim@acme.com')))
        self.assertFalse(auto.covers(p, self.waiting(author='lee', author_email='lee@acme.com')))
        self.assertTrue(auto.emails_wanted())
        self.assertIn('email addresses', auto.problems(policy(authors=['not an author!']))[0])

    def test_finding_people_on_github(self):
        def runner(args, cwd=None, stdin=None):
            self.asked = args
            return json.dumps({'data': {'search': {'nodes': [{'login': 'sam', 'name': 'Sam Lee', 'email': 'Sam@acme.com'},
                                                             {'login': 'kim', 'name': '', 'email': ''}]}}})
        out = auto.find_people('sa', 'user', ['github.com'], runner=runner)
        self.assertEqual([x['login'] for x in out['people']], ['sam', 'kim'])
        self.assertIn('q=sa in:login in:name', self.asked)
        out = auto.find_people('acme.com', 'email', [], runner=runner)
        self.assertEqual(out['people'], [{'host': 'github.com', 'login': 'sam', 'name': 'Sam Lee', 'email': 'sam@acme.com'}])
        self.assertEqual(auto.find_people('s', 'user', [], runner=runner)['people'], [])  # too short to search

    def test_finding_people_without_the_email_scope(self):
        def runner(args, cwd=None, stdin=None):
            if ' email' in args[4]:
                raise auto.forge.ForgeError("The 'email' field requires one of the following scopes: ['user:email']")
            return json.dumps({'data': {'search': {'nodes': [{'login': 'sam', 'name': 'Sam Lee'}]}}})
        self.assertEqual(auto.find_people('sa', 'user', [], runner=runner)['people'][0]['login'], 'sam')
        # By a whole email, the match is that email even when GitHub won't show it.
        self.assertEqual(auto.find_people('sam@acme.com', 'email', [], runner=runner)['people'][0]['email'], 'sam@acme.com')

    def test_consider_starts_one_at_a_time(self):
        auto.save(policy())
        started = []
        ok = lambda *a: {'ok': True, 'why': None}
        add = lambda p, k: started.append((p, k))
        out = auto.consider([self.waiting()], {}, starter=add, ready=lambda: None, check_signin=lambda *a: {'ok': False, 'why': 'x'})
        self.assertEqual((out, started), ([], []))  # signed out: nothing starts
        self.assertEqual(auto.consider([self.waiting()], {}, starter=add, ready=lambda: None, check_signin=ok), [('app-auto', KEY)])
        self.assertEqual(started, [('app-auto', KEY)])
        auto._take_lock('k', 'p')  # this process is alive: a run is going on
        self.assertEqual(auto.consider([self.waiting()], {}, starter=add, ready=lambda: None, check_signin=ok), [])
        auto._lock().unlink()


class DecideTest(AutoCase):
    def test_decision_rules(self):
        p = auto.normalized(policy(approve_when='clean', request_changes_on='critical'))
        self.assertEqual(auto.decide(p, []), 'approve')
        self.assertEqual(auto.decide(p, [finding('A', 'low')]), 'approve')  # below the posting level
        self.assertEqual(auto.decide(p, [finding('A', 'medium')]), 'comment')
        self.assertEqual(auto.decide(p, [finding('A', 'critical')]), 'request_changes')
        p = auto.normalized(policy(request_changes_on='medium', post_min_level='low', approve_when='clean'))
        self.assertEqual(auto.decide(p, [finding('A', 'medium')]), 'request_changes')
        self.assertEqual(auto.decide(p, [finding('A', 'low')]), 'comment')
        self.assertEqual(auto.decide(auto.normalized(policy()), []), 'comment')


class EveryLevelTest(AutoCase):
    def test_summary_only_everywhere_and_changes_requested_on_low(self):
        low = [{'level': 'low'}]
        p = auto.normalized(policy(post_min_level='none', approve_when='clean'))
        self.assertEqual(auto.problems(policy(post_min_level='none', request_changes_on='low')), [])
        self.assertEqual(auto.decide(p, []), 'approve')
        self.assertEqual(auto.decide(p, low), 'comment')  # nothing gets a comment, but something was found
        self.assertEqual(auto.decide(auto.normalized(policy(request_changes_on='low')), low), 'request_changes')
        self.assertEqual(auto._summary(p, [], [{'level': 'critical'}, {'level': 'low'}], 'comment'),
                         'Found 1 Critical, 1 Low, not commented on.')
        self.assertEqual(auto._summary(p, [], [], 'approve'), 'No problems found.')


class ApproveIfTest(AutoCase):
    def test_each_approval_condition(self):
        def d(aw, levels, **over):
            return auto.decide(auto.normalized(policy(approve_when=aw, **over)), [{'level': lv} for lv in levels])
        self.assertEqual((d('none_found', []), d('none_found', ['low'])), ('approve', 'comment'))
        self.assertEqual((d('low', ['low', 'low']), d('low', ['medium'])), ('approve', 'comment'))
        self.assertEqual((d('medium', ['medium', 'low']), d('medium', ['critical'])), ('approve', 'comment'))
        self.assertEqual((d('clean', ['low']), d('clean', ['medium'])), ('approve', 'comment'))  # comments from Medium
        self.assertEqual(d('always', ['critical'], request_changes_on='critical'), 'approve')  # no matter what
        self.assertEqual(d('request_changes', []), 'request_changes')
        self.assertEqual(d('never', []), 'comment')
        self.assertEqual(d('low', ['critical'], request_changes_on='critical'), 'request_changes')


class HowItPostsTest(AutoCase):
    def test_choices_are_checked_and_old_policies_keep_the_findings_text(self):
        self.assertEqual(auto.problems(policy(comments='generated', comment_length='verbose', comment_human=20,
                                              sign='own', signature='— Sam')), [])
        self.assertTrue(auto.problems(policy(comment_human=101)))
        self.assertTrue(auto.problems(policy(sign='own', signature=' ')))
        self.assertTrue(auto.problems(policy(comment_length='long')))
        old = {k: v for k, v in policy().items() if k != 'comments'}
        self.assertEqual(auto.normalized(old)['comments'], 'finding')
        self.assertEqual(auto.normalized(policy(sign='none', signature='x'))['signature'], '')

    def test_claude_writes_each_comment_to_the_policys_brief_then_it_posts(self):
        from counsel_core import generated, triage
        auto.save(policy(mode='post', post_min_level='low', comments='generated', comment_length='concise',
                         comment_human=30, comment_guidance='Keep it friendly.', sign='own', signature='— bot'))
        self.waiting()
        review, briefs = self.fake_review([finding('F1', 'medium')]), []

        def launch(cmd, cwd, timeout):
            d = sorted(runs.runs_dir().iterdir())[-1]
            for f in triage.picked(d)['findings']:
                if f['pending']:
                    briefs.append((f['brief'], f['signature']))
                    triage.written(d, f['id'], 'Totals skip the last row.')
            generated.generate(d)
            return 0, 'done'
        run = Runner()
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=review, launch=launch, runner=run)
        self.assertEqual((out['event'], out['report']), ('posted', 1))
        self.assertEqual(briefs, [({'decides': False, 'length': 'concise', 'human': 30, 'context': 'Keep it friendly.',
                                    'attachments': []}, '— bot')])
        [call] = run.calls
        self.assertIn('Totals skip the last row.', call['body']['comments'][0]['body'])
        self.assertIn('— bot', call['body']['comments'][0]['body'])

    def test_when_claude_writes_nothing_the_run_fails_and_posts_nothing(self):
        auto.save(policy(mode='post', post_min_level='low', comments='generated'))
        self.waiting()
        review = self.fake_review([finding('F1', 'medium')])
        run = Runner()
        out = auto.run('app-auto', KEY, check_signin=self.OK, runner=run, review=review, launch=lambda c, w, t: (1, 'no'))
        self.assertEqual(out['event'], 'failed')
        self.assertIn('Generate report', out['why'])
        self.assertEqual(run.calls, [])

    def test_write_command_only_writes_and_generates(self):
        cmd = auto.write_command('20261212-1-abcd', 'claude')
        prompt = cmd[cmd.index('-p') + 1]
        self.assertTrue(prompt.startswith('Arguments: `20261212-1-abcd report`'), prompt[:80])
        self.assertIn('Never post without', prompt)
        self.assertIn('dontAsk', cmd)
        self.assertNotIn('Agent', cmd)
        self.assertIn('--strict-mcp-config', cmd)


class MergeTest(AutoCase):
    def test_near_duplicates_fold_into_the_most_severe(self):
        found = [finding('F1', 'medium', file='w.yml', start_line=368, end_line=368, title='Non-dry-run dispatch now publishes from any branch'),
                 finding('F2', 'medium', file='ci.yml', start_line=142, end_line=145, title='`version bump` check fails every non-release PR'),
                 finding('F3', 'critical', file='w.yml', start_line=371, end_line=371, title='Manual dispatch with dry_run off now publishes'),
                 finding('F4', 'low', file='ci.yml', start_line=142, end_line=145, title='Version check fails the merges release.yml means to allow'),
                 finding('F5', 'low', file='ci.yml', start_line=142, end_line=145, title="Any gh error counts as 'not released'"),
                 finding('F6', 'medium', file='w.yml', start_line=403, end_line=405, title='Manual dispatch with dry_run off now publishes')]
        kept, merged = auto.merge_duplicates(found)
        self.assertEqual([f['id'] for f in kept], ['F2', 'F3', 'F5', 'F6'])  # F6: same words, 30 lines away
        self.assertEqual(merged, {'F3': ['F1'], 'F2': ['F4']})                 # F5: same lines, another problem

    def test_an_automatic_review_posts_one_comment_per_point(self):
        auto.save(policy(mode='post', post_min_level='low'))
        self.waiting()
        run = Runner()
        found = [finding('F1', 'medium', title='Manual dispatch publishes from any branch'),
                 finding('F2', 'medium', start_line=4, end_line=4, title='Manual dispatch now publishes from a branch'),
                 finding('F3', 'low', title='Token scope too wide for build jobs')]
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=self.fake_review(found), runner=run)
        self.assertEqual((out['comments'], out['merged']), (2, 1))
        [call] = run.calls
        self.assertEqual(len(call['body']['comments']), 2)
        self.assertIn('2 comments below (1 Medium, 1 Low).', call['body']['body'])


class RunTest(AutoCase):

    def test_signed_out_is_said_and_tried_again_later(self):
        auto.save(policy(mode='post'))
        self.waiting()
        out = auto.run('app-auto', KEY, review=self.fake_review([]), runner=Runner(),
                       check_signin=lambda *a: {'ok': False, 'why': 'run claude auth login'})
        self.assertEqual((out['event'], out['why']), ('failed', 'run claude auth login'))
        self.assertIsNone(auto.why_not(auto.load('app-auto'), self.waiting(), None))

    def test_signed_in_reads_auth_status(self):
        class P:
            def __init__(self, out):
                self.stdout = out
        auth = lambda out: (lambda *a, **k: P(out))
        self.assertTrue(auto.signed_in('claude', fresh=True, runner=auth('{"loggedIn": true}'))['ok'])
        s = auto.signed_in('claude', fresh=True, runner=auth('{"loggedIn": false}'))
        self.assertIn('claude auth login', s['why'])
        env = auto.clean_env()
        self.assertFalse(any(k.startswith('ANTHROPIC') for k in env))

    def test_what_a_policy_starts_the_review_with(self):
        item = self.waiting()
        given = auto.review_input(auto.normalized(policy(routine='default')), item)
        self.assertEqual((given['mode'], given['target'], given['routine'], given['clone']), ('peer', URL, 'default', True))
        self.assertNotIn('keep_clone', given)
        diff = auto.review_input(auto.normalized(policy(copy='diff', keep_clone=True)), item)
        self.assertEqual((diff['diff_only'], 'clone' in diff, 'keep_clone' in diff), (True, False, False))
        self.assertTrue(auto.review_input(auto.normalized(policy(keep_clone=True)), item)['keep_clone'])
        local = auto.review_input(auto.normalized(policy(copy='local', folder=str(self.tmp))), item)
        self.assertEqual(local['repo'], str(self.tmp))

    def test_draft_mode_reviews_and_waits(self):
        auto.save(policy(approve_when='clean'))
        self.waiting()
        run = Runner()
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=self.fake_review([finding('F1', 'low')]), runner=run)
        self.assertEqual((out['event'], out['decision'], out['comments']), ('ready', 'approve', 0))
        self.assertEqual(run.calls, [])  # nothing posted
        self.assertEqual(self.launched['target'], URL)
        self.assertEqual([e['event'] for e in auto.read_log()], ['ready', 'started'])
        d = runs.runs_dir() / out['run_id']
        self.assertEqual(json.loads((d / 'auto.json').read_text())['policy'], 'app-auto')
        self.assertIsNone(auto.running())
        # Done at this commit: the next check leaves it alone.
        self.assertEqual(auto.run('app-auto', KEY, check_signin=self.OK, review=self.fake_review([]), runner=run),
                         {'skipped': 'already reviewed at this commit'})

    def test_post_mode_posts_what_the_policy_allows(self):
        auto.save(policy(mode='post', post_min_level='medium', max_comments=1, request_changes_on='critical', include_fixes=False))
        self.waiting()
        run = Runner()
        found = [finding('F1', 'medium'), finding('F2', 'critical', fix='deny()', fix_lang='py'), finding('F3', 'low')]
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=self.fake_review(found), runner=run)
        self.assertEqual((out['event'], out['decision'], out['comments'], out['link']),
                         ('posted', 'request_changes', 1, URL + '#review-1'))
        [call] = run.calls
        body = call['body']
        self.assertEqual(body['event'], 'REQUEST_CHANGES')
        [c] = body['comments']  # one comment at most: the Critical first
        self.assertIn('critical thing F2', c['body'])
        self.assertIn('What is wrong in F2.', c['body'])
        self.assertNotIn('deny()', c['body'])  # include_fixes is off
        self.assertIn('1 comment below (1 Critical). 1 more at Medium or above are left out. Also found 1 Low, not commented on.', body['body'])

    def test_a_review_with_a_failed_reviewer_posts_nothing(self):
        auto.save(policy(mode='post', approve_when='none_found'))
        self.waiting()
        run = Runner()
        def partly(inputs):
            return self.fake_review([])(inputs) | {'agents': [{'id': 'r-1', 'ok': True}, {'id': 'r-2', 'ok': False}]}
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=partly, runner=run)
        self.assertEqual((out['event'], run.calls), ('failed', []))
        self.assertIn('r-2', out['why'])

    def test_orchestra_not_ready_is_tried_again(self):
        auto.save(policy())
        self.waiting()

        def unready(inputs):
            raise engine.EngineError(engine.OFF)
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=unready, runner=Runner())
        self.assertTrue(out['unready'])
        self.assertEqual(auto.started_today(), 0)
        self.assertIsNone(auto.why_not(auto.load('app-auto'), self.waiting(), 'taylor'))

    def test_a_review_with_nothing_to_review_is_skipped(self):
        auto.save(policy(mode='post'))
        self.waiting()
        run = Runner()
        def empty(inputs):
            return self.fake_review([])(inputs) | {'status': 'empty'}
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=empty, runner=run)
        self.assertEqual((out['event'], out['why']), ('skipped', 'nothing to review: no changes between the branch and its base'))
        self.assertEqual(run.calls, [])

    def test_a_failed_review_is_logged_and_posts_nothing(self):
        auto.save(policy(mode='post'))
        self.waiting()
        run = Runner()
        failed = {'status': 'fail', 'result': None, 'error': 'gh: not logged in'}
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=lambda i: failed, runner=run)
        self.assertEqual((out['event'], out['why']), ('failed', 'gh: not logged in'))
        self.assertIn('gh: not logged in', open(out['output']).read())
        # Not tried again by itself at the same commit; a new commit gets a new try.
        self.assertEqual(auto.run('app-auto', KEY, check_signin=self.OK, review=self.fake_review([]), runner=run),
                         {'skipped': 'the last try at this commit failed; see the log'})
        auto.save(policy(mode='post', rereview=True), old_name='app-auto')
        self.waiting(head_sha='NEWSHA')
        out = auto.run('app-auto', KEY, check_signin=self.OK, review=self.fake_review([], phase='reviewing'), runner=run)
        self.assertEqual((out['event'], out['why']), ('failed', 'the review ended at reviewing, not done'))
        self.assertEqual(run.calls, [])


if __name__ == '__main__':
    unittest.main()
