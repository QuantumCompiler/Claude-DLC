"""Which folders a recorded yes covers. The project uses the network, so a folder that is covered gets as far as the
network question and one that is not gets the run question: nothing is built either way."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fixtures'))

from qa_stubs import QaCase  # noqa: E402
from support import commit, git, make_repo, write  # noqa: E402
from qa_core import session, source  # noqa: E402


class ConsentTest(QaCase):
    def setUp(self):
        super().setUp()
        write(self.project, 'Sources/Api.swift', 'let s = URLSession.shared\n')
        write(self.project, 'docs/queue/tickets/001.md', '# T\n\n## Acceptance criteria\n\n- Home is shown.\n')
        commit(self.project, 'network')

    def asked(self, folder, **more) -> dict:
        result = session.qa(folder, '001', out=self.tmp / 'out', **more)
        self.assertEqual(self.stubs.log('xcodebuild'), [])
        return result

    def assert_covered(self, folder):
        result = self.asked(folder)
        self.assertEqual(result['ask'], 'network', result)

    def assert_asks(self, folder, line=None):
        result = self.asked(folder)
        self.assertEqual(result['ask'], 'run', result)
        if line:
            self.assertEqual(result['line'], line.format(source.toplevel(folder.resolve())))

    def worktree(self, name='wt') -> Path:
        folder = self.tmp / name
        git(self.project, 'worktree', 'add', '-q', '--detach', str(folder))
        return folder

    def folder(self, name, **files) -> Path:
        folder = self.tmp / name
        folder.mkdir()
        for rel, text in files.items():
            write(folder, rel, text)
        return folder

    def test_a_yes_covers_the_worktrees(self):
        first = self.worktree()
        self.assert_asks(first, session.RUN_LINE)
        session.allow(self.project)
        for folder in (self.project, first, self.worktree('later')):
            self.assert_covered(folder)

    def test_a_yes_from_a_worktree_covers_the_others(self):
        first, second = self.worktree(), self.worktree('second')
        session.allow(first)
        for folder in (self.project, first, second):
            self.assert_covered(folder)

    def test_a_clone_and_another_repository_ask(self):
        session.allow(self.project)
        clone = self.tmp / 'clone'
        git(self.tmp, 'clone', '-q', str(self.project), str(clone))
        self.assert_asks(clone)
        other = make_repo(self.tmp / 'other' / 'project')  # the same folder name
        write(other, 'a', 'a')
        commit(other)
        self.assert_asks(other)

    def test_a_submodule_asks_and_its_yes_is_its_own(self):
        session.allow(self.project)
        git(self.project, '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', str(self.project), 'sub')
        sub = self.project / 'sub'
        self.assert_asks(sub, session.FOLDER_LINE)
        session.allow(sub)
        self.assert_covered(sub)

    def test_a_folder_outside_git_runs_nothing(self):
        session.allow(self.project)
        result = self.asked(self.folder('plain'))
        self.assertEqual((result['status'], result['ask']), ('could not check', None), result)

    def test_a_git_file_cannot_borrow_a_yes(self):
        real = self.worktree()
        session.allow(self.project)
        shared = self.project.resolve() / '.git'
        for name, target in (('main', shared), ('entry', shared / 'worktrees' / real.name)):
            with self.subTest(name):
                self.assert_asks(self.folder(name, **{'.git': f'gitdir: {target}\n'}), session.FOLDER_LINE)

    def test_a_commondir_cannot_borrow_a_yes(self):
        session.allow(self.project)
        common = f'{self.project.resolve() / ".git"}\n'
        head = 'ref: refs/heads/main\n'
        self.assert_asks(self.folder('dir', **{'.git/HEAD': head, '.git/commondir': common}), session.FOLDER_LINE)
        # an entry of its own that points back, but not one the repository holds
        forged = self.tmp / 'file'
        entry = self.folder('entry', HEAD=head, commondir=common, gitdir=f'{forged.resolve() / ".git"}\n')
        self.assert_asks(self.folder('file', **{'.git': f'gitdir: {entry.resolve()}\n'}), session.FOLDER_LINE)

    def test_an_old_yes_is_for_its_folder_alone(self):
        tree = self.worktree()
        file = session._consent_file()
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f'["{source.toplevel(self.project.resolve())}"]')
        self.assert_covered(self.project)
        self.assert_asks(tree)

    def test_a_damaged_record_asks(self):
        session.allow(self.project)
        session._repos_file().write_text('{')
        self.assert_asks(self.project)


if __name__ == '__main__':
    unittest.main()
