"""The cost gates: Budget, Escalation and Fix-round (orchestra_core/cost_gates.py)."""

import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from orchestra_core import cost_gates as cg, gates, playbook as pb, runner  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

from test_build import SETTINGS, make_repo  # noqa: E402
from test_playbook import fresh_state  # noqa: E402
import test_runner  # noqa: E402

CHECK_RULES, DriveTest = test_runner.CHECK_RULES, test_runner.DriveTest


def settings(**over):
    """The default settings with `gates__budget__mode=...` style overrides (double underscore for a dot)."""
    values = cfg.load_defaults()
    values.update({key.replace("__", "."): value for key, value in over.items()})
    return values


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)

    def queue(self):
        return [entry["level"] for entry in gates.read_lines(self.data / "gates" / "queue.jsonl")]

    def state(self, **more):
        return {"session": "s", "project": str(self.data), "run_id": "r1", "rounds": 0, "max_rounds": 2,
                "max_usd": "10", "spent_usd": None, "outcome": None, "done": False, **more}

    def budget(self, percent, mode="warn", state=None, **over):
        state = state if state is not None else self.state()
        state["spent_usd"] = str(percent / 10)
        cg.budget_after(state, settings(gates__budget__mode=mode, **over), self.data, False)
        return state


class BudgetTest(Base):
    def test_warn_at_crossings_at_the_edges(self):
        for percent, want in ((69, []), (70, ["budget:70"]), (89, ["budget:70"]), (90, ["budget:70", "budget:90"]),
                              (100, ["budget:70", "budget:90", "budget:100"])):
            with self.subTest(percent=percent):
                (self.data / "gates" / "queue.jsonl").unlink(missing_ok=True)
                self.budget(percent)
                self.assertEqual(self.queue(), want)

    def test_one_notice_per_level_and_run(self):
        state = self.budget(70)
        self.budget(75, state=state)
        self.budget(70, state=state)
        self.assertEqual(self.queue(), ["budget:70"])
        self.budget(95, state=state)
        self.assertEqual(self.queue(), ["budget:70", "budget:90"])
        self.budget(95, state=state)
        self.assertEqual(self.queue(), ["budget:70", "budget:90"])
        entry = gates.read_lines(self.data / "gates" / "queue.jsonl")[0]
        self.assertEqual((entry["gate"], entry["action"]), ("budget", "warn"))
        self.assertIn("$7.00 of its $10.00 budget", entry["reason"])
        self.assertIn("$3.00 left", entry["reason"])

    def test_a_bad_warn_at_is_reported_and_the_default_used(self):
        for bad in (["90", "70"], ["0", "50"], ["100"], ["x"], ["70", "70"], []):
            with self.subTest(bad=bad):
                self.assertEqual(cg.warn_levels(settings(gates__budget__warn_at=bad), self.data), [70, 90])
        self.assertIn("warn_at", (self.data / "hook-errors.log").read_text())
        self.assertEqual(cg.warn_levels(settings(gates__budget__warn_at=["50", "80"]), self.data), [50, 80])
        self.budget(55, gates__budget__warn_at=["50", "80"])
        self.assertEqual(self.queue(), ["budget:50"])

    def test_off_and_unpriced_runs_notice_nothing(self):
        self.budget(100, mode="off")
        state = self.state(spent_usd=None)
        cg.budget_after(state, settings(), self.data, False)
        cg.budget_after(self.state(max_usd=None, spent_usd="5"), settings(), self.data, False)
        cg.budget_after(self.state(), None, self.data, False)
        self.assertEqual(self.queue(), [])

    def test_cap_usd_is_the_budget_only_when_the_run_has_none(self):
        state = self.state(max_usd=None)
        cg.start_limits(state, settings(gates__budget__mode="ask", gates__budget__cap_usd=5), self.data)
        self.assertEqual(state["max_usd"], "5")
        state = self.state(max_usd="2")
        cg.start_limits(state, settings(gates__budget__mode="enforce", gates__budget__cap_usd=5), self.data)
        self.assertEqual(state["max_usd"], "2")
        state = self.state(max_usd=None)
        cg.start_limits(state, settings(gates__budget__mode="warn", gates__budget__cap_usd=5), self.data)
        self.assertIsNone(state["max_usd"])  # warn changes no limit and writes nothing to the run
        self.assertNotIn("cap_usd", state)
        self.assertEqual(cg.warn_cap(state, settings(gates__budget__mode="warn", gates__budget__cap_usd=5)), 5)
        self.assertIsNone(cg.warn_cap(self.state(), settings(gates__budget__mode="warn", gates__budget__cap_usd=5)))
        state = self.state(max_usd=None)
        cg.start_limits(state, settings(gates__budget__mode="off", gates__budget__cap_usd=5), self.data)
        cg.start_limits(state, settings(gates__budget__mode="ask"), self.data)
        self.assertNotIn("cap_usd", state)
        self.assertIsNone(state["max_usd"])

    def test_warn_notices_read_the_cap(self):
        state = self.state(max_usd=None)
        cg.budget_after(state, settings(), self.data, False, budget=10, spent=Decimal("7.5"))
        self.assertEqual(self.queue(), ["budget:70"])
        self.assertIsNone(state["spent_usd"])

    def test_at_cap_ask_words_the_outcome(self):
        text = "budget: the run has spent $11.00 of its $10.00 budget; no stage was started after that"
        for mode, at_cap, asks in (("ask", "ask", True), ("enforce", "ask", True), ("ask", "stop", False),
                                   ("ask", "finish_stage", False), ("warn", "ask", False)):
            with self.subTest(mode=mode, at_cap=at_cap):
                state = self.state(spent_usd="11", outcome=text)
                cg.budget_after(state, settings(gates__budget__mode=mode, gates__budget__at_cap=at_cap), self.data, True)
                self.assertTrue(state["outcome"].startswith("budget:"))
                if asks:
                    self.assertIn("ask the user whether to raise the budget (playbook.max_usd / --max-usd) and rerun",
                                  state["outcome"])
                else:
                    self.assertEqual(state["outcome"], text)
        self.assertIn("budget:100", self.queue())

    def test_a_broken_state_never_raises(self):
        cg.budget_after({"max_usd": "x", "spent_usd": "1"}, settings(), self.data, True)
        cg.before_stage({}, settings(), self.data, "fix")
        cg.rounds_used_up({"outcome": "check still failing after 1 fix rounds"}, settings(), self.data)
        cg.start_limits({}, settings(gates__fix_round__mode="ask", gates__fix_round__max_rounds=1), self.data)
        self.assertIsNone(cg.escalation_check({"next": {"mode": "step_up"}}, settings(gates__escalation__mode="ask"),
                                              self.data))


