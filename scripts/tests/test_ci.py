"""Tests of scripts/ci.py. Throwaway repositories only: no network, no npm, no real resource gate."""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ci", ROOT / "scripts" / "ci.py")
ci = importlib.util.module_from_spec(_spec)
sys.modules["ci"] = ci
_spec.loader.exec_module(ci)

# ------------------------------------------------------------------------- the pinned list, from the workflows

_PLUGIN_PATHS = ["Plugins/**", ".github/workflows/plugin-tests.yml"]
_UNIT = "python3 -m unittest discover -s tests"

PINNED = [
    ("context budget",
     ["Plugins/**", "Skills/**", ".claude/orchestra/checks/check_context_budget.py",
      ".claude/orchestra/context-budget.json", ".github/workflows/context-budget.yml"],
     [(".", "python3 .claude/orchestra/checks/check_context_budget.py")]),
    ("counsel-review store", ["Store/counsel-review/**"],
     [(".", "python3 <scripts>/counsel.py store check pr/Store/counsel-review --main base/Store/counsel-review")]),
    ("ink",
     ["Ink/**", "Plugins/*/vendor/ink/**", "Plugins/*/app/vendor/ink/**", "Plugins/*/vendor/ink-mod/**",
      "Plugins/*/vendor/ink-server/**", ".github/workflows/ink.yml"],
     [("Ink", "npm ci --no-audit --no-fund"), ("Ink", "npm run build"),
      (".", "node Ink/scripts/sync.mjs --check"), (".", "node Ink/scripts/sync.mjs --mod --check"),
      (".", "node Ink/scripts/sync.mjs --server --check"),
      (".", "python3 -m unittest discover -s Ink/server/tests"),
      (".", "python3 -m unittest discover -s Ink/templates/mcp-server/tests")]),
    ("orchestra typecheck", ["Plugins/orchestra/**"],
     [("Plugins/orchestra/app", "npm ci --no-audit --no-fund"),
      ("Plugins/orchestra", "app/node_modules/.bin/tsc -p typecheck/tsconfig.json")]),
    ("plugin tests (orchestra)", _PLUGIN_PATHS, [("Plugins/orchestra", _UNIT)]),
    ("plugin tests (foundry)", _PLUGIN_PATHS, [("Plugins/foundry", _UNIT)]),
    ("plugin tests (charter)", _PLUGIN_PATHS,
     [("Plugins/charter", _UNIT), ("Plugins/charter", "python3 tests/run.py")]),
    ("plugin tests (atelier)", _PLUGIN_PATHS, [("Plugins/atelier", _UNIT)]),
    ("plugin tests (compass)", _PLUGIN_PATHS, [("Plugins/compass", _UNIT)]),
    ("local checks", ["scripts/**"], [(".", "python3 -m unittest discover -s scripts/tests")]),
]

WORKFLOWS = {
    "context-budget.yml": ["context budget"],
    "counsel-review-store.yml": ["counsel-review store"],
    "ink.yml": ["ink"],
    "orchestra-typecheck.yml": ["orchestra typecheck"],
    "plugin-tests.yml": [f"plugin tests ({p})" for p in ("orchestra", "foundry", "charter", "atelier", "compass")],
}
# the only `run: |` block: it is the "counsel-review store" check, which ci.py does in its own way
MULTI_LINE = {"counsel-review-store.yml": 1}


