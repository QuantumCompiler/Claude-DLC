"""The conductor's rules and brief (/orchestra:conduct)."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestra  # noqa: E402
from orchestra_core import conduct  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class ConductTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.project = Path(self.tmp.name) / "project"
        self.data.mkdir()
        self.project.mkdir()

    def run_cli(self, environ=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ORCHESTRA": "", **(environ or {})}), contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.project), "conduct"])
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_defaults(self):
        text = self.run_cli()
        self.assertIn("One nested session per release", text)
        self.assertIn("'v{major}.{minor}.{patch}'", text)
        self.assertIn("never call archive_session or delete_session", text)
        self.assertIn("You do no work yourself", text)

    def test_settings_change_the_rules(self):
        cfg.save(self.data, self.project, "project", {
            "conduct.unit": "ticket", "conduct.title_pattern": "{key}",
            "conduct.keep_finished": "off", "conduct.conductor_does_no_work": "off"}, [])
        text = self.run_cli()
        self.assertIn("One nested session per ticket", text)
        self.assertIn("'{key}'", text)
        self.assertIn("you may archive it", text)
        self.assertNotIn("never call archive_session", text)
        self.assertNotIn("You do no work yourself", text)
        self.assertIn("You are the session for one ticket", text)

    def test_brief(self):
        text = conduct.brief("epic")
        self.assertNotIn("{unit}", text)
        for needed in ("<TITLE>", "<TASK>", "Start no sessions", "including fixes it needs in other repositories",
                       "Stop when this epic is done"):
            self.assertIn(needed, text)

    def test_standing_permissions_are_off_until_turned_on(self):
        text = self.run_cli()
        self.assertIn("No standing permission to merge", text)
        self.assertIn("No standing permission to start the next release", text)
        self.assertIn("Never merge until the conductor sends you the user's yes", text)
        cfg.save(self.data, self.project, "user", {
            "conduct.merge_without_asking": "on", "conduct.start_next_without_asking": "on"}, [])
        text = self.run_cli()
        self.assertIn("You may merge your own release's pull request", text)
        self.assertIn("Standing permission to start the next release", text)

    def test_questions_go_through_the_conductor(self):
        self.assertIn("Never ask the user yourself", conduct.brief("release"))
        self.assertNotIn("{merge}", conduct.brief("release"))
        self.assertIn("AskUserQuestion", (ROOT / "skills" / "conduct" / "SKILL.md").read_text())

    def test_off(self):
        self.assertIn("Orchestra is off", self.run_cli({"ORCHESTRA": "off"}))

    def test_skill_is_model_invocable(self):
        front = (ROOT / "skills" / "conduct" / "SKILL.md").read_text().split("\n---\n", 1)[0]
        self.assertIn("name: conduct", front)
        self.assertNotIn("disable-model-invocation", front)


if __name__ == "__main__":
    unittest.main()
