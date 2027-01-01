"""The gate asks when its check cannot finish, and ordinary calls go on as before."""

import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from test_autonomous import ROOT, Case, gates
from orchestra_core import timebox

SCRIPTS = ROOT / "scripts"
SHORT = 0.5
RUNNER = """
import sys
sys.path.insert(0, {scripts!r})
sys.argv = ["hook.py", "pre-gate"]
import hook
from orchestra_core import gates, timebox

def boom(*args, **kwargs):
    raise RuntimeError("made to fail")

{patch}
sys.exit(hook.main())
"""
FAIL = 'hook.HANDLERS["pre-gate"] = boom'
FAIL_AFTER = """
real = hook.pre_gate
def after(ctx):
    real(ctx)
    boom()
hook.HANDLERS["pre-gate"] = after
"""


@contextlib.contextmanager
def held(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def bash(command):
    return {"tool": "Bash", "input": {"command": command}}


class Base(Case):
    def setUp(self):
        super().setUp()
        self.home = self.base / "home"
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home), "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
                                             "ORCHESTRA_MACHINE_DIR": str(self.base / "machine")})
        patch.start()
        self.addCleanup(patch.stop)

    def hook(self, tool, tool_input, patch="", data=None, **env):
        """(the decision, None when the call goes ahead; its reason)."""
        payload = {"session_id": "s1", "cwd": str(self.repo), "tool_name": tool, "tool_input": tool_input}
        full = {**os.environ, "CLAUDE_PLUGIN_DATA": str(data or self.data), "CLAUDE_PROJECT_DIR": str(self.repo), **env}
        started = time.monotonic()
        ran = subprocess.run([sys.executable, "-c", RUNNER.format(scripts=str(SCRIPTS), patch=patch)], env=full,
                             input=json.dumps(payload), capture_output=True, text=True, timeout=60, cwd=str(self.base))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertLess(time.monotonic() - started, 10)
        out = json.loads(ran.stdout) if ran.stdout.strip() else {}
        said = out.get("hookSpecificOutput", {})
        return said.get("permissionDecision"), said.get("permissionDecisionReason", "")

    def ordinary(self):
        target = str(self.repo / "a.txt")
        return (("Bash", {"command": "ls"}), ("Bash", {"command": "git status"}),
                ("Edit", {"file_path": target, "old_string": "a", "new_string": "b"}),
                ("mcp__tracker__get_issue", {"id": "1"}))

    def checked(self, event):
        with mock.patch.object(timebox, "LIMIT_S", SHORT), mock.patch.object(timebox, "FILE_LIMIT_S", SHORT):
            started = time.monotonic()
            found = gates.check(event, self.ctx())
        self.assertLess(time.monotonic() - started, 4)
        return found


class FailedCheck(Base):
    def test_a_failure_asks(self):
        for tool, tool_input in self.ordinary():
            with self.subTest(tool):
                decision, reason = self.hook(tool, tool_input, FAIL)
                self.assertEqual(decision, "deny")
                self.assertIn("Ask the user", reason)
                self.assertIn("made to fail", reason)

    def test_the_users_question_and_the_relay_go_on(self):
        for tool in sorted(gates.NEVER_BLOCK | gates._WAKES):
            with self.subTest(tool):
                self.assertIsNone(self.hook(tool, {}, FAIL)[0])

    def test_the_exempt_tools_match_the_gates(self):
        import hook

        self.assertEqual(hook.NOT_STOPPED, gates.NEVER_BLOCK | gates._WAKES)

    def test_switched_off_stays_off(self):
        self.assertIsNone(self.hook("Bash", {"command": "ls"}, FAIL, ORCHESTRA_GATES="off")[0])
        self.assertIsNone(self.hook("Bash", {"command": "ls"}, FAIL, ORCHESTRA="off")[0])

    def test_a_yes_lets_the_call_run(self):
        reason = self.hook("Bash", {"command": "ls"}, FAIL)[1]
        self.say_yes(re.search(r"gate call ([0-9a-f]{10})", reason).group(1))
        self.assertIsNone(self.hook("Bash", {"command": "ls"}, FAIL)[0])
        self.assertEqual(self.hook("Bash", {"command": "ls"}, FAIL)[0], "deny")  # a once yes

    def test_a_judged_call_keeps_its_decision(self):
        self.assertIsNone(self.hook("Bash", {"command": "ls"}, FAIL_AFTER)[0])
        decision, reason = self.hook("Bash", {"command": "git reset --hard"}, FAIL_AFTER)
        self.assertEqual(decision, "deny")
        self.assertIn("gate destructive", reason)

    def test_a_failure_in_the_notes_keeps_the_answer(self):
        self.assertIsNone(self.hook("Bash", {"command": "ls"}, "hook._say = boom")[0])
        self.assertEqual(self.hook("Bash", {"command": "git reset --hard"}, "hook._say = boom")[0], "deny")

    def test_the_words_of_a_stop_failing_still_stops(self):
        self.assertEqual(self.hook("Bash", {"command": "git reset --hard"}, "gates.deny_reason = boom")[0], "deny")

    def test_a_deny_reached_before_the_failure_stays(self):
        self.save(**{"gates.destructive.mode": "enforce"})
        patch = ("real = gates.evaluate\n"
                 "gates.evaluate = lambda gate, *a: boom() if gate == 'mr' else real(gate, *a)")
        decision, reason = self.hook("Bash", {"command": "git reset --hard"}, patch)
        self.assertEqual(decision, "deny")
        self.assertIn("hard stop", reason)


