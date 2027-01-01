"""The Outward gate on a file tool: a folder counts as this project only if Git lists it as one of its working
folders, and anything unclear still asks."""

import os
import shutil
import subprocess
import unittest
from unittest import mock

from test_autonomous import Case, gates, git


class OwnWorktree(Case):
    def setUp(self):
        super().setUp()
        self.inside = self.add_tree(self.repo, self.repo / ".claude" / "worktrees" / "w", "w")
        self.elsewhere = self.add_tree(self.repo, self.base / "elsewhere", "elsewhere")

    def add_tree(self, repo, folder, branch):
        git(repo, "worktree", "add", "-q", "-b", branch, str(folder))
        return folder

    def outward(self, target, project=None, tool="Write"):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        event = {"tool": tool, "input": {key: str(target)}}
        return gates.evaluate("outward", event, self.ctx(project)).action

    def both_ways(self, action, *targets, project=None):
        """The same answer with Autonomous Mode off and with it on and the outward stop ticked."""
        for mode in ("off", "on"):
            if mode == "on":
                self.terminal("on", "--stops", "outward")
            for target in targets:
                with self.subTest(mode=mode, target=str(target)):
                    self.assertEqual(self.outward(target, project), action)
        self.terminal("off")

    def allowed(self, *targets, project=None):
        self.both_ways("allow", *targets, project=project)

    def asks(self, *targets, project=None):
        self.both_ways("ask", *targets, project=project)

    def test_own_worktrees_are_the_project(self):
        self.allowed(self.inside / "a.txt", self.inside / "new" / "file.txt", self.elsewhere / "a.txt")

    def test_every_file_tool(self):
        for tool in sorted(gates.EDIT_TOOLS):
            with self.subTest(tool):
                self.assertEqual(self.outward(self.inside / "a.txt", tool=tool), "allow")

    def test_git_variables_do_not_change_the_answer(self):
        other = self.make_repo("other")
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other),
                                          "GIT_COMMON_DIR": str(other / ".git")}):
            self.assertEqual(self.outward(self.elsewhere / "a.txt"), "allow")
            self.assertEqual(self.outward(other / "a.txt"), "ask")

    def test_a_forged_git_file_asks(self):
        forged = self.base / "forged"
        forged.mkdir()
        (forged / ".git").write_text(f"gitdir: {self.repo / '.git' / 'worktrees' / 'w'}\n")
        self.asks(forged / "a.txt")

    def test_a_listed_worktree_pointing_at_another_admin_folder_asks(self):
        (self.elsewhere / ".git").write_text(f"gitdir: {self.repo / '.git' / 'worktrees' / 'w'}\n")
        self.asks(self.elsewhere / "a.txt")

    def test_a_broken_back_pointer_asks(self):
        (self.repo / ".git" / "worktrees" / "elsewhere" / "gitdir").write_text(f"{self.base / 'gone' / '.git'}\n")
        self.asks(self.elsewhere / "a.txt")

    def test_a_prunable_entry_asks(self):
        real = gates._project_git

        def marked(folder, *args):
            out = real(folder, *args)
            if args[:2] == ("worktree", "list"):
                return out.replace(b"\0\0", b"\0prunable gone\0\0")
            return out

        with mock.patch.object(gates, "_project_git", marked):
            self.asks(self.inside / "a.txt", self.elsewhere / "a.txt")

    def test_git_failing_asks(self):
        for error in (OSError("no git"), subprocess.TimeoutExpired("git", 10),
                      subprocess.CalledProcessError(128, "git")):
            with self.subTest(type(error).__name__), mock.patch.object(gates, "_project_git", side_effect=error):
                self.asks(self.inside / "a.txt")

    def test_unexpected_output_asks(self):
        with mock.patch.object(gates, "_project_git", return_value=b"nonsense"):
            self.asks(self.inside / "a.txt")

    def test_the_git_file_of_a_worktree_asks(self):
        self.asks(self.inside / ".git", self.elsewhere / ".git", self.elsewhere / ".GIT")

    def test_a_submodule_asks(self):
        library = self.make_repo("library")
        git(self.repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "sub")
        git(self.inside, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "sub")
        self.asks(self.repo / "sub" / "a.txt", self.inside / "sub" / "a.txt")

    def test_a_nested_repository_asks(self):
        nested = self.inside / "nested"
        nested.mkdir()
        git(nested, "init", "-q")
        self.asks(nested / "a.txt")

    def test_another_repository_and_its_worktree_ask(self):
        other = self.make_repo("other")
        tree = self.add_tree(other, self.base / "other-tree", "t")
        inside = self.add_tree(other, self.repo / ".claude" / "worktrees" / "theirs", "theirs")
        self.asks(other / "a.txt", tree / "a.txt", inside / "a.txt")

    def test_a_symlink_into_another_repository_asks(self):
        other = self.make_repo("other")
        (self.inside / "link").symlink_to(other, target_is_directory=True)
        (self.inside / "file").symlink_to(other / "a.txt")
        self.asks(self.inside / "link" / "a.txt", self.inside / "file")

    def test_a_moved_worktree_asks(self):
        moved = self.base / "moved"
        shutil.move(self.elsewhere, moved)
        self.asks(moved / "a.txt")

    def test_a_project_in_a_linked_worktree_may_edit_the_main_checkout(self):
        self.allowed(self.repo / "a.txt", self.elsewhere / "a.txt", project=self.inside)
        self.asks(self.repo / ".git" / "config", project=self.inside)


if __name__ == "__main__":
    unittest.main()