class FixRoundTest(Base):
    def test_the_last_round_and_the_used_up_notices(self):
        state = self.state(rounds=0, max_rounds=2)
        cg.before_stage(state, settings(), self.data, "fix")
        self.assertEqual(self.queue(), [])
        state["rounds"] = 1
        cg.before_stage(state, settings(), self.data, "fix")
        cg.before_stage(state, settings(), self.data, "fix")  # once
        self.assertEqual(self.queue(), ["fix_round:last:2"])
        self.assertIn("fix round 2 of 2, the last one", gates.read_lines(self.data / "gates" / "queue.jsonl")[0]["reason"])
        cg.before_stage(state, settings(), self.data, "draft")
        state.update(rounds=2, outcome="check still failing after 2 fix rounds")
        cg.rounds_used_up(state, settings(), self.data)
        cg.rounds_used_up(state, settings(), self.data)
        self.assertEqual(self.queue(), ["fix_round:last:2", "fix_round:used:2"])
        off = settings(gates__fix_round__mode="off")
        cg.rounds_used_up(self.state(rounds=5, outcome="check still failing after 5 fix rounds"), off, self.data)
        self.assertEqual(len(self.queue()), 2)

    def test_max_rounds_only_tightens(self):
        for mode, gate, want in (("ask", 1, 1), ("enforce", 1, 1), ("ask", 5, 2), ("ask", 0, 2), ("warn", 1, 2),
                                 ("off", 1, 2)):
            with self.subTest(mode=mode, gate=gate):
                state = self.state(max_rounds=2)
                cg.start_limits(state, settings(gates__fix_round__mode=mode, gates__fix_round__max_rounds=gate), self.data)
                self.assertEqual(state["max_rounds"], want)

    def test_at_limit_ask_text(self):
        ask = "ask the user whether to allow more rounds (raise playbook.max_fix_rounds or gates.fix_round.max_rounds) and rerun"
        for mode, at_limit, asks in (("ask", "ask", True), ("enforce", "ask", True), ("ask", "stop", False),
                                     ("ask", "step_up", False), ("warn", "ask", False)):
            with self.subTest(mode=mode, at_limit=at_limit):
                state = self.state()
                cg.start_limits(state, settings(gates__fix_round__mode=mode, gates__fix_round__at_limit=at_limit),
                                self.data)
                st = fresh_state(1)
                st.update(rounds=1, fix_round_ask=state.get("fix_round_ask"))
                pb.after_check(st, False, 1, "x", "")
                self.assertEqual(ask in st["outcome"], asks)
                st = fresh_state(1)
                st.update(rounds=1, fix_round_ask=state.get("fix_round_ask"))
                pb.after_review(st, "fix", "a")
                self.assertIn("no fix rounds are left", st["outcome"])
                self.assertEqual(ask in st["outcome"], asks)
                self.assertFalse(pb.passed({**st, "checks": [{"ok": True}]}))

    def test_plain_outcomes_are_today_s(self):
        st = fresh_state(1)
        st["rounds"] = 1
        pb.after_check(st, False, 1, "x", "")
        self.assertEqual(st["outcome"], "check still failing after 1 fix rounds")


