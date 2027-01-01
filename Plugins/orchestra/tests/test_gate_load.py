"""Ticket 170: when the plugin's own files cannot be loaded, a call goes on with a warning; an error raised while a
call is judged still stops it."""

import json
import shutil
import subprocess
import sys
import unittest

from test_autonomous import ROOT
from test_gate_errors import Base


class OwnFiles(Base):
    def copy(self):
        to = self.base / "plugin"
        for part in ("scripts", "config"):
            shutil.copytree(ROOT / part, to / part, ignore=shutil.ignore_patterns("__pycache__"))
        return to

    def call(self, plugin, command, **env):
        payload = {"session_id": "s1", "cwd": str(self.repo), "tool_name": "Bash", "tool_input": {"command": command}}
        full = {**__import__("os").environ, "CLAUDE_PLUGIN_DATA": str(self.data),
                "CLAUDE_PROJECT_DIR": str(self.repo), **env}
        ran = subprocess.run([sys.executable, str(plugin / "scripts" / "hook.py"), "pre-gate"], env=full,
                             input=json.dumps(payload), capture_output=True, text=True, timeout=60, cwd=str(self.base))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return json.loads(ran.stdout) if ran.stdout.strip() else {}

    def carries_on(self, plugin):
        for _ in range(2):  # the warning is on every such call, not only the first
            out = self.call(plugin, "npm publish")
            self.assertNotIn("permissionDecision", out.get("hookSpecificOutput", {}))
            self.assertIn("NOTHING IS BEING CHECKED", out["systemMessage"])
            self.assertIn("NOTHING IS BEING CHECKED", out["hookSpecificOutput"]["additionalContext"])

    def stops(self, out):
        self.assertEqual(out.get("hookSpecificOutput", {}).get("permissionDecision"), "deny", out)

    def test_the_whole_copy_checks(self):
        self.stops(self.call(self.copy(), "npm publish"))

    def test_conflict_markers(self):
        for name in ("scripts/orchestra_core/gates.py", "scripts/orchestra_core/timebox.py",
                     "scripts/orchestra_core/settings.py", "config/settings.default.json"):
            with self.subTest(name):
                plugin = self.copy()
                (plugin / name).write_text("<<<<<<< ours\n" + (plugin / name).read_text())
                self.carries_on(plugin)
                shutil.rmtree(plugin)

    def test_a_missing_file(self):
        import hook

        for name in hook.NEEDED:
            with self.subTest(name):
                plugin = self.copy()
                (plugin / "scripts" / "orchestra_core" / f"{name}.py").unlink()
                self.carries_on(plugin)
                shutil.rmtree(plugin)

    def test_switched_off_says_nothing(self):
        plugin = self.copy()
        (plugin / "scripts" / "orchestra_core" / "gates.py").unlink()
        self.assertEqual(self.call(plugin, "ls", ORCHESTRA_GATES="off"), {})

    def test_the_same_errors_while_judging_still_stop(self):
        for error in ("ImportError", "SyntaxError", "FileNotFoundError", "ValueError"):
            with self.subTest(error):
                plugin = self.copy()
                path = plugin / "scripts" / "orchestra_core" / "gates.py"
                path.write_text(path.read_text() + f"\n\ndef check(event, ctx):\n    raise {error}('judging')\n")
                self.stops(self.call(plugin, "ls"))
                shutil.rmtree(plugin)

    def test_no_command_brings_it_about(self):
        plugin = self.copy()
        for command in ("python3 -c 'def ('", "python3 -c 'import no_such_module'", "cat settings.default.json",
                        "echo '<<<<<<<' > gates.py"):
            with self.subTest(command):
                self.assertNotIn("systemMessage", self.call(plugin, command))


if __name__ == "__main__":
    unittest.main()
