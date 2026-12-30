"""One Drafter per Lead: `orchestra.py nest hand-over` gives an accepted Drafter the Lead's next job."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from test_nest import ROOT, NestCase, git

APP_ID = "local_33333333-3333-3333-3333-333333333333"


class HandOverCase(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on", batch_max_jobs=20)
        env = mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "lead-cli"})
        env.start()
        self.addCleanup(env.stop)
        self.brief("j1", "j2", "j3", "j4")
        self.app = self.base / "app" / "claude-code-sessions" / "a" / "b"
        self.app.mkdir(parents=True)

    def first(self, finish="accept", commit=True):
        """j1's Drafter: placed in src, then accepted (and committed), dropped or left open."""
        made = self.draft()
        self.add_tree(made)
        (self.app / f"{APP_ID}.json").write_text(json.dumps({"cliSessionId": "s1", "cwd": str(self.tree)}))
        self.mark(made["prompt"])
        self.ok(*self.job("started", "j1", "--session-id", APP_ID, "--nested-under", "lead", "--lead", "lead"))
        self.ok(*self.place())
        self.ok(*self.job("confirm"))
        if finish == "accept":
            (self.area / "a.py").write_text("A = 2\n")
            self.passed()
            self.ok(*self.job("accept"))
            if commit:
                git(self.tree, "commit", "-qam", "work")
        elif finish == "drop":
            self.ok(*self.job("drop"))

    def branch_off(self, name="foundry/next", base="main"):
        git(self.tree, "switch", "-q", "-c", name, base)
        self.branch = name

    def hand(self, job="j2", area="docs", *more, branch=None):
        return self.job("hand-over", job, "--session-id", APP_ID, "--area", area, "--from", "main", "--branch",
                        branch or self.branch, "--check", "true", *more)

    def mark_now(self):
        return json.loads((self.data / "drafters" / "s1.json").read_text())

    def gate(self, path, tool="Edit"):
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "drafter_gate.py"), "pre-tool"], check=True,
                              input=json.dumps({"session_id": "s1", "tool_name": tool,
                                                "tool_input": {"file_path": str(path)}}),
                              capture_output=True, text=True,
                              env={**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data)})
        return "deny" if '"deny"' in done.stdout else "pass"

    def no(self, why, *args):
        before = self.jobs_file().read_text(), self.mark_now()
        self.assertIn(why, self.refused(*(args or self.hand())))
        self.assertEqual((self.jobs_file().read_text(), self.mark_now()), before)

    def records(self, job):
        lines = self.jobs_file().read_text().splitlines()
        return next(j for j in map(json.loads, lines) if j["id"] == job)


class GateTest(HandOverCase):
    def test_the_area_is_only_ever_the_current_jobs_and_none_between(self):
        self.first(None)
        old, new = self.tree / "src" / "a.py", self.tree / "docs" / "x.md"
        outside = (self.tree / "other.txt", self.repo / "docs" / "x.md", self.data / "drafters" / "s1.json")
        self.assertEqual((self.gate(old), self.gate(new)), ("pass", "deny"))
        old.write_text("A = 2\n")
        self.passed()
        self.ok(*self.job("accept"))
        for path in (old, new, *outside):  # between jobs
            self.assertEqual(self.gate(path), "deny", path)
        self.assertEqual(self.mark_now()["areas"], [])
        git(self.tree, "commit", "-qam", "work")
        self.branch_off()
        self.ok(*self.hand())
        self.assertEqual(self.mark_now()["areas"], [str(self.tree / "docs")])
        self.assertNotIn("released", self.mark_now())
        self.assertEqual(self.gate(new), "pass")
        for path in (old, *outside):
            self.assertEqual(self.gate(path), "deny", path)
        self.assertEqual(self.gate(new, "Bash"), "deny")
        new.write_text("y\n")
        self.passed("j2")
        self.ok(*self.job("accept", "j2"))
        for path in (old, new):
            self.assertEqual(self.gate(path), "deny", path)

    def test_a_dropped_drafter_edits_nothing_and_takes_no_job(self):
        self.first("drop")
        self.assertEqual(self.gate(self.tree / "src" / "a.py"), "deny")
        self.branch_off()
        self.no("is dropped")

    def test_a_drafter_dropped_after_a_hand_over_takes_no_job(self):
        self.first()
        self.branch_off()
        self.ok(*self.hand())
        self.ok(*self.job("drop", "j2"))
        self.assertEqual(self.gate(self.tree / "docs" / "x.md"), "deny")
        git(self.tree, "switch", "-q", "-c", "foundry/third", "main")
        self.no("is dropped", *self.hand("j3", branch="foundry/third"))