class EscalationTest(Base):
    def at_step_up(self):
        return self.state(next={"agent": "a", "mode": "step_up"}, rounds=1, confirm_step_up=False, fails_in_row=2)

    def test_the_notice_names_the_round(self):
        state = self.state(rounds=1, max_rounds=3)
        cg.before_stage(state, settings(), self.data, "step_up")
        cg.before_stage(state, settings(), self.data, "step_up")
        self.assertEqual(self.queue(), ["escalation:step_up"])
        reason = gates.read_lines(self.data / "gates" / "queue.jsonl")[0]["reason"]
        self.assertEqual(reason, "stage stepped up to the session's model for fix round 2")
        cg.before_stage(self.state(rounds=1, max_rounds=3), settings(gates__escalation__mode="off"), self.data, "step_up")
        self.assertEqual(len(self.queue()), 1)

    def test_not_allowed_ends_the_run_before_the_step_up(self):
        for over in ({"gates__escalation__allow_step_up": False}, {"gates__escalation__max_step_ups": 0}):
            for mode in ("ask", "enforce"):
                with self.subTest(over=over, mode=mode):
                    state = self.at_step_up()
                    outcome = cg.escalation_check(state, settings(gates__escalation__mode=mode, **over), self.data)
                    self.assertTrue(outcome.startswith("escalation:"))
                    self.assertIn("gates.escalation.allow_step_up", outcome)
        state = self.at_step_up()
        state["pending_agent"] = None
        state["checks"], state["rounds_log"] = [], []
        self.assertTrue(pb.escalation_stop(state, settings(gates__escalation__mode="ask",
                                                           gates__escalation__allow_step_up=False), self.data))
        self.assertTrue(state["done"])
        self.assertTrue(state["outcome"].startswith("escalation:"))

    def test_warn_and_off_never_change_the_run(self):
        for mode in ("warn", "off"):
            state = self.at_step_up()
            self.assertIsNone(cg.escalation_check(state, settings(gates__escalation__mode=mode,
                                                                  gates__escalation__allow_step_up=False,
                                                                  gates__escalation__ask_above="step_up"), self.data))
            self.assertFalse(state["confirm_step_up"])
            self.assertFalse(pb.escalation_stop(state, settings(gates__escalation__mode=mode,
                                                                gates__escalation__max_step_ups=0), self.data))
            self.assertFalse(state["done"])

    def test_allowed_and_not_at_a_step_up_goes_on(self):
        self.assertIsNone(cg.escalation_check(self.at_step_up(), settings(gates__escalation__mode="ask"), self.data))
        state = self.at_step_up()
        state["next"] = {"agent": "a", "mode": "fix"}
        self.assertIsNone(cg.escalation_check(state, settings(gates__escalation__mode="ask",
                                                              gates__escalation__allow_step_up=False), self.data))

    def test_ask_above_turns_on_confirm_step_up(self):
        for mode, want in (("ask", True), ("enforce", True), ("warn", False)):
            state = self.at_step_up()
            self.assertIsNone(cg.escalation_check(state, settings(gates__escalation__mode=mode,
                                                                  gates__escalation__ask_above="step_up"), self.data))
            self.assertEqual(state["confirm_step_up"], want)
        state = self.at_step_up()
        cg.escalation_check(state, settings(gates__escalation__mode="ask"), self.data)
        self.assertFalse(state["confirm_step_up"])
        state["confirm_step_up"] = False
        cg.escalation_check(state, settings(gates__escalation__mode="ask", gates__escalation__ask_above="step_up"), self.data)
        self.assertTrue(pb.step_up_pause(state))  # U4's pause does the asking


