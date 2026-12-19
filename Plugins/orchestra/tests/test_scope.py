import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import gates, scope  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class FakeGit:
    """numstat: the text `git diff --numstat` prints; untracked: the paths `git ls-files --others` prints."""

    def __init__(self, numstat="", untracked=()):
        self.numstat, self.untracked, self.calls = numstat, list(untracked), []

    def __call__(self, root, *args):
        self.calls.append(args)
        if args[0] == "diff":
            return self.numstat
        if args[0] == "ls-files":
            return "".join(f"{p}\0" for p in self.untracked)
        raise RuntimeError(f"unexpected git {args}")


class ScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.data, self.project = root / "data", root / "project"
        self.data.mkdir()
        self.project.mkdir()
        self.state = {"kind": "build", "project": str(self.project), "session": "s1", "run_id": "r1", "checks": [],
                      "rounds": 0, "area": ["a.py"], "area_new": ["new.py"]}

    def settings(self, **over):
        return {**cfg.load_defaults(), **over}

    def run_stage(self, files, settings, git=None):
        def fail():
            raise AssertionError("no files expected")
        return scope.after_stage(self.state, settings, self.data, (lambda: files) if files is not None else fail,
                                 git or FakeGit())

    def log(self, name="log.jsonl"):
        return gates.read_lines(self.data / "gates" / name)

    def test_the_declared_area_and_new_files_do_not_count(self):
        found = scope.measure(self.state, ["a.py", "new.py", "b.py"], self.settings(), FakeGit())
        self.assertEqual((found["extra"], found["over"]), (["b.py"], False))

    def test_under_the_limits_it_says_and_records_nothing(self):
        self.assertIsNone(self.run_stage(["a.py", "x.py", "y.py", "z.py"], self.settings()))
        self.assertFalse(self.state["scope"]["over"])
        self.assertIsNone(scope.report_line(self.state))
        self.assertEqual(self.log(), [])

    def test_warn_records_the_decision_and_adds_a_report_line(self):
        files = ["a.py", "b.py", "c.py", "d.py", "e.py"]
        git = FakeGit("3\t2\ta.py\n-\t-\tlogo.png\n")
        self.assertIsNone(self.run_stage(files, self.settings(), git))
        self.assertEqual(scope.report_line(self.state),
                         "Scope: 4 files outside the declared area: b.py, c.py, d.py, e.py; 5 lines changed")
        entry = self.log()[0]
        self.assertEqual((entry["gate"], entry["action"], entry["run"]), ("scope", "warn", "r1"))
        self.assertIn("4 files outside the declared area", entry["reason"])

    def test_a_line_limit_counts_numstat_and_new_files(self):
        (self.project / "x.txt").write_text("1\n2\n3\n4")
        git = FakeGit("3\t2\ta.py\n-\t-\tlogo.png\n", untracked=["x.txt"])
        found = scope.measure(self.state, ["a.py", "logo.png", "x.txt"], self.settings(), git)
        self.assertEqual(found["lines"], 9)
        self.assertFalse(found["over"])
        over = scope.measure(self.state, ["a.py", "logo.png", "x.txt"],
                             self.settings(**{"gates.scope.max_changed_lines": 8}), git)
        self.assertTrue(over["over"])
        self.assertTrue(scope.measure(self.state, ["a.py"], self.settings(**{"gates.scope.max_changed_lines": 9}),
                                      FakeGit("9\t1\ta.py\n"))["over"])
        self.assertFalse(scope.measure(self.state, ["a.py"], self.settings(**{"gates.scope.max_changed_lines": 10}),
                                       FakeGit("9\t1\ta.py\n"))["over"])

    def test_stop_finishes_with_a_scope_outcome(self):
        files = ["b.py", "c.py", "d.py", "e.py"]
        for mode in ("ask", "enforce"):
            outcome = self.run_stage(files, self.settings(**{"gates.scope.mode": mode, "gates.scope.at_limit": "stop"}))
            self.assertTrue(outcome.startswith("scope: 4 files outside the declared area"), outcome)
            self.assertNotIn("Ask the user", outcome)
        self.assertEqual({e["action"] for e in self.log()}, {"deny"})

    def test_ask_stops_too_and_queues_an_approval_id(self):
        files = ["b.py", "c.py", "d.py", "e.py"]
        outcome = self.run_stage(files, self.settings(**{"gates.scope.mode": "ask"}))
        self.assertTrue(outcome.startswith("scope: "))
        self.assertIn("Ask the user whether to raise", outcome)
        queued = self.log("queue.jsonl")[0]
        self.assertEqual(queued["action"], "ask")
        self.assertIn(f"gate call {queued['id']}", outcome)
        self.assertEqual(queued["options"], scope.OPTIONS)
        self.assertIn("A yes does not resume this run", outcome)
        self.assertIn("start the run again", outcome)

    def test_a_run_over_a_line_limit_stops_in_stop_mode(self):
        settings = self.settings(**{"gates.scope.mode": "enforce", "gates.scope.at_limit": "stop",
                                    "gates.scope.max_changed_lines": 5})
        outcome = self.run_stage(["a.py"], settings, FakeGit("4\t4\ta.py\n"))
        self.assertIn("more than 5 lines changed", outcome)

    def test_off_and_a_port_run_do_nothing(self):
        self.assertIsNone(self.run_stage(None, self.settings(**{"gates.scope.mode": "off"})))
        del self.state["area"]
        self.assertIsNone(self.run_stage(None, self.settings(**{"gates.scope.mode": "ask"})))

    def test_an_error_only_logs(self):
        def broken():
            raise RuntimeError("git is gone")
        self.assertIsNone(scope.after_stage(self.state, self.settings(), self.data, broken, FakeGit()))
        self.assertIn("git is gone", (self.data / "hook-errors.log").read_text())
        self.assertIsNone(scope.after_stage(self.state, self.settings(), self.data, lambda: ["b.py", "c.py", "d.py", "e.py"],
                                            mock.Mock(side_effect=RuntimeError("no git"))))

    def test_the_engine_finishes_the_run_after_a_draft(self):
        state = {**self.state, "pending_agent": {"mode": "draft"}, "done": False}
        settings = self.settings(**{"gates.scope.mode": "enforce", "gates.scope.at_limit": "stop"})
        with mock.patch.object(pb, "changed_files", return_value=["b.py", "c.py", "d.py", "e.py"]), \
                mock.patch.object(scope, "default_git", FakeGit()):
            pb.complete_agent(state, "done", self.data, settings=settings)
        self.assertTrue(state["done"])
        self.assertTrue(state["outcome"].startswith("scope: "))
        self.assertEqual(state["next"], {"report": True})

    def test_the_engine_goes_on_when_warning_or_without_settings(self):
        for settings in (self.settings(), None):
            state = {**self.state, "pending_agent": {"mode": "fix"}, "done": False}
            with mock.patch.object(pb, "changed_files", return_value=["b.py", "c.py", "d.py", "e.py"]), \
                    mock.patch.object(scope, "default_git", FakeGit()):
                pb.complete_agent(state, "done", self.data, settings=settings)
            self.assertFalse(state["done"])
            self.assertEqual(state["next"], {"check": True})


if __name__ == "__main__":
    unittest.main()
