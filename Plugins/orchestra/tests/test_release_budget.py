"""The release limit of Autonomous Mode (orchestra_core/release_budget.py): the criteria of ticket 130."""

import json
import os
import re
import time
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from test_autonomous import Case, approvals, autonomous, gates
from orchestra_core import nest, playbook, release_budget

START = {"tool": "mcp__ccd_session__start_session", "input": {}}
MODEL = "claude-sonnet-5"  # output $10 a million tokens: 100,000 output tokens are $1


class BudgetCase(Case):
    def setUp(self):
        super().setUp()
        self.claude = self.base / "claude"
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude)})
        patch.start()
        self.addCleanup(patch.stop)

    def path(self, session, cwd=None, agent=None):
        folder = self.claude / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(cwd or self.repo))
        if agent:
            folder = folder / session / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / (f"agent-{agent}.jsonl" if agent else f"{session}.jsonl")

    def spend(self, session, dollars, cwd=None, agent=None, ident=None, after=0.0, model=MODEL):
        """Add one call costing `dollars` to a session's transcript, `after` seconds from now."""
        when = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() + after)) + ".999Z"
        usage = {"input_tokens": 0, "output_tokens": int(dollars * 100_000), "cache_read_input_tokens": 0,
                 "cache_creation_input_tokens": 0}
        record = {"type": "assistant", "cwd": str(cwd or self.repo), "timestamp": when,
                  "message": {"id": ident or f"msg_{session}_{agent}_{time.monotonic_ns()}", "model": model,
                              "usage": usage, "content": []}}
        with open(self.path(session, cwd, agent), "a") as fh:
            fh.write(json.dumps(record) + "\n")

    def figures(self, project=None):
        return release_budget.figures(self.data, project or self.repo)

    def total(self):
        return Decimal(self.figures()["total_usd"])

    def start(self):
        return gates.check(START, self.ctx())

    def on(self, *args):
        self.terminal("on", *args)


class Total(BudgetCase):
    def test_every_session_of_the_release_is_added_once(self):
        tree = self.repo / ".claude" / "worktrees" / "w"
        self.on()
        self.spend("conductor", 1)
        self.spend("lead", 2, ident="msg_shared")
        self.spend("lead", 3, agent="a1")
        self.spend("drafter", 4, cwd=tree)
        self.spend("forked", 2, ident="msg_shared")  # the same request, copied into another transcript
        self.assertEqual(self.total(), Decimal(10))
        self.assertEqual(self.total(), Decimal(10))  # asking again counts nothing again
        self.assertLessEqual({"conductor", "lead", "drafter"}, {one["session"] for one in self.figures()["sessions"]})

    def test_another_projects_sessions_and_earlier_calls_are_left_out(self):
        other = self.make_repo("repo-other")  # its transcripts' folder starts like this project's
        self.spend("before", 9, after=-3600)
        self.on()
        self.spend("before", 1)
        self.spend("theirs", 7, cwd=other)
        self.assertEqual(self.total(), Decimal(1))

    def test_a_session_the_jobs_files_name_counts_wherever_it_ran(self):
        self.on()
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        self.spend("conductor", 5, cwd=elsewhere)
        jobs = self.data / "leads" / autonomous._who(self.repo)[0] / "orchestra" / "jobs.jsonl"
        jobs.parent.mkdir(parents=True)
        jobs.write_text(json.dumps({"id": "a", "conductor_cli": "conductor", "drafters": []}) + "\n")
        self.assertEqual(self.total(), Decimal(5))

    def test_what_was_counted_stays_counted(self):
        self.on()
        self.spend("lead", 4)
        self.assertEqual(self.total(), Decimal(4))
        self.path("lead").unlink()
        self.assertEqual(self.total(), Decimal(4))
        self.spend("lead", 1)  # a new file under the same name
        self.assertEqual(self.total(), Decimal(5))

    def test_the_command_shows_the_total_the_limit_and_the_sessions(self):
        self.on()
        self.spend("lead", 4)
        out = self.terminal("release")
        for words in ("$4.00", "$50", "lead", "Sessions counted: 1."):
            self.assertIn(words, out)

    def test_it_is_kept_where_orchestra_protects_its_files(self):
        self.on()
        self.spend("lead", 4)
        self.figures()
        [kept] = (self.data / "gates").glob("release-*.json")
        event = {"tool": "Write", "input": {"file_path": str(kept), "content": "{}"}}
        self.assertEqual(gates.check(event, self.ctx()).action, "deny")


