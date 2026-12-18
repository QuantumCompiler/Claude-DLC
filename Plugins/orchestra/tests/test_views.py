"""What the app's read-only pages are given."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import views  # noqa: E402


class ViewsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        base = self.data / "playbook"
        (base / "s1" / "20261213-100000-aaaaaa").mkdir(parents=True)
        (base / "s1" / "20261212-090000-bbbbbb").mkdir()
        (base / "s1.json").write_text(json.dumps({
            "run_id": "20261213-100000-aaaaaa", "kind": "build", "rules": {"title": "Latest"},
            "started": "2026-12-13T10:00:00Z", "done": True, "checks": [{"ok": True, "exit": 0, "summary": "ok"}]}))
        (base / "s1" / "20261212-090000-bbbbbb" / "report.md").write_text(
            "Orchestra implementation report: Earlier\nRESULT: fail\n")
        (base / "s1" / "20261213-100000-aaaaaa" / "diff-1.patch").write_text("+x\n")

    def test_runs_latest_from_state_and_earlier_from_reports(self):
        rows = views.list_runs(self.data)
        self.assertEqual([(r["title"], r["result"]) for r in rows], [("Latest", "pass"), ("Earlier", "fail")])

    def test_run_detail(self):
        d = views.run_detail(self.data, "s1", "20261213-100000-aaaaaa")
        self.assertEqual(d["diff"], "+x\n")
        self.assertEqual(d["checks"][0]["summary"], "ok")
        self.assertEqual(views.run_detail(self.data, "s1", "20261212-090000-bbbbbb")["checks"], [])

    def test_run_detail_refuses_paths(self):
        for session, run in (("..", ""), ("s1", "../.."), ("s1", "nope")):
            self.assertIsNone(views.run_detail(self.data, session, run))

    def test_an_empty_data_folder(self):
        with tempfile.TemporaryDirectory() as empty:
            data = Path(empty)
            self.assertEqual(views.list_runs(data), [])
            self.assertEqual(views.recent_sessions(data), [])
            self.assertEqual(views.measurements(data)["tasks"], [])
            self.assertEqual(views.home(data, None)["runs_total"], 0)


if __name__ == "__main__":
    unittest.main()
