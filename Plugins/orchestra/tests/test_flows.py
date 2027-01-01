"""Flow routines: steps one after another, with limits and a cost tree (orchestra_core/flows.py).

No real model: the agent, drive and price functions are fakes passed to `flows.execute`. Everything is written in
temporary folders; CLAUDE_HUB_DIR points into one of them, so nothing reaches ~/.claude/hub.
"""

import functools
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import appdata, flows, ledger, routines, runner, views  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

from test_build import git, make_repo  # noqa: E402
from test_ledger import record, write_jsonl  # noqa: E402
from test_qagate import PASS, UNSURE, FakeQa  # noqa: E402

HEAD = 'kind = "flow"\n'
SKILL = "---\nname: writer\napplies: writing files\n---\n## Rules\n- Write what the input asks.\n"

PAUSE_FLOW = """kind = "flow"
[[step]]
id = "lint"
check = ["true"]
[[step]]
id = "make"
agent = "writer"
input = { files = "docs" }
[[step]]
id = "approve"
needs = ["make"]
ask = "Go on with {make.outputs}?"
[[step]]
id = "verify"
needs = ["approve"]
for_each = "make.outputs"
check = ["test -f {item}"]
"""


def flow_of(*steps: str) -> str:
    return HEAD + "".join(f"[[step]]\n{s}\n" for s in steps)


class ParseTest(unittest.TestCase):
    def parse(self, text: str) -> dict:
        return routines.parse_routine('name = "f"\n' + text)

    def bad(self, text: str, regex: str):
        with self.assertRaisesRegex(routines.RoutineError, regex):
            self.parse(text)

    def test_a_good_flow_gets_its_defaults(self):
        r = self.parse(flow_of('id = "a"\nagent = "writer"', 'id = "b"\ncheck = ["true"]',
                                           'id = "c"\nrun = "x"\nfor_each = "a.outputs"'))
        a, b, c = r["step"]
        self.assertEqual((a["tier"], a["on_fail"], a["needs"]), ("cheap", "stop", []))
        self.assertEqual(b["check_timeout"], 600)
        self.assertEqual(c["needs"], ["a"])  # for_each implies its step in needs

    def test_flow_keys(self):
        self.bad(HEAD + "colour = 1\n[[step]]\nid = 'a'\ncheck = ['true']", "Unknown key 'colour'")
        self.bad(HEAD, "needs one or more steps")
        for budget in ("0", "-1", "true", '"5"'):
            self.bad(f"budget_usd = {budget}\n" + flow_of('id = "a"\ncheck = ["true"]'), "budget_usd")
        self.parse("budget_usd = 2.5\n" + flow_of('id = "a"\ncheck = ["true"]'))
        self.bad('kind = "other"\n', "'implementation', 'conduct' or 'flow'")

    def test_step_keys(self):
        cases = [
            ('id = "a"', "exactly one of"),
            ('id = "a"\ncheck = ["true"]\nask = "x"', "exactly one of"),
            ('check = ["true"]', "needs an 'id'"),
            ('id = "a.b"\ncheck = ["true"]', "needs an 'id'"),
            ('id = "a"\ncheck = ["true"]\ncolour = 1', "Unknown key 'colour'"),
            ('id = "a"\ncheck = []', "non-empty list"),
            ('id = "a"\ncheck = ["true"]\nneeds = ["later"]', "not an earlier step"),
            ('id = "a"\ncheck = ["true"]\nfor_each = "x.outputs"', "for_each"),
            ('id = "a"\ncheck = ["true"]\ninput = { k = "v" }', "only with run or agent"),
            ('id = "a"\nrun = "x"\ninput = { k = 1 }', "string values"),
            ('id = "a"\nrun = "x"\ntier = "strong"', "only with agent"),
            ('id = "a"\nagent = "x"\ntier = "mid"', "'cheap' or 'strong'"),
            ('id = "a"\ncheck = ["true"]\non_fail = "go"', "'stop' or 'continue'"),
            ('id = "a"\ncheck = ["true"]\ncheck_timeout = 5', "between 30 and 14400"),
            ('id = "a"\nrun = "x"\ncheck_timeout = 60', "only with check"),
        ]
        for step, regex in cases:
            with self.subTest(step=step):
                self.bad(flow_of(step), regex)

    def test_ids_are_unique_and_for_each_needs_an_earlier_step(self):
        self.bad(flow_of('id = "a"\ncheck = ["true"]', 'id = "a"\ncheck = ["true"]'), "used twice")
        self.bad(flow_of('id = "a"\nask = "x"\nfor_each = "a.outputs"'), "for_each")