def failing_gate(name):
    return ("real = gates.evaluate\n"
            f"gates.evaluate = lambda gate, *a: boom() if gate == {name!r} else real(gate, *a)")


class Reviewed(Base):
    def asked(self, tool_input, patch):
        return re.search(r"gate call ([0-9a-f]{10})", self.hook("Bash", tool_input, patch)[1]).group(1)

    def test_a_drafters_folder_that_cannot_be_read(self):
        patch = ("import pathlib\n"  # Python before 3.14 raises here; made to raise on any version
                 "seen = pathlib.Path.is_file\n"
                 "def is_file(self):\n"
                 "    if self.parent.name == 'drafters': raise PermissionError('no')\n"
                 "    return seen(self)\n"
                 "pathlib.Path.is_file = is_file")
        self.assertIsNone(self.hook("Bash", {"command": "ls"}, patch)[0])

    def test_a_description_does_not_change_the_id(self):
        self.assertEqual(self.asked({"command": "ls", "description": "one"}, FAIL),
                         self.asked({"command": "ls", "description": "two"}, FAIL))

    def test_what_was_already_asked_about_is_still_said(self):
        reason = self.hook("Bash", {"command": "git push --force origin main"}, failing_gate("mr"))[1]
        self.assertIn("cannot be undone", reason)
        self.assertIn("made to fail", reason)

    def test_nothing_set_up_names_who_can_act(self):
        decision, reason = self.hook("Bash", {"command": "ls"}, "hook.Ctx.__init__ = boom")
        self.assertEqual(decision, "deny")
        self.assertIn("could not start", reason)

    def test_anything_raised_stops(self):
        patch = ("def stop(ctx): raise KeyboardInterrupt\n"
                 "hook.HANDLERS['pre-gate'] = stop")
        self.assertEqual(self.hook("Bash", {"command": "ls"}, patch)[0], "deny")


class HeldLocks(Base):
    def test_the_record_of_yeses(self):
        first = gates.check(bash("git reset --hard"), self.ctx())
        self.say_yes(first.id)
        with held(self.data / "approvals" / "lock"):
            self.assertEqual(self.checked(bash("git reset --hard")).action, "ask")
            self.assertEqual(self.checked(bash("ls")).action, "allow")
        self.assertEqual(self.checked(bash("git reset --hard")).action, "allow")

    def test_the_decision_counts(self):
        with held(self.data / "gates" / "state.json.lock"):
            self.assertEqual(self.checked(bash("git reset --hard")).action, "ask")
            self.assertEqual(self.checked(bash("ls")).action, "allow")
            self.save(**{"gates.destructive.mode": "warn"})
            self.assertEqual(self.checked(bash("git reset --hard")).action, "warn")

    def test_the_release_count(self):
        self.terminal("on")
        event = {"tool": "Agent", "input": {"subagent_type": "general-purpose"}}
        self.assertEqual(self.checked(event).action, "allow")
        locks = list((self.data / "gates").glob("release-*.lock"))
        self.assertTrue(locks)
        with held(locks[0]):
            self.assertEqual(self.checked(event).action, "ask")

    def test_the_hook_answers_while_a_lock_is_held(self):
        with held(self.data / "approvals" / "lock"):
            decision = self.hook("Bash", {"command": "git reset --hard"}, f"timebox.LIMIT_S = {SHORT}")[0]
        self.assertEqual(decision, "deny")

    def test_a_failure_with_the_record_held(self):
        with held(self.data / "approvals" / "lock"):
            self.assertEqual(self.hook("Bash", {"command": "ls"}, FAIL)[0], "deny")

    def test_a_yes_whose_use_cannot_be_recorded(self):
        first = gates.check(bash("git reset --hard"), self.ctx())
        self.say_yes(first.id)
        real = gates._sibling("approvals")._write

        def unwritable(path, entries, entry):
            if entry.get("kind") == "use":
                raise PermissionError("read only")
            return real(path, entries, entry)

        with mock.patch.object(gates._sibling("approvals"), "_write", unwritable):
            self.assertEqual(self.checked(bash("git reset --hard")).action, "ask")


