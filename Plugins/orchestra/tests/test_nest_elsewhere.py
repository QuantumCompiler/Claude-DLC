"""A job whose work was merged outside this nest (orchestra.py nest done-elsewhere)."""

import json
import unittest
from unittest import mock

from test_nest import NestCase, git, nest_tree

REASON = "merged in PR 12"


class DoneElsewhereTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")

    def mark_done(self, job="j1", text=REASON):
        return self.ok(*self.job("done-elsewhere", job, "--text", text))

    def records(self):
        return {job["id"]: job for job in map(json.loads, self.jobs_file().read_text().splitlines())}

    def handover(self):
        path = self.jobs_file().with_name("handover.md")
        return path.read_text() if path.exists() else ""

    def test_the_job_reads_done_elsewhere_with_its_reason(self):
        self.brief("j1")
        self.mark_done(text="  merged in\n  PR 12 ")
        job = self.records()["j1"]
        self.assertEqual((job["state"], job["elsewhere"]), ("done", REASON))
        self.assertEqual(job["drafters"], [])
        self.assertNotIn("ran", job)
        self.assertIn(f"j1: done elsewhere: {REASON}\n", self.handover())
        self.assertIn(f"j1  done elsewhere: {REASON}  implement", self.ok("jobs", "--plugin", "foundry"))
        self.assertIn(f"[done elsewhere: {REASON}]", self.brief("j1")["prompt"])
        self.assertEqual(self.records()["j1"]["elsewhere"], REASON)

    def test_it_is_never_offered_or_given_to_a_drafter_and_is_not_stalled(self):
        self.settings(batch_max_jobs=1)
        self.brief("j1", "j2")
        self.mark_done()
        self.assertIn('"j2"', self.ok("next", "--plugin", "foundry"))
        self.assertIn("done elsewhere", self.refused(*self.job("draft", "j1", "--area", "src", "--from", "main")))
        stalled = self.ok("stalled", "--working", "none")
        self.assertNotIn("j1", stalled)
        self.assertIn("j2", stalled)
        self.draft("j2")  # the marked job did not count toward the batch limit
        self.assertEqual(json.loads(self.ok("drafters", "--plugin", "foundry")), [])

    def test_hand_over_refuses_it(self):
        self.brief("j1", "j2")
        self.prepared()
        (self.area / "a.py").write_text("A = 2\n")
        self.passed()
        self.ok(*self.job("accept"))
        git(self.tree, "commit", "-qam", "work")
        self.mark_done("j2")
        before = self.jobs_file().read_text()
        out = self.refused(*self.job("hand-over", "j2", "--session-id", "local_s1", "--area", "src", "--from", "main",
                                     "--branch", self.branch))
        self.assertIn("done elsewhere", out)
        self.assertEqual(self.jobs_file().read_text(), before)

    def test_only_a_todo_job_is_marked_and_a_refusal_changes_nothing(self):
        self.brief("j1", "j2")

        def refused(job, text, why):
            before = (self.jobs_file().read_text(), self.handover())
            self.assertIn(why, self.refused(*self.job("done-elsewhere", job, "--text", text)))
            self.assertEqual((self.jobs_file().read_text(), self.handover()), before)

        refused("j1", "", "--text")
        refused("j1", " \n ", "the reason is empty")
        refused("nope", REASON, "is not a job")
        self.draft()
        refused("j1", REASON, "is running")
        for state in ("done", "stopped"):
            records = self.records()
            records["j2"]["state"] = state
            self.jobs_file().write_text("".join(json.dumps(job) + "\n" for job in records.values()))
            refused("j2", REASON, f"is {state}")

    def test_a_dropped_drafter_is_fine_and_the_job_is_not_listed_as_live(self):
        self.brief("j1")
        self.draft()
        self.ok(*self.job("started", "j1", "--session-id", "local_s1", "--nested-under", "lead", "--lead", "lead"))
        self.ok(*self.job("drop"))
        key = self.jobs_file().parent.parent.name
        with mock.patch.object(nest_tree, "_quiet", return_value=0.0):  # every session is at work
            self.assertEqual(len(nest_tree.live(self.data, key)["jobs"]), 1)
            self.mark_done()
            self.assertEqual(nest_tree.live(self.data, key)["jobs"], [])
        self.assertEqual([d["state"] for d in self.records()["j1"]["drafters"]], ["dropped"])


if __name__ == "__main__":
    unittest.main()
