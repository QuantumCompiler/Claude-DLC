"""Set a ticket aside and carry on to the end of the release (orchestra_core/aside.py): the criteria of ticket 132."""

import contextlib
import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from test_nest import TASK, WORDS, NestCase, cfg, gates, git, orchestra
from orchestra_core import aside, autonomous, nest


class AsideCase(NestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.base / "claude")})
        patch.start()
        self.addCleanup(patch.stop)

    def mode(self, on=True, stops=("merging",), project=None):
        autonomous._write(self.data, project or self.repo, autonomous.State(on=on, stops=stops), "terminal", "")

    def set_aside(self, ticket, reason="waits", project=None):
        return aside.add(self.data, project or self.repo, {"ticket": ticket, "reason": reason, "needs": "an answer",
                                                          "branch": "b"}, {})

    def auto(self, *args, agent=False):
        out = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(out):
            for name in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID"):
                os.environ.pop(name, None)
            if agent:
                os.environ["CLAUDECODE"] = "1"
            code = orchestra.main(["--data", str(self.data), "--project", str(self.repo), "autonomous", *args])
        return code, out.getvalue()

    def three_jobs(self):
        folder = self.repo / "docs" / "queue" / "tickets"
        folder.mkdir(parents=True)
        for number, blocked in (("77", ""), ("78", "77"), ("79", "")):
            (folder / f"{number}.md").write_text(f"---\nnumber: {number}\nblocked_by: [{blocked}]\n---\n")
        path = self.base / "jobs.json"
        path.write_text(json.dumps({"jobs": [{"id": i, "task": TASK, "ticket": t, "activity": "implement",
                                              "done": "tests pass"} for i, t in
                                             (("j1", "77"), ("j2", "78"), ("j3", "79"))],
                                    "user_words": WORDS, "permissions": []}))
        return json.loads(self.ok("lead-brief", "--plugin", "foundry", "--jobs", str(path)))

    def next_job(self):
        return json.loads(self.ok("next", "--plugin", "foundry"))["id"]

    def job_record(self):
        return json.loads(self.jobs_file().read_text().splitlines()[0])


class CarryOn(AsideCase):
    def test_a_set_aside_ticket_and_what_depends_on_it_wait_and_the_others_go_on(self):
        self.mode()
        self.three_jobs()
        self.assertEqual(self.next_job(), "j1")
        self.set_aside("77", "check-failing")
        self.assertEqual(self.next_job(), "j3")
        self.set_aside("79", "over-scope")
        out = self.refused("next", "--plugin", "foundry")
        self.assertIn("Not taken: j2, waits for ticket 77", out)
        self.assertIn("autonomous report", out)
        self.assertTrue(aside.clear(self.data, self.repo, "77"))
        self.assertEqual(self.next_job(), "j1")

    def test_with_the_mode_off_next_is_as_before(self):
        self.mode()
        self.three_jobs()
        self.set_aside("77")
        self.mode(on=False)
        self.assertEqual(self.next_job(), "j1")

    def test_where_nest_stops_it_says_to_set_aside_and_the_limit_stays(self):
        self.mode()
        self.brief("j1")
        self.prepared(check="false")
        self.ok(*self.job("diff"))
        self.ok(*self.job("check"))
        self.assertIn("set the ticket aside", self.ok(*self.job("check")))
        out = self.ok(*self.job("round", "j1", "--findings", "a"))
        self.assertIn("Stop: ask the Conductor (two failed checks in a row)", out)
        self.assertIn("reason check-failing", out)

    def never_runs(self, command):
        self.brief("j1")
        self.prepared(check=command)
        self.ok(*self.job("diff"))
        for _ in range(3):
            self.assertIn("did not run", self.refused(*self.job("check")))
        self.assertEqual(self.job_record().get("failed_checks", 0), 0)
        self.assertNotIn("result", self.job_record()["drafters"][-1])
        self.assertIn("not a pass", self.refused(*self.job("accept")))

    def test_exit_75_is_a_check_that_never_ran_not_a_failed_one(self):
        self.never_runs("exit 75")

    def test_no_resource_slot_is_a_check_that_never_ran_not_a_failed_one(self):
        self.never_runs("echo 'error: no resource slot: load is 2.00 per core'; exit 1")

    def test_the_slot_words_earlier_in_a_failed_run_still_count(self):
        self.assertFalse(nest._never_ran(["no resource slot: load", "FAILED (failures=1)"], 1))
        self.assertFalse(nest._never_ran(["no resource slot: load"], 0))

    def test_a_set_aside_drafter_keeps_its_worktree(self):
        self.mode()
        self.brief("j1")
        self.prepared()
        self.set_aside("77")
        self.ok(*self.job("drop"))
        out = self.ok("drafters", "--plugin", "foundry")
        self.assertEqual(json.loads(out.splitlines()[0]), [])
        self.assertIn("its ticket is set aside", out)

    def test_at_the_merging_stop_the_pull_request_comes_first_then_the_report_lists_it(self):
        self.mode()
        self.brief("j1")
        self.prepared()
        self.passed()
        out = self.ok(*self.job("accept", "j1", "--pr", "12"))
        self.assertIn("open the pull request", out)
        self.assertIn("merge-waits", out)
        self.assertIn("- 77 (foundry, PR 12)", aside.report(self.data, self.repo))


