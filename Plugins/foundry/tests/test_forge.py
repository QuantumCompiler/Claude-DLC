import json
import unittest
from pathlib import Path

from support import DataDirCase, commit, git, make_repo, write

from counsel_core import change, forge, paths

FIX = Path(__file__).parent / 'fixtures'


def fixture(name):
    return (FIX / name).read_text()


class FakeRunner:
    """Answers gh/glab calls from recorded payloads and records what was asked."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, args, cwd=None, stdin=None):
        self.calls.append(args)
        for prefix, text in self.answers:
            if args[:len(prefix)] == prefix:
                return text
        raise AssertionError(f'unexpected call {args}')


class DetectTest(unittest.TestCase):
    def test_detect(self):
        self.assertEqual(forge.detect('git@github.com:acme/app.git', []), 'github')
        self.assertEqual(forge.detect('https://github.com/acme/app', []), 'github')
        self.assertEqual(forge.detect('https://gitlab.com/acme/app.git', []), 'gitlab')
        self.assertEqual(forge.detect('https://gitlab.example.com/a/b.git', ['gitlab.example.com']), 'gitlab')
        self.assertEqual(forge.detect('ssh://git@gitlab.example.com:2222/a/b.git', ['gitlab.example.com']), 'gitlab')
        self.assertIsNone(forge.detect('https://git.example.org/a/b.git', []))
        self.assertIsNone(forge.detect('', []))

    def test_parse_target(self):
        self.assertEqual(forge.parse_target('482'), {'number': 482, 'kind': None, 'host': None, 'repo': None})
        self.assertEqual(forge.parse_target('#482'), {'number': 482, 'kind': 'github', 'host': None, 'repo': None})
        self.assertEqual(forge.parse_target('!97'), {'number': 97, 'kind': 'gitlab', 'host': None, 'repo': None})
        self.assertEqual(forge.parse_target('https://github.com/acme/app/pull/482'),
                         {'number': 482, 'kind': 'github', 'host': 'github.com', 'repo': 'acme/app'})
        self.assertEqual(forge.parse_target('https://gitlab.example.com/team/app/-/merge_requests/97'),
                         {'number': 97, 'kind': 'gitlab', 'host': 'gitlab.example.com', 'repo': 'team/app'})
        with self.assertRaisesRegex(ValueError, 'PR/MR'):
            forge.parse_target('banana')


class FetchTest(unittest.TestCase):
    def test_fetch_pr_github(self):
        run = FakeRunner([(['gh', 'pr', 'view'], fixture('gh_pr.json')),
                          (['gh', 'api'], fixture('gh_review_comments.json'))])
        pr = forge.fetch_pr('github', 482, '.', runner=run)
        self.assertEqual(pr['number'], 482)
        self.assertEqual(pr['author'], 'sam')
        self.assertEqual(pr['head_sha'], 'HEADSHA')
        self.assertEqual(pr['base'], 'main')
        self.assertEqual(pr['head_ref'], 'auth-refactor')
        self.assertEqual((pr['assignees'], pr['reviewers'], pr['state'], pr['draft'], pr['labels']),
                         (['sam'], ['lee', 'platform-team'], 'open', False, ['auth']))
        plain = [{k: c[k] for k in ('path', 'line', 'author', 'body')} for c in pr['comments']]
        self.assertIn({'path': 'src/auth.ts', 'line': 42, 'author': 'lee', 'body': 'Should this reject a missing header?'}, plain)
        self.assertIn({'path': None, 'line': None, 'author': 'lee', 'body': 'Looks fine overall.'}, plain)
        self.assertTrue(all('id' in c and 'reply_to' in c for c in pr['comments']))

    def test_fetch_pr_gitlab(self):
        run = FakeRunner([(['glab', 'mr', 'view'], fixture('glab_mr.json')),
                          (['glab', 'api'], fixture('glab_discussions.json'))])
        pr = forge.fetch_pr('gitlab', 97, '.', runner=run)
        self.assertEqual(pr['number'], 97)
        self.assertEqual(pr['url'], 'https://gitlab.example.com/team/app/-/merge_requests/97')
        self.assertEqual(pr['author'], 'kim')
        self.assertEqual(pr['body'], 'Nightly CSV export.')
        self.assertEqual((pr['assignees'], pr['reviewers'], pr['state'], pr['draft'], pr['labels']),
                         (['kim'], ['lee'], 'opened', True, ['export']))
        self.assertEqual([{k: c[k] for k in ('path', 'line', 'author', 'body')} for c in pr['comments']], [
            {'path': 'jobs/export.py', 'line': 12, 'author': 'lee', 'body': 'Is the batch size configurable?'},
            {'path': None, 'line': None, 'author': 'lee', 'body': 'Thanks!'},
        ])

    def test_missing_cli_explains(self):
        def missing(args, cwd=None, stdin=None):
            raise FileNotFoundError(args[0])
        with self.assertRaisesRegex(forge.ForgeError, 'glab'):
            forge.fetch_pr('gitlab', 97, '.', runner=missing)


class PeerTest(DataDirCase):
    def test_peer_uses_worktree(self):
        repo = make_repo(self.tmp / 'repo')
        write(repo, 'a.py', 'one\ntwo\n')
        commit(repo, 'base')
        git(repo, 'checkout', '-q', '-b', 'pr-head')
        write(repo, 'a.py', 'one\ntwo\nthree\n')
        commit(repo, 'their change')
        head_sha = git(repo, 'rev-parse', 'HEAD').strip()
        git(repo, 'checkout', '-q', 'main')
        payload = json.loads(fixture('gh_pr.json'))
        payload['headRefOid'] = head_sha
        run = FakeRunner([(['gh', 'pr', 'view'], json.dumps(payload)), (['gh', 'api'], '[]')])

        c = change.collect_peer(repo, '#482', 'run1', kind='github', runner=run)

        self.assertEqual(c['mode'], 'peer')
        self.assertEqual(c['forge'], 'github')
        self.assertEqual(c['pr']['number'], 482)
        self.assertTrue(c['review_root'].startswith(str(paths.data_dir())))
        self.assertEqual(c['files'][0]['ranges'], [[3, 3]])
        self.assertEqual(git(repo, 'rev-parse', '--abbrev-ref', 'HEAD').strip(), 'main')
        self.assertEqual((repo / 'a.py').read_text(), 'one\ntwo\n')
        change.cleanup(c)
        self.assertFalse(Path(c['review_root']).exists())

    def test_peer_unknown_forge_explains(self):
        repo = make_repo(self.tmp / 'repo')
        write(repo, 'a.py', 'x\n')
        commit(repo)
        with self.assertRaisesRegex(forge.ForgeError, 'gitlab_hosts'):
            change.collect_peer(repo, '482', 'run1', runner=FakeRunner([]))


if __name__ == '__main__':
    unittest.main()
