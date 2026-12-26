"""A persona's review gate (`## Review gate`: 'foundry sovereign' then 'atelier ui-review'): parsing, checking that the
persona lists the gate, and the runner running it after the review that passed."""

import json
import sys
import tempfile
import unittest
import unittest.mock
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import packs, personas, playbook as pb, runner  # noqa: E402

from test_build import SETTINGS, make_repo  # noqa: E402
from test_runner import CHECK_RULES, CRIT, LOW  # noqa: E402

MED = {**CRIT, "level": "medium", "title": "hard-coded colour"}
TWO = CHECK_RULES.replace("## Check", "## Review gate\nfoundry sovereign\natelier ui-review\n\n## Check")
ONLY = CHECK_RULES.replace("## Check", "## Review gate\natelier ui-review\n\n## Check")


class ParseTest(unittest.TestCase):
    def test_foundry_alone_is_unchanged(self):
        self.assertEqual(pb.parse_review_gate("foundry sovereign"), "sovereign")
        self.assertEqual(pb.parse_review_gates("counsel-review default"), ("default", []))
        self.assertEqual(pb.parse_review_gates(""), (None, []))

    def test_persona_gates_follow_foundry_in_order(self):
        got = pb.parse_review_gates("foundry sovereign\n- `atelier ui-review`; ink tokens")
        self.assertEqual(got, ("sovereign", [{"persona": "atelier", "routine": "ui-review"},
                                             {"persona": "ink", "routine": "tokens"}]))
        self.assertEqual(pb.parse_review_gates("atelier ui-review"), (None, [{"persona": "atelier", "routine": "ui-review"}]))
        self.assertIsNone(pb.parse_review_gate("atelier ui-review"))

    def test_bad_lines(self):
        for bad in ("atelier ui-review\nfoundry sovereign", "foundry a\nfoundry b", "atelier", "atelier a b",
                    "atelier ui-review\natelier ui-review"):
            with self.assertRaises(pb.PlaybookError, msg=bad):
                pb.parse_review_gates(bad)


class PersonaFolder(unittest.TestCase):
    def persona(self, meta):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "persona.json").write_text(json.dumps(meta))
        patch = unittest.mock.patch.object(personas, "find", lambda pid: root if pid == "atelier" else None)
        patch.start()
        self.addCleanup(patch.stop)


class CheckTest(PersonaFolder):
    def test_only_a_persona_that_lists_the_gate(self):
        g = [{"persona": "atelier", "routine": "ui-review"}]
        self.persona({"id": "atelier", "gates": ["ui-review"], "jobs": {"ui-review": "packs/ui-review.json"}})
        pb.check_persona_gates(g)
        for meta, why in (({"id": "atelier", "jobs": {"ui-review": "p.json"}}, "does not list"),
                          ({"id": "atelier", "gates": ["ui-review"]}, "no job pack")):
            self.persona(meta)
            with self.assertRaisesRegex(pb.PlaybookError, why):
                pb.check_persona_gates(g)
        with self.assertRaisesRegex(pb.PlaybookError, "no persona ghost"):
            pb.check_persona_gates([{"persona": "ghost", "routine": "x"}])


