"""Ticket 169: the gate's checks have a time limit (orchestra_core/timebox.py)."""

import json
import os
import time
import unittest
from unittest import mock

from test_autonomous import ROOT, gates, git
from test_routine_steps import Routine
from orchestra_core import timebox

SHORT = 0.5


class Timed(Routine):
    def setUp(self):
        super().setUp()
        git(self.repo, "push", "-q", "origin", "main:merged")
        self.tree = self.repo / ".claude" / "worktrees" / "w"
        git(self.repo, "worktree", "add", "-q", "-b", "w", str(self.tree))
        self.bin = self.base / "bin"
        self.bin.mkdir()
        for name in ("git", "gh"):
            stand_in = self.bin / name
            stand_in.write_text("#!/bin/sh\nexec sleep 30\n")
            stand_in.chmod(0o755)

    def slow(self, event):
        """The decision when every git and gh call hangs, under a short limit."""
        ctx = self.ctx()
        path = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        with mock.patch.dict(os.environ, {"PATH": path}), mock.patch.object(timebox, "LIMIT_S", SHORT), \
                mock.patch.object(timebox, "FILE_LIMIT_S", SHORT):
            started = time.monotonic()
            found = gates.check(event, ctx)
        self.assertLess(time.monotonic() - started, 4)
        return found

    def bash(self, command):
        return {"tool": "Bash", "input": {"command": command}}

    def spent(self, event):
        with mock.patch.object(timebox, "LIMIT_S", 0), mock.patch.object(timebox, "FILE_LIMIT_S", 0):
            return gates.check(event, self.ctx())


class Hanging(Timed):
    def test_a_branch_delete_and_a_worktree_removal(self):
        self.terminal("on")
        for command in ("git push origin --delete merged", f"git worktree remove --force {self.tree}"):
            with self.subTest(command):
                self.assertEqual(self.slow(self.bash(command)).action, "ask")

    def test_a_merge(self):
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.slow(self.bash("gh pr merge 5")).action, "ask")

    def test_a_pull_request(self):
        self.terminal("on")
        self.assertEqual(self.decide("gh pr create --fill"), "allow")
        self.assertEqual(self.slow(self.bash("gh pr create --fill")).action, "ask")

    def test_a_blocked_category_stays_blocked(self):
        other = self.make_repo("other")
        self.save(**{"gates.outward.other_repos": "deny"})
        self.terminal("on")
        event = self.bash(f"git -C {other} add a.txt")
        self.assertEqual(gates.check(event, self.ctx()).action, "deny")
        self.assertEqual(self.slow(event).action, "deny")

    def test_a_file_edit(self):
        self.terminal("on")
        target = self.repo / "a.txt"
        target.write_text("not committed\n")
        os.utime(target, (0, 0))
        event = {"tool": "Write", "input": {"file_path": str(target), "content": "x"}}
        self.assertEqual(self.slow(event).action, "ask")


class Spent(Timed):
    def test_never_looser_than_with_time(self):
        self.terminal("on")
        events = [self.bash(command) for command in (
            "ls", "git push origin --delete merged", "git push origin merged", "gh pr create --fill",
            "gh pr merge 5", "npm publish")]
        for event in events:
            with self.subTest(event["input"]["command"]):
                with_time = gates.check(event, self.ctx()).action
                without = self.spent(event).action
                self.assertIn(without, ("ask", "deny"))
                self.assertGreaterEqual(gates.STRENGTH[without], gates.STRENGTH[with_time])

    def test_a_yes_lets_the_call_run(self):
        event = self.bash("ls")
        first = self.spent(event)
        self.assertEqual(first.action, "ask")
        self.say_yes(first.id)
        self.assertEqual(self.spent(event).action, "allow")

    def test_a_routine_step_still_passes(self):
        self.terminal("on")
        self.assertEqual(self.decide("git push origin --delete merged"), "warn")


class Limits(unittest.TestCase):
    def test_under_the_hooks_timeouts(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"]
        for entry in hooks:
            for hook in entry["hooks"]:
                if hook["args"][-1] == "pre-gate":
                    limit = timebox.FILE_LIMIT_S if "Edit" in entry["matcher"] else timebox.LIMIT_S
                    self.assertLessEqual(limit, hook["timeout"] * 0.6, entry["matcher"])


if __name__ == "__main__":
    unittest.main()
