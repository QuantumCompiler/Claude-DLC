import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import settings as cfg  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import orchestra  # noqa: E402


class SettingsEditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.project = Path(self.tmp.name) / "project"
        self.data.mkdir()
        self.project.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def user_file(self):
        return json.loads((self.data / "settings.json").read_text())

    def project_file(self):
        return json.loads((self.project / ".claude" / "orchestra.json").read_text())

    def test_parse_by_kind(self):
        self.assertIs(cfg.parse_value("enabled", "off"), False)
        self.assertIs(cfg.parse_value("digest.enabled", "On"), True)
        self.assertEqual(cfg.parse_value("gate.read_min_bytes", " 80000 "), 80000)
        self.assertEqual(cfg.parse_value("filter.noisy_commands", "make, npm test ,,pytest"), ["make", "npm test", "pytest"])
        self.assertEqual(cfg.parse_value("read_directly", ""), [])
        self.assertEqual(cfg.parse_value("roles.draft", "  Composer "), "Composer")

    def test_parse_refuses_bad_values(self):
        for key, text in [("enabled", "maybe"), ("gate.read_min_bytes", "lots"), ("gate.read_min_bytes", "-1"),
                          ("roles.draft", "   "), ("digest.reader_model", ""), ("no.such", "1")]:
            with self.assertRaises(cfg.SettingsError, msg=(key, text)):
                cfg.parse_value(key, text)

    def test_loader_refuses_wrong_types(self):
        for bad in ['{"gate.read_min_bytes": "50000"}', '{"enabled": 1}', '{"digest.min_file_lines": true}',
                    '{"filter.noisy_commands": "make"}', '{"roles.main": 3}']:
            (self.data / "settings.json").write_text(bad)
            with self.assertRaises(cfg.SettingsError, msg=bad):
                cfg.load(self.data, self.project, environ={})

    def test_describe(self):
        (self.data / "settings.json").write_text('{"roles.draft": "Composer"}')
        d = cfg.describe(self.data, self.project, environ={"ORCHESTRA": "off"})
        rows = {r["key"]: r for r in d["settings"]}
        self.assertEqual(rows["roles.draft"]["value"], "Composer")
        self.assertEqual(rows["roles.draft"]["user"], "Composer")
        self.assertIsNone(rows["roles.draft"]["project"])
        self.assertTrue(rows["roles.draft"]["source"].startswith("user"))
        self.assertEqual(rows["gate.read_min_bytes"]["kind"], "int")
        self.assertEqual(rows["filter.noisy_commands"]["kind"], "list")
        self.assertTrue(rows["playbook.draft_model"]["readonly"])
        self.assertFalse(rows["digest.reader_model"]["readonly"])
        self.assertIs(rows["enabled"]["value"], False)
        self.assertEqual(d["environment"], "ORCHESTRA=off")
        self.assertEqual(d["scopes"]["project"], str(self.project / ".claude" / "orchestra.json"))

    def test_save_user_and_project_then_reset(self):
        cfg.save(self.data, self.project, "user", {"gate.read_min_bytes": "80000", "roles.main": "Maestro"}, [])
        self.assertEqual(self.user_file(), {"gate.read_min_bytes": 80000, "roles.main": "Maestro"})
        cfg.save(self.data, self.project, "project", {"gate.read_min_bytes": "90000"}, [])
        self.assertEqual(self.project_file(), {"gate.read_min_bytes": 90000})
        self.assertEqual(cfg.load(self.data, self.project, environ={})["values"]["gate.read_min_bytes"], 90000)
        cfg.save(self.data, self.project, "user", {}, ["gate.read_min_bytes"])
        self.assertEqual(self.user_file(), {"roles.main": "Maestro"})

    def test_save_is_all_or_nothing(self):
        (self.data / "settings.json").write_text('{"roles.main": "Maestro"}')
        with self.assertRaises(cfg.SettingsError):
            cfg.save(self.data, self.project, "user", {"gate.read_min_bytes": "80000", "enabled": "perhaps"}, [])
        self.assertEqual(self.user_file(), {"roles.main": "Maestro"})

    def test_save_refuses_readonly_and_unknown(self):
        for key in ("playbook.draft_model", "no.such"):
            with self.assertRaises(cfg.SettingsError, msg=key):
                cfg.save(self.data, self.project, "user", {key: "x"}, [])

    def test_cli_prints_json_and_reports_errors_as_json(self):
        import contextlib
        import io
        base = ["--data", str(self.data), "--project", str(self.project), "settings"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = orchestra.main(base + ["--scope", "project", "--set", "roles.review=Critic", "--set", "x.y=1"])
        self.assertEqual(code, 0)
        self.assertIn("x.y", json.loads(out.getvalue())["error"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            orchestra.main(base + ["--scope", "project", "--set", "roles.review=Critic, the second"])
        rows = {r["key"]: r for r in json.loads(out.getvalue())["settings"]}
        self.assertEqual(rows["roles.review"]["project"], "Critic, the second")


if __name__ == "__main__":
    unittest.main()
