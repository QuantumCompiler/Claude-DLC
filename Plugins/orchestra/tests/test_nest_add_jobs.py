"""`orchestra.py nest add-jobs`: the Conductor adds jobs to a Lead at work."""

import json
import os
import unittest
from unittest import mock

from test_nest import TASK, WORDS, NestCase
from test_nest_handover import HandOverCase

CONDUCTOR = {"CLAUDE_CODE_SESSION_ID": "conductor-cli", "CLAUDE_CODE_HOST_SESSION_ID": "local_conductor"}
LEAD = {"CLAUDE_CODE_SESSION_ID": "lead-cli", "CLAUDE_CODE_HOST_SESSION_ID": "local_lead"}
UNKNOWN = {"CLAUDE_CODE_SESSION_ID": "", "CLAUDE_CODE_HOST_SESSION_ID": ""}


def add(case, *ids, env=CONDUCTOR, permissions=()):
    path = case.base / "more.json"
    path.write_text(json.dumps({"jobs": [{"id": i, "task": TASK, "ticket": "77", "activity": "implement",
                                          "done": "tests pass"} for i in ids],
                                "user_words": WORDS, "permissions": list(permissions)}))
    with mock.patch.dict(os.environ, env):
        return case.nest("add-jobs", "--plugin", "foundry", "--jobs", str(path))


class AddJobsTest(HandOverCase):
    def setUp(self):
        super().setUp()  # its brief() is the Conductor's, below; every other command is the Lead's
        env = mock.patch.dict(os.environ, LEAD)
        env.start()
        self.addCleanup(env.stop)

    def brief(self, *ids):
        with mock.patch.dict(os.environ, CONDUCTOR):
            return super().brief(*ids)

    def added(self, *ids, **more):
        code, out = add(self, *ids, **more)
        self.assertEqual(code, 0, out)
        return out

    def not_added(self, why, *ids, **more):
        before = self.jobs_file().read_text()
        code, out = add(self, *ids, **more)
        self.assertEqual(code, 1, out)
        self.assertIn(why, out)
        self.assertEqual(self.jobs_file().read_text(), before)

    def test_an_added_job_is_handed_over_and_the_lead_stays(self):
        self.first()
        self.branch_off()
        out = self.added("j9", permissions=["merge the PR of j9"])
        for part in ("SendMessage", "(lead)", f"- j9 (ticket 77, implement): {TASK}", "  Done when: tests pass",
                     WORDS, "this message allows nothing new"):
            self.assertIn(part, out)
        self.assertNotIn("merge the PR of j9", out)
        old, new = self.records("j1"), self.records("j9")
        self.assertEqual((old["lead"], old["lead_cli"], old["batch"]), ("lead", "lead-cli", 1))
        self.assertEqual((new["state"], new["batch"], new["conductor_cli"], new["conductor"]),
                         ("todo", 1, "conductor-cli", "local_conductor"))
        self.ok(*self.hand("j9"))
        self.passed("j9")
        self.ok(*self.job("accept", "j9"))

    def test_an_added_job_records_the_lead_that_recorded_itself(self):
        self.first()
        self.added("j9", "j10")
        for job in ("j9", "j10"):
            record = self.records(job)
            self.assertEqual((record["lead"], record["lead_cli"]), ("lead", "lead-cli"))
        stalled = self.ok("stalled", "--working", "none")
        self.assertIn("foundry  j9  todo  Lead: lead", stalled)
        self.assertEqual(self.ok("stalled", "--working", "lead").strip(), "No stalled Lead.")

    def test_next_offers_an_added_job(self):
        self.added("j9")
        for job in ("j1", "j2", "j3", "j4"):
            self.ok(*self.job("done-elsewhere", job, "--text", "merged"))
        self.assertEqual(json.loads(self.ok("next", "--plugin", "foundry"))["id"], "j9")

    def test_another_or_an_earlier_leads_job_is_never_taken(self):
        self.first()
        self.branch_off()
        self.not_added("already in the jobs file", "j2")
        self.brief("k1")  # a new Lead's batch: j1 to j4 are an earlier Lead's
        self.not_added("already in the jobs file", "j9", "j2")
        self.not_added("already in the jobs file", "k1")
        self.no("not both this Lead's")  # j2, an earlier Lead's
        self.no("not both this Lead's", *self.hand("k1"))  # another Lead's
        self.added("j9")
        self.no("not both this Lead's", *self.hand("j9"))

    def test_only_the_conductor_adds(self):
        self.first()
        drafter = {"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_CODE_HOST_SESSION_ID": "local_drafter"}
        for env in (LEAD, drafter, UNKNOWN):
            self.not_added("only the Conductor", "j9", env=env)
        # the app's id is enough where Claude Code's own has changed
        self.added("j9", env={**CONDUCTOR, "CLAUDE_CODE_SESSION_ID": "resumed"})

    def test_with_no_conductor_recorded_a_lead_or_a_drafter_still_cannot(self):
        self.first()
        with mock.patch.dict(os.environ, UNKNOWN):
            HandOverCase.brief(self, "k1")
        self.ok("next", "--plugin", "foundry")
        self.not_added("a Lead or a Drafter", "j9", env=LEAD)
        self.not_added("a Lead or a Drafter", "j9", env={**LEAD, "CLAUDE_CODE_SESSION_ID": "s1"})
        self.added("j9")

    def test_a_lead_whose_jobs_are_all_done_takes_more(self):
        self.first()
        for job in ("j2", "j3", "j4"):
            self.ok(*self.job("done-elsewhere", job, "--text", "merged"))
        self.added("j9")
        self.assertEqual(json.loads(self.ok("next", "--plugin", "foundry"))["id"], "j9")
        self.branch_off()
        self.ok(*self.hand("j9"))
        self.passed("j9")
        self.ok(*self.job("accept", "j9"))

    def test_the_context_limit_is_unchanged(self):
        self.settings(lead_refresh_percent=60)
        self.first()
        self.branch_off()
        self.added("j9")
        self.no("nest.lead_refresh_percent 60", *self.hand("j9", "docs", "--context-percent", "60"))
        self.assertIn("No next job", self.refused("next", "--plugin", "foundry", "--context-percent", "60"))

    def test_a_job_listed_twice(self):
        self.not_added("listed twice", "j9", "j9")


class NoBatchTest(NestCase):
    def test_add_jobs_needs_a_briefed_lead(self):
        self.settings(enabled="on")
        code, out = add(self, "j1")
        self.assertEqual(code, 1, out)
        self.assertIn("use lead-brief", out)
        self.assertFalse((self.data / "leads").exists())


if __name__ == "__main__":
    unittest.main()
