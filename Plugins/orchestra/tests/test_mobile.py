"""`orchestra.py mobile`: what the button on the iPhone shows."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestra  # noqa: E402
from orchestra_core import mobile  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class MobileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        patch = mock.patch.dict("os.environ", {"ORCHESTRA_TAILSCALE": "off"})
        patch.start()
        self.addCleanup(patch.stop)

    def run_command(self) -> tuple[int, str, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "mobile"])
        return code, out.getvalue(), json.loads(out.getvalue())

    def run_state(self, name: str, title: str, started: str, done: bool, passed: bool = True) -> None:
        base = self.data / "playbook"
        base.mkdir(exist_ok=True)
        state = {"run_id": name, "kind": "build", "rules": {"title": title}, "started": started, "done": done}
        if done:
            state["checks"] = [{"ok": passed, "exit": 0 if passed else 1, "summary": "yes" if passed else "no"}]
        (base / f"{name}.json").write_text(json.dumps(state))

    def turn_on(self, port: int = 8377) -> None:
        cfg.save(self.data, None, "user", {"app.phone_access": "on", "app.phone_port": str(port)}, [])

    def test_phone_access_off_gives_no_address(self):
        code, _, out = self.run_command()
        self.assertEqual(code, 0)
        self.assertEqual(out["phone"]["on"], False)
        self.assertEqual(out["phone"]["addresses"], [])
        self.assertEqual(out["runs"], {"running": 0, "last": []})
        self.assertEqual(out["cost"], {"usd": 0.0})
        self.assertIsNone(out["error"])

    def test_phone_access_on_gives_the_addresses_and_never_the_code(self):
        self.turn_on(8377)
        with mock.patch.object(mobile.phone, "names", return_value=["my-mac.local", "192.168.1.5"]):
            code, text, out = self.run_command()
        self.assertEqual(code, 0)
        self.assertEqual(out["phone"], {"on": True, "port": 8377,
                                        "addresses": ["http://my-mac.local:8377", "http://192.168.1.5:8377"]})
        self.assertNotIn("code", text)
        self.assertNotIn("token", text)
        self.assertFalse((self.data / "phone.json").exists())  # the code was not even made

    def test_runs_and_costs(self):
        self.run_state("a", "First", "2026-12-10T10:00:00Z", True)
        self.run_state("b", "Second", "2026-12-11T10:00:00Z", True, passed=False)
        self.run_state("c", "Third", "2026-12-12T10:00:00Z", True)
        self.run_state("d", "Fourth", "2026-12-13T10:00:00Z", False)
        sessions = [{"session": "s1", "total_usd": "1.25"}, {"session": "s2", "total_usd": "0.50"},
                    {"session": "s3", "error": "no transcript"}]
        with mock.patch.object(mobile.views, "costs", return_value={"sessions": sessions}):
            code, _, out = self.run_command()
        self.assertEqual(code, 0)
        self.assertEqual(out["runs"]["running"], 1)
        self.assertEqual([(r["title"], r["result"]) for r in out["runs"]["last"]],
                         [("Fourth", "unfinished"), ("Third", "pass"), ("Second", "fail")])
        self.assertEqual(out["runs"]["last"][0]["started"], "2026-12-13T10:00:00Z")
        self.assertEqual(out["cost"], {"usd": 1.75})
        self.assertIsNone(out["error"])

    def test_a_broken_settings_file_is_skipped_and_exit_zero(self):
        (self.data / "settings.json").write_text("{not json")
        code, text, out = self.run_command()
        self.assertEqual(code, 0)
        self.assertNotIn("token", text)
        self.assertNotIn('"code"', text)
        self.assertEqual(out["phone"]["on"], False)
        self.assertEqual(out["runs"], {"running": 0, "last": []})

    def test_a_missing_data_folder_is_an_error_field_and_exit_zero(self):
        out = io.StringIO()
        with mock.patch.dict("os.environ", {}, clear=True), contextlib.redirect_stdout(out):
            code = orchestra.main(["mobile"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue())["error"])


if __name__ == "__main__":
    unittest.main()
