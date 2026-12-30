"""The three gates: Open pull requests, the budget per release with Autonomous Mode off, and the gates page."""

import argparse
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_nest import ROOT
from orchestra_core import gates, release_budget, settings


def bash(command):
    return {"tool": "Bash", "input": {"command": command}}


class OpenPullRequestsTest(unittest.TestCase):
    OPENS = ("gh pr create --fill", "gh -R o/r pr create", "glab mr create", "cd x && gh pr create",
             "gh api repos/o/r/pulls -f title=x -f head=b -f base=main", "gh api -X POST repos/o/r/pulls --input a.json",
             "curl -d @body.json https://api.github.com/repos/o/r/pulls",
             "curl -X POST https://gitlab.com/api/v4/projects/7/merge_requests")
    LOOKS = ("gh pr view 1", "gh pr list", "gh api repos/o/r/pulls", "gh api repos/o/r/pulls/1/comments -f body=x",
             "gh api -X GET repos/o/r/pulls -f state=open", "curl -f https://api.github.com/repos/o/r/pulls", "git push")

    def test_each_way_of_opening_one_is_seen_and_looking_is_not(self):
        for command in self.OPENS:
            self.assertTrue(gates._opens_pr(bash(command)), command)
        for command in self.LOOKS:
            self.assertFalse(gates._opens_pr(bash(command)), command)
        self.assertTrue(gates._opens_pr({"tool": "mcp__github__create_pull_request", "input": {}}))
        self.assertFalse(gates._opens_pr({"tool": "mcp__github__get_pull_request", "input": {}}))

    def test_off_by_default_and_asks_when_set(self):
        defaults = settings.load_defaults()
        self.assertEqual(defaults["gates.pr.mode"], "off")
        self.assertEqual(settings.CHOICES["gates.pr.mode"], ("off", "ask"))
        ctx = argparse.Namespace(settings=defaults, session="s", project=Path("."), data_dir=Path("."))
        self.assertEqual(gates.evaluate("pr", bash("gh pr create"), ctx).action, "allow")
        ctx.settings = {**defaults, "gates.pr.mode": "ask"}
        with mock.patch.object(gates, "_take_approval", return_value=False):
            self.assertEqual(gates.evaluate("pr", bash("gh pr create"), ctx).action, "ask")

    def test_a_project_may_only_make_it_stricter(self):
        self.assertTrue(settings._loosens("gates.pr.mode", "ask", "off"))
        self.assertFalse(settings._loosens("gates.pr.mode", "off", "ask"))


class BudgetPerReleaseTest(unittest.TestCase):
    def check(self, cap, at_limit, **more):
        folder = Path(tempfile.mkdtemp())
        ctx = argparse.Namespace(settings={**settings.load_defaults(), "gates.budget.release_cap_usd": cap, **more},
                                 data_dir=folder, project=folder, session="s", nested=False)
        found = {"at_limit": at_limit, "since": "", "limit_usd": cap, "release": None, "problem": "",
                 "unread": [], "counted_usd": "12"}
        with mock.patch.object(release_budget, "figures", return_value=found) as read, \
                mock.patch.object(gates, "_take_approval", return_value=False):
            return gates.release_check("a new stage", ctx), read

    def test_none_by_default_and_nothing_is_read(self):
        self.assertEqual(settings.load_defaults()["gates.budget.release_cap_usd"], 0)
        decision, read = self.check(0, True)
        self.assertEqual(decision.action, "allow")
        read.assert_not_called()

    def test_at_the_limit_the_user_is_asked_and_told_what_is_not_counted(self):
        decision, read = self.check(10, True)
        self.assertEqual(decision.action, "ask")
        self.assertIn("Not counted", decision.reason)
        self.assertEqual(read.call_args.args[2], 10)
        self.assertEqual(self.check(10, False)[0].action, "allow")

    def test_a_project_may_only_lower_it(self):
        key = "gates.budget.release_cap_usd"
        self.assertTrue(settings._loosens(key, 10, 0))
        self.assertTrue(settings._loosens(key, 10, 20))
        self.assertFalse(settings._loosens(key, 0, 10))


class GatesPageTest(unittest.TestCase):
    def test_three_up_front_and_every_other_gate_in_more(self):
        page = (ROOT / "app" / "src" / "views" / "Gates.tsx").read_text(encoding="utf-8")
        self.assertIn("const FRONT = ['budget', 'pr', 'mr']", page)
        self.assertIn("More gates · ${moreOn} on", page)
        groups = page.split("const GROUPS")[1].split("// Each gate")[0]
        for gate in settings.GATES:
            self.assertEqual(groups.count(f"'{gate}'"), 0 if gate in ("budget", "pr", "mr") else 1, gate)


if __name__ == "__main__":
    unittest.main()
