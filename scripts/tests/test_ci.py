"""Tests of scripts/ci.py. Throwaway repositories only: no network, no npm, no real resource gate."""
import contextlib
import importlib.util
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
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
        self.assertEqual([(c.name, s.parts) for c in ci.CHECKS for s in c.steps if s.parts],
                         [("plugin tests (foundry)", 6)])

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

# gh: `api` calls are recorded (and fail when the file `gh.fail` exists); anything else prints gh.json
FAKE_GH = """import json, os, subprocess, sys
here = {here!r}
if sys.argv[1] != "api":
    sys.stdout.write(open(os.path.join(here, "gh.json")).read())
    sys.exit(0)
origin = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
with open(os.path.join(here, "posts"), "a") as out:
    out.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(), "origin": origin}}) + "\\n")
if os.path.exists(os.path.join(here, "gh.fail")):
    sys.exit("HTTP 403: no")
"""

# ci.py in a process of its own, with fake checks and no resource gate
DRIVER = """import importlib.util, json, signal, sys, tempfile
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("ci", {script!r})
ci = importlib.util.module_from_spec(spec)
sys.modules["ci"] = ci
spec.loader.exec_module(ci)
signal.signal(signal.SIGINT, signal.default_int_handler)
signal.signal(signal.SIGTERM, signal.SIG_DFL)
signal.signal(signal.SIGHUP, signal.SIG_DFL)
ci.CHECKS = tuple(ci.Check(n, ("Plugins/**",), (ci.Step(("python3", "-c", c, *a)),))
                  for n, c, a in json.loads(sys.argv[1]))
ci.slot_command = lambda *a: {{"off": True}}
tempfile.tempdir = sys.argv[2]
sys.exit(ci.main(sys.argv[3:]))
"""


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
        fake = self.temp / "gh.py"
        fake.write_text(FAKE_GH.format(here=str(self.temp)))
        gh.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{fake}' \"$@\"\n")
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
            path.write_bytes(text if isinstance(text, bytes) else text.encode())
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

    def refused_run(self, *checks):
        """Run `checks` while the gate has no room: (exit code, output, saved result)."""
        self.gate_answer = {"lease": None, "off": False, "reason": "too busy"}
        head = self.branch({"Plugins/b.txt": "two\n"})
        with mock.patch.object(ci, "CHECKS", checks), mock.patch.object(ci, "GATE_LIMIT", 0.05), \
                mock.patch.object(ci, "GATE_RETRY", 0.01):
            code, out, err = self.run_ci(head)
        saved = self.result(head)
        self.assertFalse(ci.passed(saved), out + err)
        return code, out, saved

    def test_a_refused_slot(self):
        code, out, saved = self.refused_run(self.node_check(), OK)
        self.assertEqual(code, 75, out)
        self.assert_status(saved, "error")
        self.assertIn("too busy", saved["checks"][0]["detail"])
        lines = out.rstrip("\n").splitlines()
        self.assertTrue(lines[-1].startswith("no resource slot"), out)
        self.assertTrue(any(line.startswith("RESULT fail: 1/2") for line in lines[:-1]), out)
        self.assertNotIn("success", out)

    def test_a_failed_check_exits_1(self):
        code, out, _ = self.refused_run(script("bad", "raise SystemExit(1)"))
        self.assertEqual(code, 1, out)
        self.assertNotIn("no resource slot", out)

    def test_a_failed_check_beside_a_refused_slot_exits_1(self):
        code, out, _ = self.refused_run(self.node_check(), script("bad", "raise SystemExit(1)"))
        self.assertEqual(code, 1, out)
        self.assertFalse(out.rstrip("\n").splitlines()[-1].startswith("no resource slot"), out)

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


