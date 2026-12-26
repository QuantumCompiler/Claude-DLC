"""The status line: its printed line stays as it was, and it records the plan limits Claude Code reports."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import statusline  # noqa: E402


class PlanLimitsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.file = self.data / "plan-limits.json"

    def run_main(self, info, env=None):
        env = {"CLAUDE_PLUGIN_DATA": str(self.data)} if env is None else env
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(info))), redirect_stdout(out):
            if env == {}:
                os.environ.pop("CLAUDE_PLUGIN_DATA", None)
            code = statusline.main()
        return code, out.getvalue()

    def test_both_windows_are_written(self):
        info = {"transcript_path": "/no/such.jsonl", "rate_limits": {
            "five_hour": {"used_percentage": 42, "resets_at": 1900000000},
            "seven_day": {"used_percentage": 17.5, "resets_at": 1900500000}}}
        code, out = self.run_main(info)
        self.assertEqual((code, out), (0, "orchestra: no transcript yet\n"))  # the printed line is unchanged
        snap = json.loads(self.file.read_text())
        self.assertEqual(snap["five_hour"], {"used_percentage": 42, "resets_at": 1900000000})
        self.assertEqual(snap["seven_day"]["used_percentage"], 17.5)
        self.assertIsInstance(snap["captured_at"], float)
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["plan-limits.json"])  # no temp file left

    def test_a_missing_window_is_kept_missing(self):
        self.run_main({"transcript_path": "/no/such", "rate_limits": {"seven_day": {"used_percentage": 3, "resets_at": 1900500000}}})
        snap = json.loads(self.file.read_text())
        self.assertNotIn("five_hour", snap)
        self.assertIn("seven_day", snap)

    def test_no_limits_no_file(self):
        self.run_main({"transcript_path": "/no/such"})
        self.run_main({"transcript_path": "/no/such", "rate_limits": {}})
        self.assertFalse(self.file.exists())

    def test_no_data_folder_writes_nothing(self):
        code, out = self.run_main({"transcript_path": "/no/such", "rate_limits": {"five_hour": {"used_percentage": 1, "resets_at": 2}}}, env={})
        self.assertEqual(code, 0)
        self.assertEqual(out, "orchestra: no transcript yet\n")
        self.assertFalse(self.data.exists())

    def test_a_cost_that_is_an_estimate_says_so(self):
        rates = statusline.ledger.load_rates()
        price = next(iter(rates["models"].values()))
        rates["models"]["claude-sonnet-9-1"] = {**{k: price[k] for k in statusline.ledger.KINDS}, "found": True}
        transcript = Path(self.tmp.name) / "session.jsonl"
        for speed, marked in (("standard", False), ("fast", True)):
            usage = {"input_tokens": 1000, "output_tokens": 1000, "cache_read_input_tokens": 0,
                     "cache_creation_input_tokens": 0, "speed": speed}
            transcript.write_text(json.dumps({"type": "assistant", "message": {
                "id": "m1", "model": "claude-sonnet-9-1", "usage": usage}}) + "\n")
            with mock.patch.object(statusline.ledger, "load_rates", return_value=rates):
                out = self.run_main({"transcript_path": str(transcript)})[1]
            self.assertTrue(out.startswith("orchestra $"), out)
            self.assertEqual(" est." in out, marked, out)

    def test_errors_are_swallowed(self):
        (Path(self.tmp.name) / "blocker").write_text("a file, not a folder")
        env = {"CLAUDE_PLUGIN_DATA": str(Path(self.tmp.name) / "blocker" / "inside")}
        code, out = self.run_main({"transcript_path": "/no/such", "rate_limits": {"five_hour": {"used_percentage": 1, "resets_at": 2}}}, env=env)
        self.assertEqual((code, out), (0, "orchestra: no transcript yet\n"))
        # a limits value that is not an object at all
        self.assertEqual(self.run_main({"transcript_path": "/no/such", "rate_limits": "x"})[0], 0)
        self.assertEqual(self.run_main({"transcript_path": "/no/such", "rate_limits": {"five_hour": 5}})[0], 0)


if __name__ == "__main__":
    unittest.main()
