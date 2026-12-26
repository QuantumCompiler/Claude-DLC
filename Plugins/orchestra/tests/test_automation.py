import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import orchestra  # noqa: E402
from orchestra_core import automation as au  # noqa: E402
from orchestra_core import gates  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

# 2026-12-21 is a Monday.
MON = datetime(2026, 12, 21)


def at(day_offset=0, hour=0, minute=0):
    return MON + timedelta(days=day_offset, hours=hour, minutes=minute)


def check(now, **fields):
    return au.automation_check({f"gates.automation.{k}": v for k, v in fields.items()}, now)


# every minute of the day
ALWAYS_QUIET = ["00:00-23:59", "23:59-00:00"]

from orchestra_core import provenance  # noqa: E402

provenance.refusal = lambda how: None  # a test is not the user's session; test_provenance covers the check



class CheckTest(unittest.TestCase):
    def test_no_settings_means_always_allowed(self):
        self.assertIsNone(check(at(5, 3)))
        self.assertIsNone(check(at(0, 12), windows=[], quiet_hours=[], weekdays_only=False))

    def test_a_window_with_days_and_times(self):
        windows = ["Mon-Fri 08:00-22:00"]
        self.assertIsNone(check(at(0, 10), windows=windows))
        self.assertIsNone(check(at(4, 21, 59), windows=windows))
        late = check(at(0, 23), windows=windows)
        self.assertIn("Mon-Fri 08:00-22:00", late)
        self.assertIn("Tue 08:00", late)
        self.assertIn("Mon 08:00", check(at(5, 10), windows=windows))  # Saturday waits for Monday

    def test_day_lists(self):
        self.assertEqual(au.parse_days("Mon-Fri"), {0, 1, 2, 3, 4})
        self.assertEqual(au.parse_days("Sat,Sun"), {5, 6})
        self.assertEqual(au.parse_days("Mon"), {0})
        self.assertEqual(au.parse_days("Fri-Mon"), {4, 5, 6, 0})
        self.assertIsNone(check(at(5, 3), windows=["Sat,Sun"]))
        self.assertIsNotNone(check(at(0, 3), windows=["Sat,Sun"]))
        self.assertIsNone(check(at(0, 3), windows=["Mon"]))

    def test_a_window_may_cross_midnight(self):
        windows = ["Fri 22:00-06:00"]
        self.assertIsNone(check(at(4, 23), windows=windows))
        self.assertIsNone(check(at(5, 3), windows=windows))  # Saturday 03:00 belongs to Friday's window
        self.assertIsNotNone(check(at(5, 7), windows=windows))
        self.assertIsNotNone(check(at(4, 3), windows=windows))  # Friday 03:00 belongs to Thursday's

    def test_quiet_hours_cross_midnight_and_win_over_windows(self):
        quiet = ["22:00-07:00"]
        for now in (at(0, 23), at(1, 6, 30), at(1, 0)):
            why = check(now, quiet_hours=quiet)
            self.assertIn("quiet hours 22:00-07:00", why)
        self.assertIn("Tue 07:00", check(at(0, 23), quiet_hours=quiet))
        self.assertIsNone(check(at(0, 12), quiet_hours=quiet))
        both = check(at(0, 23), windows=["Mon-Fri 00:00-23:59"], quiet_hours=quiet)
        self.assertIn("quiet hours", both)

    def test_weekdays_only(self):
        self.assertIsNone(check(at(4, 12), weekdays_only=True))
        why = check(at(5, 12), weekdays_only=True)
        self.assertIn("weekdays_only", why)
        self.assertIn("Mon 00:00", why)

    def test_bad_entries_are_reported_and_mean_no_restriction(self):
        problems = []
        settings = {"gates.automation.windows": ["whenever", "Funday 08:00-09:00", "Mon 25:00-26:00", "Mon 08:00-08:00"],
                    "gates.automation.quiet_hours": ["late"]}
        self.assertIsNone(au.automation_check(settings, at(0, 3), problems=problems))
        self.assertEqual(len(problems), 5)
        problems = []
        settings = {"gates.automation.windows": ["nonsense", "Mon-Fri 08:00-22:00"]}
        self.assertIsNotNone(au.automation_check(settings, at(0, 23), problems=problems))  # the good entry still counts
        self.assertEqual(len(problems), 1)

    def test_a_problem_is_reported_once(self):
        au._REPORTED.clear()
        problems = ["gates.automation.windows: 'x' is not a time range; that entry is ignored"]
        self.assertEqual(au.new_problems(problems), problems)
        self.assertEqual(au.new_problems(problems), [])

    def test_the_clock_is_read_in_the_given_zone(self):
        west = timezone(timedelta(hours=-8))
        utc_noon = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)  # 07:00 in the west
        self.assertIsNotNone(au.automation_check({"gates.automation.windows": ["Mon 08:00-22:00"]}, utc_noon, west))
        self.assertIsNone(au.automation_check({"gates.automation.windows": ["Mon 08:00-22:00"]}, utc_noon, timezone.utc))

    def test_applies_to_and_stage_agents(self):
        self.assertTrue(au.applies({}, "agent"))
        self.assertFalse(au.applies({"gates.automation.applies_to": ["engine"]}, "agent"))
        self.assertTrue(au.is_stage_agent("foundry:implementer"))
        self.assertTrue(au.is_stage_agent("charter:scribe"))
        self.assertTrue(au.is_stage_agent("orchestra:inventory"))
        self.assertFalse(au.is_stage_agent("Explore"))
        self.assertFalse(au.is_stage_agent(None))


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.data = self.root / "data"
        self.data.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def ctx(self, now=None, **settings):
        values = {**cfg.load_defaults(), "gates.automation.quiet_hours": ALWAYS_QUIET, **settings}
        return SimpleNamespace(settings=values, data_dir=self.data, project=self.project, session="s1", nested=False,
                               now=now or at(0, 12))

    def agent(self, kind):
        return {"tool": "Agent", "input": {"subagent_type": kind, "prompt": "x"}}

    def test_modes_for_a_stage_agent(self):
        for mode, action in (("off", "allow"), ("warn", "warn"), ("ask", "ask"), ("enforce", "deny")):
            d = gates.evaluate("automation", self.agent("foundry:implementer"), self.ctx(**{"gates.automation.mode": mode}))
            self.assertEqual(d.action, action, mode)
        self.assertIn("quiet hours", gates.evaluate("automation", self.agent("foundry:x"), self.ctx()).reason)

    def test_an_interactive_agent_and_other_tools_are_not_held_back(self):
        ctx = self.ctx(**{"gates.automation.mode": "enforce"})
        self.assertEqual(gates.evaluate("automation", self.agent("Explore"), ctx).action, "allow")
        self.assertEqual(gates.evaluate("automation", {"tool": "Bash", "input": {"command": "ls"}}, ctx).action, "allow")
        agent_off = self.ctx(**{"gates.automation.mode": "enforce", "gates.automation.applies_to": ["engine"]})
        self.assertEqual(gates.evaluate("automation", self.agent("foundry:x"), agent_off).action, "allow")

    def test_open_hours_allow(self):
        ctx = self.ctx(**{"gates.automation.mode": "enforce", "gates.automation.quiet_hours": ["22:00-07:00"]})
        self.assertEqual(gates.evaluate("automation", self.agent("foundry:x"), ctx).action, "allow")

    def test_a_recorded_yes_lets_the_agent_through(self):
        ctx = self.ctx(**{"gates.automation.mode": "ask"})
        d = gates.evaluate("automation", self.agent("foundry:x"), ctx)
        gates.approve(self.data, d.id)
        self.assertEqual(gates.evaluate("automation", self.agent("foundry:x"), ctx).action, "allow")


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.data = self.root / "data"
        self.data.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def settings(self, **values):
        (self.data / "settings.json").write_text(json.dumps(values))

    def run_hook(self, kind, subagent):
        payload = {"session_id": "s1", "cwd": str(self.project), "tool_name": "Agent",
                   "tool_input": {"subagent_type": subagent, "prompt": "x"}}
        env = {k: v for k, v in os.environ.items() if not k.startswith("ORCHESTRA")}
        env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_PROJECT_DIR=str(self.project),
                   ORCHESTRA_MACHINE_DIR=str(self.root / "machine"))
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), kind], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, cwd=self.tmp.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.data / "hook-errors.log").exists())
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else None

    def test_the_hook_is_registered_on_agent(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PreToolUse"]
        found = [h["matcher"] for h in hooks for x in h["hooks"] if "pre-automation" in x["args"]]
        self.assertEqual(found, ["Agent"])

    def test_enforce_denies_a_stage_agent_and_logs(self):
        self.settings(**{"gates.automation.mode": "enforce", "gates.automation.quiet_hours": ALWAYS_QUIET})
        out = self.run_hook("pre-automation", "foundry:implementer")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("quiet hours", out["permissionDecisionReason"])
        log = [json.loads(line) for line in (self.data / "gates" / "log.jsonl").read_text().splitlines()]
        self.assertEqual((log[-1]["gate"], log[-1]["action"]), ("automation", "deny"))

    def test_warn_logs_and_lets_it_go(self):
        self.settings(**{"gates.automation.quiet_hours": ALWAYS_QUIET})
        self.assertIsNone(self.run_hook("pre-automation", "foundry:implementer"))
        log = [json.loads(line) for line in (self.data / "gates" / "log.jsonl").read_text().splitlines()]
        self.assertEqual(log[-1]["action"], "warn")

    def test_an_interactive_agent_and_an_open_clock_pass(self):
        self.settings(**{"gates.automation.mode": "enforce", "gates.automation.quiet_hours": ALWAYS_QUIET})
        self.assertIsNone(self.run_hook("pre-automation", "Explore"))
        self.settings(**{"gates.automation.mode": "enforce"})
        self.assertIsNone(self.run_hook("pre-automation", "foundry:implementer"))


class RunStartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.data = self.root / "data"
        self.data.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        self.args = SimpleNamespace(rest=["--pack", "foundry:implement"], data=str(self.data),
                                    project=str(self.project), session="s1")
        au._REPORTED.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def settings(self, **values):
        (self.data / "settings.json").write_text(json.dumps(values))

    def run_start(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = orchestra.cmd_run_start(self.args)
        return code, out.getvalue()

    def test_enforce_refuses_a_run_outside_its_hours(self):
        self.settings(**{"gates.automation.mode": "enforce", "gates.automation.quiet_hours": ALWAYS_QUIET})
        code, text = self.run_start()
        self.assertEqual(code, 1)
        self.assertIn("automation gate stopped it", text)
        self.assertIn("quiet hours", text)

    def test_ask_names_the_approval_and_a_yes_lets_it_start(self):
        self.settings(**{"gates.automation.mode": "ask", "gates.automation.quiet_hours": ALWAYS_QUIET})
        code, text = self.run_start()
        self.assertEqual(code, 1)
        ident = gates._ident("automation", "run")
        self.assertIn(f"approve {ident}", text)
        gates.approve(self.data, ident)
        values = cfg.load(self.data, self.project)["values"]
        self.assertIsNone(orchestra._automation_stop(self.args, self.data, values))

    def test_warn_prints_the_reason_and_goes_on(self):
        self.settings(**{"gates.automation.quiet_hours": ALWAYS_QUIET})
        values = cfg.load(self.data, self.project)["values"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertIsNone(orchestra._automation_stop(self.args, self.data, values))
        self.assertIn("The run goes on", out.getvalue())

    def test_engine_left_out_of_applies_to_is_not_checked(self):
        self.settings(**{"gates.automation.mode": "enforce", "gates.automation.quiet_hours": ALWAYS_QUIET,
                         "gates.automation.applies_to": ["agent"]})
        values = cfg.load(self.data, self.project)["values"]
        self.assertIsNone(orchestra._automation_stop(self.args, self.data, values))


if __name__ == "__main__":
    unittest.main()
