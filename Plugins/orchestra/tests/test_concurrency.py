import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import concurrency as cc  # noqa: E402
from orchestra_core import gates  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mdir = Path(self.tmp.name) / "machine"

    def tearDown(self):
        self.tmp.cleanup()

    def test_touch_writes_one_record_per_session(self):
        cc.touch(self.mdir, "a", "/p/one", pid=11, now=1000)
        cc.touch(self.mdir, "a", "/p/one", pid=11, now=1100)
        cc.touch(self.mdir, "b/../x", "/p/two", now=1100)
        record = json.loads((self.mdir / "sessions" / "a.json").read_text())
        self.assertEqual((record["session"], record["project"], record["last_seen"], record["pid"]),
                         ("a", "/p/one", 1100, 11))
        self.assertEqual(len(list((self.mdir / "sessions").glob("*.json"))), 2)
        self.assertEqual(list((self.mdir / "sessions").glob(".*")), [])  # no tmp file left

    def test_a_session_counts_while_active_and_expires_after(self):
        cc.touch(self.mdir, "a", "/p", now=1000)
        cc.touch(self.mdir, "b", "/p", now=1000 + 10 * 60)
        self.assertEqual(len(cc.active(self.mdir, 15, now=1000 + 14 * 60)), 2)
        live = cc.active(self.mdir, 15, now=1000 + 20 * 60)  # a is 20 minutes old
        self.assertEqual([r["session"] for r in live], ["b"])
        self.assertFalse((self.mdir / "sessions" / "a.json").exists())  # pruned

    def test_count_includes_the_calling_session_and_never_raises(self):
        self.assertEqual(cc.count(self.mdir, 15, "me"), 1)
        cc.touch(self.mdir, "other", "/p")
        self.assertEqual(cc.count(self.mdir, 15, "me"), 2)
        (self.mdir / "sessions" / "junk.json").write_text("{not json")
        self.assertEqual(cc.count(self.mdir, 15, "me"), 2)
        blocker = Path(self.tmp.name) / "file"
        blocker.write_text("x")
        self.assertEqual(cc.active(blocker / "sub", 15), [])
        cc.touch(blocker / "sub", "a", "/p")  # a store that cannot be written is silent

    def test_writers_conflict_only_for_another_recent_session(self):
        cc.note_edit(self.mdir, "/p/f.py", "a", 15, now=1000)
        self.assertEqual(cc.other_writers(self.mdir, "/p/f.py", "a", 15, now=1100), [])
        self.assertEqual(cc.other_writers(self.mdir, "/p/f.py", "b", 15, now=1100), ["a"])
        self.assertEqual(cc.other_writers(self.mdir, "/p/f.py", "b", 15, now=1000 + 16 * 60), [])
        self.assertEqual(cc.other_writers(self.mdir, "/p/other.py", "b", 15, now=1100), [])
        cc.note_edit(self.mdir, "/p/f.py", "b", 15, now=1200)
        self.assertEqual(cc.other_writers(self.mdir, "/p/f.py", "c", 15, now=1300), ["a", "b"])


class FakeGit:
    """A stand-in for resource.shell: answers the three git calls from a table."""

    def __init__(self, listing="", merged="", tip="tip\n"):
        self.answers = {"worktree": listing, "branch": merged, "rev-parse": tip}
        self.calls = []

    def __call__(self, argv, timeout=8):
        self.calls.append((argv, timeout))
        return self.answers[argv[3]]


def worktree_block(path, branch, head="abc"):
    return f"worktree {path}\nHEAD {head}\nbranch refs/heads/{branch}\n"


