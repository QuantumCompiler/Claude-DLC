"""The build playbook: a change in place in a git repository (/orchestra:build)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import playbook as pb  # noqa: E402

RULES = """# Issue 42: add a clamp option

## Job
Add `clamp` to `Sampler`. Document it in README.md.

## Files
- `Sources/Sampler.swift`: the type to change
- `Sources/New.swift` (to create)
- docs/
- README.md

## Rules
- No new dependencies.

## Review
- The option is tested.

## Check
```
swift build && swift test
```
"""

SETTINGS = {"playbook.max_fix_rounds": 2, "playbook.max_reviews": 1, "playbook.check_timeout_s": 60,
            "playbook.check_wait_s": 30}


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def make_repo(base: Path) -> Path:
    repo = base / "repo"
    (repo / "Sources").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "Sources" / "Sampler.swift").write_text("struct Sampler {}\n")
    (repo / "Sources" / "Other.swift").write_text("struct Other {}\n")
    (repo / "docs" / "guide.md").write_text("# Guide\n")
    (repo / "README.md").write_text("# Readme\n")
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=t@example.invalid", "-c", "user.name=t", "add", ".")
    git(repo, "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "init")
    return repo


class BuildRulesTest(unittest.TestCase):
    def test_parse(self):
        r = pb.parse_rules(RULES, "build")
        self.assertEqual(r["file_entries"], ["Sources/Sampler.swift", "Sources/New.swift", "docs/", "README.md"])
        self.assertEqual(r["draft"], "- No new dependencies.")
        self.assertEqual(r["check_commands"], ["swift build && swift test"])

    def test_files_required_for_build_only(self):
        no_files = RULES.replace("## Files", "## Open questions")
        with self.assertRaises(pb.PlaybookError):
            pb.parse_rules(no_files, "build")
        with self.assertRaises(pb.PlaybookError):  # a port does not know '## Files'
            pb.parse_rules(RULES, "port")

    def test_args(self):
        self.assertEqual(pb.parse_build_args(["--rules", "r.md", "--max-rounds=3"])["max_rounds"], 3)
        for bad in ([], ["r.md"], ["--rules", "r.md", "--max-rounds", "9"], ["--rules", "r.md", "--check-timeout", "x"]):
            with self.assertRaises(pb.PlaybookError, msg=bad):
                pb.parse_build_args(bad)


class BuildRunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.data.mkdir()
        (self.repo / "README.md").write_text("# Readme\nlocal edit before the run\n")  # dirty before the run
        (self.base / "rules.md").write_text(RULES)

    def start(self, *extra):
        return pb.start_build(self.data, "s1", self.repo / "Sources", ["--rules", str(self.base / "rules.md"), *extra], SETTINGS)

    def test_start(self):
        st = self.start("--max-rounds", "3")
        self.assertEqual(st["kind"], "build")
        self.assertEqual(Path(st["project"]), self.repo.resolve())  # found from a subfolder
        self.assertEqual(st["area"], ["Sources/Sampler.swift", "docs/guide.md", "README.md"])
        self.assertEqual(st["area_new"], ["Sources/New.swift"])
        self.assertEqual(st["max_rounds"], 3)
        self.assertEqual(list(st["dirty_at_start"]), ["README.md"])
        self.assertEqual(st["next"], {"agent": pb.INVENTORY, "mode": "inventory"})
        self.assertFalse(pb.passed(st))  # not finished
        self.assertIn("RESULT: fail", pb.report(st, self.data, None))
        self.assertEqual(pb.load(self.data, "s1")["run_id"], st["run_id"])

    def test_rules_file_in_the_repository_is_not_a_change(self):
        (self.repo / "rules.md").write_text(RULES)
        st = pb.start_build(self.data, "s1", self.repo, ["--rules", "rules.md"], SETTINGS)
        self.assertEqual(list(st["dirty_at_start"]), ["README.md"])
        (self.repo / "rules.md").write_text(RULES + "\n")
        self.assertEqual(pb.changed_files(st), [])

    def test_not_a_repository(self):
        plain = self.base / "plain"
        plain.mkdir()
        with self.assertRaises(pb.PlaybookError):
            pb.start_build(self.data, "s1", plain, ["--rules", str(self.base / "rules.md")], SETTINGS)

    def test_flow_uses_build_agents_and_git_changes(self):
        st = self.start()
        self.assertIn("Sources/Sampler.swift", pb.inventory_prompt(st))
        pb.after_inventory(st, "SUMMARY: x\nITEMS:\n- type Sampler (lines 1-1): empty", self.data)
        self.assertEqual(st["next"], {"agent": pb.BUILD_DRAFT, "mode": "draft"})
        brief = Path(st["brief_path"]).read_text()
        for part in ("No new dependencies.", "swift build && swift test", "`Sources/New.swift` (does not exist yet)"):
            self.assertIn(part, brief)
        # the drafter changes two files; README.md was dirty already and is left alone
        (self.repo / "Sources" / "Sampler.swift").write_text("struct Sampler { var clamp = false }\n")
        (self.repo / "Sources" / "New.swift").write_text("// new\n")
        pb.after_draft(st, "draft")
        self.assertEqual(pb.changed_files(st), ["Sources/New.swift", "Sources/Sampler.swift"])
        pb.after_check(st, False, 1, "Sampler.swift:1: error: boom", "/logs/check-1-1.log")
        self.assertEqual(st["next"], {"agent": pb.BUILD_DRAFT, "mode": "fix"})
        pb.begin_round(st, "fix")
        prompt = pb.draft_prompt(st, "fix")
        for part in ("error: boom", "/logs/check-1-1.log", "- `Sources/Sampler.swift`", "round 1 of 2"):
            self.assertIn(part, prompt)
        pb.after_draft(st, "fix")
        pb.after_check(st, True, 0, "ok", "")
        self.assertEqual(st["next"], {"agent": pb.BUILD_REVIEW, "mode": "review"})
        review = pb.review_prompt(st, self.data)
        self.assertIn("+struct Sampler { var clamp = false }", review)
        self.assertIn("+// new", review)
        self.assertNotIn("local edit before the run", review)
        pb.after_review(st, "pass", "none")
        self.assertTrue(st["done"])
        self.assertTrue(pb.passed(st))
        text = pb.report(st, self.data, {"before": "9", "inventory": "0.01", "draft": "0.20", "check": "0",
                                          "review": "0.30", "fix": "0.10", "brief": "0"})
        self.assertIn("RESULT: pass", text)
        self.assertIn("Files changed (2):\n- Sources/New.swift\n- Sources/Sampler.swift", text)
        self.assertIn("Cost of this run: $0.6100", text)

    def test_step_up_and_bounded_failure(self):
        st = self.start("--max-rounds", "2")
        pb.after_inventory(st, "inv", self.data)
        pb.after_draft(st, "draft")
        pb.after_check(st, False, 1, "F", "l")
        pb.begin_round(st, "fix")
        pb.after_draft(st, "fix")
        pb.after_check(st, False, 1, "F", "l")
        self.assertEqual(st["next"], {"agent": pb.BUILD_DRAFT_STRONG, "mode": "step_up"})
        pb.begin_round(st, "step_up")
        pb.after_draft(st, "step_up")
        pb.after_check(st, False, 1, "F again", "l")
        self.assertTrue(st["done"])
        self.assertFalse(pb.passed(st))
        text = pb.report(st, self.data, None, "no transcript")
        self.assertIn("RESULT: fail", text)
        self.assertIn("FAILED, exit code 1", text)
        self.assertIn("unavailable (no transcript)", text)

    def test_open_review_issues_fail(self):
        st = self.start("--max-rounds", "1")
        pb.after_inventory(st, "inv", self.data)
        pb.after_draft(st, "draft")
        pb.after_check(st, False, 1, "F", "l")
        pb.begin_round(st, "fix")
        pb.after_draft(st, "fix")
        pb.after_check(st, True, 0, "ok", "")
        pb.after_review(st, "fix", "1. a.swift:1: missing test")
        self.assertTrue(st["done"])
        self.assertFalse(pb.passed(st))
        self.assertIn("still open", pb.report(st, self.data, None))


class CheckRunnerTest(unittest.TestCase):
    """playbook_check.py runs the check in a detached runner and resumes across calls."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.data = self.base / "data"
        self.data.mkdir()

    def state(self, commands, wait):
        st = {"session": "s1", "run_id": "r1", "kind": "build", "project": str(self.base), "rules": {"title": "t",
              "check_commands": commands}, "checks": [], "rounds": 0, "max_rounds": 2, "max_reviews": 1, "fails_in_row": 0,
              "stepped_up": False, "reviews": 0, "changed_since_review": True, "review_history": [], "rounds_log": [],
              "check_timeout_s": 20, "check_wait_s": wait, "next": {"check": True}, "done": False}
        pb.state_file(self.data, "s1").parent.mkdir(parents=True, exist_ok=True)
        pb.state_file(self.data, "s1").write_text(json.dumps(st))

    def run_check(self):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "playbook_check.py"), str(self.data), "s1"],
                              capture_output=True, text=True, timeout=60)

    def test_failure_is_recorded_with_its_log(self):
        self.state(["echo compiling", "echo 'A.swift:3:1: error: nope' >&2; exit 2", "echo never"], wait=20)
        r = self.run_check()
        self.assertEqual(r.returncode, 2)
        self.assertIn("FAILED, exit code 2", r.stdout)
        self.assertIn("A.swift:3:1: error: nope", r.stdout)
        self.assertNotIn("$ echo never", r.stdout)
        st = pb.load(self.data, "s1")
        self.assertEqual((st["checks"][0]["ok"], st["checks"][0]["exit"]), (False, 2))
        self.assertTrue(st["checks"][0]["log"].endswith("check-1-2.log"))
        self.assertEqual(st["next"]["mode"], "fix")

    def test_long_check_resumes(self):
        self.state(["sleep 2; echo done"], wait=0.3)
        first = self.run_check()
        self.assertEqual(first.returncode, 0)
        self.assertIn("still running", first.stdout)
        self.assertEqual(pb.load(self.data, "s1")["checks"], [])
        for _ in range(40):
            r = self.run_check()
            if "still running" not in r.stdout:
                break
        self.assertIn("check 1: passed", r.stdout)
        st = pb.load(self.data, "s1")
        self.assertEqual(len(st["checks"]), 1)
        self.assertEqual(st["next"]["agent"], pb.BUILD_REVIEW)
        self.assertEqual(len(list((self.data / "playbook").rglob("runner.json"))), 1)  # one runner, not two


class AgentFilesTest(unittest.TestCase):
    def front_and_body(self, name):
        text = (ROOT / "agents" / f"{name}.md").read_text()
        front, body = text.split("\n---\n", 1)
        return front, body

    def test_build_agents(self):
        draft, body = self.front_and_body("orchestra-build")
        strong, strong_body = self.front_and_body("orchestra-build-strong")
        self.assertEqual(body, strong_body)
        self.assertIn("model: claude-sonnet-5-5", draft)
        self.assertIn("model: inherit", strong)
        self.assertIn("Grep, Glob", draft)
        self.assertNotIn("Bash", draft)
        self.assertIn("model: inherit", self.front_and_body("orchestra-build-review")[0])
        self.assertIn("model: claude-haiku-5-5", self.front_and_body("orchestra-inventory")[0])

    def test_build_skill_is_model_invocable(self):
        skill = (ROOT / "skills" / "build" / "SKILL.md").read_text()
        front = skill.split("\n---\n", 1)[0]
        self.assertNotIn("disable-model-invocation", front)
        self.assertIn("build-start", skill)


if __name__ == "__main__":
    unittest.main()
