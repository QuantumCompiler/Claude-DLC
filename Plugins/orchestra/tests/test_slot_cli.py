"""`orchestra.py slot`: the resource gate for a job outside the hook."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from orchestra_core import resource  # noqa: E402

FINE = {"free_ram_pct": 90, "load_per_core": 0.1, "free_disk_gb": 500}


class SlotCliTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.machine = self.root / "machine"
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("ORCHESTRA", "CLAUDE_PLUGIN", "CLAUDE_PROJECT"))}
        self.env.update(HOME=str(self.root), ORCHESTRA_MACHINE_DIR=str(self.machine),
                        ORCHESTRA_FAKE_LOAD=json.dumps(FINE))
        self.set("gates.resource.cap.simulator=1")

    def run_cli(self, *args, **env):
        return subprocess.run([sys.executable, str(SCRIPTS / "orchestra.py"), "--data", str(self.root / "data"),
                               "--project", str(self.root), *args], capture_output=True, text=True,
                              env=self.env | env, timeout=60)

    def set(self, value):
        """Written straight to the user's file: a program a test starts must never be asked to confirm."""
        key, text = value.split("=", 1)
        path = self.root / "data" / "settings.json"
        path.parent.mkdir(exist_ok=True)
        values = json.loads(path.read_text()) if path.exists() else {}
        path.write_text(json.dumps({**values, key: int(text) if text.isdigit() else text}))

    def acquire(self, **env):
        done = self.run_cli("slot", "acquire", "--class", "simulator", "--owner", "qa", "--pid", str(os.getpid()),
                            "--wait", "0", **env)
        return done.returncode, json.loads(done.stdout)

    def test_a_slot_is_held_and_given_back(self):
        code, out = self.acquire()
        self.assertEqual((code, out["off"]), (0, False), out)
        lease = json.loads((self.machine / "slots" / "simulator" / f"{out['lease']}.json").read_text())
        self.assertEqual((lease["owner"], lease["pid"]), ("cli:qa", os.getpid()))
        self.assertIsNone(self.acquire()[1]["lease"])  # at the cap
        done = self.run_cli("slot", "release", "--id", out["lease"])
        self.assertEqual((done.returncode, json.loads(done.stdout)), (0, {"released": True}))
        self.assertIsNotNone(self.acquire()[1]["lease"])

    def test_another_jobs_lease_is_not_released(self):
        lease = resource.acquire(self.machine, "simulator", "a-session", 1, 600, os.getpid())
        done = self.run_cli("slot", "release", "--id", lease)
        self.assertEqual((done.returncode, json.loads(done.stdout)["released"]), (1, False))
        self.assertEqual(resource.active_count(self.machine, "simulator"), 1)

    def test_a_bad_id_is_a_json_error(self):
        done = self.run_cli("slot", "release", "--id", "../../x")
        self.assertEqual(done.returncode, 1)
        self.assertIn("error", json.loads(done.stdout))

    def test_load_refuses(self):
        code, out = self.acquire(ORCHESTRA_FAKE_LOAD=json.dumps(FINE | {"load_per_core": 9}))
        self.assertEqual((code, out["lease"], out["off"]), (0, None, False))
        self.assertIn("load", out["reason"])

    def test_off(self):
        self.assertEqual(self.acquire(ORCHESTRA_GATES="off")[1]["off"], True)

    def test_warn_takes_a_slot_and_never_refuses(self):
        self.set("gates.resource.mode=warn")
        self.assertIsNotNone(self.acquire()[1]["lease"])
        self.assertIsNotNone(self.acquire()[1]["lease"])


if __name__ == "__main__":
    unittest.main()
