import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from orchestra_core import playbook as pb  # noqa: E402
from test_ledger import RATES, record, write_jsonl  # noqa: E402

RULES = """# Port X

## Job
Do the job.

## Check
```
pytest -q port
echo done
```

## Open questions
- one
"""


def fresh_state(max_rounds=2):
    return {"rounds": 0, "max_rounds": max_rounds, "max_reviews": 2, "fails_in_row": 0, "stepped_up": False, "reviews": 0,
            "changed_since_review": False, "checks": [], "review_history": [], "rounds_log": [],
            "next": {"agent": "foundry:inventory", "mode": "inventory"}, "done": False}


def step(st, mode):
    """What the pre-agent and post-agent hooks do around one agent call."""
    assert st["next"].get("agent") is not None, st["next"]
    pb.begin_round(st, mode)
    pb.after_draft(st, mode)


class RulesTest(unittest.TestCase):
    def test_parse(self):
        r = pb.parse_rules(RULES)
        self.assertEqual(r["title"], "Port X")
        self.assertEqual(r["check_commands"], ["pytest -q port", "echo done"])
        self.assertEqual(r["draft"], "")

    def test_missing_and_unknown_sections(self):
        with self.assertRaises(pb.PlaybookError):
            pb.parse_rules("# T\n## Job\nx\n")
        with self.assertRaises(pb.PlaybookError):
            pb.parse_rules(RULES + "\n## Extras\nx\n")

    def test_args(self):
        self.assertEqual(pb.parse_args(["a.cpp", "out/a.py", "--rules", "r.md"]), ("a.cpp", "out/a.py", "r.md"))
        self.assertEqual(pb.parse_args(["--rules=r.md", "a", "b"]), ("a", "b", "r.md"))
        with self.assertRaises(pb.PlaybookError):
            pb.parse_args(["a", "b"])


class FlowTest(unittest.TestCase):
    def test_happy_path(self):
        st = fresh_state()
        st["next"] = {"agent": "foundry:draft", "mode": "draft"}
        step(st, "draft")
        self.assertTrue(st["next"]["check"])
        pb.after_check(st, True, 0, "ok", "")
        self.assertEqual(st["next"]["agent"], "foundry:review")
        pb.after_review(st, "pass", "none")
        self.assertTrue(st["done"])
        self.assertEqual(st["rounds"], 0)

    def test_two_failures_step_up(self):
        st = fresh_state()
        st["next"] = {"agent": "foundry:draft", "mode": "draft"}
        step(st, "draft")
        pb.after_check(st, False, 1, "F", "l")
        self.assertEqual(st["next"], {"agent": "foundry:draft", "mode": "fix"})
        step(st, "fix")
        pb.after_check(st, False, 1, "F", "l")
        self.assertEqual(st["next"], {"agent": "foundry:draft-strong", "mode": "step_up"})
        step(st, "step_up")
        self.assertTrue(st["stepped_up"])
        self.assertEqual(st["rounds"], 2)
        pb.after_check(st, True, 0, "ok", "")
        self.assertEqual(st["next"]["agent"], "foundry:review")
        pb.after_review(st, "fix", "1. a.py:3: wrong")
        self.assertTrue(st["done"])  # no rounds left
        self.assertIn("no fix rounds are left", st["outcome"])
        self.assertEqual([r["mode"] for r in st["rounds_log"]], ["fix", "step_up"])

    def test_review_fix_then_second_review(self):
        st = fresh_state()
        st["next"] = {"agent": "foundry:draft", "mode": "draft"}
        step(st, "draft")
        pb.after_check(st, True, 0, "ok", "")
        pb.after_review(st, "fix", "1. x")
        self.assertEqual(st["next"], {"agent": "foundry:draft", "mode": "fix", "from": "review"})
        step(st, "fix")
        pb.after_check(st, True, 0, "ok", "")
        self.assertEqual(st["next"]["agent"], "foundry:review")
        pb.after_review(st, "pass", "none")
        self.assertTrue(st["done"])

    def test_last_fix_nobody_reviewed_is_no_plain_pass(self):
        st = fresh_state()
        st["max_reviews"] = 1
        st["next"] = {"agent": "foundry:draft", "mode": "draft"}
        step(st, "draft")
        pb.after_check(st, True, 0, "ok", "")
        pb.after_review(st, "fix", "1. x")
        self.assertFalse(pb.unreviewed(st))  # nothing changed since the review yet
        step(st, "fix")
        pb.after_draft(st, "fix")
        pb.after_check(st, True, 0, "ok", "")
        self.assertTrue(st["done"])
        self.assertTrue(pb.passed(st))
        self.assertTrue(pb.unreviewed(st))

    def test_failing_after_all_rounds_finishes(self):
        st = fresh_state(max_rounds=1)
        st["next"] = {"agent": "foundry:draft", "mode": "draft"}
        step(st, "draft")
        pb.after_check(st, False, 2, "F", "l")
        step(st, "fix")
        pb.after_check(st, False, 2, "F", "l")
        self.assertTrue(st["done"])
        self.assertIn("still failing", st["outcome"])

    def test_parse_review(self):
        self.assertEqual(pb.parse_review("VERDICT: pass\nISSUES:\nnone")[0], "pass")
        v, issues = pb.parse_review("VERDICT: Fix\nISSUES:\n1. a.py:2: bad")
        self.assertEqual((v, issues), ("fix", "1. a.py:2: bad"))
        self.assertEqual(pb.parse_review("garbled")[0], "fix")


