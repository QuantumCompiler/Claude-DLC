"""Spare Drafters: started on a Lead's first turn with no job, and handed one later (`orchestra.py nest spare`)."""

import json
import os
import subprocess
import sys
import unittest

from test_nest import ROOT, TASK, WORDS, git, nest_tree
from test_nest_add_jobs import add
from test_nest_handover import HandOverCase

SPARE_APP = "local_44444444-4444-4444-4444-444444444444"
SPARE = "spare-foundry-1"
LEAD = {"CLAUDE_CODE_SESSION_ID": "lead-cli"}


class SpareCase(HandOverCase):
    def record(self, cwd, session="s2"):
        """The app's own file for the spare's session."""
        (self.app / f"{SPARE_APP}.json").write_text(json.dumps({"cliSessionId": session, "cwd": str(cwd)}))

    def start_spare(self, under="lead"):
        return ("started", "--plugin", "foundry", "--job", SPARE, "--session-id", SPARE_APP, "--nested-under", under,
                "--lead", "lead")

    def spare(self, cwd=None):
        """A started spare: in a worktree of its own, or in `cwd`."""
        made = json.loads(self.ok("spare", "--plugin", "foundry", "--from", "main"))
        if cwd is None:
            self.add_tree(made, "s2")
            cwd = self.tree
        self.record(cwd)
        self.mark(made["prompt"], "s2", cwd)
        self.ok(*self.start_spare())
        return made

    def give(self, job="j2", area="docs", *more, branch=None):
        return ("hand-over", "--plugin", "foundry", "--job", job, "--session-id", SPARE_APP, "--area", area, "--from",
                "main", "--branch", branch or self.branch, "--check", "true", *more)

    def spare_mark(self):
        return json.loads((self.data / "drafters" / "s2.json").read_text())

    def spares_file(self):
        return self.jobs_file().with_name("spares.jsonl")

    def edit(self, path, session="s2", mode="acceptEdits"):
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "drafter_gate.py"), "pre-tool"], check=True,
                              input=json.dumps({"session_id": session, "tool_name": "Edit", "permission_mode": mode,
                                                "tool_input": {"file_path": str(path)}}),
                              capture_output=True, text=True,
                              env={**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data)})
        return "deny" if '"deny"' in done.stdout else "pass"

    def not_given(self, why, *args):
        def held():
            return self.jobs_file().read_text(), self.spares_file().read_text(), self.spare_mark()

        before = held()
        self.assertIn(why, self.refused(*(args or self.give())))
        self.assertEqual(held(), before)


