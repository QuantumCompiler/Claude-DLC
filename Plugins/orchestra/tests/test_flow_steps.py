"""What a flow step can do from 0.92.0: run a job pack, hand on `{id.result}`, and not run (`unless`, `optional`).

No model and no network: the pack and price functions are fakes, and everything is written in temporary folders.
"""

import json
import os
import sys
import unittest
import unittest.mock
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import test_flows  # noqa: E402
from orchestra_core import flows, packs, personas, routines  # noqa: E402
from test_flows import flow_of  # noqa: E402

PACK = {"schema": 1, "max_usd": 2, "steps": [{"id": "p", "run": ["true"]}]}
RUN = 'id = "p"\npack = "toy:check"\ninput = { spec = "a.md" }'


class Parse(unittest.TestCase):
    def test_the_new_keys(self):
        r = routines.parse_routine('name = "f"\n' + flow_of(RUN + '\noptional = true\nunless = "skip"'))
        self.assertEqual((r["step"][0]["pack"], r["step"][0]["optional"]), ("toy:check", True))

    def test_what_is_refused(self):
        for step, regex in (('id = "a"\npack = "toy"', "<persona>:<job>"),
                            ('id = "a"\npack = "toy:check"\nrun = "x"', "exactly one of"),
                            ('id = "a"\ncheck = ["true"]\noptional = true', "only with run or pack"),
                            ('id = "a"\nrun = "x"\noptional = "yes"', "true or false"),
                            ('id = "a"\ncheck = ["true"]\nunless = "a b"', "name of a flow input")):
            with self.subTest(step=step):
                with self.assertRaisesRegex(routines.RoutineError, regex):
                    routines.parse_routine('name = "f"\n' + flow_of(step))


class Case(test_flows.FlowCase):
    """FlowCase with one persona, `toy`, that has the job `check`."""

    def setUp(self):
        super().setUp()
        plugins = self.base / "plugins"
        (plugins / "orchestra").mkdir(parents=True)
        (plugins / "toy" / "packs").mkdir(parents=True)
        (plugins / "toy" / "persona.json").write_text(json.dumps({"id": "toy", "jobs": {"check": "packs/check.json"}}))
        (plugins / "toy" / "packs" / "check.json").write_text(json.dumps(PACK))
        for patch in (unittest.mock.patch.object(personas, "PLUGIN_ROOT", plugins / "orchestra"),
                      unittest.mock.patch.object(packs, "PLUGIN_ROOT", plugins / "orchestra"),
                      unittest.mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.base / "config"),
                                                            "CLAUDE_PLUGIN_DATA": str(self.data)})):
            patch.start()
            self.addCleanup(patch.stop)
        self.switch(["toy"])
        (self.repo / "a.md").write_text("a\n")
        self.pack_calls: list = []
        self.answer = {"status": "pass", "result": {"n": 1}, "sessions": ["s1"]}

    def switch(self, ids):
        (self.data / "settings.json").write_text(json.dumps({"personas.enabled": ids}))

    def pack(self, data_dir, pack, input_file, session, model, project, max_usd, started):
        self.pack_calls.append((pack, json.loads(Path(input_file).read_text()), max_usd))
        started("run-1")
        return self.answer

    def go(self, run_id, **seams):
        seams.setdefault("pack_fn", self.pack)
        return super().go(run_id, **seams)