class StageCostTest(unittest.TestCase):
    def test_split(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        projects, data, sid = base / "projects", base / "data", "sess-1"
        data.mkdir()

        def rec(mid, ts, tool=None, out=1_000_000, model="claude-opus-5-5"):
            r = record(model=model, msg_id=mid, ts=ts, out=out)
            if tool:
                r["message"]["content"] = [{"type": "tool_use", "id": tool, "name": "Agent", "input": {}}]
            return r
        main = projects / "p" / f"{sid}.jsonl"
        write_jsonl(main, [rec("a", "2026-12-10T10:00:00Z", "tu_inv"),       # $20 inventory
                           rec("b", "2026-12-10T10:01:00Z", "tu_draft"),     # $20 draft
                           rec("c", "2026-12-10T10:02:00Z", "tu_check"),     # $20 check
                           rec("d", "2026-12-10T10:09:00Z")])                # $20 report -> fix
        sub = main.with_suffix("") / "subagents"
        write_jsonl(sub / "agent-x.jsonl", [rec("s", "2026-12-10T10:01:30Z", model="claude-sonnet-5-5")])  # $10
        (sub / "agent-x.meta.json").write_text(json.dumps({"agentType": "foundry:draft", "toolUseId": "tu_draft"}))
        ev = [{"session": sid, "part": "playbook", "action": "stage", "stage": "inventory", "tool_use_id": "tu_inv"},
              {"session": sid, "part": "playbook", "action": "stage", "stage": "draft", "tool_use_id": "tu_draft"},
              {"session": sid, "part": "playbook", "action": "stage", "stage": "check", "tool_use_id": "tu_check"},
              {"session": sid, "part": "playbook", "action": "finished", "t": "2026-12-10T10:08:00Z"}]
        (data / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev))
        out = {k: Decimal(v) for k, v in pb.stage_costs(data, sid, RATES, projects).items()}
        self.assertEqual(out["inventory"], 20)
        self.assertEqual(out["draft"], 30)
        self.assertEqual(out["check"], 20)
        self.assertEqual(out["fix"], 20)
        self.assertEqual(out["before"] + out["brief"] + out["review"], 0)
        # only the run that started at 10:01: the inventory before it goes under 'before'
        since = {k: Decimal(v) for k, v in pb.stage_costs(data, sid, RATES, projects, since="2026-12-10T10:00:30Z").items()}
        self.assertEqual(since["inventory"], 0)
        self.assertEqual(since["before"], 20)
        self.assertEqual(since["draft"] + since["check"] + since["fix"], 70)


