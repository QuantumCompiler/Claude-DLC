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

    def test_each_run_says_its_plugin(self):
        self.assertEqual([r["persona"] for r in views.list_runs(self.data)], ["", ""])
        state = json.loads((self.data / "playbook" / "s1.json").read_text())
        state["stage_pack"] = {"name": "compass:write"}
        (self.data / "playbook" / "s1.json").write_text(json.dumps(state))
        self.assertEqual(views.list_runs(self.data)[0]["persona"], "compass")
        state["routine"] = {"name": "atelier:ui-spec"}
        (self.data / "playbook" / "s1.json").write_text(json.dumps(state))
        (self.data / "flows" / "f1").mkdir(parents=True)
        (self.data / "flows" / "f1" / "state.json").write_text(json.dumps({"tree": {}, "routine": "compass:idea-to-spec"}))
        rows = views.list_runs(self.data)
        self.assertEqual([(r["kind"], r["persona"]) for r in rows],
                         [("implementation", "atelier"), ("implementation", ""), ("flow", "compass")])

    def test_a_budget_stopped_run_is_stopped(self):
        base = self.data / "playbook"
        (base / "s1" / "20261212-090000-bbbbbb" / "report.md").write_text(
            "Orchestra implementation report: Earlier\nRESULT: stopped (budget)\n")
        rows = views.list_runs(self.data)
        self.assertEqual([r["result"] for r in rows], ["pass", "stopped"])
        state = json.loads((base / "s1.json").read_text())
        state.update(budget_stopped=True, outcome="budget: the run has spent $2")
        (base / "s1.json").write_text(json.dumps(state))
        self.assertEqual(views.list_runs(self.data)[0]["result"], "stopped")

    def test_a_plain_stopped_report_is_not_a_budget_stop(self):
        base = self.data / "playbook"
        (base / "s1" / "20261212-090000-bbbbbb" / "report.md").write_text(
            "Orchestra implementation report: Earlier\nRESULT: stopped\n")
        rows = views.list_runs(self.data)
        self.assertEqual([r["result"] for r in rows], ["pass", "unfinished"])

    def test_run_detail(self):
        d = views.run_detail(self.data, "s1", "20261213-100000-aaaaaa")
        self.assertEqual(d["diff"], "+x\n")
        self.assertEqual(d["checks"][0]["summary"], "ok")
        self.assertEqual(views.run_detail(self.data, "s1", "20261212-090000-bbbbbb")["checks"], [])

    def test_run_detail_refuses_paths(self):
        for session, run in (("..", ""), ("s1", "../.."), ("s1", "nope")):
            self.assertIsNone(views.run_detail(self.data, session, run))

    def test_plan_limits_absent_without_a_snapshot(self):
        self.assertEqual(views.plan_limits(self.data), {"available": False})

    def test_plan_limits_drop_an_expired_window_and_carry_the_age(self):
        (self.data / "plan-limits.json").write_text(json.dumps({
            "captured_at": 1000.0,
            "five_hour": {"used_percentage": 42, "resets_at": 1500},
            "seven_day": {"used_percentage": 17, "resets_at": 5000}}))
        out = views.plan_limits(self.data, now=1200.0)
        self.assertEqual(out["age_seconds"], 200)
        self.assertEqual(out["five_hour"], {"used_percentage": 42, "resets_at": 1500})
        self.assertEqual(out["seven_day"]["used_percentage"], 17)
        later = views.plan_limits(self.data, now=2000.0)
        self.assertNotIn("five_hour", later)
        self.assertIn("seven_day", later)

    def test_plan_limits_say_whether_the_reading_is_fresh(self):
        (self.data / "plan-limits.json").write_text(json.dumps({
            "captured_at": 1000.0, "five_hour": {"used_percentage": 42, "resets_at": 99999}}))
        self.assertTrue(views.plan_limits(self.data, now=1000.0 + 15 * 60)["fresh"])
        self.assertFalse(views.plan_limits(self.data, now=1000.0 + 15 * 60 + 1)["fresh"])
        self.assertTrue(views.plan_limits(self.data, now=1000.0 + 20 * 60, stale_minutes=30)["fresh"])
        (self.data / "plan-limits.json").write_text(json.dumps({"five_hour": {"used_percentage": 1, "resets_at": 99999}}))
        self.assertFalse(views.plan_limits(self.data, now=20)["fresh"])

    def test_plan_limits_keep_a_missing_window_missing(self):
        (self.data / "plan-limits.json").write_text(json.dumps({"captured_at": 10, "seven_day": {"used_percentage": 5, "resets_at": 99}}))
        out = views.plan_limits(self.data, now=20)
        self.assertNotIn("five_hour", out)
        self.assertTrue(out["available"])
        (self.data / "plan-limits.json").write_text("{broken")
        self.assertEqual(views.plan_limits(self.data), {"available": False})

    def test_an_empty_data_folder(self):
        with tempfile.TemporaryDirectory() as empty:
            data = Path(empty)
            self.assertEqual(views.list_runs(data), [])
            self.assertEqual(views.recent_sessions(data), [])
            self.assertEqual(views.measurements(data)["tasks"], [])
            self.assertEqual(views.home(data, None)["runs_total"], 0)

    def record(self, folder, name, orchestra="on", check="pass", usd="0.5", **more):
        path = self.data / "runs" / folder
        path.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(json.dumps({"orchestra": orchestra, "check": check, "total_usd": usd, **more}))

    def test_measurements_skip_playbook_run_folders_and_keep_the_task(self):
        playbook = self.data / "runs" / "20261216-174803-d7e844"
        playbook.mkdir(parents=True)
        (playbook / "input.json").write_text(json.dumps({"goal": "x"}))
        (playbook / "state.json").write_text(json.dumps({"run_id": "20261216-174803-d7e844"}))
        self.record("digest-cost-large", "a-off.json", "off", usd="1.0")
        self.record("digest-cost-large", "b-on.json", "on", usd="0.5")
        tasks = views.measurements(self.data)["tasks"]
        self.assertEqual([t["task"] for t in tasks], ["digest-cost-large"])
        self.assertNotIn("error", tasks[0])
        self.assertEqual(len(tasks[0]["records"]), 2)

    def test_measurements_use_only_the_measured_files_of_a_mixed_folder(self):
        self.record("task-a", "a-off.json", "off")
        self.record("task-a", "b-on.json", "on")
        (self.data / "runs" / "task-a" / "state.json").write_text(json.dumps({"done": True}))
        (self.data / "runs" / "task-a" / "list.json").write_text("[1, 2]")
        self.record("task-a", "c-half.json", "on", usd="not a number")
        tasks = views.measurements(self.data)["tasks"]
        self.assertEqual(len(tasks), 1)
        self.assertEqual(len(tasks[0]["records"]), 2)

    def test_a_half_formed_record_is_a_task_error_not_an_exception(self):
        self.record("task-b", "half.json", "on", check="maybe")
        (self.data / "runs" / "task-c").mkdir()
        (self.data / "runs" / "task-c" / "bad.json").write_text("{broken")
        tasks = {t["task"]: t for t in views.measurements(self.data)["tasks"]}
        self.assertIn("half.json", tasks["task-b"]["error"])
        self.assertIn("error", tasks["task-c"])

    def test_a_record_that_is_not_text_is_a_task_error_not_an_exception(self):
        (self.data / "runs" / "task-d").mkdir(parents=True)
        (self.data / "runs" / "task-d" / "binary.json").write_bytes(b"\xff\xfe\x00\x80")
        tasks = {t["task"]: t for t in views.measurements(self.data)["tasks"]}
        self.assertIn("binary.json", tasks["task-d"]["error"])


if __name__ == "__main__":
    unittest.main()
