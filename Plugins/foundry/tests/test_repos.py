import json
import unittest
from pathlib import Path

from support import DataDirCase, commit, git, make_repo, write

from counsel_core import change, forge, paths, repos, runs


class ReposTest(DataDirCase):
    def repo(self, name, remote=None, branch='feature/x'):
        r = make_repo(self.tmp / 'code' / name)
        write(r, 'a.txt', 'a\n'); commit(r, 'init')
        git(r, 'branch', 'release/1.0')
        git(r, 'checkout', '-q', '-b', branch)
        write(r, 'a.txt', 'b\n'); commit(r, 'work')
        if remote:
            git(r, 'remote', 'add', 'origin', remote)
        return r

    def test_describes_a_repository_for_the_form(self):
        r = self.repo('api')
        d = repos.describe(str(r / '.'))
        self.assertEqual((d['root'], d['branch'], d['base'], d['ahead'], d['uncommitted']),
                         (str(r.resolve()), 'feature/x', 'main', 1, False))
        self.assertEqual(set(d['branches']), {'main', 'release/1.0', 'feature/x'})
        with self.assertRaisesRegex(ValueError, 'not a folder'):
            repos.describe(str(self.tmp / 'nowhere'))
        with self.assertRaises(Exception):
            repos.describe(str(self.tmp))  # a folder, but no repository

    def test_known_puts_this_conversation_first_then_remembered(self):
        a, b = self.repo('a'), self.repo('b')
        repos.remember(b.resolve())
        k = repos.known(str(a))
        self.assertEqual([x['name'] for x in k['repos']], ['a', 'b'])
        self.assertTrue(k['repos'][0]['current'])
        repos.remember(paths.local_dir('clones') / 'github.com' / 'x' / 'y')  # clones are never offered
        self.assertEqual(len(repos.known(str(a))['repos']), 2)

    def test_folders_marks_repositories_and_hides_dot_folders(self):
        self.repo('api')
        (self.tmp / 'code' / 'plain').mkdir()
        (self.tmp / 'code' / '.hidden').mkdir()
        d = repos.folders(str(self.tmp / 'code'))
        self.assertEqual([(x['name'], x['repo']) for x in d['folders']], [('api', True), ('plain', False)])
        self.assertEqual(d['parent'], str((self.tmp).resolve()))

    def test_a_pr_link_finds_the_local_copies_of_its_repository(self):
        mine = self.repo('billing', 'git@github.com:acme/billing.git')
        self.repo('other', 'https://github.com/acme/other.git')
        repos.remember(mine.resolve())
        p = repos.pr_link('https://github.com/acme/billing/pull/482', str(self.tmp))
        self.assertEqual((p['kind'], p['repo'], p['number']), ('github', 'acme/billing', 482))
        self.assertEqual([c['name'] for c in p['copies']], ['billing'])
        self.assertEqual(repos.pr_link('!97')['copies'], [])

    def test_slug_and_same_repo(self):
        self.assertEqual(forge.slug_of('git@gitlab.example.com:team/sub/app.git'), 'team/sub/app')
        self.assertEqual(forge.slug_of('https://github.com/acme/app'), 'acme/app')
        self.assertTrue(forge.same_repo('git@github.com:Acme/App.git', 'github.com', 'acme/app'))
        self.assertFalse(forge.same_repo('git@github.com:acme/app.git', 'gitlab.com', 'acme/app'))

    def test_a_local_copy_of_another_repository_is_refused(self):
        r = self.repo('other', 'https://github.com/acme/other.git')
        with self.assertRaisesRegex(ValueError, 'copy of acme/other'):
            change.collect_peer(r, 'https://github.com/acme/billing/pull/1', 'x', runner=lambda *a, **k: '{}')

    def test_without_a_local_copy_each_review_gets_its_own_clone(self):
        calls = []
        src = self.repo('upstream')

        def runner(args, cwd=None, stdin=None):
            calls.append(args)
            if args[0] == 'gh':
                git(cwd, 'clone', '-q', str(src), args[4])
            return ''
        d = change.clone_for('https://github.com/acme/billing/pull/7', 'run-a', runner=runner)
        self.assertEqual(d, paths.local_dir('clones') / 'run-a' / 'billing')
        self.assertEqual(calls[0][:4], ['gh', 'repo', 'clone', 'acme/billing'])
        self.assertIn('--filter=blob:none', calls[0])
        e = change.clone_for('https://github.com/acme/billing/pull/8', 'run-b', runner=runner)  # never shared
        self.assertNotEqual(d, e)
        self.assertEqual(len(calls), 2)
        self.assertTrue(change.drop_clone('run-a'))
        self.assertFalse(d.exists())
        self.assertTrue(e.exists())
        self.assertFalse(change.drop_clone('run-a'))
        with self.assertRaisesRegex(ValueError, 'link'):
            change.clone_for('482', 'run-c')

    def test_a_review_deletes_its_clone_when_it_finishes_unless_kept(self):
        for keep in (False, True):
            run_id = f'20261212-10000{int(keep)}-abcd'
            d = runs.runs_dir() / run_id
            d.mkdir(parents=True)
            (d / 'state.json').write_text(json.dumps({'run_id': run_id, 'inputs': {'clone': {'keep': keep}}}))
            (d / 'change.json').write_text(json.dumps({'mode': 'peer', 'diff_only': True, 'review_root': None, 'repo_root': None}))
            (change.clone_dir(run_id) / 'billing').mkdir(parents=True)
            out = runs.finish(run_id)
            self.assertEqual(out['clone_deleted'], not keep)
            self.assertEqual(change.clone_dir(run_id).exists(), keep)
        from counsel_core import archive
        archive.delete_clone('20261212-100001-abcd')  # the kept one, deleted by hand
        self.assertFalse(change.clone_dir('20261212-100001-abcd').exists())
        with self.assertRaisesRegex(ValueError, 'no clone'):
            archive.delete_clone('20261212-100001-abcd')

    def test_posting_names_the_repository_once_the_clone_is_gone(self):
        from counsel_core import comments
        c = {'repo_root': str(paths.local_dir('clones') / 'gone' / 'billing'), 'remote': {'host': 'github.com', 'repo': 'acme/billing'}}
        cwd, host, gh_repo, _ = comments.where(Path('/tmp/run'), c)
        self.assertEqual((cwd, host, gh_repo), ('/tmp/run', [], 'repos/acme/billing'))

    def test_the_status_line_can_follow_a_review_elsewhere(self):
        a, b = self.repo('a'), self.repo('b')
        d = runs.runs_dir() / '20261212-100000-abcd'
        d.mkdir(parents=True)
        import time
        (d / 'state.json').write_text(json.dumps({'run_id': d.name, 'repo_root': str(b.resolve()), 'phase': 'reviewing',
                                                  'inputs': {}, 'reviewers': {}, 'counts': None,
                                                  'started_at': time.time(), 'updated_at': time.time()}))
        self.assertFalse(runs.state_for(a)['active'])
        self.assertEqual(runs.state_for(a, latest=True)['run_id'], d.name)


if __name__ == '__main__':
    unittest.main()