class Fixture(unittest.TestCase):
    """RunTest's repositories and helpers, without running its tests again."""
    setUp = RunTest.setUp
    patch, fake_slot, git, commit, push = (RunTest.patch, RunTest.fake_slot, RunTest.git, RunTest.commit,
                                           RunTest.push)
    branch, advance_main, run_ci, result = RunTest.branch, RunTest.advance_main, RunTest.run_ci, RunTest.result
    pull_request = RunTest.pull_request

    def trust(self, content=None):
        """Put a scripts/ci.py in main: by default the one that is running."""
        return self.advance_main({"scripts/ci.py": ci.SELF if content is None else content})

    def posts(self):
        path = self.temp / "posts"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def call(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ci.main([str(w) for w in words])
        self.assertEqual(list(self.runs.iterdir()), [], "a run folder was left")
        return code, out.getvalue(), err.getvalue()


def module(body: str = "pass", setup: str = "") -> str:
    """A test file with one test that runs `body`."""
    return (f"import os, time, unittest\n{setup}\nclass T(unittest.TestCase):\n"
            f"    def test_it(self):\n        {body}\n")


class PartsTest(Fixture):
    """A step whose test files run side by side."""
    one, assert_status = RunTest.one, RunTest.assert_status

    def parts(self, files, status, parts=2):
        """Run these files of Plugins/p/tests in parts; (the saved result, the check's log)."""
        step = ci.Step(("python3", "-m", "unittest", "discover", "-s", "tests"), "Plugins/p", parts=parts)
        head = self.branch({f"Plugins/p/tests/{name}": text for name, text in files.items()})
        saved = self.one(ci.Check("parts", ("Plugins/**",), (step,)), head)
        log = (Path(saved["logs"]) / "parts.log").read_text()
        self.assertEqual(saved["checks"][0]["status"], status, log)
        self.assert_status(saved, status)
        return saved, log

    def test_every_file_runs_and_the_totals_match(self):
        two = module() + "    def test_more(self):\n        pass\n"
        files = {"test_a.py": module(), "test_b.py": two, "test_c.py": module(),
                 "sub/__init__.py": "", "sub/test_d.py": module(), "helper.py": "X = 1\n"}
        _, log = self.parts(files, "pass")
        self.assertIn("parts: 4 of 4 files, 5 of 5 tests", log)
        for name in ("test_a.py", "test_b.py", "test_c.py", "test_d.py"):
            self.assertEqual(log.count(f"-p {name}  (in Plugins/p)"), 1, log)

    def test_a_file_that_skips_itself_still_counts(self):
        skip = "import unittest\nraise unittest.SkipTest('not here')\n"
        _, log = self.parts({"test_a.py": module(), "test_b.py": skip}, "pass")
        self.assertIn("parts: 2 of 2 files, 2 of 2 tests", log)

    def test_a_failing_test_in_one_part(self):
        files = {"test_a.py": module("self.fail('broken-here')"), "test_b.py": module()}
        saved, log = self.parts(files, "fail")
        self.assertIn("test_a.py: exit code 1", saved["checks"][0]["detail"])
        self.assertGreater(log.index("broken-here"), log.index("-p test_b.py"))  # failures come last

    def test_a_part_that_runs_fewer_tests_than_were_found(self):
        more = ("\nclass U(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                "        raise unittest.SkipTest('no')\n    def test_u(self):\n        pass\n")
        saved, _ = self.parts({"test_a.py": module() + more}, "fail")
        self.assertIn("ran 1 of 2 tests", saved["checks"][0]["detail"])

    def test_a_part_that_says_nothing(self):
        saved, log = self.parts({"test_a.py": module("os._exit(0)"), "test_b.py": module()}, "fail")
        self.assertIn("did not say", saved["checks"][0]["detail"])
        self.assertIn("parts: 1 of 2 files, 1 of 2 tests", log)

    def test_a_file_that_cannot_be_imported(self):
        _, log = self.parts({"test_a.py": module(), "test_b.py": "import no_such_module_here\n"}, "fail")
        self.assertIn("no_such_module_here", log)
        self.assertNotIn("-p test_a.py", log)

    def test_no_tests(self):
        saved, _ = self.parts({"test_a.py": "X = 1\n"}, "fail")
        self.assertEqual(saved["checks"][0]["detail"], "Ran 0 tests")

    def test_an_unreadable_list(self):
        with mock.patch.object(ci, "_DISCOVER", "print('not json')"):
            saved, _ = self.parts({"test_a.py": module()}, "fail")
        self.assertIn("cannot be read", saved["checks"][0]["detail"])

    def test_two_files_with_one_name(self):
        files = {"test_a.py": module(), "sub/__init__.py": "", "sub/test_a.py": module()}
        saved, _ = self.parts(files, "fail")
        self.assertIn("two test files are named test_a.py", saved["checks"][0]["detail"])

    def test_parts_overlap_and_have_their_own_folders(self):
        meet = self.temp / "meet"
        meet.mkdir()
        setup = f"MEET = {str(meet)!r}\n"
        body = ("open(os.path.join(MEET, __name__), 'w').write(os.environ['HOME'] + '\\n' + os.environ['TMPDIR'])\n"
                "        end = time.time() + 60\n"
                "        while len(os.listdir(MEET)) < 2:\n"
                "            self.assertLess(time.time(), end, 'the other part never came')\n"
                "            time.sleep(0.05)\n"
                "        self.assertEqual(os.listdir(os.environ['TMPDIR']), [])")
        self.parts({name: module(body, setup) for name in ("test_a.py", "test_b.py")}, "pass")
        one, two = ((meet / name).read_text().split("\n") for name in ("test_a", "test_b"))
        self.assertNotEqual(one[0], two[0])
        self.assertNotEqual(one[1], two[1])

    def test_a_timeout_kills_every_part(self):
        pids = self.temp / "pids"
        pids.mkdir()
        body = f"open(os.path.join({str(pids)!r}, str(os.getpid())), 'w').close()\n        time.sleep(120)"
        files = {name: module(body) for name in ("test_a.py", "test_b.py", "test_c.py")}
        with mock.patch.object(ci, "TIMEOUT", 5):
            self.parts(files, "timeout")
        started = [int(name) for name in os.listdir(pids)]
        self.assertEqual(len(started), 2)  # the third never started
        for pid in started:
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)


class MarkTest(Fixture):
    def assert_post(self, post, head, state, count):
        self.assertEqual(post["argv"], ["api", "--method", "POST", "repos/{owner}/{repo}/statuses/" + head,
                                        "-f", f"state={state}", "-f", "context=local-ci",
                                        "-f", f"description={count}"])
        self.assertEqual(post["origin"], str(self.origin))
        self.assertTrue(post["cwd"].startswith(str(self.runs)), post["cwd"])

    def test_a_pass_posts_one_status_with_only_a_count(self):
        self.trust()
        head = self.branch({"Plugins/b.txt": "two\n"})
        code, out, err = self.run_ci(head[:10])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(len(self.posts()), 1, out + err)
        self.assert_post(self.posts()[0], head, "success", "1/1 checks passed")

    def test_no_check_applies(self):
        self.trust()
        head = self.branch({"README.md": "x\n"})
        self.assertEqual(self.run_ci(head)[0], 0)
        self.assert_post(self.posts()[0], head, "success", "0 checks apply")

    def test_a_failure_and_a_conflict_are_failures(self):
        self.trust()
        head = self.branch({"Plugins/b.txt": "two\n"})
        with mock.patch.object(ci, "CHECKS", (OK, script("no", "raise SystemExit(1)"))):
            self.assertEqual(self.run_ci(head)[0], 1)
        self.assert_post(self.posts()[0], head, "failure", "1/2 checks passed")
        conflict = self.branch({"Plugins/a.txt": "branch\n"}, "refs/heads/other")
        self.advance_main({"Plugins/a.txt": "main\n"})
        self.assertEqual(self.run_ci(conflict)[0], 1)
        self.assert_post(self.posts()[1], conflict, "failure", "0/1 checks passed")

    def test_no_success_from_a_ci_py_that_differs_from_mains(self):
        for content in (None, ci.SELF + b"# other\n"):  # missing in main, then different
            with self.subTest(missing=content is None):
                if content:
                    self.trust(content)
                head = self.branch({"Plugins/b.txt": "two\n"}, f"refs/heads/t{bool(content)}")
                code, out, err = self.run_ci(head)
                self.assertEqual(code, 0, out + err)
                self.assertIn("no mark posted: this ci.py is not", out)
                self.assertTrue(ci.passed(self.result(head)))
                self.assertEqual(self.posts(), [])

    def test_the_branchs_ci_py_does_not_count(self):
        head = self.branch({"Plugins/b.txt": "two\n", "scripts/ci.py": ci.SELF})
        self.assertEqual(self.run_ci(head)[0], 0)
        self.assertEqual(self.posts(), [])

    def test_no_mark_and_an_older_main(self):
        old = self.trust()
        head = self.branch({"Plugins/b.txt": "two\n"})
        self.assertEqual(self.run_ci(head, "--no-mark")[0], 0)
        self.assertEqual(self.run_ci(head, "--main", old)[0], 0)
        self.assertEqual(self.posts(), [])

    def test_a_post_that_fails(self):
        self.trust()
        (self.temp / "gh.fail").write_text("")
        for code, expected, result in (("pass", 0, "pass"), ("raise SystemExit(1)", 1, "fail")):
            with self.subTest(result=result), mock.patch.object(ci, "CHECKS", (script("c", code),)):
                head = self.branch({"Plugins/b.txt": f"{result}\n"}, f"refs/heads/{result}")
                got, out, err = self.run_ci(head)
                self.assertEqual(got, expected, out + err)
                self.assertIn(f"THERE IS NO MARK on the commit; the run's result is still {result}", err)

    def test_an_interrupt_after_the_checks_leaves_no_pass(self):
        self.trust()
        head = self.branch({"Plugins/b.txt": "two\n"})
        with mock.patch.object(ci, "report", side_effect=KeyboardInterrupt):
            self.assertEqual(self.run_ci(head)[0], 2)
        self.assertFalse(ci.passed(self.result(head)))
        self.assertEqual(self.posts(), [])

    def test_the_script_merges_and_approves_nothing_and_pushes_only_a_deletion(self):
        source = ci.SELF.decode()
        self.assertIsNone(re.search(r'"pr",\s*"(?!view"|list")', source))  # gh pr: only `view` and `list`
        self.assertIsNone(re.search(r'--approve|APPROVE|pulls/[^"]*/(merge|reviews)|mergePullRequest', source))
        self.assertEqual(source.count('"push"'), 1)  # clean-branches: a branch is deleted, with a lease
        self.assertIn('"push", "--quiet", f"--force-with-lease={ref}:{tip}", "origin", f":{ref}"', source)
        self.assertEqual(source.count('"--method"'), 1)
        self.assertIn('"repos/{owner}/{repo}/statuses/"', source)


class VerifyTest(Fixture):
    def verify(self):
        return self.call("verify", "7", "--repo", self.work, "--home", self.home)

    def ready(self):
        self.trust()
        head = self.pull_request()
        self.assertEqual(self.run_ci(7)[0], 0)
        code, out, err = self.verify()
        self.assertEqual(code, 0, out + err)
        self.assertIn(f"head {head[:12]} passed, merged with main {self.main[:12]}", out)
        return head

    def test_it_fails_after_the_commit_moved(self):
        self.ready()
        head = self.commit({"Plugins/c.txt": "three\n"})
        self.push("refs/pull/7/head")
        self.answer.write_text(json.dumps({"headRefOid": head, "isCrossRepository": False, "baseRefName": "main"}))
        code, out, err = self.verify()
        self.assertEqual(code, 1, out + err)
        self.assertIn("no result", out)

    def test_it_fails_after_main_moved(self):
        self.ready()
        posted = len(self.posts())
        self.advance_main({"later.txt": "x\n"})
        code, out, err = self.verify()
        self.assertEqual(code, 1, out + err)
        self.assertIn("no result", out)
        self.assertEqual(len(self.posts()), posted)

    def test_a_failed_result(self):
        self.trust()
        self.pull_request()
        with mock.patch.object(ci, "CHECKS", (script("no", "raise SystemExit(1)"),)):
            self.assertEqual(self.run_ci(7)[0], 1)
        code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("not a pass", out)

    def test_a_pass_made_by_another_ci_py_is_not_accepted(self):
        self.trust()
        self.pull_request()
        with mock.patch.object(ci, "SELF", b"other"):
            self.assertEqual(self.run_ci(7)[0], 0)
        code, out, _ = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("not made by main's ci.py", out)

    def test_it_refuses_when_this_ci_py_differs_from_mains(self):
        self.ready()
        with mock.patch.object(ci, "SELF", b"other"):
            code, _, err = self.verify()
        self.assertEqual(code, 2)
        self.assertIn("accepts no pass", err)

    def test_it_refuses_like_run(self):
        self.trust()
        self.pull_request(isCrossRepository=True)
        code, _, err = self.verify()
        self.assertEqual(code, 2)
        self.assertIn("another repository", err)
        self.assertEqual(self.call("verify", self.main, "--repo", self.work, "--home", self.home)[0], 2)


class InstallTest(Fixture):
    def setUp(self):
        super().setUp()
        self.checkout = self.temp / "checkout"
        self.git(self.temp, "clone", "--quiet", str(self.origin), str(self.checkout))
        self.processes = ["/sbin/launchd", "python3 ci.py install"]
        self.patch(mock.patch.object(ci, "process_list", lambda: self.processes))

    def install(self, repo=None):
        return self.call("install", "--repo", repo or self.checkout)

    def head(self, folder=None):
        return self.git(folder or self.checkout, "rev-parse", "HEAD")

    def assert_refused(self, words):
        before = self.head()
        code, out, err = self.install()
        self.assertEqual(code, 2, out + err)
        self.assertIn(words, err)
        self.assertEqual(self.head(), before)

    def test_fast_forward_and_up_to_date(self):
        old = self.head()
        new = self.advance_main({"later.txt": "x\n"})
        code, out, err = self.install()
        self.assertEqual(code, 0, out + err)
        self.assertIn(f"main: {old[:12]} -> {new[:12]}", out)
        self.assertEqual(self.head(), new)
        self.assertIn("already up to date", self.install()[1])

    def test_it_says_to_reload_after_a_new_agent_file(self):
        self.advance_main({"Plugins/p/agents/a.md": "one\n"})
        code, out, err = self.install()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out.count("reload open Claude sessions"), 1, out)
        self.assertNotIn("reload", self.install()[1])

    def test_it_says_to_reload_after_a_changed_agent_file(self):
        self.advance_main({"Plugins/p/agents/a.md": "one\n"})
        self.assertEqual(self.install()[0], 0)
        self.advance_main({"Plugins/p/agents/a.md": "two\n"})
        code, out, err = self.install()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out.count("reload open Claude sessions"), 1, out)

    def test_it_says_nothing_without_an_agent_change(self):
        self.advance_main({"Plugins/p/skills/agents.md": "x\n", "agents/a.md": "x\n"})
        code, out, err = self.install()
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("reload", out)
        self.assertNotIn("agent types", out)

    def test_from_a_worktree(self):
        other = self.temp / "tree"
        self.git(self.checkout, "worktree", "add", "--quiet", "-b", "other", str(other))
        new = self.advance_main({"later.txt": "x\n"})
        old = self.head(other)
        code, out, err = self.install(other)
        self.assertEqual(code, 0, out + err)
        self.assertEqual((self.head(), self.head(other)), (new, old))

    def test_changes_stay_byte_identical(self):
        sub = self.temp / "sub"
        self.git(self.temp, "init", "--quiet", "-b", "main", str(sub))
        (sub / "s.txt").write_text("sub\n")
        self.git(sub, "add", "-A")
        self.git(sub, "commit", "--quiet", "-m", "s")
        allow = ("-c", "protocol.file.allow=always")
        self.git(self.work, *allow, "submodule", "add", "--quiet", str(sub), "mod")
        self.advance_main({"other.txt": "o\n"})
        self.assertEqual(self.install()[0], 0)
        self.git(self.checkout, *allow, "submodule", "update", "--quiet", "--init")
        mod = self.checkout / "mod"
        (mod / "local.txt").write_text("committed in the submodule\n")
        self.git(mod, "add", "-A")
        self.git(mod, "commit", "--quiet", "-m", "local")
        kept = {"mod/s.txt": b"dirty\n", "mod/new.txt": b"new\n", "Plugins/a.txt": b"edit\n",
                "untracked.txt": b"mine\n", "staged.txt": b"staged\n"}
        for name, data in kept.items():
            (self.checkout / name).write_bytes(data)
        self.git(self.checkout, "add", "staged.txt")
        sub_head, status = self.head(mod), self.git(mod, "status", "--porcelain")
        (self.work / "mod/more.txt").write_text("more\n")  # main moves the submodule pointer
        self.git(self.work / "mod", "add", "-A")
        self.git(self.work / "mod", "commit", "--quiet", "-m", "more")
        new = self.advance_main({"later.txt": "x\n"})
        code, out, err = self.install()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.head(), new)
        for name, data in kept.items():
            self.assertEqual((self.checkout / name).read_bytes(), data, name)
        self.assertEqual((self.head(mod), self.git(mod, "status", "--porcelain")), (sub_head, status))
        self.assertFalse((mod / "more.txt").exists())
        self.assertEqual(self.git(self.checkout, "stash", "list"), "")

    def test_refuses_when_diverged(self):
        (self.checkout / "mine.txt").write_text("x\n")
        self.git(self.checkout, "add", "-A")
        self.git(self.checkout, "commit", "--quiet", "-m", "mine")
        self.advance_main({"later.txt": "x\n"})
        self.assert_refused("cannot be fast-forwarded")

    def test_refuses_a_collision(self):
        self.advance_main({"Plugins/a.txt": "theirs\n", "new.txt": "theirs\n", "skip.txt": "theirs\n"})
        (self.checkout / ".git/info/exclude").write_text("skip.txt\n")
        for name in ("Plugins/a.txt", "new.txt", "skip.txt"):  # edited, untracked, ignored
            with self.subTest(name=name):
                path = self.checkout / name
                path.write_text("mine\n")
                self.assert_refused("cannot be fast-forwarded")
                self.assertEqual(path.read_text(), "mine\n")
                if name == "Plugins/a.txt":
                    self.git(self.checkout, "checkout", "--quiet", "--", name)
                else:
                    path.unlink()

    def test_refuses_another_branch(self):
        self.git(self.checkout, "checkout", "--quiet", "-b", "other")
        self.assert_refused("does not have branch main")

    def test_refuses_while_a_bench_runs(self):
        self.advance_main({"later.txt": "x\n"})
        for line in ("/bin/sh /x/bench/run.sh", "python3 bench/one/two/run.py --n 3"):
            self.processes = [line]
            self.assert_refused("a bench is running")
        self.processes = None
        self.assert_refused("cannot be read")

    def test_it_says_when_a_change_differs(self):
        with mock.patch.object(ci, "snapshot", side_effect=[{"x": "one"}, {"x": "two"}]):
            code, _, err = self.install()
        self.assertEqual(code, 2)
        self.assertIn("not as they were before", err)


