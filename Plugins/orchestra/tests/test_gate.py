import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import gate  # noqa: E402

NOISY = json.loads((ROOT / "config" / "settings.default.json").read_text())["settings"]["filter.noisy_commands"]["default"]


class NoisyTest(unittest.TestCase):
    def test_matches(self):
        self.assertEqual(gate.noisy_prefix("ninja -C build", NOISY), "ninja")
        self.assertEqual(gate.noisy_prefix("cd build && ctest --output-on-failure", NOISY), "ctest")
        self.assertEqual(gate.noisy_prefix("CI=1 npm test -- --watch=false", NOISY), "npm test")
        self.assertEqual(gate.noisy_prefix("/usr/bin/make -j8 2>&1 | tail", NOISY), "make")
        self.assertEqual(gate.noisy_prefix("python3 -m pytest -q tests", NOISY), "python3 -m pytest")
        self.assertEqual(gate.noisy_prefix("cmake --build build -j", NOISY), "cmake --build")

    def test_no_match(self):
        for c in ("ls -la", "git diff", "cmake -B build", "npm install", "./build/bin/test-arg-parser",
                  "grep ninja README.md", "makeself foo", "echo 'ninja'"):
            self.assertIsNone(gate.noisy_prefix(c, NOISY), c)


class KindTest(unittest.TestCase):
    def test_kind(self):
        self.assertEqual(gate.command_kind("FOO=1 bazel test //x:y && echo"), "bazel")
        self.assertEqual(gate.command_kind("npm run lint -- --fix"), "npm run")
        self.assertEqual(gate.command_kind(""), "")


class ReadGateTest(unittest.TestCase):
    base = dict(size=200_000, ranged=False, edited=False, marked=False, already_gated=False,
                reads_so_far=50, quiet_start=20, threshold=50_000, suffix=".cpp")

    def test_stops_once(self):
        self.assertIsNone(gate.read_gate_reason(**self.base))
        self.assertEqual(gate.read_gate_reason(**{**self.base, "already_gated": True}), "second_attempt")

    def test_exemptions(self):
        for field, reason in [("ranged", "line_range"), ("edited", "edited"), ("marked", "read_directly")]:
            self.assertEqual(gate.read_gate_reason(**{**self.base, field: True}), reason)
        self.assertEqual(gate.read_gate_reason(**{**self.base, "size": 49_999}), "small")
        self.assertEqual(gate.read_gate_reason(**{**self.base, "reads_so_far": 19}), "quiet_start")
        self.assertEqual(gate.read_gate_reason(**{**self.base, "suffix": ".PNG"}), "not_text")


CTEST_FAIL = """Test project /x/build
 1/3 Test #1: test-a ...........................   Passed    0.01 sec
 2/3 Test #2: test-b ...........................***Failed    0.02 sec
 3/3 Test #3: test-c ...........................***Exception: SegFault  0.03 sec

33% tests passed, 2 tests failed out of 3

The following tests FAILED:
\t  2 - test-b (Failed)
\t  3 - test-c (SEGFAULT)
Errors while running CTest
"""

PYTEST_FAIL = """============================= test session starts ==============================
collected 3 items

t.py .FF                                                                  [100%]
=========================== short test summary info ============================
FAILED t.py::test_two - assert 1 == 2
FAILED t.py::test_three - ZeroDivisionError: division by zero
========================= 2 failed, 1 passed in 0.05s ==========================
"""


