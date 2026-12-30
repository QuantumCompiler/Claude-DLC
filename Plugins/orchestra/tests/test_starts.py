"""Attempts to start a session: what the hook records (hook.py post-start) and what `orchestra.py nest` says of them."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from test_nest import ROOT, NestCase, cfg

VERSION = "CLAUDE_CODE_DESKTOP_APP_VERSION"
STARTED = "Started session local_abc123."
REFUSED = "Not started: the app said no."


def said(text, **more):
    return {"type": "user", "version": "2.0.1", "message": {"role": "user", "content": text}, **more}


BRIEF = said("the brief")


@unittest.skipIf(sys.version_info < (3, 11), "hook.py stays quiet on an older Python")
class HookTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")

    def hook(self, records=None, response=STARTED, event="PostToolUse", **more):
        transcript = self.base / "transcript.jsonl"
        if records is not None:
            transcript.write_text("".join(json.dumps(r) + "\n" for r in records))
        payload = {"session_id": "lead", "hook_event_name": event, "transcript_path": str(transcript),
                   "tool_input": {"title": "Foundry Drafter - 77 Coding", "initiation": "user_asked"},
                   "tool_response": response, **more}
        ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), "post-start"], capture_output=True,
                             text=True, input=json.dumps(payload),
                             env={**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data),
                                  "CLAUDE_PROJECT_DIR": str(self.repo), VERSION: "9.1"})
        self.assertEqual((ran.returncode, ran.stdout), (0, ""), ran.stderr)
        path = self.data / "nest" / "starts.jsonl"
        return json.loads(path.read_text().splitlines()[-1]) if path.exists() else None

    def test_a_start_is_recorded(self):
        entry = self.hook([BRIEF])
        self.assertEqual({k: entry[k] for k in ("session", "app", "code", "turn", "remote_control", "initiation",
                                                "title", "result", "text", "source")},
                         {"session": "lead", "app": "9.1", "code": "2.0.1", "turn": "first turn",
                          "remote_control": "not seen", "initiation": "user_asked",
                          "title": "Foundry Drafter - 77 Coding", "result": "started", "text": STARTED,
                          "source": "hook"})

    def test_results(self):
        for response, result in (([{"type": "text", "text": REFUSED}], "refused"), ("Refused: no", "refused"),
                                 ({"content": [{"type": "text", "text": STARTED}]}, "started"),
                                 ({"sessionId": "local_9"}, "started"), ("something else", "unknown")):
            self.assertEqual(self.hook([BRIEF], response)["result"], result, response)
        entry = self.hook([BRIEF], None, "PostToolUseFailure", error="x" * 3000)
        self.assertEqual((entry["result"], len(entry["text"])), ("refused", 2000))

    def test_what_began_the_turn(self):
        result = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}
        meta = said("a reminder", isMeta=True)
        for last, turn in ((said("go", turnOrigin="human"), "user message"),
                           (said('<side-sessions-event kind="done">'), "note from a started session"),
                           (said("hello", isMeta=True, origin={"kind": "peer"}), "message from a session"),
                           (said("hello", turnOrigin="peer"), "message from a session"),
                           (said("done", turnOrigin="task_notification"), "background task"),
                           (said("?"), "unknown")):
            self.assertEqual(self.hook([BRIEF, last, meta, result])["turn"], turn, last)
        self.assertEqual(self.hook([BRIEF, meta, result])["turn"], "first turn")

    def test_remote_control(self):
        self.assertEqual(self.hook([BRIEF, {"type": "bridge-session"}])["remote_control"], "on")

    def test_a_missing_transcript(self):
        entry = self.hook()
        self.assertEqual((entry["turn"], entry["code"], entry["result"]), ("unknown", "unknown", "started"))

    def test_nothing_is_written_when_nesting_is_off(self):
        self.settings(enabled="off")
        self.assertIsNone(self.hook([BRIEF]))
        self.assertFalse((self.data / "nest").exists())

    def jobs(self, *jobs, text=None):
        """A jobs file of another project folder than the session's, with nesting off for this one."""
        self.settings(enabled="off")
        path = self.data / "leads" / "elsewhere" / "foundry" / "jobs.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        made = ({"id": "j1", "state": "running", "batch": 1, "drafters": [], **job} for job in jobs)
        path.write_text("".join(json.dumps(job) + "\n" for job in made) if text is None else text)

    def test_a_lead_named_in_a_jobs_file_is_recorded(self):
        self.jobs({"lead_cli": "lead", "state": "done"})
        self.assertEqual(self.hook([BRIEF])["session"], "lead")

    def test_a_conductor_with_an_open_job_is_recorded(self):
        for state in ("todo", "running"):
            self.jobs({"conductor_cli": "lead", "state": state})
            self.assertEqual(self.hook([BRIEF])["session"], "lead", state)
            (self.data / "nest" / "starts.jsonl").unlink()

    def test_a_conductor_without_an_open_job_is_not_recorded(self):
        self.jobs({"conductor_cli": "lead", "state": "done"}, {"id": "j2", "conductor_cli": "lead", "state": "stopped"})
        self.assertIsNone(self.hook([BRIEF]))
        self.jobs({"conductor_cli": "lead"}, {"id": "j2", "batch": 2})
        self.assertIsNone(self.hook([BRIEF]))
        self.assertFalse((self.data / "nest").exists())

    def test_an_unnamed_session_is_not_recorded(self):
        self.jobs({"lead_cli": "other", "conductor_cli": "another"})
        self.assertIsNone(self.hook([BRIEF]))
        self.assertFalse((self.data / "nest").exists())

    def test_a_broken_jobs_file_is_not_recorded(self):
        self.jobs(text='{"lead_cli": "lead"\n')
        self.assertIsNone(self.hook([BRIEF]))
        self.assertFalse((self.data / "nest").exists())
        self.assertFalse((self.data / "hook-errors.log").exists())

    def test_nothing_is_written_when_orchestra_is_off(self):
        self.jobs({"lead_cli": "lead"})
        cfg.save(self.data, self.repo, "user", {"enabled": "off"}, [])
        self.assertIsNone(self.hook([BRIEF]))
        self.assertFalse((self.data / "nest").exists())

    def told(self, records, tool_input, session="lead", response=STARTED):
        transcript = self.base / "transcript.jsonl"
        transcript.write_text("".join(json.dumps(r) + "\n" for r in records))
        payload = {"session_id": session, "hook_event_name": "PostToolUse", "transcript_path": str(transcript),
                   "tool_input": tool_input, "tool_response": response}
        ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), "post-start"], capture_output=True,
                             text=True, input=json.dumps(payload),
                             env={**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data),
                                  "CLAUDE_PROJECT_DIR": str(self.repo), VERSION: "9.1"})
        self.assertEqual(ran.returncode, 0, ran.stderr)
        if not ran.stdout:
            return ""
        out = json.loads(ran.stdout)["hookSpecificOutput"]
        self.assertEqual(sorted(out), ["additionalContext", "hookEventName"])  # no decision of any kind
        return out["additionalContext"]

    def test_a_conductor_that_starts_a_plain_session_is_told_to_use_leads(self):
        rules = {"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "Conductor settings in force:\n  unit           release"}]}}
        plain = {"title": "v1.0.0", "prompt": "[orchestra: conductor-started session]\nYou are the session."}
        lead = {"title": "Foundry Lead",
                "prompt": "[orchestra: conductor-started session]\nFirst read x and follow its Lead part."}
        drafter = {"title": "Foundry Drafter - 1 Coding", "prompt": "[orchestra: drafter]\njob: j1-d1"}
        self.assertIn("nest.md", self.told([BRIEF, rules], plain))
        for started in (lead, drafter, {**plain, "initiation": "offer"}):
            self.assertEqual(self.told([BRIEF, rules], started), "", started)
        self.assertEqual(self.told([BRIEF, rules], plain, response=REFUSED), "")
        self.assertEqual(self.told([BRIEF, said("Conductor settings in force:")], plain), "")  # not a tool's result
        self.assertEqual(self.told([BRIEF], plain), "")
        self.settings(enabled="off")
        self.assertEqual(self.told([BRIEF, rules], plain), "")

    def test_a_conductor_named_in_a_jobs_file_is_told_too(self):
        self.jobs({"conductor_cli": "lead", "state": "done"})
        self.settings(enabled="on")
        self.assertIn("nest.md", self.told([BRIEF], {"title": "v1.0.0", "prompt": "do it"}))

    def test_the_hook_is_registered(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        for event in ("PostToolUse", "PostToolUseFailure"):
            kinds = [h["args"][1] for group in hooks[event] if group["matcher"] == "mcp__ccd_session__start_session"
                     for h in group["hooks"]]
            self.assertEqual(kinds, ["post-start"], event)


class SayTest(NestCase):
    def setUp(self):
        super().setUp()
        self.settings(enabled="on")
        self.version("1.0")

    def version(self, number):
        patch = mock.patch.dict(os.environ, {VERSION: number})
        patch.start()
        self.addCleanup(patch.stop)

    def attempt(self, result, turn="first turn", *more):
        self.ok("start-result", "--result", result, "--text", "said", "--turn", turn, *more)

    FEW = "start few sessions"
    TRIED = "a new app version: this Lead has tried 3"

    def refused_draft(self, job):
        return self.refused(*self.job("draft", job, "--area", "src", "--from", "main"))

    def test_three_tries_on_a_new_version_until_a_start_works(self):
        self.attempt("started")
        self.assertNotIn(self.FEW, self.ok("starts"))
        self.version("2.0")
        self.brief("j1", "j2", "j3", "j4")
        for job in ("j1", "j2", "j3"):
            self.draft(job)
            self.attempt("refused", "user message")
            self.ok(*self.job("drop", job))
        self.assertIn(self.FEW, self.ok("starts"))
        self.assertIn('"id": "j1"', self.ok("next", "--plugin", "foundry"))  # a job is still given
        self.assertIn(self.TRIED, self.refused_draft("j4"))
        self.attempt("started")
        self.assertNotIn(self.FEW, self.ok("starts"))
        self.draft("j4")

    def test_jobs_done_without_a_start_do_not_count(self):
        self.attempt("started")
        self.version("2.0")
        self.brief("j1", "j2", "j3", "j4")
        for job in ("j1", "j2", "j3"):
            self.draft(job)
            self.ok(*self.job("drop", job))
        self.draft("j4")

    def test_only_this_leads_starts_on_this_version_count(self):
        self.attempt("started")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "lead-cli"}):
            for _ in range(3):
                self.attempt("refused", "user message")  # this Lead's, on the old version
            self.version("2.0")
            for _ in range(3):
                self.attempt("refused", "user message", "--session-id", "another")
            self.brief("j1")
            self.draft("j1")
            for _ in range(3):
                self.attempt("refused", "user message")
            self.assertIn(self.TRIED, self.refused("spare", "--plugin", "foundry", "--from", "main"))

    def test_an_unchanged_version_holds_no_start(self):
        self.attempt("started")
        for _ in range(4):
            self.attempt("refused", "user message")
        self.brief("j1")
        self.draft("j1")

    def test_a_start_that_used_to_work(self):
        self.attempt("refused", "user message")
        self.attempt("started")
        self.assertNotIn("Tell the user", self.ok("starts"))
        self.attempt("refused")
        out = self.ok("starts")
        self.assertIn("Tell the user: a start that used to work was refused (first turn)", out)
        self.assertNotIn("(user message)", out)

    def test_each_fallback(self):
        self.assertEqual(self.ok("fallback").strip(), "no fallback needed")
        self.attempt("refused", "note from a started session")
        self.assertIn("one Lead per job", self.ok("fallback"))
        self.attempt("refused")
        self.assertIn("clicks the card", self.ok("fallback"))
        self.attempt("refused", "first turn", "--remote-control")
        self.assertIn("stop and tell the user", self.ok("fallback"))
        self.version("2.0")
        self.assertEqual(self.ok("fallback").strip(), "no fallback needed")


if __name__ == "__main__":
    unittest.main()
