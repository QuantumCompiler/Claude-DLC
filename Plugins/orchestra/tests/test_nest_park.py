"""`nest park` sets a Drafter's job aside for a more urgent one, and `nest restore` frees a Drafter dropped by
mistake."""

import json
import subprocess
import unittest

from test_nest import git
from test_nest_handover import APP_ID, HandOverCase


class ParkCase(HandOverCase):
    def read_git(self, *args):
        return subprocess.run(["git", "-C", str(self.tree), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def half_done(self):
        """j1's Drafter, placed, with work the Lead has committed."""
        self.first(None)
        (self.tree / "src" / "a.py").write_text("A = 2\n")
        git(self.tree, "commit", "-qam", "half of j1")

    def restore(self):
        return ("restore", "--plugin", "foundry", "--session-id", APP_ID)


class ParkTest(ParkCase):
    def test_park_keeps_the_commits_and_frees_the_drafter(self):
        self.half_done()
        tip = self.read_git("rev-parse", "HEAD")
        self.ok(*self.job("park"))
        job = self.records("j1")
        self.assertEqual((job["state"], job["kept"]["commit"]), ("todo", tip))
        self.assertEqual((job["drafters"][-1]["state"], job["drafters"][-1]["parked"]), ("dropped", True))
        self.assertEqual(self.read_git("rev-parse", "HEAD"), tip)
        self.assertEqual((self.mark_now()["areas"], self.mark_now()["tools"]), ([], []))
        for path in (self.tree / "src" / "a.py", self.tree / "docs" / "x.md"):
            self.assertEqual(self.gate(path), "deny", path)

        self.branch_off("foundry/urgent")
        self.ok(*self.hand("j2", "docs"))

    def test_the_parked_job_goes_on_from_its_branch(self):
        self.half_done()
        parked = self.read_git("rev-parse", "--abbrev-ref", "HEAD")
        self.ok(*self.job("park"))
        self.branch_off("foundry/again")
        self.no("use --from " + parked, *self.hand("j1", "src"))
        self.branch_off("foundry/again-2", parked)
        self.ok("hand-over", "--plugin", "foundry", "--job", "j1", "--session-id", APP_ID, "--area", "src", "--from",
                parked, "--branch", "foundry/again-2", "--check", "true")
        self.assertEqual(self.records("j1")["state"], "running")

    def test_next_offers_a_parked_job_after_the_others(self):
        def offered():
            return json.loads(self.ok("next", "--plugin", "foundry"))["id"]

        self.half_done()
        self.ok(*self.job("park"))
        self.assertEqual(offered(), "j2")  # j1 is first in the file
        for job in ("j2", "j3", "j4"):
            self.ok(*self.job("done-elsewhere", job, "--text", "merged"))
        self.assertEqual(offered(), "j1")

    def test_uncommitted_work_is_not_parked(self):
        self.first(None)
        (self.tree / "src" / "a.py").write_text("A = 3\n")
        self.assertIn("uncommitted work", self.refused(*self.job("park")))
        self.assertEqual(self.records("j1")["drafters"][-1]["state"], "open")
        self.assertEqual(self.gate(self.tree / "src" / "a.py"), "pass")

    def test_a_refused_edit_is_not_parked(self):
        self.half_done()
        self.assertEqual(self.gate(self.tree / "docs" / "x.md"), "deny")
        self.assertIn("refused an edit", self.refused(*self.job("park")))


class RestoreTest(ParkCase):
    def test_a_dropped_drafter_with_no_failure_is_free_again(self):
        self.first("drop")
        self.ok(*self.restore())
        self.assertEqual(self.gate(self.tree / "src" / "a.py"), "deny")
        self.branch_off()
        self.ok(*self.hand())

    def test_a_dropped_spare_with_no_failure_is_free_again(self):
        made = json.loads(self.ok("spare", "--plugin", "foundry", "--from", "main"))
        self.add_tree(made)
        (self.app / f"{APP_ID}.json").write_text(json.dumps({"cliSessionId": "s1", "cwd": str(self.tree)}))
        self.mark(made["prompt"])
        self.ok(*self.job("started", "spare-foundry-1", "--session-id", APP_ID, "--nested-under", "lead",
                          "--lead", "lead"))
        self.ok(*self.job("drop", "spare-foundry-1"))
        self.no("is dropped")
        self.assertIn("a spare with no job", self.ok(*self.restore()))
        self.ok(*self.hand())
        self.assertEqual(self.gate(self.tree / "docs" / "x.md"), "pass")

    def test_failed_rounds_are_never_restored(self):
        self.first("drop")
        jobs = [json.loads(line) for line in self.jobs_file().read_text().splitlines()]
        jobs[0]["drafters"][-1].update(rounds=1, findings=["a"])
        self.jobs_file().write_text("".join(json.dumps(job) + "\n" for job in jobs))
        self.assertIn("failed rounds", self.refused(*self.restore()))

    def test_a_refused_edit_is_never_restored(self):
        self.first(None)
        self.assertEqual(self.gate(self.tree / "docs" / "x.md"), "deny")
        self.ok(*self.job("drop"))
        self.assertIn("refused an edit", self.refused(*self.restore()))

    def test_a_mark_with_no_record_of_refusals_is_not_restored(self):
        self.first("drop")
        path = self.data / "drafters" / "s1.json"
        mark = json.loads(path.read_text())
        del mark["refusals_kept"]
        path.write_text(json.dumps(mark))
        self.assertIn("cannot be told", self.refused(*self.restore()))


if __name__ == "__main__":
    unittest.main()
