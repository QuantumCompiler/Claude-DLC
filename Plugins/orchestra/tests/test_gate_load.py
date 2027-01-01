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
        to = self.base / f"plugin{len(list(self.base.glob('plugin*')))}-{self.id().rsplit('.', 1)[-1]}"
        while to.exists():
            to = to.with_name(to.name + "x")
        for part in ("scripts", "config"):
            shutil.copytree(ROOT / part, to / part, ignore=shutil.ignore_patterns("__pycache__"))
        return to

    def call(self, plugin, command, **env):
        return self.run_hook(plugin, {"session_id": "s1", "cwd": str(self.repo), "tool_name": "Bash",
                                      "tool_input": {"command": command}}, **env)

    def run_hook(self, plugin, payload, **env):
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
            self.assertIn("BEING CHECKED", out["systemMessage"])
            self.assertIn("BEING CHECKED", out["hookSpecificOutput"]["additionalContext"])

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

    def test_what_can_still_be_judged_still_stops(self):
        for name in ("harmless", "proven"):
            with self.subTest(name):
                plugin = self.copy()
                (plugin / "scripts" / "orchestra_core" / f"{name}.py").unlink()
                question = {"question": "Go?", "header": "Go", "options": [{"label": "Yes"}, {"label": "No"}]}
                payload = {"session_id": "s1", "cwd": str(self.repo), "tool_name": "AskUserQuestion",
                           "tool_input": {"questions": [question], "answers": {"Go?": "Yes"}}}  # answers of its own
                out = self.run_hook(plugin, payload)
                self.stops(out)
                self.assertIn("NOT EVERYTHING IS BEING CHECKED", out["systemMessage"])

    def test_any_error_while_loading_warns(self):
        plugin = self.copy()
        path = plugin / "scripts" / "orchestra_core" / "gates.py"
        path.write_text(path.read_text() + "\nraise NameError('half written')\n")
        self.carries_on(plugin)

    def test_a_release_that_cannot_be_read_adds_no_ask(self):
        self.terminal("on")
        plugin = self.copy()
        (plugin / "scripts" / "orchestra_core" / "autonomous.py").unlink()
        self.carries_on(plugin)

    def test_a_stop_can_always_be_answered(self):
        self.terminal("on")
        agent = {"session_id": "s1", "cwd": str(self.repo), "tool_name": "Agent",
                 "tool_input": {"subagent_type": "general-purpose"}}
        for name in ("aside", "release_budget", "ledger", "models", "model_names"):
            with self.subTest(name):
                plugin = self.copy()
                (plugin / "scripts" / "orchestra_core" / f"{name}.py").unlink()
                for out in (self.call(plugin, "npm publish"), self.run_hook(plugin, agent)):
                    specific = out.get("hookSpecificOutput", {})
                    if specific.get("permissionDecision") == "deny":
                        self.assertIn("gate call ", specific["permissionDecisionReason"])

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