class ProcessListTest(unittest.TestCase):
    def test_it_lists_commands(self):
        self.assertTrue(ci.process_list())

    def test_the_bench_pattern(self):
        self.assertTrue(ci.BENCH.search("sh bench/run.sh"))
        self.assertFalse(ci.BENCH.search("sh bench/runner.sh"))
        self.assertFalse(ci.BENCH.search("vim bench/notes run.sh"))


class ProcessTest(Fixture):
    """Real ci.py processes: two at once, and one that is interrupted."""

    def start(self, checks, head):
        driver = self.temp / "driver.py"
        if not driver.exists():  # a second start must not rewrite what the first is reading
            driver.write_text(DRIVER.format(script=str(ROOT / "scripts" / "ci.py")))
        argv = [sys.executable, str(driver), json.dumps(checks), str(self.runs), "run", head,
                "--repo", str(self.work), "--home", str(self.home)]
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True)

        def stop():
            if proc.poll() is None:
                proc.kill()
            proc.communicate()

        self.addCleanup(stop)
        return proc

    def test_two_runs_at_once(self):
        self.trust()
        one = self.branch({"Plugins/b.txt": "one\n"}, "refs/heads/one")
        two = self.branch({"Plugins/b.txt": "two\n"}, "refs/heads/two")
        meet = self.temp / "meet"
        meet.mkdir()
        code = """if 1:
            import os, sys, time, uuid
            open(os.path.join(sys.argv[1], uuid.uuid4().hex), 'w').close()
            end = time.time() + 60
            while len(os.listdir(sys.argv[1])) < 2:  # passes only while the other run is in its check too
                assert time.time() < end, 'the other run never came'
                time.sleep(0.05)
        """
        procs = [self.start([["meet", code, [str(meet)]]], head) for head in (one, two)]
        for proc in procs:
            out, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, out + err)
        saved = [self.result(one), self.result(two)]
        self.assertTrue(all(ci.passed(s) for s in saved))
        self.assertNotEqual(saved[0]["logs"], saved[1]["logs"])
        self.assertTrue(all((Path(s["logs"]) / "meet.log").is_file() for s in saved))
        self.assertEqual(sorted(p["argv"][3].rsplit("/", 1)[1] for p in self.posts()), sorted([one, two]))
        self.assertEqual(list(self.runs.iterdir()), [])

    def test_an_interrupted_run(self):
        self.trust()
        head = self.branch({"Plugins/b.txt": "two\n"})
        sleep = """if 1:
            import os, sys, time
            open(sys.argv[1] + '.tmp', 'w').write(str(os.getpid()))
            os.rename(sys.argv[1] + '.tmp', sys.argv[1])
            time.sleep(120)
        """
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=number.name):
                pid_file, done = self.temp / f"pid-{number.name}", self.temp / f"done-{number.name}"
                quick = "import sys; open(sys.argv[1], 'w').close()"
                proc = self.start([["quick", quick, [str(done)]], ["sleep", sleep, [str(pid_file)]]], head)
                end = time.monotonic() + 60
                while not (pid_file.exists() and done.exists()):
                    self.assertIsNone(proc.poll(), "ci.py ended early")
                    self.assertLess(time.monotonic(), end, "the checks did not start")
                    time.sleep(0.05)
                proc.send_signal(number)
                out, err = proc.communicate(timeout=60)
                self.assertEqual(proc.returncode, 2, out + err)
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(pid_file.read_text()), 0)
                self.assertEqual(list(self.runs.iterdir()), [])
                self.assertFalse(ci.passed(self.result(head)))
                self.assertEqual(self.posts(), [])


if __name__ == "__main__":
    unittest.main()
