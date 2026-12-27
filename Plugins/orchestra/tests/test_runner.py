"""One-turn implementations: the runner carries out every stage; the caller only waits (orchestra_core/runner.py)."""

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import ledger, packs, playbook as pb  # noqa: E402
from orchestra_core import runner  # noqa: E402

from test_build import RULES, SETTINGS, make_repo  # noqa: E402
from test_ledger import record, write_jsonl  # noqa: E402

CHECK_RULES = RULES.replace("swift build && swift test", "grep -q clamp Sources/Sampler.swift")

FAKE_CLAUDE = textwrap.dedent('''\
    #!/usr/bin/env python3
    """Stands in for `claude -p`: acts as the stage agent named in --agents, prints a JSON result."""
    import json, pathlib, sys
    args = sys.argv[1:]
    defn = json.loads(args[args.index("--agents") + 1])["orchestra-stage"]
    sid = args[args.index("--session-id") + 1]
    prompt = sys.stdin.read()
    log = pathlib.Path(__file__).with_name("calls.jsonl")
    with log.open("a") as fh:
        fh.write(json.dumps({"description": defn["description"], "model": defn.get("model"),
                             "tools": defn["tools"], "prompt_head": prompt[:40]}) + "\\n")
    if "(inventory)" in defn["description"]:
        text = "SUMMARY: a sampler\\nITEMS:\\n- type Sampler (lines 1-1): empty\\nOPEN:\\n- none"
    elif "(implement-review)" in defn["description"]:
        text = "VERDICT: pass\\nISSUES:\\nnone"
    else:
        pathlib.Path("Sources/Sampler.swift").write_text("struct Sampler { var clamp = false }\\n")
        text = "FILES:\\n- Sources/Sampler.swift: added clamp\\nNOTES: none"
    print("[claude-code:warning] something on stdout first")
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text, "session_id": sid}))
''')


class AgentSpecTest(unittest.TestCase):
    def test_build_agents(self):
        d = runner.agent_spec("foundry:implement")
        self.assertEqual(d["model"], "sonnet")
        self.assertEqual(d["tools"], ["Read", "Write", "Edit", "Grep", "Glob"])
        self.assertIn("FILES:", d["prompt"])
        self.assertIsNone(runner.agent_spec("foundry:implement-review")["model"])  # inherit: the caller's model
        self.assertEqual(runner.agent_spec("foundry:inventory")["model"], "haiku")

    def test_command_pins_tools_and_model(self):
        spec = runner.agent_spec("foundry:implement-review")
        cmd = runner.agent_command(spec, "sid", "claude-opus-5-5", "claude")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "Read,Grep,Glob")
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-opus-5-5")
        self.assertIn("--strict-mcp-config", cmd)
        self.assertEqual(json.loads(cmd[cmd.index("--agents") + 1])["orchestra-stage"]["model"], "claude-opus-5-5")
        self.assertNotIn("--model", runner.agent_command(spec, "sid", None, "claude"))

    def test_every_claude_p_argv_has_strict_mcp_config(self):
        """The stage runner's argv, and the Digest bench's inline argv (it runs on import, so its source is read)."""
        for agent in ("foundry:implement", "foundry:implement-review", "foundry:inventory"):
            cmd = runner.agent_command(runner.agent_spec(agent), "sid", None, "claude")
            self.assertEqual(cmd[1], "-p")
            self.assertIn("--strict-mcp-config", cmd)
        source = (ROOT / "bench" / "digest-accuracy" / "run.py").read_text()
        calls = re.findall(r'\[\s*"claude",\s*"-p".*?\]', source, re.S)
        self.assertTrue(calls)
        for call in calls:
            self.assertIn('"--strict-mcp-config"', call)

    def test_parse_result_skips_warnings(self):
        out = '[warn] x\n{"type":"result","result":"ok","session_id":"a"}\n'
        self.assertEqual(runner.parse_result(out)["result"], "ok")
        with self.assertRaises(runner.RunnerError):
            runner.parse_result("nothing here")


class RunAgentEnvTest(unittest.TestCase):
    """`playbook.cache_5m` reaches the environment of the headless stage `run_agent` starts."""

    class Proc:
        returncode = 0

        def __init__(self, cmd, **kw):
            RunAgentEnvTest.started = {"cmd": cmd, **kw}

        def communicate(self, prompt, timeout=None):
            return json.dumps({"type": "result", "result": "ok", "session_id": "s"}), ""

    def run_stage(self, settings):
        tmp = Path(tempfile.mkdtemp(prefix="orchestra-runner-env-"))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(tmp)])
        data = tmp / "data"
        data.mkdir()
        if settings is not None:
            (data / "settings.json").write_text(json.dumps(settings))
        env = {k: v for k, v in os.environ.items() if k not in runner.CACHE_5M_ENV
               and not k.startswith("ANTHROPIC_DEFAULT_") and k != "CLAUDE_CODE_SUBAGENT_MODEL_FORCE"}
        env.update(CLAUDE_PLUGIN_DATA=str(data), ORCHESTRA_CLAUDE_BIN="claude")
        with unittest.mock.patch.dict(os.environ, env, clear=True), \
                unittest.mock.patch.object(runner.subprocess, "Popen", self.Proc):
            runner.run_agent("foundry:inventory", "p", str(tmp), None, tmp / "err.log")
        return self.started

    def test_the_family_becomes_the_approved_id_in_both_places(self):
        cmd = self.run_stage(None)["cmd"]
        approved = json.loads((ROOT / "config" / "models.json").read_text())["families"]["haiku"]
        self.assertEqual(cmd[cmd.index("--model") + 1], approved)
        self.assertEqual(json.loads(cmd[cmd.index("--agents") + 1])["orchestra-stage"]["model"], approved)

    def test_off_by_default(self):
        started = self.run_stage(None)
        for key in runner.CACHE_5M_ENV:
            self.assertNotIn(key, started["env"])
        self.assertIn("--strict-mcp-config", started["cmd"])

    def test_on_sets_both_variables(self):
        env = self.run_stage({"playbook.cache_5m": True})["env"]
        self.assertEqual(env["CLAUDE_CODE_PROMPT_CACHE_TTL"], "5m")
        self.assertEqual(env["CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL"], "5m")
        self.assertEqual(env["ORCHESTRA_HEADLESS_STAGE"], "1")