def workflow_gaps(folder: Path) -> list:
    """What the workflow files in `folder` ask for that ci.py's table does not have. No folder: nothing."""
    if not folder.is_dir():
        return []
    checks = {c.name: c for c in ci.CHECKS}
    gaps = []
    for file in sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]):
        if file.name not in WORKFLOWS:
            gaps.append(f"{file.name}: no check is mapped to this workflow")
            continue
        mapped = [checks[n] for n in WORKFLOWS[file.name] if n in checks]
        if len(mapped) != len(WORKFLOWS[file.name]):
            gaps.append(f"{file.name}: a mapped check is missing")
        text = file.read_text(encoding="utf-8")
        paths, commands, multi, inside = set(), [], 0, None
        matrix = re.search(r"^\s*plugin:\s*\[(.*)\]", text, re.M)
        plugins = [p.strip() for p in matrix.group(1).split(",")] if matrix else []
        for line in text.splitlines():
            if inside is not None:
                item = re.match(r"(\s*)-\s*['\"]?([^'\"#]+?)['\"]?\s*$", line)
                if item and len(item.group(1)) > inside:
                    paths.add(item.group(2))
                    continue
                inside = None
            key = re.match(r"(\s*)paths(-ignore)?:\s*(.*)$", line)
            if key:
                if key.group(2) or key.group(3):
                    gaps.append(f"{file.name}: a path rule this test cannot read: {line.strip()}")
                inside = len(key.group(1))
                continue
            run = re.match(r"\s*(?:-\s+)?run:\s*(.*?)\s*$", line)
            if run:
                if run.group(1).startswith(("|", ">")):
                    multi += 1
                else:
                    commands.append(run.group(1))
        have_paths = {g for c in mapped for g in c.paths}
        if paths != have_paths:
            gaps.append(f"{file.name}: paths differ: {sorted(paths ^ have_paths)}")
        have = {" ".join(s.argv) for c in mapped for s in c.steps}
        gaps += [f"{file.name}: command not run: {c}" for c in commands if c not in have]
        if multi != MULTI_LINE.get(file.name, 0):
            gaps.append(f"{file.name}: {multi} multi-line run blocks")
        for plugin in plugins:
            if f"plugin tests ({plugin})" not in checks:
                gaps.append(f"{file.name}: no check for plugin {plugin}")
    return gaps


def folders_of_tests(top: Path) -> list:
    """Every folder named `tests` under `top` that holds test_*.py files, relative to the repository."""
    found = []
    for path, folders, files in os.walk(top):
        folders[:] = [f for f in folders if f != "node_modules"]
        if Path(path).name == "tests" and any(f.startswith("test_") and f.endswith(".py") for f in files):
            found.append(Path(path).relative_to(ROOT).as_posix())
    return found


class TableTest(unittest.TestCase):
    def test_pinned_list(self):
        table = [(c.name, list(c.paths), [(s.cwd, " ".join(s.argv)) for s in c.steps]) for c in ci.CHECKS]
        self.assertEqual(table, PINNED)
        self.assertEqual([c.name for c in ci.CHECKS if not c.github], ["local checks"])
        self.assertEqual([(c.name, " ".join(s.argv[:2])) for c in ci.CHECKS for s in c.steps if s.node],
                         [("ink", "npm ci"), ("ink", "npm run"), ("orchestra typecheck", "npm ci")])
        self.assertEqual(ci.TIMEOUT, 900)

    def test_workflow_files_are_all_in_the_table(self):
        self.assertEqual(workflow_gaps(ROOT / ".github" / "workflows"), [])

    def test_an_unmapped_file_or_command_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "new.yml").write_text("on: push\n")
            (folder / "ink.yml").write_text("    paths:\n      - 'Other/**'\n    steps:\n      - run: make all\n")
            gaps = "\n".join(workflow_gaps(folder))
            self.assertIn("new.yml: no check is mapped", gaps)
            self.assertIn("command not run: make all", gaps)
            self.assertIn("paths differ", gaps)
            self.assertEqual(workflow_gaps(folder / "gone"), [])

    def test_every_plugin_with_tests_has_a_check(self):
        names = {c.name for c in ci.CHECKS}
        for folder in sorted((ROOT / "Plugins").glob("*/tests")):
            if list(folder.glob("test_*.py")):
                self.assertIn(f"plugin tests ({folder.parent.name})", names)

    def test_every_ink_tests_folder_is_run(self):
        ink = next(c for c in ci.CHECKS if c.name == "ink")
        run = {s.argv[-1] for s in ink.steps if "unittest" in s.argv}
        self.assertEqual([f for f in folders_of_tests(ROOT / "Ink") if f not in run], [])

    def test_star_and_double_star(self):
        def hit(glob, path):
            return bool(ci.glob_regex(glob).fullmatch(path))
        self.assertTrue(hit("Plugins/**", "Plugins/a/b/c.py"))
        self.assertFalse(hit("Plugins/**", "Plugins"))
        self.assertFalse(hit("Plugins/**", "x/Plugins/a"))
        self.assertTrue(hit("Plugins/*/vendor/ink/**", "Plugins/a/vendor/ink/x/y"))
        self.assertFalse(hit("Plugins/*/vendor/ink/**", "Plugins/a/b/vendor/ink/x"))
        self.assertFalse(hit(".github/workflows/ink.yml", ".github/workflows/inkXyml"))

    def test_selection_counts_both_paths_of_a_rename(self):
        self.assertEqual([c.name for c in ci.select(["scripts/a", "other/a"])], ["local checks"])
        self.assertEqual([c.name for c in ci.select(["other/a", "Skills/a"])], ["context budget"])
        self.assertEqual(ci.select(["README.md"]), [])

    def test_verdict(self):
        ok = {"name": "a", "status": "pass"}
        self.assertEqual(ci.verdict(["a"], [ok]), "pass")
        self.assertEqual(ci.verdict([], []), "pass")
        self.assertEqual(ci.verdict(["a", "b"], [ok]), "fail")  # a selected check with no result
        self.assertEqual(ci.verdict([], [ok]), "fail")
        self.assertEqual(ci.verdict(["a"], [ok, ok]), "fail")
        for status in ("fail", "timeout", "error", "skipped", "PASS", None):
            self.assertEqual(ci.verdict(["a"], [{"name": "a", "status": status}]), "fail")

    def test_passed_recomputes_the_verdict(self):
        good = {"state": "done", "result": "pass", "selected": ["a"], "checks": [{"name": "a", "status": "pass"}]}
        self.assertTrue(ci.passed(good))
        self.assertFalse(ci.passed({**good, "state": "running"}))
        self.assertFalse(ci.passed({**good, "result": "fail"}))
        self.assertFalse(ci.passed({**good, "checks": []}))
        self.assertFalse(ci.passed({"state": "done", "result": "pass"}))
        self.assertFalse(ci.passed(None))


