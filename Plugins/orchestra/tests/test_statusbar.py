import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import statusbar  # noqa: E402

SESSION = "s-1"


class StatusbarTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.project = Path(self.tmp.name) / "project"
        self.data.mkdir()
        (self.project / ".claude").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def event(self, part, action, session=SESSION, t="2026-12-12T20:00:00Z", **extra):
        with open(self.data / "events.jsonl", "a") as fh:
            fh.write(json.dumps({"t": t, "session": session, "part": part, "action": action, **extra}) + "\n")

    def state(self, since=0.0, environ=None):
        return statusbar.state(self.data, self.project, SESSION, since=since, environ=environ or {})

    def test_defaults(self):
        s = self.state()
        self.assertEqual((s["disabled"], s["error"], s["skipped_at"]), (False, None, None))
        self.assertEqual(s["roles"]["main"], "Conductor")
        self.assertEqual(s["roles"]["orchestra-digest"], "Reader")
        self.assertEqual(s["roles"]["orchestra-draft-strong"], "Senior Drafter")
        self.assertEqual(set(s["roles"]), {"main", "orchestra-digest", "orchestra-digest-deep", "orchestra-inventory",
                                           "orchestra-draft", "orchestra-draft-strong", "orchestra-review",
                                           "orchestra-implement", "orchestra-implement-strong", "orchestra-implement-review",
                                           "orchestra-build", "orchestra-build-strong", "orchestra-build-review"})
        self.assertEqual(s["roles"]["orchestra-build"], s["roles"]["orchestra-draft"])

    def test_role_names_come_from_settings(self):
        (self.data / "settings.json").write_text('{"roles.draft": "Composer", "roles.main": "Maestro"}')
        roles = self.state()["roles"]
        self.assertEqual((roles["orchestra-draft"], roles["main"]), ("Composer", "Maestro"))

    def test_disabled_by_setting_or_environment(self):
        self.assertTrue(self.state(environ={"ORCHESTRA": "off"})["disabled"])
        (self.data / "settings.json").write_text('{"enabled": false}')
        self.assertTrue(self.state()["disabled"])

    def test_bad_settings_are_an_error(self):
        (self.data / "settings.json").write_text('{"roles.drfat": "x"}')
        s = self.state()
        self.assertIn("roles.drfat", s["error"])

    def test_blank_role_name_is_an_error(self):
        (self.data / "settings.json").write_text('{"roles.review": "  "}')
        self.assertIn("roles.review", self.state()["error"])

    def test_hook_error_since_session_start_is_an_error(self):
        log = self.data / "hook-errors.log"
        log.write_text("2020-01-01T00:00:00 post-read\nTraceback ...\n")
        self.assertIsNone(self.state(since=time.time() - 60)["error"])
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        with open(log, "a") as fh:
            fh.write(f"{stamp} post-bash\nTraceback ...\nKeyError: 'x'\n")
        self.assertIn("post-bash", self.state(since=time.time() - 60)["error"])

    def test_meaningful_skips_only(self):
        self.event("filter", "declined", reason="short", t="2026-12-12T20:00:01Z")
        self.event("gate", "declined", reason="line_range", t="2026-12-12T20:00:02Z")
        self.event("digest", "declined", reason="small", t="2026-12-12T20:00:03Z")
        self.assertIsNone(self.state()["skipped_at"])
        self.event("gate", "declined", reason="second_attempt", t="2026-12-12T20:00:04Z")
        self.event("filter", "long_unlisted", t="2026-12-12T20:00:05Z")
        self.event("filter", "declined", reason="short", t="2026-12-12T20:00:06Z")
        self.assertEqual(self.state()["skipped_at"], statusbar.epoch("2026-12-12T20:00:05Z"))

    def test_other_sessions_ignored(self):
        self.event("filter", "long_unlisted", session="other")
        self.assertIsNone(self.state()["skipped_at"])


if __name__ == "__main__":
    unittest.main()
