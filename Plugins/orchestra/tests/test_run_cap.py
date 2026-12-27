"""A headless stage starts with at most what is left of its run's cap (runner.py, flows.py).

No real model: a stand-in `claude` (ORCHESTRA_CLAUDE_BIN) notes its argv and writes a transcript worth $1, which the
real pricing reads from a temporary CLAUDE_CONFIG_DIR.
"""

import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import flows, playbook as pb, runner  # noqa: E402

from test_build import RULES, SETTINGS, make_repo  # noqa: E402
from test_flows import FlowCase, flow_of  # noqa: E402
from test_ledger import record  # noqa: E402

CHECK_RULES = RULES.replace("swift build && swift test", "grep -q clamp Sources/Sampler.swift")

# plan.json, next to the script, says what each call does in turn: ok (the default), fail, lost (fails and leaves no
# transcript) or budget
FAKE_CLAUDE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, pathlib, sys
    here = pathlib.Path(__file__).parent
    args = sys.argv[1:]
    defn = json.loads(args[args.index("--agents") + 1])["orchestra-stage"]
    sid = args[args.index("--session-id") + 1]
    sys.stdin.read()
    calls = here / "calls.jsonl"
    n = len(calls.read_text().splitlines()) if calls.exists() else 0
    with calls.open("a") as fh:
        fh.write(json.dumps(args) + "\\n")
    plan = json.loads((here / "plan.json").read_text())
    action = plan[n] if n < len(plan) else "ok"
    if action != "lost":
        log = pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "p" / (sid + ".jsonl")
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text((here / "record.json").read_text() + "\\n")
    if "(inventory)" in defn["description"]:
        text = "SUMMARY: a sampler\\nITEMS:\\n- none\\nOPEN:\\n- none"
    elif "(implement-review)" in defn["description"]:
        text = "VERDICT: pass\\nISSUES:\\nnone"
    else:
        pathlib.Path("Sources/Sampler.swift").write_text("struct Sampler { var clamp = false }\\n")
        text = "FILES:\\n- Sources/Sampler.swift: added clamp\\nNOTES: none"
    subtype = {"ok": "success", "budget": "error_max_budget_usd"}.get(action, "error_during_execution")
    print(json.dumps({"type": "result", "subtype": subtype, "is_error": action != "ok", "result": text,
                      "session_id": sid}))
    sys.exit(0 if action == "ok" else 1)