class HandOverTest(HandOverCase):
    def test_the_new_job_starts_from_zero_and_goes_through_accept(self):
        self.first()
        self.branch_off()
        made = json.loads(self.ok(*self.hand()))
        self.assertEqual((made["drafter"], made["session_id"], made["title"]),
                         ("j2-d1", APP_ID, "Foundry Drafter - 77 Coding"))
        self.assertTrue(made["model"].startswith("claude-sonnet"), made["model"])
        self.assertIn("one small edit", " ".join(made["next"]))
        job = self.records("j2")
        record = job["drafters"][0]
        self.assertEqual((job["state"], job["failed_checks"], record["rounds"], record["findings"]),
                         ("running", 0, 0, []))
        for key in ("result", "diff", "qa", "move_up", "ask"):
            self.assertNotIn(key, record)
        self.assertIn("j2-d1", self.ok(*self.job("confirm", "j2")))
        self.assertIn("not a pass", self.refused(*self.job("accept", "j2")))
        (self.tree / "docs" / "x.md").write_text("y\n")
        self.passed("j2")
        self.ok(*self.job("accept", "j2"))

    def test_a_new_app_version_with_its_tries_used_does_not_hold_a_hand_over(self):
        version = mock.patch.dict(os.environ, {"CLAUDE_CODE_DESKTOP_APP_VERSION": "1.0"})
        version.start()
        self.addCleanup(version.stop)
        self.ok("start-result", "--result", "started", "--text", "said", "--turn", "first turn")
        self.first()
        os.environ["CLAUDE_CODE_DESKTOP_APP_VERSION"] = "2.0"
        for _ in range(3):
            self.ok("start-result", "--result", "refused", "--text", "said", "--turn", "user message")
        self.assertIn('"id": "j2"', self.ok("next", "--plugin", "foundry"))
        self.branch_off()
        self.ok(*self.hand())

    def test_uncommitted_or_discarded_work(self):
        self.first(commit=False)
        self.no("not committed", *self.hand(branch="claude/whatever"))
        git(self.tree, "checkout", "-q", "src/a.py")
        self.branch_off()
        self.no("not committed")

    def test_the_folder_must_be_clean_on_a_new_branch_at_the_base(self):
        self.first()
        self.no("is on the branch", *self.hand(branch="foundry/next"))
        self.no("a branch an earlier job had")
        self.branch_off()
        (self.tree / "docs" / "new.md").write_text("n\n")
        self.no("already holds changes")
        (self.tree / "docs" / "new.md").unlink()
        git(self.tree, "commit", "-q", "--allow-empty", "-m", "moved")
        self.no("not at")

    def test_ignored_files_left_there_are_not_the_new_jobs(self):
        self.ignore()
        self.first()
        (self.tree / "docs" / "old.log").write_text("left\n")
        self.branch_off()
        self.ok(*self.hand())
        self.assertNotIn("old.log", self.ok(*self.job("diff", "j2")))

    def test_the_session_must_still_exist(self):
        self.first()
        self.branch_off()
        (self.app / f"{APP_ID}.json").unlink()
        self.no("not seen to still have")
        (self.app / f"deleted_{APP_ID[6:]}").write_text("1")
        self.no("not seen to still have")

    def test_only_this_leads_accepted_drafter(self):
        self.first(None)
        self.ok(*self.job("note", "j1", "--text", "t"))
        self.settings(parallel_drafters=1)
        self.no("parallel_drafters", *self.hand(branch=self.branch))
        self.settings(parallel_drafters=2)
        self.no("is open", *self.hand(branch=self.branch))

    def test_another_lead(self):
        self.first()
        self.branch_off()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "another"}):
            self.no("not both this Lead's")
        self.brief("j2")  # a new Lead's batch
        self.no("not both this Lead's")

    def test_the_gate_off(self):
        self.first()
        self.branch_off()
        with mock.patch.dict(os.environ, {"ORCHESTRA_GATES": "off"}):
            self.no("Drafter gate is off")

    def test_by_default_no_context_figure_or_number_of_jobs_stops_a_hand_over(self):
        self.first()
        self.branch_off()
        for job, more in (("j2", ("--context-percent", "99")), ("j3", ()), ("j4", ())):
            if job != "j2":
                git(self.tree, "switch", "-q", "-c", f"foundry/{job}", "main")
                self.branch = f"foundry/{job}"
            self.ok(*self.hand(job, "docs", *more))
            self.passed(job)
            self.ok(*self.job("accept", job))

    def test_a_long_history_needs_a_new_drafter(self):
        self.settings(lead_refresh_percent=60)
        self.first()
        self.branch_off()
        self.no("start a new Drafter", *self.hand("j2", "docs", "--context-percent", "60"))
        for number, job in enumerate(("j2", "j3")):
            if number:
                git(self.tree, "switch", "-q", "-c", f"foundry/{job}", "main")
                self.branch = f"foundry/{job}"
            self.ok(*self.hand(job))
            self.passed(job)
            self.ok(*self.job("accept", job))
        git(self.tree, "switch", "-q", "-c", "foundry/j4", "main")
        self.branch = "foundry/j4"
        self.no("has had 3 jobs", *self.hand("j4"))
        self.ok(*self.hand("j4", "docs", "--context-percent", "10"))

    def test_a_moved_up_drafter_goes_back_to_the_default_model(self):
        self.settings(haiku_kinds="foundry:implement")
        self.first(None)
        (self.tree / "src" / "a.py").write_text("A = 2\n")
        self.ok(*self.job("diff"))
        self.ok(*self.job("round", "j1", "--cannot"))
        self.assertIn("claude-sonnet", self.ok(*self.job("move-up")))
        self.passed()
        self.ok(*self.job("accept"))
        git(self.tree, "commit", "-qam", "work")
        self.branch_off()
        made = json.loads(self.ok(*self.hand()))
        self.assertTrue(made["model"].startswith("claude-haiku"), made["model"])
        self.assertNotIn("(Sonnet)", made["title"])
        self.assertNotIn("moved_up", self.records("j2")["drafters"][0])

    def test_the_session_is_listed_once_and_not_while_it_has_an_open_job(self):
        self.first()
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", self.branch)
        self.branch_off()

        def listed():
            out = self.ok("drafters", "--plugin", "foundry").splitlines()
            return json.loads(out[0]), out[1:]

        self.ok(*self.hand())
        delete, keep = listed()
        self.assertEqual((delete, len(keep)), ([], 1))
        self.assertIn(f"Keep: j2-d1 {APP_ID}", keep[0])
        (self.tree / "docs" / "x.md").write_text("y\n")
        self.passed("j2")
        self.ok(*self.job("accept", "j2"))
        git(self.tree, "commit", "-qam", "more")
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", self.branch)
        delete, keep = listed()
        self.assertEqual((delete, len(keep)), ([], 1))  # kept for the next job
        self.assertIn("it takes the next job", keep[0])
        record = self.app / f"{APP_ID}.json"
        held = record.read_text()
        record.write_text(json.dumps({**json.loads(held), "isArchived": True}))
        self.assertEqual(listed(), ([], []))  # archived already: in neither
        record.write_text(held)
        git(self.repo, "worktree", "remove", "--force", str(self.tree))
        self.assertEqual(listed(), ([APP_ID], []))


if __name__ == "__main__":
    unittest.main()
