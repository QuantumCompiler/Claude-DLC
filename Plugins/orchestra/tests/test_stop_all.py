"""Stop everything and Resume (orchestra_core/stop_all.py): the criteria of ticket 133."""

import contextlib
import io
import json
import os
import re
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from test_autonomous import Case, approvals, autonomous, gates
import drafter_gate
import hook
from orchestra_core import nest, stop_all

CALLS = ({"tool": "Bash", "input": {"command": "ls"}},
         {"tool": "Write", "input": {"file_path": "/tmp/x", "content": ""}},
         {"tool": "mcp__ccd_session__start_session", "input": {}})


class StopCase(Case):
    def setUp(self):
        super().setUp()
        self.one, self.two, self.plain = self.repo, self.make_repo("two"), self.make_repo("plain")
        self.terminal("on")
        self.terminal("on", "--stops", "none", project=self.two)

    def decide(self, event, project, session="s1"):
        ctx = self.ctx(project)
        ctx.session = session
        return gates.check(event, ctx)

    def held(self, project):
        decision = self.decide(CALLS[0], project)
        return decision.gate == "stop" and decision.action == "deny"

    def hooked(self, function, payload, project):
        out = io.StringIO()
        env = {"CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_PROJECT_DIR": str(project)}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            function(payload)
        return out.getvalue()

    def tool(self, name, tool_input, project, session="new"):
        """The hook every tool call of every session passes."""
        payload = {"session_id": session, "tool_name": name, "tool_input": tool_input, "cwd": str(project)}
        return self.hooked(lambda p: drafter_gate.pre_tool(json.dumps(p)), payload, project)

    def prompt(self, text, project, session="s1"):
        payload = {"session_id": session, "prompt": text, "cwd": str(project)}
        return self.hooked(lambda p: hook.user_prompt(hook.Ctx(p)), payload, project)


class Held(StopCase):
    def test_every_session_of_every_project_in_the_mode_is_held(self):
        stop_all.stop(self.data)
        for project in (self.one, self.two):
            for session in ("conductor", "lead", "drafter"):
                for event in CALLS:
                    with self.subTest(project=project.name, session=session, tool=event["tool"]):
                        self.assertEqual(self.decide(event, project, session).gate, "stop")

    def test_a_project_not_in_the_mode_is_unaffected(self):
        before = [self.decide(event, self.plain).action for event in CALLS]
        stop_all.stop(self.data)
        self.assertEqual([self.decide(event, self.plain).action for event in CALLS], before)
        self.assertEqual(self.tool("Read", {"file_path": "a.txt"}, self.plain), "")
        self.assertNotIn("Stop everything", self.prompt("hello", self.plain))

    def test_a_session_that_starts_while_stopped_is_held_at_its_first_call(self):
        stop_all.stop(self.data)
        for name in ("Read", "Grep", "WebFetch", "Agent", "SendMessage"):
            self.assertIn('"deny"', self.tool(name, {}, self.one), name)
        self.assertIn("Stop everything is on", self.prompt("go", self.one, "new"))

    def test_a_worktree_is_held_with_its_project(self):
        from test_autonomous import git
        tree = self.one / ".claude" / "worktrees" / "w"
        git(self.one, "worktree", "add", "-q", "-b", "w", str(tree))
        stop_all.stop(self.data)
        self.assertTrue(self.held(tree))

    def test_a_project_turned_on_while_stopped_is_held(self):
        stop_all.stop(self.data)
        self.terminal("on", project=self.plain)
        self.assertTrue(self.held(self.plain))

    def test_an_agent_may_only_tell_the_user_show_the_state_and_end_its_turn(self):
        stop_all.stop(self.data)
        for name in ("AskUserQuestion", "mcp__ccd_turn__wrap_up", "mcp__ccd_turn__update_plan"):
            self.assertEqual(self.tool(name, {}, self.one), "", name)
        show = f'python3 "{autonomous.COMMAND}" --data "{self.data}" autonomous stopped'
        self.assertEqual(self.tool("Bash", {"command": show}, self.one), "")
        self.assertIn('"deny"', self.tool("Bash", {"command": f"{show}; ls"}, self.one))

    def test_nothing_is_deleted_or_undone(self):
        (self.one / "b.txt").write_text("work\n")
        stop_all.stop(self.data)
        self.decide(CALLS[0], self.one)
        self.assertEqual((self.one / "b.txt").read_text(), "work\n")

    def test_no_job_is_taken(self):
        stop_all.stop(self.data)
        jobs = nest.Nest(SimpleNamespace(), self.data, self.values(), self.one)
        self.assertIn("Stop everything is on", jobs.release_stop())

    def test_the_engine_waits_until_resume(self):
        stop_all.stop(self.data)
        naps = []

        def nap(seconds):
            naps.append(seconds)
            self.terminal("resume")

        with mock.patch.object(stop_all, "time", SimpleNamespace(sleep=nap, monotonic=time.monotonic)):
            self.assertTrue(stop_all.wait(self.data, self.one))
        self.assertEqual(len(naps), 1)
        self.assertFalse(stop_all.wait(self.data, self.one))

    def test_what_ran_across_a_stop_is_not_taken_as_a_result(self):
        before = stop_all.count(self.data)
        self.assertFalse(stop_all.cut_short(self.data, self.one, before))
        stop_all.stop(self.data)
        self.terminal("resume")
        self.assertTrue(stop_all.cut_short(self.data, self.one, before))
        self.assertFalse(stop_all.cut_short(self.data, self.plain, before))