class SummaryTest(unittest.TestCase):
    def test_ctest(self):
        s = gate.summarize(CTEST_FAIL)
        self.assertEqual(s["failing"], ["test-b", "test-c"])
        self.assertIn("33% tests passed, 2 tests failed out of 3", s["count_lines"])
        self.assertTrue(s["recognised"])

    def test_pytest(self):
        s = gate.summarize(PYTEST_FAIL)
        self.assertEqual(s["failing"], ["t.py::test_two", "t.py::test_three"])
        self.assertTrue(any("2 failed, 1 passed" in c for c in s["count_lines"]))

    def test_unrecognised_has_tail_and_says_so(self):
        text = "\n".join(f"line {i}" for i in range(500))
        s = gate.summarize(text)
        self.assertFalse(s["recognised"])
        out = gate.format_summary("make", 0, s, "/d/x.log")
        self.assertIn("line 499", out)
        self.assertIn("No result, failure or error lines were recognised", out)
        self.assertIn("Exit code 0 (from the run)", out)
        self.assertIn("/d/x.log", out)


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.data, self.project = base / "data", base / "proj"
        self.data.mkdir(); self.project.mkdir()
        (self.project / ".claude").mkdir()
        (self.project / ".claude" / "orchestra.json").write_text(json.dumps({"gate.quiet_start_reads": 2}))
        self.big = self.project / "big.cpp"
        self.big.write_text("int x;\n" * 20_000)  # 140 KB
        self.small = self.project / "small.cpp"
        self.small.write_text("int y;\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, kind, payload, **env):
        e = {**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_PROJECT_DIR": str(self.project)}
        e.pop("ORCHESTRA", None)
        e.update(env)
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), kind],
                             input=json.dumps(payload), capture_output=True, text=True, env=e)
        err = self.data / "hook-errors.log"
        self.assertFalse(err.exists(), err.read_text() if err.exists() else "")
        return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None

    def read(self, path, **extra):
        return {"session_id": "s1", "cwd": str(self.project), "tool_name": "Read", "tool_use_id": "r",
                "tool_input": {"file_path": str(path), **extra}}

    def events(self):
        p = self.data / "events.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def warm_up(self):
        for _ in range(2):
            self.assertIsNone(self.run_hook("pre-read", self.read(self.small)))
            self.run_hook("post-read", self.read(self.small))

    def test_quiet_start_then_once(self):
        self.assertIsNone(self.run_hook("pre-read", self.read(self.big)))  # quiet start: 0 reads so far
        self.warm_up()
        out = self.run_hook("pre-read", self.read(self.big))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("140 KB", out["permissionDecisionReason"])
        self.assertIn("orchestra:orchestra-digest", out["permissionDecisionReason"])
        self.assertIsNone(self.run_hook("pre-read", self.read(self.big)))  # second attempt goes through
        reasons = [e.get("reason") or e["action"] for e in self.events() if e["part"] == "gate"]
        self.assertEqual(reasons, ["quiet_start", "stopped_read", "second_attempt"])

    def test_edited_and_ranged_not_gated(self):
        self.warm_up()
        self.assertIsNone(self.run_hook("pre-read", self.read(self.big, offset=1, limit=50)))
        self.run_hook("post-edit", {"session_id": "s1", "cwd": str(self.project), "tool_name": "Edit",
                                    "tool_input": {"file_path": str(self.big)}})
        self.assertIsNone(self.run_hook("pre-read", self.read(self.big)))

    def test_off(self):
        self.warm_up()
        self.assertIsNone(self.run_hook("pre-read", self.read(self.big), ORCHESTRA="off"))

    def test_gatekeeper_switch(self):
        (self.project / ".claude" / "orchestra.json").write_text(json.dumps({"gate.quiet_start_reads": 2, "gatekeeper.enabled": False}))
        self.warm_up()
        self.assertIsNone(self.run_hook("pre-read", self.read(self.big)))
        log = "\n".join(f"[{i}/400] Building" for i in range(400))
        self.assertIsNone(self.run_hook("post-bash", self.bash("ninja -C build", log)))

    def bash(self, command, stdout, stderr=""):
        return {"session_id": "s1", "cwd": str(self.project), "tool_name": "Bash", "tool_use_id": "toolu_abc123",
                "tool_input": {"command": command},
                "tool_response": {"stdout": stdout, "stderr": stderr, "interrupted": False, "isImage": False}}

    def test_filter_replaces_long_success(self):
        log = "\n".join(f"[{i}/400] Building CXX object x{i}.o" for i in range(400))
        out = self.run_hook("post-bash", self.bash("ninja -C build", log))
        new = out["updatedToolOutput"]
        self.assertIn("Exit code 0 (from the run)", new["stdout"])
        self.assertLess(len(new["stdout"]), len(log) / 5)
        saved = Path(new["stdout"].split("Full output: ")[1].split("\n")[0])
        self.assertEqual(saved.read_text(), log)
        self.assertEqual(self.events()[-1]["action"], "summarised")

    def test_filter_leaves_short_and_other_commands(self):
        self.assertIsNone(self.run_hook("post-bash", self.bash("ninja -C build", "ninja: no work to do.")))
        self.assertIsNone(self.run_hook("post-bash", self.bash("cat big.cpp", "x\n" * 1000)))
        self.assertEqual(self.events()[-2]["reason"], "short")
        self.assertEqual((self.events()[-1]["action"], self.events()[-1]["command"]), ("long_unlisted", "cat"))

    def test_failure_is_logged_not_changed(self):
        out = self.run_hook("post-bash-failure", {"session_id": "s1", "tool_name": "Bash",
                                                   "tool_input": {"command": "ctest"}, "error": "Exit code 8\n" + CTEST_FAIL})
        self.assertIsNone(out)
        self.assertEqual(self.events()[-1]["reason"], "command_failed")

    def test_trim_logs(self):
        for i in range(5):
            gate.save_log(self.data, "s", f"t{i}", "x" * 400_000, "")
        self.assertEqual(gate.trim_logs(self.data, 1.0), 3)


if __name__ == "__main__":
    unittest.main()