class GateFunctionTest(unittest.TestCase):
    def test_the_gates_make_no_tool_call_decision(self):
        ctx = type("Ctx", (), {"settings": settings(gates__budget__mode="enforce")})()
        for gate in ("budget", "escalation", "fix_round"):
            self.assertIn(gate, gates.BUILT)
            self.assertIn(gate, gates.GATE_FUNCTIONS)
            self.assertEqual(gates.evaluate(gate, {"tool": "Bash", "input": {"command": "ls"}}, ctx).action, "allow")


class DriveGatesTest(unittest.TestCase):
    """The gates inside the runner's stage loop."""
    stubborn, agent, spent = DriveTest.stubborn, DriveTest.agent, DriveTest.spent

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.data.mkdir()
        (self.base / "rules.md").write_text(CHECK_RULES)
        self.calls = []

    def start(self, **over):
        return pb.start_build(self.data, "s1", self.repo, ["--rules", str(self.base / "rules.md")], {**SETTINGS, **over})

    def configure(self, **values):
        (self.data / "settings.json").write_text(json.dumps({k.replace("__", "."): v for k, v in values.items()}))

    def queue(self):
        return [entry["level"] for entry in gates.read_lines(self.data / "gates" / "queue.jsonl")]

    def test_warn_mode_changes_nothing_but_the_notices(self):
        seen = {}
        for label, modes in (("off", "off"), ("warn", "warn")):
            self.calls = []
            self.configure(**{f"gates__{g}__mode": modes for g in ("budget", "escalation", "fix_round")})
            st = self.start()
            st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn(),
                              spent_fn=self.spent("0.95"), max_usd=1, max_fix_rounds=2)
            seen[label] = st
            seen[label + "_calls"] = list(self.calls)
        off, warn = seen["off"], seen["warn"]
        self.assertEqual(seen["off_calls"], seen["warn_calls"])
        self.assertEqual(set(off) - {"cost_notices"}, set(warn) - {"cost_notices"})
        for key in ("outcome", "done", "rounds", "max_rounds", "max_usd", "spent_usd", "stepped_up", "confirm_step_up",
                    "fails_in_row", "reviews", "next", "paused", "aborted"):
            self.assertEqual(off.get(key), warn.get(key), key)
        self.assertEqual([r["mode"] for r in off["rounds_log"]], [r["mode"] for r in warn["rounds_log"]])
        self.assertEqual([c["ok"] for c in off["checks"]], [c["ok"] for c in warn["checks"]])
        self.assertNotIn("cost_notices", off)
        self.assertIn("budget:90", warn["cost_notices"])
        self.assertIn("escalation:step_up", warn["cost_notices"])

    def test_warn_mode_with_a_cap_leaves_the_run_state_alone(self):
        seen = {}
        for label, mode in (("off", "off"), ("warn", "warn")):
            self.calls = []
            self.configure(gates__budget__mode=mode, gates__budget__cap_usd=1, gates__escalation__mode=mode,
                           gates__fix_round__mode=mode)
            st = self.start(**cfg.load(self.data)["values"])
            st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn(), spent_fn=self.spent("0.95"),
                              max_fix_rounds=2)
            seen[label] = st
        off, warn = seen["off"], seen["warn"]
        self.assertEqual(set(off) - {"cost_notices"}, set(warn) - {"cost_notices"})
        self.assertNotIn("cap_usd", warn)
        for key in ("outcome", "max_usd", "spent_usd", "rounds", "next", "done"):
            self.assertEqual(off.get(key), warn.get(key), key)
        self.assertIn("budget:90", warn["cost_notices"])

    def test_the_default_run_queues_the_notices(self):
        st = self.start()
        runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn(), spent_fn=self.spent("0.75"), max_usd=1)
        self.assertEqual(self.queue(), ["budget:70", "fix_round:last:2", "escalation:step_up"])

    def test_the_rounds_used_up_notice_through_the_runner(self):
        self.configure(gates__fix_round__mode="warn")
        st = self.start()
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn(), max_fix_rounds=1)
        self.assertEqual(st["outcome"], "check still failing after 1 fix rounds")
        self.assertEqual(self.queue(), ["fix_round:last:1", "fix_round:used:1"])
        runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn())  # asked again: no second notice
        self.assertEqual(len(self.queue()), 2)

    def test_budget_ask_words_the_stop(self):
        self.configure(gates__budget__mode="ask")
        st = self.start()
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.agent(), spent_fn=self.spent(0, "1.50"), max_usd="1")
        self.assertTrue(st["outcome"].startswith("budget:"))
        self.assertIn("ask the user whether to raise the budget", st["outcome"])
        self.assertEqual(self.calls, ["inventory"])

    def test_cap_usd_budget_stops_a_run_without_its_own(self):
        self.configure(gates__budget__mode="enforce", gates__budget__cap_usd=2, gates__budget__at_cap="stop")
        st = self.start(**cfg.load(self.data)["values"])
        self.assertEqual(st["max_usd"], "2")
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.agent(), spent_fn=self.spent(0, 3))
        self.assertTrue(st["outcome"].startswith("budget:"))
        self.assertNotIn("ask the user", st["outcome"])

    def test_escalation_not_allowed_ends_the_run_before_the_step_up(self):
        self.configure(gates__escalation__mode="ask", gates__escalation__allow_step_up=False)
        st = self.start()
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn())
        self.assertEqual(self.calls, ["inventory", "draft", "fix"])
        self.assertTrue(st["done"])
        self.assertTrue(st["outcome"].startswith("escalation:"))
        self.assertFalse(st["stepped_up"])

    def test_escalation_ask_above_pauses_before_the_step_up(self):
        self.configure(gates__escalation__mode="enforce", gates__escalation__ask_above="step_up")
        st = self.start()
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn())
        self.assertEqual(self.calls, ["inventory", "draft", "fix"])
        self.assertTrue(st["confirm_step_up"])
        self.assertEqual(st["paused"]["kind"], "step_up")

    def test_at_limit_ask_through_the_runner(self):
        self.configure(gates__fix_round__mode="ask", gates__fix_round__at_limit="ask")
        st = self.start(**cfg.load(self.data)["values"])
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn(), max_fix_rounds=1)
        self.assertIn("ask the user whether to allow more rounds", st["outcome"])

    def test_max_rounds_tightens_a_started_run(self):
        self.configure(gates__fix_round__mode="enforce", gates__fix_round__max_rounds=1)
        st = self.start(**cfg.load(self.data)["values"])
        self.assertEqual(st["max_rounds"], 1)
        self.configure(gates__fix_round__mode="enforce", gates__fix_round__max_rounds=5)
        st = self.start(**{**cfg.load(self.data)["values"], "playbook.max_fix_rounds": 1})
        self.assertEqual(st["max_rounds"], 1)  # never raised


if __name__ == "__main__":
    unittest.main()
