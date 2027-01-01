"""A job that one Workflow drafts (`draft --workflow`): the Drafter gate binds each agent at its first edit, and `place`
records it once the Workflow has ended."""

import json
import unittest
from unittest import mock

from test_nest import git  # noqa: E402 (test_nest puts scripts/ on the path)
from test_nest_agents import LEAD, RULE, AgentCase

from orchestra_core import agent_bind, autonomous, confirm, drafter, stop_all  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

HARNESS = "[Workflow harness \u2014 computed task]\nWhat follows was computed.\nThe computed task text follows:\n"
REQUEST = "[Workflow harness \u2014 user request]\n"


def computed(text):
    return HARNESS + "\n".join("  " + line for line in text.split("\n"))


def user(content):
    return {"type": "user", "message": {"content": content}}


class WorkflowCase(AgentCase):
    def setUp(self):
        super().setUp()
        self.turn_on()

    def turn_on(self):
        with mock.patch.object(confirm, "ask", return_value=True):  # the yes; no dialog is ever raised
            self.settings(drafting="agents", workflows="on")

    def write_log(self, ident, *records):
        log = self.session_dir / "subagents" / "workflows" / "run1" / f"agent-{ident}.jsonl"
        log.write_text("".join(json.dumps(record) + "\n" for record in records))

    def part(self, job="j1", area="src"):
        return json.loads(self.ok(*self.job("draft", job, "--area", area, "--from", "main", "--check", "true",
                                            "--workflow")))

    def wf_agent(self, made, ident="w1", prompt=None):
        """What the app does for a Workflow's agent(..., {isolation: 'worktree'}): the worktree, and the meta file and
        transcript under subagents/workflows/<run>/."""
        tree = self.repo / ".claude" / "worktrees" / f"wf-{ident}"
        git(self.repo, "worktree", "add", "-q", "-b", f"wf-{ident}", str(tree), "main")
        folder = self.session_dir / "subagents" / "workflows" / "run1"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"agent-{ident}.meta.json").write_text(json.dumps({"worktreePath": str(tree)}))
        text = prompt or made["prompt"] + "Do the part.\n\nThen stop."
        self.write_log(ident, user(computed(text)))
        return tree

    def bound(self, ident="w1", job="j1", area="src"):
        tree = self.wf_agent(self.part(job, area), ident)
        self.assertIsNone(self.edit(tree, tree / area / "new.py", agent=ident))
        return tree

    def pending(self, name):
        return self.data / "drafting" / "pending" / LEAD / name

    def denied(self, tree, agent="w1", **more):
        self.assertEqual(self.edit(tree, tree / "src" / "a.py", agent=agent, **more), "deny")
        self.assertIsNone(agent_bind.read(self.data, agent))