class Limit(BudgetCase):
    def test_under_at_and_over(self):
        self.on("--limit", "10")
        self.spend("lead", 9)
        self.assertEqual(self.start().action, "allow")
        self.spend("lead", 1)
        self.assertEqual(self.start().action, "ask")
        self.spend("lead", 5)
        decision = self.start()
        self.assertEqual(decision.action, "ask")
        for words in ("$15.00", "$10", "work already running finishes"):
            self.assertIn(words, decision.reason)

    def test_work_already_running_is_not_stopped(self):
        self.on("--limit", "1")
        self.spend("lead", 2)
        event = {"tool": "Bash", "input": {"command": "ls"}}
        self.assertEqual(gates.check(event, self.ctx()).action, "allow")

    def test_the_users_yes_starts_one(self):
        self.on("--limit", "1")
        self.spend("lead", 2)
        self.say_yes(self.start().id)
        self.assertEqual(self.start().action, "allow")
        self.assertEqual(self.start().action, "ask")

    def test_a_stage_waits_too(self):
        self.on("--limit", "1")
        self.spend("lead", 2)
        self.assertEqual(gates.release_check("a new stage", self.ctx()).action, "ask")
        state = {"project": str(self.repo), "session": "s1", "next": {"agent": "foundry:draft"}, "done": False}
        with mock.patch.object(playbook, "_finish", lambda st, outcome: st.update(done=True, outcome=outcome)):
            self.assertTrue(playbook.release_limit_stop(state, self.values(), self.data))
        self.assertTrue(state["outcome"].startswith("release-limit:"))

    def test_a_ticket_waits_too(self):
        self.on("--limit", "1")
        self.spend("lead", 2)
        one = nest.Nest(SimpleNamespace(), self.data, self.values(), self.repo)
        self.assertIn("a new ticket does not start", one.release_stop())

    def unreadable(self):
        found = self.figures()
        self.assertEqual((found["total_usd"], found["at_limit"]), (None, True))
        self.assertEqual([one["session"] for one in found["unread"]], ["lead"])
        self.assertEqual(self.start().action, "ask")

    def test_a_transcript_that_cannot_be_read_counts_as_at_the_limit(self):
        self.on()
        self.path("lead").write_text("nonsense\n")
        self.unreadable()

    def test_a_call_with_no_price_counts_as_at_the_limit(self):
        self.on()
        self.spend("lead", 1, model="claude-unknown-9")
        self.unreadable()

    def test_a_line_still_being_written_is_not_an_error(self):
        self.on()
        self.spend("lead", 1)
        with open(self.path("lead"), "a") as fh:
            fh.write('{"type": "assist')
        self.assertEqual(self.total(), Decimal(1))

    def test_unticked_it_is_logged_and_goes_on(self):
        self.on("--stops", "none", "--limit", "1")
        self.spend("lead", 2)
        self.assertEqual(self.start().action, "warn")
        log = (self.data / "gates" / "log.jsonl").read_text()
        self.assertIn("release limit", log)

    def test_with_the_mode_off_nothing_is_read_or_held(self):
        self.on("--limit", "1")
        self.terminal("off")
        self.spend("lead", 2)
        with mock.patch.object(release_budget, "figures", side_effect=AssertionError("read")):
            self.assertEqual(self.start().action, "allow")
            one = nest.Nest(SimpleNamespace(), self.data, self.values(), self.repo)
            self.assertEqual(one.release_stop(), "")


class OnlyTheUser(BudgetCase):
    def test_the_suggested_50_is_shown_before_the_yes(self):
        _, out = self.asked("on")
        self.assertIn("Release limit $50 (the suggested amount)", out)

    def test_raising_the_limit_takes_a_yes(self):
        self.on()
        self.asked("limit", "60")

    def test_a_new_release_takes_a_yes_and_starts_the_count_again(self):
        self.on("--limit", "10")
        self.spend("lead", 12)
        code, out = self.command("release", "start", "--name", "two", agent=True)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.total(), Decimal(12))
        self.say_yes(re.search(r"gate call ([0-9a-f]{10})", out).group(1))
        real = time.gmtime
        with mock.patch("time.gmtime", lambda *a: real(*a) if a else real(time.time() + 30)):
            code, out = self.command("release", "start", "--name", "two", agent=True)
        self.assertEqual(code, 0, out)
        self.spend("lead", 3, after=40)
        found = self.figures()
        self.assertEqual((found["release"], found["total_usd"]), ("two", found["counted_usd"]))
        self.assertEqual(Decimal(found["total_usd"]), Decimal(3))

    def test_turning_the_mode_off_and_on_does_not_start_the_count_again(self):
        self.on()
        self.spend("lead", 4)
        first = self.figures()["since"]
        self.terminal("off")
        real = time.gmtime
        with mock.patch("time.gmtime", lambda *a: real(*a) if a else real(time.time() + 30)):
            self.terminal("on")
        self.assertEqual((self.figures()["since"], self.total()), (first, Decimal(4)))

    def test_a_release_is_listed_with_the_record(self):
        self.on()
        self.terminal("release", "start", "--name", "one")
        self.assertEqual(approvals.read(self.data)[-1]["kind"], "release")
        self.assertIn("Release 'one' started", approvals.listing(self.data)["events"][0]["text"])


if __name__ == "__main__":
    unittest.main()
