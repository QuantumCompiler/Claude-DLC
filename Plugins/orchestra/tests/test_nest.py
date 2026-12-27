"""Nested sessions: titles, a Lead's brief and jobs, and each Drafter from its first prompt to its accepted work
(orchestra.py nest)."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestra  # noqa: E402
from orchestra_core import conduct, nest, titles  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

WORDS = 'Ship it.\n  "Merge nothing" yet -- café'
TASK = "Add the frobnicator to the sampler"


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                    "-c", "core.hooksPath=/dev/null", "-C", str(folder), *args], check=True, capture_output=True)


class NestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(os.path.realpath(self.tmp.name))
        self.data, self.repo, self.tree = base / "data", base / "repo", base / "tree"
        self.base = base
        self.data.mkdir()
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "docs").mkdir()
        (self.repo / "src" / "a.py").write_text("A = 1\n")
        (self.repo / "docs" / "x.md").write_text("x\n")
        git(self.repo, "init", "-q")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "start")
        git(self.repo, "worktree", "add", "-q", "-b", "job", str(self.tree))
        self.area = self.tree / "src"
        patch = mock.patch.dict(os.environ, {"ORCHESTRA": "", "ORCHESTRA_GATES": "", "CLAUDE_HUB_DIR": ""})
        patch.start()
        self.addCleanup(patch.stop)

    def settings(self, **values):
        cfg.save(self.data, self.repo, "user", {f"nest.{k}": str(v) for k, v in values.items()}, [])

    def nest(self, *args):
        out = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.repo), "nest", *args])
        return code, out.getvalue()

    def ok(self, *args):
        code, out = self.nest(*args)
        self.assertEqual(code, 0, out)
        return out

    def refused(self, *args):
        code, out = self.nest(*args)
        self.assertEqual(code, 1, out)
        return out

    def brief(self, *ids):
        path = self.base / "jobs.json"
        path.write_text(json.dumps({"jobs": [{"id": i, "task": TASK, "ticket": "77", "activity": "implement",
                                              "done": "tests pass"} for i in ids],
                                    "user_words": WORDS, "permissions": []}))
        return json.loads(self.ok("lead-brief", "--plugin", "foundry", "--jobs", str(path)))

    def job(self, action, job="j1", *more):
        return (action, "--plugin", "foundry", "--job", job, *more)

    def draft(self, job="j1", check="true"):
        return json.loads(self.ok(*self.job("draft", job, "--area", str(self.area), "--check", check)))

    def mark(self, prompt, session="s1"):
        """Run the real Drafter gate hook on a Drafter's first prompt."""
        subprocess.run([sys.executable, str(ROOT / "scripts" / "drafter_gate.py"), "user-prompt"], check=True,
                       input=json.dumps({"session_id": session, "prompt": prompt}), capture_output=True, text=True,
                       env={**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data)})

    def prepared(self, job="j1", check="true"):
        made = self.draft(job, check)
        self.mark(made["prompt"])
        self.ok(*self.job("confirm", job))
        return made

    def ignore(self):
        (self.repo / ".git" / "info" / "exclude").write_text("*.log\nnested/\n")

    def jobs_file(self):
        return next(self.data.glob("leads/*/foundry/jobs.jsonl"))

    def passed(self, job="j1"):
        self.ok(*self.job("diff", job))
        self.assertIn("Recorded: pass.", self.ok(*self.job("check", job)))


