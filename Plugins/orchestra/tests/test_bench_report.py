"""The bench report's statistics: per-arm mean, min, max, run count, and 'within spread' when ranges overlap."""
import importlib.util
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("bench_report", ROOT / "bench" / "report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
from orchestra_core import runs  # noqa: E402


def run(state, usd, check="pass"):
    return {"orchestra": state, "total_usd": usd, "check": check}


class BenchReport(unittest.TestCase):
    def test_arm_cell_shows_mean_min_max_and_count(self):
        rs = [run("off", "1.00"), run("off", "1.20"), run("off", "0.80")]
        self.assertEqual(report.arm_cell(rs), "$1.00 ($0.80-$1.20, 3 runs)")
        self.assertEqual(report.arm_cell([]), "none")

    def test_summarize_stats(self):
        st = runs.summarize([run("on", "0.50"), run("on", "0.70"), run("on", "0.60", "fail")])
        self.assertEqual((st["n"], st["min"], st["max"], st["passed"]), (3, Decimal("0.50"), Decimal("0.70"), 2))
        self.assertEqual(st["mean"], Decimal("0.60"))

    def test_overlapping_ranges_are_within_spread(self):
        c = runs.compare([run("off", "1.00"), run("off", "1.30"), run("on", "1.20"), run("on", "1.50")])
        self.assertTrue(c["within_spread"])
        self.assertEqual(report.verdict(c), "within spread")

    def test_touching_ranges_overlap(self):
        c = runs.compare([run("off", "1.00"), run("off", "1.20"), run("on", "1.20"), run("on", "1.40")])
        self.assertTrue(c["within_spread"])

    def test_separate_ranges_are_beyond_spread(self):
        c = runs.compare([run("off", "1.00"), run("off", "1.10"), run("on", "0.60"), run("on", "0.70")])
        self.assertFalse(c["within_spread"])
        self.assertEqual(report.verdict(c), "beyond spread")

    def test_large_gap_with_wide_spread_is_within(self):
        # The old rule (|difference| <= widest range) called this beyond; the ranges overlap, so it is within.
        c = runs.compare([run("off", "0.50"), run("off", "1.50"), run("on", "1.40"), run("on", "1.45")])
        self.assertTrue(c["within_spread"])

    def test_one_run_each_is_not_a_finding(self):
        c = runs.compare([run("off", "1.00"), run("on", "0.50")])
        self.assertIsNone(c["within_spread"])
        self.assertEqual(report.verdict(c), "one run each")


if __name__ == "__main__":
    unittest.main()


class FailedZeroRuns(unittest.TestCase):
    def test_failed_zero_runs_are_split_out(self):
        rs = [run("on", "0.80"), run("on", "0", "fail"), run("on", "0.0000", "fail"), run("on", "0.70", "fail")]
        kept, dropped = report.split_failed(rs)
        self.assertEqual(len(kept), 2)  # a failed run that cost money still counts
        self.assertEqual(len(dropped), 2)
        self.assertEqual(report.left_out(0), "")
        self.assertEqual(report.left_out(2), " (+2 failed $0 left out)")

    def test_tokens_of_an_empty_record(self):
        self.assertEqual(report.tokens({"tokens_by_kind": {}}), 0)
        self.assertEqual(report.tokens({}), 0)

    def test_report_runs_with_failed_zero_records(self):
        import json, subprocess, tempfile
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "runs" / "port-regex-partial"
            folder.mkdir(parents=True)
            for i, (state, usd, check, toks) in enumerate([("off", "1.00", "pass", {"input": 1, "cache_read": 2, "output": 3}),
                                                           ("on", "0.80", "pass", {"input": 1, "cache_read": 2, "output": 3}),
                                                           ("on", "0", "fail", {})]):
                (folder / f"r{i}.json").write_text(json.dumps({
                    "orchestra": state, "total_usd": usd, "check": check, "tokens_by_kind": toks,
                    "session_id": f"sess{i:04d}xx", "task": "port-regex-partial"}))
            out = subprocess.run([sys.executable, str(ROOT / "bench" / "report.py"), "--data", d],
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("(+1 failed $0 left out)", out.stdout)
