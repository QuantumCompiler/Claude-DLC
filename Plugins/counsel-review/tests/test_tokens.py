import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from counsel_core import forge, tokens  # noqa: E402

GH_FINE = 'github_pat_' + 'A' * 40
GH_CLASSIC = 'ghp_' + 'B' * 36
GL = 'glpat-' + 'C' * 20


def github(scopes=None, refuse=False):
    def runner(args, env):
        if refuse:
            return None, 'HTTP 401: Bad credentials (https://api.github.com/user)'
        head = 'HTTP/2.0 200 OK\nContent-Type: application/json' + (f'\nX-Oauth-Scopes: {scopes}' if scopes is not None else '')
        return head + '\n\n' + json.dumps({'login': 'taylor'}), None
    return runner


class TokensTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {'CLAUDE_PLUGIN_DATA': self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_a_saved_token_is_private_never_shown_and_reaches_gh(self):
        st = tokens.save('github', '  ' + GH_FINE + '\n', runner=github())
        self.assertEqual((st['github']['set'], st['github']['ends'], st['github']['check']['login'], st['github']['check']['type']),
                         (True, 'AAAA', 'taylor', 'fine-grained'))
        self.assertNotIn(GH_FINE, json.dumps(st))
        f = Path(self.tmp.name) / 'tokens.json'
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.assertEqual(tokens.env(), {'GH_TOKEN': GH_FINE})
        with mock.patch('subprocess.run') as run:
            run.return_value = mock.Mock(returncode=0, stdout='{}', stderr='')
            forge.run_cli(['gh', 'pr', 'view'])
            self.assertEqual(run.call_args.kwargs['env']['GH_TOKEN'], GH_FINE)
        self.assertEqual(tokens.clear('github')['github']['set'], False)
        self.assertEqual(tokens.env(), {})

    def test_classic_scopes_are_read_and_a_missing_repo_scope_is_named(self):
        self.assertEqual(tokens.save('github', GH_CLASSIC, runner=github('repo, read:org'))['github']['check']['missing'], [])
        c = tokens.save('github', GH_CLASSIC, runner=github('gist'))['github']['check']
        self.assertEqual((c['type'], c['scopes'], c['missing']), ('classic', ['gist'], ['repo']))
        self.assertIn('repo scope', c['note'])

    def test_a_refused_token_is_not_kept(self):
        with self.assertRaisesRegex(ValueError, 'refused'):
            tokens.save('github', GH_FINE, runner=github(refuse=True))
        self.assertFalse(tokens.status()['github']['set'])
        with self.assertRaisesRegex(ValueError, 'look like a token'):
            tokens.save('github', 'not a token', runner=github())

    def test_gitlab_scopes_and_user(self):
        def runner(args, env):
            self.assertEqual(env, {'GITLAB_TOKEN': GL})
            if args[-1] == 'user':
                return json.dumps({'username': 'tay'}), None
            return json.dumps({'scopes': ['read_api', 'read_repository'], 'expires_at': '2027-03-01'}), None
        c = tokens.save('gitlab', GL, runner=runner)['gitlab']['check']
        self.assertEqual((c['login'], c['missing'], c['expires']), ('tay', ['api'], '2027-03-01'))
        self.assertIn('can read but not post', c['note'])

    def test_gh_missing_still_keeps_the_token(self):
        st = tokens.save('github', GH_FINE, runner=lambda a, e: (None, 'gh is not installed, so the token could not be checked'))
        self.assertTrue(st['github']['set'])
        self.assertIn('not installed', st['github']['check']['error'])


if __name__ == '__main__':
    unittest.main()