class OffTest(NestCase):
    def test_every_action_refuses_and_writes_nothing(self):
        for action in ("lead-brief", "next", "draft", "started", "confirm", "diff", "explain", "check", "accept",
                       "drop", "note", "jobs", "retitle", "drafters", "round", "move-up", "start-result", "starts",
                       "fallback", "stalled"):
            out = self.refused(action, "--plugin", "foundry", "--job", "j1", "--text", "t")
            self.assertIn("nest.enabled", out)
            self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertEqual(list(self.data.rglob("*")), [])
        self.assertIn("Nesting: off", self.ok("status"))

    def test_orchestra_off_refuses_too(self):
        self.settings(enabled="on")
        with mock.patch.dict(os.environ, {"ORCHESTRA": "off"}):
            self.assertIn("Orchestra is off", self.refused("note", "--plugin", "foundry", "--text", "t"))
        self.assertFalse((self.data / "leads").exists())

    def test_conductor_rules_are_unchanged_when_off(self):
        values = cfg.load_defaults()
        without = {k: v for k, v in values.items() if not k.startswith("nest.")}
        off = conduct.rules(values)
        self.assertEqual(off, conduct.rules(without))
        on = conduct.rules({**values, "nest.enabled": True}).split("\n")
        added = [line for line in on if "nest.md" in line]
        self.assertEqual(len(added), 1)
        on.remove(added[0])
        self.assertEqual("\n".join(on), off)

    def test_drafter_permission_mode_takes_two_words(self):
        with self.assertRaises(cfg.SettingsError):
            self.settings(drafter_permission_mode="bypassPermissions")


class TitleTest(NestCase):
    def test_each_role(self):
        self.assertEqual(self.ok("title", "--role", "conductor").strip(), "Conductor")
        self.assertEqual(self.ok("title", "--role", "lead", "--plugin", "foundry").strip(), "Foundry Lead")
        self.assertEqual(self.ok("title", "--role", "drafter", "--plugin", "compass", "--ticket", "76",
                                 "--activity", "research").strip(), "Compass Drafter - 76 Researching")

    def test_suffixes_in_order(self):
        self.assertEqual(titles.drafter("foundry", "77", "fix", number=2, attempt=2, moved_up=True),
                         "Foundry Drafter - 77 Fixing 2 (try 2) (Sonnet)")

    def test_only_the_short_name_is_cut(self):
        title = titles.drafter("charter", "a very long short name " * 5, "spec-to-tickets", number=2, attempt=3)
        self.assertLessEqual(len(title), titles.MAX_TITLE)
        self.assertTrue(title.startswith("Charter Drafter - a very"), title)
        self.assertTrue(title.endswith(" Planning 2 (try 3)"), title)

    def test_unknown_activity_names_the_known_ones(self):
        out = self.refused("title", "--role", "drafter", "--plugin", "foundry", "--ticket", "1", "--activity", "juggle")
        self.assertIn("foundry:implement", out)


class LeadTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")

    def test_brief(self):
        made = self.brief("j1")
        self.assertEqual(made["title"], "Foundry Lead")
        self.assertTrue(made["model"].startswith("claude-sonnet"), made["model"])
        self.assertEqual(made["prompt"].splitlines()[0], "[orchestra: conductor-started session]")
        self.assertIn(WORDS, made["prompt"])
        self.assertIn("merge nothing", made["prompt"])
        self.assertIn(str(ROOT / "skills" / "conduct" / "references" / "nest.md"), made["prompt"])
        self.assertEqual(json.loads(self.jobs_file().read_text())["state"], "todo")

    def test_batch_limit_and_context_percent(self):
        self.settings(batch_max_jobs=1)
        self.brief("j1", "j2")
        self.assertIn('"j1"', self.ok("next", "--plugin", "foundry"))
        self.assertIn("what is left: j1, j2", self.refused("next", "--plugin", "foundry", "--context-percent", "60"))
        self.prepared()
        self.passed()
        self.ok(*self.job("accept"))
        self.assertIn("batch_max_jobs", self.refused("next", "--plugin", "foundry"))
        self.assertIn("Start no Drafter.", self.refused(*self.job("draft", "j2", "--area", str(self.area))))
        self.brief("j2")  # a new Lead
        self.assertIn('"j2"', self.ok("next", "--plugin", "foundry"))

    def test_parallel_limit(self):
        self.brief("j1", "j2")
        self.draft()
        self.assertIn("parallel_drafters", self.refused(*self.job("draft", "j2", "--area", str(self.area))))
        self.ok(*self.job("drop"))
        self.draft("j2")

    def test_a_corrupt_jobs_file_is_not_overwritten(self):
        self.brief("j1")
        path = self.jobs_file()
        path.write_text("{oops\n")
        for args in (("jobs", "--plugin", "foundry"), self.job("draft", "j1", "--area", str(self.area))):
            self.assertIn("cannot be parsed", self.refused(*args))
        jobs = self.base / "jobs.json"
        self.refused("lead-brief", "--plugin", "foundry", "--jobs", str(jobs))
        self.assertEqual(path.read_text(), "{oops\n")


class DrafterTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")
        self.brief("j1")

    def test_the_first_prompt_has_the_header_and_no_work(self):
        made = self.draft()
        self.assertEqual(made["prompt"].splitlines()[:5], [
            "[orchestra: drafter]", "job: j1-d1", f"area: {self.area}", "activity: foundry:implement", ""])
        self.assertNotIn(TASK, made["prompt"])
        self.assertEqual(made["permission_mode"], "acceptEdits")
        self.assertEqual(made["title"], "Foundry Drafter - 77 Coding")
        self.mark(made["prompt"])
        self.assertIn("Confirmed", self.ok(*self.job("confirm")))

    def test_haiku_kinds(self):
        self.settings(haiku_kinds="foundry:implement")
        self.assertTrue(self.draft()["model"].startswith("claude-haiku"))

    def test_confirm_without_a_mark(self):
        made = self.draft()
        self.assertIn("Give this Drafter no work.", self.refused(*self.job("confirm")))
        self.mark(made["prompt"])
        self.assertIn("Confirmed", self.ok(*self.job("confirm")))  # it had had no work

    def test_a_confirmed_drafter_whose_mark_goes_is_closed(self):
        made = self.prepared()
        (self.data / "drafters" / "s1.json").unlink()
        self.refused(*self.job("confirm"))
        self.mark(made["prompt"], "s1")
        self.assertIn("closed to more work", self.refused(*self.job("confirm")))

    def test_confirm_with_two_marks(self):
        made = self.draft()
        self.mark(made["prompt"], "s1")
        self.mark(made["prompt"], "s2")
        self.assertIn("2 sessions", self.refused(*self.job("confirm")))

    def test_confirm_when_the_session_changes(self):
        made = self.prepared()
        (self.data / "drafters" / "s1.json").unlink()
        self.mark(made["prompt"], "s2")
        self.assertIn("not the one confirmed before", self.refused(*self.job("confirm")))

    def test_a_retry_gets_a_new_id_and_title(self):
        self.draft()
        self.ok(*self.job("drop"))
        made = self.draft()
        self.assertIn("job: j1-d2", made["prompt"])
        self.assertEqual(made["title"], "Foundry Drafter - 77 Coding (try 2)")

    def test_started_records_and_checks_the_nesting(self):
        self.draft()
        self.ok(*self.job("started", "j1", "--session-id", "local_1", "--nested-under", "lead", "--lead", "lead"))
        self.assertEqual(json.loads(self.ok("drafters", "--plugin", "foundry")), ["local_1"])
        self.ok(*self.job("drop"))
        self.draft()
        self.refused(*self.job("started", "j1", "--session-id", "local_2", "--nested-under", "x", "--lead", "lead"))
        self.assertIn("no open Drafter", self.refused(*self.job("confirm")))

    def test_accepted_work(self):
        (self.tree / "docs" / "x.md").write_text("changed before the draft\n")
        (self.repo / "stray.txt").write_text("there before the draft\n")
        self.prepared(check="echo checked-here")
        (self.area / "a.py").write_text("A = 2\n")
        (self.area / "new.py").write_text("NEW = True\n")
        shown = self.ok(*self.job("diff"))
        self.assertIn("+A = 2", shown)
        self.assertIn("NEW = True", shown)
        self.assertNotIn("before the draft", shown)
        out = self.ok(*self.job("check"))
        self.assertIn("checked-here", out)
        self.assertIn("Exit code: 0", out)
        self.ok(*self.job("accept", "j1", "--branch", "job", "--pr", "5"))
        self.assertEqual(json.loads(self.jobs_file().read_text())["state"], "done")
        self.assertIn("PR 5", self.jobs_file().with_name("handover.md").read_text())

    def test_check_needs_the_diff_of_the_current_content(self):
        self.prepared()
        self.assertIn("run diff", self.refused(*self.job("check")))
        self.ok(*self.job("diff"))
        (self.area / "a.py").write_text("A = 3\n")
        self.assertIn("run diff", self.refused(*self.job("check")))

    def test_accept_needs_a_pass(self):
        self.prepared(check="exit 3")
        self.assertIn("Accept nothing.", self.refused(*self.job("accept")))
        self.ok(*self.job("diff"))
        out = self.ok(*self.job("check"))
        self.assertIn("Exit code: 3", out)
        self.assertIn("Recorded: fail (1 failed in a row).", out)
        self.assertIn("not a pass", self.refused(*self.job("accept")))

    def test_accept_needs_a_check_after_the_last_diff_of_the_content(self):
        self.prepared()
        self.passed()
        self.ok(*self.job("diff"))
        self.assertIn("run check", self.refused(*self.job("accept")))
        self.ok(*self.job("check"))
        (self.area / "a.py").write_text("A = 3\n")
        self.assertIn("changed since diff", self.refused(*self.job("accept")))

    def test_check_prints_the_last_lines_of_output(self):
        self.prepared(check="i=0; while [ $i -lt 150 ]; do echo line-$i; i=$((i+1)); done")
        self.ok(*self.job("diff"))
        lines = self.ok(*self.job("check")).splitlines()
        self.assertNotIn("line-49", lines)
        self.assertIn("line-50", lines)
        self.assertIn("line-149", lines)

    def test_a_check_that_times_out_fails(self):
        self.prepared(check="sleep 30")
        self.ok(*self.job("diff"))
        out = self.ok(*self.job("check", "j1", "--timeout", "1"))
        self.assertIn("Timed out after 1 seconds.", out)
        self.assertIn("Recorded: fail", out)
        self.assertIn("not a pass", self.refused(*self.job("accept")))

    def test_no_check_command_records_a_pass(self):
        self.prepared(check="")
        self.ok(*self.job("diff"))
        self.assertIn("nothing is run", self.ok(*self.job("check")))
        self.ok(*self.job("accept"))

    def test_a_check_that_writes_outside_the_area_stops_the_job(self):
        self.prepared(check="echo y > docs/x.md")
        self.ok(*self.job("diff"))
        self.assertIn("stopped", self.refused(*self.job("check")))
        self.assertEqual(json.loads(self.jobs_file().read_text())["state"], "stopped")

    def test_a_check_that_changes_the_area_records_no_result(self):
        self.prepared(check="echo 'A = 9' > src/a.py")
        self.ok(*self.job("diff"))
        self.assertIn("not recorded", self.refused(*self.job("check")))
        self.ok(*self.job("diff"))
        self.assertIn("not a pass", self.refused(*self.job("accept")))

    def test_ignored_files(self):
        self.ignore()
        (self.area / "old.log").write_text("there before\n")
        self.prepared()
        self.passed()
        self.assertNotIn("old.log", self.ok(*self.job("diff")))
        self.ok(*self.job("check"))
        (self.area / "new.log").write_text("secret-content\n")
        self.assertIn("src/new.log", self.refused(*self.job("accept")))
        shown = self.ok(*self.job("diff"))
        self.assertIn("src/new.log", shown)
        self.assertNotIn("secret-content", shown)
        self.assertIn("src/new.log", self.refused(*self.job("check")))
        self.assertIn("not an unexplained", self.refused(*self.job("explain", "j1", "--files", "src/old.log")))
        self.ok(*self.job("explain", "j1", "--files", "src/new.log"))
        self.ok(*self.job("check"))
        (self.area / "new.log").write_text("changed after explain\n")
        self.assertIn("src/new.log", self.refused(*self.job("accept")))
        self.ok(*self.job("explain", "j1", "--files", "src/new.log"))
        (self.area / "old.log").write_text("changed\n")
        self.assertIn("src/old.log", self.refused(*self.job("accept")))
        self.ok(*self.job("explain", "j1", "--files", "src/old.log"))
        (self.area / "new.log").unlink()
        self.ok(*self.job("accept"))

    def test_a_retry_keeps_the_earlier_drafters_record_of_ignored_files(self):
        self.ignore()
        (self.area / "old.log").write_text("there before\n")
        self.prepared()
        (self.area / "read.log").write_text("read\n")
        (self.area / "unread.log").write_text("unread\n")
        self.ok(*self.job("explain", "j1", "--files", "src/read.log"))
        self.ok(*self.job("drop"))
        self.mark(self.draft()["prompt"], "s2")
        shown = self.ok(*self.job("diff"))
        self.assertIn("src/unread.log", shown)
        self.assertNotIn("old.log", shown)
        self.assertNotIn("src/read.log", shown)

    def test_files_in_an_ignored_nested_checkout(self):
        self.ignore()
        nested = self.area / "nested"
        nested.mkdir()
        git(nested, "init", "-q")
        (nested / "inner.txt").write_text("there before\n")
        self.prepared()
        self.passed()
        (nested / "inner.txt").write_text("changed\n")
        self.assertIn("src/nested/inner.txt", self.refused(*self.job("accept")))
        self.ok(*self.job("explain", "j1", "--files", "src/nested/inner.txt"))
        self.ok(*self.job("accept"))

    def test_files_the_check_creates_are_explained(self):
        self.ignore()
        self.prepared(check="echo run >> src/check.log")
        self.passed()
        self.assertNotIn("check.log", self.ok(*self.job("diff")))
        self.ok(*self.job("check"))
        self.ok(*self.job("accept"))

    def test_draft_refuses_an_area_with_too_many_ignored_files(self):
        self.ignore()
        for name in ("a.log", "b.log"):
            (self.area / name).write_text("x\n")
        with mock.patch.object(nest, "MOST_IGNORED", 1):
            self.assertIn("smaller area", self.refused(*self.job("draft", "j1", "--area", str(self.area))))

    def test_ready_and_result_are_not_actions(self):
        for action in ("ready", "result"):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.nest(*self.job(action))

    def outside(self, path):
        self.prepared()
        self.passed()
        path.write_text("outside the area\n")
        self.assertIn(str(path), self.refused(*self.job("accept")))
        self.assertIn("stopped", self.refused(*self.job("diff")))
        self.assertEqual(json.loads(self.jobs_file().read_text())["state"], "stopped")

    def test_a_change_outside_the_area_in_the_worktree(self):
        self.outside(self.tree / "docs" / "x.md")

    def test_a_change_outside_the_area_in_the_main_checkout(self):
        self.outside(self.repo / "stray.txt")

    def test_diff_refuses_a_change_outside_the_area(self):
        self.prepared()
        (self.repo / "docs" / "x.md").write_text("outside\n")
        out = self.refused(*self.job("diff"))
        self.assertIn(str(self.repo / "docs" / "x.md"), out)

    def test_retitle_leaves_a_title_the_user_changed(self):
        self.draft()
        self.assertIn("Leave the title", self.refused(*self.job("retitle", "j1", "--current", "My own name",
                                                               "--activity", "fix")))
        new = self.ok(*self.job("retitle", "j1", "--current", "Foundry Drafter - 77 Coding", "--activity", "fix"))
        self.assertEqual(new.strip(), "Foundry Drafter - 77 Fixing")