class SpareTest(SpareCase):
    def test_a_spare_has_no_job_and_edits_nothing(self):
        made = self.spare()
        self.assertEqual(made["title"], "Foundry Drafter - spare")
        self.assertEqual(made["prompt"].splitlines()[:3], ["[orchestra: drafter]", f"job: {SPARE}", ""])
        for part in ("activity:", "area:", TASK):
            self.assertNotIn(part, made["prompt"])
        self.assertTrue(made["use_worktree"])
        self.assertEqual((self.spare_mark()["areas"], self.spare_mark()["tools"]), ([], []))
        for mode in ("default", "acceptEdits", "bypassPermissions", "plan"):
            self.assertEqual(self.edit(self.tree / "src" / "a.py", mode=mode), "deny", mode)
        self.assertIn(f"Spare: {SPARE} {SPARE_APP} in {self.tree}: no job yet", self.ok("jobs", "--plugin", "foundry"))

    def test_an_added_job_goes_to_a_spare_and_then_it_is_like_any_drafter(self):
        self.spare()
        code, out = add(self, "j9", env=LEAD)
        self.assertEqual(code, 0, out)
        for part in ("spare", "`hand-over`", "no start is needed"):
            self.assertIn(part, out)
        self.branch_off()
        made = json.loads(self.ok(*self.give("j9", "docs", "--context-percent", "99")))  # no context retires it
        self.assertEqual((made["drafter"], made["session_id"], made["title"]),
                         ("j9-d1", SPARE_APP, "Foundry Drafter - 77 Coding"))
        record = self.records("j9")["drafters"][0]
        self.assertEqual((record["session"], record["cli"], record["handed"], record["root"]),
                         (SPARE_APP, "s2", 0, str(self.tree)))
        self.assertEqual((self.records("j9")["lead"], self.records("j9")["lead_cli"]), ("lead", "lead-cli"))
        self.assertEqual((self.spare_mark()["job"], self.spare_mark()["areas"]), ("j9-d1", [str(self.tree / "docs")]))
        self.assertEqual(self.edit(self.tree / "docs" / "x.md"), "pass")
        self.assertEqual(self.edit(self.tree / "src" / "a.py"), "deny")
        self.assertNotIn("Spare:", self.ok("jobs", "--plugin", "foundry"))
        self.ok(*self.job("confirm", "j9"))
        (self.tree / "docs" / "x.md").write_text("y\n")
        self.passed("j9")
        self.ok(*self.job("accept", "j9"))
        git(self.tree, "commit", "-qam", "j9")
        self.branch_off("foundry/third")
        self.ok(*self.give("j2"))
        self.assertEqual(self.records("j2")["drafters"][0]["handed"], 1)

    def test_a_spare_is_checked_as_place_and_hand_over_check(self):
        self.spare()
        self.not_given("is on the branch", *self.give(branch="foundry/nope"))
        (self.tree / "docs" / "new.md").write_text("n\n")
        self.not_given("already holds changes")
        (self.tree / "docs" / "new.md").unlink()
        self.record(self.repo)
        self.not_given("another session or folder")
        (self.app / f"{SPARE_APP}.json").unlink()
        self.not_given("not seen to still have")
        self.record(self.tree)
        git(self.tree, "commit", "-qm", "ahead", "--allow-empty")
        self.not_given("is at")

    def test_a_spare_in_the_main_checkout_takes_no_job(self):
        self.spare(cwd=self.repo)
        self.not_given("apart from its main checkout", *self.give(branch="main"))

    def test_two_marked_sessions_take_no_job(self):
        made = self.spare()
        self.mark(made["prompt"], "s3")
        self.not_given("2 sessions are marked")

    def test_a_spare_in_another_drafters_worktree_takes_no_job(self):
        self.first(None)
        tree, branch = self.tree, self.branch
        self.spare(cwd=tree)
        self.not_given("already another Drafter's worktree", *self.give(branch=branch))

    def test_no_drafter_is_placed_in_a_waiting_spares_worktree(self):
        self.spare()
        made = self.draft()
        self.mark(made["prompt"], "s1")
        self.ok(*self.job("started", "j1", "--session-id", APP, "--nested-under", "lead", "--lead", "lead"))
        self.assertIn(f"already another Drafter's worktree ({SPARE}", self.refused(*self.place()))

    def test_a_dropped_spare_takes_no_job(self):
        self.spare()
        self.ok("drop", "--plugin", "foundry", "--job", SPARE)
        self.not_given(f"{SPARE} is dropped")

    def test_a_spare_nested_elsewhere_is_dropped(self):
        made = json.loads(self.ok("spare", "--plugin", "foundry", "--from", "main"))
        self.add_tree(made, "s2")
        self.assertIn("is dropped", self.refused(*self.start_spare("another")))
        self.assertEqual(json.loads(self.spares_file().read_text())["state"], "dropped")

    def test_with_strictly_kept_drafters_a_spare_takes_one_job_and_no_second(self):
        self.settings(keep_drafters="on", keep_drafters_strict="on")
        self.spare()
        self.branch_off()
        self.ok(*self.give())
        self.assertIn("a new job gets a new Drafter", self.refused(*self.give("j3")))

    def test_only_as_many_spares_wait_as_the_setting_says(self):
        self.spare()
        self.assertIn("nest.standing_drafters 1", self.refused("spare", "--plugin", "foundry", "--from", "main"))
        self.settings(standing_drafters=2)
        made = json.loads(self.ok("spare", "--plugin", "foundry", "--from", "main"))
        self.assertEqual(made["title"], "Foundry Drafter - spare 2")
        self.settings(standing_drafters=0)
        self.assertIn("nest.standing_drafters 0", self.refused("spare", "--plugin", "foundry", "--from", "main"))
        self.assertIn("nest.standing_drafters: 0", self.ok("status"))

    def test_an_unused_spare_is_kept_until_a_later_lead_is_briefed(self):
        self.spare()

        def listed():
            out = self.ok("drafters", "--plugin", "foundry").splitlines()
            return json.loads(out[0]), out[1:]

        archive, keep = listed()
        self.assertEqual(archive, [])
        self.assertIn(f"Keep: {SPARE} {SPARE_APP}", keep[0])
        self.brief("k1")
        self.assertEqual(listed(), ([SPARE_APP], []))

    def test_the_unfinished_jobs_and_the_costs_name_a_spares_lead(self):
        self.spare()
        self.assertIn("foundry  j1  todo  Lead: lead", self.ok("stalled", "--working", "none"))
        made = nest_tree.tree(self.data)
        titles = [job["title"] for c in made["conductors"] for lead in c["leads"] for job in lead["jobs"]]
        self.assertIn("A spare Drafter with no job", titles)
        self.assertEqual(made["unread"], [])

    def test_a_spares_file_that_cannot_be_read_is_left_as_it_is(self):
        self.spare()
        self.spares_file().write_text("{oops\n")
        for args in (("jobs", "--plugin", "foundry"), ("spare", "--plugin", "foundry", "--from", "main")):
            self.assertIn("cannot be parsed", self.refused(*args))
        self.assertEqual(self.spares_file().read_text(), "{oops\n")


