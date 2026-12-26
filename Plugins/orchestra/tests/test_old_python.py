"""On a Python older than 3.11 the hooks say so once a session and never block; the CLI says why."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
# Runs a script with sys.version_info faked, so these tests need no old Python.
FAKE = ("import runpy,sys; sys.version_info=(3,9,6,'final',0); sys.path.insert(0,sys.argv[1]); "
        "script=sys.argv[2]; sys.argv=sys.argv[2:]; runpy.run_path(script, run_name='__main__')")


def real_old() -> str:
    path = "/usr/bin/python3"
    if os.access(path, os.X_OK):
        ran = subprocess.run([path, "-c", "import sys; print(sys.version_info < (3, 11))"],
                             capture_output=True, text=True)
        if ran.stdout.strip() == "True":
            return path
    return ""


class Faked(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = temp.name

    def command(self, script, *args):
        return [sys.executable, "-B", "-c", FAKE, str(SCRIPTS), str(SCRIPTS / script), *args]

    def run_it(self, script, *args, session="s1"):
        return subprocess.run(self.command(script, *args), capture_output=True, text=True, timeout=30,
                              input=json.dumps({"session_id": session, "tool_name": "Read", "tool_input": {}}),
                              env={**os.environ, "CLAUDE_PLUGIN_DATA": self.data})

    def test_told_once_a_session(self):
        first = self.run_it("hook.py", "session-start")
        self.assertEqual((first.returncode, first.stderr), (0, ""))
        said = json.loads(first.stdout)["systemMessage"]
        for part in ("3.11", "3.9.6", "gates are OFF"):
            self.assertIn(part, said)
        self.assertEqual(self.run_it("hook.py", "user-prompt").stdout, "")
        self.assertIn("systemMessage", self.run_it("hook.py", "user-prompt", session="s2").stdout)

    def test_every_hook_is_quiet_and_blocks_nothing(self):
        config = json.loads((SCRIPTS.parent / "hooks" / "hooks.json").read_text())
        kinds = {h["args"][1] for groups in config["hooks"].values() for g in groups for h in g["hooks"]}
        for kind in kinds - {"session-start", "user-prompt"}:
            ran = self.run_it("hook.py", kind)
            self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (0, "", ""), kind)

    def test_command_line(self):
        status = self.run_it("orchestra.py", "--data", self.data, "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("TOO OLD", status.stdout)
        other = self.run_it("orchestra.py", "--data", self.data, "cost", "--session", "x")
        self.assertEqual((other.returncode, other.stderr), (1, ""))
        self.assertIn("needs Python 3.11", other.stdout)
        bar = self.run_it("orchestra.py", "statusbar", "--session", "x")
        self.assertIn("needs Python 3.11", json.loads(bar.stdout)["error"])
        line = self.run_it("statusline.py")
        self.assertEqual((line.returncode, line.stderr), (0, ""))


@unittest.skipUnless(real_old(), "no Python older than 3.11 at /usr/bin/python3")
class Real(Faked):
    def command(self, script, *args):
        return [real_old(), "-B", str(SCRIPTS / script), *args]


if __name__ == "__main__":
    unittest.main()