class PackStep(Case):
    def test_it_runs_charges_and_hands_on_its_result_and_outputs(self):
        self.answer["result"] = {"n": 1, "outputs": ["a.md", "../x", "/etc/hosts", "none.md", 3]}
        self.routine("f", flow_of(RUN, 'id = "say"\nneeds = ["p"]\nask = "{p.result}"'))
        state = self.run_flow("f")
        node = self.node(state, "p")
        self.assertEqual((node["kind"], node["status"], node["outputs"], node["cost_usd"]), ("pack", "pass", ["a.md"], "1"))
        self.assertEqual(node["sessions"], ["s1"])
        pack, given, cap = self.pack_calls[0]
        self.assertEqual((pack, given, cap), ("toy:check", {"spec": "a.md", "root": str(self.repo.resolve())}, "2"))
        self.assertEqual(json.loads(state["question"]["text"]), self.answer["result"])

    def test_the_cap_is_what_the_flow_has_left_when_that_is_lower(self):
        self.routine("f", "budget_usd = 1.5\n" + flow_of(RUN))
        self.run_flow("f")
        self.assertEqual(self.pack_calls[0][2], "1.5")

    def test_a_pack_that_does_not_pass_fails_the_step_and_is_charged(self):
        self.answer = {"status": "fail", "error": "boom", "result": None, "sessions": ["s1"]}
        self.routine("f", flow_of(RUN))
        state = self.run_flow("f")
        self.assertEqual(state["status"], "fail")
        node = self.node(state, "p")
        self.assertEqual((node["status"], node["cost_usd"]), ("fail", "1"))
        self.assertIn("boom", node["note"])

    def test_a_budget_stop_stops_the_flow(self):
        self.answer = {"status": "stopped", "error": "budget: spent", "result": "stopped (budget)", "sessions": []}
        self.routine("f", flow_of(RUN))
        state = self.run_flow("f")
        self.assertEqual(state["status"], "stopped")
        self.assertTrue(state["tree"]["note"].startswith("budget:"))

    def test_a_persona_that_is_off_is_refused_unless_the_step_is_optional(self):
        self.switch([])
        self.routine("f", flow_of(RUN))
        with self.assertRaisesRegex(flows.FlowError, "switched off"):
            self.make("f")
        self.routine("g", flow_of(RUN + "\noptional = true"))
        state = self.run_flow("g")
        self.assertEqual((state["status"], self.node(state, "p")["status"], state["steps_run"]), ("pass", "not run", 0))
        self.assertEqual(self.pack_calls, [])
        self.switch(["toy"])
        self.routine("h", flow_of('id = "p"\npack = "toy:nothing"\noptional = true'))
        self.assertIn("no job", self.node(self.run_flow("h"), "p")["note"])

    def test_flow_stop_stops_the_pack_and_charges_it(self):
        self.routine("f", flow_of(RUN))
        rid = self.make("f")
        with flows.update(self.data, rid) as box:
            box["data"]["tree"]["children"][0].update(status="running", pack_run="run-1")
        with unittest.mock.patch.object(packs, "stop") as stop, \
                unittest.mock.patch.object(packs, "_load_state", return_value={"sessions": [{"session": "s9"}]}), \
                unittest.mock.patch.object(flows, "price_sessions", return_value=(Decimal("0.5"), [])):
            state = flows.stop(self.data, rid)
        stop.assert_called_once_with(self.data, "run-1")
        self.assertEqual(state["status"], "stopped")
        self.assertEqual((self.node(state, "p")["cost_usd"], self.node(state, "p")["sessions"]), ("0.5", ["s9"]))


class Result(Case):
    def test_a_check_hands_on_its_whole_standard_output(self):
        self.routine("f", flow_of('id = "a"\ncheck = ["seq 1 40; echo noise >&2"]',
                                  'id = "b"\ncheck = ["printf %s {a.result} | grep -c . | grep -qx 40"]',
                                  'id = "say"\nask = "{a.result}"'))
        state = self.run_flow("f")
        self.assertEqual(self.node(state, "b")["status"], "pass", flows.report_text(state))
        self.assertEqual(state["question"]["text"], "".join(f"{i}\n" for i in range(1, 41)))

    def test_a_long_output_is_cut_and_says_so(self):
        self.routine("f", flow_of('id = "a"\ncheck = ["printf %030000d 0"]'))
        result = self.node(self.run_flow("f"), "a")["result"]
        self.assertEqual(len(result), flows.RESULT_MAX)
        self.assertTrue(result.endswith(flows.RESULT_CUT))

    def test_an_unknown_result_fails_the_step(self):
        self.routine("f", flow_of('id = "say"\nask = "{nothing.result}"'))
        state = self.run_flow("f")
        self.assertEqual(state["status"], "fail")
        self.assertIn("unknown placeholder {nothing.result}", self.node(state, "say")["note"])