APP = "local_33333333-3333-3333-3333-333333333333"


class KeptDrafterTest(SpareCase):
    """With nest.keep_drafters on, a finished Drafter takes a job once no unused spare is left."""

    def setUp(self):
        super().setUp()
        self.settings(keep_drafters="on")
        self.first()
        self.used = self.tree

    def back_to_the_used_drafter(self):
        self.tree = self.used
        self.branch_off()

    def test_with_no_spare_a_finished_drafter_takes_the_job(self):
        self.branch_off()
        self.assertEqual(json.loads(self.ok(*self.hand()))["session_id"], APP)

    def test_an_unused_spare_is_taken_first(self):
        self.spare()
        spare_tree = self.tree
        self.back_to_the_used_drafter()
        self.no(f"{SPARE} is a spare that has had no job", *self.hand())
        self.assertIn(SPARE_APP, self.refused(*self.hand()))
        self.tree = spare_tree
        self.branch_off("foundry/spare")
        self.ok(*self.give("j2"))
        self.tree, self.branch = self.used, "foundry/next"  # no spare is left
        self.ok(*self.hand("j3"))

    def test_a_dropped_spare_is_not_waited_for(self):
        self.spare()
        self.ok("drop", "--plugin", "foundry", "--job", SPARE)
        self.back_to_the_used_drafter()
        self.ok(*self.hand())

    def test_a_spare_the_app_no_longer_has_is_not_waited_for(self):
        self.spare()
        (self.app / f"{SPARE_APP}.json").unlink()
        (self.app / f"deleted_{SPARE_APP[6:]}").write_text("1")
        self.back_to_the_used_drafter()
        self.ok(*self.hand())

    def test_the_other_checks_stay(self):
        self.branch_off()
        (self.tree / "docs" / "new.md").write_text("n\n")
        self.no("already holds changes")


class StrictAloneTest(SpareCase):
    def test_strict_does_nothing_while_keep_drafters_is_off(self):
        self.settings(keep_drafters_strict="on")
        self.first()
        self.branch_off()
        self.ok(*self.hand())


class BriefTest(HandOverCase):
    """The Drafters a brief tells the Lead to open. HandOverCase has already briefed j1 to j4."""

    def line(self, *ids):
        return next(line for line in self.brief(*ids)["prompt"].splitlines() if line.startswith("Drafters:"))

    def test_one_for_each_job_and_a_spare_only_when_that_is_too_few(self):
        self.assertIn("one for each of 3 of the jobs above", self.line("k1", "k2", "k3", "k4"))
        self.assertNotIn("spare", self.line("k5"))
        self.settings(standing_drafters=2)
        self.assertIn("1 spare with no job yet", self.line("k6"))

    def test_with_strictly_kept_drafters_the_spare_comes_besides(self):
        self.settings(keep_drafters="on", keep_drafters_strict="on")
        line = self.line("k1")
        self.assertIn("one for each of 1", line)
        self.assertIn("1 spare", line)

    def test_without_strict_a_spare_comes_only_when_the_jobs_are_too_few(self):
        self.settings(keep_drafters="on", standing_drafters=2)
        self.assertNotIn("spare", self.line("k1", "k2"))

    def test_a_later_turn_opens_drafters_for_all_the_jobs(self):
        self.assertIn("On any later turn where the app lets you start a session, open enough for all the jobs you "
                      "have, up to 3 (nest.parallel_drafters).", self.line("k1"))

    def test_no_lead_is_briefed_without_a_drafter(self):
        self.brief("k1")
        self.ok("done-elsewhere", "--plugin", "foundry", "--job", "k1", "--text", "merged")
        line = self.line("k1")
        self.assertIn("1 spare", line)
        self.assertNotIn("one for each", line)
        self.settings(standing_drafters=0)
        path = self.base / "jobs.json"
        before = self.jobs_file().read_text()
        self.assertIn("without a Drafter", self.refused("lead-brief", "--plugin", "foundry", "--jobs", str(path)))
        path.write_text(json.dumps({"jobs": [], "user_words": WORDS}))
        self.assertIn("no job is listed", self.refused("lead-brief", "--plugin", "foundry", "--jobs", str(path)))
        self.assertEqual(self.jobs_file().read_text(), before)


class RulesTest(unittest.TestCase):
    def test_the_rules_open_drafters_first_and_ask_one_question_when_none_is_left(self):
        text = (ROOT / "skills" / "conduct" / "references" / "nest.md").read_text(encoding="utf-8")
        for part in ("open them on your first turn", "spare --plugin <plugin> --from", "one question with a button",
                     "never ask them to open a session and send something", "has no Drafter and a start was refused",
                     "A Lead that never had a Drafter you may replace"):
            self.assertIn(part, text)
        self.assertNotIn("say what to send so that you can start it", text)


if __name__ == "__main__":
    unittest.main()
