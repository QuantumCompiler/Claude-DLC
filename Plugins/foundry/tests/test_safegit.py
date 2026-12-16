"""The git a review agent may run, and what a review that runs on its own may call."""
import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

import support
import counsel
from counsel_core import gate, safegit


class Rules(unittest.TestCase):
    def test_git_does_not_climb_into_a_repository_outside_the_read_folders(self):
        here = Path(__file__).resolve().parent  # a folder inside this repository, which is not itself readable
        with mock.patch.dict(os.environ, {'COUNSEL_GIT_ROOTS': str(here)}):
            with self.assertRaisesRegex(ValueError, 'outside the review'):
                safegit.command(['-C', str(here), 'show', 'HEAD:README.md'])

    def test_in_a_pack_run_git_looks_only_into_the_read_folders(self):
        here = Path(__file__).resolve().parents[1]
        top = here.parents[1]
        with mock.patch.dict(os.environ, {'COUNSEL_GIT_ROOTS': str(top)}):
            self.assertEqual(safegit.command(['-C', str(top), 'log'])[-4:-3], [str(top)])
            safegit.command(['-C', str(here), 'diff'])
            for args in (['log'], ['-C', str(top.parent), 'log'], ['-C', str(top / '..'), 'log'], ['-C', '/', 'log']):
                with self.subTest(args=args), self.assertRaisesRegex(ValueError, 'folder under review'):
                    safegit.command(args)
        with mock.patch.dict(os.environ, {'COUNSEL_GIT_ROOTS': ''}), self.assertRaises(ValueError):
            safegit.command(['-C', str(top), 'log'])  # a diff-only review has no checkout

    def test_refused_forms(self):
        for args in (
            ['-c', 'core.pager=touch pwned', 'log'], ['-c', 'alias.x=!touch pwned', 'x'],
            ['-C', '.', '-c', 'core.sshCommand=x', 'diff'], ['--config-env=a=B', 'diff'],
            ['--exec-path=/tmp', 'diff'], ['--git-dir=/tmp', 'log'], ['config', 'core.pager', 'x'], ['x'],
            ['fetch', '--upload-pack=x'], ['push', '--receive-pack=x'], ['grep', '-Ox', 'a'], ['clone', 'a'],
            ['diff', '--output=/tmp/x'], ['diff', '--outp=/tmp/x'], ['log', '--ext-diff'], ['show', '--textconv'],
            ['cat-file', '--filters', 'HEAD:a'], ['diff', '--no-index', 'a', 'b'], ['blame', '--contents=/etc/hosts', 'a'],
            [], ['-C'], ['-C', '/tmp'],
            ['diff', '/etc/passwd', '/dev/null'], ['diff', '--', '../../x', 'a'], ['diff', 'a/../../x', 'b'],
            ['blame', '-S/etc/passwd', 'a'], ['diff', '-O../x'], ['log', '--pretty=/x'], ['diff', '..'],
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                safegit.command(args)

    def test_paths_after_the_separator_are_paths(self):
        self.assertEqual(safegit.command(['diff', '--', '--output'])[-2:], ['--', '--output'])

    def test_allowed_forms(self):
        for args in (['diff', 'HEAD~1', '--stat'], ['-C', '/x', 'log', '-3', '--oneline'], ['show', 'HEAD'],
                     ['blame', '-L', '1,2', 'a'], ['ls-files'], ['rev-parse', 'HEAD'], ['merge-base', 'a', 'b'],
                     ['cat-file', '-p', 'HEAD'], ['diff', 'main..HEAD'], ['log', 'a...b', '--', 'src/x.py'], ['diff', '--no-ext-diff', '--unified=8']):
            with self.subTest(args=args):
                self.assertEqual(safegit.command(args)[0], 'git')


class Cli(support.DataDirCase):
    def call(self, *argv, env=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out):
            code = counsel.main(list(argv))
        return code, out.getvalue()

    def test_reads_a_repository(self):
        repo = str(self.tmp / 'repo')
        support.make_repo(Path(repo))
        support.write(Path(repo), 'a.txt', 'a\n')
        support.commit(Path(repo))
        code, out = self.call('git', '-C', repo, 'log', '--oneline')
        self.assertEqual(code, 0, out)
        self.assertTrue(out.strip())
        code, out = self.call('git', '-C', repo, '-c', 'alias.x=!touch pwned', 'x')
        self.assertEqual(code, 1)
        self.assertIn('error', json.loads(out))
        self.assertFalse(os.path.exists(os.path.join(repo, 'pwned')))

    def test_a_run_of_its_own_cannot_post_or_change_things(self):
        for argv in (['post', '--run', 'x', '--yes'], ['settings', '--set', 'a=b'], ['auto', 'run'],
                     ['store', 'install', 'skill/x', '--yes'], ['create', 'save'], ['gate'], ['comments', '--run', 'x']):
            with self.subTest(argv=argv):
                code, out = self.call(*argv, env={'COUNSEL_AUTO': '1'})
                self.assertEqual(code, 1)
                self.assertIn('not allowed', json.loads(out)['error'])
        code, _ = self.call('routines', 'list', env={'COUNSEL_AUTO': '1'})
        self.assertEqual(code, 0)

    def test_the_headless_runs_allow_no_git_of_their_own(self):
        cmd = gate.headless(['self'], '.', 'claude')['argv']
        self.assertFalse([a for a in cmd if a.startswith('Bash(git')])