# ---------------------------------------------------------------------------------------------- end to end

def script(name: str, code: str, *words: str, **step) -> "ci.Check":
    """A small fake check of `Plugins/**` that runs one piece of Python."""
    return ci.Check(name, ("Plugins/**",), (ci.Step(("python3", "-c", code, *words), **step),))


OK = script("ok", "pass")


class RunTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(os.path.realpath(temp.name))
        self.home, self.runs = self.temp / "home", self.temp / "runs"
        for folder in ("bin", "user", "runs"):
            (self.temp / folder).mkdir()
        self.answer = self.temp / "gh.json"
        gh = self.temp / "bin" / "gh"
        gh.write_text(f"#!/bin/sh\ncat '{self.answer}'\n")
        gh.chmod(0o755)
        env = {"PATH": f"{self.temp / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.temp / "user"),
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@localhost",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@localhost",
               "GH_TOKEN": "secret", "CLAUDE_CODE_X": "1", "ORCHESTRA": "on", "SSH_AUTH_SOCK": "/nowhere"}
        self.patch(mock.patch.dict(os.environ, env))
        self.patch(mock.patch.object(tempfile, "tempdir", str(self.runs)))
        self.gate = []
        self.gate_answer = {"lease": "L1", "off": False, "reason": ""}
        self.patch(mock.patch.object(ci, "slot_command", self.fake_slot))
        self.patch(mock.patch.object(ci, "CHECKS", (OK,)))

        self.origin, self.work = self.temp / "origin.git", self.temp / "work"
        self.git(self.temp, "init", "--quiet", "--bare", "-b", "main", str(self.origin))
        self.git(self.temp, "clone", "--quiet", str(self.origin), str(self.work))
        self.git(self.work, "symbolic-ref", "HEAD", "refs/heads/main")
        self.main = self.commit({"Plugins/a.txt": "one\n"})
        self.push("main")

    def patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_slot(self, repo, data, words):
        self.gate.append(words)
        return {"released": True} if words[0] == "release" else self.gate_answer

    def git(self, folder, *words):
        return subprocess.run(["git", "-C", str(folder), *words], check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git(self.work, "add", "-A")
        self.git(self.work, "commit", "--quiet", "-m", "c")
        return self.git(self.work, "rev-parse", "HEAD")

    def push(self, ref):
        self.git(self.work, "push", "--quiet", "origin", f"HEAD:{ref}")

    def branch(self, files, ref="refs/heads/topic"):
        self.git(self.work, "checkout", "--quiet", "-B", "topic", self.main)
        head = self.commit(files)
        self.push(ref)
        return head

    def advance_main(self, files):
        self.git(self.work, "checkout", "--quiet", "main")
        self.main = self.commit(files)
        self.push("main")
        return self.main

    def run_ci(self, target, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ci.main(["run", str(target), "--repo", str(self.work), "--home", str(self.home), *extra])
        self.assertEqual(list(self.runs.iterdir()), [], "the run folder was not removed")
        return code, out.getvalue(), err.getvalue()

    def result(self, head, main=None):
        return ci.load_result(self.home, head, main or self.main)

    def one(self, check, head=None):
        """Run one fake check over a change to Plugins/; its saved result."""
        head = head or self.branch({"Plugins/b.txt": "two\n"})
        with mock.patch.object(ci, "CHECKS", (check,)):
            code, out, err = self.run_ci(head)
        saved = self.result(head)
        self.assertIsNotNone(saved, out + err)
        self.assertEqual(code, 0 if ci.passed(saved) else 1, out + err)
        return saved

    def assert_status(self, saved, status):
        self.assertEqual(saved["checks"][0]["status"], status, saved["checks"][0]["detail"])
        self.assertEqual(ci.passed(saved), status == "pass")

    def test_pass_is_kept_for_that_commit_and_that_main(self):
        head = self.branch({"Plugins/b.txt": "two\n"})
        code, out, err = self.run_ci(head[:10])
        self.assertEqual(code, 0, out + err)
        self.assertIn("RESULT pass: 1/1 checks passed", out)
        saved = self.result(head)
        self.assertTrue(ci.passed(saved))
        self.assertEqual((saved["changed"], saved["selected"], saved["pr"]), (1, ["ok"], None))
        self.assertTrue(Path(saved["logs"]).is_dir())
        old = self.main
        self.assertIsNone(self.result(head, self.advance_main({"other.txt": "x\n"})))
        self.assertTrue(ci.passed(self.result(head, old)))

    def test_no_check_applies(self):
        head = self.branch({"README.md": "x\n"})
        code, out, _ = self.run_ci(head)
        self.assertEqual(code, 0)
        self.assertIn("0 checks apply", out)

    def test_a_rename_counts_both_paths(self):
        self.git(self.work, "checkout", "--quiet", "-B", "topic", self.main)
        (self.work / "docs").mkdir()
        self.git(self.work, "mv", "Plugins/a.txt", "docs/a.txt")
        self.git(self.work, "commit", "--quiet", "-m", "move")
        head = self.git(self.work, "rev-parse", "HEAD")
        self.push("topic")
        saved = self.one(OK, head)
        self.assertEqual((saved["changed"], saved["selected"]), (2, ["ok"]))

    def test_working_files_are_not_seen_or_touched(self):
        head = self.branch({"Plugins/b.txt": "two\n"})
        (self.work / "Plugins/a.txt").write_text("uncommitted\n")
        (self.work / "Plugins/untracked.txt").write_text("untracked\n")
        before = self.git(self.work, "status", "--porcelain")
        saved = self.one(script("clean", "import os; assert open('Plugins/a.txt').read() == 'one\\n'; "
                                         "assert not os.path.exists('Plugins/untracked.txt')"), head)
        self.assert_status(saved, "pass")
        self.assertEqual(self.git(self.work, "status", "--porcelain"), before)

    def test_a_file_added_to_main_later_is_seen(self):
        head = self.branch({"Plugins/b.txt": "two\n"})
        self.advance_main({"later.txt": "x\n"})
        code = "import os; assert os.path.exists('later.txt') and os.path.exists('Plugins/b.txt')"
        self.assert_status(self.one(script("later", code), head), "pass")

    def test_an_older_main(self):
        old = self.main
        head = self.branch({"Plugins/b.txt": "two\n"})
        aside = self.branch({"aside.txt": "x\n"}, "refs/heads/aside")
        self.advance_main({"later.txt": "x\n"})
        self.assertEqual(self.run_ci(head, "--main", old)[0], 0)
        self.assertTrue(ci.passed(self.result(head, old)))
        code, _, err = self.run_ci(head, "--main", aside)
        self.assertEqual(code, 2)
        self.assertIn("not an ancestor", err)

    def test_checks_do_not_share_a_tree(self):
        head = self.branch({"Plugins/b.txt": "two\n"})
        code = "import os; assert not os.path.exists('mark'); open('mark', 'w'); " \
               "import time; time.sleep(0.5); assert os.listdir(os.environ['TMPDIR']) == []"
        with mock.patch.object(ci, "CHECKS", (script("x", code), script("y", code))):
            self.assertEqual(self.run_ci(head)[0], 0)

    # -- refusals

    def pull_request(self, **changes):
        head = self.branch({"Plugins/b.txt": "two\n"}, "refs/pull/7/head")
        info = {"number": 7, "headRefOid": head, "isCrossRepository": False, "baseRefName": "main",
                "state": "OPEN", **changes}
        self.answer.write_text(json.dumps({k: v for k, v in info.items() if v != "missing"}))
        return head

    def assert_refused(self, target, words):
        code, out, err = self.run_ci(target)
        self.assertEqual(code, 2, out + err)
        self.assertIn(words, err)
        self.assertFalse((self.home / "results").exists())

    def test_a_pull_request(self):
        head = self.pull_request()
        code, out, err = self.run_ci(7)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.result(head)["pr"], 7)

    def test_refuses_another_repository(self):
        self.pull_request(isCrossRepository=True)
        self.assert_refused(7, "another repository")

    def test_refuses_when_gh_does_not_say(self):
        self.pull_request(isCrossRepository="missing")
        self.assert_refused(7, "another repository")

    def test_refuses_another_base(self):
        self.pull_request(baseRefName="release")
        self.assert_refused(7, "not main")

    def test_refuses_a_head_mismatch(self):
        self.pull_request(headRefOid=self.main)
        self.assert_refused(7, "but gh says")

    def test_refuses_a_commit_on_no_branch_of_origin(self):
        head = self.branch({"Plugins/b.txt": "two\n"}, "refs/pull/9/head")
        self.assert_refused(head, "on no branch of origin")

    def test_refuses_a_head_already_in_main(self):
        self.assert_refused(self.main, "already in main")

    def test_refuses_an_unknown_target(self):
        self.assert_refused("topic", "neither")

    # -- never a pass

    def test_failing_step_stops_the_check(self):
        check = ci.Check("two", ("Plugins/**",), (ci.Step(("python3", "-c", "raise SystemExit(3)")),
                                                  ci.Step(("python3", "-c", "print('second ran')"))))
        saved = self.one(check)
        self.assert_status(saved, "fail")
        self.assertEqual((Path(saved["logs"]) / "two.log").read_text().count("$ "), 1)

    def test_timeout(self):
        with mock.patch.object(ci, "TIMEOUT", 1):
            self.assert_status(self.one(script("slow", "import time; time.sleep(60)")), "timeout")

    def test_cannot_start(self):
        check = ci.Check("none", ("Plugins/**",), (ci.Step(("no-such-tool-here",)),))
        self.assert_status(self.one(check), "error")

    def test_no_steps(self):
        self.assert_status(self.one(ci.Check("empty", ("Plugins/**",), ())), "error")

    def test_ran_no_tests(self):
        code = "print('Ran 0 tests in 0.000s')"
        self.assert_status(self.one(script("none", code, "unittest")), "fail")

    def test_ran_some_tests(self):
        code = "print('Ran 2 tests in 0.000s')"
        self.assert_status(self.one(script("some", code, "unittest")), "pass")

    def test_exception(self):
        with mock.patch.object(ci, "run_step", side_effect=RuntimeError("boom")):
            saved = self.one(OK)
        self.assert_status(saved, "error")
        self.assertIn("boom", saved["checks"][0]["detail"])

    def test_a_selected_check_with_no_result(self):
        with mock.patch.object(ci, "run_checks", return_value={}):
            self.assert_status(self.one(OK), "skipped")

    def test_merge_conflict(self):
        head = self.branch({"Plugins/a.txt": "branch\n"})
        self.advance_main({"Plugins/a.txt": "main\n"})
        code, out, _ = self.run_ci(head)
        self.assertEqual(code, 1, out)
        saved = self.result(head)
        self.assertEqual((saved["state"], saved["result"]), ("done", "fail"))
        self.assertFalse(ci.passed(saved))

    def test_running_is_on_disk_and_replaces_an_old_pass(self):
        head = self.branch({"Plugins/b.txt": "two\n"})
        self.assertTrue(ci.passed(self.one(OK, head)))
        path = ci.result_path(self.home, head, self.main)
        code = "import json, sys; r = json.load(open(sys.argv[1])); " \
               "assert (r['state'], r['result']) == ('running', 'incomplete')"
        self.assert_status(self.one(script("look", code, str(path)), head), "pass")
        with mock.patch.object(ci, "make_bin", side_effect=RuntimeError("crash")):
            self.assertEqual(self.run_ci(head)[0], 2)
        self.assertFalse(ci.passed(self.result(head)))

    # -- the resource gate

    def node_check(self, code="pass"):
        return script("node", code, node=True)

    def test_the_slot_is_released(self):
        for code, status in (("pass", "pass"), ("raise SystemExit(1)", "fail")):
            self.gate.clear()
            head = self.branch({"Plugins/b.txt": f"{status}\n"}, f"refs/heads/{status}")
            self.assert_status(self.one(self.node_check(code), head), status)
            self.assertEqual([w[0] for w in self.gate], ["acquire", "release"])
            self.assertEqual(self.gate[1], ["release", "--id", "L1"])
            self.assertIn("--pid", self.gate[0])

    def test_a_gate_that_is_off(self):
        self.gate_answer = {"lease": None, "off": True, "reason": "off"}
        self.assert_status(self.one(self.node_check()), "pass")
        self.assertEqual(len(self.gate), 1)

    def test_a_refused_slot(self):
        self.gate_answer = {"lease": None, "off": False, "reason": "too busy"}
        with mock.patch.object(ci, "GATE_LIMIT", 0.05), mock.patch.object(ci, "GATE_RETRY", 0.01):
            saved = self.one(self.node_check())
        self.assert_status(saved, "error")
        self.assertIn("too busy", saved["checks"][0]["detail"])

    def test_a_gate_error(self):
        self.gate_answer = {"lease": None, "off": False, "reason": "broken", "error": "broken"}
        self.assert_status(self.one(self.node_check()), "error")

    # -- the environment

    def test_a_check_inherits_nothing(self):
        code = """if 1:
            import os, shutil, sys
            bad = [k for k in os.environ if k.startswith(('CLAUDE', 'ORCHESTRA', 'GH_', 'SSH_', 'GIT_'))]
            assert not bad, bad
            assert os.environ['HOME'].startswith(sys.argv[1]), os.environ['HOME']
            assert os.environ['TMPDIR'].startswith(sys.argv[1])
            assert shutil.which('claude') is None and shutil.which('gh') is None
            assert os.environ['CI'] == 'true'
        """
        self.assert_status(self.one(script("env", code, str(self.runs))), "pass")

    # -- the store check

    def store_run(self, scripts, ok=True):
        def checker(passes, who):
            answer = {"ok": passes, "problems": [] if passes else ["bad"],
                      "flags": [{"path": "a.md", "line": 1, "why": who}]}
            return f"import json\nprint(json.dumps({answer!r}))\n"

        self.advance_main({f"{scripts}/counsel.py": checker(ok, "MAIN-CHECKER"), "Store/counsel-review/a.md": "a\n"})
        head = self.branch({f"{scripts}/counsel.py": checker(not ok, "BRANCH-CHECKER"),
                            "Store/counsel-review/a.md": "b\n"})
        store = tuple(c for c in PINNED_CHECKS if c.name == "counsel-review store")
        with mock.patch.object(ci, "CHECKS", store):
            code, out, err = self.run_ci(head)
        self.assertIn("MAIN-CHECKER", out, err)
        self.assertNotIn("BRANCH-CHECKER", out)
        self.assertEqual(code, 0 if ok else 1, out + err)
        self.assertEqual(ci.passed(self.result(head)), ok)

    def test_the_store_check_runs_mains_checker(self):
        self.store_run("Plugins/foundry/scripts")

    def test_a_store_problem_fails(self):
        self.store_run("Plugins/foundry/scripts", ok=False)

    def test_the_store_check_before_foundry(self):
        self.store_run("Plugins/counsel-review/scripts")


PINNED_CHECKS = ci.CHECKS  # the real table, before any test patches it


if __name__ == "__main__":
    unittest.main()
