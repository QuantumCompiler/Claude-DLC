"""Tests of `ci.py clean-branches`. Throwaway repositories only: a bare origin, a clone and worktrees; gh is faked."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("ci_clean", ROOT / "scripts" / "ci.py")
ci = importlib.util.module_from_spec(_spec)
sys.modules["ci_clean"] = ci
_spec.loader.exec_module(ci)

OLD = "2001-01-01T00:00:00 +0000"


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(os.path.realpath(temp.name))
        (self.temp / "user").mkdir()
        env = {"HOME": str(self.temp / "user"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@localhost",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@localhost"}
        self.patch(mock.patch.dict(os.environ, env))
        self.data = self.temp / "data"
        self.prs, self.asked, self.answer, self.before_answer = [], [], None, None
        self.patch(mock.patch.object(ci, "gh_run", self.fake_gh))
        self.origin, self.work = self.temp / "origin.git", self.temp / "work"
        self.git(self.temp, "init", "--quiet", "--bare", "-b", "main", str(self.origin))
        self.git(self.temp, "clone", "--quiet", str(self.origin), str(self.work))
        self.git(self.work, "symbolic-ref", "HEAD", "refs/heads/main")
        self.first = self.commit("a.txt")
        self.git(self.work, "push", "--quiet", "origin", "main")

    def patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_gh(self, argv, cwd):
        self.asked.append(argv)
        if self.before_answer:
            self.before_answer()
        if self.answer is not None:
            return subprocess.CompletedProcess(argv, *self.answer)
        return subprocess.CompletedProcess(argv, 0, json.dumps(self.prs), "")

    def git(self, folder, *words):
        return subprocess.run(["git", "-C", str(folder), *words], check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, name, folder=None):
        folder = folder or self.work
        (folder / name).write_text(f"{name}\n")
        self.git(folder, "add", "-A")
        self.git(folder, "commit", "--quiet", "-m", name)
        return self.git(folder, "rev-parse", "HEAD")

    def branch(self, name, own=False, push=True, old=True):
        """A branch from main, with a commit of its own when `own`; its tip."""
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": OLD} if old else {}):
            self.git(self.work, "branch", name, "main")
            if own:
                self.git(self.work, "checkout", "--quiet", name)
                self.commit(f"{name.replace('/', '-')}.txt")
                self.git(self.work, "checkout", "--quiet", "main")
            if push:
                self.git(self.work, "push", "--quiet", "origin", f"refs/heads/{name}:refs/heads/{name}")
        return self.git(self.work, "rev-parse", f"refs/heads/{name}")

    def pr(self, name, tip, state="MERGED", cross=False, base="main"):
        self.prs.append({"number": len(self.prs) + 1, "headRefName": name, "headRefOid": tip, "baseRefName": base,
                         "state": state, "isCrossRepository": cross})

    def heads(self, folder):
        return set(self.git(folder, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads/").splitlines())

    def assert_there(self, name, local=True, remote=True):
        self.assertEqual((name in self.heads(self.work), name in self.heads(self.origin)), (local, remote), name)

    def call(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ci.main([str(w) for w in words])
        return code, out.getvalue(), err.getvalue()

    def clean(self, *extra):
        return self.call("clean-branches", "--repo", self.work, "--orchestra-data", self.data, *extra)

    def log(self):
        file = self.data / "clean-branches.log"
        return [line.split("\t")[1:] for line in file.read_text().splitlines()] if file.exists() else []

    def record(self, *drafters, **job):
        folder = self.data / "leads" / "project" / "orchestra"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "jobs.jsonl", "a") as out:
            out.write(json.dumps({"id": "j", "state": "done", "batch": 1, "drafters": list(drafters), **job}) + "\n")


class Finished(Case):
    def test_a_tip_in_main_is_deleted_here_and_on_origin(self):
        tip = self.branch("done")
        self.git(self.work, "config", "branch.done.remote", "origin")
        code, out, err = self.clean()
        self.assertEqual(code, 0, out + err)
        self.assert_there("done", local=False, remote=False)
        self.assertEqual(self.log(), [["local", "refs/heads/done", tip], ["remote", "refs/heads/done", tip]])
        self.assertNotIn("branch.done.", self.git(self.work, "config", "--local", "--list"))
        self.assertEqual(out.splitlines(), ["clean-branches: deleted 1 local and 1 remote of 4 branches"])

    def test_a_pull_request_merged_at_the_tip(self):
        tip = self.branch("squashed", own=True, old=False)
        self.pr("squashed", tip)
        self.assertEqual(self.clean()[0], 0)
        self.assert_there("squashed", local=False, remote=False)

    def test_local_and_remote_are_judged_each_by_its_own_tip(self):
        tip = self.branch("topic", own=True)
        self.pr("topic", tip)
        self.git(self.work, "checkout", "--quiet", "topic")
        self.commit("more.txt")
        self.git(self.work, "checkout", "--quiet", "main")
        self.assertEqual(self.clean()[0], 0)
        self.assert_there("topic", local=True, remote=False)

    def test_a_pull_request_merged_into_another_branch_does_not_count(self):
        self.pr("stacked", self.branch("stacked", own=True), base="other")
        self.assertEqual(self.clean()[0], 0)
        self.assert_there("stacked")

    def test_a_pull_request_from_a_fork_does_not_count(self):
        for name, cross in (("forked", True), ("unsaid", None)):
            self.pr(name, self.branch(name, own=True), cross=cross)
        self.assertEqual(self.clean()[0], 0)
        self.assert_there("forked")
        self.assert_there("unsaid")


class Never(Case):
    def kept(self, name, **where):
        code, out, err = self.clean()
        self.assertEqual(code, 0, out + err)
        self.assert_there(name, **where)

    def test_main_even_when_head_is_elsewhere(self):
        self.git(self.work, "checkout", "--quiet", "--detach")
        self.kept("main")

    def test_the_branch_at_head(self):
        self.branch("here")
        self.git(self.work, "checkout", "--quiet", "here")
        self.kept("here")

    def test_a_branch_in_a_worktree(self):
        self.branch("held")
        self.git(self.work, "worktree", "add", "--quiet", str(self.temp / "tree"), "held")
        self.kept("held")

    def test_a_branch_being_rebased(self):
        self.branch("moving")
        folder = self.work / ".git" / "rebase-merge"
        folder.mkdir()
        (folder / "head-name").write_text("refs/heads/moving\n")
        self.kept("moving")

    def test_an_open_pull_request(self):
        tip = self.branch("open")
        self.pr("open", tip, state="MERGED")
        self.pr("open", tip, state="OPEN", base="main")
        self.kept("open")

    def test_the_base_of_an_open_pull_request(self):
        self.branch("base")
        self.pr("child", self.first, state="OPEN", base="base")
        self.kept("base")

    def test_unmerged_commits(self):
        self.branch("work", own=True)
        self.kept("work")

    def test_a_young_branch_with_nothing_of_its_own(self):
        self.branch("new", old=False)
        self.kept("new")

    def test_an_age_that_cannot_be_told(self):
        self.branch("unlogged", push=False)
        (self.work / ".git" / "logs" / "refs" / "heads" / "unlogged").unlink()
        self.kept("unlogged", remote=False)

    def test_an_expired_reflog_is_old(self):
        self.branch("expired", push=False)
        (self.work / ".git" / "logs" / "refs" / "heads" / "expired").write_text("")
        self.kept("expired", local=False, remote=False)

    def test_a_base_branch_while_its_work_branch_exists(self):
        self.branch("orchestra/chore/base-one")
        self.branch("orchestra/chore/work-one", own=True)
        self.kept("orchestra/chore/base-one")

    def test_a_base_branch_of_an_open_job(self):
        self.branch("orchestra/chore/base-two")
        self.record(id="two", state="running")
        self.kept("orchestra/chore/base-two")

    def test_a_base_branch_of_a_finished_job_is_deleted(self):
        self.branch("orchestra/chore/base-three")
        self.record(id="three", state="done")
        self.kept("orchestra/chore/base-three", local=False, remote=False)

    def test_the_last_branch_of_a_drafter_and_of_a_parked_job(self):
        for name in ("first", "second", "parked"):
            self.branch(name)
        self.record({"id": "j-d1", "session": "local_a", "branch": "first"})
        self.record({"id": "k-d1", "session": "local_a", "branch": "second", "handed": 1})
        self.record({"id": "p-d1", "session": "local_b"}, parked=True, kept={"branch": "parked"})
        self.assertEqual(self.clean()[0], 0)
        self.assert_there("first", local=False, remote=False)
        self.assert_there("second")
        self.assert_there("parked")


class Moved(Case):
    def test_a_branch_that_moved_after_it_was_looked_at_stays(self):
        self.branch("late")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": OLD}):
            main = self.commit("b.txt")
        self.git(self.work, "push", "--quiet", "origin", "main")

        def move():
            self.git(self.work, "update-ref", "refs/heads/late", main)
            self.git(self.origin, "update-ref", "refs/heads/late", main)

        self.before_answer = move
        code, out, err = self.clean()
        self.assertEqual(code, 1, out + err)
        self.assert_there("late")
        self.assertIn("NOT deleted: local late, remote late", out)


class Unreadable(Case):
    def setUp(self):
        super().setUp()
        self.branch("done")

    def nothing_deleted(self, words):
        code, out, err = self.clean()
        self.assertEqual(code, 2, out + err)
        self.assertIn(words, err)
        self.assert_there("done")

    def test_gh_fails(self):
        self.answer = (1, "", "HTTP 403")
        self.nothing_deleted("could not list")

    def test_gh_says_something_else(self):
        for said in ("no", "{}", '[{"headRefName": "done"}]'):
            self.answer = (0, said, "")
            self.nothing_deleted("no readable list")

    def test_a_list_that_may_be_cut_off(self):
        self.pr("other", self.first)
        with mock.patch.object(ci, "PR_LIMIT", 1):
            self.nothing_deleted("cut off")

    def test_origin_cannot_be_reached(self):
        self.git(self.work, "remote", "set-url", "origin", str(self.temp / "gone.git"))
        self.nothing_deleted("failed")

    def test_the_fetch_fails(self):
        real = ci.git_out

        def fail(folder, *words):
            if words[0] == "fetch":
                raise ci.Refused("git fetch failed: no")
            return real(folder, *words)

        with mock.patch.object(ci, "git_out", fail):
            self.nothing_deleted("git fetch failed")

    def test_records_that_cannot_be_read(self):
        self.record({"id": "j-d1", "session": "local_a", "branch": "other"})
        with open(self.data / "leads" / "project" / "orchestra" / "jobs.jsonl", "a") as out:
            out.write("not a job\n")
        self.nothing_deleted("records")

    def test_a_log_that_cannot_be_written(self):
        (self.data / "clean-branches.log").mkdir(parents=True)
        self.nothing_deleted("log of deletions")


class Listing(Case):
    def everything(self):
        return [self.git(folder, "for-each-ref", "--format=%(refname) %(objectname)")
                for folder in (self.work, self.origin)]

    def test_a_dry_run_changes_nothing(self):
        tip = self.branch("done")
        before = self.everything()
        code, out, err = self.clean("--dry-run")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.everything(), before)
        self.assertFalse(self.data.exists())
        self.assertIn(f"would delete local refs/heads/done {tip}", out)
        self.assertIn(f"would delete remote refs/heads/done {tip}", out)
        self.assertIn("would delete 1 local and 1 remote", out)

    def test_old_unmerged_branches_are_named(self):
        self.branch("forgotten", own=True)
        self.branch("current", own=True, old=False)
        code, out, err = self.clean()
        self.assertEqual(code, 0, out + err)
        self.assertIn("unmerged for over 14 days, not deleted: forgotten\n", out)
        self.assert_there("forgotten")

    def test_a_github_origin_is_named_to_gh(self):
        with mock.patch.object(ci, "origin_url", lambda repo: "git@github.com:someone/sample.git"):
            ci.pull_requests(self.work)
        self.assertEqual(self.asked[-1][-2:], ["--repo", "someone/sample"])


class Install(Case):
    def setUp(self):
        super().setUp()
        self.patch(mock.patch.object(ci, "process_list", lambda: ["/sbin/launchd"]))
        self.branch("done")

    def install(self):
        return self.call("install", "--repo", self.work, "--orchestra-data", self.data)

    def test_it_cleans_afterwards(self):
        code, out, err = self.install()
        self.assertEqual(code, 0, out + err)
        self.assert_there("done", local=False, remote=False)

    def test_it_does_not_fail_when_cleaning_cannot_be_done(self):
        for trouble in (ci.Refused("gh could not"), RuntimeError("boom"), KeyboardInterrupt()):
            with mock.patch.object(ci, "clean_branches", side_effect=trouble):
                code, out, err = self.install()
            self.assertEqual(code, 0, out + err)
            self.assertEqual(sum(line.startswith("clean-branches: not done") for line in out.splitlines()), 1, out)
        self.assert_there("done")


if __name__ == "__main__":
    unittest.main()
