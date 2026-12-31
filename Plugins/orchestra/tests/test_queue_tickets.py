"""What the nest commands say about a Charter queue's tickets (orchestra_core/queue_tickets.py)."""

import json
import unittest

from test_nest import TASK, NestCase  # puts scripts/ on sys.path


class TicketCase(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="true")

    def queue(self, source=None):
        folder = self.repo / ".claude" / "charter"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "atlas.json").write_text(json.dumps({"source": source or {"kind": "files", "dir": "queue"}}))
        (self.repo / "queue" / "tickets").mkdir(parents=True, exist_ok=True)

    def ticket(self, number="77", state="open", flags=""):
        (self.repo / "queue" / "tickets" / f"{number}.md").write_text(
            f"---\nnumber: {number}\nstate: {state}\nflags: [{flags}]\n---\nbody\n")

    def commit(self):
        """The queue is committed, so that the main checkout stays clean."""
        from test_nest import git
        git(self.repo, "add", "-A", "queue", ".claude/charter")
        git(self.repo, "commit", "-qm", "queue")

    def unticketed(self):
        path = self.base / "jobs.json"
        path.write_text(json.dumps({"jobs": [{"id": "j1", "task": TASK, "activity": "implement", "done": "x"}],
                                    "user_words": "go", "permissions": []}))
        self.ok("lead-brief", "--plugin", "foundry", "--jobs", str(path))

    def accepted(self):
        self.ignore()
        self.prepared()
        (self.area / "a.py").write_text("A = 2\n")
        self.passed()
        return self.ok(*self.job("accept"))


class TicketTest(TicketCase):
    def test_a_start_says_to_flag_the_ticket(self):
        self.queue()
        self.ticket()
        self.commit()
        self.brief("j1")
        self.assertIn("flag ticket #77 in-progress", self.draft()["tickets"])
        found = self.ok("progress", "--plugin", "foundry")
        self.assertIn("job j1 is at work and ticket #77 is not flagged in-progress", found)
        self.assertIsInstance(json.loads(found.splitlines()[0]), list)
        self.assertIn("ticket #77 is not flagged in-progress", self.ok("status"))

    def test_a_flagged_ticket_needs_no_word(self):
        self.queue()
        self.ticket(flags="in-progress")
        self.commit()
        self.brief("j1")
        self.assertNotIn("tickets", self.draft())
        self.assertNotIn("Tickets", self.ok("status"))

    def test_an_accepted_job_says_to_close_the_ticket(self):
        self.queue()
        self.ticket(flags="in-progress")
        self.commit()
        self.brief("j1")
        self.assertIn("close ticket #77", self.accepted())
        self.assertIn("job j1 is done and ticket #77 is still open", self.ok("status"))
        self.ticket(state="closed")
        self.assertNotIn("Tickets", self.ok("status"))

    def test_a_merge_elsewhere_says_to_close_the_ticket(self):
        self.queue()
        self.ticket()
        self.brief("j1")
        self.assertIn("close ticket #77", self.ok(*self.job("done-elsewhere", "j1", "--text", "merged in 12")))

    def test_a_job_with_no_ticket_says_nothing(self):
        self.queue()
        self.ticket()
        self.commit()
        self.unticketed()
        self.assertNotIn("tickets", self.draft())
        self.assertNotIn("Tickets", self.ok("status"))

    def test_a_project_with_no_charter_queue_says_nothing(self):
        self.brief("j1")
        self.assertNotIn("tickets", self.draft())
        self.assertNotIn("Tickets", self.ok("status"))
        self.assertEqual(len(self.ok("progress", "--plugin", "foundry").splitlines()), 1)

    def test_a_queue_that_is_not_ticket_files_says_nothing(self):
        self.queue({"kind": "github", "dir": "queue"})
        self.ticket()
        self.commit()
        self.brief("j1")
        self.assertNotIn("tickets", self.draft())


if __name__ == "__main__":
    unittest.main()