TRIGGERS = ("cannot", "false-claim", "outside-area", "same-finding", "failed-checks", "limit")


class RoundTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on", batch_max_jobs=20)

    def shown(self, job, session):
        """A confirmed Drafter whose diff has been printed."""
        made = self.draft(job, "false")
        self.mark(made["prompt"], session)
        self.ok(*self.job("confirm", job))
        self.ok(*self.job("diff", job))
        return made

    def round(self, job, *more):
        return self.ok(*self.job("round", job, *more)).strip()

    def fail_check(self, job):
        self.assertIn("Recorded: fail", self.ok(*self.job("check", job)))

    def trigger(self, name, job):
        if name in ("cannot", "false-claim", "outside-area"):
            return self.round(job, f"--{name}")
        if name == "same-finding":
            self.round(job, "--findings", "a")
            return self.round(job, "--findings", "b,a")
        if name == "failed-checks":
            self.fail_check(job)
            self.assertEqual(self.round(job, "--findings", "a"), "Round 1 of 2: send it by message")
            self.fail_check(job)
            return self.round(job, "--findings", "b")
        self.assertEqual(self.round(job, "--findings", "a"), "Round 1 of 2: send it by message")
        self.assertEqual(self.round(job, "--findings", "b"), "Round 2 of 2: send it by message")
        return self.round(job, "--findings", "c")

    def each_trigger(self, start):
        jobs = [f"j{n}" for n in range(len(TRIGGERS))]
        self.brief(*jobs)
        for job, name in zip(jobs, TRIGGERS):
            with self.subTest(name):
                self.shown(job, f"s-{job}")
                self.assertTrue(self.trigger(name, job).startswith(start))
                self.assertIn("no further round", self.refused(*self.job("round", job, "--findings", "z")))
                self.assertIn("not a pass" if name == "failed-checks" else "Accept nothing.",
                              self.refused(*self.job("accept", job)))
                self.ok(*self.job("drop", job))

    def test_every_trigger_moves_a_haiku_drafter_up(self):
        self.settings(haiku_kinds="foundry:implement")
        self.each_trigger("Move up: ")

    def test_every_trigger_makes_a_sonnet_drafter_ask(self):
        self.each_trigger("Stop: ask the Conductor (")

    def test_a_round_needs_a_finding_a_current_diff_and_a_clean_outside(self):
        self.brief("j1")
        made = self.draft()
        self.mark(made["prompt"])
        self.assertIn("run diff", self.refused(*self.job("round", "j1", "--findings", "a")))
        self.ok(*self.job("diff"))
        self.assertIn("needs a finding", self.refused(*self.job("round")))
        (self.area / "a.py").write_text("A = 3\n")
        self.assertIn("run diff", self.refused(*self.job("round", "j1", "--findings", "a")))
        (self.tree / "docs" / "x.md").write_text("outside\n")
        self.assertIn("stopped", self.refused(*self.job("round", "j1", "--findings", "a")))

    def moved(self, written=None):
        """A Haiku Drafter moved up; `written` is a file in the area that appears just before."""
        self.settings(haiku_kinds="foundry:implement")
        self.brief("j1")
        self.shown("j1", "s1")
        self.ok(*self.job("started", "j1", "--session-id", "local_1", "--nested-under", "lead", "--lead", "lead"))
        self.assertIn("no move-up", self.refused(*self.job("move-up")))
        (self.area / "a.py").write_text("A = 2\n")
        self.ok(*self.job("diff"))
        self.round("j1", "--findings", "a", "--cannot")
        if written:
            (self.area / written).write_text("x\n")
        return json.loads(self.ok(*self.job("move-up")))

    def test_move_up_keeps_unexplained_files_unexplained(self):
        self.ignore()
        self.mark(self.moved("new.log")["prompt"], "s2")
        self.assertIn("src/new.log", self.ok(*self.job("diff")))

    def test_move_up_prepares_a_sonnet_drafter(self):
        made = self.moved()
        self.assertTrue(made["model"].startswith("claude-sonnet"), made["model"])
        self.assertEqual(made["title"], "Foundry Drafter - 77 Coding (Sonnet)")
        self.assertIn("job: j1-d2", made["prompt"])
        self.assertEqual(made["findings"], ["a"])
        self.mark(made["prompt"], "s2")
        self.ok(*self.job("confirm"))
        self.assertIn("+A = 2", self.ok(*self.job("diff")))
        self.ok(*self.job("started", "j1", "--session-id", "local_2", "--nested-under", "lead", "--lead", "lead"))
        self.assertEqual(json.loads(self.ok("drafters", "--plugin", "foundry")), ["local_1", "local_2"])
        new = self.ok(*self.job("retitle", "j1", "--current", made["title"], "--activity", "fix"))
        self.assertEqual(new.strip(), "Foundry Drafter - 77 Fixing (Sonnet)")

    def test_a_refused_move_up_keeps_the_same_session(self):
        self.moved()
        job = json.loads(self.jobs_file().read_text())
        job["drafters"][0]["rounds"] = 2
        self.jobs_file().write_text(json.dumps(job) + "\n")
        kept = json.loads(self.ok(*self.job("move-up", "j1", "--refused")))
        self.assertEqual(kept["session_id"], "local_1")
        self.assertTrue(kept["model"].startswith("claude-sonnet"), kept["model"])
        self.assertEqual(kept["title"], "Foundry Drafter - 77 Coding (Sonnet)")
        record = json.loads(self.jobs_file().read_text().splitlines()[0])["drafters"][0]
        self.assertEqual({k: record[k] for k in ("rounds", "findings", "earlier_rounds", "earlier_findings")},
                         {"rounds": 0, "findings": [], "earlier_rounds": 2, "earlier_findings": ["a"]})
        self.assertIn("j1-d1", self.ok(*self.job("confirm")))
        self.assertEqual(self.round("j1", "--findings", "a"), "Round 1 of 2: send it by message")
        self.assertTrue(self.round("j1", "--cannot").startswith("Stop: ask the Conductor"))

    def test_a_retry_after_a_move_up_is_the_second_try(self):
        self.moved()
        self.ok(*self.job("drop"))
        self.assertEqual(self.draft()["title"], "Foundry Drafter - 77 Coding (try 2)")

    def test_a_retry_after_a_refused_move_up_is_the_second_try(self):
        self.moved()
        self.ok(*self.job("move-up", "j1", "--refused"))
        self.ok(*self.job("drop"))
        self.assertEqual(self.draft()["title"], "Foundry Drafter - 77 Coding (try 2)")


class StalledTest(NestCase):
    def test_jobs_with_no_working_lead_or_drafter(self):
        self.settings(enabled="on")
        self.brief("j1", "j2")
        self.assertIn("Lead: not recorded", self.ok("stalled", "--working", "none"))
        self.draft()
        self.ok(*self.job("started", "j1", "--session-id", "local_1", "--nested-under", "local_L", "--lead", "local_L"))
        out = self.ok("stalled", "--working", "none")
        self.assertIn("foundry  j1  running  Lead: local_L", out)
        self.assertIn("foundry  j2  todo  Lead: local_L", out)
        self.assertEqual(self.ok("stalled", "--working", "local_L").strip(), "No stalled Lead.")
        out = self.ok("stalled", "--working", "local_1,other")
        self.assertNotIn("j1", out)
        self.assertIn("j2", out)


if __name__ == "__main__":
    unittest.main()