class OnlyTheUserResumes(StopCase):
    def test_an_agent_may_stop_and_may_not_resume(self):
        code, out = self.command("stop", agent=True)
        self.assertEqual(code, 0, out)
        code, out = self.command("resume", agent=True)
        self.assertEqual(code, 1, out)
        self.assertTrue(self.held(self.one))

    def test_the_users_terminal_resumes_and_the_work_goes_on(self):
        stop_all.stop(self.data)
        self.terminal("resume")
        self.assertFalse(self.held(self.one))
        self.assertEqual(self.tool("Read", {}, self.one), "")

    def test_the_users_message_resumes_once(self):
        stop_all.stop(self.data)
        ident = re.search(r"approve ([0-9a-f]{10})", self.prompt("status?", self.one)).group(1)
        self.assertIn("resumed", self.prompt(f"approve {ident}", self.one))
        self.assertFalse(self.held(self.one))
        stop_all.stop(self.data)
        self.prompt(f"approve {ident}", self.one)  # the same words do not resume a later stop
        self.assertTrue(self.held(self.one))

    def test_the_users_answer_to_a_question_resumes(self):
        stop_all.stop(self.data)
        ident = stop_all.ident(self.data)
        question = f"Resume all autonomous work? gate call {ident}"
        payload = {"session_id": "s1", "cwd": str(self.one), "tool_name": "AskUserQuestion",
                   "tool_input": {"questions": [{"question": question, "options": [{"label": "Approve once"}]}]},
                   "tool_response": {"answers": {question: "Approve once"}}}
        self.hooked(lambda p: hook.post_question(hook.Ctx(p)), payload, self.one)
        self.assertFalse(self.held(self.one))

    def test_turning_the_mode_off_and_on_does_not_resume(self):
        stop_all.stop(self.data)
        self.terminal("off")
        self.terminal("on")
        self.assertTrue(self.held(self.one))

    def test_a_setting_that_switches_orchestra_off_does_not_resume(self):
        stop_all.stop(self.data)
        self.save("user", enabled="false")  # the user's own file: a project file may not loosen this without a yes
        self.assertTrue(gates.switched_off(self.values()))
        self.assertIn('"deny"', self.tool("Bash", {"command": "ls"}, self.one))
        self.assertTrue(self.held(self.one))  # the gate hooks hold it too, not only the hook that reads no settings
        self.assertIn("Stop everything is on", self.prompt("go on", self.one))
        self.assertTrue(stop_all.state(self.data)["stopped"])

    def test_one_missing_file_does_not_resume(self):
        for parts in (*stop_all.MARKS, ("approvals", "log.jsonl")):
            with self.subTest(parts):
                self.terminal("on")
                stop_all.stop(self.data)
                path = self.data.joinpath(*parts)
                kept = path.read_bytes()
                path.unlink()
                self.assertTrue(self.held(self.one))
                self.assertIn('"deny"', self.tool("Read", {}, self.one))
                path.write_bytes(kept)
                self.terminal("resume")

    def test_a_record_that_cannot_be_read_counts_as_stopped(self):
        stop_all.stop(self.data)
        for mark in stop_all.MARKS:
            self.data.joinpath(*mark).unlink()
        log = self.data / "approvals" / "log.jsonl"
        log.write_text(log.read_text() + "not a line of the record\n")
        for _ in range(2):  # before and after Orchestra sets the broken file aside
            self.assertTrue(stop_all.state(self.data)["stopped"])
            approvals.read(self.data)
        self.terminal("resume")
        self.assertFalse(stop_all.state(self.data)["stopped"])


class Recorded(StopCase):
    def test_every_stop_and_resume_is_listed(self):
        stop_all.stop(self.data)
        self.terminal("resume")
        self.terminal("stop")
        events = [e["text"] for e in approvals.listing(self.data)["events"]][:3]
        self.assertEqual(events, ["Stop everything, by your terminal", "Resume, by your terminal",
                                  "Stop everything, by the app"])

    def test_the_app_stops_with_no_session_and_reads_the_state(self):
        self.assertFalse(stop_all.state(self.data)["stopped"])
        found = stop_all.stop(self.data)
        self.assertEqual((found["stopped"], found["how"], found["readable"]), (True, "app", True))
        self.assertTrue(found["since"])


if __name__ == "__main__":
    unittest.main()
