import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import gates, mr  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

GREEN = json.dumps([{"name": "build", "state": "SUCCESS", "bucket": "pass"}])
RED = json.dumps([{"name": "build", "state": "FAILURE", "bucket": "fail"},
                  {"name": "lint", "state": "SUCCESS", "bucket": "pass"}])
PENDING = json.dumps([{"name": "build", "state": "IN_PROGRESS", "bucket": "pending"}])

from orchestra_core import provenance  # noqa: E402

provenance.refusal = lambda how: None  # a test is not the user's session; test_provenance covers the check



class FakeRun:
    """Stands in for gh and git: `checks` is what `gh pr checks` prints (None: it cannot run)."""

    def __init__(self, checks=None, branch="feat", rollup=None, files=None):
        self.checks, self.branch, self.rollup, self.calls = checks, branch, rollup, []
        self.files = None if files is None else json.dumps({"files": [{"path": f} for f in files]})

    def __call__(self, args, cwd, timeout):
        self.calls.append(list(args))
        if args[0] == "git":
            return f"{self.branch}\n"
        if args[:3] == ["gh", "pr", "checks"]:
            return self.checks
        if args[:3] == ["gh", "pr", "view"]:
            return self.files if args[-1] == "files" else self.rollup
        return None


class ClassifyTest(unittest.TestCase):
    def test_text_inside_a_heredoc_is_not_a_command(self):
        script = "python3 - <<'E'\nrun('gh pr merge 5')\nprint('git push origin main')\nE"
        self.assertIsNone(mr.classify(script))
        self.assertIsNone(mr.classify("cat > notes.md <<EOF\ngh pr merge 5\nEOF"))
        self.assertIsNotNone(mr.classify("python3 - <<'E'\nx\nE\ngh pr merge 5"))
        self.assertIsNotNone(mr.classify("gh pr merge 5 <<'E'\nx\nE"))

    def test_merge_commands_are_found(self):
        for command in ("gh pr merge 12 --squash", "glab mr merge 3", "gh api repos/o/r/pulls/12/merge -X PUT",
                        "git push origin main", "git push -u origin master", "git push origin HEAD:main",
                        "git push origin +feat:refs/heads/main", "cd x && gh pr merge --auto",
                        "GH_TOKEN=x gh pr merge https://github.com/o/r/pull/7"):
            self.assertIsNotNone(mr.classify(command), command)

    def test_other_commands_are_not(self):
        for command in ("git push origin feature", "git push -u origin feat/x", "gh pr view 12", "gh pr checks 12",
                        "git status", "git merge main", "ls", "echo gh pr merge", "gh api repos/o/r/pulls/12",
                        "glab mr view 3", ""):
            self.assertIsNone(mr.classify(command, current_branch=lambda: "feat"), command)

    def test_a_named_branch_url_or_repo_is_the_target(self):
        info = mr.classify("gh pr merge repo/chore/atlas-ticket-65 --merge")
        self.assertEqual((info["ref"], info["number"]), ("repo/chore/atlas-ticket-65", None))
        self.assertIn("repo/chore/atlas-ticket-65", info["target"])
        self.assertEqual(mr.gh_target(info), ["repo/chore/atlas-ticket-65"])
        info = mr.classify("gh pr merge --repo o/r --squash 12")
        self.assertEqual((info["ref"], info["repo"], mr.gh_target(info)), ("12", "o/r", ["12", "-R", "o/r"]))
        info = mr.classify("gh pr merge -R o/r --body 'x y' feat")
        self.assertEqual((info["ref"], info["repo"]), ("feat", "o/r"))
        info = mr.classify("gh pr merge https://github.com/o/r/pull/7 --merge")
        self.assertEqual((info["number"], info["ref"]), ("7", "https://github.com/o/r/pull/7"))
        self.assertIsNone(mr.classify("gh pr merge --merge")["ref"])

    def test_redirects_are_not_the_target(self):
        for command in ("gh pr merge --squash 2>&1 | head -2", "gh pr merge 2>/dev/null", "gh pr merge --merge >out.txt",
                        "gh pr merge --merge > out.txt 2>&1", "gh pr merge &>log"):
            info = mr.classify(command)
            self.assertIsNone(info["ref"], command)
            self.assertEqual(info["target"], "the current branch's pull request", command)
        self.assertEqual(mr.classify("gh pr merge 12 2>&1 | tail -3")["ref"], "12")
        self.assertEqual(mr.classify("gh pr merge feat > out.txt")["ref"], "feat")

    def test_the_pr_number_is_read(self):
        self.assertEqual(mr.classify("gh pr merge 12 --squash")["number"], "12")
        self.assertEqual(mr.classify("gh pr merge https://github.com/o/r/pull/7")["number"], "7")
        self.assertEqual(mr.classify("gh api repos/o/r/pulls/9/merge -X PUT")["number"], "9")
        self.assertIsNone(mr.classify("gh pr merge")["number"])

    def test_a_bare_push_asks_git_only_then(self):
        asked = []

        def branch(name):
            def inner():
                asked.append(name)
                return name
            return inner
        self.assertIsNotNone(mr.classify("git push", current_branch=branch("main")))
        self.assertIsNone(mr.classify("git push", current_branch=branch("feat")))
        self.assertIsNotNone(mr.classify("git push origin HEAD", current_branch=branch("master")))
        asked.clear()
        self.assertIsNone(mr.classify("git push origin feature", current_branch=branch("main")))
        self.assertIsNone(mr.classify("git status", current_branch=branch("main")))
        self.assertEqual(asked, [])

    def test_default_branches_are_a_setting(self):
        self.assertIsNone(mr.classify("git push origin main", ["release"]))
        self.assertIsNotNone(mr.classify("git push origin release", ["release"]))


class DecideTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.project = root / "project"
        self.project.mkdir()
        self.foundry = root / "foundry"
        (self.foundry / "runs").mkdir(parents=True)
        self.info = mr.classify("gh pr merge 12")

    def settings(self, **over):
        return {**cfg.load_defaults(), **over}

    def decide(self, run, who="session_after_checks", sources=None, **over):
        return mr.decide(self.info, self.settings(**{"gates.mr.who": who}, **over), self.project, sources, run,
                         [self.foundry])

    def review(self, findings, head="feat", name="20261219-0001", repo=None, phase="done", triage=None):
        run = self.foundry / "runs" / name
        run.mkdir(parents=True)
        (run / "state.json").write_text(json.dumps({"phase": phase, "repo_root": str(repo or self.project),
                                                    "started_at": 1}))
        (run / "change.json").write_text(json.dumps({"head": head}))
        (run / "findings.json").write_text(json.dumps({"findings": findings}))
        if triage:
            (run / "triage.json").write_text(json.dumps({"findings": triage}))

    def test_user_and_conductor_always_ask_and_run_nothing(self):
        run = FakeRun(GREEN)
        for who, word in (("user", "only the user"), ("conductor", "conductor")):
            verdict = self.decide(run, who)
            self.assertEqual(verdict["action"], "ask")
            self.assertIn(word, verdict["reason"])
            self.assertIn("PR #12", verdict["reason"])
        self.assertEqual(run.calls, [])

    def test_session_after_checks_allows_when_ci_is_green(self):
        run = FakeRun(GREEN)
        self.review([{"id": "f1", "level": "medium"}])
        verdict = self.decide(run)
        self.assertEqual(verdict["action"], "allow", verdict["reason"])
        self.assertIn(["gh", "pr", "checks", "12", "--json", "name,state,bucket"], run.calls)

    def test_red_pending_and_unknown_ci_ask_and_say_so(self):
        for checks, word in ((RED, "not green (1 failing: build)"), (PENDING, "still running"), (None, "unknown"),
                             ("not json", "unknown"), ("[]", "unknown")):
            verdict = self.decide(FakeRun(checks))
            self.assertEqual(verdict["action"], "ask", checks)
            self.assertIn(word, verdict["reason"])
        self.assertIn("counts as not green", self.decide(FakeRun(None))["reason"])

    def test_the_status_rollup_is_the_fallback(self):
        rollup = json.dumps({"statusCheckRollup": [{"name": "build", "conclusion": "SUCCESS", "status": "COMPLETED"}]})
        self.assertEqual(self.decide(FakeRun(None, rollup=rollup))["action"], "allow")
        failing = json.dumps({"statusCheckRollup": [{"name": "build", "conclusion": "FAILURE"}]})
        self.assertEqual(self.decide(FakeRun(None, rollup=failing))["action"], "ask")

    def test_no_checks_configured_passes_but_gh_not_answering_does_not(self):
        none = json.dumps({"statusCheckRollup": []})
        verdict = self.decide(FakeRun(None, rollup=none))
        self.assertEqual(verdict["action"], "allow", verdict["reason"])
        self.assertIn("no CI is configured", verdict["reason"])
        for rollup in (None, "", "gh: command not found", json.dumps({"other": []})):
            unknown = self.decide(FakeRun(None, rollup=rollup))
            self.assertEqual(unknown["action"], "ask", rollup)
            self.assertIn("CI state unknown", unknown["reason"])
        # red and pending still block when other checks exist
        self.assertEqual(self.decide(FakeRun(RED, rollup=none))["action"], "ask")
        self.assertEqual(self.decide(FakeRun(PENDING, rollup=none))["action"], "ask")

    def test_empty_checks_with_workflows_are_pending_then_ask(self):
        flows = Path(self.project) / ".github" / "workflows"
        flows.mkdir(parents=True)
        (flows / "ci.yml").write_text("on: push\n")
        none = json.dumps({"statusCheckRollup": []})
        slept = []
        run = FakeRun(None, rollup=none)
        mr.CI_WAIT_S, mr.CI_POLL_S = 0.05, 0.01
        self.addCleanup(lambda: setattr(mr, "CI_WAIT_S", 60) or setattr(mr, "CI_POLL_S", 5))
        verdict = mr.decide(self.info, self.settings(**{"gates.mr.who": "session_after_checks"}), self.project, None,
                            run, [self.foundry], sleep=slept.append)
        self.assertEqual(verdict["action"], "ask")
        self.assertIn("workflows but no checks", verdict["reason"])
        self.assertTrue(slept)

    def test_checks_that_appear_during_the_wait_are_used(self):
        flows = Path(self.project) / ".github" / "workflows"
        flows.mkdir(parents=True)
        (flows / "ci.yml").write_text("on: push\n")
        none = json.dumps({"statusCheckRollup": []})
        ok = json.dumps({"statusCheckRollup": [{"name": "build", "conclusion": "SUCCESS"}]})
        run = FakeRun(None, rollup=none)
        def sleep(_):
            run.rollup = ok
        verdict = mr.decide(self.info, self.settings(**{"gates.mr.who": "session_after_checks"}), self.project, None,
                            run, [self.foundry], sleep=sleep)
        self.assertEqual(verdict["action"], "allow", verdict["reason"])

    INK = ("on:\n  pull_request:\n    paths:\n      - 'Ink/mod/**'\n      - 'Ink/package.json'\n"
           "      - 'Plugins/*/vendor/ink-mod/**'\npermissions:\n  contents: read\n")
    STORE = "name: store\non:\n  pull_request:\n    paths: ['Store/counsel-review/**']\n"

    def path_filtered(self, files, workflows=None):
        flows = Path(self.project) / ".github" / "workflows"
        flows.mkdir(parents=True)
        for name, text in (workflows or {"ink.yml": self.INK, "store.yml": self.STORE}).items():
            (flows / name).write_text(text)
        mr.CI_WAIT_S, mr.CI_POLL_S = 0.05, 0.01
        self.addCleanup(lambda: setattr(mr, "CI_WAIT_S", 60) or setattr(mr, "CI_POLL_S", 5))
        slept = []
        none = json.dumps({"statusCheckRollup": []})
        verdict = mr.decide(self.info, self.settings(**{"gates.mr.who": "session_after_checks"}), self.project, None,
                            FakeRun(None, rollup=none, files=files), [self.foundry], sleep=slept.append)
        return verdict, slept

    def test_workflows_that_do_not_cover_the_changed_files_pass_at_once(self):
        verdict, slept = self.path_filtered(["Plugins/orchestra/scripts/hook.py", "docs/x.md"])
        self.assertEqual(verdict["action"], "allow", verdict["reason"])
        self.assertIn("no CI for these paths", verdict["reason"])
        self.assertFalse(slept)

    def test_a_workflow_that_covers_a_changed_file_waits_then_asks(self):
        for files in (["Ink/mod/a.js", "docs/x.md"], ["Plugins/foundry/vendor/ink-mod/x.js"],
                      ["Store/counsel-review/a/b.json"]):
            Path(self.project).joinpath(".github").exists() and __import__("shutil").rmtree(Path(self.project) / ".github")
            verdict, slept = self.path_filtered(files)
            self.assertEqual(verdict["action"], "ask", files)
            self.assertTrue(slept, files)

    def test_paths_ignore_negation_and_unfiltered_workflows(self):
        ignore = {"w.yml": "on:\n  push:\n    paths-ignore:\n      - 'docs/**'\n"}
        verdict, slept = self.path_filtered(["docs/a.md", "docs/b/c.md"], ignore)
        self.assertEqual(verdict["action"], "allow", verdict["reason"])
        shutil_rm = __import__("shutil").rmtree
        shutil_rm(Path(self.project) / ".github")
        verdict, slept = self.path_filtered(["docs/a.md", "src/x.py"], ignore)
        self.assertEqual(verdict["action"], "ask")
        shutil_rm(Path(self.project) / ".github")
        verdict, slept = self.path_filtered(["README.md"], {"w.yml": "on: [push, pull_request]\n"})
        self.assertEqual(verdict["action"], "ask")
        shutil_rm(Path(self.project) / ".github")
        verdict, slept = self.path_filtered(["README.md"], {"w.yml": "on:\n  schedule:\n    - cron: '0 0 * * *'\n"})
        self.assertEqual(verdict["action"], "allow", verdict["reason"])

    def test_unreadable_filters_or_unknown_files_still_wait(self):
        verdict, slept = self.path_filtered(["README.md"], {"w.yml": "name: x\njobs: {}\n"})  # no `on:` found
        self.assertEqual(verdict["action"], "ask")
        self.assertTrue(slept)
        shutil_rm = __import__("shutil").rmtree
        shutil_rm(Path(self.project) / ".github")
        verdict, slept = self.path_filtered(None)  # gh could not list the files
        self.assertEqual(verdict["action"], "ask")
        self.assertTrue(slept)

    def test_no_workflows_passes_at_once_without_waiting(self):
        slept = []
        none = json.dumps({"statusCheckRollup": []})
        verdict = mr.decide(self.info, self.settings(**{"gates.mr.who": "session_after_checks"}), self.project, None,
                            FakeRun(None, rollup=none), [self.foundry], sleep=slept.append)
        self.assertEqual(verdict["action"], "allow", verdict["reason"])
        self.assertFalse(slept)

    def test_ci_off_skips_the_check(self):
        run = FakeRun(None)
        self.assertEqual(self.decide(run, **{"gates.mr.require_ci_green": False})["action"], "allow")
        self.assertFalse([c for c in run.calls if c[0] == "gh"])

    def test_a_push_to_main_has_no_pr_so_ci_is_unknown(self):
        self.info = mr.classify("git push origin main")
        verdict = self.decide(FakeRun(GREEN))
        self.assertEqual(verdict["action"], "ask")
        self.assertIn("CI state unknown", verdict["reason"])

    def test_open_critical_findings_block(self):
        self.review([{"id": "f1", "level": "critical"}, {"id": "f2", "level": "critical"}, {"id": "f3", "level": "low"}],
                    triage={"f2": {"verdict": "invalid"}})
        verdict = self.decide(FakeRun(GREEN))
        self.assertEqual(verdict["action"], "ask")
        self.assertIn("1 open Critical Foundry finding(s) in review 20261219-0001", verdict["reason"])
        self.assertEqual(self.decide(FakeRun(GREEN), **{"gates.mr.block_on_critical": False})["action"], "allow")

    def test_a_review_of_another_branch_repo_or_unfinished_is_not_found(self):
        self.review([{"id": "f1", "level": "critical"}], head="other", name="a")
        self.review([{"id": "f1", "level": "critical"}], repo=self.foundry, name="b")
        self.review([{"id": "f1", "level": "critical"}], phase="hunting", name="c")
        self.assertEqual(mr.open_critical(self.project, "feat", [self.foundry]), (None, ""))

    def test_findings_that_cannot_be_read_are_said_and_ask(self):
        self.review([], name="r1")
        next(self.foundry.rglob("findings.json")).write_text("{broken")
        verdict = self.decide(FakeRun(GREEN))
        self.assertEqual(verdict["action"], "ask")
        self.assertIn("findings file of Foundry review r1 cannot be read", verdict["reason"])

    def test_no_review_is_unmet_only_when_required(self):
        verdict = self.decide(FakeRun(GREEN))
        self.assertEqual(verdict["action"], "allow")
        self.assertIsNone(mr.open_critical(self.project, "feat", [self.foundry])[0])
        verdict = self.decide(FakeRun(GREEN), **{"gates.mr.require_review": True})
        self.assertEqual(verdict["action"], "ask")
        self.assertIn("no Foundry review found", verdict["reason"])
        verdict = self.decide(FakeRun(GREEN), **{"gates.mr.require_review": True, "gates.mr.block_on_critical": False})
        self.assertEqual(verdict["action"], "allow")

    def test_device_checks_always_ask_even_with_everything_green(self):
        self.review([])
        for who in ("user", "conductor", "session_after_checks"):
            verdict = self.decide(FakeRun(GREEN), who, **{"gates.mr.device_checks_required": ["tried on iPhone", "dark mode"]})
            self.assertEqual(verdict["action"], "ask", who)
            self.assertIn("device checks you must have done: tried on iPhone, dark mode", verdict["reason"])

    def test_the_alias_maps_merge_without_asking_until_who_is_set(self):
        run = FakeRun(GREEN)
        on = {"conduct.merge_without_asking": True}
        self.assertEqual(mr.effective_who(self.settings(**on), {"gates.mr.who": "default"}), "session_after_checks")
        self.assertEqual(mr.effective_who(self.settings(**on)), "session_after_checks")
        self.assertEqual(mr.effective_who(self.settings(**on), {"gates.mr.who": "user (x)"}), "user")
        # in the values in force, a project's alias is one the user said yes to
        self.assertEqual(mr.effective_who(self.settings(**on), {"conduct.merge_without_asking": "project (x)"}),
                         "session_after_checks")
        self.assertEqual(mr.effective_who(self.settings()), "user")
        verdict = self.decide(run, "user", {"gates.mr.who": "default"}, **on)
        self.assertEqual(verdict["action"], "allow")
        self.assertEqual(self.decide(run, "user", {"gates.mr.who": "user (x)"}, **on)["action"], "ask")

    def test_nothing_raises(self):
        def boom(args, cwd, timeout):
            raise RuntimeError("no")
        self.assertEqual(self.decide(boom)["action"], "ask")


class MrGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.data, self.project = root / "data", root / "project"
        self.data.mkdir()
        self.project.mkdir()
        patch = mock.patch.dict(os.environ, {"ORCHESTRA_MACHINE_DIR": str(root / "machine")})
        patch.start()
        self.addCleanup(patch.stop)

    def ctx(self, run=None, **settings):
        return SimpleNamespace(settings={**cfg.load_defaults(), **settings}, data_dir=self.data, project=self.project,
                               session="s1", nested=False, run=run or FakeRun(GREEN), foundry_dirs=[])

    def bash(self, command):
        return {"tool": "Bash", "input": {"command": command}}

    def test_a_merge_asks_and_names_the_pr_and_how_to_ask(self):
        ctx = self.ctx()
        decision = gates.check(self.bash("gh pr merge 12 --squash"), ctx)
        self.assertEqual((decision.action, decision.gate), ("ask", "mr"))
        message = gates.deny_reason(decision, ctx)
        self.assertIn("PR #12", message)
        self.assertIn(f"gate call {decision.id}", message)
        self.assertIn("approve " + decision.id, message)

    def test_gh_runs_where_the_command_runs_not_where_the_session_started(self):
        """Live case: the session started in a folder that is not the repository (CLAUDE_PROJECT_DIR), and the shell
        had moved into the repository; gh must run there or every merge reads as 'CI state unknown'."""
        repo = Path(self.tmp.name).resolve() / "repo"
        repo.mkdir()
        cwds = []
        green = FakeRun(GREEN)

        def run(args, cwd, timeout):
            cwds.append(Path(str(cwd)))
            return green(args, cwd, timeout)

        ctx = self.ctx(run, **{"gates.mr.who": "session_after_checks"})
        ctx.payload = {"cwd": str(repo)}
        decision = gates.check(self.bash("gh pr merge 169 --merge 2>&1 | tail -3"), ctx)
        self.assertEqual(decision.action, "allow", decision.reason)
        self.assertTrue(cwds and all(c == repo for c in cwds), cwds)
        cwds.clear()
        ctx.payload = {"cwd": str(self.project)}
        gates.check(self.bash(f"cd {repo} && gh pr merge 169"), ctx)
        self.assertTrue(cwds and all(c == repo for c in cwds), cwds)

    def test_no_foundry_review_does_not_block_and_says_why(self):
        ctx = self.ctx(**{"gates.mr.who": "session_after_checks"})
        decision = gates.evaluate("mr", self.bash("gh pr merge 12"), ctx)
        self.assertEqual(decision.action, "allow", decision.reason)
        self.assertIn("no Critical finding is open", decision.reason)

    def test_gh_looks_at_the_named_pull_request_not_the_current_branch(self):
        calls = []
        green = FakeRun(GREEN)

        def run(args, cwd, timeout):
            calls.append(list(args))
            return green(args, cwd, timeout)

        ctx = self.ctx(run, **{"gates.mr.who": "session_after_checks"})
        ctx.payload = {"cwd": str(self.project)}
        decision = gates.evaluate("mr", self.bash("gh pr merge repo/chore/atlas-ticket-65 --merge"), ctx)
        self.assertEqual(decision.action, "allow", decision.reason)
        self.assertIn(["gh", "pr", "checks", "repo/chore/atlas-ticket-65", "--json", "name,state,bucket"], calls)

    def test_an_approval_follows_the_action_not_the_command_text(self):
        ctx = self.ctx()
        ctx.payload = {"cwd": str(self.project)}
        first = gates.check(self.bash("gh pr merge 169 --merge 2>&1 | tail -3; gh pr view 169 --json state | cat"), ctx)
        again = gates.evaluate("mr", self.bash("gh pr merge 169"), ctx)
        other = gates.evaluate("mr", self.bash("gh pr merge 170"), ctx)
        self.assertEqual(first.id, again.id)
        self.assertNotEqual(first.id, other.id)
        gates.approve(self.data, first.id)  # recorded from any session: a once approval is not tied to one
        self.assertEqual(gates.check(self.bash("gh pr merge 169 --squash"), ctx).action, "allow")
        self.assertEqual(gates.check(self.bash("gh pr merge 169"), ctx).action, "ask")  # used up
        named = gates.check(self.bash("gh pr merge feat-x --merge"), ctx)
        same = gates.evaluate("mr", self.bash("cd /tmp && gh pr merge feat-x"), ctx)
        self.assertEqual(named.id, same.id)

    def test_a_yes_lets_that_merge_through_once(self):
        ctx = self.ctx()
        event = self.bash("gh pr merge 12")
        decision = gates.check(event, ctx)
        gates.approve(self.data, decision.id)
        self.assertEqual(gates.check(event, ctx).action, "allow")
        self.assertEqual(gates.check(event, ctx).action, "ask")

    def test_session_after_checks_allows_and_the_modes_apply(self):
        ctx = self.ctx(**{"gates.mr.who": "session_after_checks"})
        self.assertEqual(gates.evaluate("mr", self.bash("gh pr merge 12"), ctx).action, "allow")
        for mode, action in (("off", "allow"), ("warn", "warn"), ("ask", "ask"), ("enforce", "deny")):
            ctx = self.ctx(**{"gates.mr.mode": mode})
            self.assertEqual(gates.evaluate("mr", self.bash("gh pr merge 12"), ctx).action, action, mode)

    def test_other_commands_and_tools_cost_nothing(self):
        run = FakeRun(GREEN)
        ctx = self.ctx(run=run)
        for command in ("git push origin feature", "gh pr view 12", "ls -la", "git status"):
            self.assertEqual(gates.evaluate("mr", self.bash(command), ctx).action, "allow", command)
        self.assertEqual(gates.evaluate("mr", {"tool": "Edit", "input": {"file_path": "gh pr merge"}}, ctx).action, "allow")
        self.assertEqual(run.calls, [])

    def test_the_relay_and_question_tools_are_never_stopped(self):
        ctx = self.ctx(**{"gates.mr.mode": "enforce"})
        for tool in gates.NEVER_BLOCK:
            self.assertEqual(gates.check({"tool": tool, "input": {"command": "gh pr merge 1"}}, ctx).action, "allow")


if __name__ == "__main__":
    unittest.main()
