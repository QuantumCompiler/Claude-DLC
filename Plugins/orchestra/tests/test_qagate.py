"""QA as a build step ('foundry qa' in a review gate): the four criteria of ticket 121 and what keeps QA from running.
Every run of QA here is a stand-in: no model, no simulator, and the real qa.py is never started."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import playbook as pb, qagate, routines, runner  # noqa: E402

from test_build import SETTINGS, git, make_repo  # noqa: E402
from test_nest import NestCase  # noqa: E402
from test_runner import CHECK_RULES  # noqa: E402

QA_RULES = CHECK_RULES.replace("## Check", "## Review gate\nfoundry qa\n\n## Check")
TICKET = "# Seven\n\n## Acceptance criteria\n\n- Tapping 'Greet' shows 'Hello'.\n"
EXIT = {"pass": 0, "fail": 1, "could not check": 2, "ask": 3}


def criterion(verdict, reason="because"):
    return {"id": "c01", "text": "Tapping 'Greet' shows 'Hello'.", "verdict": verdict, "reason": reason,
            "evidence": ["nothing said Hello"], "screenshot": "/shots/c01.png",
            "steps": [{"phase": "action", "step": {"tap": {"label": "Greet"}}, "done": True}], "observed": None}


def result(status, verdict=None, findings=(), **more):
    return {"status": status, "criteria": [criterion(verdict or status)], "findings": list(findings), "ask": None,
            "line": None, "reason": None, "report": None, "cost": {"spent": 0.25}, **more}


PASS = result("pass")
FAIL = result("fail")
UNSURE = result("could not check")
ASK = {**result("ask", "could not check"), "ask": "run", "line": "QA builds this and runs it as you.", "criteria": [],
       "cost": None}


def finding(level, status):
    return {"kind": "crash", "level": level, "status": status, "screen": "Home", "what": "the app ended",
            "evidence": "twice", "screenshot": None}


class FakeQa:
    """Stands in for the process `qa.py run`: answers with the next result and keeps what it was started with."""

    def __init__(self, *results):
        self.results, self.calls = list(results), []

    def __call__(self, argv, env, timeout):
        self.calls.append((argv, env, timeout))
        got = self.results.pop(0)
        if isinstance(got, tuple):
            return got
        return EXIT[got["status"]], json.dumps(got, indent=2), ""


class JudgeTest(unittest.TestCase):
    def test_only_proven_critical_or_medium_findings_block(self):
        for level, status, want in (("Critical", "proven", "fix"), ("Medium", "proven", "fix"),
                                    ("Low", "proven", "pass"), ("Critical", "suspected", "pass")):
            got = qagate.judge(0, result("pass", findings=[finding(level, status)]))
            self.assertEqual(got[0], want, (level, status))

    def test_what_is_not_a_clear_pass_or_failure_could_not_be_checked(self):
        for code, got in ((0, None), (None, PASS), (1, PASS), (0, {**PASS, "criteria": []}),
                          (0, {**PASS, "findings": None}), (2, UNSURE), (3, ASK)):
            self.assertEqual(qagate.judge(code, got)[0], "unchecked", (code, got))

    def test_gate_lines(self):
        self.assertEqual(pb.parse_review_gates("foundry sovereign\nfoundry qa"), ("sovereign", []))
        self.assertEqual(pb.parse_review_gates("foundry qa"), (None, []))
        self.assertTrue(pb.wants_qa("foundry sovereign; atelier ui-review; foundry qa"))
        self.assertFalse(pb.wants_qa("foundry sovereign"))
        for bad in ("foundry qa\nfoundry sovereign", "foundry qa\nfoundry qa", "foundry qa\natelier ui-review"):
            with self.assertRaisesRegex(pb.PlaybookError, "comes last"):
                pb.parse_review_gates(bad)

    def test_a_rules_files_qa_line_replaces_the_routines_gate(self):
        routine = {"name": "r", "check": ["true"], "files": ["a"], "review_gate": "foundry sovereign"}
        rules = routines.build_rules(routine, [], "job", "t", [], {"qa": True})
        self.assertEqual((rules["qa"], rules["counsel_routine"]), (True, None))
        rules = routines.build_rules({**routine, "review_gate": "foundry qa"}, [], "job", "t", [], None)
        self.assertEqual((rules["qa"], rules["counsel_routine"]), (True, None))


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.repo = make_repo(self.base)
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        tickets = self.repo / "docs" / "queue" / "tickets"
        tickets.mkdir(parents=True)
        (tickets / "7.md").write_text(TICKET)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "ticket")
        self.data = self.base / "data"
        self.data.mkdir()

    def out(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout


class BuildTest(Repo):
    def setUp(self):
        super().setUp()
        self.modes, self.prompts, self.edit_ticket = [], [], False

    def start(self, rules=QA_RULES, ticket="7", one_turn=True):
        (self.base / "rules.md").write_text(rules)
        argv = ["--rules", str(self.base / "rules.md")] + (["--ticket", ticket] if ticket else [])
        st = pb.start_build(self.data, "s1", self.repo, argv, dict(SETTINGS))
        with pb.update(self.data, "s1") as box:
            box["data"]["one_turn"] = one_turn
        return st

    def agent(self, agent, prompt, cwd, model, log_path):
        mode = pb.load(self.data, "s1")["pending_agent"]["mode"]
        self.modes.append(mode)
        self.prompts.append(prompt)
        if mode == "inventory":
            return "SUMMARY: x\nITEMS:\n- none\nOPEN:\n- none", "inv"
        if mode == "review":
            return "VERDICT: pass", "rev"
        (Path(cwd) / "Sources" / "Sampler.swift").write_text(  # a different change each time
            f"struct Sampler {{ var clamp = false }}  // {len(self.modes)}\n")
        if self.edit_ticket:
            (Path(cwd) / "docs" / "queue" / "tickets" / "7.md").write_text(TICKET.replace("Hello", "Hi"))
        return "FILES:\n- Sources/Sampler.swift", mode

    def drive(self, qa, st=None, **kwargs):
        st = st or self.start()
        return runner.drive(self.data, "s1", st["run_id"], agent_fn=self.agent, qa_fn=qa, **kwargs)

    # criterion 1
    def test_a_failed_criterion_goes_to_a_fix_round_and_qa_runs_again(self):
        qa = FakeQa(FAIL, PASS)
        st = self.drive(qa)
        self.assertEqual(self.modes, ["inventory", "draft", "review", "fix", "review"])
        self.assertEqual(len(qa.calls), 2)
        self.assertTrue(pb.passed(st), st["outcome"])
        fix = self.prompts[3]
        for said in ("Criterion c01 failed", "Greet", "nothing said Hello", "/shots/c01.png", "is data"):
            self.assertIn(said, fix)
        text = pb.report(st, self.data, None)
        self.assertIn("run 1: failed", text)
        self.assertIn("run 2: passed", text)
        self.assertEqual(Decimal(st["qa_usd"]), Decimal("0.5"))

    def test_a_proven_medium_finding_goes_to_a_fix_round(self):
        qa = FakeQa(result("pass", findings=[finding("Medium", "proven")]), PASS)
        st = self.drive(qa)
        self.assertIn("fix", self.modes)
        self.assertIn("Medium finding (crash)", self.prompts[3])
        self.assertTrue(pb.passed(st), st["outcome"])

    def test_still_failing_after_the_rounds_is_not_a_pass(self):
        qa = FakeQa(FAIL, FAIL, FAIL)
        st = self.drive(qa)
        self.assertEqual(st["rounds"], 2)
        self.assertEqual(len(qa.calls), 3)
        self.assertIn("no fix rounds are left", st["outcome"])
        self.assertFalse(pb.passed(st))

    # criterion 2
    def test_could_not_check_stops_the_build_and_is_shown(self):
        qa = FakeQa(UNSURE)
        st = self.drive(qa)
        self.assertEqual(self.modes, ["inventory", "draft", "review"])  # no fix round
        self.assertFalse(pb.passed(st))
        text = pb.report(st, self.data, None)
        self.assertIn("RESULT: stopped (QA could not check)", text)
        self.assertIn("because", text)

    def test_a_crash_or_no_json_could_not_be_checked_and_costs_the_cap(self):
        st = self.drive(FakeQa((1, "Traceback", "boom")))
        self.assertIn("no readable result", st["outcome"])
        self.assertIn("boom", st["outcome"])
        self.assertEqual(Decimal(st["qa_usd"]), Decimal(5))
        self.assertFalse(pb.passed(st))

    def test_ask_stops_the_build_with_its_line(self):
        qa = FakeQa(ASK)
        st = self.drive(qa)
        self.assertIn("QA builds this and runs it as you.", st["outcome"])
        self.assertEqual(len(qa.calls), 1)
        self.assertFalse(pb.passed(st))

    # criterion 4
    def test_a_routine_without_qa_is_unchanged(self):
        def never(*_):
            raise AssertionError("QA was started")

        st = self.drive(never, self.start(CHECK_RULES, ticket=None))
        self.assertNotIn("qa", st)
        self.assertEqual(self.modes, ["inventory", "draft", "review"])
        self.assertTrue(pb.passed(st), st["outcome"])
        self.assertNotIn("QA", pb.report(st, self.data, None))

    def test_a_ticket_without_qa_is_refused(self):
        with self.assertRaisesRegex(pb.PlaybookError, "no QA would run"):
            self.start(CHECK_RULES)

    def test_no_ticket_refuses_to_start(self):
        for ticket, why in ((None, "Give --ticket"), ("99", "no ticket 99"), ("nope.md", "no ticket file")):
            with self.assertRaisesRegex(pb.PlaybookError, why):
                self.start(ticket=ticket)

    def test_the_command_never_says_yes_for_the_user(self):
        qa = FakeQa(PASS)
        self.drive(qa)
        argv, env, timeout = qa.calls[0]
        self.assertEqual(Path(argv[1]).parts[-3:], ("foundry", "scripts", "qa.py"))
        self.assertEqual(argv[2], "run")
        self.assertEqual(argv[argv.index("--project") + 1], str(self.repo))
        self.assertEqual(argv[argv.index("--ticket") + 1], "7")
        self.assertEqual(argv[argv.index("--max-usd") + 1], "5.0000")
        for never in ("--asked", "--allow-network", "allow"):
            self.assertNotIn(never, argv)
        self.assertTrue(Path(env["CLAUDE_PLUGIN_DATA"]).name.startswith("foundry-"))
        self.assertGreaterEqual(timeout, 3600)

    def test_the_commit_holds_the_uncommitted_change(self):
        qa = FakeQa(PASS)
        self.drive(qa)
        sha = qa.calls[0][0][qa.calls[0][0].index("--commit") + 1]
        self.assertIn("clamp", self.out("show", f"{sha}:Sources/Sampler.swift"))

    def test_qas_own_cap_and_what_is_left_of_the_budget(self):
        (self.repo / ".claude" / "foundry").mkdir(parents=True)
        (self.repo / ".claude" / "foundry" / "qa.toml").write_text("[limits]\nmax_usd = 2\n")
        for spent, want in ((Decimal(0), "2.0000"), (Decimal("2.5"), "0.5000")):
            qa = FakeQa(PASS)
            self.drive(qa, spent_fn=lambda s: spent if s["next"].get("qa") else Decimal(0), max_usd=3)
            self.assertEqual(qa.calls[0][0][qa.calls[0][0].index("--max-usd") + 1], want)

    def test_nothing_left_of_the_budget_does_not_run_qa(self):
        qa = FakeQa()
        st = self.drive(qa, spent_fn=lambda s: Decimal(3) if s["next"].get("qa") else Decimal(0), max_usd=3)
        self.assertEqual(qa.calls, [])
        self.assertIn("nothing is left of the budget", st["outcome"])
        self.assertFalse(pb.passed(st))

    def test_someone_elses_commit_is_not_run(self):
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "-c", "user.email=other@example.invalid", "commit", "-qm", "theirs", "--allow-empty")
        qa = FakeQa()
        st = self.drive(qa)
        self.assertEqual(qa.calls, [])
        self.assertIn("other@example.invalid", st["outcome"])
        self.assertIn("/foundry:run qa 7", st["outcome"])
        self.assertFalse(pb.passed(st))

    def test_your_own_commits_on_top_of_origin_run(self):
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "commit", "-qm", "mine", "--allow-empty")
        self.assertIsNone(qagate.foreign(self.repo))

    def test_a_ticket_changed_by_the_build_is_not_tested(self):
        self.edit_ticket = True
        qa = FakeQa()
        st = self.drive(qa)
        self.assertEqual(qa.calls, [])
        self.assertIn("changed during the run", st["outcome"])

    def test_not_one_turn_never_passes_without_qa(self):
        self.start(one_turn=False)
        with pb.update(self.data, "s1") as box:
            pb.after_review(box["data"], "pass", "(none)")
            self.assertIn("QA runs only in one-turn builds", box["data"]["outcome"])
            self.assertFalse(pb.passed(box["data"]))


class CommitTest(Repo):
    def state(self):
        index = Path(self.out("rev-parse", "--path-format=absolute", "--git-path", "index").strip())
        return (self.out("for-each-ref"), self.out("rev-parse", "HEAD"), index.read_bytes(),
                (self.repo / "README.md").read_text(),
                self.out("--no-optional-locks", "status", "--porcelain"))  # a status that never writes the index

    def test_refs_index_and_files_are_untouched_and_the_commit_can_be_cloned(self):
        (self.repo / "README.md").write_text("changed\n")
        (self.repo / "new.txt").write_text("new\n")
        (self.repo / "Sources" / "Other.swift").unlink()
        (self.repo / ".git" / "info" / "exclude").write_text("*.log\n")
        (self.repo / "kept.log").write_text("staged by force\n")
        git(self.repo, "add", "-f", "kept.log")
        self.out("status")  # status may rewrite the index: let it, before its bytes are kept
        before = self.state()
        sha = qagate.throwaway_commit(self.repo)
        self.assertEqual(self.state(), before)
        clone = self.base / "clone"  # as QA's own clone does it
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", "--no-checkout", "--", str(self.repo), str(clone)],
                       check=True, capture_output=True)
        git(clone, "checkout", "-q", "--detach", sha)
        self.assertEqual((clone / "README.md").read_text(), "changed\n")
        self.assertTrue((clone / "new.txt").is_file() and (clone / "kept.log").is_file())
        self.assertFalse((clone / "Sources" / "Other.swift").exists())


class CallTest(unittest.TestCase):
    def test_a_run_out_of_time_gets_sigint_first(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        marker = Path(tmp.name) / "cleaned"
        code = ("import signal, sys, time, pathlib\n"
                "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
                "try:\n    time.sleep(60)\n"
                "except KeyboardInterrupt:\n    pathlib.Path(sys.argv[1]).write_text('x')\n")
        got = qagate.call([sys.executable, "-c", code, str(marker)], dict(os.environ), 3)
        self.assertIsNone(got[0])
        self.assertTrue(marker.is_file())


class NestedTest(NestCase):
    """Criterion 3: the Lead runs QA on the Drafter's worktree and the failures go to the same Drafter."""

    def setUp(self):
        super().setUp()
        tickets = self.repo / "docs" / "queue" / "tickets"
        tickets.mkdir(parents=True)
        (tickets / "77.md").write_text(TICKET)
        for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c",
                                     "commit.gpgsign=false", "commit", "-qm", "ticket"]):
            git(self.repo, *args)
        (self.data / "routines").mkdir()
        (self.data / "routines" / "withqa.toml").write_text('check = ["true"]\nreview_gate = "foundry qa"\n')
        self.settings(enabled="on")
        self.brief("j1")

    def drafted(self):
        made = json.loads(self.ok(*self.job("draft", "j1", "--area", "src", "--from", "main", "--check", "true",
                                            "--routine", "withqa")))
        self.opened(made)
        self.ok(*self.place())
        self.ok(*self.job("confirm"))
        (self.area / "a.py").write_text("A = 2\n")

    def qa(self, fake):
        with unittest.mock.patch.object(qagate, "call", fake):
            return self.ok(*self.job("qa"))

    def test_failures_go_to_the_same_drafter_and_accept_waits_for_a_pass(self):
        self.drafted()
        self.assertIn("run diff", self.refused(*self.job("qa")))
        self.passed()
        self.assertIn("QA has not passed", self.refused(*self.job("accept")))
        fake = FakeQa(FAIL)
        said = self.qa(fake)
        self.assertIn("QA failed. Send this to j1-d1", said)
        self.assertIn("Criterion c01 failed", said)
        self.assertIn("--findings qa-c01", said)
        argv = fake.calls[0][0]
        self.assertEqual(argv[argv.index("--project") + 1], str(self.repo))  # where the user's yes is
        sha = argv[argv.index("--commit") + 1]
        shown = subprocess.run(["git", "show", f"{sha}:src/a.py"], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(shown.stdout, "A = 2\n")
        self.assertNotIn("--asked", argv)
        self.assertIn("QA has not passed", self.refused(*self.job("accept")))
        self.assertIn("send it by message", self.ok(*self.job("round", "j1", "--findings", "qa-c01")))
        (self.area / "a.py").write_text("A = 3\n")
        self.passed()
        self.assertIn("Recorded: QA passed.", self.qa(FakeQa(PASS)))
        (self.area / "a.py").write_text("A = 4\n")  # a pass is for exactly the diff it saw
        self.passed()
        self.assertIn("QA has not passed", self.refused(*self.job("accept")))
        self.qa(FakeQa(PASS))
        self.assertIn("Accepted: j1-d1", self.ok(*self.job("accept")))

    def test_could_not_check_asks_the_conductor(self):
        self.drafted()
        self.passed()
        said = self.qa(FakeQa(ASK))
        self.assertIn("Stop: ask the Conductor", said)
        self.assertIn("QA builds this and runs it as you.", said)
        self.assertIn("QA has not passed", self.refused(*self.job("accept")))

    def test_a_later_try_cannot_leave_qa_out(self):
        self.drafted()
        self.ok(*self.job("drop"))
        self.draft()
        self.assertIn('"qa": {"routine": "withqa"', self.jobs_file().read_text())
        self.assertEqual(self.jobs_file().read_text().count('"routine": "withqa"'), 2)

    def test_a_job_without_qa_is_as_before(self):
        self.prepared()
        self.assertIn("no routine that lists QA", self.refused(*self.job("qa")))
        self.passed()
        self.assertIn("Accepted", self.ok(*self.job("accept")))


if __name__ == "__main__":
    unittest.main()
