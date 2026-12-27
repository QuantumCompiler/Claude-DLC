"""Attempts to start a session: what the hook records (hook.py post-start) and what `orchestra.py nest` says of them."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from test_nest import ROOT, NestCase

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

    def test_few_jobs_after_a_new_version_until_a_start_works(self):
        self.attempt("started")
        self.assertNotIn("take few jobs", self.ok("starts"))
        self.version("2.0")
        self.attempt("refused", "user message")
        self.assertIn("take few jobs", self.ok("starts"))
        self.brief("j1", "j2", "j3", "j4")
        for job in ("j1", "j2", "j3"):
            self.draft(job)
            self.ok(*self.job("drop", job))
        self.assertIn("take few jobs", self.refused(*self.job("draft", "j4", "--area", str(self.area))))
        self.attempt("started")
        self.assertNotIn("take few jobs", self.ok("starts"))
        self.draft("j4")

    def test_one_start_on_a_new_version_ends_the_few_jobs_limit(self):
        self.attempt("started")
        self.version("2.0")
        self.brief("j1", "j2", "j3", "j4")
        for job in ("j1", "j2", "j3"):
            self.draft(job)
            self.ok(*self.job("drop", job))
        self.assertIn("take few jobs", self.refused(*self.job("draft", "j4", "--area", str(self.area))))
        self.attempt("started")
        self.assertNotIn("take few jobs", self.ok("starts"))
        self.draft("j4")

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
