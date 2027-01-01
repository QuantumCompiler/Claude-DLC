"""Ticket 168: Autonomous Mode's words on avoiding needless stops, and the hints on stops a command's form caused."""

import subprocess
import threading
import time
import unittest
from unittest import mock

from test_autonomous import gates, git
from test_routine_steps import Routine
from orchestra_core import autonomous, hints

MARK = "the form of the command kept it from being checked"


class Guidance(Routine):
    def setUp(self):
        super().setUp()
        self.folder(self.repo / "node_modules")
        git(self.repo, "push", "-q", "origin", "main:merged")
        git(self.repo, "switch", "-q", "-c", "open")
        (self.repo / "a.txt").write_text("more\n")
        self.commit("not in main")
        git(self.repo, "push", "-q", "origin", "open")
        git(self.repo, "switch", "-q", "main")

    def decision(self, command, gate="destructive"):
        return gates.evaluate(gate, {"tool": "Bash", "input": {"command": command}}, self.ctx())

    def hinted(self, command, *words, gate="destructive"):
        with self.subTest(command):
            found = self.decision(command, gate)
            self.assertEqual(found.action, "ask", found.reason)
            self.assertIn(MARK, found.reason)
            for one in words:
                self.assertIn(one, found.reason)
            self.assertNotIn("approv", found.reason.lower())

    def plain(self, *commands, gate="destructive"):
        for command in commands:
            with self.subTest(command):
                self.assertNotIn(MARK, self.decision(command, gate).reason)

    def advance_main(self):
        """origin's main moves on in another clone, so this repository has not fetched its newest commit."""
        other = self.base / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], check=True, capture_output=True)
        (other / "b.txt").write_text("b\n")
        git(other, "add", "-A")
        git(other, "commit", "-qm", "elsewhere")
        git(other, "push", "-q", "origin", "main")


class Words(Guidance):
    def test_sessions_are_told_only_while_the_mode_is_on(self):
        self.assertEqual(autonomous.choice_rule(self.data, self.repo), "")
        self.terminal("on")
        rule = autonomous.choice_rule(self.data, self.repo)
        for words in ("each as a call of its own", "literal full paths and names",
                      "Fetch before deleting a merged branch", "write new files rather than overwrite"):
            self.assertIn(words, rule)


class Hints(Guidance):
    def test_several_steps(self):
        self.terminal("on")
        self.hinted("rm -rf node_modules && ls", hints.SEVERAL)
        self.hinted("git fetch && git push origin --delete merged", hints.SEVERAL)
        self.hinted("cd .; rm -rf node_modules", hints.SEVERAL)

    def test_a_variable_for_the_folder(self):
        self.terminal("on")
        self.hinted('git -C "$R" push origin --delete merged', hints.VARIABLE)
        self.hinted('cd "$R" && git push origin --delete merged', hints.VARIABLE)
        self.hinted('cd "$R" && gh pr create --fill', hints.VARIABLE, gate="outward")

    def test_main_not_fetched(self):
        self.terminal("on")
        self.advance_main()
        self.hinted("git push origin --delete merged", hints.FETCH)

    def test_a_merge_among_other_steps_or_in_an_unread_folder(self):
        self.terminal("on", "--stops", "none")
        self.hinted("git push && gh pr merge 5", hints.SEVERAL, gate="mr")
        self.hinted('cd "$R" && gh pr merge 5', hints.VARIABLE, gate="mr")

    def test_none_for_what_needs_the_user_anyway(self):
        self.terminal("on")
        self.plain("git push origin --delete open && ls", "git push origin --delete main && ls",
                   "git push -f origin main", "git push -f origin --delete merged && ls",
                   "rm -rf a.txt && ls", "rm -rf node_modules && rm a.txt", "rm -rf node_modules && npm publish",
                   'rm -rf "$D"', 'rm -rf "$D/node_modules"', 'rm -rf "$HOME/node_modules"', 'git -C "$R" push origin --delete open', 'git worktree remove --force "$W"')
        self.plain("npm publish", 'cd "$R" && gh issue comment 1 --body x',
                   'cd "$R" && gh pr create --repo someone/else --fill', gate="outward")

    def test_a_spent_budget_gives_no_hint_and_the_same_decision(self):
        self.terminal("on")
        command = "rm -rf node_modules && ls"
        before = self.decision(command)
        self.assertIn(MARK, before.reason)
        with mock.patch.object(hints, "BUDGET_S", 0):
            after = self.decision(command)
        self.assertNotIn(MARK, after.reason)
        self.assertEqual((after.action, after.gate, after.id, after.covers),
                         (before.action, before.gate, before.id, before.covers))

    def test_a_check_that_hangs_is_not_waited_for(self):
        self.terminal("on")
        release = threading.Event()
        self.addCleanup(release.set)
        with mock.patch.object(hints, "BUDGET_S", 0.2), \
                mock.patch.object(hints, "_passes", lambda *a: release.wait(30) and None):
            started = time.monotonic()
            said = hints.destructive("rm -rf node_modules && ls", self.ctx())
        self.assertEqual(said, "")
        self.assertLess(time.monotonic() - started, 5)

    def test_none_for_a_merge_that_is_not_plain(self):
        self.terminal("on", "--stops", "none")
        self.plain("git push && gh pr merge 5 --admin", "gh pr merge 5 --auto", "(gh pr merge 5)", gate="mr")

    def test_none_for_a_block(self):
        self.save(**{"gates.destructive.mode": "enforce"})
        self.terminal("on")
        self.assertEqual(self.decision("rm -rf node_modules && ls").action, "deny")
        self.plain("rm -rf node_modules && ls")

    def test_none_outside_the_mode(self):
        self.assertEqual(self.decision("rm -rf node_modules && ls").action, "ask")
        self.plain("rm -rf node_modules && ls", 'rm -rf "$D/node_modules"')
        self.plain('cd "$R" && gh pr create --fill', gate="outward")


class Unchanged(Guidance):
    """What each gate decided before the hints, written from the code as it was."""

    def test_the_same_decisions(self):
        self.terminal("on")
        cannot, posts = "cannot be undone", "the call posts to an outside service"
        table = (("destructive", "ls", "allow", ""),
                 ("destructive", "rm -rf node_modules", "warn", cannot),
                 ("destructive", "rm -rf node_modules && ls", "ask", cannot),
                 ("destructive", 'rm -rf "$D/node_modules"', "ask", cannot),
                 ("destructive", "git push origin --delete merged", "warn", cannot),
                 ("destructive", "git fetch && git push origin --delete merged", "ask", cannot),
                 ("destructive", "git push origin --delete open", "ask", cannot),
                 ("destructive", "git push -f origin main", "ask", cannot),
                 ("outward", "git push origin main", "allow", ""),
                 ("outward", "gh pr create --fill", "allow", ""),
                 ("outward", 'cd "$R" && gh pr create --fill', "ask", posts),
                 ("outward", "npm publish", "ask", "the call publishes something"))
        for gate, command, action, said in table:
            with self.subTest((gate, command)):
                found = self.decision(command, gate)
                self.assertEqual((found.action, found.gate), (action, gate), found.reason)
                self.assertIn(said, found.reason)

    def test_the_same_call_ids(self):
        self.terminal("on")
        self.assertEqual(self.decision("rm -rf node_modules && ls").id,
                         gates._ident("destructive", "rm -rf node_modules"))
        command = 'cd "$R" && gh pr create --fill'
        self.assertEqual(self.decision(command, "outward").id, gates._ident("outward", "gh pr create --fill"))


if __name__ == "__main__":
    unittest.main()
