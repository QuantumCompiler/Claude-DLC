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