class PriceSessionsTest(unittest.TestCase):
    """runner.price_sessions: what sessions cost, with estimates counted and unknown sessions listed, never free."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.projects = Path(tmp.name) / "projects"  # <config dir>/projects
        self.projects.mkdir()

    def transcript(self, session, *records):
        write_jsonl(self.projects / "proj" / f"{session}.jsonl", records)

    def test_a_known_model_is_priced(self):
        self.transcript("a", record(inp=1_000_000))
        out = runner.price_sessions(["a"], projects=self.projects)
        self.assertEqual(out, {"usd": Decimal(4), "estimated_usd": Decimal(0), "estimated": [], "unknown": []})

    def test_a_model_with_no_price_is_an_estimate_at_the_dearest_model(self):
        self.transcript("a", record(inp=1_000_000), record(model="claude-nimbus-9", msg_id="m2", inp=1_000_000))
        dearest = ledger.dearest_rates(ledger.load_rates())["input"]
        out = runner.price_sessions(["a"], projects=self.projects)
        self.assertEqual(out["estimated"], ["a"])
        self.assertEqual(out["estimated_usd"], dearest)
        self.assertEqual(out["usd"], Decimal(4) + dearest)
        self.assertEqual(out["unknown"], [])

    def test_a_session_with_no_transcript_is_unknown_not_zero(self):
        self.transcript("a", record(inp=1_000_000))
        out = runner.price_sessions(["a", "gone", "a"], projects=self.projects)
        self.assertEqual((out["usd"], out["unknown"]), (Decimal(4), ["gone"]))

    def test_unreadable_rates_make_every_session_unknown(self):
        self.transcript("a", record(inp=1_000_000))
        with unittest.mock.patch.object(ledger, "load_rates", side_effect=ledger.LedgerError("no rates")):
            out = runner.price_sessions(["a", "b"], projects=self.projects)
        self.assertEqual((out["usd"], out["unknown"]), (Decimal(0), ["a", "b"]))

    def test_spent_usd_is_none_when_a_session_is_unknown_and_counts_estimates(self):
        self.transcript("a", record(model="claude-nimbus-9", inp=1_000_000))
        known = {"session": "a", "stage": "draft", "mode": "draft"}
        with unittest.mock.patch.object(ledger, "config_dir", return_value=self.projects.parent):
            self.assertEqual(runner.spent_usd({"headless": [known]}),
                             ledger.dearest_rates(ledger.load_rates())["input"])
            state = {"headless": [known, {"session": "gone", "stage": "draft", "mode": "draft"}]}
            self.assertIsNone(runner.spent_usd(state))
            self.assertEqual(state["unpriced"], ["gone"])


class DriveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.data.mkdir()
        (self.base / "rules.md").write_text(CHECK_RULES)
        self.st = pb.start_build(self.data, "s1", self.repo, ["--rules", str(self.base / "rules.md")], SETTINGS)
        self.calls = []

    def agent(self, reviews=("VERDICT: pass\nISSUES:\nnone",), fail_modes=()):
        reviews = list(reviews)

        def fn(agent, prompt, cwd, model, log_path):
            mode = pb.load(self.data, "s1")["pending_agent"]["mode"]
            self.calls.append(mode)
            if mode in fail_modes:
                raise runner.RunnerError("boom")
            if mode == "inventory":
                return "SUMMARY: x\nITEMS:\n- none\nOPEN:\n- none", f"h{len(self.calls)}"
            if mode == "review":
                return reviews.pop(0), f"h{len(self.calls)}"
            if mode == "draft":  # a first draft that misses the job: the check fails
                (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var x = 1 }\n")
            else:
                (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
            return "FILES:\n- Sources/Sampler.swift: changed", f"h{len(self.calls)}"
        return fn

    def test_whole_run_with_real_check(self):
        st = runner.drive(self.data, "s1", self.st["run_id"],
                          agent_fn=self.agent(reviews=["VERDICT: fix\nISSUES:\n1. a.swift:1: add a test", "VERDICT: pass"]))
        self.assertTrue(st["done"])
        # the review asks for a change: one more fix round, its check, and no second review (max_reviews 1)
        self.assertEqual(self.calls, ["inventory", "draft", "fix", "review", "fix"])
        self.assertEqual([c["ok"] for c in st["checks"]], [False, True, True])
        self.assertTrue(pb.passed(st))
        self.assertEqual([h["stage"] for h in st["headless"]], ["inventory", "draft", "fix", "review", "fix"])
        self.assertIsNone(st["pending_agent"])

    def test_agent_failure_is_retried_once_then_ends_the_run(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(fail_modes=("draft",)))
        self.assertEqual(self.calls, ["inventory", "draft", "draft"])
        self.assertTrue(st["done"])
        self.assertIn("draft agent failed 2 times", st["outcome"])
        self.assertFalse(pb.passed(st))

    def test_a_replaced_run_stops_the_runner(self):
        with self.assertRaises(runner.RunnerError):
            runner.drive(self.data, "s1", "another-run", agent_fn=self.agent())

    def plan(self, percent, mode="ask", at_stop="stop"):
        (self.data / "settings.json").write_text(json.dumps({"gates.plan_limit.mode": mode,
                                                             "gates.plan_limit.at_stop": at_stop}))
        (self.data / "plan-limits.json").write_text(json.dumps({
            "captured_at": time.time(), "five_hour": {"used_percentage": percent, "resets_at": time.time() + 3600}}))

    # ---- the run's limits: budget, the pause before the step-up, the fix-round override

    def stubborn(self):
        """An agent whose drafts and fixes never pass the check until the step-up."""
        def fn(agent, prompt, cwd, model, log_path):
            mode = pb.load(self.data, "s1")["pending_agent"]["mode"]
            self.calls.append(mode)
            if mode == "inventory":
                return "SUMMARY: x\nITEMS:\n- none\nOPEN:\n- none", "h0"
            if mode == "review":
                return "VERDICT: pass\nISSUES:\nnone", f"h{len(self.calls)}"
            body = "clamp" if mode == "step_up" else "x"
            (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var %s = 1 }\n" % body)
            return "FILES:\n- Sources/Sampler.swift: changed", f"h{len(self.calls)}"
        return fn

    def spent(self, *amounts):
        """A price reader: the cost so far is the next amount for each call (the last one repeats)."""
        queue = [Decimal(str(a)) for a in amounts]
        return lambda state: queue.pop(0) if len(queue) > 1 else queue[0]

    def test_budget_spent_stops_the_run_before_the_next_stage(self):
        # nothing spent at the inventory, $1.50 before the draft: over the $1 budget
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(),
                          spent_fn=self.spent(0, "1.50"), max_usd="1")
        self.assertEqual(self.calls, ["inventory"])
        self.assertTrue(st["done"])
        self.assertTrue(st["outcome"].startswith("budget:"))
        self.assertTrue(st["budget_stopped"])
        self.assertFalse(pb.passed(st))
        self.assertIsNone(st["pending_agent"])
        report = pb.report(st, self.data, None)
        self.assertIn("budget reached", report)
        self.assertIn("Why: budget:", report)
        self.assertEqual(report.splitlines()[1], "RESULT: stopped (budget)")

    def test_budget_stopped_is_stopped_whatever_the_check_says(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(),
                          spent_fn=self.spent(0, "1.50"), max_usd="1")
        for ok in (True, False):
            st["checks"] = [{"ok": ok, "exit": 0 if ok else 1, "summary": "s"}]
            self.assertEqual(pb.report(st, self.data, None).splitlines()[1], "RESULT: stopped (budget)")

    def test_other_runs_keep_their_result_line(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(),
                          spent_fn=self.spent("0.10"), max_usd=5)
        self.assertEqual(pb.report(st, self.data, None).splitlines()[1], "RESULT: pass")
        st["checks"] = [{"ok": False, "exit": 1, "summary": "s"}]
        self.assertEqual(pb.report(st, self.data, None).splitlines()[1], "RESULT: fail")
        st["checks"] = [{"ok": True, "exit": 0, "summary": "s"}]
        st["review_history"] = [{"verdict": "fail", "issues": "x"}]
        st["changed_since_review"] = ["a.py"]
        self.assertEqual(pb.report(st, self.data, None).splitlines()[1], "RESULT: pass (last fix not reviewed)")

    def test_budget_not_reached_lets_the_run_finish(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(),
                          spent_fn=self.spent("0.10"), max_usd=5)
        self.assertTrue(pb.passed(st))
        self.assertEqual(st["spent_usd"], "0.10")
        self.assertFalse(pb.limits(st)["budget_spent"])

    def test_the_budget_of_the_run_comes_from_its_settings(self):
        pb.start_build(self.data, "s1", self.repo, ["--rules", str(self.base / "rules.md")],
                       {**SETTINGS, "playbook.max_usd": 3})
        st = pb.load(self.data, "s1")
        self.assertEqual(st["max_usd"], "3")
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.agent(), spent_fn=self.spent(3))
        self.assertEqual(self.calls, [])
        self.assertTrue(st["outcome"].startswith("budget:"))

    def test_no_budget_never_prices_anything(self):
        def boom(state):
            raise AssertionError("priced a run with no budget")
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(), spent_fn=boom)
        self.assertTrue(pb.passed(st))

    def test_an_unknown_cost_stops_a_capped_run(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(),
                          spent_fn=lambda s: None, max_usd=1)
        self.assertEqual(self.calls, [])  # never keeps running with the cap unchecked
        self.assertTrue(st["done"])
        self.assertTrue(st["outcome"].startswith("budget:"))
        self.assertIn("unknown", st["outcome"])
        self.assertFalse(pb.passed(st))
        self.assertEqual(pb.report(st, self.data, None).splitlines()[1], "RESULT: stopped (budget)")

    def test_an_unknown_session_stops_a_capped_run_and_is_named(self):
        """The real price reader: a stage session with no transcript is not free."""
        projects = self.base / "projects"
        projects.mkdir()
        with unittest.mock.patch.object(runner.ledger, "config_dir", return_value=self.base):
            st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent(), max_usd=100)
        self.assertEqual(self.calls, ["inventory"])  # the first stage ran; its session has no record
        self.assertTrue(st["outcome"].startswith("budget:"))
        self.assertIn("h1", st["outcome"])

    def test_no_cap_with_unknown_cost_runs_as_before(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent())
        self.assertTrue(pb.passed(st))

    def test_the_step_up_goes_ahead_by_itself_by_default(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.stubborn())
        self.assertEqual(self.calls, ["inventory", "draft", "fix", "step_up", "review"])
        self.assertIsNone(st.get("paused"))
        self.assertTrue(st["stepped_up"])

    def test_confirm_step_up_pauses_before_it_and_yes_goes_on(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.stubborn(), confirm_step_up=True)
        self.assertEqual(self.calls, ["inventory", "draft", "fix"])
        self.assertFalse(st["done"])
        self.assertEqual(st["paused"]["kind"], "step_up")
        self.assertEqual(st["next"]["mode"], "step_up")
        self.assertTrue(pb.limits(st)["paused"])
        self.assertEqual(runner.wait(self.data, "s1", 0)[1], "paused")  # waiting is not a dead runner
        with unittest.mock.patch.object(runner, "launch") as launch:
            self.assertEqual(runner.answer(self.data, "s1", True), "step-up confirmed")
            launch.assert_called_once()
        st = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn())
        self.assertEqual(self.calls[3:], ["step_up", "review"])
        self.assertTrue(pb.passed(st))

    def test_confirm_step_up_no_ends_the_run_before_the_step_up(self):
        runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.stubborn(), confirm_step_up=True)
        self.assertEqual(runner.answer(self.data, "s1", False), "step-up declined")
        st = pb.load(self.data, "s1")
        self.assertTrue(st["done"])
        self.assertIn("declined", st["outcome"])
        self.assertNotIn("step_up", self.calls)
        with self.assertRaises(runner.RunnerError):
            runner.answer(self.data, "s1", True)  # nothing left to answer

    def test_a_paused_run_asked_again_stays_paused(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.stubborn(), confirm_step_up=True)
        again = runner.drive(self.data, "s1", st["run_id"], agent_fn=self.stubborn())
        self.assertEqual(again["paused"], st["paused"])
        self.assertEqual(self.calls, ["inventory", "draft", "fix"])

    def test_max_fix_rounds_override_per_run(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.stubborn(), max_fix_rounds=1)
        self.assertEqual(st["max_rounds"], 1)
        self.assertEqual(self.calls, ["inventory", "draft", "fix"])
        self.assertIn("check still failing after 1 fix rounds", st["outcome"])
        self.assertEqual(pb.limits(st)["fix_rounds_left"], 0)

    def test_limits_function_reports_every_limit(self):
        runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.stubborn(), spent_fn=self.spent("2.5"),
                     max_usd=10, confirm_step_up=True)
        lim = pb.limits(pb.load(self.data, "s1"))
        self.assertEqual((lim["max_usd"], lim["spent_usd"], lim["left_usd"]), ("10", "2.5", "7.5"))
        self.assertEqual((lim["rounds"], lim["max_fix_rounds"], lim["fix_rounds_left"]), (1, 2, 1))
        self.assertTrue(lim["confirm_step_up"] and lim["step_up_next"] and not lim["step_up_confirmed"])
        self.assertEqual(lim["paused"]["kind"], "step_up")

    def test_plan_limit_stops_the_run_before_its_first_stage(self):
        self.plan(97)
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent())
        self.assertEqual(self.calls, [])
        self.assertTrue(st["done"])
        self.assertTrue(st["outcome"].startswith("plan-limit:"), st["outcome"])

    def test_plan_limit_lets_the_running_stage_finish_then_ends_the_run(self):
        for at_stop, words in (("finish_stage", "finished"), ("stop", "stopped before"),
                               ("ask", "Ask the user whether to continue anyway")):
            with self.subTest(at_stop):
                self.setUp()  # a fresh run
                self.plan(10, at_stop=at_stop)
                inner = self.agent()

                def fn(agent, prompt, cwd, model, log_path):  # the limit is reached while the stage runs
                    out = inner(agent, prompt, cwd, model, log_path)
                    self.plan(97, at_stop=at_stop)
                    return out

                st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=fn)
                self.assertEqual(self.calls, ["inventory"])  # the stage that ran was kept, none was started after it
                self.assertTrue(st["inventory_path"])
                self.assertTrue(st["done"])
                self.assertTrue(st["outcome"].startswith("plan-limit:"), st["outcome"])
                self.assertIn(words, st["outcome"])

    def test_plan_limit_in_warn_mode_never_stops_the_run(self):
        self.plan(100, mode="warn")
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent())
        self.assertTrue(st["done"])
        self.assertFalse(st["outcome"].startswith("plan-limit:"), st["outcome"])
        self.assertEqual(self.calls[0], "inventory")

    def test_main_ends_the_run_on_an_unexpected_error(self):
        with unittest.mock.patch.object(runner, "drive", side_effect=ValueError("bad")):
            self.assertEqual(runner.main(self.data, "s1", self.st["run_id"]), 1)
        st = pb.load(self.data, "s1")
        self.assertTrue(st["done"])
        self.assertIn("the runner stopped: ValueError: bad", st["outcome"])


class OneTurnCliTest(unittest.TestCase):
    """build-start launches the runner (with a stand-in claude); implement-wait prints the report."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.data.mkdir()
        (self.base / "rules.md").write_text(CHECK_RULES)
        fake = self.base / "bin" / "claude"
        fake.parent.mkdir()
        fake.write_text(FAKE_CLAUDE)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.fake = fake
        self.env = {**os.environ, "ORCHESTRA_CLAUDE_BIN": str(fake), "CLAUDE_CONFIG_DIR": str(self.base / "cfg")}
        self.env.pop("CLAUDE_PROJECT_DIR", None)
        self.env.pop("ORCHESTRA", None)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "orchestra.py"), "--data", str(self.data), *args],
                              cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=120)

    def test_one_turn_build(self):
        out = self.cli("build-start", "--session", "s1", "--rules", str(self.base / "rules.md")).stdout
        self.assertIn("one turn", out)
        self.assertIn("implement-wait", out)
        self.assertNotIn("Agent tool", out)
        report = ""
        for _ in range(20):
            r = self.cli("implement-wait", "--session", "s1", "--wait", "5")
            if "RESULT:" in r.stdout:
                report = r.stdout
                break
            self.assertIn("still running", r.stdout)
        self.assertIn("RESULT: pass", report, report)
        self.assertIn("- Sources/Sampler.swift", report)
        self.assertIn("Cost note:", report)  # no transcripts under the stand-in config folder
        calls = [json.loads(x) for x in (self.fake.parent / "calls.jsonl").read_text().splitlines()]
        self.assertEqual([c["description"].split("(")[1].rstrip(")") for c in calls],
                         ["inventory", "implement", "implement-review"])
        self.assertEqual(calls[0]["tools"], ["Read", "Grep", "Glob"])
        st = pb.load(self.data, "s1")
        self.assertTrue(st["one_turn"])
        # the hook refuses a stage agent the caller tries to start itself
        hook = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), "pre-agent"],
                              input=json.dumps({"session_id": "s1", "cwd": str(self.repo), "tool_name": "Agent",
                                                "tool_input": {"subagent_type": "foundry:implement", "prompt": "DRAFT"}}),
                              env={**self.env, "CLAUDE_PLUGIN_DATA": str(self.data)}, capture_output=True, text=True)
        self.assertIn("own runner", hook.stdout)

    def test_off_falls_back_to_relay(self):
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestra.json").write_text(json.dumps({"playbook.one_turn": False}))
        out = self.cli("build-start", "--session", "s2", "--rules", str(self.base / "rules.md")).stdout
        self.assertIn("call the Agent tool", out)
        self.assertNotIn("one turn", out)

    def test_a_required_review_fails_at_start_when_the_run_is_not_one_turn(self):
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestra.json").write_text(json.dumps({"playbook.one_turn": False}))
        (self.base / "gate.md").write_text(GATE_RULES)
        out = self.cli("build-start", "--session", "s4", "--rules", str(self.base / "gate.md"), "--require-review").stdout
        self.assertIn("the Foundry review this run requires did not run", out)
        self.assertIn("playbook.one_turn is off", out)
        self.assertNotIn("uses Orchestra's own reviewer", out)
        self.assertNotIn("call the Agent tool", out)
        st = pb.load(self.data, "s4")
        self.assertTrue(st["done"])
        self.assertFalse(pb.passed(st))
        report = self.cli("playbook-report", "--session", "s4").stdout
        self.assertIn("RESULT: fail", report)
        self.assertIn("Why: failed: the Foundry review this run requires did not run", report)

    def test_dead_runner_is_relaunched_then_given_up(self):
        out = self.cli("build-start", "--session", "s3", "--rules", str(self.base / "rules.md")).stdout
        self.assertIn("implement-wait", out)
        st = pb.load(self.data, "s3")
        rf = runner.runner_file(st, self.data)
        # wait for the real runner to finish, then pretend it died early, twice
        for _ in range(100):
            if pb.load(self.data, "s3")["done"]:
                break
            time.sleep(0.2)
        with pb.update(self.data, "s3") as box:
            box["data"]["done"] = False
            box["data"]["next"] = {"check": True}
            box["data"]["checks"] = []
        rf.write_text(json.dumps({"pid": 999999, "started": time.time(), "launches": runner.MAX_RELAUNCHES}))
        r = self.cli("implement-wait", "--session", "s3", "--wait", "5")
        self.assertIn("RESULT: fail", r.stdout)
        self.assertIn("the runner stopped 2 times", r.stdout)


