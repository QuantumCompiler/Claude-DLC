"""A job a Lead does itself (orchestra.py nest own): the step, its refusals, its closing, a Lead gone quiet, and the
pages and progress box that show it."""

import json
import os
import time
import unittest
from unittest import mock

from test_nest_live import LONG, QUIET, RECENT, LiveCase  # puts scripts/ on sys.path
from orchestra_core import claude_page, gates, nest_tree, stop_all

LEAD = "lead"


class OwnCase(LiveCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")
        env = mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": LEAD, "CLAUDE_CODE_HOST_SESSION_ID": ""})
        env.start()
        self.addCleanup(env.stop)

    def own(self, job="j1"):
        return self.ok(*self.job("own", job))

    def records_by_id(self):
        return {job["id"]: job for job in map(json.loads, self.jobs_file().read_text().splitlines())}

    def change(self, job="j1", **values):
        jobs = self.records_by_id()
        jobs[job].update(values)
        self.jobs_file().write_text("".join(json.dumps(one) + "\n" for one in jobs.values()))

    def lead_wrote(self, age):
        """The Lead's transcript, last written `age` seconds before the present."""
        self.transcript(LEAD, RECENT)
        path = self.config / "projects" / "p" / f"{LEAD}.jsonl"
        os.utime(path, (time.time() - age,) * 2)

    def rows(self):
        return nest_tree.live(self.data, self.key, now=time.time())["jobs"]

    def page(self):
        return claude_page._work(self.data, self.key, None, [])

    def box(self):
        return json.loads(self.ok("progress", "--plugin", "foundry").splitlines()[0])


class OwnStepTest(OwnCase):
    def test_it_records_who_and_when_and_stays_todo(self):
        self.brief("j1")
        self.assertIn("Yours: job j1, since ", self.own())
        job = self.records_by_id()["j1"]
        self.assertEqual((job["state"], job["own"]["lead_cli"], job["lead_cli"]), ("todo", LEAD, LEAD))
        self.assertEqual(job["drafters"], [])
        self.assertNotIn("ran", job)
        since = job["own"]["since"]
        self.own()
        self.assertEqual(self.records_by_id()["j1"]["own"]["since"], since)
        self.assertIn("the Lead's own since ", self.ok("jobs", "--plugin", "foundry"))

    def test_next_does_not_hand_it_out_again_and_it_counts_toward_no_limit(self):
        self.settings(batch_max_jobs=1, parallel_drafters=1)
        self.brief("j1", "j2")
        self.own()
        given = json.loads(self.ok("next", "--plugin", "foundry"))
        self.assertEqual(given["id"], "j2")
        self.assertIn("j1 (since ", given["own"])
        self.assertIn("own --job j2", given["yourself"])
        self.draft("j2")

    def test_next_says_it_is_the_leads_own_when_nothing_else_waits(self):
        self.brief("j1")
        self.own()
        out = self.refused("next", "--plugin", "foundry")
        self.assertIn("Your own, not handed out again: j1 (since ", out)
        self.assertIn("No next job: none is waiting.", out)

    def test_the_brief_tells_the_lead(self):
        self.assertIn("own --job <job>", self.brief("j1")["prompt"])

    def test_each_refusal_changes_nothing(self):
        self.brief("j1", "j2")

        def refused(why, job="j1"):
            before = self.jobs_file().read_text()
            self.assertIn(why, self.refused(*self.job("own", job)))
            self.assertEqual(self.jobs_file().read_text(), before)

        refused("is not a job", "nope")
        self.change(paused={"drafter": "j1-d1", "files": []})
        refused("is paused")
        jobs = self.records_by_id()
        del jobs["j1"]["paused"]
        self.jobs_file().write_text("".join(json.dumps(one) + "\n" for one in jobs.values()))
        self.change(parked=True)
        refused("is parked")
        self.change(parked=False, drafters=[{"id": "j1-d1", "state": "open", "kind": "agent"}])
        refused("open Drafter record")
        for state in ("running", "done", "stopped"):
            self.change(state=state, drafters=[])
            refused(f"is {state}")

    def test_stop_everything_the_release_limit_and_nesting_off_refuse(self):
        self.brief("j1")
        before = self.jobs_file().read_text()
        with mock.patch.object(gates, "release_stop", return_value="the release limit is reached"):
            self.assertIn("the release limit is reached", self.refused(*self.job("own")))
        stop_all.stop(self.data)
        with mock.patch.object(stop_all, "holds", return_value=True):  # it holds only projects in Autonomous Mode
            self.assertIn("Stop everything", self.refused(*self.job("own")))
        self.assertEqual(self.jobs_file().read_text(), before)
        self.settings(enabled="off")
        self.assertIn("nest.enabled", self.refused(*self.job("own")))


class OwnClosingTest(OwnCase):
    def test_done_elsewhere_closes_it(self):
        self.brief("j1")
        self.own()
        self.ok(*self.job("done-elsewhere", "j1", "--text", "merged in PR 12"))
        job = self.records_by_id()["j1"]
        self.assertEqual(job["state"], "done")
        self.assertNotIn("own", job)
        self.assertEqual(self.rows(), [])

    def test_accept_has_nothing_to_accept(self):
        self.brief("j1")
        self.own()
        self.assertIn("done-elsewhere", self.refused(*self.job("accept")))

    def test_drop_and_park_give_it_back(self):
        self.brief("j1")
        for action in ("drop", "park"):
            with self.subTest(action):
                self.own()
                self.assertIn("Given back", self.ok(*self.job(action)))
                job = self.records_by_id()["j1"]
                self.assertEqual(job["state"], "todo")
                self.assertNotIn("own", job)
                self.assertNotIn("parked", job)
                self.assertEqual(json.loads(self.ok("next", "--plugin", "foundry"))["id"], "j1")

    def test_a_drafter_and_a_new_lead_take_it_over(self):
        self.brief("j1")
        self.own()
        self.draft()
        self.assertNotIn("own", self.records_by_id()["j1"])
        self.ok(*self.job("drop"))
        self.own()
        self.brief("j1")
        self.assertNotIn("own", self.records_by_id()["j1"])


class OwnShownTest(OwnCase):
    def setUp(self):
        super().setUp()
        self.brief("j1")
        self.own()

    def test_at_work_it_is_under_now_and_not_waiting(self):
        self.lead_wrote(RECENT)
        [row] = self.rows()
        self.assertEqual((row["doing"], row["by"], row["since"]),
                         ("writing", "lead", self.records_by_id()["j1"]["own"]["since"]))
        page = self.page()
        self.assertIn("being written by the Lead since ", page["now"][0]["doing"])
        self.assertEqual(page["waiting"], [])
        [item] = self.box()
        self.assertTrue(item["content"].startswith("77: being written by the Lead since "), item)
        self.assertEqual(item["status"], "in_progress")

    def test_a_quiet_lead_reads_as_quiet(self):
        self.lead_wrote(QUIET)
        self.assertEqual([row["doing"] for row in self.rows()], ["waiting"])
        self.assertIn("quiet since ", self.page()["now"][0]["doing"])

    def test_a_lead_that_stopped_does_not_look_active(self):
        self.lead_wrote(LONG)
        self.assertEqual(self.rows(), [])
        page = self.page()
        self.assertEqual(page["now"], [])
        self.assertTrue(page["waiting"][0]["note"].startswith("the Lead's own, quiet since "), page["waiting"])
        self.assertTrue(self.box()[0]["content"].startswith("77: quiet since "))
        self.assertIn("quiet since ", self.ok("jobs", "--plugin", "foundry"))

    def test_the_costs_tree_says_it(self):
        def states():
            found = nest_tree.tree(self.data, self.key, app_dir=self.base / "app", project=self.repo)
            return [job["state"] for c in found["conductors"] for lead in c["leads"] for job in lead["jobs"]]

        self.assertTrue(states()[0].startswith("being written by the Lead since "))
        with mock.patch.object(nest_tree, "_quiet", return_value=float(LONG)):
            self.assertTrue(states()[0].startswith("quiet since "))


if __name__ == "__main__":
    unittest.main()