class CleanupTest(unittest.TestCase):
    def listing(self, *blocks):
        return "\n".join([worktree_block("/main", "main", "tip"), *blocks])

    def test_it_lists_merged_worktrees_but_not_the_main_one_or_unmerged(self):
        git = FakeGit(self.listing(worktree_block("/wt/done", "done"), worktree_block("/wt/busy", "busy"),
                                   worktree_block("/wt/fresh", "fresh", head="tip")),
                      merged="* main\n+ done\n  fresh\n")
        self.assertEqual(cc.finished_worktrees("/main", git), ["/wt/done"])
        self.assertTrue(all(timeout == 2 for _, timeout in git.calls))

    def test_the_line_names_at_most_five_and_says_nothing_is_removed(self):
        names = [f"w{i}" for i in range(7)]
        git = FakeGit(self.listing(*[worktree_block(f"/wt/{n}", n) for n in names]),
                      merged="\n".join(f"  {n}" for n in names))
        line = cc.cleanup_line("/main", {}, git)
        self.assertIn("7 finished worktree(s)", line)
        self.assertIn("/wt/w4", line)
        self.assertNotIn("/wt/w5", line)
        self.assertIn("2 more", line)
        self.assertIn("can be removed", line)

    def test_off_and_every_failure_give_nothing(self):
        git = FakeGit(self.listing(worktree_block("/wt/done", "done")), merged="  done\n")
        self.assertEqual(cc.cleanup_line("/main", {"gates.concurrency.cleanup": "off"}, git), "")
        self.assertEqual(cc.finished_worktrees("/main", lambda argv, timeout=8: None), [])

        def boom(argv, timeout=8):
            raise RuntimeError("no git")

        self.assertEqual(cc.cleanup_line("/main", {}, boom), "")
        self.assertEqual(cc.finished_worktrees("/main", FakeGit("", "", "")), [])


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.data = self.root / "data"
        self.data.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        os.environ["ORCHESTRA_MACHINE_DIR"] = str(self.root / "machine")
        self.addCleanup(os.environ.pop, "ORCHESTRA_MACHINE_DIR", None)
        self.mdir = self.root / "machine"

    def tearDown(self):
        self.tmp.cleanup()

    def ctx(self, session="s1", **settings):
        return SimpleNamespace(settings={**cfg.load_defaults(), **settings}, data_dir=self.data, project=self.project,
                               session=session, nested=False)

    def edit(self, name="f.py"):
        return {"tool": "Edit", "input": {"file_path": str(self.project / name)}}

    agent = {"tool": "Agent", "input": {"subagent_type": "Explore"}}

    def test_session_cap_modes(self):
        for s in ("a", "b"):
            cc.touch(self.mdir, s, "/p")
        for mode, action in (("off", "allow"), ("warn", "warn"), ("ask", "ask"), ("enforce", "deny")):
            ctx = self.ctx(**{"gates.concurrency.mode": mode, "gates.concurrency.max_sessions": 2})
            d = gates.evaluate("concurrency", self.agent, ctx)  # a, b and this session: three
            self.assertEqual(d.action, action, mode)
        self.assertIn("3 sessions", d.reason)

    def test_no_cap_and_under_the_cap_allow(self):
        for s in ("a", "b"):
            cc.touch(self.mdir, s, "/p")
        self.assertEqual(gates.evaluate("concurrency", self.agent, self.ctx()).action, "allow")  # 0 = no cap
        ctx = self.ctx(**{"gates.concurrency.mode": "enforce", "gates.concurrency.max_sessions": 3})
        self.assertEqual(gates.evaluate("concurrency", self.agent, ctx).action, "allow")
        self.assertEqual(gates.evaluate("concurrency", {"tool": "SessionStart", "input": {}}, ctx).action, "allow")

    def test_an_expired_session_does_not_count(self):
        cc.touch(self.mdir, "old", "/p", now=time.time() - 3600)
        cc.touch(self.mdir, "a", "/p")
        ctx = self.ctx(**{"gates.concurrency.mode": "enforce", "gates.concurrency.max_sessions": 2})
        self.assertEqual(gates.evaluate("concurrency", self.agent, ctx).action, "allow")

    def test_a_second_writer_is_stopped_per_mode(self):
        cc.note_edit(self.mdir, (self.project / "f.py").resolve(), "other", 15)
        for mode, action in (("off", "allow"), ("warn", "warn"), ("ask", "ask"), ("enforce", "deny")):
            d = gates.evaluate("concurrency", self.edit(), self.ctx(**{"gates.concurrency.mode": mode}))
            self.assertEqual(d.action, action, mode)
        self.assertIn("session other is also editing this file", d.reason)

    def test_the_same_session_another_file_and_the_check_off_pass(self):
        cc.note_edit(self.mdir, (self.project / "f.py").resolve(), "s1", 15)
        enforce = {"gates.concurrency.mode": "enforce"}
        self.assertEqual(gates.evaluate("concurrency", self.edit(), self.ctx(**enforce)).action, "allow")
        cc.note_edit(self.mdir, (self.project / "f.py").resolve(), "other", 15)
        self.assertEqual(gates.evaluate("concurrency", self.edit("g.py"), self.ctx(**enforce)).action, "allow")
        off = self.ctx(**enforce, **{"gates.concurrency.max_writers_per_file": 0})
        self.assertEqual(gates.evaluate("concurrency", self.edit(), off).action, "allow")
        two = self.ctx(**enforce, **{"gates.concurrency.max_writers_per_file": 2})
        self.assertEqual(gates.evaluate("concurrency", self.edit(), two).action, "allow")

    def test_an_old_edit_by_another_session_is_forgotten(self):
        cc.note_edit(self.mdir, (self.project / "f.py").resolve(), "other", 15, now=time.time() - 3600)
        ctx = self.ctx(**{"gates.concurrency.mode": "enforce"})
        self.assertEqual(gates.evaluate("concurrency", self.edit(), ctx).action, "allow")

    def test_check_runs_it_on_an_edit_and_never_stops_the_relay(self):
        cc.note_edit(self.mdir, (self.project / "f.py").resolve(), "other", 15)
        ctx = self.ctx(**{"gates.concurrency.mode": "enforce"})
        self.assertEqual(gates.check(self.edit(), ctx).action, "deny")
        self.assertEqual(gates.check({"tool": "SendMessage", "input": {}}, ctx).action, "allow")

    def test_a_broken_machine_dir_fails_open(self):
        blocker = self.root / "file"
        blocker.write_text("x")
        os.environ["ORCHESTRA_MACHINE_DIR"] = str(blocker / "sub")
        ctx = self.ctx(**{"gates.concurrency.mode": "enforce", "gates.concurrency.max_sessions": 1})
        self.assertEqual(gates.evaluate("concurrency", self.edit(), ctx).action, "allow")
        self.assertEqual(gates.evaluate("concurrency", self.agent, ctx).action, "allow")  # counts only this session


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.data = self.root / "data"
        self.data.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        self.mdir = self.root / "machine"

    def tearDown(self):
        self.tmp.cleanup()

    def settings(self, **values):
        (self.data / "settings.json").write_text(json.dumps(values))

    def run_hook(self, kind, tool, tool_input, session="s1"):
        payload = {"session_id": session, "cwd": str(self.project), "tool_name": tool, "tool_input": tool_input}
        env = {k: v for k, v in os.environ.items() if not k.startswith("ORCHESTRA")}
        env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_PROJECT_DIR=str(self.project),
                   ORCHESTRA_MACHINE_DIR=str(self.mdir))
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), kind], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, cwd=self.tmp.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.data / "hook-errors.log").exists())
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else None

    def test_a_gate_hook_call_refreshes_the_session_record(self):
        self.run_hook("pre-gate", "Bash", {"command": "ls"}, session="abc")
        record = json.loads((self.mdir / "sessions" / "abc.json").read_text())
        self.assertEqual((record["session"], record["project"]), ("abc", str(self.project)))

    def test_the_agent_hook_stops_over_the_cap(self):
        self.settings(**{"gates.concurrency.mode": "enforce", "gates.concurrency.max_sessions": 1})
        self.assertIsNone(self.run_hook("pre-automation", "Agent", {"subagent_type": "Explore"}, session="a"))
        out = self.run_hook("pre-automation", "Agent", {"subagent_type": "Explore"}, session="b")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("2 sessions are working at once", out["permissionDecisionReason"])

    def test_an_edit_records_and_a_second_session_is_stopped(self):
        self.settings(**{"gates.concurrency.mode": "enforce"})
        target = str(self.project / "f.py")
        self.assertIsNone(self.run_hook("pre-gate", "Edit", {"file_path": target}, session="a"))
        self.run_hook("post-edit", "Edit", {"file_path": target}, session="a")
        out = self.run_hook("pre-gate", "Edit", {"file_path": target}, session="b")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("session a is also editing this file", out["permissionDecisionReason"])
        self.assertIsNone(self.run_hook("pre-gate", "Edit", {"file_path": target}, session="a"))

    def test_session_start_warns_about_the_cap(self):
        self.settings(**{"gates.concurrency.max_sessions": 1})
        self.run_hook("pre-gate", "Bash", {"command": "ls"}, session="a")
        out = self.run_hook("session-start", "", {}, session="b")
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("2 sessions are working at once", out["additionalContext"])


if __name__ == "__main__":
    unittest.main()
