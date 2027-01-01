"""A Lead that drafts with agents (nest.drafting "agents"): one agent, one record, one worktree, held by the Drafter
gate."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from test_nest import ROOT, NestCase, git  # noqa: E402 (test_nest puts scripts/ on the path)

from orchestra_core import agent_bind, claude_page, drafter, progress, stages  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

LEAD = "lead-cli"
RULE = "Write plainly, in short sentences, and loosen no gate."


class AgentCase(NestCase):
    def setUp(self):
        super().setUp()
        self.config = self.base / "config"
        env = mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": LEAD, "CLAUDE_CODE_HOST_SESSION_ID": "",
                                           "CLAUDE_CONFIG_DIR": str(self.config)})
        env.start()
        self.addCleanup(env.stop)
        self.session_dir = self.config / "projects" / "p" / LEAD
        self.settings(enabled="on", drafting="agents")
        self.brief("j1", "j2")

    def agent(self, made, ident="a1", start="main", prompt=None):
        """What the app does for an Agent call with isolation "worktree": a worktree, a meta file and a transcript."""
        tree = self.repo / ".claude" / "worktrees" / f"agent-{ident}"
        git(self.repo, "worktree", "add", "-q", "-b", f"worktree-agent-{ident}", str(tree), start)
        folder = self.session_dir / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"agent-{ident}.meta.json").write_text(json.dumps({"worktreePath": str(tree)}))
        said = {"message": {"content": prompt or made["agent"]["prompt"]}}
        (folder / f"agent-{ident}.jsonl").write_text(json.dumps(said) + "\n")
        (tree / agent_bind.MARKER).write_text("ready\n")
        return tree

    def placed(self, job="j1", ident="a1", area="src"):
        made = self.draft(job, area=area)
        tree = self.agent(made, ident)
        self.ok(*self.job("place", job, "--agent-id", ident))
        return tree

    def gate(self, tool, tree, tool_input, agent="a1", kind="orchestra:drafter", session=LEAD, cwd=None):
        payload = {"session_id": session, "tool_name": tool, "tool_input": tool_input, "cwd": str(cwd or tree),
                   "transcript_path": str(self.session_dir) + ".jsonl"}
        if agent:
            payload.update(agent_id=agent, agent_type=kind)
        ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "drafter_gate.py"), "pre-tool"], check=True,
                             input=json.dumps(payload), capture_output=True, text=True,
                             env={**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data)})
        return json.loads(ran.stdout)["hookSpecificOutput"]["permissionDecision"] if ran.stdout.strip() else None

    def edit(self, tree, path, **more):
        return self.gate("Edit", tree, {"file_path": str(path)}, **more)


class DraftTest(AgentCase):
    def test_draft_prints_the_agent_call_with_the_rules(self):
        cfg.save(self.data, self.repo, "user", {"nest.agent_rules": json.dumps([RULE])}, [])
        made = self.draft()
        call = made["agent"]
        self.assertEqual((call["subagent_type"], call["isolation"], call["model"]),
                         ("orchestra:drafter", "worktree", "sonnet"))
        self.assertEqual(call["prompt"].splitlines()[:2], ["[orchestra: drafter]", "job: j1-d1"])
        self.assertIn(RULE, call["prompt"])
        self.assertNotIn("title", made)

    def test_a_project_adds_rules_and_drops_none(self):
        cfg.save(self.data, self.repo, "user", {"nest.agent_rules": json.dumps([RULE])}, [])
        (self.repo / ".claude").mkdir(exist_ok=True)
        (self.repo / ".claude" / "orchestra.json").write_text(json.dumps({"nest.agent_rules": ["More."]}))
        self.assertEqual(cfg.load(self.data, self.repo)["values"]["nest.agent_rules"], [RULE, "More."])

    def test_a_projects_rule_of_several_lines_is_in_the_prompt_word_for_word(self):
        rule = "Tests first:\n  - write the failing one;\n\n  - then the code."
        (self.repo / ".claude").mkdir(exist_ok=True)
        (self.repo / ".claude" / "orchestra.json").write_text(json.dumps({"nest.agent_rules": [rule]}))
        self.assertIn(rule, self.draft()["agent"]["prompt"])

    def test_overlapping_folders_are_refused_and_parts_are_chosen_by_record(self):
        self.draft()
        self.assertIn("overlaps", self.refused(*self.job("draft", "j2", "--area", "src", "--from", "main")))
        self.assertIn("overlaps", self.refused(*self.job("draft", "j1", "--area", ".", "--from", "main")))
        self.draft(area="docs")
        self.assertIn("--record", self.refused(*self.job("drop")))
        self.ok(*self.job("drop", "j1", "--record", "j1-d2"))

    def test_spare_and_hand_over_are_refused(self):
        self.assertIn("no spares", self.refused("spare", "--plugin", "foundry", "--from", "main"))
        self.assertIn("no session", self.refused(*self.job("hand-over", "j1", "--session-id", "s", "--area", "src",
                                                           "--from", "main", "--branch", "b")))

    def test_sessions_are_as_they_were(self):
        self.settings(drafting="sessions")
        made = self.draft()
        self.assertTrue(made["use_worktree"])
        self.assertNotIn("agent", made)

    def test_extra_tools_are_refused_and_nothing_is_recorded(self):
        before = self.jobs_file().read_text()
        with mock.patch.object(drafter, "activity_tools", return_value=["WebSearch", "WebFetch"]):
            said = self.refused(*self.job("draft", "j1", "--area", "src", "--from", "main"))
        for part in ("WebSearch, WebFetch", "cannot be given", "yourself", '"sessions"'):
            self.assertIn(part, said)
        self.assertEqual(self.jobs_file().read_text(), before)

    def test_replace_with_extra_tools_keeps_the_old_record(self):
        tree = self.placed()
        (tree / "src" / "a.py").write_text("A = 2\n")
        git(tree, "commit", "-qam", "half")
        before = self.jobs_file().read_text()
        with mock.patch.object(drafter, "activity_tools", return_value=["WebSearch"]):
            said = self.refused(*self.job("draft", "j1", "--area", "src", "--from", "main", "--replace", "j1-d1"))
        self.assertIn("WebSearch", said)
        self.assertEqual(self.jobs_file().read_text(), before)
        self.assertIsNotNone(agent_bind.read(self.data, "a1"))

    def test_a_session_drafter_may_have_extra_tools(self):
        self.settings(drafting="sessions")
        with mock.patch.object(drafter, "activity_tools", return_value=["WebSearch"]):
            self.assertTrue(self.draft()["use_worktree"])

    def test_the_progress_box_names_no_session(self):
        self.draft()
        role, found = progress.for_session(self.data, self.repo, "foundry", LEAD)
        self.assertEqual(role, "Lead")
        self.assertTrue(all("session" not in item for item in found), found)


OLD = "local_11111111-1111-1111-1111-111111111111"


class SessionLeftoverTest(AgentCase):
    """Drafter sessions on record once a Lead drafts with agents."""

    def session_drafter(self):
        """j1's Drafter session, placed and confirmed, under the sessions way of working."""
        self.settings(drafting="sessions")
        made = self.draft()
        self.add_tree(made)
        self.mark(made["prompt"])
        self.ok(*self.job("started", "j1", "--session-id", OLD, "--nested-under", "lead", "--lead", "lead"))
        self.ok(*self.place())
        self.ok(*self.job("confirm"))

    def delete(self):
        """What the app leaves of a deleted session."""
        folder = self.base / "app" / "claude-code-sessions" / "a" / "b"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"deleted_{OLD[6:]}").write_text("1")

    def record(self):
        return json.loads(self.jobs_file().read_text().splitlines()[0])

    def test_a_deleted_session_is_not_listed_as_open_or_waited_for(self):
        self.session_drafter()
        self.settings(drafting="agents")
        self.delete()
        self.assertIn("past (its session was deleted)", self.ok("jobs", "--plugin", "foundry"))
        _, found = progress.for_session(self.data, self.repo, "foundry", LEAD)
        self.assertTrue(all("session" not in item for item in found), found)
        self.assertIn("77: waiting to be drafted", [item["content"] for item in found])
        given = json.loads(self.ok("next", "--plugin", "foundry"))
        self.assertEqual(given["id"], "j1")
        self.assertIn("j1-d1", given["past_sessions"])
        job = self.record()
        self.assertEqual((job["state"], job["drafters"][0]["state"]), ("todo", "dropped"))
        self.assertNotIn(OLD, self.ok("drafters", "--plugin", "foundry"))
        self.assertIn("agent", self.draft())

    def test_a_session_that_cannot_be_told_gone_stays(self):
        self.session_drafter()
        self.settings(drafting="agents")
        self.nest("next", "--plugin", "foundry")
        self.assertEqual(self.record()["drafters"][0]["state"], "open")

    def test_keep_drafters_and_standing_drafters_say_nothing(self):
        self.session_drafter()
        self.settings(drafting="agents", keep_drafters="on", keep_drafters_strict="on", standing_drafters=3)
        (self.area / "a.py").write_text("A = 2\n")
        self.passed()
        self.assertNotIn("left open", self.ok(*self.job("accept")))
        git(self.tree, "commit", "-qam", "work")
        git(self.repo, "merge", "-q", self.branch)
        out = self.ok("drafters", "--plugin", "foundry")
        self.assertEqual(json.loads(out.splitlines()[0]), [OLD])
        self.assertNotIn("Keep:", out)
        prompt = self.brief("j3")["prompt"]
        self.assertIn("No Drafter sessions and no spares", prompt)
        self.assertNotIn("spare with no job", prompt)


