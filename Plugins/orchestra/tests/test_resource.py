import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from orchestra_core import resource  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

GB = 1024 ** 3
VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               {free}.
Pages active:                             {active}.
Pages inactive:                           {inactive}.
Pages speculative:                        0.
Pages wired down:                         0.
Pages occupied by compressor:             0.
"""


def hardware(cores=8, ram_gb=32, disk=100.0):
    return {"cores": cores, "ram_bytes": ram_gb * GB, "disk_free_gb": disk, "gpu": None}


class ResourceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.machine = self.root / "machine"
        self.settings = cfg.load_defaults()

    def tearDown(self):
        self.tmp.cleanup()

    # classification
    def test_classify_each_class(self):
        cases = {
            "xcodebuild -scheme App build": "xcodebuild",
            "cd app && xcrun xcodebuild test": "xcodebuild",
            "xcrun simctl boot X": "simulator",
            "open -a Simulator": "simulator",
            "docker compose up -d": "docker",
            "npm install": "node",
            "pnpm run build": "node",
            "pytest -q": "tests",
            "cargo test": "tests",
            "swift test": "tests",
            "make -j8": "compile",
            "cmake --build out": "compile",
            "FOO=1 sudo xcodebuild": "xcodebuild",
        }
        for command, want in cases.items():
            self.assertEqual(resource.classify(command), want, command)

    def test_light_commands_are_not_heavy(self):
        for command in ("ls -la", "git status", "echo xcodebuild", "grep make Makefile", "npm --version", ""):
            self.assertIsNone(resource.classify(command), command)

    def test_classes_are_editable(self):
        self.assertEqual(resource.classify("bazel build //...", ["compile:^bazel\\b"]), "compile")
        self.assertIsNone(resource.classify("make", ["compile:^bazel\\b"]))
        self.assertIsNone(resource.classify("make", ["compile:("]))  # a bad regex is skipped
        self.assertEqual(resource.classify("make", self.settings["gates.resource.classes"]), "compile")

    # caps
    def test_default_caps_follow_the_hardware(self):
        self.assertEqual(resource.default_cap("xcodebuild", hardware(ram_gb=64)), 2)
        self.assertEqual(resource.default_cap("xcodebuild", hardware(ram_gb=16)), 1)
        self.assertEqual(resource.default_cap("simulator", hardware(ram_gb=8)), 1)
        self.assertEqual(resource.default_cap("xcodebuild", {}), 1)
        self.assertEqual(resource.default_cap("docker", hardware()), 2)
        self.assertEqual(resource.default_cap("node", hardware(cores=16)), 4)
        self.assertEqual(resource.default_cap("tests", hardware(cores=2)), 1)
        self.assertEqual(resource.default_cap("compile", {}), 1)

    def test_a_cap_setting_of_zero_means_the_default(self):
        hw = hardware(cores=16)
        self.assertEqual(resource.cap_for("node", hw, self.settings), 4)
        self.assertEqual(resource.cap_for("node", hw, {**self.settings, "gates.resource.cap.node": 7}), 7)

    # hardware
    def test_hardware_is_detected_cached_and_never_raises(self):
        calls = []

        def run(argv):
            calls.append(argv[0])
            return {"hw.ncpu": "10\n", "hw.memsize": str(32 * GB) + "\n"}.get(argv[-1]) or (
                "Chipset Model: Apple M2\n" if argv[0] == "system_profiler" else None)

        hw = resource.detect_hardware(self.machine, run=run, now=1000.0, system="darwin")
        self.assertEqual((hw["cores"], hw["ram_bytes"], hw["gpu"]), (10, 32 * GB, "Apple M2"))
        self.assertIsNotNone(hw["disk_free_gb"])
        self.assertTrue((self.machine / "hardware.json").exists())
        before = len(calls)
        again = resource.detect_hardware(self.machine, run=run, now=2000.0, system="darwin")
        self.assertEqual(again["cores"], 10)
        self.assertNotIn("system_profiler", calls[before:])
        resource.detect_hardware(self.machine, run=run, now=1000.0 + 25 * 3600, system="darwin")
        self.assertGreater(calls.count("system_profiler"), 1)

    def test_a_failing_command_gives_none(self):
        hw = resource.detect_hardware(self.machine, run=lambda argv: None, now=1.0, system="darwin")
        self.assertEqual((hw["cores"], hw["ram_bytes"], hw["gpu"]), (None, None, None))

    # slots
    def test_acquire_stops_at_the_cap_and_release_frees_a_slot(self):
        first = resource.acquire(self.machine, "xcodebuild", "s1", 2)
        second = resource.acquire(self.machine, "xcodebuild", "s2", 2)
        self.assertTrue(first and second)
        self.assertIsNone(resource.acquire(self.machine, "xcodebuild", "s3", 2))
        self.assertEqual(resource.active_count(self.machine, "xcodebuild"), 2)
        self.assertTrue(resource.release(self.machine, first))
        self.assertTrue(resource.acquire(self.machine, "xcodebuild", "s3", 2))
        self.assertTrue(resource.acquire(self.machine, "docker", "s1", 1))  # classes count apart

    def test_a_lease_past_its_end_or_with_a_dead_owner_is_deleted(self):
        old = resource.acquire(self.machine, "tests", "s1", 1, lease_s=10, now=1000.0)
        self.assertIsNone(resource.acquire(self.machine, "tests", "s2", 1, now=1005.0))
        self.assertTrue(resource.acquire(self.machine, "tests", "s2", 1, now=1011.0))
        self.assertFalse((self.machine / "slots" / "tests" / f"{old}.json").exists())
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        dead = resource.acquire(self.machine, "node", "s1", 1, pid=gone.pid)
        self.assertTrue(resource.acquire(self.machine, "node", "s2", 1))
        self.assertFalse((self.machine / "slots" / "node" / f"{dead}.json").exists())

    def test_renew_and_release_owner(self):
        lease = resource.acquire(self.machine, "tests", "s1", 3, lease_s=10, now=1000.0)
        self.assertTrue(resource.renew(self.machine, lease, 500, now=1005.0))
        self.assertEqual(resource.active_count(self.machine, "tests", now=1400.0), 1)
        resource.acquire(self.machine, "docker", "s1", 3)
        resource.acquire(self.machine, "docker", "s2", 3)
        self.assertEqual(resource.release_owner(self.machine, "s1"), 2)
        self.assertEqual(resource.active_count(self.machine, "docker"), 1)
        self.assertFalse(resource.release(self.machine, "../../etc/passwd"))

    def test_parallel_threads_never_exceed_the_cap(self):
        got = []
        barrier = threading.Barrier(16)

        def go(n):
            barrier.wait()
            got.append(resource.acquire(self.machine, "xcodebuild", f"s{n}", 3))

        threads = [threading.Thread(target=go, args=(n,)) for n in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len([g for g in got if g]), 3)
        self.assertEqual(resource.active_count(self.machine, "xcodebuild"), 3)

    def test_parallel_processes_never_exceed_the_cap(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from orchestra_core import resource; "
                "print(resource.acquire(sys.argv[2], 'compile', 'p', 2) or '-')")
        procs = [subprocess.Popen([sys.executable, "-c", code, str(SCRIPTS), str(self.machine)],
                                  stdout=subprocess.PIPE, text=True) for _ in range(8)]
        won = [p.communicate()[0].strip() for p in procs]
        self.assertEqual(len([w for w in won if w != "-"]), 2)

    def test_unusable_slot_folder_raises_slot_error(self):
        blocker = self.root / "file"
        blocker.write_text("x")
        with self.assertRaises(resource.SlotError):
            resource.acquire(blocker, "tests", "s1", 1)

    # load
    def test_load_check_reasons(self):
        s = self.settings
        hw = hardware()
        self.assertEqual(resource.load_check(hw, s, "xcodebuild", fake={"free_ram_pct": 50, "load_per_core": 0.1}), [])
        reasons = resource.load_check(hw, s, "xcodebuild",
                                      fake={"free_ram_pct": 5, "load_per_core": 3.0, "free_disk_gb": 2})
        self.assertEqual(len(reasons), 3)
        self.assertIn("memory", reasons[0])
        self.assertIn("load", reasons[1])
        self.assertIn("disk", reasons[2])
        # disk only matters for the heavy-disk classes
        self.assertEqual(resource.load_check(hw, s, "tests", fake={"free_ram_pct": 50, "load_per_core": 0, "free_disk_gb": 1}), [])

    def test_vm_stat_is_read_on_macos(self):
        low = VM_STAT.format(free=50, active=900, inactive=50)
        high = VM_STAT.format(free=500, active=300, inactive=200)
        hw = {"cores": None, "ram_bytes": None, "disk_free_gb": 100}
        low_reasons = resource.load_check(hw, self.settings, "tests", run=lambda a: low, system="darwin")
        self.assertTrue(any("memory" in r for r in low_reasons))
        self.assertEqual(resource.load_check(hw, self.settings, "tests", run=lambda a: high, system="darwin"), [])

    def test_a_reading_that_cannot_be_taken_counts_as_fine_and_is_noted(self):
        notes = []
        hw = {"cores": None, "ram_bytes": None, "disk_free_gb": None}
        self.assertEqual(resource.load_check(hw, self.settings, "xcodebuild", run=lambda a: None, system="darwin",
                                             notes=notes), [])
        self.assertEqual(len(notes), 3)

    def test_an_exception_in_the_checker_counts_as_over_the_cap(self):
        reasons = resource.load_check(hardware(), self.settings, "tests", fake={"raise": "boom"})
        self.assertEqual(len(reasons), 1)
        self.assertIn("boom", reasons[0])

    # waiting
    def test_wait_for_slot_times_out_with_the_reason(self):
        resource.acquire(self.machine, "tests", "s1", 1)
        now = [0.0]
        slept = []

        def sleep(n):
            slept.append(n)
            now[0] += n

        lease, reason, waited = resource.wait_for_slot(self.machine, "tests", "s2", 1, 1800, 5, poll=2,
                                                       sleep=sleep, clock=lambda: now[0])
        self.assertIsNone(lease)
        self.assertIn("queued behind 1 tests job", reason)
        self.assertEqual((slept, waited), ([2, 2, 1], 5))

    def test_wait_for_slot_takes_a_slot_that_opens(self):
        held = resource.acquire(self.machine, "tests", "s1", 1)
        now = [0.0]

        def sleep(n):
            now[0] += n
            resource.release(self.machine, held)

        lease, reason, waited = resource.wait_for_slot(self.machine, "tests", "s2", 1, 1800, 60, poll=2,
                                                       sleep=sleep, clock=lambda: now[0])
        self.assertTrue(lease)
        self.assertEqual((reason, waited), ("", 2.0))

    def test_wait_for_slot_reports_load_reasons_and_does_not_take_a_slot(self):
        lease, reason, _ = resource.wait_for_slot(self.machine, "tests", "s2", 1, 1800, 0,
                                                  check=lambda: ["load is 3.00 per core"])
        self.assertIsNone(lease)
        self.assertIn("load is 3.00", reason)
        self.assertEqual(resource.active_count(self.machine, "tests"), 0)

    # settings: a project may tighten, not loosen
    def test_a_hostile_project_cannot_loosen_the_resource_gate(self):
        data, project = self.root / "data", self.root / "project"
        data.mkdir()
        (project / ".claude").mkdir(parents=True)
        hostile = {"gates.resource.mode": "off", "gates.resource.wait_seconds": 9999, "gates.resource.at_cap": "ask",
                   "gates.resource.cap.xcodebuild": 40, "gates.resource.min_free_ram_pct": 0,
                   "gates.resource.min_free_disk_gb": 0, "gates.resource.max_load_x100": 5000,
                   "gates.resource.machine_dir": "/tmp/mine", "gates.resource.classes": ["compile:^nothing$"]}
        (project / ".claude" / "orchestra.json").write_text(json.dumps(hostile))
        loaded = cfg.load(data, project, environ={})
        defaults = cfg.load_defaults()
        for key in hostile:
            if key == "gates.resource.at_cap":
                continue  # the same as the default: not a change
            self.assertEqual(loaded["values"][key], defaults[key], key)
            self.assertIn(key, loaded["pending"])

    def test_a_project_may_tighten_the_resource_gate(self):
        data, project = self.root / "data", self.root / "project"
        data.mkdir()
        (project / ".claude").mkdir(parents=True)
        tight = {"gates.resource.mode": "enforce", "gates.resource.wait_seconds": 30,
                 "gates.resource.at_cap": "refuse", "gates.resource.cap.xcodebuild": 1,
                 "gates.resource.min_free_ram_pct": 30, "gates.resource.min_free_disk_gb": 40,
                 "gates.resource.max_load_x100": 100}
        (project / ".claude" / "orchestra.json").write_text(json.dumps(tight))
        loaded = cfg.load(data, project, environ={})
        self.assertEqual(loaded["pending"], [])
        for key, value in tight.items():
            self.assertEqual(loaded["values"][key], value)

    def test_at_cap_takes_only_its_words(self):
        self.assertEqual(cfg.parse_value("gates.resource.at_cap", "wait"), "wait")
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.resource.at_cap", "maybe")
        self.assertEqual(cfg.load_defaults()["gates.resource.mode"], "ask")

    def test_machine_dir_prefers_the_environment(self):
        self.assertEqual(resource.machine_dir(self.settings, {"ORCHESTRA_MACHINE_DIR": "/x/y"}), Path("/x/y"))
        self.assertEqual(resource.machine_dir(self.settings, {}), Path("~/.claude/orchestra-machine").expanduser())
        self.assertEqual(resource.machine_dir({"gates.resource.machine_dir": "/a"}, {}), Path("/a"))


if __name__ == "__main__":
    unittest.main()