class OptionsFrom(Case):
    """An ask step whose options are the lines a check step printed (`options_from`)."""

    def flow(self, printed, extra=()):
        self.routine("f", flow_of(f'id = "a"\ncheck = ["printf \'{printed}\'"]',
                                  'id = "pick"\nask = "which?"\noptions_from = "a"', *extra))
        rid = self.make("f")
        return rid, self.go(rid)

    def resume(self, rid, answer):
        with unittest.mock.patch.object(flows, "launch"):
            return flows.resume(self.data, rid, answer)

    def test_the_lines_are_the_options_and_one_of_them_is_taken(self):
        rid, state = self.flow(r" A \n\n  B\na\n", ['id = "say"\nneeds = ["pick"]\nask = "{pick.answer}"'])
        self.assertEqual(state["question"]["options"], ["A", "B"])
        self.assertEqual(self.node(state, "pick")["options"], ["A", "B"])
        with self.assertRaisesRegex(flows.FlowError, "not one of the options"):
            self.resume(rid, "C")
        self.resume(rid, "b")
        state = self.go(rid)
        self.assertEqual((self.node(state, "pick")["answer"], state["question"]["text"]), ("B", "B"))

    def test_stop_ends_the_run(self):
        rid, _ = self.flow(r"A\nB\n")
        self.assertEqual(self.resume(rid, "stop")["status"], "stopped")

    def test_lines_that_make_no_choice_fail_the_ask_step(self):
        for printed, why in ((r"A\nA\n", "fewer than two"), ("", "fewer than two"),
                             (r"\n".join(str(i) for i in range(11)), "the most is 10"),
                             (r"A\n" + "x" * 41, "over 40 characters")):
            with self.subTest(printed=printed):
                _, state = self.flow(printed)
                self.assertEqual((state["status"], self.node(state, "pick")["status"]), ("fail", "fail"))
                self.assertIn(why, self.node(state, "pick")["note"])

    def test_an_answer_that_is_not_an_option_is_never_a_choice(self):
        for damaged in (None, "C"):
            with self.subTest(answer=damaged):
                rid, _ = self.flow(r"A\nB\n", ['id = "say"\nneeds = ["pick"]\nask = "{pick.answer}"'])
                with flows.update(self.data, rid) as box:
                    box["data"]["tree"]["children"][1].update(status="pass", answer=damaged)
                    box["data"].update(status="running", question=None)
                state = self.go(rid)
                self.assertEqual(self.node(state, "say")["status"], "fail")
                self.assertIn("missing or not one of its options", self.node(state, "say")["note"])

    def test_check_and_show_know_the_key(self):
        self.flow(r"A\nB\n")
        self.assertIn("the lines of step a", routines.show("f", self.repo, self.data))
        self.assertEqual(routines.check(self.repo, self.data, "f"), [])
        first = 'id = "a"\ncheck = ["true"]'
        for steps, why in (((first, 'id = "b"\ncheck = ["true"]\noptions_from = "a"'), "only with ask"),
                           ((first, 'id = "b"\nask = "?"\noptions = ["x", "y"]\noptions_from = "a"'), "never both"),
                           ((first, 'id = "b"\nask = "?"\noptions_from = "z"'), "earlier check step"),
                           (('id = "a"\nask = "?"', 'id = "b"\nask = "?"\noptions_from = "a"'), "must name a check"),
                           ((first, 'id = "b"\nask = "?"\noptions_from = 3'), "earlier check step")):
            with self.subTest(steps=steps):
                with self.assertRaisesRegex(routines.RoutineError, why):
                    routines.parse_routine('name = "f"\n' + flow_of(*steps))
        r = routines.parse_routine('name = "f"\n' + flow_of(first, 'id = "b"\nask = "?"\noptions_from = "a"'))
        self.assertEqual(r["step"][1]["needs"], ["a"])


