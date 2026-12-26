"""A bad setting costs only itself: the gates stay on, the user is told once, and no paid run goes without its limit."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import packs, statusbar  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data, self.project = Path(temp.name) / "data", Path(temp.name) / "project"
        self.data.mkdir()
        (self.project / ".claude").mkdir(parents=True)

    def user(self, value):
        (self.data / "settings.json").write_text(value if isinstance(value, str) else json.dumps(value))

    def project_file(self, value):
        (self.project / ".claude" / "orchestra.json").write_text(
            value if isinstance(value, str) else json.dumps(value))

    def load(self, environ=None):
        return cfg.load(self.data, self.project, environ=environ or {})


class Loading(Base):
    def one(self, loaded, *parts):
        self.assertEqual(len(loaded["problems"]), 1)
        text = cfg.warning(loaded["problems"][0])
        for part in parts:
            self.assertIn(part, text)

    def test_wrong_type(self):
        self.user({"gate.read_min_bytes": "big", "gate.quiet_start_reads": 3})
        loaded = self.load()
        self.assertEqual((loaded["values"]["gate.read_min_bytes"], loaded["values"]["gate.quiet_start_reads"]), (50000, 3))
        self.one(loaded, "settings.json", "gate.read_min_bytes", "whole number", "using 50000 (the default)")

    def test_out_of_range(self):
        self.user({"gates.escalation.max_step_ups": 5})
        self.one(self.load(), "gates.escalation.max_step_ups", "from 0 to 1")

    def test_unknown_key(self):
        self.user({"no.such": 1, "gate.quiet_start_reads": 3})
        loaded = self.load()
        self.assertEqual(loaded["values"]["gate.quiet_start_reads"], 3)
        self.one(loaded, "no.such", "not an Orchestra setting", "ignored")

    def test_bad_project_key_falls_back_to_the_users_value(self):
        self.user({"gate.read_min_bytes": 70000})
        self.project_file({"gate.read_min_bytes": -1})
        loaded = self.load()
        self.assertEqual(loaded["values"]["gate.read_min_bytes"], 70000)
        self.one(loaded, "orchestra.json", "using 70000 (your own setting)")

    def test_a_file_that_is_not_json_or_not_an_object_is_skipped_whole(self):
        for bad in ("{not json", "[1]"):
            self.user(bad)
            self.project_file({"gate.quiet_start_reads": 4})
            loaded = self.load()
            self.assertEqual(loaded["values"]["gate.quiet_start_reads"], 4)
            self.one(loaded, "settings.json", "whole file is skipped")

    def test_bad_environment_switch(self):
        loaded = self.load({"ORCHESTRA": "maybe"})
        self.assertTrue(loaded["values"]["enabled"])
        self.one(loaded, "ORCHESTRA", "not on or off")

    def test_three_point_zero_is_three(self):
        self.user({"playbook.max_usd": 3.0})
        loaded = self.load()
        self.assertEqual((loaded["values"]["playbook.max_usd"], loaded["problems"]), (3, []))
        self.assertEqual(cfg.parse_value("playbook.max_usd", "3.0"), 3)
        self.user({"playbook.max_usd": 3.5})
        self.assertTrue(self.load()["problems"])

    def test_writers_still_refuse_and_never_rewrite(self):
        self.user({"gate.read_min_bytes": "big"})
        with self.assertRaises(cfg.SettingsError):
            cfg.save(self.data, self.project, "user", {"display.unit": "usage"}, [])
        self.assertEqual(json.loads((self.data / "settings.json").read_text()), {"gate.read_min_bytes": "big"})

    def test_status_and_page_name_it(self):
        self.user({"no.such": 1})
        self.assertIn("no.such", cfg.describe(self.data, self.project, environ={})["problems"][0])
        self.assertIn("no.such", statusbar.state(self.data, self.project, "s", environ={})["error"])
        ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "orchestra.py"), "--data", str(self.data),
                              "--project", str(self.project), "status"], capture_output=True, text=True)
        self.assertIn("Settings that could not be used", ran.stdout)


class Hooks(Base):
    def hook(self, kind, session="s1", **payload):
        ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), kind], capture_output=True, text=True,
                             input=json.dumps({"session_id": session, "cwd": str(self.project), **payload}),
                             env={**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data),
                                  "CLAUDE_PROJECT_DIR": str(self.project)})
        self.assertEqual((ran.returncode, ran.stderr), (0, ""))
        return json.loads(ran.stdout) if ran.stdout.strip() else {}

    def read(self, session):
        big = self.project / "big.txt"
        big.write_text("x" * 90000)
        return self.hook("pre-read", session, tool_name="Read", tool_input={"file_path": str(big)})

    def test_a_gate_still_blocks_with_one_bad_key_in_each_file(self):
        self.user({"gate.quiet_start_reads": 0, "digest.cache_max_mb": "lots"})
        self.project_file({"no.such": 1})
        self.assertEqual(self.read("s1")["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_told_once_a_session_and_again_when_the_file_changes(self):
        self.user({"no.such": 1})
        first = self.hook("session-start")
        self.assertIn("no.such", first["systemMessage"])
        self.assertIn("no.such", first["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("systemMessage", self.hook("user-prompt"))
        self.assertIn("no.such", self.hook("user-prompt", "s2")["systemMessage"])
        self.user({"no.such": 12345})
        self.assertIn("no.such", self.hook("user-prompt")["systemMessage"])

    def test_a_hook_that_fails_says_so_once(self):
        (self.data / "sessions").write_text("a file where a folder is needed")
        self.user({"gate.quiet_start_reads": 0})
        self.assertIn("did not run", self.read("s1")["systemMessage"])
        self.assertNotIn("systemMessage", self.read("s1"))


class PaidRuns(Base):
    def test_a_bad_limit_refuses_the_run_and_names_it(self):
        for bad in ({"playbook.max_usd": "5"}, {"gates.budget.cap_usd": -1}, {"playbook": {"max_usd": 3}}):
            self.user(bad)
            refusal = cfg.spend_refusal(self.load()["problems"])
            self.assertIn(next(iter(bad)), refusal)
        with self.assertRaises(packs.PackError) as raised:
            packs.start(self.data, "x:y", self.data / "none.json", "", "")
        self.assertIn("spending limit", str(raised.exception))
        self.assertFalse((self.data / "playbook").exists())

    def test_another_bad_setting_does_not(self):
        self.user({"gate.read_min_bytes": "big"})
        self.assertIsNone(cfg.spend_refusal(self.load()["problems"]))

    def test_the_command_line_refuses_unless_given_a_limit(self):
        self.user({"playbook.max_usd": "5"})
        base = [sys.executable, str(ROOT / "scripts" / "orchestra.py"), "--data", str(self.data),
                "--project", str(self.project)]
        env = {**os.environ, "ORCHESTRA_CLAUDE_BIN": "/usr/bin/false"}
        for command in ("build-start", "playbook-start"):
            ran = subprocess.run(base + [command, "--session", "s", "--", "x"], capture_output=True, text=True,
                                 cwd=self.project, env=env)
            self.assertIn("could not start: a spending limit", ran.stdout, command)
        ran = subprocess.run(base + ["build-start", "--session", "s", "--max-usd", "1", "x"], capture_output=True,
                             text=True, cwd=self.project, env=env)
        self.assertNotIn("spending limit", ran.stdout)


if __name__ == "__main__":
    unittest.main()
