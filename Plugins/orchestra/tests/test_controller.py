import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from orchestra_core import controller as ctl  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402
from test_ledger import RATES, record, write_jsonl  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.data, self.projects = base / "data", base / "projects"
        self.data.mkdir()
        self.settings = cfg.load(self.data, base / "proj", {})["values"]
        self.events = []
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def digest_answer(self, lines, size, reader_out_tokens, reread=False):
        """One session: an Opus main call, a Haiku reader sub-agent, and the Digest events."""
        self.n += 1
        sid, tu = f"s{self.n}", f"tu{self.n}"
        main = self.projects / "p" / f"{sid}.jsonl"
        write_jsonl(main, [record(msg_id=f"m{self.n}", inp=10)])
        sub = main.with_suffix("") / "subagents"
        write_jsonl(sub / "agent-r.jsonl", [record(model="claude-haiku-5-5", msg_id=f"r{self.n}", out=reader_out_tokens)])
        (sub / "agent-r.meta.json").write_text(json.dumps({"agentType": "orchestra:orchestra-digest", "toolUseId": tu}))
        self.events.append({"session": sid, "part": "digest", "action": "answered", "file": f"f{self.n}.cpp",
                            "tool_use_id": tu, "lines": lines, "bytes": size, "answer_bytes": 350, "tier": "reader"})
        if reread:
            self.events.append({"session": sid, "part": "digest", "action": "read_after_digest", "file": f"f{self.n}.cpp"})

    def run_tune(self):
        (self.data / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in self.events))
        return ctl.tune(self.data, self.settings, RATES, self.projects)


class DigestTuneTest(Base):
    def test_too_little_evidence(self):
        for _ in range(3):
            self.digest_answer(250, 8000, 400_000)
        out = self.run_tune()
        self.assertEqual(out["proposals"], [])
        self.assertTrue(any("3 answer(s)" in n and "5 needed" in n for n in out["notes"]), out["notes"])

    def test_raise_when_small_files_lose(self):
        # Reader cost $0.20 (400k Haiku output tokens) against a 8 KB file read directly on Opus (~$0.018): a loss.
        for lines in (220, 250, 280, 300, 330, 360):
            self.digest_answer(lines, 9000, 400_000)
        for lines in (2000, 3000):  # big files where Digest wins
            self.digest_answer(lines, 150_000, 2000)
        out = self.run_tune()
        [p] = [p for p in out["proposals"] if p["key"] == "digest.min_file_lines"]
        self.assertEqual((p["old"], p["new"]), (200, 400))
        self.assertIn("6 of 6", p["evidence"])

    def test_reread_counts_as_loss(self):
        for lines in (900, 950, 1000, 1050, 1100):
            self.digest_answer(lines, 40_000, 2000, reread=True)
        out = self.run_tune()
        [p] = [p for p in out["proposals"] if p["key"] == "digest.min_file_lines"]
        self.assertEqual(p["new"], 1150)

    def test_no_change_when_digest_wins(self):
        for lines in (300, 500, 800, 1200, 4000):
            self.digest_answer(lines, lines * 40, 2000)
        out = self.run_tune()
        self.assertEqual([p for p in out["proposals"] if p["key"] == "digest.min_file_lines"], [])


class GateFilterTuneTest(Base):
    def test_gate_raised_when_always_overridden(self):
        for i in range(5):
            self.events += [{"session": f"g{i}", "part": "gate", "action": "stopped_read", "file": "a.cpp", "bytes": 60_000 + i * 1000},
                            {"session": f"g{i}", "part": "gate", "action": "declined", "reason": "second_attempt", "file": "a.cpp", "bytes": 60_000 + i * 1000}]
        out = self.run_tune()
        [p] = [p for p in out["proposals"] if p["key"] == "gate.read_min_bytes"]
        self.assertEqual((p["old"], p["new"]), (50_000, 70_000))

    def test_filter_kind_added_and_min_raised(self):
        for i in range(5):
            self.events.append({"session": f"b{i}", "part": "filter", "action": "long_unlisted", "command": "bazel", "lines": 900 + i})
            self.events.append({"session": f"b{i}", "part": "filter", "action": "long_unlisted", "command": "cat", "lines": 900})
            self.events += [{"session": f"f{i}", "part": "filter", "action": "summarised", "command": "ninja", "lines": 400},
                            {"session": f"f{i}", "part": "filter", "action": "log_read", "file": "x.log", "full": True}]
        out = self.run_tune()
        keys = {p["key"]: p for p in out["proposals"]}
        self.assertEqual(keys["filter.noisy_commands"]["new"][-1], "bazel")
        self.assertNotIn("cat", keys["filter.noisy_commands"]["new"])
        self.assertEqual(keys["filter.min_output_lines"]["new"], 400)


class ApplyUndoTest(Base):
    def test_round_trip_existing_file(self):
        tf = ctl.thresholds_file(self.data)
        original = b'{\n  "gate.read_min_bytes": 60000,\n  "read_directly": ["x.cpp"]\n}\n'
        tf.write_bytes(original)
        ctl.apply(self.data, [{"key": "digest.min_file_lines", "old": 200, "new": 400, "evidence": ""}])
        self.assertEqual(json.loads(tf.read_text())["digest.min_file_lines"], 400)
        self.assertEqual(json.loads(tf.read_text())["read_directly"], ["x.cpp"])
        ctl.undo(self.data)
        self.assertEqual(tf.read_bytes(), original)

    def test_round_trip_no_file(self):
        tf = ctl.thresholds_file(self.data)
        ctl.apply(self.data, [{"key": "digest.min_file_lines", "old": 200, "new": 400, "evidence": ""}])
        self.assertTrue(tf.is_file())
        ctl.undo(self.data)
        self.assertFalse(tf.exists())
        self.assertIn("Nothing to undo", ctl.undo(self.data))

    def test_applied_values_are_valid_settings(self):
        ctl.apply(self.data, [{"key": "digest.min_file_lines", "old": 200, "new": 400, "evidence": ""}])
        values = cfg.load(self.data, Path(self.tmp.name) / "proj", {})["values"]
        self.assertEqual(values["digest.min_file_lines"], 400)


if __name__ == "__main__":
    unittest.main()
