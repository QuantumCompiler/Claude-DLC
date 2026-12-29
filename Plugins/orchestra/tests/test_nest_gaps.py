"""`nest check` compiles the area's Python files first, and `nest hand-over` looks for accepted work in the history of
the Drafter's branch: ticket 134's follow-ups."""

import json
import unittest

from test_nest import NestCase, git

OLD = "local_11111111-1111-1111-1111-111111111111"


class CompileTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")
        self.brief("j1")
        self.ran = self.base / "ran"
        self.prepared(check=f"touch '{self.ran}'")

    def record(self):
        return json.loads(self.jobs_file().read_text().splitlines()[0])

    def test_a_file_that_does_not_compile_is_reported_and_nothing_is_recorded(self):
        (self.area / "b.py").write_text("B = 1\ndef f(:\n")
        self.ok(*self.job("diff"))
        out = self.refused(*self.job("check"))
        self.assertIn("src/b.py, line 2: def f(:", out)
        self.assertIn("Send j1-d1 that line", out)
        self.assertFalse(self.ran.exists())
        record = self.record()
        self.assertNotIn("result", record["drafters"][0])
        self.assertFalse(record.get("failed_checks"))
        self.assertEqual(list(self.area.rglob("*.pyc")), [])
        self.assertIn("not a pass", self.refused(*self.job("accept")))

    def test_files_that_compile_go_on_to_the_check(self):
        (self.area / "b.py").write_text("B = 1\n")
        (self.area / "notes.txt").write_text("def f(:\n")
        self.passed()
        self.assertTrue(self.ran.exists())
        self.assertEqual(list(self.area.rglob("*.pyc")), [])


class CommittedTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on", keep_drafters="off")
        self.brief("j1", "j2")
        made = self.draft()
        self.add_tree(made)
        self.mark(made["prompt"])
        self.ok(*self.job("started", "j1", "--session-id", OLD, "--nested-under", "lead", "--lead", "lead"))
        self.ok(*self.place())
        self.ok(*self.job("confirm"))
        app = self.base / "app" / "claude-code-sessions" / "a" / "b"
        app.mkdir(parents=True)
        (app / f"{OLD}.json").write_text(json.dumps({"cliSessionId": "s1", "cwd": str(self.tree)}))
        (self.area / "new.py").write_text("NEW = 1\n")
        self.passed()
        self.ok(*self.job("accept"))

    def commit(self):
        git(self.tree, "add", "-A")
        git(self.tree, "commit", "-qm", "work")

    def hand_over(self):
        git(self.tree, "switch", "-q", "-c", "next", "main")
        return self.nest(*self.job("hand-over", "j2", "--session-id", OLD, "--area", "src", "--from", "main",
                                   "--branch", "next", "--check", "true"))

    def handed(self):
        code, out = self.hand_over()
        self.assertEqual(code, 0, out)

    def not_committed(self):
        code, out = self.hand_over()
        self.assertEqual(code, 1, out)
        self.assertIn("is not committed", out)
        self.assertIn("src/new.py", out)

    def test_work_committed_and_then_moved(self):
        self.commit()
        git(self.tree, "mv", "src/new.py", "docs/new.py")
        git(self.tree, "commit", "-qm", "moved")
        self.handed()

    def test_work_committed_and_then_removed(self):
        self.commit()
        git(self.tree, "rm", "-q", "src/new.py")
        git(self.tree, "commit", "-qm", "removed")
        self.handed()

    def test_work_never_committed(self):
        self.not_committed()

    def test_other_content_than_was_accepted(self):
        (self.area / "new.py").write_text("NEW = 2\n")
        self.commit()
        self.not_committed()

    def test_a_commit_that_is_not_in_the_history_of_the_tip(self):
        self.commit()
        git(self.tree, "branch", "kept")
        git(self.tree, "reset", "-q", "--hard", "HEAD~1")
        self.not_committed()

    def test_a_record_with_no_contents_is_checked_by_path(self):
        lines = self.jobs_file().read_text().splitlines()
        job = json.loads(lines[0])
        del job["drafters"][0]["contents"]
        self.jobs_file().write_text("\n".join([json.dumps(job)] + lines[1:]) + "\n")
        self.commit()
        git(self.tree, "rm", "-q", "src/new.py")
        git(self.tree, "commit", "-qm", "removed")
        self.handed()


if __name__ == "__main__":
    unittest.main()