class RunTest(PersonaFolder):
    def setUp(self):
        self.persona({"id": "atelier", "gates": ["ui-review"], "jobs": {"ui-review": "packs/ui-review.json"}})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.data.mkdir()
        self.modes, self.pgates, self.gates = [], [], []

    def start(self, rules=TWO):
        (self.base / "rules.md").write_text(rules)
        st = pb.start_build(self.data, "s1", self.repo, ["--rules", str(self.base / "rules.md")],
                            {**SETTINGS, "playbook.counsel_fix_levels": ["critical"], "playbook.counsel_max_reviews": 3})
        with pb.update(self.data, "s1") as box:
            box["data"]["one_turn"] = True
        return st

    def agent(self, agent, prompt, cwd, model, log_path):
        mode = pb.load(self.data, "s1")["pending_agent"]["mode"]
        self.modes.append(mode)
        if mode == "inventory":
            return "SUMMARY: x\nITEMS:\n- none\nOPEN:\n- none", "inv"
        if mode == "review":
            return "VERDICT: pass", "rev"
        (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
        return "FILES:\n- Sources/Sampler.swift", mode

    def foundry(self, state, data_dir, model):
        self.gates.append(1)
        return {"run_id": f"f{len(self.gates)}", "sessions": [], "counts": {}, "findings": []}

    def persona_gate(self, *results):
        results = list(results)

        def fn(state, i, data_dir, model):
            self.pgates.append((i, state["pgates"][i]["routine"]))
            r = results.pop(0)
            if isinstance(r, Exception):
                raise r
            return {"run_id": f"p{len(self.pgates)}", "sessions": [f"s{len(self.pgates)}"], "findings": r}
        return fn

    def drive(self, st, *results):
        return runner.drive(self.data, "s1", st["run_id"], agent_fn=self.agent, gate_fn=self.foundry,
                            pgate_fn=self.persona_gate(*results))

    def test_runs_after_foundry_and_low_only_warns(self):
        st = self.drive(self.start(), [LOW])
        self.assertEqual(self.gates, [1])
        self.assertEqual(self.pgates, [(0, "ui-review")])
        self.assertTrue(pb.passed(st), st["outcome"])
        text = pb.report(st, self.data, None)
        self.assertIn("Review gate: atelier ui-review, 1 run(s), last p1: passed", text)
        self.assertIn("Low:", text)

    def test_medium_goes_to_a_fix_round_and_both_gates_run_again_in_order(self):
        st = self.drive(self.start(), [MED], [])
        self.assertEqual(self.modes, ["inventory", "draft", "fix"])
        self.assertEqual(self.gates, [1, 1])  # Foundry again, then Atelier again
        self.assertEqual(len(self.pgates), 2)
        self.assertTrue(pb.passed(st), st["outcome"])
        self.assertIn("hard-coded colour", " ".join(h["issues"] for h in st["review_history"]))

    def test_still_blocked_is_not_a_pass(self):
        st = self.drive(self.start(), [CRIT], [CRIT], [CRIT], [CRIT])
        self.assertTrue(st["done"])
        self.assertFalse(pb.passed(st))

    def test_a_gate_that_cannot_run_is_not_a_pass(self):
        err = runner.RunnerError("the pack ended fail")
        st = self.drive(self.start(), err, err)
        self.assertIn("atelier ui-review gate failed 2 times", st["outcome"])
        self.assertTrue(st["aborted"])
        self.assertFalse(pb.passed(st))

    def test_no_findings_list_is_not_a_pass(self):
        st = self.drive(self.start(), None, None)
        self.assertFalse(pb.passed(st))
        self.assertIn("no usable findings", st["outcome"])

    def test_the_gates_cost_is_in_the_builds_total_and_can_stop_the_build(self):
        """The gate's session joins the build's sessions; its $4 is spent, so the fix round it asked for is not started."""
        def spent(state):
            return Decimal(4) * sum(1 for h in state.get("headless", []) if h["mode"] == "gate")

        st = self.start()
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.agent, gate_fn=self.foundry,
                          pgate_fn=self.persona_gate([MED], []), spent_fn=spent, max_usd=3)
        self.assertIn({"session": "s1", "stage": "review", "mode": "gate"}, st["headless"])
        self.assertEqual(spent(st), Decimal(4))
        self.assertTrue(st["outcome"].startswith("budget:"), st["outcome"])
        self.assertEqual(self.modes, ["inventory", "draft"])  # no fix round after the gate's cost
        self.assertEqual(len(self.pgates), 1)

    def test_a_persona_gate_alone_runs_after_orchestras_reviewer(self):
        st = self.drive(self.start(ONLY), [])
        self.assertEqual(self.modes, ["inventory", "draft", "review"])
        self.assertEqual(self.gates, [])
        self.assertTrue(pb.passed(st))

    def test_not_one_turn_never_passes_without_the_gate(self):
        st = self.start(ONLY)
        with pb.update(self.data, "s1") as box:
            box["data"]["one_turn"] = False
            pb.after_review(box["data"], "pass", "(none)")
            self.assertTrue(box["data"]["done"])
            self.assertFalse(pb.passed(box["data"]))

    def test_start_refuses_a_gate_the_persona_does_not_list(self):
        self.persona({"id": "atelier", "gates": [], "jobs": {}})
        with self.assertRaisesRegex(pb.PlaybookError, "does not list"):
            self.start()


class PackTest(PersonaFolder):
    def test_run_persona_gate_needs_a_findings_list(self):
        self.persona({"id": "atelier"})
        state = {"pgates": [{"persona": "atelier", "routine": "ui-review", "runs": []}], "project": "/x", "base_commit": "b",
                 "rules": {}, "session": "s"}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        for out, why in (({"status": "fail", "error": "boom"}, "ended fail"),
                         ({"status": "pass", "result": {"counts": {}}}, "no findings list")):
            with unittest.mock.patch.object(pb, "state_run_dir", lambda s, d: data), \
                    unittest.mock.patch.object(packs, "start", return_value="r1"), \
                    unittest.mock.patch.object(packs, "wait", return_value=out), \
                    unittest.mock.patch.object(packs, "_load_state", return_value=None), \
                    self.assertRaisesRegex(runner.RunnerError, why):
                runner.run_persona_gate(state, 0, data, None)
        ok = {"status": "pass", "result": {"findings": [MED]}}
        with unittest.mock.patch.object(pb, "state_run_dir", lambda s, d: data), \
                unittest.mock.patch.object(packs, "start", return_value="r1") as start, \
                unittest.mock.patch.object(packs, "wait", return_value=ok), \
                unittest.mock.patch.object(packs, "_load_state", return_value=None):
            got = runner.run_persona_gate(state, 0, data, "m")
        self.assertEqual(got["findings"], [MED])
        self.assertEqual(start.call_args.args[1], "atelier:ui-review")
        self.assertIsNone(start.call_args.kwargs["max_usd"])  # a build with no cap: its gate has none

    def test_the_gate_pack_gets_the_builds_remaining_budget_as_its_cap(self):
        self.persona({"id": "atelier"})
        state = {"pgates": [{"persona": "atelier", "routine": "ui-review", "runs": []}], "project": "/x", "base_commit": "b",
                 "rules": {}, "session": "s", "max_usd": "5"}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        ok = {"status": "pass", "result": {"findings": []}}
        with unittest.mock.patch.object(pb, "state_run_dir", lambda s, d: data), \
                unittest.mock.patch.object(runner, "spent_usd", return_value=Decimal("1.25")), \
                unittest.mock.patch.object(packs, "start", return_value="r1") as start, \
                unittest.mock.patch.object(packs, "wait", return_value=ok), \
                unittest.mock.patch.object(packs, "_load_state", return_value=None):
            runner.run_persona_gate(state, 0, data, None)
        self.assertEqual(start.call_args.kwargs["max_usd"], "3.75")


if __name__ == "__main__":
    unittest.main()
