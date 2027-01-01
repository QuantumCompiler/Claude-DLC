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
import confirm_yes  # noqa: E402
import orchestra  # noqa: E402
from orchestra_core import conduct, release_pr  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class ConductTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.project = Path(self.tmp.name) / "project"
        self.data.mkdir()
        self.project.mkdir()
        yes = confirm_yes.yes()
        yes.start()
        self.addCleanup(yes.stop)
        # most tests here are about the rules with nesting off; NestedTest covers the default
        cfg.save(self.data, self.project, "user", {"nest.enabled": "off"}, [])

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

    def test_a_project_files_standing_permissions_wait_for_the_users_yes(self):
        keys = ["conduct.merge_without_asking", "conduct.start_next_without_asking"]
        cfg.save(self.data, self.project, "project", {key: "on" for key in keys}, [])
        text = self.run_cli()
        self.assertIn("No standing permission to merge", text)
        self.assertIn("No standing permission to start the next release", text)
        self.assertIn("Never merge until the conductor sends you the user's yes", text)
        for key in keys:
            self.assertIn(f"{cfg.project_key(self.project)}:{key}", text)
        values = cfg.load(self.data, self.project, environ={})["values"]
        self.assertIn("ask the user before each merge", "\n".join(release_pr.brief_lines(values, self.project)))
        cfg.accept_overrides(self.data, self.project, keys)
        text = self.run_cli()
        self.assertIn("You may merge your own release's pull request", text)
        self.assertIn("Standing permission to start the next release", text)
        self.assertNotIn("this project's settings file turns it on", text)
        values = cfg.load(self.data, self.project, environ={})["values"]
        self.assertIn("without asking is on", "\n".join(release_pr.brief_lines(values, self.project)))

    def test_a_projects_routine_gives_no_standing_permission(self):
        routine = {"name": "r", "unit": "release", "source": "project", "merge_without_asking": True,
                   "start_next_without_asking": True}
        off = {**cfg.load_defaults(), "nest.enabled": False}
        text = conduct.rules(off, routine)
        self.assertIn("No standing permission to merge", text)
        self.assertIn("No standing permission to start the next release", text)
        self.assertIn("conduct.merge_without_asking: this project's routine turns it on", text)
        self.assertIn("You may merge your own", conduct.rules(off, {**routine, "source": "yours"}))
        given = conduct.rules({**off, "conduct.merge_without_asking": True}, routine)
        self.assertIn("You may merge your own", given)
        self.assertNotIn("conduct.merge_without_asking: this project's routine", given)

    def test_questions_go_through_the_conductor(self):
        self.assertIn("Never ask the user yourself", conduct.brief("release"))
        self.assertNotIn("{merge}", conduct.brief("release"))
        self.assertIn("AskUserQuestion", (ROOT / "skills" / "conduct" / "SKILL.md").read_text())

    def test_routine_lines_for_units_and_standing(self):
        routine = {"name": "r", "unit": "project", "build_routine": "main",
                   "units": [{"name": "A", "title": "Alpha", "build_routine": "own"}, {"name": "B"}],
                   "standing": [{"name": "Room", "covers": "Everything else."}]}
        text = "\n".join(conduct.routine_lines(routine, "verify-cmd", None))
        self.assertIn("--routine main", text)
        self.assertIn("uses that one instead", text)
        self.assertIn("title its session 'Alpha'; put foundry:implement --routine own in that session's <TASK>", text)
        self.assertIn("Project 'B': title its session by the pattern", text)
        self.assertIn("Standing session 'Room' is not a project. It covers: Everything else.", text)
        plain = "\n".join(conduct.routine_lines({"name": "r", "unit": "project", "build_routine": "main"}, "", None))
        self.assertNotIn("uses that one instead", plain)

    def test_units_text(self):
        routine = {"name": "r", "unit": "project", "build_routine": "main",
                   "units": [{"name": "A", "folder": "a", "build_routine": "own"}, {"name": "B"}],
                   "standing": [{"name": "Room", "covers": "Else"}]}
        text = conduct.units_text(routine)
        self.assertIn("A: folder a; title (by the pattern); implementation routine own", text)
        self.assertIn("B: folder -; title (by the pattern); implementation routine main", text)
        self.assertIn("Room: covers Else", text)
        self.assertIn("implementation routine none", conduct.units_text({"name": "r", "unit": "p", "units": [{"name": "C"}]}))

    def test_branch_rule(self):
        plain = conduct.brief("release")
        self.assertNotIn("{branch}", plain)
        self.assertNotIn("Name the branch", plain)
        self.assertNotIn("\n\n- ", plain)
        text = conduct.brief("release", branch_rule="Use <plugin>/<kind>/<name>.")
        self.assertNotIn("{branch}", text)
        self.assertIn("- Name the branch you push or open a pull request from by this rule: Use <plugin>/<kind>/<name>. "
                      "Rename or create it before the first push (a branch your host made, such as claude/..., is not "
                      "pushed under that name). Branches already open keep their names.\n- Report what was done", text)
        routine = {"name": "r", "unit": "release", "branch_rule": "Use <plugin>/<kind>/<name>."}
        self.assertIn("Each brief tells its session how to name the branch", "\n".join(conduct.routine_lines(routine, "", None)))
        off = {**cfg.load_defaults(), "nest.enabled": False}
        self.assertIn("Name the branch you push", conduct.rules(off, routine))
        self.assertNotIn("Name the branch", conduct.rules(off, {"name": "r", "unit": "release"}))
        self.assertIn("how to name the branch its Lead pushes: Use", conduct.rules(cfg.load_defaults(), routine))

    def test_off(self):
        self.assertIn("Orchestra is off", self.run_cli({"ORCHESTRA": "off"}))

    def test_skill_is_model_invocable(self):
        front = (ROOT / "skills" / "conduct" / "SKILL.md").read_text().split("\n---\n", 1)[0]
        self.assertIn("name: conduct", front)
        self.assertNotIn("disable-model-invocation", front)


class NestedTest(unittest.TestCase):
    def test_nesting_is_the_default_and_a_project_can_turn_it_off_without_a_yes(self):
        self.assertIs(cfg.load_defaults()["nest.enabled"], True)
        with tempfile.TemporaryDirectory() as tmp:
            data, project = Path(tmp) / "data", Path(tmp) / "project"
            data.mkdir()
            (project / ".claude").mkdir(parents=True)
            (project / ".claude" / "orchestra.json").write_text('{"nest.enabled": false}')
            loaded = cfg.load(data, project, environ={})
            self.assertIs(loaded["values"]["nest.enabled"], False)
            self.assertNotIn("nest.enabled", loaded["pending"])

    def test_the_rules_send_all_work_to_leads(self):
        text = conduct.rules(cfg.load_defaults())
        for needed in ("Every piece of work you hand out goes to a Lead", "one-off jobs too", "nest lead-brief",
                       "nest.md"):
            self.assertIn(needed, text)
        for gone in ("One nested session per", "Brief for each nested session", "[orchestra: conductor-started",
                     "by the pattern"):
            self.assertNotIn(gone, text)

    def test_a_unit_skill_runs_in_the_lead(self):
        routine = {"name": "r", "unit": "release", "unit_skill": "/ship", "build_routine": "main"}
        text = conduct.rules(cfg.load_defaults(), routine)
        for needed in ("Each release's session is its Lead", "review gate", "Drafters only edit files (they have no shell)",
                       "Each release's Lead runs /ship first"):
            self.assertIn(needed, text)
        self.assertNotIn("<TASK>", text)


if __name__ == "__main__":
    unittest.main()
