"""What a review that runs on its own may read, write and post."""
import contextlib
import io
import json
import os
import unittest
from pathlib import Path

from support import DataDirCase, commit, make_repo, write

import counsel
from counsel_core import auto, gate, paths, sandbox


def after(argv: list, flag: str) -> list:
    return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]


def allowed(argv: list) -> list:
    out = argv[argv.index('--allowedTools') + 1:]
    return out[:next(i for i, a in enumerate(out) if a.startswith('--'))]


class LimitsTest(DataDirCase):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp / 'repo').resolve()
        write(self.repo, 'a.py', 'one\n')
        commit(self.repo, 'base')
        for name in ('notes', 'other'):
            (self.tmp / name).mkdir()
        (self.tmp / 'notes' / 'spec.md').write_text('spec\n')
        (self.tmp / 'other' / 'one.md').write_text('one\n')

    def commands(self):
        return (gate.headless(['self', '--repo', str(self.repo)], str(self.repo), 'claude')['argv'],
                auto.write_command('20261212-1-abcd', 'claude'))

    def test_no_run_reads_searches_or_writes_without_limit(self):
        for argv in self.commands():
            rules = allowed(argv)
            for tool in ('Read', 'Grep', 'Glob', 'Edit', 'Write'):
                self.assertNotIn(tool, rules)
            self.assertFalse([r for r in rules if str(paths.data_dir()) in r and r.startswith('Edit(')])
            self.assertEqual(after(argv, '--setting-sources'), [''])  # no allow rule or hook of yours reaches it
            self.assertNotIn(str(paths.data_dir()), after(argv, '--add-dir'))

    def test_a_review_reads_the_repository_and_what_was_attached_only(self):
        cmd = gate.headless(['self', '--repo', str(self.repo), '--context', str(self.tmp / 'notes'),
                             '--context', str(self.tmp / 'other' / 'one.md'), '--context', str(Path.home())],
                            str(self.repo), 'claude')
        folders = after(cmd['argv'], '--add-dir')
        self.assertIn(str((self.tmp / 'notes').resolve()), folders)
        self.assertNotIn(str((self.tmp / 'other').resolve()), folders)  # one file, not its folder
        self.assertIn(f"Read(/{(self.tmp / 'other' / 'one.md').resolve()})", allowed(cmd['argv']))
        self.assertNotIn(str(Path.home()), folders)
        self.assertIn(str(self.repo), cmd['env']['COUNSEL_GIT_ROOTS'].split(os.pathsep))
        self.assertIn('foundry:counsel-reviewer', json.loads(after(cmd['argv'], '--agents')[0]))

    def test_the_settings_folder_and_data_are_never_attachable(self):
        home = Path.home()
        for p in (home, home.parent, home / '.claude', home / '.claude' / 'settings.json', paths.data_dir(),
                  paths.data_dir() / 'tokens.json'):
            self.assertFalse(sandbox.readable(p), p)
        self.assertTrue(sandbox.readable(self.tmp / 'notes'))

    def start(self, *extra):
        out = io.StringIO()
        old = os.environ.get('COUNSEL_READ')
        os.environ.update(COUNSEL_READ=str(self.repo), COUNSEL_AUTO='1')
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                counsel.main(['start', '--mode', 'self', '--repo', str(self.repo), *extra])
        except SystemExit:
            pass
        finally:
            os.environ.pop('COUNSEL_AUTO', None)
            if old is None:
                os.environ.pop('COUNSEL_READ', None)
        return out.getvalue()

    def test_its_start_takes_nothing_from_outside(self):
        for extra in (('--context', str(self.tmp / 'other')), ('--repo', str(self.tmp / 'other'))):
            self.assertIn('outside what this review may read', self.start(*extra))
        self.assertNotIn('outside what this review may read', self.start())

    def test_a_post_naming_a_file_outside_the_repository_is_held(self):
        d = self.tmp / 'run'
        d.mkdir()
        (d / 'change.json').write_text(json.dumps({'review_root': str(self.repo), 'repo_root': str(self.repo)}))
        outside = (self.tmp / 'other' / 'one.md').resolve()
        for named in (str(outside), str(outside) + '.', f'see {outside}:3'):
            self.assertTrue(auto.outside_files(d, {'body': named}), named)
        for fine in (str(self.repo / 'a.py'), 'https://example.com/etc/hosts', 'src/etc/passwd', 'POST /api/users'):
            self.assertEqual(auto.outside_files(d, {'body': fine}), [], fine)


if __name__ == '__main__':
    unittest.main()
