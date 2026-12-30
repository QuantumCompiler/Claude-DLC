"""The Stop hook's send-back for a question that stands only in a reply's text."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import asking, compact, project_key  # noqa: E402

QUESTION = "Both checks pass. Should I merge pull request 12?"
REPORT = "Both checks pass and pull request 12 is open. Nothing needs your approval."


class AskingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.project = Path(tmp.name) / "project"
        self.data.mkdir()
        self.project.mkdir()
        compact.note_conductor(self.data, "cond")
        self.count = 0

    def payload(self, text, session="cond", asked=None, **more):
        self.count += 1
        path = self.data / f"transcript-{self.count}.jsonl"
        lines = [{"type": "user", "message": {"content": "go on"}}]
        if asked is not None:
            lines += [{"type": "assistant", "message": {"content": [
                          {"type": "tool_use", "name": "AskUserQuestion", "input": {"questions": [{"question": asked}]}}]}},
                      {"type": "user", "message": {"content": [{"type": "tool_result", "content": "Yes"}]}}]
        lines.append({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}})
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
        return {"session_id": session, "transcript_path": str(path), **more}

    def said(self, *args, **more):
        return asking.send_back(self.data, self.project, self.payload(*args, **more))

    def jobs(self, **job):
        folder = self.data / "leads" / project_key.identify(self.project)["key"] / "ink"
        folder.mkdir(parents=True, exist_ok=True)
        base = {"id": "j1", "state": "running", "batch": 1, "conductor_cli": "cond", "lead_cli": "lead", "drafters": []}
        (folder / "jobs.jsonl").write_text(json.dumps({**base, **job}) + "\n")

    def test_a_question_in_text_is_sent_back_once(self):
        self.assertIn("AskUserQuestion", self.said(QUESTION))
        self.assertIsNone(self.said(QUESTION))

    def test_asked_with_the_tool_a_report_and_an_active_hook_are_not(self):
        self.assertIsNone(self.said(QUESTION, asked="Merge it?"))
        self.assertIsNone(self.said(REPORT))
        self.assertIsNone(self.said(QUESTION, stop_hook_active=True))
        self.assertIsNone(self.said(QUESTION, session="someone-else"))

    def test_a_paused_job_is_caught_once_and_not_after_its_question(self):
        self.jobs(paused={"call": "nest-abc123", "drafter": "j1-d1", "files": ["a"]})
        self.assertIn("gate call nest-abc123", self.said(REPORT))
        self.assertIsNone(self.said(REPORT))
        self.jobs(paused={"call": "nest-def456", "drafter": "j1-d1", "files": ["a"]})
        self.assertIsNone(self.said(REPORT, asked="gate call nest-def456: go on?"))
        self.assertIsNone(self.said(REPORT))

    def test_a_job_out_of_rounds_is_caught(self):
        self.jobs(drafters=[{"id": "j1-d1", "state": "open", "ask": "the limit of 2 rounds is reached"}])
        self.assertIn("job j1 of ink", self.said(REPORT))

    def test_a_lead_is_sent_to_its_conductor_and_its_report_to_it_is_left(self):
        self.jobs()
        self.assertIn("your Conductor", self.said("Do you want the old colour?", session="lead"))
        self.assertIsNone(self.said("Question for the Conductor: should I merge?", session="lead"))
        self.assertIsNone(self.said(REPORT, session="lead"))

    def test_quoted_and_code_questions_are_not_questions(self):
        self.assertIsNone(asking.question_in('The page asks "Do you want to go on?" as before.'))
        self.assertIsNone(asking.question_in("```\nShould I merge it?\n```\nDone."))

    def test_a_contracted_no_is_not_a_wait(self):
        for text in ("The second change doesn't need your approval.", "It won’t need your OK.",
                     "That step isn't waiting on your answer."):
            self.assertIsNone(asking.question_in(text), text)

    def test_a_wait_that_comes_later_is_not_one_now(self):
        for text in ("I'll still need your yes for the other two.", "The next release will need your approval.",
                     "After that it’ll need your OK.",
                     "A helper will always need your yes to switch it off."):
            self.assertIsNone(asking.question_in(text), text)

    def test_a_wait_now_is_still_one(self):
        for text in ("Removing it needs your yes.", "I am still waiting on your OK for the last one.",
                     "It needs your OK to get going.", "Shall I begin it now?",
                     "It isn't merged, so shall I merge it?"):
            self.assertIsNotNone(asking.question_in(text), text)

    def test_a_standing_rule_is_not_an_ask(self):
        for text in ("The check reads this as a write. I only noted it, since changing a check needs your yes.",
                     "Because editing a lock needs your approval, I left it.", "Merging into main needs your yes.",
                     "Any new lock needs your OK.", "That would need your yes."):
            self.assertIsNone(asking.question_in(text), text)

    def test_one_thing_that_needs_a_yes_is_an_ask(self):
        for text in ("Archiving it needs your yes.", "I am still waiting on your OK for the edit.",
                     "It needs your OK to get the model.", "Shall I start it now?", "Needs your decision:",
                     "The page is green. Merging needs your yes.", "Something needs your approval."):
            self.assertIsNotNone(asking.question_in(text), text)

    def test_the_hook_blocks_and_an_unreadable_transcript_lets_the_turn_end(self):
        def run(payload):
            env = {**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_PROJECT_DIR": str(self.project),
                   "ORCHESTRA": "", "HOME": str(self.data)}
            return subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), "stop"], env=env,
                                  input=json.dumps(payload), capture_output=True, text=True, timeout=60)

        done = run(self.payload(QUESTION))
        self.assertEqual("block", json.loads(done.stdout)["decision"], done.stderr)
        missing = run({"session_id": "cond", "transcript_path": str(self.data / "none")})
        self.assertEqual(0, missing.returncode)
        self.assertNotIn("block", missing.stdout)


if __name__ == "__main__":
    unittest.main()
