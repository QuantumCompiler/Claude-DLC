"""What the nest commands say about a Charter queue's tickets (orchestra_core/queue_tickets.py)."""

import json
import unittest

from test_nest import TASK, NestCase  # puts scripts/ on sys.path
from orchestra_core import project_key, queue_tickets
from orchestra_core import settings as cfg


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


class PublishTest(TicketCase):
    """One pull request per release, or per job, and what is said when the atlas was not published."""

    def per(self, value):
        cfg.save(self.data, self.repo, "user", {"conduct.pr_per": value}, [])

    def published(self, time="2020-01-01T00:00:00Z", key=None):
        """What Charter's `atlas.py published` records, in its data folder beside this one."""
        folder = self.data.parent / "charter-charter-local" / "published"
        folder.mkdir(parents=True, exist_ok=True)
        key = key or project_key.identify(self.repo)["key"]
        (folder / "repo-1.json").write_text(json.dumps({"project": key, "time": time}))

    def landed(self, per="release", time="2020-01-01T00:00:00Z"):
        """Job j1 accepted, job j2 waiting, the atlas last published at `time`."""
        self.per(per)
        self.queue()
        self.ticket(flags="in-progress")
        self.commit()
        self.brief("j1", "j2")
        said = self.accepted()
        if time:
            self.published(time)
        return said

    def next_job(self):
        return json.loads(self.ok("next", "--plugin", "foundry"))

    def test_one_per_release_closes_and_publishes_when_the_commit_is_on_the_branch(self):
        said = self.landed()
        self.assertIn("As soon as its commit is on the release branch", said)
        self.assertIn("close ticket #77", said)
        self.assertIn("queue/tickets/77.md", said)
        self.assertIn("with /charter:run", said)
        self.assertNotIn("when the pull request", said)

    def test_one_per_job_is_as_before(self):
        said = self.landed("job")
        self.assertIn("when the pull request of job j1 is merged, close ticket #77", said)
        self.assertNotIn("unpublished", self.next_job())
        self.assertNotIn("unpublished", self.draft("j2"))

    def test_the_projects_own_skill_is_named(self):
        skill = self.repo / ".claude" / "skills" / "atlas-publish"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("Publish.\n")
        self.assertIn("own skill (atlas-publish)", self.landed())

    def test_a_release_skill_is_named_only_when_it_does_not_name_charter_run(self):
        skills = self.repo / ".claude" / "skills"
        for name, text in (("a-release", "Publish the atlas by hand.\n"), ("b-release", "The atlas: /charter:run.\n")):
            (skills / name).mkdir(parents=True)
            (skills / name / "SKILL.md").write_text(text)
        self.assertEqual(queue_tickets._publisher(self.repo), "/charter:run")
        (skills / "b-release" / "SKILL.md").write_text("Tag it.\n")
        self.assertIn("release skill (a-release)", queue_tickets._publisher(self.repo))

    def test_next_and_a_start_name_a_landing_that_was_not_published(self):
        self.landed()
        found = self.next_job()
        self.assertEqual(found["id"], "j2")
        self.assertIn("job j1 (ticket #77)", found["unpublished"])
        self.assertIn("job j1 (ticket #77)", self.draft("j2")["unpublished"])

    def test_a_publish_since_the_landing_says_nothing(self):
        self.landed(time="2999-01-01T00:00:00Z")
        self.assertNotIn("unpublished", self.next_job())
        self.assertNotIn("unpublished", self.draft("j2"))

    def test_no_publish_on_record_says_nothing(self):
        self.landed(time=None)
        self.published(key="another-project")
        self.assertNotIn("unpublished", self.next_job())

    def test_the_last_job_is_named_when_there_is_no_next_one(self):
        self.per("release")
        self.queue()
        self.ticket(flags="in-progress")
        self.commit()
        self.brief("j1")
        self.accepted()
        self.assertIn("as soon as its commit is on the release branch", self.ok("status"))
        self.published()
        found = self.refused("next", "--plugin", "foundry")
        self.assertIn("publish the atlas first", found)
        self.assertIn("No next job", found)

    def test_no_queue_says_nothing(self):
        self.per("release")
        self.brief("j1", "j2")
        self.assertNotIn("Tickets", self.accepted())
        self.published()
        self.assertNotIn("unpublished", self.next_job())
        self.assertNotIn("unpublished", self.draft("j2"))


if __name__ == "__main__":
    unittest.main()