class LimitsTest(unittest.TestCase):
    def state(self, **kw):
        st = fresh_state()
        st.update({"done": False, "outcome": None, "pending_agent": None, "rounds_log": [],
                   "next": {"agent": "foundry:draft", "mode": "draft"}, **kw})
        return st

    def test_limit_text(self):
        self.assertEqual(pb._limit_usd(3), "3")
        self.assertEqual(pb._limit_usd("2.50"), "2.50")
        for none in (0, "0", None, "", "x", -1, "nan"):
            self.assertIsNone(pb._limit_usd(none))

    def test_budget_stop_only_at_or_over_the_budget(self):
        st = self.state(max_usd="2")
        self.assertFalse(pb.budget_stop(st, Decimal("1.99")))
        self.assertEqual(st["spent_usd"], "1.99")
        self.assertFalse(st["done"])
        self.assertTrue(pb.budget_stop(st, Decimal("2")))
        self.assertTrue(st["done"] and st["budget_stopped"])
        self.assertTrue(st["outcome"].startswith("budget:"))
        self.assertEqual(st["next"], {"report": True})

    def test_no_budget_never_stops(self):
        st = self.state()
        self.assertFalse(pb.budget_stop(st, Decimal("999")))
        self.assertFalse(st["done"])

    def test_budget_stop_gives_back_a_pending_stage(self):
        st = self.state(max_usd="1", rounds=1, rounds_log=[{"round": 1}], pending_agent={"mode": "fix"})
        self.assertTrue(pb.budget_stop(st, Decimal("1")))
        self.assertEqual(st["rounds"], 0)
        self.assertIsNone(st["pending_agent"])

    def test_step_up_pause_needs_the_setting_and_the_step_up_next(self):
        st = self.state(next={"agent": "foundry:implement-strong", "mode": "step_up"}, rounds=1, fails_in_row=2)
        self.assertFalse(pb.step_up_pause(st))  # off by default
        st["confirm_step_up"] = True
        st["next"] = {"agent": "foundry:implement", "mode": "fix"}
        self.assertFalse(pb.step_up_pause(st))  # a plain fix round is never asked about
        st["next"] = {"agent": "foundry:implement-strong", "mode": "step_up"}
        self.assertTrue(pb.step_up_pause(st))
        self.assertEqual(st["paused"]["kind"], "step_up")
        self.assertTrue(pb.step_up_pause(st))  # still waiting; asked once
        self.assertEqual(len([1 for _ in [st["paused"]]]), 1)

    def test_step_up_answered_is_not_asked_again(self):
        st = self.state(confirm_step_up=True, next={"agent": "x", "mode": "step_up"}, rounds=1)
        pb.step_up_pause(st)
        self.assertEqual(pb.answer_pause(st, True), "step-up confirmed")
        self.assertIsNone(st["paused"])
        self.assertFalse(pb.step_up_pause(st))

    def test_declined_step_up_ends_the_run(self):
        st = self.state(confirm_step_up=True, next={"agent": "x", "mode": "step_up"}, rounds=1)
        pb.step_up_pause(st)
        self.assertEqual(pb.answer_pause(st, False), "step-up declined")
        self.assertTrue(st["done"])
        self.assertIn("declined", st["outcome"])

    def test_answer_without_a_question_is_refused(self):
        with self.assertRaises(pb.PlaybookError):
            pb.answer_pause(self.state(), True)

    def test_limits_view(self):
        st = self.state(max_usd="4", spent_usd="1", rounds=1)
        lim = pb.limits(st)
        self.assertEqual((lim["left_usd"], lim["budget_spent"], lim["fix_rounds_left"]), ("3", False, 1))
        self.assertFalse(lim["confirm_step_up"])
        st["spent_usd"] = "4"
        self.assertTrue(pb.limits(st)["budget_spent"])
        none = pb.limits(self.state())
        self.assertIsNone(none["max_usd"])
        self.assertIsNone(none["left_usd"])
        self.assertFalse(none["budget_spent"])

    def test_arguments(self):
        o = pb.parse_build_args(["--rules", "r.md", "--max-usd", "$2.5", "--confirm-step-up", "--max-rounds=4"])
        self.assertEqual((o["max_usd"], o["confirm_step_up"], o["max_rounds"]), (Decimal("2.5"), True, 4))
        o = pb.parse_build_args(["--rules", "r.md"])
        self.assertEqual((o["max_usd"], o["confirm_step_up"]), (None, False))
        for bad in ("x", "-1", "nan"):
            with self.assertRaises(pb.PlaybookError):
                pb.parse_build_args(["--rules", "r.md", "--max-usd", bad])

    def test_report_names_the_budget(self):
        st = self.state(max_usd="2", spent_usd="2.1", budget_stopped=True, done=True, outcome="budget: x",
                        rules={"title": "T"}, checks=[], review_history=[], kind="port", target="t")
        text = pb.report(st, Path("."), None)
        self.assertIn("Budget: $2.10 of $2.00 spent", text)
        self.assertIn("budget reached", text)


if __name__ == "__main__":
    unittest.main()
