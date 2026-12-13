import json
import unittest

from support import DataDirCase

from counsel_core import forge, inbox, runs, settings


def gh_answer(*prs):
    return json.dumps({'data': {'search': {'nodes': [
        {'number': n, 'title': t, 'url': f'https://github.com/acme/app/pull/{n}', 'isDraft': False,
         'createdAt': '2026-12-10T10:00:00Z', 'updatedAt': u, 'headRefOid': sha, 'headRefName': 'feature',
         'baseRefName': 'main', 'author': {'login': 'sam'}, 'repository': {'nameWithOwner': 'acme/app'}}
        for n, t, u, sha in prs] + [{}]}}})  # an issue in the results comes back empty and is skipped


def gl_answer(*mrs, host='gitlab.com'):
    return json.dumps([{'iid': n, 'title': t, 'web_url': f'https://{host}/group/sub/proj/-/merge_requests/{n}',
                        'author': {'username': 'kim'}, 'draft': False, 'source_branch': 'fix', 'target_branch': 'main',
                        'sha': sha, 'created_at': '2026-12-09T10:00:00Z', 'updated_at': u} for n, t, u, sha in mrs])


class Forges:
    """Answers like gh and glab would, per host; a host set to an exception raises it."""

    def __init__(self, github=None, gitlab=None):
        self.github = github if github is not None else gh_answer()
        self.gitlab = gitlab or {}
        self.calls = []

    def __call__(self, args, cwd=None, stdin=None):
        self.calls.append(args)
        if args[0] == 'gh':
            if isinstance(self.github, Exception):
                raise self.github
            return self.github
        host = args[args.index('--hostname') + 1]
        answer = self.gitlab.get(host, forge.ForgeError(f'glab api failed: 401 Unauthorized on {host}'))
        if isinstance(answer, Exception):
            raise answer
        if args[-1] == 'user':
            return json.dumps({'username': 'me'})
        return answer