class FlowCase(unittest.TestCase):
    """A scratch repository and data folder, routines in the data folder, and fakes for the model."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = unittest.mock.patch.dict(os.environ, {"CLAUDE_HUB_DIR": str(self.base / "hub")})
        env.start()
        self.addCleanup(env.stop)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        (self.data / "routines").mkdir(parents=True)
        (self.data / "skills").mkdir()
        (self.data / "skills" / "writer.md").write_text(SKILL)
        self.settings = cfg.load_defaults()
        self.agent_calls: list = []
        self.agent_files: list[str] = []
        self.check_calls: list[str] = []
        self.cost = Decimal("1")
        self.missing: list[str] = []
        self.priced: list = []

    def routine(self, name: str, text: str) -> None:
        (self.data / "routines" / f"{name}.toml").write_text(text)

    def agent(self, agent, prompt, cwd, model, log_path):
        self.agent_calls.append((agent, prompt))
        n = len(self.agent_calls)
        for f in self.agent_files or [f"docs/out{n}.md"]:
            p = Path(cwd) / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"{n}\n")
        return "ok", f"agent-{n}"

    def check(self, cmd, cwd, timeout, env=None):
        self.check_calls.append(cmd)
        return flows.run_shell(cmd, cwd, timeout, env)

    def price(self, headless):
        self.priced.append([h["session"] for h in headless])
        return self.cost * len(headless), list(self.missing)

    def make(self, name: str, inputs: dict | None = None) -> str:
        return flows.create(self.data, self.repo, "sess", name, inputs or {}, self.settings)["run_id"]

    def go(self, run_id: str, **seams) -> dict:
        seams.setdefault("agent_fn", self.agent)
        seams.setdefault("check_fn", self.check)
        seams.setdefault("price_fn", self.price)
        return flows.execute(self.data, run_id, self.settings, **seams)

    def run_flow(self, name: str, inputs: dict | None = None, **seams) -> dict:
        return self.go(self.make(name, inputs), **seams)

    def node(self, state: dict, path: str) -> dict:
        got = flows.find(state["tree"], path)
        self.assertIsNotNone(got, path)
        return got


class ListingTest(FlowCase):
    def test_list_show_and_check(self):
        self.routine("feat", 'name = "feat"\nkind = "flow"\nbudget_usd = 4\n[[step]]\nid = "a"\ncheck = ["true"]\n'
                             '[[step]]\nid = "b"\nneeds = ["a"]\nagent = "writer"\ninput = { files = "docs" }\n')
        listing = routines.listing(self.repo, self.data)
        self.assertRegex(listing, r"feat\s+flow\s+yours\s+2 step\(s\)")
        shown = routines.show("feat", self.repo, self.data)
        for want in ("a: check true", "b: agent writer (cheap)", "needs     a", "input     files = docs", "on_fail   stop",
                     "$4"):
            self.assertIn(want, shown)
        self.assertEqual(routines.check(self.repo, self.data, "feat"), [])

    def test_check_reports_the_call_graph(self):
        self.routine("cyc-a", flow_of('id = "x"\nrun = "cyc-b"'))
        self.routine("cyc-b", flow_of('id = "y"\nrun = "cyc-a"'))
        problems = routines.check(self.repo, self.data, "cyc-a")
        self.assertEqual(len(problems), 1)
        self.assertIn("cyc-a -> cyc-b -> cyc-a", problems[0])

    def test_app_data_leaves_a_flow_out_and_never_defaults_to_it(self):
        self.routine("feat", flow_of('id = "a"\ncheck = ["true"]'))
        self.routine("plain", 'check = ["true"]\n')
        library = appdata.library(self.data, self.repo)
        own = {r["name"]: r["kind"] for r in library["routines"] if not routines.persona_of(r["name"])}
        self.assertEqual(own, {"plain": "build"})
        (self.data / "app-defaults.json").write_text('{"build_routine": "feat"}')
        self.assertEqual(appdata.default_routine(self.data, self.repo), "")
        (self.data / "app-defaults.json").write_text('{"build_routine": "plain"}')
        self.assertEqual(appdata.default_routine(self.data, self.repo), "plain")


class GraphTest(FlowCase):
    def graph(self, name):
        return flows.graph(name, self.repo, self.data, self.settings)

    def bad(self, name, regex):
        with self.assertRaisesRegex(flows.FlowError, regex):
            self.graph(name)

    def test_what_a_flow_cannot_reach(self):
        self.routine("a", flow_of('id = "x"\nrun = "nowhere"'))
        self.bad("a", "nowhere")
        self.routine("conductor", 'kind = "conduct"\nunit = "release"\n')
        self.routine("b", flow_of('id = "x"\nrun = "conductor"'))
        self.bad("b", "conduct routine")
        self.routine("c", flow_of('id = "x"\nagent = "nope"'))
        self.bad("c", "no implementation skill 'nope'")
        self.routine("plain", 'check = ["true"]\n')
        self.bad("plain", "not a flow routine")

    def test_cycle_shows_its_path(self):
        self.routine("a", flow_of('id = "x"\nrun = "b"'))
        self.routine("b", flow_of('id = "y"\nrun = "a"'))
        self.bad("a", "a -> b -> a")
        self.routine("self", flow_of('id = "z"\nrun = "self"'))
        self.bad("self", "self -> self")

    def test_depth_counts_flows_only(self):
        for i in (1, 2, 3):
            self.routine(f"d{i}", flow_of(f'id = "s"\nrun = "d{i + 1}"'))
        self.routine("d4", flow_of('id = "s"\ncheck = ["true"]'))
        self.bad("d1", "nested 4 deep")
        self.settings["flows.max_depth"] = 4
        self.assertEqual(list(self.graph("d1")), ["d1", "d2", "d3", "d4"])
        # an implementation routine at the bottom adds none
        self.settings["flows.max_depth"] = 3
        self.routine("plain", 'check = ["true"]\n')
        self.routine("d3", flow_of('id = "s"\nrun = "plain"'))
        self.assertIn("plain", self.graph("d1"))


class RunTest(FlowCase):
    def test_pause_resume_yes(self):
        self.routine("feat", PAUSE_FLOW)
        self.agent_files = ["docs/a.md", "docs/b.md"]
        rid = self.make("feat")
        state = self.go(rid)
        self.assertEqual(state["status"], "paused")
        self.assertEqual(state["question"], {"path": "approve", "text": "Go on with docs/a.md docs/b.md?"})
        self.assertEqual(self.node(state, "approve")["status"], "paused")
        self.assertEqual(state["steps_run"], 2)  # the question is not a step that runs
        self.assertIn("RESULT: paused", (flows.flow_dir(self.data, rid) / "report.md").read_text())
        rows = [r for r in views.list_runs(self.data) if r["session"] == "flows"]
        self.assertEqual([(r["run"], r["kind"], r["title"], r["result"]) for r in rows],
                         [(rid, "flow", "feat", "unfinished")])
        with self.assertRaises(flows.FlowError):  # the answer is required
            flows.resume(self.data, rid, None)
        with unittest.mock.patch.object(flows, "launch") as launch:
            flows.resume(self.data, rid, "yes")
        launch.assert_called_once()
        state = self.go(rid)
        self.assertEqual(state["status"], "pass")
        self.assertEqual(len(self.agent_calls), 1)  # a step that passed is not run again
        self.assertEqual(self.node(state, "approve")["answer"], "yes")
        self.assertEqual([self.node(state, f"verify[{i}]")["status"] for i in (1, 2)], ["pass", "pass"])
        self.assertEqual(self.node(state, "verify")["kind"], "each")
        self.assertEqual(self.node(state, "verify")["outputs"], [])
        self.assertEqual(state["steps_run"], 4)
        prompt = self.agent_calls[0][1]
        self.assertIn("## Rules\n- Write what the input asks.", prompt)
        self.assertIn("## files\ndocs", prompt)
        self.assertTrue(prompt.endswith("Change only what these ask."))
        self.assertEqual(self.agent_calls[0][0], "foundry:implement")  # the implementation pack's draft agent
        self.assertEqual(self.node(state, "make")["outputs"], ["docs/a.md", "docs/b.md"])

    def test_resume_no_declines_and_ends_stopped(self):
        self.routine("feat", PAUSE_FLOW)
        rid = self.make("feat")
        self.go(rid)
        with unittest.mock.patch.object(flows, "launch") as launch:
            state = flows.resume(self.data, rid, " No ")
        launch.assert_not_called()
        self.assertEqual(state["status"], "stopped")
        node = self.node(state, "approve")
        self.assertEqual((node["status"], node["note"]), ("skipped", "declined"))
        with self.assertRaisesRegex(flows.FlowError, "declined"):
            flows.resume(self.data, rid, None)
        row = next(r for r in views.list_runs(self.data) if r["session"] == "flows")
        self.assertEqual(row["result"], "fail")

    def test_no_items_passes_with_nothing_done(self):
        self.routine("e", flow_of('id = "a"\ncheck = ["echo \'[]\'"]\nitems = true',
                                  'id = "b"\nneeds = ["a"]\nfor_each = "a.outputs"\ncheck = ["false"]'))
        state = self.run_flow("e")
        self.assertEqual(state["status"], "pass")
        self.assertIn("nothing to repeat over", self.node(state, "b")["note"])
        self.assertEqual(self.check_calls, ["echo '[]'"])

    def test_for_each_repeats_in_numeric_order(self):
        self.routine("n", flow_of('id = "make"\nagent = "writer"',
                                  'id = "look"\nneeds = ["make"]\nfor_each = "make.outputs"\ncheck = ["echo {item}"]'))
        self.agent_files = ["docs/queue/tickets/9.md", "docs/queue/tickets/10.md", "docs/queue/tickets/2.md"]
        state = self.run_flow("n")
        self.assertEqual(state["status"], "pass")
        order = [self.node(state, f"look[{i}]")["note"].strip() for i in (1, 2, 3)]
        self.assertEqual(order, ["docs/queue/tickets/2.md", "docs/queue/tickets/9.md", "docs/queue/tickets/10.md"])

    def test_placeholders_are_quoted_in_checks(self):
        self.routine("q", flow_of('id = "say"\ncheck = ["echo {idea}"]', 'id = "make"\nagent = "writer"',
                                  'id = "look"\nneeds = ["make"]\ncheck = ["test -f {make.outputs}"]'))
        self.agent_files = ["docs/a;touch pwned"]
        state = self.run_flow("q", {"idea": "x; touch pwned"})
        self.assertEqual(state["status"], "pass")
        self.assertFalse((self.repo / "pwned").exists())
        self.assertIn("x; touch pwned", self.node(state, "say")["note"])
        self.assertEqual(self.check_calls[1], 'test -f "${ORCHESTRA_V0}"')

    def test_quotes_around_a_placeholder_run_nothing(self):
        self.routine("qq", flow_of("""id = "say"\ncheck = ["echo \\"{idea}\\"", "echo '{idea}'", "sh -c 'echo {idea}'"]"""))
        state = self.run_flow("qq", {"idea": "$(touch pwned) `touch pwned` '; touch pwned; '"})
        self.assertEqual(state["status"], "pass")
        self.assertFalse((self.repo / "pwned").exists())

    def test_unknown_placeholders_fail_the_step_and_other_braces_stay(self):
        self.routine("u", flow_of('id = "a"\ncheck = ["echo {item}"]'))
        state = self.run_flow("u")
        self.assertEqual(state["status"], "fail")
        self.assertIn("{item}", self.node(state, "a")["note"])
        self.routine("v", flow_of('id = "a"\ncheck = ["echo {x,y} ${HOME:+home}"]'))
        state = self.run_flow("v")
        self.assertEqual(state["status"], "pass")
        self.assertEqual(self.check_calls[-1], "echo {x,y} ${HOME:+home}")  # not placeholders: left as they are
        self.routine("w", flow_of('id = "a"\ncheck = ["echo {idea}"]'))
        with self.assertRaisesRegex(flows.FlowError, r"\{idea\}.*--input idea="):
            self.make("w")

    def test_on_fail(self):
        self.routine("c", flow_of('id = "bad"\ncheck = ["false"]\non_fail = "continue"',
                                  'id = "dep"\nneeds = ["bad"]\ncheck = ["true"]', 'id = "free"\ncheck = ["true"]'))
        state = self.run_flow("c")
        self.assertEqual(state["status"], "fail")  # the flow goes on, and its final status is still fail
        self.assertEqual([self.node(state, i)["status"] for i in ("bad", "dep", "free")], ["fail", "skipped", "pass"])
        self.assertIn("failed (exit 1): false", self.node(state, "bad")["note"])
        self.routine("s", flow_of('id = "bad"\ncheck = ["false"]', 'id = "never"\ncheck = ["true"]'))
        state = self.run_flow("s")
        self.assertEqual(state["status"], "fail")
        self.assertEqual(self.node(state, "never")["status"], "pending")

    def test_a_failed_child_stops_the_rest_unless_on_fail_continue(self):
        self.agent_files = ["docs/a.md", "docs/b.md"]
        self.routine("e", flow_of('id = "make"\nagent = "writer"',
                                  'id = "each"\nfor_each = "make.outputs"\ncheck = ["false {item}"]'))
        state = self.run_flow("e")
        self.assertEqual([self.node(state, f"each[{i}]")["status"] for i in (1, 2)], ["fail", "pending"])
        self.routine("e2", flow_of('id = "make"\nagent = "writer"',
                                   'id = "each"\nfor_each = "make.outputs"\ncheck = ["false {item}"]\n'
                                   'on_fail = "continue"'))
        state = self.run_flow("e2")
        self.assertEqual([self.node(state, f"each[{i}]")["status"] for i in (1, 2)], ["fail", "fail"])

    def test_agent_failure_is_tried_once_more(self):
        self.routine("a", flow_of('id = "w"\nagent = "writer"\ntier = "strong"'))
        calls = []

        def flaky(agent, prompt, cwd, model, log_path):
            calls.append(agent)
            if len(calls) == 1:
                raise runner.RunnerError("boom")
            return "ok", "agent-2"
        state = self.run_flow("a", agent_fn=flaky)
        self.assertEqual(state["status"], "pass")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(self.node(state, "w")["sessions"], ["agent-2"])

        def broken(agent, prompt, cwd, model, log_path):
            raise runner.RunnerError("boom")
        state = self.run_flow("a", agent_fn=broken)
        self.assertEqual(state["status"], "fail")
        self.assertEqual(self.node(state, "w")["note"], "boom")

    def test_step_limit_stops_and_resumes_when_raised(self):
        self.routine("t", flow_of('id = "a"\ncheck = ["echo 1"]', 'id = "b"\ncheck = ["echo 2"]',
                                  'id = "c"\ncheck = ["echo 3"]'))
        self.settings["flows.max_steps"] = 2
        rid = self.make("t")
        state = self.go(rid)
        self.assertEqual((state["status"], state["steps_run"]), ("stopped", 2))
        self.assertIn("step limit", state["tree"]["note"])
        self.assertEqual(self.node(state, "c")["status"], "pending")
        with unittest.mock.patch.object(flows, "launch"):
            flows.resume(self.data, rid, None)
        self.assertEqual(self.go(rid)["status"], "stopped")  # the setting still says 2
        self.settings["flows.max_steps"] = 5
        with unittest.mock.patch.object(flows, "launch"):
            flows.resume(self.data, rid, None)
        state = self.go(rid)
        self.assertEqual(state["status"], "pass")
        self.assertEqual(self.check_calls, ["echo 1", "echo 2", "echo 3"])  # passed steps were not run again

    def test_budget_stops_before_the_next_step_not_inside_one(self):
        self.routine("spend", 'budget_usd = 5\n' + flow_of(*(f'id = "a{i}"\nagent = "writer"' for i in (1, 2, 3))))
        self.cost = Decimal("4")
        state = self.run_flow("spend")
        self.assertEqual(state["status"], "stopped")
        self.assertTrue(state["tree"]["note"].startswith("budget"))
        self.assertEqual(len(self.agent_calls), 2)  # the second step ran on, and went past the budget
        self.assertEqual(flows.tree_cost(state["tree"]), Decimal(8))
        self.assertEqual(self.node(state, "a3")["status"], "pending")

    def test_the_default_budget_is_a_setting(self):
        self.routine("spend", flow_of(*(f'id = "a{i}"\nagent = "writer"' for i in (1, 2, 3))))
        self.settings["flows.budget_usd"] = 2
        self.cost = Decimal("1")
        state = self.run_flow("spend")
        self.assertEqual(len(self.agent_calls), 2)
        self.assertEqual(state["budget_usd"], "2")

    def test_a_child_flow_cannot_raise_its_parents_limit(self):
        self.routine("outer", 'budget_usd = 5\n' + flow_of('id = "sub"\nrun = "inner"', 'id = "after"\ncheck = ["true"]'))
        self.routine("inner", 'budget_usd = 100\n' + flow_of(*(f'id = "i{i}"\nagent = "writer"' for i in (1, 2, 3))))
        self.cost = Decimal("3")
        state = self.run_flow("outer")
        self.assertEqual(state["status"], "stopped")
        self.assertEqual(len(self.agent_calls), 2)
        self.assertEqual(self.node(state, "sub")["budget_usd"], "5")
        self.assertTrue(state["tree"]["note"].startswith("budget"))
        self.routine("outer", 'budget_usd = 50\n' + flow_of('id = "sub"\nrun = "inner"'))
        self.routine("inner", 'budget_usd = 4\n' + flow_of(*(f'id = "i{i}"\nagent = "writer"' for i in (1, 2, 3))))
        self.agent_calls.clear()
        state = self.run_flow("outer")  # the child's own smaller budget holds
        self.assertEqual(len(self.agent_calls), 2)
        self.assertEqual(self.node(state, "sub")["budget_usd"], "4")

    def test_a_session_that_cannot_be_priced_stops_the_run(self):
        self.routine("p", flow_of('id = "a"\nagent = "writer"', 'id = "b"\nagent = "writer"'))
        self.missing = ["agent-1"]
        state = self.run_flow("p")
        self.assertEqual(state["status"], "stopped")
        self.assertIn("budget can no longer be kept", state["tree"]["note"])
        self.assertEqual(len(self.agent_calls), 1)
        self.assertEqual(self.node(state, "a")["status"], "pass")

    def real_prices(self, *models):
        """The shared price function, over transcripts written for agent-1, agent-2, ... (one model each)."""
        for n, model in enumerate(models, 1):
            write_jsonl(self.base / "claude" / "projects" / "proj" / f"agent-{n}.jsonl",
                        [record(model=model, inp=1_000_000)])
        patch = unittest.mock.patch.object(ledger, "config_dir", return_value=self.base / "claude")
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_model_with_no_price_counts_at_the_estimate_not_as_a_raw_ledger_error(self):
        self.routine("p", flow_of('id = "a"\nagent = "writer"', 'id = "b"\nagent = "writer"'))
        self.real_prices("claude-opus-5-5", "claude-nimbus-9")
        state = self.run_flow("p", price_fn=flows.price_sessions)
        self.assertEqual(state["status"], "pass", state["tree"].get("note"))
        dearest = ledger.dearest_rates(ledger.load_rates())["input"]
        self.assertEqual(Decimal(self.node(state, "a")["cost_usd"]), Decimal(4))
        self.assertEqual(Decimal(self.node(state, "b")["cost_usd"]), dearest)

    def test_a_session_with_no_transcript_stops_a_flow_with_the_could_not_be_read_stop(self):
        self.routine("p", flow_of('id = "a"\nagent = "writer"', 'id = "b"\nagent = "writer"'))
        self.real_prices()  # no transcripts at all
        state = self.run_flow("p", price_fn=flows.price_sessions)
        self.assertEqual(state["status"], "stopped")
        self.assertIn("could not be read (session agent-1)", state["tree"]["note"])
        self.assertEqual(len(self.agent_calls), 1)

    def test_unreadable_prices_leave_every_session_unpriced_not_free(self):
        with unittest.mock.patch.object(ledger, "load_rates", side_effect=ledger.LedgerError("no rates")):
            got = flows.price_sessions([{"session": "x", "stage": "draft", "mode": "draft"}])
        self.assertEqual(got, (Decimal(0), ["x"]))
        self.assertEqual(flows.price_sessions([{"session": "gone", "stage": "draft", "mode": "draft"}])[1], ["gone"])

    def test_a_nested_flows_cost_tree_and_report(self):
        self.routine("outer", flow_of('id = "a1"\nagent = "writer"', 'id = "sub"\nrun = "inner"'))
        self.routine("inner", flow_of('id = "i1"\nagent = "writer"', 'id = "i2"\nagent = "writer"'))
        rid = self.make("outer")
        state = self.go(rid)
        self.assertEqual(state["status"], "pass")
        self.assertEqual(self.node(state, "sub")["kind"], "flow")
        self.assertEqual(self.node(state, "sub/i2")["cost_usd"], "1")
        self.assertEqual(flows.own_cost(self.node(state, "sub")), Decimal(0))
        self.assertEqual(flows.tree_cost(self.node(state, "sub")), Decimal(2))
        self.assertEqual(flows.tree_cost(state["tree"]), Decimal(3))
        self.assertEqual(len(self.node(state, "sub/i1")["outputs"]), 1)
        text = (flows.flow_dir(self.data, rid) / "report.md").read_text()
        self.assertIn("Orchestra flow report: outer\nRESULT: pass\n", text)
        self.assertIn("Budget: $3.00 of $15.00 spent", text)
        self.assertIn("Steps run: 4 of at most 50", text)
        self.assertIn("  pass sub (flow inner)  own $0.0000, with its steps $2.00", text)
        self.assertIn("    pass i1 (agent writer)  own $1.00, with its steps $1.00", text)
        self.assertIn("      outputs: docs/out2.md", text)
        self.assertEqual(self.priced, [["agent-1"], ["agent-2"], ["agent-3"]])

    def test_the_report_lists_at_most_ten_names(self):
        self.routine("many", flow_of('id = "w"\nagent = "writer"'))
        self.agent_files = [f"docs/f{i:02}.md" for i in range(13)]
        state = self.run_flow("many")
        self.assertIn("docs/f09.md, +3 more", flows.report_text(state))
        self.assertNotIn("docs/f10.md", flows.report_text(state))

    def test_one_flow_at_a_time_per_repository(self):
        self.routine("t", flow_of('id = "a"\ncheck = ["true"]'))
        rid = self.make("t")
        (flows.flow_dir(self.data, rid) / "runner.json").write_text('{"pid": %d}' % os.getpid())
        with self.assertRaisesRegex(flows.FlowError, "Another flow"):
            self.make("t")
        with self.assertRaisesRegex(flows.FlowError, "Another flow"):
            flows.resume(self.data, self.make_other(), None)

    def make_other(self) -> str:
        """A failed run of the same repository, to resume while the first is running."""
        other = flows.load(self.data, next(p.name for p in (self.data / "flows").iterdir()))
        other = {**other, "run_id": "other-run", "status": "fail"}
        (self.data / "flows" / "other-run").mkdir()
        with flows.update(self.data, "other-run") as box:
            box["data"] = other
        return "other-run"

    def test_a_dead_process_is_marked_failed_by_wait(self):
        self.routine("t", flow_of('id = "a"\ncheck = ["true"]'))
        rid = self.make("t")
        dead = subprocess.Popen(["true"])
        dead.wait()
        (flows.flow_dir(self.data, rid) / "runner.json").write_text('{"pid": %d}' % dead.pid)
        state, progress = flows.wait(self.data, rid, 5)
        self.assertEqual((state["status"], progress), ("fail", ""))
        self.assertIn("process is gone", state["tree"]["note"])

    def test_an_unexpected_error_ends_the_run_failed(self):
        self.routine("t", flow_of('id = "a"\ncheck = ["true"]'))
        rid = self.make("t")
        with unittest.mock.patch.object(flows, "execute", side_effect=ValueError("bad")):
            self.assertEqual(flows.main(self.data, rid), 1)
        state = flows.load(self.data, rid)
        self.assertEqual(state["status"], "fail")
        self.assertIn("ValueError: bad", state["tree"]["note"])


def items_check(cmd: str, id_: str = "decide", extra: str = "") -> str:
    """A check step with `items` that runs `cmd` (a JSON string is also a TOML string)."""
    return f'id = "{id_}"\ncheck = [{json.dumps(cmd)}]\nitems = true{extra}'


class ItemsTest(FlowCase):
    """A check step with `items`, and the question a flow asks only when that step lists something."""

    AFTER = 'id = "after"\nneeds = ["gate"]\ncheck = ["echo went on"]'

    def gated(self, cmd: str, extra: str = "") -> None:
        self.routine("approval", flow_of('id = "ok"\nask = "Approve {what}?"'))
        self.routine("gated", flow_of(
            items_check(cmd, extra=extra),
            'id = "gate"\nfor_each = "decide.outputs"\nrun = "approval"\ninput = { what = "{item}" }', self.AFTER))

    def answer(self, run_id: str, text: str) -> dict:
        with unittest.mock.patch.object(flows, "launch"):
            return flows.resume(self.data, run_id, text)

    def real_diff(self) -> str:
        """A command that lists the changed files under Sources."""
        script = self.base / "changed.py"
        script.write_text('import json, subprocess\n'
                          'out = subprocess.run(["git", "diff", "--name-only", "HEAD", "--", "Sources"],\n'
                          '                     capture_output=True, text=True, check=True).stdout\n'
                          'print("compared with HEAD")\n'
                          'print(json.dumps(out.splitlines()))\n')
        return f"{shlex.quote(sys.executable)} {shlex.quote(str(script))}"

    def test_a_change_outside_the_folder_goes_through_without_asking(self):
        self.gated(self.real_diff())
        (self.repo / "README.md").write_text("# Changed\n")
        state = self.run_flow("gated")
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertIsNone(state["question"])
        self.assertEqual(self.node(state, "decide")["outputs"], [])
        self.assertIn("nothing to repeat over", self.node(state, "gate")["note"])
        self.assertEqual(self.node(state, "after")["status"], "pass")

    def test_a_change_inside_the_folder_stops_at_the_question_until_yes(self):
        cmd = self.real_diff()
        self.gated(cmd)
        (self.repo / "Sources" / "Sampler.swift").write_text("struct Sampler { var x = 1 }\n")
        rid = self.make("gated")
        state = self.go(rid)
        self.assertEqual(state["status"], "paused", flows.report_text(state))
        self.assertEqual(state["question"], {"path": "gate[1]/ok", "text": "Approve Sources/Sampler.swift?"})
        self.assertEqual(self.node(state, "after")["status"], "pending")
        self.assertEqual(self.check_calls, [cmd])
        self.answer(rid, "yes")
        state = self.go(rid)
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertEqual(self.node(state, "gate[1]/ok")["answer"], "yes")
        self.assertEqual(self.check_calls, [cmd, "echo went on"])  # the deciding step is not run again

    def test_every_item_is_asked_and_no_declines_the_flow(self):
        self.gated("""echo '["a", "b"]'""")
        rid = self.make("gated")
        self.go(rid)
        self.answer(rid, "yes")
        state = self.go(rid)
        self.assertEqual((state["status"], state["question"]["path"]), ("paused", "gate[2]/ok"))
        self.assertEqual(self.node(state, "after")["status"], "pending")
        state = self.answer(rid, "no")
        self.assertEqual(state["status"], "stopped")
        self.assertEqual(self.node(state, "after")["status"], "pending")
        with self.assertRaisesRegex(flows.FlowError, "declined"):
            flows.resume(self.data, rid, None)

    def test_the_list_keeps_its_order_drops_repeats_and_ignores_standard_error(self):
        self.routine("list", flow_of(items_check("""echo first; echo '["b", "a", "b"]'; echo; echo warn >&2""")))
        state = self.run_flow("list")
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertEqual(self.node(state, "decide")["outputs"], ["b", "a"])

    def test_the_list_is_read_from_output_longer_than_the_kept_result(self):
        code = f"print('x' * {flows.RESULT_MAX + 10}); print('[\"a\"]')"
        self.routine("long", flow_of(items_check(f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}")))
        state = self.run_flow("long")
        self.assertTrue(self.node(state, "decide")["result"].endswith(flows.RESULT_CUT))
        self.assertEqual(self.node(state, "decide")["outputs"], ["a"])

    def assert_failed_without_skipping(self, state: dict, why: str) -> None:
        self.assertEqual(state["status"], "fail", flows.report_text(state))
        self.assertIsNone(state["question"])
        decide = self.node(state, "decide")
        self.assertEqual((decide["status"], decide["outputs"]), ("fail", []))
        self.assertIn(why, decide["note"])
        self.assertNotIn("echo went on", self.check_calls)

    def test_a_step_that_cannot_say_fails(self):
        nothing, not_array, bad_entry = "printed nothing", "not a JSON array", "non-empty string"
        cases = [
            ("""echo '["a"]'; exit 1""", "failed (exit 1)"),
            ("""echo '[]'; exit 1""", "failed (exit 1)"),
            ("true", nothing),
            ("""echo '["a"]' >&2""", nothing),
            ("echo not json", not_array),
            ("""echo '"a"'""", not_array),
            ("""echo '{"a": 1}'""", not_array),
            ("""echo '["a"]'; echo done""", not_array),
            ("echo '[1]'", bad_entry),
            ("""echo '["a", ""]'""", bad_entry),
            ("""echo '["  "]'""", bad_entry),
            ("""printf '%s\\n' '["\\u0000"]'""", bad_entry),
            ("""printf '%s\\n' '["\\ud800"]'""", bad_entry),
        ]
        for cmd, why in cases:
            with self.subTest(cmd=cmd):
                self.gated(cmd)
                self.check_calls.clear()
                state = self.run_flow("gated")
                self.assert_failed_without_skipping(state, why)
                self.assertEqual(self.node(state, "gate")["status"], "pending")

    def test_a_step_that_does_not_finish_fails(self):
        self.gated("echo '[]'")
        state = self.run_flow("gated", check_fn=lambda cmd, cwd, timeout, env=None: (None, "stopped after 600 s"))
        self.assert_failed_without_skipping(state, "not finished")

    def test_on_fail_continue_skips_the_question_and_still_fails(self):
        self.gated("echo nothing-to-read", extra='\non_fail = "continue"')
        state = self.run_flow("gated")
        self.assert_failed_without_skipping(state, "not a JSON array")
        self.assertEqual([self.node(state, i)["status"] for i in ("gate", "after")], ["skipped", "skipped"])

    def test_a_repeated_step_with_items_lists_what_its_children_list(self):
        source = items_check("""echo '["a", "b"]'""")
        each = """printf '["%s.x", "same"]\\n' {item}"""
        self.routine("each", flow_of(source, items_check(each, "more", '\nfor_each = "decide.outputs"')))
        state = self.run_flow("each")
        self.assertEqual(self.node(state, "more")["outputs"], ["a.x", "same", "b.x"])
        each = """test {item} = a && echo '["a"]'"""
        self.routine("part", flow_of(source, items_check(each, "more", '\nfor_each = "decide.outputs"')))
        state = self.run_flow("part")
        self.assertEqual(state["status"], "fail")
        self.assertEqual(self.node(state, "more")["outputs"], [])

    def test_what_is_refused(self):
        after = 'id = "b"\nfor_each = "a.outputs"\ncheck = ["true"]'
        cases = [
            (('id = "a"\ncheck = ["true"]', after), "never lists outputs"),
            (('id = "a"\nask = "x"', after), "never lists outputs"),
            (('id = "a"\ncheck = ["true"]\nitems = false',), "can only be true"),
            (('id = "a"\ncheck = ["true"]\nitems = 1',), "can only be true"),
            (('id = "a"\ncheck = ["true"]\nitems = "true"',), "can only be true"),
            (('id = "a"\nask = "x"\nitems = true',), "goes only with check"),
            (('id = "a"\nagent = "writer"\nitems = true',), "goes only with check"),
        ]
        for steps, why in cases:
            with self.subTest(steps=steps):
                self.routine("no", flow_of(*steps))
                problems = routines.check(self.repo, self.data, "no")
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(why, problems[0])
                with self.assertRaisesRegex(flows.FlowError, why):
                    self.make("no")

    def test_show_names_the_key(self):
        self.gated("echo '[]'")
        self.assertIn("items     true", routines.show("gated", self.repo, self.data))
        self.assertEqual(routines.check(self.repo, self.data, "gated"), [])


class BuildStepTest(FlowCase):
    def test_a_build_step_is_driven_in_this_process(self):
        self.routine("clamp", 'check = ["grep -q clamp Sources/Sampler.swift"]\ninventory = "skip"\nreview = "skip"\n')
        self.routine("ship", flow_of('id = "build"\nrun = "clamp"\n'
                                     'input = { job = "{jobfile}", files = "Sources/Sampler.swift", extra = "keep it small" }'))
        job = self.base / "job.md"
        job.write_text("# Add clamp\n\nAdd a clamp option to Sampler.\n")
        rid = self.make("ship", {"jobfile": str(job)})
        sessions = []

        def build_agent(agent, prompt, cwd, model, log_path):
            session = flows.load(self.data, rid)["tree"]["children"][0]["child"]["session"]
            mode = pb.load(self.data, session)["pending_agent"]["mode"]
            sessions.append(mode)
            if mode in ("draft", "fix"):
                (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
            if mode == "review":
                return "VERDICT: pass\nISSUES:\nnone", f"h{len(sessions)}"
            return "FILES:\n- Sources/Sampler.swift: added clamp\nNOTES: none", f"h{len(sessions)}"

        # the flow's budget caps the build, and the fake's sessions have no record to price
        state = self.go(rid, drive_fn=functools.partial(runner.drive, agent_fn=build_agent,
                                                        spent_fn=lambda st: Decimal(0)))
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        node = self.node(state, "build")
        self.assertEqual((node["kind"], node["status"], node["outputs"]), ("build", "pass", ["Sources/Sampler.swift"]))
        self.assertEqual(node["child"]["session"], f"flow-{rid}-1")
        self.assertTrue(node["sessions"])
        self.assertEqual(node["cost_usd"], str(len(node["sessions"])))  # the fake prices each session at $1
        # the job file: a title, the job's text, then each other input as a section
        text = (flows.flow_dir(self.data, rid) / "job-1.md").read_text()
        self.assertTrue(text.startswith("# ship: build\n\n# Add clamp"))
        self.assertTrue(text.rstrip().endswith("## extra\n\nkeep it small"))
        st = pb.load(self.data, node["child"]["session"])
        self.assertEqual((st["caller_session"], st["flow_run"], st["one_turn"]), ("sess", rid, True))
        folder = self.data / "playbook" / node["child"]["session"] / node["child"]["run"]
        self.assertIn("Orchestra implementation report", (folder / "report.md").read_text())
        self.assertEqual((folder / "flow_run").read_text().strip(), rid)
        self.assertIn(str(folder / "report.md"), flows.report_text(state, self.data))
        # the app lists the flow, and its build with the flow as parent
        rows = views.list_runs(self.data)
        flow_row = next(r for r in rows if r["session"] == "flows")
        self.assertEqual((flow_row["run"], flow_row["kind"], flow_row["title"], flow_row["result"]),
                         (rid, "flow", "ship", "pass"))
        self.assertEqual([r["parent"] for r in rows if r.get("parent")], [rid])
        self.assertNotIn("parent", flow_row)
        detail = views.run_detail(self.data, "flows", rid)
        self.assertTrue(detail["report"].startswith("Orchestra flow report: ship"))
        self.assertEqual((detail["brief"], detail["diff"], detail["checks"], detail["reviews"]), (None, None, [], []))
        self.assertFalse(any(r["running"] for r in appdata.runs(self.data)["runs"]))

    def gated_build(self, name: str) -> tuple[dict, list[str]]:
        """Run flow `name`, whose implementation step has a gate that finds one medium issue, then nothing.
        Returns the flow's state and the stages its build ran."""
        modes: list[str] = []
        results = [[{"level": "medium", "title": "not documented", "file": "Sources/Sampler.swift", "start_line": 1,
                     "end_line": 1, "blurb": "Say what clamp does."}], []]

        def agent(agent, prompt, cwd, model, log_path):
            modes.append(log_path.stem.split("-", 2)[2])  # agent-<n>-<mode>.err
            (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
            return "FILES:\n- Sources/Sampler.swift: added clamp", f"h{len(modes)}"

        def gate(state, data_dir, model):
            found = results.pop(0)
            n = 2 - len(results)
            return {"run_id": f"run{n}", "sessions": [f"gate{n}"], "counts": {}, "findings": found}

        state = self.run_flow(name, drive_fn=functools.partial(runner.drive, agent_fn=agent, gate_fn=gate,
                                                               spent_fn=lambda st: Decimal(0)))
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        return state, modes

    def gated_routines(self) -> None:
        self.routine("clamp", 'check = ["grep -q clamp Sources/Sampler.swift"]\ninventory = "skip"\n'
                              'review_gate = "foundry sovereign"\n')
        self.routine("inner", flow_of('id = "build"\nrun = "clamp"\n'
                                      'input = { job = "j.md", files = "Sources/Sampler.swift" }'))
        (self.repo / "j.md").write_text("# Job\n\nAdd clamp.\n")

    def levels(self, state: dict, path: str) -> list[str]:
        return pb.load(self.data, self.node(state, path)["child"]["session"])["gate"]["fix_levels"]

    def test_a_flows_fix_levels_reach_its_implementation_steps(self):
        self.gated_routines()
        inner = (self.data / "routines" / "inner.toml").read_text()
        self.routine("strict", inner.replace(HEAD, HEAD + 'gate_fix_levels = ["medium"]\n'))
        state, modes = self.gated_build("strict")
        self.assertEqual(modes, ["draft", "fix"])
        self.assertEqual(self.levels(state, "build"), ["critical", "medium"])

    def test_a_flows_fix_levels_reach_through_a_nested_flow(self):
        self.gated_routines()
        self.routine("outer", HEAD + 'gate_fix_levels = ["medium"]\n[[step]]\nid = "sub"\nrun = "inner"\n')
        state, modes = self.gated_build("outer")
        self.assertEqual(modes, ["draft", "fix"])
        self.assertEqual(self.levels(state, "sub/build"), ["critical", "medium"])

    def test_without_the_key_a_flows_build_does_as_the_setting_says(self):
        self.gated_routines()
        state, modes = self.gated_build("inner")
        self.assertEqual(modes, ["draft"])
        self.assertEqual(self.levels(state, "build"), ["critical"])

    def build_without_foundry(self, name: str) -> tuple[dict, list[str]]:
        """Run flow `name` with Foundry not installed. Returns the flow's state and the stages its build ran."""
        modes: list[str] = []

        def agent(agent, prompt, cwd, model, log_path):
            modes.append(log_path.stem.split("-", 2)[2])  # agent-<n>-<mode>.err
            if modes[-1] == "review":
                return "VERDICT: pass\nISSUES:\nnone", f"h{len(modes)}"
            (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
            return "FILES:\n- Sources/Sampler.swift: added clamp", f"h{len(modes)}"

        with unittest.mock.patch.object(runner, "gate_available", return_value=False):
            state = self.run_flow(name, drive_fn=functools.partial(runner.drive, agent_fn=agent,
                                                                   spent_fn=lambda st: Decimal(0)))
        return state, modes

    def test_a_flows_required_review_reaches_through_a_nested_flow(self):
        self.gated_routines()
        self.routine("outer", HEAD + 'review_required = true\n[[step]]\nid = "sub"\nrun = "inner"\n')
        state, modes = self.build_without_foundry("outer")
        self.assertEqual(state["status"], "fail")
        self.assertEqual(modes, ["draft"])  # Orchestra's own reviewer never runs
        node = self.node(state, "sub/build")
        self.assertEqual(node["status"], "fail")
        self.assertIn("the Foundry review this run requires did not run", node["note"])

    def test_without_the_key_a_flows_build_falls_back_as_before(self):
        self.gated_routines()
        state, modes = self.build_without_foundry("inner")
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertEqual(modes, ["draft", "review"])

    def test_a_flows_required_review_fails_a_step_with_no_gate(self):
        self.gated_routines()
        self.routine("clamp", 'check = ["true"]\ninventory = "skip"\n')
        inner = (self.data / "routines" / "inner.toml").read_text()
        self.routine("strict", inner.replace(HEAD, HEAD + "review_required = true\n"))
        state, modes = self.build_without_foundry("strict")
        self.assertEqual(modes, [])
        self.assertIn("names no Foundry gate", self.node(state, "build")["note"])

    def test_a_build_that_does_not_pass_fails_the_step(self):
        self.routine("clamp", 'check = ["false"]\ninventory = "skip"\nreview = "skip"\n')
        self.routine("ship", flow_of('id = "build"\nrun = "clamp"\ninput = { job = "j.md", files = "Sources/Sampler.swift" }'))
        (self.repo / "j.md").write_text("# Job\n\nDo it.\n")

        def agent(agent, prompt, cwd, model, log_path):
            return "FILES:\n- Sources/Sampler.swift: changed", "h"
        state = self.run_flow("ship", drive_fn=functools.partial(runner.drive, agent_fn=agent,
                                                                 spent_fn=lambda st: Decimal(0)))
        self.assertEqual(state["status"], "fail")
        node = self.node(state, "build")
        self.assertEqual(node["status"], "fail")
        self.assertTrue(node["note"])

    def qa_build(self, step_input: str, inputs: dict | None = None, gate: str = "foundry qa", results=(PASS,),
                 flow_head: str = "", after: tuple = ()) -> tuple[dict, FakeQa]:
        """Run a flow whose implementation step has QA in its gate, with a made-up ticket 7. The agent and QA are
        stand-ins: no model runs and the real qa.py is never started."""
        ticket = self.repo / "docs" / "queue" / "tickets" / "7.md"
        ticket.parent.mkdir(parents=True)
        ticket.write_text("# Seven\n\n## Acceptance criteria\n\n- Sampler has a clamp option.\n")
        (self.repo / "j.md").write_text("# Job\n\nAdd clamp.\n")
        for args in (("config", "user.email", "t@example.invalid"), ("config", "user.name", "t"), ("add", "-A"),
                     ("commit", "-qm", "ticket")):
            git(self.repo, *args)
        self.routine("clamp", 'check = ["grep -q clamp Sources/Sampler.swift"]\ninventory = "skip"\n'
                              + (f'review_gate = "{gate}"\n' if gate else ""))
        self.routine("ship", flow_head + flow_of(f'id = "build"\nrun = "clamp"\ninput = {{ {step_input} }}', *after))
        qa = FakeQa(*results)
        state = self.run_flow("ship", inputs, drive_fn=functools.partial(runner.drive, agent_fn=self.qa_agent, qa_fn=qa,
                                                                         spent_fn=lambda st: Decimal(0)))
        return state, qa

    @staticmethod
    def qa_agent(agent, prompt, cwd, model, log_path):
        if log_path.stem.endswith("review"):
            return "VERDICT: pass\nISSUES:\nnone", "h-review"
        (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
        return "FILES:\n- Sources/Sampler.swift: added clamp", "h-draft"

    def given_ticket(self, qa: FakeQa) -> str:
        self.assertEqual(len(qa.calls), 1)
        argv = qa.calls[0][0]
        return argv[argv.index("--ticket") + 1]

    def test_a_ticket_given_as_the_job_reaches_qa(self):
        state, qa = self.qa_build('job = "docs/queue/tickets/7.md", files = "Sources/Sampler.swift"')
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertEqual(Path(self.given_ticket(qa)),(self.repo / "docs" / "queue" / "tickets" / "7.md").resolve())

    def test_a_steps_ticket_input_reaches_qa_and_is_not_part_of_the_job(self):
        state, qa = self.qa_build('job = "j.md", ticket = "7", files = "Sources/Sampler.swift"')
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertEqual(self.given_ticket(qa), "7")
        self.assertEqual(list(flows.flow_dir(self.data, state["run_id"]).glob("job-*.md")), [])

    def test_a_flows_ticket_input_reaches_qa(self):
        state, qa = self.qa_build('job = "j.md", files = "Sources/Sampler.swift"', {"ticket": "7"})
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertEqual(self.given_ticket(qa), "7")

    def test_what_qa_spent_counts_once_in_the_step_the_budget_and_the_steps_report(self):
        # two sessions at $1 each and QA's $0.25: only with QA is the $2.10 budget spent before the next step
        state, qa = self.qa_build('job = "j.md", ticket = "7", files = "Sources/Sampler.swift"',
                                  flow_head="budget_usd = 2.1\n", after=('id = "next"\ncheck = ["true"]',))
        node = self.node(state, "build")
        self.assertEqual((node["status"], len(qa.calls)), ("pass", 1), flows.report_text(state))
        self.assertEqual(Decimal(node["cost_usd"]), Decimal("2.25"))
        self.assertEqual(flows.tree_cost(state["tree"]), Decimal("2.25"))
        self.assertEqual(state["status"], "stopped")
        self.assertIn("budget:", state["tree"]["note"])
        self.assertEqual(self.check_calls, [])
        report = (self.data / "playbook" / node["child"]["session"] / node["child"]["run"] / "report.md").read_text()
        # the made-up sessions have no record, so QA's cost is all the report's stages hold
        self.assertIn(f"Cost of this run: {ledger.usd(Decimal('0.25'))} (review {ledger.usd(Decimal('0.25'))})", report)

    def test_a_step_run_again_counts_each_builds_qa_once(self):
        state, _ = self.qa_build('job = "j.md", ticket = "7", files = "Sources/Sampler.swift"', results=(UNSURE,))
        self.assertEqual(state["status"], "fail", flows.report_text(state))
        self.assertEqual(Decimal(self.node(state, "build")["cost_usd"]), Decimal("2.25"))
        git(self.repo, "checkout", "-q", "--", "Sources/Sampler.swift")  # the second build has its change to make
        with unittest.mock.patch.object(flows, "launch"):
            flows.resume(self.data, state["run_id"], None)
        qa = FakeQa(PASS)
        state = self.go(state["run_id"], drive_fn=functools.partial(runner.drive, agent_fn=self.qa_agent, qa_fn=qa,
                                                                    spent_fn=lambda st: Decimal(0)))
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertEqual(Decimal(self.node(state, "build")["cost_usd"]), Decimal("4.5"))

    def test_a_step_with_no_ticket_says_why_and_runs_no_qa(self):
        state, qa = self.qa_build('job = "j.md", files = "Sources/Sampler.swift"')
        node = self.node(state, "build")
        self.assertEqual(node["status"], "fail")
        self.assertIn("Give --ticket", node["note"])
        self.assertEqual(qa.calls, [])

    def test_a_routine_without_qa_is_given_no_ticket(self):
        state, qa = self.qa_build('job = "docs/queue/tickets/7.md", files = "Sources/Sampler.swift"',
                                  {"ticket": "7"}, gate="")
        self.assertEqual(state["status"], "pass", flows.report_text(state))
        self.assertNotIn("qa", pb.load(self.data, self.node(state, "build")["child"]["session"]))
        self.assertEqual(qa.calls, [])

    def test_a_build_that_cannot_start_fails_with_the_reason(self):
        self.routine("clamp", 'check = ["true"]\n')
        self.routine("ship", flow_of('id = "build"\nrun = "clamp"\ninput = { job = "nowhere.md", files = "Sources/Sampler.swift" }'))
        state = self.run_flow("ship")
        self.assertEqual(self.node(state, "build")["status"], "fail")
        self.assertIn("nowhere.md", self.node(state, "build")["note"])


class SettingsTest(unittest.TestCase):
    def test_flow_limits_must_be_at_least_one(self):
        for key in ("flows.max_depth", "flows.max_steps", "flows.budget_usd"):
            with self.assertRaises(cfg.SettingsError):
                cfg.parse_value(key, "0")
            self.assertEqual(cfg.parse_value(key, "2"), 2)
            with self.assertRaises(cfg.SettingsError):
                cfg._check_type(key, 0, 3, "settings.json")
            cfg._check_type(key, 1, 3, "settings.json")
        cfg._check_type("playbook.max_fix_rounds", 0, 3, "settings.json")


class CliTest(FlowCase):
    def cli(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if k != "ORCHESTRA"}
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "orchestra.py"), "--data", str(self.data),
                               "--project", str(self.repo), *args], capture_output=True, text=True,
                              env={**e, **env}, timeout=120)

    def test_flow_start_of_a_check_flow_runs_in_a_detached_process(self):
        self.routine("chk", flow_of('id = "say"\ncheck = ["echo hello {word}"]'))
        refused = self.cli("flow-start", "--session", "s", "chk")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("{word}", refused.stdout)
        self.assertFalse((self.data / "flows").exists())
        started = self.cli("flow-start", "--session", "s", "chk", "--input", "word=there")
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        rid = re.search(r"\(run (\S+)\)", started.stdout).group(1)
        self.assertIn("say: check echo hello {word}", started.stdout)
        self.assertIn(f"flow-wait --run \"{rid}\"", started.stdout)
        self.assertIn("a step already running is not cut off", started.stdout)
        waited = self.cli("flow-wait", "--run", rid, "--wait", "60")
        self.assertEqual(waited.returncode, 0, waited.stdout + waited.stderr)
        self.assertIn("RESULT: pass", waited.stdout)
        self.assertIn("hello there", waited.stdout)
        report = self.cli("flow-report", "--run", rid)
        self.assertIn("Orchestra flow report: chk", report.stdout)
        stopped = self.cli("flow-stop", "--run", rid)
        self.assertIn("is not running", stopped.stdout)

    def test_flow_start_is_refused_when_orchestra_is_off(self):
        self.routine("chk", flow_of('id = "say"\ncheck = ["true"]'))
        off = self.cli("flow-start", "--session", "s", "chk", ORCHESTRA="off")
        self.assertIn("Orchestra is off", off.stdout)
        self.assertFalse((self.data / "flows").exists())

    def test_flow_start_checks_the_graph_first(self):
        self.routine("a", flow_of('id = "x"\nrun = "a"'))
        out = self.cli("flow-start", "--session", "s", "a")
        self.assertEqual(out.returncode, 1)
        self.assertIn("a -> a", out.stdout)
        self.assertFalse((self.data / "flows").exists())

    def test_a_paused_flow_prints_its_question_and_the_resume_command(self):
        self.routine("q", flow_of('id = "go"\nask = "Carry on?"', 'id = "done"\nneeds = ["go"]\ncheck = ["echo {go.answer}"]'))
        started = self.cli("flow-start", "--session", "s", "q")
        rid = re.search(r"\(run (\S+)\)", started.stdout).group(1)
        waited = self.cli("flow-wait", "--run", rid, "--wait", "60")
        self.assertIn("Carry on?", waited.stdout)
        self.assertIn(f"flow-resume --run \"{rid}\"", waited.stdout)
        unanswered = self.cli("flow-resume", "--run", rid)
        self.assertEqual(unanswered.returncode, 1)
        self.assertIn("waiting for an answer", unanswered.stdout)
        resumed = self.cli("flow-resume", "--run", rid, "--answer", "sure")
        self.assertEqual(resumed.returncode, 0, resumed.stdout + resumed.stderr)
        done = self.cli("flow-wait", "--run", rid, "--wait", "60")
        self.assertIn("RESULT: pass", done.stdout)
        self.assertIn("sure", done.stdout)


if __name__ == "__main__":
    unittest.main()