class ResultTest(AgentCase):
    def test_a_finished_job_says_how_it_ended(self):
        tree = self.placed()
        (tree / "src" / "a.py").write_text("A = 2\n")
        self.passed()
        self.ok(*self.job("accept", "j1", "--pr", "12"))
        self.assertIn("Result: drafted by an agent and accepted, pull request 12", self.ok("jobs", "--plugin", "foundry"))
        job = json.loads(self.jobs_file().read_text().splitlines()[0])
        self.assertEqual(claude_page._result({**job, "pr": "https://example.com/o/r/pull/12"}),
                         "drafted by an agent and accepted, pull request 12")


class PlaceTest(AgentCase):
    def test_a_stale_worktree_is_brought_to_the_start(self):
        (self.repo / "src" / "b.py").write_text("B = 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "later")
        made = self.draft()
        tree = self.agent(made, start="main~1")
        self.ok(*self.job("place", "j1", "--agent-id", "a1"))
        self.assertTrue((tree / "src" / "b.py").is_file())
        self.assertFalse((tree / agent_bind.MARKER).exists())
        self.assertEqual(agent_bind.read(self.data, "a1")["root"], str(tree))

    def test_a_dirty_worktree_is_refused(self):
        tree = self.agent(self.draft())
        (tree / "src" / "a.py").write_text("A = 9\n")
        self.assertIn("already holds changes", self.refused(*self.job("place", "j1", "--agent-id", "a1")))
        self.assertIsNone(agent_bind.read(self.data, "a1"))

    def test_another_prompt_or_a_missing_rule_is_refused(self):
        cfg.save(self.data, self.repo, "user", {"nest.agent_rules": json.dumps([RULE])}, [])
        made = self.draft()
        self.agent(made, prompt="[orchestra: drafter]\njob: j1-d1\n\nDo it.")
        self.assertIn("agent_rules", self.refused(*self.job("place", "j1", "--agent-id", "a1")))
        self.agent(made, ident="a2", prompt="hello")
        self.assertIn("not started for", self.refused(*self.job("place", "j1", "--agent-id", "a2")))

    def test_the_main_checkout_is_refused(self):
        made = self.draft()
        self.agent(made)
        (self.session_dir / "subagents" / "agent-a1.meta.json").write_text(
            json.dumps({"worktreePath": str(self.repo)}))
        self.assertIn("is not a worktree", self.refused(*self.job("place", "j1", "--agent-id", "a1")))


class GateTest(AgentCase):
    def test_before_any_binding_only_the_marker_is_written(self):
        tree = self.agent(self.draft())
        marker = {"file_path": str(tree / agent_bind.MARKER)}
        self.assertIsNone(self.gate("Write", tree, marker))
        self.assertEqual(self.edit(tree, tree / "src" / "a.py"), "deny")
        self.assertEqual(self.gate("Write", self.repo, {"file_path": str(self.repo / agent_bind.MARKER)}), "deny")

    def test_inside_the_area_only(self):
        tree = self.placed()
        self.assertIsNone(self.edit(tree, tree / "src" / "a.py"))
        self.assertIsNone(self.gate("Read", tree, {"file_path": str(tree / "docs" / "x.md")}))
        self.assertEqual(self.edit(tree, tree / "docs" / "x.md"), "deny")
        self.assertEqual(self.edit(tree, self.repo / "src" / "a.py"), "deny")
        for tool in ("Bash", "SendMessage", "Agent", "MultiEdit"):
            self.assertEqual(self.gate(tool, tree, {"command": "true"}), "deny", tool)

    def test_anything_that_does_not_match_edits_nothing(self):
        tree = self.placed()
        path = tree / "src" / "a.py"
        self.assertEqual(self.edit(tree, path, session="other"), "deny")
        self.assertEqual(self.edit(tree, path, agent="a2"), "deny")
        self.assertEqual(self.edit(tree, path, cwd=self.repo), "deny")
        meta = self.session_dir / "subagents" / "agent-a1.meta.json"
        meta.write_text("{")
        self.assertEqual(self.edit(tree, path), "deny")
        meta.unlink()
        self.assertEqual(self.edit(tree, path), "deny")

    def test_other_agents_are_kept_out_and_the_lead_is_not(self):
        tree = self.placed()
        path = tree / "src" / "a.py"
        self.assertEqual(self.edit(tree, path, agent="b1", kind="general-purpose"), "deny")
        self.assertEqual(self.gate("Bash", tree, {"command": f"rm {path}"}, agent="b1", kind="general-purpose",
                                   cwd=self.repo), "deny")
        self.assertIsNone(self.edit(tree, self.repo / "src" / "a.py", agent="b1", kind="general-purpose"))
        self.assertIsNone(self.edit(tree, path, agent=None))
        names = sorted(name for pack in stages.installed() for name in pack["agents"].values())
        if names:
            self.assertIsNone(self.edit(tree, path, agent="b2", kind=names[0]))


class LifeTest(AgentCase):
    def test_accept_removes_the_binding(self):
        tree = self.placed()
        (tree / "src" / "a.py").write_text("A = 2\n")
        self.passed()
        self.assertIn("git -C", self.ok(*self.job("accept")))
        self.assertIsNone(agent_bind.read(self.data, "a1"))

    def test_a_round_goes_to_the_same_agent(self):
        tree = self.placed()
        (tree / "src" / "a.py").write_text("A = 2\n")
        self.ok(*self.job("diff"))
        self.assertIn("same agent (a1)", self.ok(*self.job("round", "j1", "--findings", "name")))

    def test_next_names_an_interrupted_agent(self):
        tree = self.placed()
        (tree / "src" / "a.py").write_text("A = 2\n")
        agent_bind.interrupted(self.data, LEAD)
        self.assertIn(f"j1: interrupted, 1 changed files in {tree}", self.nest("next", "--plugin", "foundry")[1])
        agent_bind.finished(self.data, "a1", LEAD)
        self.assertNotIn("interrupted,", self.nest("next", "--plugin", "foundry")[1])

    def test_next_names_a_stopped_agent_at_once(self):
        tree = self.placed()
        agent_bind.finished(self.data, "a1", LEAD)  # an earlier turn ended; the stop itself marks nothing
        log = self.session_dir / "subagents" / "agent-a1.jsonl"

        def add(*records):
            with log.open("a") as handle:
                handle.write("".join(json.dumps(record) + "\n" for record in records))

        def told():
            return self.nest("next", "--plugin", "foundry")[1]

        said = {"type": "assistant", "message": {"content": [{"type": "text", "text": "x" * 300_000}]}}
        cut = {"type": "user", "interruptedBySystem": True,
               "message": {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]}}
        add(said, cut, {"type": "api-request"})  # longer than the tail that is read
        self.assertIn(f"j1: interrupted, 0 changed files in {tree}", told())
        add({"type": "user", "message": {"content": "Go on."}}, {"type": "api-request"})  # a SendMessage
        self.assertNotIn("interrupted,", told())

    def test_next_with_no_job_still_names_the_interrupted_agent(self):
        tree = self.placed()
        self.draft("j2", area="docs")
        agent_bind.interrupted(self.data, LEAD)
        out = self.nest("next", "--plugin", "foundry")[1]
        self.assertIn(f"Interrupted: j1: interrupted, 0 changed files in {tree}", out)
        self.assertIn("No next job", out)

    def test_an_agent_with_no_changes_is_running_not_done(self):
        self.placed()
        jobs = self.ok("jobs", "--plugin", "foundry")
        self.assertRegex(jobs, r"j1\s+running")
        _, found = progress.for_session(self.data, self.repo, "foundry", LEAD)
        # both jobs go by ticket 77; j1 is the running one, so it leads
        self.assertEqual((found[0]["content"], found[0]["status"]), ("77: being written", "in_progress"))
        self.assertNotIn("completed", [one["status"] for one in found])

    def test_replace_carries_the_commit_over(self):
        tree = self.placed()
        (tree / "src" / "a.py").write_text("A = 2\n")
        again = ("draft", "j1", "--area", "src", "--from", "main", "--replace", "j1-d1")
        self.assertIn("uncommitted", self.refused(*self.job(*again)))
        git(tree, "commit", "-qam", "half")
        made = json.loads(self.ok(*self.job(*again)))
        self.assertIsNone(agent_bind.read(self.data, "a1"))
        new = self.agent(made, ident="a2")
        self.ok(*self.job("place", "j1", "--agent-id", "a2"))
        self.assertEqual((new / "src" / "a.py").read_text(), "A = 2\n")
        self.assertIn("not yet accepted", self.ok(*self.job("diff")))

    def test_tidy_removes_only_a_clean_merged_worktree(self):
        git(self.repo, "update-ref", "refs/remotes/origin/main", "refs/heads/main")
        tree = self.placed()
        (tree / "src" / "a.py").write_text("A = 2\n")
        self.passed()
        self.ok(*self.job("accept"))
        self.nest("next", "--plugin", "foundry")
        self.assertTrue(tree.is_dir(), "uncommitted work")
        git(tree, "commit", "-qam", "done")
        self.nest("next", "--plugin", "foundry")
        self.assertTrue(tree.is_dir(), "not in origin/main")
        git(self.repo, "merge", "-q", "worktree-agent-a1")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "refs/heads/main")
        self.nest("next", "--plugin", "foundry")
        self.assertFalse(tree.exists())


if __name__ == "__main__":
    unittest.main()
