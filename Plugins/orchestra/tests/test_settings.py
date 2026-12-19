import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import settings as cfg  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.project = Path(self.tmp.name) / "project"
        self.data.mkdir()
        (self.project / ".claude").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_default_has_a_comment(self):
        spec = json.loads(cfg.DEFAULTS_FILE.read_text())["settings"]
        for key, entry in spec.items():
            self.assertIn("default", entry, key)
            self.assertTrue(entry.get("comment"), key)

    def test_defaults_are_on(self):
        loaded = cfg.load(self.data, self.project, environ={})
        self.assertTrue(loaded["values"]["enabled"])
        self.assertEqual(loaded["sources"]["enabled"], "default")

    def test_project_overrides_user(self):
        (self.data / "settings.json").write_text('{"digest.min_file_lines": 600}')
        (self.project / ".claude" / "orchestra.json").write_text('{"digest.min_file_lines": 800}')
        loaded = cfg.load(self.data, self.project, environ={})
        self.assertEqual(loaded["values"]["digest.min_file_lines"], 800)

    def test_environment_switch_wins(self):
        (self.data / "settings.json").write_text('{"enabled": true}')
        loaded = cfg.load(self.data, self.project, environ={"ORCHESTRA": "off"})
        self.assertFalse(loaded["values"]["enabled"])

    def test_unknown_switch_value_is_an_error(self):
        with self.assertRaises(cfg.SettingsError):
            cfg.load(self.data, self.project, environ={"ORCHESTRA": "maybe"})

    def test_unknown_setting_is_an_error(self):
        (self.data / "settings.json").write_text('{"no.such": 1}')
        with self.assertRaises(cfg.SettingsError):
            cfg.load(self.data, self.project, environ={})

    def test_display_unit_defaults_to_api_and_takes_only_its_two_words(self):
        self.assertEqual(cfg.load(self.data, self.project, environ={})["values"]["display.unit"], "api")
        (self.data / "settings.json").write_text('{"display.unit": "usage"}')
        self.assertEqual(cfg.load(self.data, self.project, environ={})["values"]["display.unit"], "usage")
        row = next(r for r in cfg.describe(self.data, self.project, environ={})["settings"] if r["key"] == "display.unit")
        self.assertEqual(row["choices"], ["api", "usage"])
        self.assertEqual(cfg.parse_value("display.unit", " usage "), "usage")
        for bad in ("dollars", ""):
            with self.assertRaises(cfg.SettingsError):
                cfg.parse_value("display.unit", bad)
        (self.data / "settings.json").write_text('{"display.unit": "dollars"}')
        with self.assertRaises(cfg.SettingsError):
            cfg.load(self.data, self.project, environ={})
        with self.assertRaises(cfg.SettingsError):
            cfg.save(self.data, self.project, "user", {"display.unit": "tokens"}, [])

    def test_display_period_defaults_to_day_and_takes_only_its_five_words(self):
        self.assertEqual(cfg.load(self.data, self.project, environ={})["values"]["display.period"], "day")
        for word in ("year", "month", "day", "hour", "run"):
            (self.data / "settings.json").write_text('{"display.period": "%s"}' % word)
            self.assertEqual(cfg.load(self.data, self.project, environ={})["values"]["display.period"], word)
        row = next(r for r in cfg.describe(self.data, self.project, environ={})["settings"] if r["key"] == "display.period")
        self.assertEqual(row["choices"], ["year", "month", "day", "hour", "run"])
        self.assertEqual(cfg.parse_value("display.period", " hour "), "hour")
        for bad in ("week", "days", ""):
            with self.assertRaises(cfg.SettingsError):
                cfg.parse_value("display.period", bad)
        (self.data / "settings.json").write_text('{"display.period": "week"}')
        with self.assertRaises(cfg.SettingsError):
            cfg.load(self.data, self.project, environ={})
        with self.assertRaises(cfg.SettingsError):
            cfg.save(self.data, self.project, "user", {"display.period": "week"}, [])

    def test_damaged_file_is_an_error(self):
        (self.data / "settings.json").write_text("{not json")
        with self.assertRaises(cfg.SettingsError):
            cfg.load(self.data, self.project, environ={})


if __name__ == "__main__":
    unittest.main()
