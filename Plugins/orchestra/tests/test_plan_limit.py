"""The Plan-limit gate (orchestra_core/plan_limit.py): levels, notices, the Agent hook and the engine's stop."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import gates, plan_limit  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

NOW = 1_000_000.0
HOOK = ROOT / "scripts" / "hook.py"


def snap(five=None, week=None, captured=NOW - 60, resets=NOW + 4800):
    out = {"captured_at": captured}
    if five is not None:
        out["five_hour"] = {"used_percentage": five, "resets_at": resets}
    if week is not None:
        out["seven_day"] = {"used_percentage": week, "resets_at": resets + 86400}
    return out

from orchestra_core import provenance  # noqa: E402

provenance.refusal = lambda how: None  # a test is not the user's session; test_provenance covers the check



class StateTest(unittest.TestCase):
    def settings(self, **more):
        return {**cfg.load_defaults(), **more}

    def level(self, percent, **more):
        return plan_limit.plan_limit_state(self.settings(**more), snap(five=percent), NOW)["five_hour"]["level"]

    def test_levels_at_the_edges(self):
        self.assertEqual([self.level(p) for p in (0, 79, 79.9, 80, 94, 95, 100)],
                         ["ok", "ok", "ok", "warn", "warn", "stop", "stop"])

    def test_each_window_has_its_own_pair(self):
        state = plan_limit.plan_limit_state(self.settings(**{"gates.plan_limit.weekly_warn": 50}),
                                            snap(five=60, week=60), NOW)
        self.assertEqual((state["five_hour"]["level"], state["seven_day"]["level"]), ("ok", "warn"))
        self.assertEqual(state["five_hour"]["percent"], 60)
        self.assertEqual(state["five_hour"]["resets_at"], NOW + 4800)

    def test_no_snapshot_or_window_is_no_decision(self):
        s = self.settings()
        self.assertEqual(plan_limit.plan_limit_state(s, None, NOW), {})
        self.assertEqual(plan_limit.plan_limit_state(s, {"captured_at": NOW}, NOW), {})
        self.assertEqual(plan_limit.plan_limit_state(s, {"captured_at": NOW, "five_hour": "x",
                                                         "seven_day": {"used_percentage": "a"}}, NOW), {})
        self.assertEqual(list(plan_limit.plan_limit_state(s, snap(week=99), NOW)), ["seven_day"])

    def test_a_stale_reading_is_not_used(self):
        old = snap(five=99, captured=NOW - 16 * 60)
        state = plan_limit.plan_limit_state(self.settings(), old, NOW)
        self.assertEqual((state["five_hour"]["level"], state["five_hour"]["stale"]), ("ok", True))
        self.assertFalse(plan_limit.fresh(state))
        edge = plan_limit.plan_limit_state(self.settings(), snap(five=99, captured=NOW - 15 * 60), NOW)
        self.assertEqual((edge["five_hour"]["level"], edge["five_hour"]["stale"]), ("stop", False))
        longer = plan_limit.plan_limit_state(self.settings(**{"gates.plan_limit.stale_minutes": 30}), old, NOW)
        self.assertEqual(longer["five_hour"]["level"], "stop")
        missing = plan_limit.plan_limit_state(self.settings(), {"five_hour": snap(five=99)["five_hour"]}, NOW)
        self.assertTrue(missing["five_hour"]["stale"])

    def test_a_window_past_its_reset_is_ok(self):
        state = plan_limit.plan_limit_state(self.settings(), snap(five=99, resets=NOW - 1), NOW)
        self.assertEqual(state["five_hour"]["level"], "ok")
        self.assertEqual(plan_limit.plan_limit_state(self.settings(), snap(five=99, resets=NOW), NOW)
                         ["five_hour"]["level"], "ok")

    def test_a_bad_pair_is_reported_and_the_defaults_used_for_that_pair(self):
        for warn, stop in ((90, 80), (0, 95), (80, 101), ("80", 95), (True, 95), (80.5, 95)):
            s = self.settings(**{"gates.plan_limit.five_hour_warn": warn, "gates.plan_limit.five_hour_stop": stop,
                                 "gates.plan_limit.weekly_warn": 50, "gates.plan_limit.weekly_stop": 60})
            limits, problems = plan_limit.thresholds(s)
            self.assertEqual(limits, {"five_hour": (80, 95), "seven_day": (50, 60)}, (warn, stop))
            self.assertEqual(len(problems), 1, (warn, stop))
        state = plan_limit.plan_limit_state(self.settings(**{"gates.plan_limit.five_hour_warn": 90,
                                                             "gates.plan_limit.five_hour_stop": 80}),
                                            snap(five=85), NOW)
        self.assertEqual(state["five_hour"]["level"], "warn")
        self.assertEqual(plan_limit.thresholds(self.settings())[1], [])
        # stop equal to warn is a valid pair
        s = self.settings(**{"gates.plan_limit.five_hour_warn": 70, "gates.plan_limit.five_hour_stop": 70})
        self.assertEqual(plan_limit.plan_limit_state(s, snap(five=70), NOW)["five_hour"]["level"], "stop")

    def test_the_message_names_both_windows(self):
        state = plan_limit.plan_limit_state(self.settings(), snap(five=85, week=40), NOW)
        self.assertEqual(plan_limit.message(state, NOW),
                         "Plan limit: 5-hour window at 85% (resets in 1h 20m); weekly at 40%.")


class GateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.data.mkdir()
        self.project = Path(tmp.name) / "project"
        self.project.mkdir()

    def ctx(self, snapshot=None, **settings):
        return SimpleNamespace(settings={**cfg.load_defaults(), **settings}, data_dir=self.data, project=self.project,
                               session="s1", nested=False, now_ts=NOW, plan_snapshot=snapshot)

    def agent(self, sub="foundry:implement"):
        return {"tool": "Agent", "input": {"subagent_type": sub}}

    def queue(self):
        return gates.read_lines(self.data / "gates" / "queue.jsonl")

    def test_notice_once_per_window_and_level(self):
        ctx = self.ctx()
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=70)), [])
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=85)), [("five_hour", "warn")])
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=88)), [])
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=96)), [("five_hour", "stop")])
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=97)), [])
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=85)), [])  # a drop back, then the same level again
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=96)), [])
        # the other window has its own
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=96, week=81)), [("seven_day", "warn")])
        entries = self.queue()
        self.assertEqual([(e["gate"], e["action"], e["window"], e["level"]) for e in entries],
                         [("plan_limit", "warn", "five_hour", "warn"), ("plan_limit", "warn", "five_hour", "stop"),
                          ("plan_limit", "warn", "seven_day", "warn")])

    def test_a_new_reset_time_starts_again(self):
        ctx = self.ctx()
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=85)), [("five_hour", "warn")])
        later = NOW + 6 * 3600
        self.assertEqual(plan_limit.observe(ctx, later, snap(five=85, captured=later, resets=later + 100)),
                         [("five_hour", "warn")])

    def test_a_jump_straight_to_stop_does_not_warn_afterwards(self):
        ctx = self.ctx()
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=99)), [("five_hour", "stop")])
        self.assertEqual(plan_limit.observe(ctx, NOW, snap(five=85)), [])

    def test_no_notice_when_off_stale_or_reset(self):
        self.assertEqual(plan_limit.observe(self.ctx(**{"gates.plan_limit.mode": "off"}), NOW, snap(five=99)), [])
        self.assertEqual(plan_limit.observe(self.ctx(), NOW, snap(five=99, captured=NOW - 3600)), [])
        self.assertEqual(plan_limit.observe(self.ctx(), NOW, snap(five=99, resets=NOW - 5)), [])
        self.assertEqual(plan_limit.observe(self.ctx(), NOW, None), [])
        self.assertEqual(self.queue(), [])
        self.assertEqual(plan_limit.take_pending(self.data), "")

    def test_the_context_goes_once_to_the_next_prompt_and_only_for_a_new_level(self):
        ctx = self.ctx()
        self.assertEqual(plan_limit.take_pending(self.data), "")
        plan_limit.observe(ctx, NOW, snap(five=85, week=40))
        self.assertEqual(plan_limit.take_pending(self.data),
                         "Plan limit: 5-hour window at 85% (resets in 1h 20m); weekly at 40%.")
        self.assertEqual(plan_limit.take_pending(self.data), "")
        plan_limit.observe(ctx, NOW, snap(five=86, week=40))
        self.assertEqual(plan_limit.take_pending(self.data), "")

    def test_observe_never_raises(self):
        broken = SimpleNamespace(settings={"gates.plan_limit.mode": "warn"}, data_dir=self.data / "missing" / "x",
                                 project="p", session="s")
        with mock.patch.object(gates, "_locked_state", side_effect=OSError("disk")):
            self.assertEqual(plan_limit.observe(broken, NOW, snap(five=99)), [])
            self.assertEqual(plan_limit.take_pending(self.data), "")

    def test_agent_call_at_stop_asks_and_a_yes_lets_one_call_through(self):
        ctx = self.ctx(snap(five=96), **{"gates.plan_limit.mode": "ask"})
        decision = gates.evaluate("plan_limit", self.agent(), ctx)
        self.assertEqual((decision.action, decision.gate), ("ask", "plan_limit"))
        self.assertTrue(decision.id)
        self.assertIn("5-hour window is at 96%", decision.reason)
        self.assertIn("reset", decision.reason)
        self.assertEqual(gates.evaluate("plan_limit", self.agent(), ctx).action, "ask")
        gates.approve(self.data, decision.id)
        self.assertEqual(gates.evaluate("plan_limit", self.agent(), ctx).action, "allow")
        self.assertEqual(gates.evaluate("plan_limit", self.agent(), ctx).action, "ask")

    def test_every_at_stop_choice_asks_at_the_hook(self):
        for choice in ("ask", "finish_stage", "stop"):
            ctx = self.ctx(snap(week=99), **{"gates.plan_limit.mode": "ask", "gates.plan_limit.at_stop": choice})
            self.assertEqual(gates.evaluate("plan_limit", self.agent("charter:run"), ctx).action, "ask", choice)

    def test_only_stage_agents_are_stopped_unless_enforce(self):
        helper = self.agent("general-purpose")
        ask = self.ctx(snap(five=99), **{"gates.plan_limit.mode": "ask"})
        self.assertEqual(gates.evaluate("plan_limit", helper, ask).action, "allow")
        for sub in ("foundry:x", "charter:x", "orchestra:x"):
            self.assertEqual(gates.evaluate("plan_limit", self.agent(sub), ask).action, "ask", sub)
        enforce = self.ctx(snap(five=99), **{"gates.plan_limit.mode": "enforce"})
        self.assertEqual(gates.evaluate("plan_limit", helper, enforce).action, "ask")

    def test_warn_and_off_never_stop_and_other_tools_are_untouched(self):
        for mode in ("warn", "off"):
            ctx = self.ctx(snap(five=100, week=100), **{"gates.plan_limit.mode": mode})
            self.assertEqual(gates.evaluate("plan_limit", self.agent(), ctx).action, "allow", mode)
        ask = self.ctx(snap(five=100), **{"gates.plan_limit.mode": "ask"})
        self.assertEqual(gates.evaluate("plan_limit", {"tool": "Bash", "input": {"command": "ls"}}, ask).action,
                         "allow")
        for tool in gates.NEVER_BLOCK:
            self.assertEqual(gates.check({"tool": tool, "input": {}}, ask).action, "allow", tool)

    def test_no_decision_without_a_fresh_reading(self):
        for snapshot in (None, snap(five=99, captured=NOW - 3600), snap(five=99, resets=NOW - 1), {}):
            ctx = self.ctx(snapshot if snapshot is not None else {}, **{"gates.plan_limit.mode": "enforce"})
            self.assertEqual(gates.evaluate("plan_limit", self.agent(), ctx).action, "allow")

    def test_a_gate_that_breaks_allows(self):
        ctx = self.ctx(snap(five=99), **{"gates.plan_limit.mode": "ask"})
        with mock.patch.object(plan_limit, "stop_reason", side_effect=RuntimeError("x")):
            self.assertEqual(gates.evaluate("plan_limit", self.agent(), ctx).action, "allow")


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)

    def settings(self, mode="ask", at_stop="ask", **more):
        return {**cfg.load_defaults(), "gates.plan_limit.mode": mode, "gates.plan_limit.at_stop": at_stop, **more}

    def state(self):
        return {"session": "s1", "project": str(self.data), "done": False, "next": {"agent": "foundry:implement",
                                                                                       "mode": "draft"},
                "pending_agent": None}

    def test_outcomes_by_at_stop(self):
        reading = snap(five=96)
        outcomes = {c: plan_limit.engine_stop(self.state(), self.settings(at_stop=c), self.data, NOW, reading)
                    for c in ("ask", "finish_stage", "stop")}
        for text in outcomes.values():
            self.assertTrue(text.startswith("plan-limit: the 5-hour window is at 96%"), text)
        self.assertIn("Ask the user whether to continue anyway", outcomes["ask"])
        self.assertIn("wait until the window resets", outcomes["ask"])
        self.assertIn("resets in 1h 20m", outcomes["ask"])
        self.assertNotIn("Ask the user", outcomes["stop"])
        self.assertIn("finished", outcomes["finish_stage"])
        self.assertEqual(len({outcomes["stop"], outcomes["finish_stage"], outcomes["ask"]}), 3)

    def test_below_stop_warn_mode_off_stale_and_missing_go_on(self):
        stop = lambda s, snapshot: plan_limit.engine_stop(self.state(), s, self.data, NOW, snapshot)  # noqa: E731
        self.assertIsNone(stop(self.settings(), snap(five=94, week=94)))
        for mode in ("warn", "off"):
            self.assertIsNone(stop(self.settings(mode=mode), snap(five=100, week=100)), mode)
        self.assertIsNone(stop(self.settings(), snap(five=99, captured=NOW - 3600)))
        self.assertIsNone(stop(self.settings(), snap(five=99, resets=NOW - 1)))
        self.assertIsNone(stop(self.settings(), None))

    def test_enforce_stops_and_the_weekly_window_counts(self):
        text = plan_limit.engine_stop(self.state(), self.settings(mode="enforce", at_stop="stop"), self.data, NOW,
                                      snap(five=10, week=97))
        self.assertTrue(text.startswith("plan-limit: the weekly is at 97%"), text)

    def test_the_snapshot_is_read_from_the_data_folder(self):
        (self.data / "plan-limits.json").write_text(json.dumps(snap(five=99, captured=__import__("time").time(),
                                                                    resets=__import__("time").time() + 600)))
        self.assertTrue(plan_limit.engine_stop(self.state(), self.settings(at_stop="stop"), self.data).startswith(
            "plan-limit:"))

    def test_playbook_ends_the_run_before_the_next_stage_and_keeps_the_stage_that_ran(self):
        state = self.state()
        state.update(pending_agent=None, next={"agent": "foundry:implement", "mode": "fix"})
        with mock.patch.object(plan_limit, "read_snapshot", return_value=snap(five=99, captured=__import__("time").time(),
                                                                              resets=__import__("time").time() + 900)):
            self.assertTrue(pb.plan_limit_stop(state, self.settings(at_stop="stop"), self.data))
        self.assertTrue(state["done"])
        self.assertTrue(state["outcome"].startswith("plan-limit:"))
        self.assertEqual(state["next"], {"report": True})
        # a run with no agent next (a check is next, or it is over) is left alone
        other = self.state()
        other["next"] = {"check": True}
        self.assertFalse(pb.plan_limit_stop(other, self.settings(at_stop="stop"), self.data))
        self.assertFalse(pb.plan_limit_stop(self.state(), None, self.data))

    def test_an_error_only_logs(self):
        with mock.patch.object(plan_limit, "plan_limit_state", side_effect=RuntimeError("x")):
            self.assertIsNone(plan_limit.engine_stop(self.state(), self.settings(), self.data, NOW, snap(five=99)))
        self.assertIn("plan_limit", (self.data / "hook-errors.log").read_text())


class HookTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.data.mkdir()
        self.project = Path(tmp.name) / "project"
        self.project.mkdir()
        self.env = {**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_PROJECT_DIR": str(self.project),
                    "ORCHESTRA_MACHINE_DIR": str(Path(tmp.name) / "machine")}
        self.env.pop("ORCHESTRA_GATES", None)
        self.env.pop("ORCHESTRA", None)

    def snapshot(self, five):
        import time
        (self.data / "plan-limits.json").write_text(json.dumps(
            snap(five=five, captured=time.time(), resets=time.time() + 4800)))

    def run_hook(self, kind, payload):
        # a test is not the user's session: the hook runs with the check on where a yes comes from stood in
        stand_in = ("import sys; sys.path.insert(0, %r); from orchestra_core import provenance; "
                    "provenance.refusal = lambda how: None; import hook; sys.argv = ['hook', sys.argv[1]]; "
                    "sys.exit(hook.main())" % str(HOOK.parent))
        done = subprocess.run([sys.executable, "-c", stand_in, kind], input=json.dumps(payload), capture_output=True,
                              text=True, env=self.env, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout).get("hookSpecificOutput") if done.stdout.strip() else None

    def test_user_prompt_adds_context_once_per_new_level(self):
        self.snapshot(85)
        first = self.run_hook("user-prompt", {"session_id": "a", "prompt": "hello"})
        self.assertEqual(first["hookEventName"], "UserPromptSubmit")
        self.assertTrue(first["additionalContext"].startswith("Plan limit: 5-hour window at 85% (resets in "))
        self.assertIsNone(self.run_hook("user-prompt", {"session_id": "b", "prompt": "hello"}))
        self.snapshot(96)
        again = self.run_hook("user-prompt", {"session_id": "b", "prompt": "hello"})
        self.assertIn("at 96%", again["additionalContext"])

    def test_agent_hook_asks_at_stop_in_ask_mode_only(self):
        self.snapshot(97)
        payload = {"session_id": "a", "tool_name": "Agent", "tool_input": {"subagent_type": "foundry:implement"}}
        self.assertIsNone(self.run_hook("pre-automation", payload))  # warn mode: nothing stops
        (self.data / "settings.json").write_text(json.dumps({"gates.plan_limit.mode": "ask"}))
        out = self.run_hook("pre-automation", payload)
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("Orchestra gate plan_limit stopped this call", out["permissionDecisionReason"])
        ident = out["permissionDecisionReason"].split("gate call ")[1].split("`")[0]
        self.run_hook("user-prompt", {"session_id": "a", "prompt": f"approve {ident}"})
        self.assertIsNone(self.run_hook("pre-automation", payload))


if __name__ == "__main__":
    unittest.main()
