"""Autonomous Mode asks you to confirm. The question is always patched here: no test asks the Mac."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from orchestra_core import approvals, autonomous, confirm, gates  # noqa: E402
import test_autonomous  # noqa: E402


def answer(value: bool):
    return mock.patch.object(confirm, "ask", return_value=value)


class ConfirmTest(test_autonomous.Case):
    def refused(self, *args):
        """The message of the question a terminal command puts, answered no: nothing may change."""
        before = self.state()
        with answer(False) as ask:
            code, out = self.command(*args)
        self.assertEqual(code, 1, out)
        self.assertIn("not confirmed on this Mac", out)
        self.assertEqual(self.state(), before)
        ask.assert_called_once()
        return ask.call_args[0][0]

    def free(self, *args):
        with answer(False) as ask:
            self.terminal(*args)
        ask.assert_not_called()

    def test_turning_on(self):
        message = self.refused("on")
        self.assertIn("repository: repo", message)
        self.assertIn("release limit: $50", message)
        with answer(True):
            self.terminal("on")
        self.assertTrue(self.state().on)

    def test_the_repository_is_named_from_a_subfolder_and_a_worktree(self):
        inside = self.repo / "docs"
        inside.mkdir()
        linked = self.base / "linked"
        test_autonomous.git(self.repo, "worktree", "add", "-q", str(linked))
        for folder in (inside, linked):
            with self.subTest(folder=folder.name), answer(False) as ask:
                self.command("on", project=folder)
                self.assertIn("repository: repo\n", ask.call_args[0][0])

    def test_a_yes_that_cannot_be_used_here_asks_nothing_on_the_mac(self):
        ident, _ = self.asked("on")
        gates.approve(self.data, ident, "run", session="another", how="message")
        with answer(True) as ask:
            code, out = self.command("on", agent=True)
        self.assertEqual(code, 1, out)
        ask.assert_not_called()
        self.assertFalse(self.state().on)

    def test_unticking_and_raising_ask_and_the_rest_does_not(self):
        self.terminal("on")
        self.assertIn(autonomous.STOP_NAMES["merging"], self.refused("untick", "merging"))
        self.assertIn("$50 becomes $80", self.refused("limit", "80"))
        with answer(True):
            self.terminal("untick", "merging")
            self.terminal("limit", "80")
        self.free("tick", "merging")
        self.free("limit", "60")
        self.free("off")

    def test_a_yes_in_chat_is_kept_when_the_confirmation_is_refused(self):
        with answer(False) as ask:
            ident, out = self.asked("on")
        ask.assert_not_called()
        self.assertIn("Touch ID", out)
        self.say_yes(ident)
        with answer(False):
            code, out = self.command("on", agent=True)
        self.assertEqual(code, 1, out)
        self.assertFalse(self.state().on)
        with answer(True):
            code, out = self.command("on", agent=True)
        self.assertEqual(code, 0, out)
        self.assertTrue(self.state().on)
        self.assertFalse([g for g in approvals.open_grants(approvals.read(self.data)) if g.get("id") == ident])

    def test_a_change_made_while_waiting_is_refused(self):
        self.terminal("on")

        def meanwhile(message):
            autonomous.run(self.data, self.repo, "off", environ={})
            return True

        with mock.patch.object(confirm, "ask", side_effect=meanwhile):
            code, out = self.command("untick", "merging")
        self.assertEqual(code, 1, out)
        self.assertFalse(self.state().on)

    def test_what_takes_the_question(self):
        held = autonomous._HELD
        all_stops = autonomous.State(on=True, stops=autonomous.STOPS)
        values = self.values()
        self.assertTrue(autonomous._needs_confirm("on", held, all_stops, values))
        self.assertFalse(autonomous._needs_confirm("tick", held, all_stops, values))
        elsewhere = autonomous.State(on=True, stops=("spending",), lower=False)
        one_more = autonomous.State(on=True, stops=("spending", "merging"))
        asking = {**values, "gates.outward.mode": "ask"}
        self.assertTrue(autonomous._needs_confirm("tick", elsewhere, one_more, asking))
        self.assertFalse(autonomous._needs_confirm("tick", elsewhere, all_stops, asking))


if __name__ == "__main__":
    unittest.main()