class ReleaseReading(Base):
    def broken(self):
        return mock.patch.object(gates, "_releases", side_effect=RuntimeError("made to fail"))

    def test_it_asks_in_the_mode(self):
        self.terminal("on")
        with self.broken():
            found = self.checked(bash("ls"))
        self.assertEqual(found.action, "ask")
        self.assertIn("release check failed", found.reason)

    def test_the_merge_decision_is_kept(self):
        self.terminal("on")
        for action in ("deny", "ask"):
            merged = gates.Decision(action, "the merge", "conductor", [], "mr", "0" * 10)
            with self.subTest(action), self.broken(), mock.patch.object(gates, "_mr", return_value=merged):
                found = gates.mr(bash("gh pr merge 5"), self.ctx())
                self.assertEqual(found.action, action)
                self.assertNotEqual(found.id, merged.id)  # a yes for the merge alone does not answer this
                self.assertIn("the merge", found.reason)


class SlowSearch(Base):
    def test_an_unfinished_search_counts_as_guarded(self):
        with mock.patch.object(gates, "_guarded_existing", lambda ctx: time.sleep(30)):
            started = time.monotonic()
            with timebox.within(SHORT):
                self.assertTrue(gates._is_guarded_file([str(self.repo / "a.txt")], self.ctx()))
            self.assertLess(time.monotonic() - started, 4)


class OrdinaryCalls(Base):
    def goes_on(self, data=None):
        for tool, tool_input in self.ordinary():
            with self.subTest(tool=tool, input=tool_input):
                self.assertEqual(self.hook(tool, tool_input, data=data), (None, ""))
        self.assertEqual(self.hook("Bash", {"command": "git reset --hard"}, data=data)[0], "deny")

    def put(self, name, content: bytes):
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def locked_down(self, folder: Path, mode: int):
        if os.geteuid() == 0:
            self.skipTest("permissions do not bind root")
        folder.chmod(mode)
        self.addCleanup(folder.chmod, 0o755)

    def test_as_it_is(self):
        self.goes_on()

    def test_a_missing_data_folder(self):
        self.goes_on(self.base / "nowhere")

    def test_a_data_folder_that_cannot_be_written(self):
        self.locked_down(self.data, 0o500)
        self.goes_on()

    def test_a_data_folder_that_cannot_be_made(self):
        parent = self.base / "closed"
        parent.mkdir()
        self.locked_down(parent, 0o500)
        self.goes_on(parent / "data")

    def test_a_file_where_the_data_folder_goes(self):
        (self.base / "file").write_text("")
        self.goes_on(self.base / "file")

    def test_damaged_gate_files(self):
        for name in ("gates/state.json", "gates/log.jsonl", "gates/nested.json"):
            self.put(name, b"\xff\xfe{")
        self.goes_on()

    def test_a_damaged_record_of_yeses(self):
        self.put("approvals/log.jsonl", b"{not a line\n")
        self.goes_on()

    def test_a_broken_settings_file(self):
        self.put("settings.json", b"{not json")
        self.goes_on()

    def test_files_of_an_older_version(self):
        self.put("gates/state.json", b'{"counts": []}')
        self.put("gates/nested.json", b'{"sessions": []}')
        self.goes_on()

    def test_a_data_folder_that_cannot_be_read(self):
        self.locked_down(self.data, 0o000)
        # Python versions differ on whether its files read as absent or as an error
        self.assertIn(self.hook("Bash", {"command": "ls"})[0], (None, "deny"))
        self.assertIsNone(self.hook("AskUserQuestion", {"questions": []})[0])
        self.assertEqual(self.hook("Bash", {"command": "rm -rf build"})[0], "deny")


if __name__ == "__main__":
    unittest.main()
