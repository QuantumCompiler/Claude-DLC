"""The record of choices agents decide in Autonomous Mode, and the rule about them: the criteria of ticket 131."""

import contextlib
import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from test_autonomous import SESSION_VARS, Case, approvals, autonomous, cfg, gates, orchestra
from orchestra_core import conduct, nest

CHOICE = {"chosen": "a tab bar", "others": ["a side bar", "a menu"], "why": "the app has four places", "ticket": "12"}
RULE = "Autonomous Mode is on for this project. Choices:"


class ChoiceCase(Case):
    def add(self, given=None, project=None):
        path = self.base / "choice.json"
        path.write_text(json.dumps(CHOICE if given is None else given))
        out = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(out):
            for name in SESSION_VARS:
                os.environ.pop(name, None)
            os.environ.update({"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_CODE_HOST_SESSION_ID": "local_1"})
            code = orchestra.main(["--data", str(self.data), "--project", str(project or self.repo), "autonomous",
                                   "choice", "add", "--file", str(path)])
        return code, out.getvalue()

    def nest(self, **args):
        return nest.Nest(SimpleNamespace(**args), self.data, self.values(), self.repo)

    def lead_brief(self):
        jobs = [{"id": "a", "state": "todo", "task": "do it", "activity": "fix", "done": "it is done", "batch": 1,
                 "drafters": []}]
        one = self.nest(plugin="orchestra")
        return one._brief(one.store(), jobs, "please", [])

    def conducted(self, nesting):
        self.save(**{"nest.enabled": "true" if nesting else "false"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(orchestra.main(["--data", str(self.data), "--project", str(self.repo), "conduct"]), 0)
        return out.getvalue()


class Entries(ChoiceCase):
    def test_an_entry_holds_the_choice_the_other_options_why_and_the_ticket(self):
        self.terminal("on")
        code, out = self.add()
        self.assertEqual(code, 0, out)
        [one] = autonomous.choices(self.data, self.repo)
        self.assertEqual(sorted(one), sorted(autonomous.CHOICE_KEYS))
        self.assertEqual({k: one[k] for k in CHOICE}, CHOICE)
        self.assertEqual((one["session"], one["app_session"], one["project"]), ("s1", "local_1", str(self.repo)))
        self.assertTrue(one["t"])
        listed = self.terminal("choice", "list")
        for words in ("a tab bar", "a side bar", "the app has four places", "ticket 12"):
            self.assertIn(words, listed)

    def test_an_entry_that_lacks_a_part_is_not_added(self):
        self.terminal("on")
        for key in CHOICE:
            with self.subTest(key):
                code, out = self.add({k: v for k, v in CHOICE.items() if k != key})
                self.assertEqual(code, 1, out)
        self.assertEqual(autonomous.choices(self.data, self.repo), [])

    def test_entries_are_only_added_to_and_each_project_has_its_own(self):
        other = self.make_repo("other")
        self.terminal("on")
        self.terminal("on", project=other)
        self.add()
        self.add({**CHOICE, "chosen": "a menu", "others": ["a tab bar"]})
        self.add({**CHOICE, "ticket": "13"}, project=other)
        self.assertEqual([c["chosen"] for c in autonomous.choices(self.data, self.repo)], ["a tab bar", "a menu"])
        self.assertEqual([c["ticket"] for c in autonomous.choices(self.data, other)], ["13"])
        self.assertEqual(len(autonomous.choices(self.data)), 3)

    def test_kept_in_the_data_folder_under_the_record_orchestra_protects(self):
        self.terminal("on")
        before = sorted(str(p) for p in self.repo.rglob("*") if ".git" not in p.parts)
        self.add()
        self.assertEqual(sorted(str(p) for p in self.repo.rglob("*") if ".git" not in p.parts), before)
        log = self.data / "approvals" / "log.jsonl"
        self.assertEqual(approvals.read(self.data)[-1]["kind"], "choice")
        event = {"tool": "Write", "input": {"file_path": str(log), "content": ""}}
        self.assertEqual(gates.check(event, self.ctx()).action, "deny")

    def test_a_record_set_aside_still_shows_its_choices(self):
        self.terminal("on")
        self.add()
        log = self.data / "approvals" / "log.jsonl"
        log.write_text(log.read_text() + "not a line of the record\n")
        approvals.read(self.data)  # sets the broken file aside
        self.assertEqual([c["chosen"] for c in autonomous.choices(self.data, self.repo)], ["a tab bar"])


class Rule(ChoiceCase):
    CLEAR = ("you would have marked one option recommended", "the others have no lasting cost")

    def test_a_lead_is_told_the_rule(self):
        self.terminal("on")
        brief = self.lead_brief()
        for words in (RULE, *self.CLEAR, "autonomous choice add --file"):
            self.assertIn(words, brief)

    def test_a_lead_given_more_jobs_is_told_the_rule(self):
        self.terminal("on")
        jobs = self.base / "jobs.json"
        jobs.write_text(json.dumps({"jobs": [{"id": "b", "task": "t", "activity": "fix", "done": "d", "name": "B"}],
                                    "user_words": "please"}))
        one = self.nest(plugin="orchestra", jobs_file=str(jobs))
        one.store().save([{"id": "a", "state": "done", "batch": 1, "drafters": []}])
        out = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(out):
            for name in (*SESSION_VARS, "CLAUDE_CODE_HOST_SESSION_ID"):
                os.environ.pop(name, None)
            self.assertEqual(one.add_jobs(), 0)
        self.assertIn(RULE, out.getvalue())

    def test_a_conductor_and_a_conducted_session_are_told_the_rule(self):
        self.terminal("on")
        self.assertEqual(self.conducted(nesting=True).count(RULE), 1)
        said = self.conducted(nesting=False)
        self.assertEqual(said.count(RULE), 2)  # the conductor's rules, and the brief it sends
        self.assertIn(RULE, said.split("Brief for each nested session")[1])

    def test_a_choice_with_no_clear_best_or_that_changes_saved_data_goes_to_the_user(self):
        self.terminal("on")
        self.assertIn("A choice with no clear best answer, or one that changes people's saved data, goes to the user",
                      self.lead_brief())

    def test_a_reversed_choice_is_new_work(self):
        self.terminal("on")
        self.assertIn("by sending you the words. That is new work (a new pull request if the first was merged), not "
                      "an undo.", self.lead_brief())

    def test_a_choice_is_never_a_yes_to_a_gate(self):
        self.terminal("on")
        self.assertIn("A choice is never a yes to a gate", self.lead_brief())
        self.add()
        self.assertEqual(approvals.open_grants(approvals.read(self.data)), [])
        self.assertEqual(self.gate("destructive", "git reset --hard"), "ask")


class OutsideTheMode(ChoiceCase):
    def test_nothing_is_added_and_the_command_says_to_ask(self):
        for _ in range(2):  # never on, then turned off
            code, out = self.add()
            self.assertEqual(code, 1, out)
            self.assertIn("ask them", out)
            self.assertEqual(autonomous.choices(self.data, self.repo), [])
            self.terminal("on")
            self.terminal("off")

    def test_the_briefs_are_as_before(self):
        before = (self.lead_brief(), self.conducted(nesting=True), self.conducted(nesting=False))
        self.terminal("on")
        self.terminal("off")
        self.assertEqual((self.lead_brief(), self.conducted(nesting=True), self.conducted(nesting=False)), before)
        for said in before:
            self.assertNotIn("Autonomous Mode", said)

    def test_the_questions_gate_is_unchanged(self):
        def questions():
            values = self.values()
            return {k: v for k, v in values.items() if k.startswith("gates.question.")}

        saved = questions()
        self.terminal("on")
        self.assertEqual(questions(), saved)
        self.assertEqual(saved["gates.question.mode"], cfg.load_defaults()["gates.question.mode"])
        self.assertEqual(gates.evaluate("question", {"tool": "AskUserQuestion", "input": {}}, self.ctx()).action,
                         "allow")


if __name__ == "__main__":
    unittest.main()
