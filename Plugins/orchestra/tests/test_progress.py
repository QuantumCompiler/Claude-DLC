"""The progress box of a Conductor and a Lead: the items, the brief's rule and the reminder."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from test_nest import ROOT, TASK, WORDS, NestCase
from orchestra_core import progress

DESKTOP = {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}


def job(number, state="todo", drafters=(), **more):
    return {"id": f"j{number}", "state": state, "batch": 1, "drafters": list(drafters), **more}


class ItemsTest(unittest.TestCase):
    def test_a_lead_names_its_drafter_and_a_conductor_the_lead(self):
        jobs = [job(1, "running", [{"state": "open", "area": "/a", "short": "p-j1-d1"}], lead_short="p-lead",
                    ticket="77"), job(2, lead_short="p-lead")]
        self.assertEqual(progress.items(jobs, False), [
            {"content": "77: being written", "status": "in_progress", "session": "p-j1-d1"},
            {"content": "j2: waiting", "status": "pending"}])
        self.assertEqual([item["session"] for item in progress.items(jobs, True)], ["p-lead", "p-lead"])

    def test_at_most_twelve_lines_and_one_in_progress(self):
        jobs = [job(n, "done", done_at=100) for n in range(5)] + [job(n) for n in range(5, 25)]
        found = progress.items(jobs, False, now=200)
        self.assertEqual(len(found), progress.MOST_LINES)
        self.assertEqual([item["status"] for item in found].count("in_progress"), 1)
        self.assertEqual(found[0], {"content": "Done: 5 jobs", "status": "completed"})
        self.assertTrue(found[-1]["content"].startswith("Then: "), found[-1])

    def test_only_jobs_finished_within_a_day_are_counted(self):
        accepted = [{"state": "accepted", "accepted_at": progress.DAY}]
        jobs = [job(1, "done", accepted), job(2, "done", done_at=5), job(3, "done"), job(4)]
        found = progress.items(jobs, False, now=progress.DAY + 10)
        self.assertEqual([item["content"] for item in found], ["j1: done", "j4: waiting"])

    def test_a_session_with_no_short_name_gets_a_placeholder(self):
        running = job(1, "running", [{"state": "open", "area": "/a", "session": "local_d"}], lead="local_l")
        self.assertEqual(progress.items([running], False)[0]["session"], "<short name of local_d>")
        self.assertEqual(progress.items([running], True)[0]["session"], "<short name of local_l>")
        running["drafters"][0]["short"] = "p-j1-d1"
        self.assertEqual(progress.items([running], False)[0]["session"], "p-j1-d1")


class BoxCase(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")


class NestProgressTest(BoxCase):
    def test_the_starts_print_a_name_and_the_items_use_it(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "boss"}):
            self.assertEqual(self.brief("j1")["name"], "foundry-lead")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "boss"}):
            self.assertEqual(json.loads(self.ok("progress", "--plugin", "foundry"))[0]["session"], "foundry-lead")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "lead-cli"}):
            self.assertEqual(self.draft()["name"], "foundry-j1-d1")
            self.assertEqual(json.loads(self.ok("progress", "--plugin", "foundry")), [
                {"content": "77: Drafter starting", "status": "in_progress", "session": "foundry-j1-d1"}])

    def test_every_plugins_lead_brief_carries_the_rule(self):
        briefed = 0
        for folder in sorted(path for path in ROOT.parent.iterdir() if path.is_dir()):
            path = self.base / "jobs.json"
            path.write_text(json.dumps({"jobs": [{"id": f"job-{folder.name}", "task": TASK, "activity": "implement",
                                                  "done": "tests pass"}], "user_words": WORDS}))
            code, out = self.nest("lead-brief", "--plugin", folder.name, "--jobs", str(path))
            if "is not a known activity" in out:
                continue  # not a plugin the nest accepts
            self.assertEqual(code, 0, out)
            self.assertIn(progress.BRIEF, json.loads(out)["prompt"], folder.name)
            briefed += 1
        self.assertGreaterEqual(briefed, 1)  # which names the nest accepts depends on what it knows

    def test_the_shared_rules_say_it(self):
        rules = (ROOT / "skills" / "conduct" / "references" / "nest.md").read_text(encoding="utf-8")
        skill = (ROOT / "skills" / "conduct" / "SKILL.md").read_text(encoding="utf-8")
        for part in ("## The progress box", "At most 12 lines", "Exactly one is `in_progress`", "`session`",
                     "one status line per ticket in work", "`wrap_up`"):
            self.assertIn(part, rules)
        for part in ("The progress box", "one status line per ticket in work"):
            self.assertIn(part, skill)


class ReminderTest(BoxCase):
    def setUp(self):
        super().setUp()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "boss"}):
            self.brief("j1", "j2")
        progress.loaded(self.data, "boss")

    def test_a_session_not_known_to_record_lists_is_left_alone(self):
        for path in (self.data / "nest" / "plans").glob("*.json"):
            path.unlink()
        self.assertIsNone(self.reminder())
        self.used(progress.WRAP_UP, {})
        self.assertIsNotNone(self.reminder())

    def test_it_is_not_repeated_until_a_stage_changes(self):
        self.assertIsNotNone(self.reminder())
        self.assertIsNone(self.reminder())
        self.draft()
        self.assertIsNotNone(self.reminder())
        self.assertIsNone(self.reminder())

    def reminder(self, session="boss", environ=DESKTOP):
        return progress.reminder(self.data, self.repo, {"session_id": session}, environ)

    def used(self, tool, tool_input, session="boss"):
        progress.sent(self.data, self.repo, {"session_id": session, "tool_name": tool, "tool_input": tool_input})

    def test_up_to_date_until_a_stage_changes_or_the_list_is_ticked_off(self):
        self.assertIn('"77: waiting"', self.reminder())
        self.used(progress.TOOL, {"items": [{"content": "x", "status": "in_progress"}]})
        self.assertIsNone(self.reminder())
        self.used(progress.TOOL, {"advance": True})
        self.assertIsNone(self.reminder())
        self.used(progress.WRAP_UP, {})
        self.assertIsNone(self.reminder())  # already reminded of these stages before the list was sent
        self.used(progress.TOOL, {"items": [{}]})
        self.draft()
        self.assertIn("Drafter starting", self.reminder())

    def test_silent_outside_the_desktop_app_for_others_and_when_it_cannot_read(self):
        self.assertIsNone(self.reminder(environ={"CLAUDE_CODE_ENTRYPOINT": "cli"}))
        self.assertIsNone(self.reminder(environ={}))
        self.assertIsNone(self.reminder(session="someone-else"))
        self.jobs_file().write_text("{oops\n")
        self.assertIsNone(self.reminder())

    def test_the_hook_adds_context_and_blocks_nothing(self):
        ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), "user-prompt"], check=True,
                             input=json.dumps({"session_id": "boss", "prompt": "go on", "cwd": str(self.repo)}),
                             capture_output=True, text=True,
                             env={**os.environ, **DESKTOP, "CLAUDE_PLUGIN_DATA": str(self.data),
                                  "CLAUDE_PROJECT_DIR": str(self.repo)})
        out = json.loads(ran.stdout)
        self.assertNotIn("decision", out)
        self.assertIn("progress box", out["hookSpecificOutput"]["additionalContext"])

    def test_the_list_tools_reach_the_hook(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PostToolUse"]
        matchers = [entry["matcher"] for entry in hooks if "post-plan" in entry["hooks"][0]["args"]]
        self.assertEqual(matchers, [f"{progress.TOOL}|{progress.WRAP_UP}"])


if __name__ == "__main__":
    unittest.main()