class InboxTest(DataDirCase):
    STARTER = False

    def test_finds_requests_on_github_and_gitlab(self):
        settings.save({'gitlab_hosts': 'git.example.com'}, [])
        run = Forges(gh_answer((482, 'Fix totals', '2026-12-11T09:00:00Z', 'aaa')),
                     {'gitlab.com': gl_answer((7, 'Cache', '2026-12-12T09:00:00Z', 'bbb')),
                      'git.example.com': gl_answer((3, 'Login', '2026-12-10T09:00:00Z', 'ccc'), host='git.example.com')})
        v = inbox.check(run)
        self.assertEqual([i['key'] for i in v['items']],
                         ['gitlab:gitlab.com/group/sub/proj#7', 'github:github.com/acme/app#482',
                          'gitlab:git.example.com/group/sub/proj#3'])
        gh = v['items'][1]
        self.assertEqual((gh['title'], gh['author'], gh['url'], gh['head_sha']),
                         ('Fix totals', 'sam', 'https://github.com/acme/app/pull/482', 'aaa'))
        self.assertIsNone(gh['reviewed'])
        self.assertEqual([(s['host'], s['ok']) for s in v['sources']],
                         [('github.com', True), ('gitlab.com', True), ('git.example.com', True)])
        q = [c for c in run.calls if c[0] == 'gh'][0]
        self.assertIn('q=is:open is:pr archived:false review-requested:@me', q)
        mr = [c for c in run.calls if c[0] == 'glab' and c[-1] != 'user'][0]
        self.assertIn('reviewer_username=me', mr[-1])
        self.assertEqual(inbox.count(), 3)

    def test_a_forge_that_fails_keeps_what_it_had_and_says_why(self):
        first = Forges(gh_answer((1, 'One', '2026-12-11T09:00:00Z', 'a')), {'gitlab.com': gl_answer()})
        seen = inbox.check(first)['items'][0]['first_seen']
        v = inbox.check(Forges(forge.ForgeError('gh api failed: connection reset'), {'gitlab.com': gl_answer()}))
        self.assertEqual([i['number'] for i in v['items']], [1])
        self.assertEqual(v['items'][0]['first_seen'], seen)
        gh = v['sources'][0]
        self.assertFalse(gh['ok'])
        self.assertIn('connection reset', gh['why'])
        # Not installed: that forge just isn't used, and nothing of it is kept.
        v = inbox.check(Forges(forge.ForgeError('gh is not installed; install it'), {'gitlab.com': gl_answer()}))
        self.assertEqual(v['items'], [])
        self.assertTrue(v['sources'][0]['unused'])

    def test_dismissed_until_new_commits(self):
        run = Forges(gh_answer((5, 'Five', '2026-12-11T09:00:00Z', 'a1')), {'gitlab.com': gl_answer()})
        k = inbox.check(run)['items'][0]['key']
        v = inbox.dismiss(k)
        self.assertEqual((v['items'], v['dismissed']), ([], 1))
        self.assertEqual(inbox.check(run)['dismissed'], 1)  # same commit: still hidden
        v = inbox.check(Forges(gh_answer((5, 'Five', '2026-12-11T10:00:00Z', 'b2')), {'gitlab.com': gl_answer()}))
        self.assertEqual(([i['number'] for i in v['items']], v['dismissed']), ([5], 0))
        inbox.dismiss(k)
        self.assertEqual(len(inbox.restore()['items']), 1)
        with self.assertRaisesRegex(ValueError, 'check again'):
            inbox.dismiss('github:github.com/acme/app#999')

    def test_matches_your_past_review(self):
        d = runs.runs_dir() / '20261211-100000-abcd'
        d.mkdir()
        (d / 'change.json').write_text(json.dumps({'pr': {'url': 'https://github.com/acme/app/pull/482'}, 'head_sha': 'old'}))
        v = inbox.check(Forges(gh_answer((482, 'Fix', '2026-12-11T09:00:00Z', 'new')), {'gitlab.com': gl_answer()}))
        self.assertEqual(v['items'][0]['reviewed'],
                         {'run_id': '20261211-100000-abcd', 'head_sha': 'old', 'at': None, 'new_commits': True})

    def test_due(self):
        self.assertTrue(inbox.due(5))
        inbox.check(Forges(gh_answer(), {'gitlab.com': gl_answer()}))
        self.assertFalse(inbox.due(5))
        self.assertTrue(inbox.due(0))
        self.assertEqual(inbox.view()['items'], [])


if __name__ == '__main__':
    unittest.main()


class RevokedTest(DataDirCase):
    def approved(self, run_id, url, review=7):
        d = runs.runs_dir() / run_id
        d.mkdir(parents=True)
        (d / 'change.json').write_text(json.dumps({'pr': {'url': url, 'number': 482}, 'head_sha': 'H'}))
        (d / 'comments.json').write_text(json.dumps({'forge': 'github', 'decision': 'approve', 'refs': {'review': review}, 'posted': ['summary']}))

    def test_a_dismissed_approval_comes_back_as_a_request(self):
        self.approved('20261212-100000-abcd', 'https://github.com/acme/app/pull/482')

        def gh(state):
            def runner(args, cwd=None, stdin=None):
                if args[-1].endswith('/reviews/7'):
                    return json.dumps({'state': state})
                return json.dumps({'state': 'open', 'title': 'Fix totals', 'html_url': 'https://github.com/acme/app/pull/482',
                                   'user': {'login': 'sam'}, 'draft': False, 'head': {'ref': 'f', 'sha': 'NEW'}, 'base': {'ref': 'main'}})
            return runner
        out = inbox.revoked({}, {}, gh('DISMISSED'))
        it = out['github:github.com/acme/app#482']
        self.assertEqual((it['revoked'], it['author'], it['head_sha']), ({'run_id': '20261212-100000-abcd'}, 'sam', 'NEW'))
        self.assertEqual(inbox.revoked({}, {}, gh('APPROVED')), {})

    def test_an_approval_check_that_fails_leaves_the_request_out(self):
        self.approved('20261212-100000-abcd', 'https://github.com/acme/app/pull/482')

        def broken(args, cwd=None, stdin=None):
            raise forge.ForgeError('gh: not signed in')
        self.assertEqual(inbox.revoked({}, {}, broken), {})
