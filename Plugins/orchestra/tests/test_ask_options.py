"""Choices in a flow's `ask` step: `options = [...]` (orchestra_core/flows.py, routines.py)."""
import re
import sys
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import test_flows  # noqa: E402
FlowCase, flow_of = test_flows.FlowCase, test_flows.flow_of
from orchestra_core import flows, routines  # noqa: E402

ASK = 'id = "pick"\nask = "Which one?"\noptions = ["A", "B", "stop"]'
USE = 'id = "use"\nneeds = ["pick"]\ncheck = ["echo chose-{pick.answer}"]'


class Parse(FlowCase):
    def bad(self, step, msg):
        self.routine("f", flow_of(step))
        with self.assertRaisesRegex(routines.RoutineError, msg):
            routines.load("f", self.repo, self.data)

    def test_options_parse_and_are_trimmed(self):
        self.routine("f", flow_of('id = "p"\nask = "Q?"\noptions = [" A ", "B"]'))
        self.assertEqual(routines.load("f", self.repo, self.data)["step"][0]["options"], ["A", "B"])

    def test_bad_options_are_refused(self):
        self.bad('id = "p"\ncheck = ["true"]\noptions = ["A", "B"]', "only with ask")
        self.bad('id = "p"\nask = "Q"\noptions = ["A"]', "two or more")
        self.bad('id = "p"\nask = "Q"\noptions = "A"', "two or more")
        self.bad('id = "p"\nask = "Q"\noptions = ["A", "a"]', "different")
        self.bad('id = "p"\nask = "Q"\noptions = ["A", ""]', "non-empty")


class Run(FlowCase):
    def paused(self):
        self.routine("f", flow_of(ASK, USE))
        rid = self.make("f")
        state = self.go(rid)
        self.assertEqual(state["status"], "paused")
        self.assertEqual(state["question"]["options"], ["A", "B", "stop"])
        return rid

    def resume(self, rid, answer):
        with unittest.mock.patch.object(flows, "launch"):
            return flows.resume(self.data, rid, answer)

    def test_a_later_step_reads_the_choice(self):
        rid = self.paused()
        self.resume(rid, " b ")  # matched without case or spaces, stored as the option
        state = self.go(rid)
        self.assertEqual(state["status"], "pass")
        self.assertEqual(self.node(state, "pick")["answer"], "B")
        self.assertEqual(self.check_calls, ['echo chose-"${ORCHESTRA_V0}"'])
        self.assertIn("chose-B", self.node(state, "use")["note"])

    def test_an_answer_outside_the_options_is_refused_and_the_run_keeps_waiting(self):
        rid = self.paused()
        for bad in ("C", "yes", "no", ""):
            with self.assertRaises(flows.FlowError):
                self.resume(rid, bad)
        state = flows.load(self.data, rid)
        self.assertEqual(state["status"], "paused")
        self.assertEqual(self.node(state, "pick")["status"], "paused")
        self.assertIsNone(self.node(state, "pick")["answer"])

    def test_stop_ends_the_run(self):
        rid = self.paused()
        state = self.resume(rid, "stop")
        self.assertEqual(state["status"], "stopped")
        self.assertEqual(self.check_calls, [])
        with self.assertRaisesRegex(flows.FlowError, "declined"):
            self.resume(rid, "A")

    def test_stop_ends_the_run_even_when_it_is_not_listed(self):
        self.routine("f", flow_of('id = "pick"\nask = "Which?"\noptions = ["A", "B"]', USE))
        rid = self.make("f")
        self.go(rid)
        self.assertEqual(self.resume(rid, "Stop")["status"], "stopped")

    def test_a_missing_or_unreadable_answer_is_never_a_choice(self):
        rid = self.paused()
        state = flows.load(self.data, rid)
        node = self.node(state, "pick")
        for answer in (None, "", "C"):  # a state file that was edited or damaged
            node.update(status="pass", answer=answer)
            with flows.update(self.data, rid) as box:
                box["data"] = {**state, "status": "running", "question": None}
            end = self.go(rid)
            self.assertEqual(end["status"], "fail", answer)
            self.assertIn("not one of its options", self.node(end, "use")["note"])
            self.assertEqual(self.check_calls, [])
            with flows.update(self.data, rid) as box:
                box["data"] = state
            node = self.node(state, "pick")


class YesNoUnchanged(FlowCase):
    def test_a_plain_ask_takes_any_answer_and_no_ends_it(self):
        self.routine("f", flow_of('id = "go"\nask = "Carry on?"', 'id = "done"\nneeds = ["go"]\ncheck = ["echo {go.answer}"]'))
        rid = self.make("f")
        state = self.go(rid)
        self.assertEqual(state["question"], {"path": "go", "text": "Carry on?"})
        with unittest.mock.patch.object(flows, "launch"):
            flows.resume(self.data, rid, "whatever you like")
        state = self.go(rid)
        self.assertEqual((state["status"], self.node(state, "go")["answer"]), ("pass", "whatever you like"))
        rid = self.make("f")
        self.go(rid)
        with unittest.mock.patch.object(flows, "launch"):
            self.assertEqual(flows.resume(self.data, rid, "No")["status"], "stopped")


class Cli(test_flows.CliTest):
    def test_options_are_printed_and_a_wrong_answer_is_refused(self):
        self.routine("q", flow_of(ASK, USE))
        rid = re.search(r"\(run (\S+)\)", self.cli("flow-start", "--session", "s", "q").stdout).group(1)
        waited = self.cli("flow-wait", "--run", rid, "--wait", "60")
        self.assertIn("Options: A, B, stop, or stop", waited.stdout)
        refused = self.cli("flow-resume", "--run", rid, "--answer", "C")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("not one of the options", refused.stdout)
        self.assertEqual(self.cli("flow-resume", "--run", rid, "--answer", "A").returncode, 0)
        done = self.cli("flow-wait", "--run", rid, "--wait", "60")
        self.assertIn("RESULT: pass", done.stdout)
        self.assertIn("chose-A", done.stdout)


if __name__ == "__main__":
    unittest.main()