class NotRun(Case):
    def test_unless(self):
        self.routine("f", flow_of('id = "a"\nunless = "skip"\ncheck = ["true"]',
                                  'id = "b"\nneeds = ["a"]\ncheck = ["true"]', 'id = "c"\ncheck = ["true"]'))
        for value in ("1", "True", "yes", "ON"):
            state = self.run_flow("f", {"skip": value})
            self.assertEqual([self.node(state, s)["status"] for s in "abc"], ["not run", "not run", "pass"])
            self.assertEqual((state["status"], state["steps_run"]), ("pass", 1))
            self.assertIn("needs a, which did not run", self.node(state, "b")["note"])
            self.assertIn("did not run:\na: the input skip is set", state["tree"]["note"])
            self.assertIn("not run a", flows.report_text(state))
        self.assertEqual(self.node(self.run_flow("f", {"skip": "no"}), "a")["status"], "pass")

    def test_an_optional_routine_that_is_missing_and_a_resume_that_finds_it(self):
        self.routine("f", flow_of('id = "a"\nrun = "ghost"\noptional = true', 'id = "q"\nask = "go?"',
                                  'id = "b"\ncheck = ["false"]'))
        rid = self.make("f")
        state = self.go(rid)
        self.assertEqual(self.node(state, "a")["status"], "not run")
        self.assertIn("ghost", self.node(state, "a")["note"])
        with unittest.mock.patch.object(flows, "launch"):
            flows.resume(self.data, rid, "yes")
        self.routine("ghost", flow_of('id = "x"\ncheck = ["true"]'))
        state = self.go(rid)
        self.assertEqual(self.node(state, "a")["status"], "pass", flows.report_text(state))

    def test_a_broken_optional_routine_is_still_refused(self):
        self.routine("ghost", "kind = 7\n")
        self.routine("f", flow_of('id = "a"\nrun = "ghost"\noptional = true'))
        with self.assertRaises(flows.FlowError):
            self.make("f")

    def test_else_run_says_so(self):
        self.routine("real", flow_of('id = "x"\ncheck = ["true"]'))
        self.routine("f", flow_of('id = "a"\nrun = "ghost"\nelse_run = "real"'))
        note = self.node(self.run_flow("f"), "a")["note"]
        self.assertIn("ran real instead of ghost", note)

    def test_else_run_is_not_reported_as_run_when_nothing_ran(self):
        self.routine("real", flow_of('id = "x"\ncheck = ["true"]'))
        self.routine("f", flow_of('id = "none"\ncheck = ["echo \'[]\'"]\nitems = true',
                                  'id = "a"\nfor_each = "none.outputs"\nrun = "ghost"\nelse_run = "real"'))
        note = self.node(self.run_flow("f"), "a")["note"]
        self.assertIn("nothing to repeat over", note)
        self.assertNotIn("ran real", note)
        self.routine("g", flow_of('id = "a"\nrun = "ghost"\nelse_run = "real"\ninput = { x = "{none.outputs}" }'))
        state = self.go(self.make("g", {"none": ""}))
        self.assertNotIn("ran real", self.node(state, "a")["note"])

    def test_show_and_check_know_the_new_keys(self):
        self.routine("f", flow_of(RUN + '\noptional = true\nunless = "skip"'))
        shown = routines.show("f", self.repo, self.data)
        for want in ("p: pack toy:check", "optional  true", "unless    skip", "input     spec = a.md"):
            self.assertIn(want, shown)
        self.assertEqual(routines.check(self.repo, self.data, "f"), [])
        self.routine("g", flow_of('id = "p"\npack = "nobody:check"'))
        self.assertIn("no plugin nobody", routines.check(self.repo, self.data, "g")[0])


if __name__ == "__main__":
    unittest.main()