class DraftTest(WorkflowCase):
    def test_draft_prints_the_prompt_and_leaves_a_pending_file(self):
        cfg.save(self.data, self.repo, "user", {"nest.agent_rules": json.dumps([RULE])}, [])
        made = self.part()
        self.assertEqual(made["prompt"].splitlines()[:2], ["[orchestra: drafter]", "job: j1-d1"])
        self.assertIn(RULE, made["prompt"])
        self.assertNotIn(agent_bind.MARKER, made["prompt"])
        for said in ("agentType: 'orchestra:drafter'", "isolation: 'worktree'", "model:", "label:"):
            self.assertIn(said, made["call"])
        entry = agent_bind.pending(self.data, LEAD, "j1-d1")
        self.assertEqual((entry["main"], entry["folder"], entry["rules"]), (str(self.repo), "src", [RULE]))

    def test_the_start_must_be_the_main_checkouts_head(self):
        git(self.repo, "branch", "other")
        (self.repo / "docs" / "x.md").write_text("y\n")
        git(self.repo, "commit", "-qam", "later")
        said = self.refused(*self.job("draft", "j1", "--area", "src", "--from", "other", "--workflow"))
        self.assertIn("HEAD", said)
        self.assertIsNone(agent_bind.pending(self.data, LEAD, "j1-d1"))

    def test_sessions_and_extra_tools_are_refused(self):
        again = self.job("draft", "j1", "--area", "src", "--from", "main", "--workflow")
        with mock.patch.object(drafter, "activity_tools", return_value=["WebSearch"]):
            self.assertIn("cannot be given", self.refused(*again))
        self.settings(drafting="sessions")
        self.assertIn("--workflow", self.refused(*again))

    def test_ten_open_records_for_a_job_and_no_eleventh(self):
        for number in range(11):
            (self.repo / f"p{number}").mkdir()
            (self.repo / f"p{number}" / "a.py").write_text("A = 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "parts")
        for number in range(10):
            self.part(area=f"p{number}")
        said = self.refused(*self.job("draft", "j1", "--area", "p10", "--from", "main", "--workflow"))
        self.assertIn("10 open Workflow records", said)

    def test_the_brief_offers_a_workflow_only_when_turned_on(self):
        said = "The user turned nest.workflows on: for a large job that splits well you may start one Workflow"
        self.assertIn(said, self.brief("j3")["prompt"])
        self.settings(drafting="agents", workflows="off")
        prompt = self.brief("j4")["prompt"]
        self.assertNotIn(said, prompt)
        self.assertIn("Do not use a Workflow to draft.", prompt)


class SettingTest(AgentCase):
    def test_off_by_default_and_draft_refuses(self):
        self.assertEqual(cfg.load(self.data, self.repo)["values"]["nest.workflows"], "off")
        said = self.refused(*self.job("draft", "j1", "--area", "src", "--from", "main", "--workflow"))
        self.assertIn("nest.workflows is off", said)
        self.assertIsNone(agent_bind.pending(self.data, LEAD, "j1-d1"))

    def test_turning_it_on_asks(self):
        with mock.patch.object(confirm, "ask", return_value=False), self.assertRaises(confirm.Refused):
            self.settings(drafting="agents", workflows="on")
        self.assertEqual(cfg.load(self.data, self.repo)["values"]["nest.workflows"], "off")

    def test_a_project_file_that_turns_it_on_waits_for_a_yes(self):
        (self.repo / ".claude").mkdir(exist_ok=True)
        (self.repo / ".claude" / "orchestra.json").write_text('{"nest.workflows": "on"}')
        loaded = cfg.load(self.data, self.repo)
        self.assertEqual(loaded["values"]["nest.workflows"], "off")
        self.assertIn("nest.workflows", loaded["pending"])


class ShapeTest(WorkflowCase):
    """The two ways a Workflow agent's transcript opens."""

    def started(self):
        made = self.part()
        return made["prompt"] + "Do it.", self.wf_agent(made)

    def test_the_request_record_then_the_computed_task(self):
        text, tree = self.started()
        self.write_log("w1", user(REQUEST + "Please do it."), user(computed(text)))
        self.assertIsNone(self.edit(tree, tree / "src" / "a.py", agent="w1"))
        self.ok(*self.job("place", "j1", "--record", "j1-d1"))

    def test_the_request_records_own_words_are_never_the_prompt(self):
        text, tree = self.started()
        fake = user(REQUEST + computed(text))
        self.write_log("w1", fake)
        self.denied(tree)
        self.write_log("w1", fake, user(computed(text.replace("j1-d1", "j1-d9"))))
        self.denied(tree)

    def test_no_record_past_the_second_is_looked_at(self):
        text, tree = self.started()
        request = user(REQUEST + "Please do it.")
        self.write_log("w1", request, user("Something else."), user(computed(text)))
        self.denied(tree)
        self.write_log("w1", request, {"type": "assistant", "message": {"content": computed(text)}})
        self.denied(tree)
        self.write_log("w1", user("Something else."), user(computed(text)))
        self.denied(tree)


class GateTest(WorkflowCase):
    def test_the_first_edit_binds_once(self):
        made = self.part()
        tree = self.wf_agent(made)
        self.assertIsNone(self.edit(tree, tree / "src" / "a.py", agent="w1"))
        binding = agent_bind.read(self.data, "w1")
        self.assertEqual((binding["record"], binding["root"], binding["area"]),
                         ("j1-d1", str(tree), str(tree / "src")))
        self.assertIsNone(self.edit(tree, tree / "src" / "b.py", agent="w1"))
        self.assertEqual(self.edit(tree, tree / "docs" / "x.md", agent="w1"), "deny")
        self.assertEqual(self.edit(tree, self.repo / "src" / "a.py", agent="w1"), "deny")
        self.assertEqual(self.gate("Bash", tree, {"command": "true"}, agent="w1"), "deny")
        second = self.wf_agent(made, "w2")
        self.denied(second, agent="w2")

    def test_a_first_edit_outside_the_area_is_refused(self):
        tree = self.wf_agent(self.part())
        self.assertEqual(self.edit(tree, tree / "docs" / "x.md", agent="w1"), "deny")

    def test_no_pending_record_or_another_sessions(self):
        made = self.part()
        tree = self.wf_agent(made, prompt=made["prompt"].replace("job: j1-d1", "job: j1-d9") + "Do it.")
        self.denied(tree)
        other = self.wf_agent(made, "w2")
        self.denied(other, agent="w2", session="other")

    def test_a_prompt_without_the_header_or_a_rule(self):
        cfg.save(self.data, self.repo, "user", {"nest.agent_rules": json.dumps([RULE])}, [])
        made = self.part()
        self.denied(self.wf_agent(made, prompt=made["prompt"].replace(RULE, "") + "Do it."))
        self.denied(self.wf_agent(made, "w2", prompt="Do it.\n" + made["prompt"]), agent="w2")
        self.assertFalse(self.pending("j1-d1.claim").exists())

    def test_a_worktree_that_is_not_new_and_clean(self):
        made = self.part()
        tree = self.wf_agent(made)
        (tree / "docs" / "x.md").write_text("changed\n")
        self.denied(tree)
        git(tree, "commit", "-qam", "moved")
        self.denied(tree)

    def test_the_main_checkout(self):
        self.wf_agent(self.part())
        meta = self.session_dir / "subagents" / "workflows" / "run1" / "agent-w1.meta.json"
        meta.write_text(json.dumps({"worktreePath": str(self.repo)}))
        self.denied(self.repo)

    def test_a_dropped_record_binds_nothing(self):
        tree = self.wf_agent(self.part())
        self.ok(*self.job("drop"))
        self.denied(tree)

    def test_no_eleventh_agent_of_a_job(self):
        tree = self.wf_agent(self.part())
        for number in range(agent_bind.MOST_WORKFLOW):
            self.assertTrue(agent_bind.claim(self.data, LEAD, f"x{number}", "j1", f"x{number}"))
        self.denied(tree)

    def test_an_agent_that_is_not_a_workflows_still_needs_place(self):
        made = self.part()
        tree = self.agent({"agent": {"prompt": made["prompt"]}})
        self.denied(tree, agent="a1")
        self.assertIn("no --agent-id", self.refused(*self.job("place", "j1", "--agent-id", "a1")))

    def test_stop_everything_refuses_before_any_binding(self):
        tree = self.wf_agent(self.part())
        autonomous._write(self.data, self.repo, autonomous.State(on=True, stops=autonomous.STOPS), "terminal", "")
        stop_all.stop(self.data, how="app")
        self.denied(tree)
        self.assertFalse(self.pending("j1-d1.claim").exists())


class LifeTest(WorkflowCase):
    def test_place_then_diff_check_accept(self):
        tree = self.bound()
        (tree / "src" / "new.py").write_text("B = 1\n")
        self.ok(*self.job("place", "j1", "--record", "j1-d1"))
        self.ok(*self.job("confirm"))
        self.passed()
        self.ok(*self.job("accept"))
        self.assertIsNone(agent_bind.read(self.data, "w1"))
        self.assertFalse(self.pending("j1-d1.json").exists())
        self.assertFalse(self.pending("j1-d1.claim").exists())

    def test_an_unclaimed_record_says_so_and_drop_clears_it(self):
        self.part()
        self.assertIn("no agent has taken", self.refused(*self.job("place", "j1", "--record", "j1-d1")))
        self.ok(*self.job("drop"))
        self.assertFalse(self.pending("j1-d1.json").exists())

    def test_replace_wants_a_place_first_and_gives_the_work_to_a_single_agent(self):
        tree = self.bound()
        (tree / "src" / "a.py").write_text("A = 2\n")
        again = ("draft", "j1", "--area", "src", "--from", "main", "--replace", "j1-d1")
        self.assertIn("run place", self.refused(*self.job(*again)))
        self.ok(*self.job("place", "j1", "--record", "j1-d1"))
        self.ok(*self.job("diff"))
        self.assertIn("cannot be continued", self.ok(*self.job("round", "j1", "--findings", "name")))
        git(tree, "commit", "-qam", "half")
        self.assertIn("agent", json.loads(self.ok(*self.job(*again))))
        self.assertIsNone(agent_bind.read(self.data, "w1"))
        self.assertFalse(self.pending("j1-d1.claim").exists())

    def test_interrupted_finished_and_stopped_are_read_before_place(self):
        tree = self.bound()
        (tree / "src" / "a.py").write_text("A = 2\n")

        def told():
            return self.nest("next", "--plugin", "foundry")[1]

        self.assertNotIn("interrupted,", told())
        agent_bind.interrupted(self.data, LEAD)
        self.assertIn(f"j1: interrupted, 1 changed files in {tree}", told())
        agent_bind.finished(self.data, "w1", LEAD)
        self.assertNotIn("interrupted,", told())
        cut = {"type": "user", "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}}
        with (self.session_dir / "subagents" / "workflows" / "run1" / "agent-w1.jsonl").open("a") as handle:
            handle.write(json.dumps(cut) + "\n")
        self.assertIn(f"j1: interrupted, 1 changed files in {tree}", told())


if __name__ == "__main__":
    unittest.main()
