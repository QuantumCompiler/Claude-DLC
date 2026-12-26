"""Failures Orchestra carries past are said, and a damaged file does not turn gates off."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from orchestra_core import concurrency, gates, ledger, notices, plan_limit, routines  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.data, self.project = self.root / "data", self.root / "project"
        self.data.mkdir()
        self.project.mkdir()
        notices.found.clear()
        self.addCleanup(notices.found.clear)

    def ctx(self, run=None, **settings):
        return SimpleNamespace(settings={**cfg.load_defaults(), **settings}, data_dir=self.data, project=self.project,
                               session="s1", nested=False, run=run, payload={"cwd": str(self.project)})


class Notices(Base):
    def test_bad_warn_percents_are_a_settings_problem(self):
        for bad in (["0", "50"], ["90", "70"], ["x"], [], ["101"]):
            with self.assertRaises(cfg.SettingsError, msg=bad):
                cfg._check_type("gates.budget.warn_at", bad, ["70", "90"], "f")
        cfg._check_type("gates.budget.warn_at", ["50", "99"], ["70", "90"], "f")
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.budget.warn_at", "90,70")

    def test_an_edit_that_cannot_be_recorded_is_noted(self):
        (self.root / "file").write_text("")
        concurrency.note_edit(self.root / "file", self.project / "a", "s1", 15)
        self.assertIn("failed:note-edit", notices.found)

    def test_an_unreadable_plan_reading_is_unknown(self):
        self.assertIsNone(plan_limit.read_snapshot(self.data))  # no file: nothing to say
        self.assertEqual(notices.found, {})
        for bad in ("{", "[]", '{"five_hour": 1}', '{"five_hour": {"used_percentage": "9"}}'):
            notices.found.clear()
            (self.data / "plan-limits.json").write_text(bad)
            plan_limit.read_snapshot(self.data)
            self.assertIn("plan-limit-unknown", notices.found, bad)

    def test_the_hook_says_it_once_a_session(self):
        (self.data / "plan-limits.json").write_text("{")
        (self.data / "settings.json").write_text('{"gates.plan_limit.mode": "warn"}')
        env = {**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_PROJECT_DIR": str(self.project)}
        env.pop("ORCHESTRA_GATES", None)
        said = []
        for _ in range(2):
            done = subprocess.run([sys.executable, str(SCRIPTS / "hook.py"), "user-prompt"], env=env, text=True,
                                  input=json.dumps({"session_id": "quiet-1", "prompt": "hi", "cwd": str(self.project)}),
                                  capture_output=True, check=True)
            said.append("plan use is unknown" in done.stdout)
        self.assertEqual(said, [True, False])


class Merges(Base):
    def decide(self, command, mode, run=lambda args, cwd, timeout: None):
        ctx = self.ctx(run=run, **{"gates.mr.mode": mode})
        return gates.mr({"tool": "Bash", "input": {"command": command}}, ctx)

    def test_a_push_whose_branch_git_will_not_say_is_not_passed_quietly(self):
        for mode, action in (("ask", "ask"), ("enforce", "deny"), ("warn", "warn")):
            got = self.decide("git push", mode)
            self.assertEqual(got.action, action, mode)
            self.assertIn("git could not say", got.reason)
        self.assertIn("mr-branch-unknown", notices.found)

    def test_pushes_that_need_no_lookup_are_as_before(self):
        self.assertEqual(self.decide("git push origin topic", "ask").action, "allow")
        self.assertEqual(self.decide("git push", "ask", run=lambda a, c, t: "topic\n").action, "allow")

    def test_a_check_that_crashes_asks(self):
        ctx = self.ctx(**{"gates.mr.mode": "ask"})
        ctx.settings["gates.mr.device_checks_required"] = 5  # makes the decision itself raise
        got = gates.mr({"tool": "Bash", "input": {"command": "gh pr merge 3"}}, ctx)
        self.assertEqual(got.action, "ask")
        self.assertIn("merge check failed", got.reason)
        self.assertIn("failed:mr", notices.found)


class Damaged(Base):
    def test_rates(self):
        path = self.root / "rates.json"
        head = {"read_on": "x", "source": "x", "inference_geo_multiplier": 1, "web_search_per_1000": 1}
        for bad in (b"{", b"\xff\xfe", b"5", json.dumps({**head, "models": []}).encode(),
                    json.dumps({**head, "models": {"m": 1}}).encode()):
            path.write_bytes(bad)
            with self.assertRaises(ledger.LedgerError, msg=bad) as caught:
                ledger.load_rates(path)
            self.assertIn(str(path), str(caught.exception))

    def test_routines_and_the_gates_beside_them(self):
        folder = self.project / ".claude" / "orchestra" / "routines"
        folder.mkdir(parents=True)
        for name, bad in (("broken", b"= ="), ("binary", b"\xff\xfe")):
            (folder / f"{name}.toml").write_bytes(bad)
        for name in ("broken", "binary"):
            with self.assertRaises(routines.RoutineError) as caught:
                routines.load(name, self.project, self.data)
            self.assertIn(name, str(caught.exception))
        problems = " ".join(routines.check(self.project, self.data))
        self.assertIn("broken.toml", problems)
        self.assertIn("binary.toml", problems)
        with contextlib.redirect_stdout(io.StringIO()):
            got = gates.check({"tool": "Bash", "input": {"command": "git push --force"}}, self.ctx())
        self.assertIn(got.action, {"ask", "deny", "warn"})


if __name__ == "__main__":
    unittest.main()