class Waiting(AsideCase):
    def test_what_waits_is_listed_over_all_projects_and_sessions(self):
        other = self.base / "other"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        self.mode()
        self.mode(project=other)
        self.set_aside("1")
        aside.add(self.data, other, {"ticket": "#2", "reason": "merge-waits", "needs": "merge it", "pr": "4"},
                  {"CLAUDE_CODE_SESSION_ID": "s9"})
        self.assertEqual({(one["ticket"], one["reason"]) for one in aside.waiting(self.data)},
                         {("1", "waits"), ("2", "merge-waits")})
        code, out = self.auto("waiting")
        self.assertEqual(code, 0, out)
        self.assertIn("merge it", out)

    def test_the_command_adds_lists_and_clears_and_only_in_the_mode(self):
        path = self.base / "aside.json"
        path.write_text(json.dumps({"ticket": "5", "reason": "no-rounds", "needs": "a look"}))
        self.assertEqual(self.auto("aside", "add", "--file", str(path))[0], 1)
        self.mode()
        self.assertEqual(self.auto("aside", "add", "--file", str(path), agent=True)[0], 0)
        self.assertIn("no fix rounds left", self.auto("aside", "list")[1])
        self.assertEqual(self.auto("aside", "clear", "--name", "5")[0], 0)
        self.assertIn("Nothing is set aside", self.auto("aside", "list")[1])

    def test_setting_aside_records_no_yes(self):
        self.mode()
        before = (self.data / "approvals" / "log.jsonl").read_text()
        self.set_aside("1", "merge-waits")
        self.assertEqual((self.data / "approvals" / "log.jsonl").read_text(), before)


class Rules(AsideCase):
    """Criteria a brief can only state: they are tested as text."""

    def test_a_lead_is_told_the_run_rules_only_while_the_mode_is_on(self):
        self.assertNotIn("the run goes to the end", self.brief("j1")["prompt"])
        self.assertEqual(autonomous.choice_rule(self.data, self.repo), "")
        self.mode()
        rule = autonomous.choice_rule(self.data, self.repo)
        for words in ("Take the next ready ticket without asking", "is set aside, not stopped on",
                      "depends on a set-aside one waits", "get the pull request ready first",
                      "ask the user for that one start, once", "does not resume until the user says go",
                      "give one report", "until the user starts another release"):
            with self.subTest(words):
                self.assertIn(words, rule)

    def test_a_refused_start_has_no_quiet_fallback(self):
        self.mode()
        self.assertIn("do not switch to another way of working", self.ok("fallback"))

    def test_a_gates_question_says_to_set_aside_only_in_the_mode(self):
        decision = gates.Decision("ask", "a merge", "conductor", ["go"], "mr", "0123456789")

        def said():
            ctx = SimpleNamespace(settings=cfg.load(self.data, self.repo)["values"], nested=False)
            return gates.deny_reason(decision, ctx)

        self.assertNotIn("set the ticket aside", said())
        self.mode()
        self.assertIn("set the ticket aside", said())


class Report(AsideCase):
    def test_the_report_has_done_set_aside_cost_and_unread_choices(self):
        self.mode()
        given = {"chosen": "tabs", "others": ["spaces"], "why": "the file has them", "ticket": "3"}
        autonomous.add_choice(self.data, self.repo, given, {})
        self.set_aside("4")
        out = self.auto("report")[1]
        for words in ("Done:", "Set aside:", "ticket 4", "Cost:", "Choices not yet read:", "tabs"):
            self.assertIn(words, out)

    def test_only_the_user_marks_choices_read(self):
        self.mode()
        given = {"chosen": "a", "others": ["b"], "why": "c", "ticket": "3"}
        autonomous.add_choice(self.data, self.repo, given, {})
        self.assertEqual(self.auto("choice", "read", agent=True)[0], 1)
        self.assertEqual(len(autonomous.unread_choices(self.data, self.repo)), 1)
        autonomous.mark_choices_read(self.data, self.repo)
        self.assertEqual(autonomous.unread_choices(self.data, self.repo), [])
        autonomous.add_choice(self.data, self.repo, {**given, "chosen": "d"}, {})
        self.assertEqual([one["chosen"] for one in autonomous.unread_choices(self.data, self.repo)], ["d"])


if __name__ == "__main__":
    unittest.main()