GATE_RULES = CHECK_RULES.replace("## Check", "## Review gate\ncounsel-review sovereign\n\n## Check")
CRIT = {"level": "critical", "title": "clamp ignores lo > hi", "file": "Sources/Sampler.swift", "start_line": 1,
        "end_line": 1, "blurb": "No error when lo > hi.", "evidence": ["no guard"], "skills": ["bugs"]}
LOW = {"level": "low", "title": "name could be clearer", "file": "Sources/Sampler.swift", "start_line": 1,
       "end_line": 1, "blurb": "Minor.", "skills": ["project-rules"]}
MEDIUM = {**CRIT, "level": "medium", "title": "clamp is not documented"}


class GateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.data.mkdir()
        (self.base / "rules.md").write_text(GATE_RULES)
        self.st = pb.start_build(self.data, "s1", self.repo, ["--rules", str(self.base / "rules.md")],
                                 {**SETTINGS, "playbook.counsel_fix_levels": ["critical"], "playbook.counsel_max_reviews": 3})
        self.modes, self.prompts, self.gates = [], [], []

    def agent(self, agent, prompt, cwd, model, log_path):
        mode = pb.load(self.data, "s1")["pending_agent"]["mode"]
        self.modes.append(mode)
        self.prompts.append(prompt)
        if mode == "inventory":
            return "SUMMARY: x\nITEMS:\n- none\nOPEN:\n- none", "inv"
        if mode == "review":
            return "VERDICT: pass", "rev"
        (Path(cwd) / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
        return "FILES:\n- Sources/Sampler.swift", mode

    def gate(self, *results):
        results = list(results)

        def fn(state, data_dir, model):
            self.gates.append({"model": model, "input": runner.gate_input(state)})
            r = results.pop(0)
            if isinstance(r, Exception):
                raise r
            n = len(self.gates)
            counts = {lv: sum(1 for f in r if f["level"] == lv) for lv in pb.LEVELS}
            return {"run_id": f"run{n}", "sessions": [f"gate{n}"], "counts": counts, "findings": r}
        return fn

    def test_rules_and_args(self):
        self.assertEqual(pb.parse_review_gate("counsel-review sovereign"), "sovereign")
        self.assertEqual(pb.parse_review_gate("foundry sovereign"), "sovereign")
        self.assertEqual(pb.parse_review_gate("- `counsel-review default`"), "default")
        self.assertIsNone(pb.parse_review_gate(""))
        for bad in ("counsel-review a\ncounsel-review b",):
            with self.assertRaises(pb.PlaybookError):
                pb.parse_review_gate(bad)
        # a name that is not Foundry is a persona's gate, refused where the persona cannot be found
        with self.assertRaises(pb.PlaybookError):
            pb.check_persona_gates(pb.parse_review_gates("counsel sovereign")[1])
        self.assertEqual(self.st["gate"]["routine"], "sovereign")
        self.assertEqual(self.st["max_reviews"], 3)
        (self.base / "plain.md").write_text(CHECK_RULES)
        st = pb.start_build(self.data, "s2", self.repo, ["--rules", str(self.base / "plain.md"), "--counsel", "default"], SETTINGS)
        self.assertEqual(st["gate"]["routine"], "default")
        self.assertNotIn("gate", pb.start_build(self.data, "s3", self.repo, ["--rules", str(self.base / "plain.md")], SETTINGS))

    def test_critical_goes_to_a_fix_round_then_a_narrow_review(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], review_model="claude-sonnet-5-6",
                          agent_fn=self.agent, gate_fn=self.gate([CRIT, LOW], [LOW]))
        self.assertEqual(self.modes, ["inventory", "draft", "fix"])  # Orchestra's own reviewer never runs
        self.assertIn("clamp ignores lo > hi", self.prompts[-1])  # the finding is the fix round's brief
        self.assertIn("Evidence: no guard", self.prompts[-1])
        first, second = self.gates[0]["input"], self.gates[1]["input"]
        self.assertEqual(self.gates[0]["model"], "claude-sonnet-5-6")
        self.assertEqual((first["mode"], first["routine"], first["base"]), ("self", "sovereign", st["base_commit"]))
        self.assertNotIn("previous", first)
        self.assertEqual(len(first["context"]), 2)  # the inventory and the brief
        self.assertEqual(second["skills"], ["bugs"])  # only the skill that blocked
        self.assertEqual((second["previous"], second["carry"]), ("run1", True))
        self.assertTrue(st["done"])
        self.assertTrue(pb.passed(st), st["outcome"])
        self.assertEqual([h["session"] for h in st["headless"] if h["mode"] == "gate"], ["gate1", "gate2"])
        text = pb.report(st, self.data, None)
        self.assertIn("Review gate: Foundry sovereign, 2 review(s), last run2: passed after fixing 1 finding(s)", text)
        self.assertIn("Low: Sources/Sampler.swift:1-1 name could be clearer", text)

    def restart(self, *argv, setting=("critical",)):
        """Replace the run of setUp by one started with these arguments and this fix-levels setting."""
        self.st = pb.start_build(self.data, "s1", self.repo, list(argv),
                                 {**SETTINGS, "playbook.counsel_fix_levels": list(setting), "playbook.counsel_max_reviews": 3})

    def drive_medium(self):
        """A run whose first gate finds one medium issue and whose next finds nothing."""
        return runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent, gate_fn=self.gate([MEDIUM], []))

    def assert_medium_fixed(self, st):
        self.assertEqual(st["gate"]["fix_levels"], ["critical", "medium"])
        self.assertEqual(self.modes, ["inventory", "draft", "fix"])
        self.assertIn("clamp is not documented", self.prompts[-1])
        self.assertTrue(pb.passed(st), st["outcome"])

    def test_without_a_key_a_medium_finding_does_as_the_setting_says(self):
        st = self.drive_medium()
        self.assertEqual(st["gate"]["fix_levels"], ["critical"])
        self.assertEqual(self.modes, ["inventory", "draft"])
        self.assertTrue(pb.passed(st), st["outcome"])

    def test_the_flag_sends_a_medium_finding_to_a_fix_round(self):
        self.restart("--rules", str(self.base / "rules.md"), "--fix-levels", "medium")
        self.assert_medium_fixed(self.drive_medium())

    def test_the_routine_key_sends_a_medium_finding_to_a_fix_round(self):
        (self.data / "routines").mkdir()
        (self.data / "routines" / "strict.toml").write_text(
            'check = ["grep -q clamp Sources/Sampler.swift"]\nreview_gate = "foundry sovereign"\n'
            'gate_fix_levels = ["medium"]\n')
        (self.base / "job.md").write_text("# Add clamp\n\nAdd a clamp option.\n")
        self.restart("--routine", "strict", "--job", str(self.base / "job.md"), "--files", "Sources/Sampler.swift")
        self.assert_medium_fixed(self.drive_medium())

    def test_naming_fewer_levels_than_the_setting_removes_none(self):
        self.restart("--rules", str(self.base / "rules.md"), "--fix-levels", "critical",
                     setting=("critical", "medium"))
        self.assert_medium_fixed(self.drive_medium())

    def test_fix_levels_add_up_in_level_order(self):
        setting = {"playbook.counsel_fix_levels": ["low"]}
        self.assertEqual(pb.gate_fix_levels(setting, ["medium"], ["critical", "low"]), ["critical", "medium", "low"])
        self.assertEqual(pb.gate_fix_levels(setting, [], []), ["low"])

    def test_a_bad_fix_levels_value_is_refused(self):
        for bad in ("high", "", "medium,", "Medium"):
            with self.subTest(bad=bad), self.assertRaisesRegex(pb.PlaybookError, "--fix-levels"):
                pb.parse_build_args(["--rules", "r.md", "--fix-levels", bad])
        self.assertEqual(pb.parse_build_args(["--rules", "r.md", "--fix-levels=medium, low"])["fix_levels"],
                         ["medium", "low"])

    def test_still_blocked_after_the_last_review_fails(self):
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent,
                          gate_fn=self.gate([CRIT], [CRIT], [CRIT]))
        self.assertTrue(st["done"])
        self.assertFalse(pb.passed(st))
        self.assertIn("still blocked", pb.report(st, self.data, None))

    def test_gate_failure_is_retried_then_ends_the_run(self):
        err = runner.RunnerError("not signed in")
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent, gate_fn=self.gate(err, err))
        self.assertIn("Foundry gate failed 2 times: not signed in", st["outcome"])
        self.assertFalse(pb.passed(st))

    def test_falls_back_to_orchestras_reviewer_without_counsel(self):
        with unittest.mock.patch.object(runner, "gate_available", return_value=False):
            st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent)
        self.assertEqual(self.modes, ["inventory", "draft", "review"])
        self.assertTrue(pb.passed(st))
        self.assertIn("did not run (Foundry, which holds Foundry, is not installed", pb.report(st, self.data, None))
        self.assertNotIn("required", st["gate"])
        self.assertNotIn("requires", pb.report(st, self.data, None))

    def require(self):
        self.restart("--rules", str(self.base / "rules.md"), "--require-review")

    def test_a_required_review_that_cannot_run_fails_the_run(self):
        self.require()
        self.assertTrue(self.st["gate"]["required"])
        with unittest.mock.patch.object(runner, "gate_available", return_value=False):
            st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent)
        self.assertEqual(self.modes, ["inventory", "draft"])  # Orchestra's own reviewer never runs
        self.assertTrue(st["done"])
        self.assertTrue(st["aborted"])
        self.assertFalse(pb.passed(st))
        report = pb.report(st, self.data, None)
        self.assertEqual(report.splitlines()[1], "RESULT: fail")
        self.assertIn("Why: failed: the Foundry review this run requires did not run (Foundry", report)
        self.assertIn("Review gate: Foundry sovereign (required) did not run", report)

    def test_a_required_review_that_runs_passes_and_the_report_says_it_was_required(self):
        self.require()
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent, gate_fn=self.gate([]))
        self.assertTrue(pb.passed(st), st["outcome"])
        self.assertIn("Review gate: Foundry sovereign (required), 1 review(s)", pb.report(st, self.data, None))

    def test_a_required_review_is_missing_without_a_run_or_after_a_later_change(self):
        self.require()
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent, gate_fn=self.gate([]))
        for change, said in (({"changed_since_review": True}, "did not cover the last change"),
                             ({"gate": {**st["gate"], "runs": []}}, "never ran"),
                             ({"gate": {**st["gate"], "fell_back": "gone"}}, "did not run (gone)")):
            with self.subTest(said=said):
                self.assertEqual(pb.review_missing({**st, **change}), said)
                self.assertFalse(pb.passed({**st, **change}))

    def test_a_required_run_whose_last_fix_was_not_reviewed_says_why(self):
        self.require()
        with pb.update(self.data, "s1") as box:
            box["data"]["max_reviews"] = 1
        st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent, gate_fn=self.gate([CRIT]))
        self.assertEqual(self.modes, ["inventory", "draft", "fix"])
        self.assertFalse(pb.passed(st))
        self.assertIn("the Foundry review this run requires did not cover the last change", st["outcome"])
        self.assertIn("The last change was not reviewed", pb.report(st, self.data, None))

    def test_a_required_review_with_no_gate_is_refused_at_start(self):
        (self.base / "plain.md").write_text(CHECK_RULES)
        (self.data / "routines").mkdir()
        (self.data / "routines" / "nogate.toml").write_text('check = ["true"]\nreview_required = true\n')
        (self.base / "job.md").write_text("# Add clamp\n\nAdd a clamp option.\n")
        for argv in (["--rules", str(self.base / "plain.md"), "--require-review"],
                     ["--routine", "nogate", "--job", str(self.base / "job.md"), "--files", "Sources/Sampler.swift"]):
            with self.subTest(argv=argv), self.assertRaisesRegex(pb.PlaybookError, "names no Foundry gate"):
                pb.start_build(self.data, "s2", self.repo, argv, SETTINGS)
        self.assertIsNone(pb.load(self.data, "s2"))

    def test_the_routine_key_requires_the_review(self):
        (self.data / "routines").mkdir()
        (self.data / "routines" / "must.toml").write_text(
            'check = ["grep -q clamp Sources/Sampler.swift"]\nreview_gate = "foundry sovereign"\n'
            'review_required = true\n')
        (self.base / "job.md").write_text("# Add clamp\n\nAdd a clamp option.\n")
        self.restart("--routine", "must", "--job", str(self.base / "job.md"), "--files", "Sources/Sampler.swift")
        self.assertTrue(self.st["gate"]["required"])
        with unittest.mock.patch.object(runner, "gate_available", return_value=False):
            st = runner.drive(self.data, "s1", self.st["run_id"], agent_fn=self.agent)
        self.assertNotIn("review", self.modes)
        self.assertFalse(pb.passed(st))

    def test_finds_the_review_pack_next_to_orchestra(self):
        if (ROOT.parent / "foundry").is_dir():
            self.assertTrue(runner.gate_available())
            self.assertEqual(packs.load_pack(runner.GATE_PACK)["plugin"]["name"], "foundry")

    def engine(self, status, result=None, error=None, sessions=("a", "b")):
        """Stands in for the pack engine: pack-start makes the run's folder, pack-wait says how it ended."""
        self.started = []

        def start(data_dir, pack, input_file, session, model, project=None, max_usd=None):
            self.started.append((pack, json.loads(input_file.read_text()), session, model))
            self.max_usd = max_usd
            folder = packs.run_dir(data_dir, "p1")
            (folder / "logs").mkdir(parents=True, exist_ok=True)
            (folder / "logs" / "prepare.log").write_text("error: no routine sovereign\n")
            (folder / "state.json").write_text(json.dumps({"sessions": [{"session": x} for x in sessions]}))
            return "p1"

        answers = [{"status": "running"}, {"status": status, "result": result, "error": error}]
        counsel = self.base / "counsel-data"  # where a finished review has moved to
        return unittest.mock.patch.multiple(packs, start=start, wait=lambda *a: answers.pop(0),
                                            find_plugin=lambda name: {"data": counsel})

    def test_runs_the_review_pack_and_reads_its_findings(self):
        review = self.base / "counsel-data" / "runs" / "r1"
        review.mkdir(parents=True)
        (review / "findings.json").write_text(json.dumps({"counts": {"critical": 1}, "findings": [CRIT]}))
        with self.engine("pass", {"run_id": "r1", "run_dir": str(self.base / "gone")}):
            out = runner.run_gate(pb.load(self.data, "s1"), self.data, "claude-sonnet-5-6")
        self.assertEqual(out, {"run_id": "r1", "sessions": ["a", "b"], "counts": {"critical": 1}, "findings": [CRIT]})
        pack, want, session, model = self.started[0]
        self.assertEqual((pack, session, model), ("foundry:review", "s1", "claude-sonnet-5-6"))
        self.assertEqual(want["repo"], str(self.repo.resolve()))
        self.assertIsNone(pb.load(self.data, "s1")["gate"]["pack_run"])

    def test_the_gate_pack_gets_the_builds_remaining_budget_as_its_cap(self):
        with pb.update(self.data, "s1") as box:
            box["data"]["max_usd"] = "5"
        with unittest.mock.patch.object(runner, "spent_usd", return_value=Decimal("1.50")), \
                self.engine("fail", error="Step prepare exited with code 1 (log: x)"):
            with self.assertRaises(runner.RunnerError):
                runner.run_gate(pb.load(self.data, "s1"), self.data, None)
        self.assertEqual(self.max_usd, "3.50")

    def test_a_gate_with_the_cap_spent_or_unknown_gets_the_smallest_cap_not_none(self):
        with pb.update(self.data, "s1") as box:
            box["data"]["max_usd"] = "5"
        for spent in (Decimal(5), None):
            with unittest.mock.patch.object(runner, "spent_usd", return_value=spent), self.engine("fail", error="x"):
                with self.assertRaises(runner.RunnerError):
                    runner.run_gate(pb.load(self.data, "s1"), self.data, None)
            self.assertEqual(self.max_usd, "0.0001")

    def test_a_build_with_no_cap_starts_the_gate_with_none(self):
        with self.engine("fail", error="x"):
            with self.assertRaises(runner.RunnerError):
                runner.run_gate(pb.load(self.data, "s1"), self.data, None)
        self.assertIsNone(self.max_usd)

    def test_a_failed_review_says_why_and_keeps_its_cost(self):
        with self.engine("fail", error="Step prepare exited with code 1 (log: x)"):
            with self.assertRaises(runner.RunnerError) as got:
                runner.run_gate(pb.load(self.data, "s1"), self.data, None)
        self.assertIn("Foundry: no routine sovereign", str(got.exception))
        self.assertEqual(got.exception.sessions, ["a", "b"])

    def test_takes_up_a_review_a_dead_runner_left(self):
        review = self.base / "counsel-data" / "runs" / "r1"
        review.mkdir(parents=True)
        (review / "findings.json").write_text(json.dumps({"counts": {}, "findings": []}))
        with self.engine("pass", {"run_id": "r1", "run_dir": str(self.base / "gone")}):
            packs.start(self.data, "x", review / "findings.json", None, None)
            with pb.update(self.data, "s1") as box:
                box["data"]["gate"]["pack_run"] = "p1"
            self.started.clear()
            runner.run_gate(pb.load(self.data, "s1"), self.data, None)
        self.assertEqual(self.started, [])


if __name__ == "__main__":
    unittest.main()
