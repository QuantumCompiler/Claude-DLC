import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from orchestra_core import gates  # noqa: E402
from orchestra_core import resource  # noqa: E402

GB = 1024 ** 3
FINE = {"free_ram_pct": 80, "load_per_core": 0.1, "free_disk_gb": 500}

from orchestra_core import provenance  # noqa: E402

provenance.refusal = lambda how: None  # a test is not the user's session; test_provenance covers the check



class HookResourceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data, self.project, self.machine = root / "data", root / "project", root / "machine"
        for folder in (self.data, self.project, self.machine):
            folder.mkdir()
        # injected hardware: 8 cores, 32 GB (caps: xcodebuild 2, tests 2, docker 2)
        (self.machine / "hardware.json").write_text(
            json.dumps({"t": time.time(), "cores": 8, "ram_bytes": 32 * GB, "gpu": None}))
        self.settings = {}

    def tearDown(self):
        self.tmp.cleanup()

    def settle(self, **settings):
        self.settings.update(settings)
        (self.data / "settings.json").write_text(json.dumps(self.settings))

    def hook(self, kind, command=None, call="call-1", session="s1", load=FINE, extra_env=None, payload=None):
        body = payload or {"session_id": session, "cwd": str(self.project), "tool_name": "Bash",
                           "tool_input": {"command": command or ""}, "tool_use_id": call}
        env = {k: v for k, v in os.environ.items() if not k.startswith("ORCHESTRA")}
        env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_PROJECT_DIR=str(self.project),
                   ORCHESTRA_MACHINE_DIR=str(self.machine), ORCHESTRA_FAKE_LOAD=json.dumps(load))
        env.update(extra_env or {})
        done = subprocess.run([sys.executable, str(SCRIPTS / "hook.py"), kind], input=json.dumps(body), env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout).get("hookSpecificOutput") if done.stdout.strip() else None

    def denied(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def count(self, cls):
        return resource.active_count(self.machine, cls)

    def log(self):
        return gates.read_lines(self.data / "gates" / "log.jsonl")

    def test_a_light_command_is_untouched(self):
        self.assertIsNone(self.hook("pre-resource", "git status"))
        self.assertFalse((self.machine / "slots").exists())

    def test_a_heavy_command_takes_a_slot_and_the_post_hook_gives_it_back(self):
        self.assertIsNone(self.hook("pre-resource", "xcodebuild build"))
        self.assertEqual(self.count("xcodebuild"), 1)
        self.assertTrue((self.machine / "leases-by-call" / "call-call-1").exists())
        self.hook("post-bash", payload={"session_id": "s1", "cwd": str(self.project), "tool_name": "Bash",
                                        "tool_input": {"command": "xcodebuild build"}, "tool_use_id": "call-1",
                                        "tool_response": {"stdout": "ok", "stderr": ""}})
        self.assertEqual(self.count("xcodebuild"), 0)
        self.assertEqual(list((self.machine / "leases-by-call").iterdir()), [])

    def test_a_failed_call_gives_its_slot_back_too(self):
        self.hook("pre-resource", "pytest")
        self.assertEqual(self.count("tests"), 1)
        self.hook("post-bash-failure", payload={"session_id": "s1", "cwd": str(self.project), "tool_name": "Bash",
                                                "tool_input": {"command": "pytest"}, "tool_use_id": "call-1",
                                                "error": "exit 1"})
        self.assertEqual(self.count("tests"), 0)

    def test_at_the_cap_the_command_is_denied_with_the_queue_and_an_approval_id(self):
        self.settle(**{"gates.resource.cap.tests": 1, "gates.resource.wait_seconds": 0})
        self.assertIsNone(self.hook("pre-resource", "pytest a", call="c1", session="s1"))
        reason = self.denied(self.hook("pre-resource", "pytest b", call="c2", session="s2"))
        self.assertIn("queued behind 1 tests job", reason)
        self.assertIn("Retry in a minute", reason)
        ident = gates._ident("resource", "pytest b")
        self.assertIn(f"approve {ident}", reason)
        entry = [e for e in self.log() if e["gate"] == "resource"][-1]
        self.assertEqual((entry["action"], entry["class"], entry["waited"]), ("ask", "tests", 0.0))
        self.assertEqual(self.count("tests"), 1)

    def test_a_nested_session_relays_the_ask_to_the_conductor(self):
        self.settle(**{"gates.resource.cap.tests": 1, "gates.resource.wait_seconds": 0})
        self.hook("pre-resource", "pytest a", call="c1")
        reason = self.denied(self.hook("pre-resource", "pytest b", call="c2", session="s2",
                                       extra_env={"ORCHESTRA_GATES": "nested"}))
        self.assertIn("SendMessage", reason)
        self.assertIn("conductor", reason)

    def test_the_users_yes_lets_it_run_once_without_a_slot(self):
        self.settle(**{"gates.resource.cap.tests": 1, "gates.resource.wait_seconds": 0})
        self.hook("pre-resource", "pytest a", call="c1")
        self.denied(self.hook("pre-resource", "pytest b", call="c2", session="s2"))
        gates.approve(self.data, gates._ident("resource", "pytest b"))
        self.assertIsNone(self.hook("pre-resource", "pytest b", call="c3", session="s2"))
        self.assertEqual(self.count("tests"), 1)
        self.denied(self.hook("pre-resource", "pytest b", call="c4", session="s2"))  # a once yes is used up

    def test_waiting_is_logged_as_a_resource_wait(self):
        self.settle(**{"gates.resource.cap.tests": 1, "gates.resource.wait_seconds": 10})
        held = resource.acquire(self.machine, "tests", "other", 1)
        releaser = subprocess.Popen([sys.executable, "-c",
                                     f"import time,sys; sys.path.insert(0, {str(SCRIPTS)!r}); "
                                     f"from orchestra_core import resource; time.sleep(1.5); "
                                     f"resource.release({str(self.machine)!r}, {held!r})"])
        try:
            self.assertIsNone(self.hook("pre-resource", "pytest", session="s2"))
        finally:
            releaser.wait()
        entry = [e for e in self.log() if e["gate"] == "resource"][-1]
        self.assertEqual((entry["action"], entry["class"]), ("allow", "tests"))
        self.assertGreaterEqual(entry["waited"], 1)

    def test_refuse_denies_at_once_with_no_approval_id(self):
        self.settle(**{"gates.resource.cap.tests": 1, "gates.resource.at_cap": "refuse"})
        self.hook("pre-resource", "pytest a", call="c1")
        started = time.time()
        reason = self.denied(self.hook("pre-resource", "pytest b", call="c2", session="s2"))
        self.assertLess(time.time() - started, 20)
        self.assertNotIn("approve ", reason)

    def test_wait_waits_the_full_time_and_never_asks(self):
        self.settle(**{"gates.resource.cap.tests": 1, "gates.resource.at_cap": "wait",
                       "gates.resource.wait_seconds": 2})
        self.hook("pre-resource", "pytest a", call="c1")
        started = time.time()
        reason = self.denied(self.hook("pre-resource", "pytest b", call="c2", session="s2"))
        self.assertGreaterEqual(time.time() - started, 2)
        self.assertNotIn("approve ", reason)

    def test_warn_lets_it_run_and_records_it(self):
        self.settle(**{"gates.resource.mode": "warn", "gates.resource.cap.tests": 1})
        self.hook("pre-resource", "pytest a", call="c1")
        self.assertIsNone(self.hook("pre-resource", "pytest b", call="c2", session="s2"))
        entry = [e for e in self.log() if e["gate"] == "resource"][-1]
        self.assertEqual(entry["action"], "warn")

    def test_off_and_switched_off_skip_the_gate(self):
        self.settle(**{"gates.resource.mode": "off"})
        self.assertIsNone(self.hook("pre-resource", "xcodebuild build"))
        self.assertFalse((self.machine / "slots").exists())
        self.settle(**{"gates.resource.mode": "ask"})
        self.assertIsNone(self.hook("pre-resource", "xcodebuild build", extra_env={"ORCHESTRA_GATES": "off"}))
        self.assertFalse((self.machine / "slots").exists())

    def test_a_loaded_machine_stops_a_heavy_command_with_the_reason(self):
        self.settle(**{"gates.resource.wait_seconds": 0})
        reason = self.denied(self.hook("pre-resource", "xcodebuild build",
                                       load={**FINE, "free_ram_pct": 4, "load_per_core": 4.0}))
        self.assertIn("free memory is 4%", reason)
        self.assertIn("load is 4.00", reason)
        self.assertEqual(self.count("xcodebuild"), 0)

    def test_a_broken_checker_counts_as_over_the_cap(self):
        self.settle(**{"gates.resource.wait_seconds": 0})
        reason = self.denied(self.hook("pre-resource", "docker build .", load={"raise": "boom"}))
        self.assertIn("boom", reason)

    def test_a_failure_in_the_slot_counting_fails_closed(self):
        blocker = Path(self.tmp.name) / "blocker"
        blocker.write_text("not a folder")
        reason = self.denied(self.hook("pre-resource", "xcodebuild build",
                                       extra_env={"ORCHESTRA_MACHINE_DIR": str(blocker)}))
        self.assertIn("could not count", reason)
        self.assertIn("hook-errors.log", reason)
        self.assertTrue((self.data / "hook-errors.log").exists())

    def test_stop_and_subagent_stop_release_every_lease_of_the_session(self):
        for n, command in enumerate(("xcodebuild a", "pytest", "make")):
            self.hook("pre-resource", command, call=f"c{n}")
        other = resource.acquire(self.machine, "docker", "s2", 2)
        self.hook("stop", payload={"session_id": "s1", "cwd": str(self.project)})
        for cls in ("xcodebuild", "tests", "compile"):
            self.assertEqual(self.count(cls), 0)
        self.assertEqual(self.count("docker"), 1)
        self.hook("pre-resource", "pytest", call="c9")
        self.hook("subagent-stop", payload={"session_id": "s1", "cwd": str(self.project), "agent_type": "x"})
        self.assertEqual(self.count("tests"), 0)
        self.assertTrue(resource.release(self.machine, other))

    def test_a_session_without_a_call_id_is_released_by_session(self):
        payload = {"session_id": "s1", "cwd": str(self.project), "tool_name": "Bash",
                   "tool_input": {"command": "make"}}
        self.hook("pre-resource", payload=payload)
        self.assertEqual(self.count("compile"), 1)
        self.assertTrue((self.machine / "leases-by-call" / "session-s1").exists())
        self.hook("post-bash-failure", payload={**payload, "error": "x"})
        self.assertEqual(self.count("compile"), 0)


if __name__ == "__main__":
    unittest.main()
