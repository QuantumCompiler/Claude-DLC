import unittest

from support import DataDirCase, commit, git, make_repo, write

from counsel_core import change, gitx

BASE_A = ''.join(f'line {i}\n' for i in range(1, 6))


class SelfChangeTest(DataDirCase):
    def repo_with_branch(self):
        repo = make_repo(self.tmp / 'repo')
        write(repo, 'a.py', BASE_A)
        commit(repo, 'base')
        git(repo, 'checkout', '-q', '-b', 'feature')
        return repo

    def test_branch_vs_main(self):
        repo = self.repo_with_branch()
        lines = BASE_A.splitlines(keepends=True)
        lines[2:2] = ['new 3\n', 'new 4\n']
        write(repo, 'a.py', ''.join(lines))
        commit(repo, 'add two lines')
        c = change.collect_self(repo)
        self.assertEqual(c['mode'], 'self')
        self.assertEqual(c['base'], 'main')
        self.assertEqual(c['head'], 'feature')
        self.assertFalse(c['uncommitted'])
        [f] = c['files']
        self.assertEqual(f['path'], 'a.py')
        self.assertEqual(f['status'], 'modified')
        self.assertEqual(f['ranges'], [[3, 4]])
        self.assertEqual(c['stats'], {'files': 1, 'added': 2, 'removed': 0})

    def test_uncommitted_included(self):
        repo = self.repo_with_branch()
        write(repo, 'a.py', BASE_A.replace('line 5', 'LINE 5'))
        c = change.collect_self(repo)
        self.assertTrue(c['uncommitted'])
        self.assertEqual(c['files'][0]['ranges'], [[5, 5]])

    def test_paths_with_spaces_and_odd_characters(self):
        repo = self.repo_with_branch()
        write(repo, 'my file.py', 'a\n')
        write(repo, 'caf\u00e9 "q".py', 'b\n')
        commit(repo, 'odd names')
        paths = sorted(f['path'] for f in change.collect_self(repo)['files'])
        self.assertEqual(paths, ['caf\u00e9 "q".py', 'my file.py'])

    def test_untracked_skips_broken_symlink_and_nested_repo(self):
        repo = self.repo_with_branch()
        (repo / 'dangling').symlink_to(repo / 'nowhere')
        make_repo(repo / 'nested')
        write(repo / 'nested', 'inner.py', 'x\n')
        commit(repo / 'nested', 'inner')
        c = change.collect_self(repo)
        self.assertEqual([f['path'] for f in c['files']], [])

    def test_untracked_file_included(self):
        repo = self.repo_with_branch()
        write(repo, 'new.py', 'x = 1\ny = 2\n')
        c = change.collect_self(repo)
        f = {x['path']: x for x in c['files']}['new.py']
        self.assertEqual(f['status'], 'added')
        self.assertEqual(f['ranges'], [[1, 2]])
        self.assertTrue(c['uncommitted'])

    def test_no_base_found_names_flag(self):
        repo = make_repo(self.tmp / 'lonely', branch='feature')
        write(repo, 'a.py', 'x\n')
        commit(repo)
        with self.assertRaisesRegex(gitx.GitError, '--base'):
            change.collect_self(repo)

    def test_base_override(self):
        repo = self.repo_with_branch()
        git(repo, 'branch', 'develop')
        write(repo, 'a.py', BASE_A + 'line 6\n')
        commit(repo)
        c = change.collect_self(repo, base='develop')
        self.assertEqual(c['base'], 'develop')
        self.assertEqual(c['files'][0]['ranges'], [[6, 6]])

    def test_empty_change(self):
        repo = self.repo_with_branch()
        c = change.collect_self(repo)
        self.assertEqual(c['files'], [])

    def test_binary_deleted_renamed(self):
        repo = make_repo(self.tmp / 'repo')
        write(repo, 'gone.py', 'bye\n')
        write(repo, 'old_name.py', ''.join(f'v{i} = {i}\n' for i in range(20)))
        commit(repo, 'base')
        git(repo, 'checkout', '-q', '-b', 'feature')
        (repo / 'blob.bin').write_bytes(bytes(range(256)) * 4)
        git(repo, 'rm', '-q', 'gone.py')
        git(repo, 'mv', 'old_name.py', 'new_name.py')
        text = (repo / 'new_name.py').read_text().replace('v3 = 3', 'v3 = 33')
        write(repo, 'new_name.py', text)
        commit(repo, 'mixed')
        files = {f['path']: f for f in change.collect_self(repo)['files']}
        self.assertEqual(files['blob.bin']['status'], 'binary')
        self.assertEqual(files['blob.bin']['ranges'], [])
        self.assertEqual(files['gone.py']['status'], 'deleted')
        self.assertEqual(files['gone.py']['ranges'], [])
        self.assertEqual(files['new_name.py']['status'], 'renamed')
        self.assertEqual(files['new_name.py']['old_path'], 'old_name.py')
        self.assertEqual(files['new_name.py']['ranges'], [[4, 4]])

    def test_not_a_repo(self):
        with self.assertRaises(gitx.GitError):
            change.collect_self(self.tmp)


class ParseDiffTest(unittest.TestCase):
    def test_merges_adjacent_hunks_and_ignores_pure_deletions(self):
        diff = (
            'diff --git a/x b/x\n--- a/x\n+++ b/x\n'
            '@@ -1,0 +2,2 @@\n+a\n+b\n'
            '@@ -9,3 +10,0 @@\n-c\n-d\n-e\n'
            '@@ -20 +21 @@\n-f\n+g\n'
        )
        [f] = change.parse_diff(diff)
        self.assertEqual(f['ranges'], [[2, 3], [21, 21]])
        self.assertEqual((f['added'], f['removed']), (3, 4))


if __name__ == '__main__':
    unittest.main()