''')


def stand_in(case: unittest.TestCase, base: Path, data: Path) -> Path:
    """Write the stand-in and point the environment at it; returns its folder."""
    folder = base / "bin"
    folder.mkdir()
    script = folder / "claude"
    script.write_text(FAKE_CLAUDE)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    (folder / "plan.json").write_text("[]")
    (folder / "record.json").write_text(json.dumps(record(inp=250_000)))  # $1
    env = unittest.mock.patch.dict(os.environ, {
        "ORCHESTRA_CLAUDE_BIN": str(script), "CLAUDE_CONFIG_DIR": str(base / "claude"),
        "CLAUDE_PLUGIN_DATA": str(data), "CLAUDE_HUB_DIR": str(base / "hub")})
    env.start()
    case.addCleanup(env.stop)
    return folder


def argvs(folder: Path) -> list:
    calls = folder / "calls.jsonl"
    return [json.loads(line) for line in calls.read_text().splitlines()] if calls.exists() else []


def amounts(folder: Path) -> list:
    """The --max-budget-usd of each call, None for a call without it."""
    return [Decimal(a[a.index("--max-budget-usd") + 1]) if "--max-budget-usd" in a else None for a in argvs(folder)]


class CommandTest(unittest.TestCase):
    def test_the_flag_is_added_only_with_an_amount(self):
        spec = runner.agent_spec("foundry:inventory")
        plain = runner.agent_command(spec, "sid", None, "claude")
        self.assertNotIn("--max-budget-usd", plain)
        self.assertEqual(runner.agent_command(spec, "sid", None, "claude", None), plain)
        self.assertEqual(runner.agent_command(spec, "sid", None, "claude", "2.5000"),
                         plain + ["--max-budget-usd", "2.5000"])

    def test_the_amount_is_rounded_down_and_never_below_the_smallest(self):
        self.assertEqual(runner.budget_arg(Decimal("1.23456789")), "1.2345")
        self.assertEqual(runner.budget_arg(Decimal("0.00000001")), "0.0001")


class DriveCapTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.data.mkdir()
        (self.base / "rules.md").write_text(CHECK_RULES)
        self.bin = stand_in(self, self.base, self.data)

    def run_build(self, *argv, settings=None, plan=(), pack_cap=None) -> dict:
        (self.bin / "plan.json").write_text(json.dumps(list(plan)))
        (self.bin / "calls.jsonl").unlink(missing_ok=True)
        load = pb._load_pack
        with unittest.mock.patch.object(pb, "_load_pack", lambda name: {**load(name), "max_usd": pack_cap}):
            st = pb.start_build(self.data, "s1", self.repo, ["--rules", str(self.base / "rules.md"), *argv],
                                {**SETTINGS, **(settings or {})})
        return runner.drive(self.data, "s1", st["run_id"])

    def test_each_stage_gets_at_most_what_is_left(self):
        st = self.run_build("--max-usd", "10")
        self.assertTrue(pb.passed(st), st["outcome"])
        self.assertEqual(amounts(self.bin), [Decimal(10), Decimal(9), Decimal(8)])

    def test_max_usd_overrides_and_else_the_lower_of_pack_and_user_wins(self):
        for argv, user, want in ((("--max-usd", "5"), 3, 5), ((), 3, 3), ((), 20, 7)):
            with self.subTest(argv=argv, user=user):
                self.run_build(*argv, settings={"playbook.max_usd": user}, pack_cap="7")
                self.assertEqual(amounts(self.bin)[0], Decimal(want))
                (self.repo / "Sources" / "Sampler.swift").write_text("struct Sampler {}\n")

    def test_no_cap_means_no_flag(self):
        self.run_build()
        self.assertEqual(amounts(self.bin), [None, None, None])

    def test_a_failed_attempt_counts(self):
        st = self.run_build("--max-usd", "10", plan=["ok", "fail"])
        self.assertTrue(pb.passed(st), st["outcome"])
        self.assertEqual(amounts(self.bin), [Decimal(10), Decimal(9), Decimal(8), Decimal(7)])
        self.assertEqual(len(st["headless"]), 4)

    def test_a_failed_attempt_with_no_record_ends_a_capped_run(self):
        st = self.run_build("--max-usd", "10", plan=["ok", "lost"])
        self.assertTrue(st["outcome"].startswith("budget: the cost of the run is unknown"), st["outcome"])
        self.assertEqual(len(argvs(self.bin)), 2)

    def test_a_stage_stopped_at_the_budget_is_not_retried(self):
        st = self.run_build("--max-usd", "10", plan=["ok", "budget"])
        self.assertTrue(st["outcome"].startswith("budget:"), st["outcome"])
        self.assertIn("stopped at the run's budget", st["outcome"])
        self.assertTrue(pb.budget_stopped(st))
        self.assertIsNone(st["pending_agent"])
        self.assertEqual(len(argvs(self.bin)), 2)


class FlowCapTest(FlowCase):
    def setUp(self):
        super().setUp()
        self.bin = stand_in(self, self.base, self.data)
        self.routine("clamp", 'check = ["grep -q clamp Sources/Sampler.swift"]\ninventory = "skip"\nreview = "skip"\n')
        (self.repo / "j.md").write_text("# Job\n\nAdd clamp.\n")

    BUILD = 'id = "build"\nrun = "clamp"\ninput = { job = "j.md", files = "Sources/Sampler.swift" }'
    WRITE = 'id = "w"\nagent = "writer"'

    def flow(self, text: str, plan=()) -> dict:
        (self.bin / "plan.json").write_text(json.dumps(list(plan)))
        self.routine("f", text)
        return flows.execute(self.data, self.make("f"), self.settings)

    def test_an_agent_step_gets_the_flows_remainder(self):
        state = self.flow("budget_usd = 5\n" + flow_of(self.WRITE, 'id = "x"\nagent = "writer"'))
        self.assertEqual(state["status"], "pass", state["tree"].get("note"))
        self.assertEqual(amounts(self.bin), [Decimal(5), Decimal(4)])

    def test_a_child_flows_step_gets_the_smallest_remainder(self):
        self.routine("inner", "budget_usd = 3\n" + flow_of(self.WRITE, 'id = "x"\nagent = "writer"'))
        self.flow("budget_usd = 10\n" + flow_of('id = "sub"\nrun = "inner"'))
        self.assertEqual(amounts(self.bin), [Decimal(3), Decimal(2)])

    def test_a_failed_attempt_is_charged_to_the_step(self):
        state = self.flow("budget_usd = 5\n" + flow_of(self.WRITE), plan=["fail"])
        self.assertEqual(state["status"], "pass", state["tree"].get("note"))
        self.assertEqual(amounts(self.bin), [Decimal(5), Decimal(4)])
        node = self.node(state, "w")
        self.assertEqual((len(node["sessions"]), Decimal(node["cost_usd"])), (2, Decimal(2)))

    def test_an_agent_step_stopped_at_the_budget_stops_the_flow(self):
        state = self.flow("budget_usd = 5\n" + flow_of(self.WRITE), plan=["budget"])
        self.assertEqual(state["status"], "stopped")
        self.assertTrue(state["tree"]["note"].startswith("budget:"))
        self.assertEqual(len(argvs(self.bin)), 1)

    def test_an_implementation_step_gets_the_flows_remainder_or_its_own_lower_cap(self):
        for user, want in ((0, 4), (2, 2)):
            with self.subTest(user=user):
                (self.bin / "calls.jsonl").unlink(missing_ok=True)
                (self.repo / "Sources" / "Sampler.swift").write_text("struct Sampler {}\n")
                self.settings["playbook.max_usd"] = user
                state = self.flow("budget_usd = 5\n" + flow_of(self.WRITE, self.BUILD))
                self.assertEqual(amounts(self.bin)[1], Decimal(want), state["tree"].get("note"))

    def test_an_implementation_stopped_at_the_flows_remainder_stops_the_flow(self):
        state = self.flow("budget_usd = 5\n" + flow_of(self.BUILD), plan=["budget"])
        self.assertEqual(state["status"], "stopped")
        self.assertTrue(state["tree"]["note"].startswith("budget:"), state["tree"]["note"])
        self.assertEqual(len(argvs(self.bin)), 1)

    def test_an_implementation_stopped_at_its_own_cap_fails_the_step(self):
        self.settings["playbook.max_usd"] = 2
        state = self.flow("budget_usd = 5\n" + flow_of(self.BUILD), plan=["budget"])
        self.assertEqual(state["status"], "fail")
        self.assertTrue(self.node(state, "build")["note"].startswith("budget:"))


if __name__ == "__main__":
    unittest.main()
