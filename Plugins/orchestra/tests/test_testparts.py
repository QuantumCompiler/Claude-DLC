"""scripts/testparts.py: a unittest folder's files run side by side, with every test still run."""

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

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "testparts.py"

PASSING = """import unittest

class T(unittest.TestCase):
    def test_one(self):
        pass

    def test_two(self):
        pass
"""
FAILING = """import unittest

class T(unittest.TestCase):
    def test_no(self):
        self.fail("this-one-fails")
"""
# discovery and a part have different TMPDIRs, so the file holds one test more when it is listed
MISMATCH = """import os, unittest

class T(unittest.TestCase):
    def test_one(self):
        pass

if os.path.basename(os.environ["TMPDIR"]) == "list":
    class Listed(unittest.TestCase):
        def test_extra(self):
            pass
"""
SLEEPING = """import os, time, unittest

class T(unittest.TestCase):
    def test_sleep(self):
        with open(os.environ["FIXTURE_PID"] + ".tmp", "w") as out:
            out.write(str(os.getpid()))
        os.replace(os.environ["FIXTURE_PID"] + ".tmp", os.environ["FIXTURE_PID"])
        time.sleep(120)
"""


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


class TestPartsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(os.path.realpath(self.tmp.name))
        self.folder, self.data = self.base / "tests", self.base / "data"
        self.folder.mkdir()
        self.data.mkdir()
        self.pid_file = self.base / "pid"
        self.env = {**os.environ, "ORCHESTRA": "", "ORCHESTRA_GATES": "", "CLAUDE_PLUGIN_DATA": str(self.data),
                    "ORCHESTRA_MACHINE_DIR": str(self.base / "machine"), "FIXTURE_PID": str(self.pid_file)}
        self.load(0)

    def load(self, per_core):
        self.env["ORCHESTRA_FAKE_LOAD"] = json.dumps(
            {"free_ram_pct": 90, "load_per_core": per_core, "free_disk_gb": 500})

    def write(self, name, text):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def parts(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPT), "tests", *args], cwd=self.base, env=self.env,
                              capture_output=True, text=True, timeout=300)
        return done.returncode, done.stdout + done.stderr

    def held(self):
        return list((self.base / "machine" / "slots" / "tests").glob("*.json"))

    def test_as_many_tests_as_plain_unittest(self):
        self.write("test_a.py", PASSING)
        self.write("test_b.py", PASSING)
        self.write("sub/__init__.py", "")
        self.write("sub/test_c.py", PASSING)
        plain = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=self.base,
                               env=self.env, capture_output=True, text=True, timeout=300)
        count = re.search(r"^Ran (\d+) tests", plain.stderr, re.M).group(1)
        code, out = self.parts()
        self.assertEqual(code, 0, out)
        self.assertIn(f"{count} of {count} tests in 3 of 3 files", out)
        self.assertEqual(self.held(), [])

    def test_a_failing_test(self):
        self.write("test_a.py", PASSING)
        self.write("test_b.py", FAILING)
        code, out = self.parts()
        self.assertEqual(code, 1, out)
        self.assertIn("this-one-fails", out)
        self.assertIn("FAIL: test_b.py: exit code 1", out)
        self.assertIn("3 of 3 tests", out)

    def test_an_import_error(self):
        self.write("test_a.py", PASSING)
        self.write("test_b.py", "import no_such_module_here\n")
        code, out = self.parts()
        self.assertEqual(code, 1, out)
        self.assertIn("no_such_module_here", out)
        self.assertIn("could not be listed", out)

    def test_a_count_mismatch(self):
        self.write("test_a.py", MISMATCH)
        code, out = self.parts()
        self.assertEqual(code, 1, out)
        self.assertIn("ran 1 of 2 tests", out)

    def test_zero_tests_and_duplicate_names(self):
        code, out = self.parts()
        self.assertEqual((code, "Ran 0 tests" in out), (1, True), out)
        for name in ("one", "two"):
            self.write(f"{name}/__init__.py", "")
            self.write(f"{name}/test_same.py", PASSING)
        code, out = self.parts()
        self.assertEqual(code, 1, out)
        self.assertIn("two test files are named test_same.py", out)

    def test_a_timeout_leaves_no_process(self):
        self.write("test_a.py", SLEEPING)
        code, out = self.parts("--timeout", "10")
        self.assertEqual(code, 1, out)
        self.assertIn("not done in 10 seconds", out)
        self.assertFalse(alive(int(self.pid_file.read_text())))

    def test_a_kill_of_its_process_group_leaves_no_process(self):
        """What `nest check` does when its time is up: the parts are in groups of their own."""
        self.write("test_a.py", SLEEPING)
        proc = subprocess.Popen([sys.executable, str(SCRIPT), "tests"], cwd=self.base, env=self.env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            end = time.monotonic() + 60
            while not self.pid_file.exists() and time.monotonic() < end:
                time.sleep(0.1)
            pid = int(self.pid_file.read_text())
        finally:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        end = time.monotonic() + 30
        while alive(pid) and time.monotonic() < end:
            time.sleep(0.1)
        self.assertFalse(alive(pid))

    def test_no_slot_runs_nothing(self):
        self.write("test_a.py", SLEEPING)
        (self.data / "settings.json").write_text(json.dumps({"gates.resource.wait_seconds": 0}))
        self.load(99)
        code, out = self.parts()
        self.assertEqual(code, 2, out)
        self.assertIn("no resource slot: load is 99.00 per core", out)
        self.assertFalse(self.pid_file.exists())

    def test_the_gate_switched_off(self):
        self.write("test_a.py", PASSING)
        self.load(99)
        self.env["ORCHESTRA_GATES"] = "off"
        code, out = self.parts()
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
