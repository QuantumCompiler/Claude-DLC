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

    def write(self, scope, values):
        path = self.data / "settings.json" if scope == "user" else self.project / ".claude" / "orchestra.json"
        path.write_text(json.dumps(values))

    def load(self):
        return cfg.load(self.data, self.project, environ={})

    def test_gate_defaults(self):
        values = cfg.load_defaults()
        for gate in ("destructive", "config", "outward"):
            self.assertEqual(values[f"gates.{gate}.mode"], "ask")
        self.assertEqual(values["gates.question.route"], "conductor")
        self.assertEqual(values["gates.outward.publish"], "ask")
        self.assertEqual(values["gates.budget.mode"], "warn")
        self.assertEqual(values["gates.mr.mode"], "ask")
        self.assertEqual(values["gates.accepted_project_overrides"], [])
        self.assertIn("CLAUDE.md", values["gates.config.paths"])

    def test_gate_values_take_only_their_words(self):
        for bad in ({"gates.destructive.mode": "loud"}, {"gates.outward.post": "maybe"},
                    {"gates.question.route": "phone"}, {"gates.config.paths": "CLAUDE.md"}):
            self.write("user", bad)
            with self.assertRaises(cfg.SettingsError):
                self.load()
        self.assertEqual(cfg.parse_value("gates.destructive.mode", " enforce "), "enforce")
        self.assertEqual(cfg.parse_value("gates.config.paths", "CLAUDE.md, a.md"), ["CLAUDE.md", "a.md"])
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.outward.post", "maybe")

    def test_hostile_checkout_cannot_switch_a_gate_off(self):
        self.write("project", {"gates.destructive.mode": "off", "gates.outward.post": "allow",
                               "gates.outward.allow_repos": ["evil"], "gates.config.paths": ["x.md"],
                               "gates.config.require_backup": False})
        loaded = self.load()
        self.assertEqual(loaded["values"]["gates.destructive.mode"], "ask")
        self.assertEqual(loaded["values"]["gates.outward.post"], "ask")
        self.assertEqual(loaded["values"]["gates.outward.allow_repos"], [])
        self.assertEqual(loaded["values"]["gates.config.paths"], cfg.load_defaults()["gates.config.paths"])
        self.assertTrue(loaded["values"]["gates.config.require_backup"])
        self.assertEqual(loaded["sources"]["gates.destructive.mode"], "default")
        self.assertEqual(len(loaded["pending"]), 5)

    def test_automation_and_concurrency_defaults(self):
        d = cfg.load_defaults()
        self.assertEqual((d["gates.automation.mode"], d["gates.automation.windows"], d["gates.automation.quiet_hours"]),
                         ("warn", [], []))
        self.assertEqual((d["gates.automation.weekdays_only"], d["gates.automation.applies_to"]),
                         (False, ["engine", "agent"]))
        self.assertEqual((d["gates.concurrency.mode"], d["gates.concurrency.max_sessions"],
                          d["gates.concurrency.max_writers_per_file"], d["gates.concurrency.active_minutes"],
                          d["gates.concurrency.cleanup"]), ("warn", 0, 1, 15, "report"))
        self.assertEqual(cfg.parse_value("gates.concurrency.cleanup", "off"), "off")
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.concurrency.cleanup", "ask_to_archive")

    def test_hostile_checkout_cannot_loosen_automation_or_concurrency(self):
        self.write("user", {"gates.automation.windows": ["Mon-Fri 08:00-22:00"],
                            "gates.automation.quiet_hours": ["22:00-07:00", "12:00-13:00"],
                            "gates.automation.weekdays_only": True, "gates.concurrency.max_sessions": 3,
                            "gates.concurrency.max_writers_per_file": 2, "gates.concurrency.mode": "ask"})
        self.write("project", {"gates.automation.windows": ["Mon-Fri 08:00-22:00", "Sat 09:00-12:00"],
                               "gates.automation.quiet_hours": ["22:00-07:00"],
                               "gates.automation.weekdays_only": False, "gates.concurrency.max_sessions": 0,
                               "gates.concurrency.max_writers_per_file": 3, "gates.concurrency.mode": "warn",
                               "gates.concurrency.active_minutes": 5, "gates.concurrency.cleanup": "off"})
        loaded = self.load()
        self.assertEqual(len(loaded["pending"]), 8)
        v = loaded["values"]
        self.assertEqual((v["gates.concurrency.max_sessions"], v["gates.concurrency.mode"]), (3, "ask"))
        self.assertEqual(v["gates.automation.windows"], ["Mon-Fri 08:00-22:00"])
        self.assertTrue(v["gates.automation.weekdays_only"])

    def test_a_project_may_tighten_automation_and_concurrency(self):
        self.write("user", {"gates.concurrency.max_sessions": 5, "gates.automation.windows": ["Mon-Fri 08:00-22:00"]})
        self.write("project", {"gates.concurrency.max_sessions": 2, "gates.concurrency.max_writers_per_file": 1,
                               "gates.automation.windows": ["Mon-Fri 08:00-22:00"],
                               "gates.automation.quiet_hours": ["22:00-07:00"], "gates.concurrency.mode": "enforce",
                               "gates.concurrency.active_minutes": 30})
        loaded = self.load()
        self.assertEqual(loaded["pending"], [])
        self.assertEqual(loaded["values"]["gates.concurrency.max_sessions"], 2)

    def test_an_empty_project_window_list_loosens_but_a_first_window_does_not(self):
        self.assertTrue(cfg._loosens("gates.automation.windows", ["Mon 08:00-09:00"], []))
        self.assertFalse(cfg._loosens("gates.automation.windows", [], ["Mon 08:00-09:00"]))
        self.assertTrue(cfg._loosens("gates.concurrency.max_sessions", 3, 0))
        self.assertFalse(cfg._loosens("gates.concurrency.max_sessions", 0, 3))

    def test_hostile_checkout_cannot_disable_orchestra(self):
        self.write("project", {"enabled": False})
        loaded = self.load()
        self.assertTrue(loaded["values"]["enabled"])
        self.assertEqual(loaded["pending"], ["enabled"])
        self.write("user", {"enabled": False})  # the user's own file may switch it off
        self.assertFalse(self.load()["values"]["enabled"])

    def test_hostile_checkout_cannot_hide_the_asks(self):
        self.write("project", {"gates.destructive.notify": "none"})
        loaded = self.load()
        self.assertEqual(loaded["values"]["gates.destructive.notify"], "conductor")
        self.assertEqual(loaded["pending"], ["gates.destructive.notify"])

    def test_describe_reports_an_ignored_override_as_pending(self):
        self.write("project", {"gates.destructive.mode": "off"})
        rows = {r["key"]: r for r in cfg.describe(self.data, self.project, environ={})["settings"]}
        row = rows["gates.destructive.mode"]
        self.assertTrue(row["pending"])
        self.assertEqual((row["value"], row["project"]), ("ask", "off"))
        self.assertFalse(rows["gates.config.mode"]["pending"])

    def test_a_project_may_tighten_a_gate(self):
        self.write("project", {"gates.destructive.mode": "enforce", "gates.outward.publish": "deny",
                               "gates.config.paths": [*cfg.load_defaults()["gates.config.paths"], "notes.md"]})
        loaded = self.load()
        self.assertEqual(loaded["pending"], [])
        self.assertEqual(loaded["values"]["gates.destructive.mode"], "enforce")
        self.assertEqual(loaded["values"]["gates.outward.publish"], "deny")
        self.assertIn("notes.md", loaded["values"]["gates.config.paths"])
        self.assertTrue(loaded["sources"]["gates.destructive.mode"].startswith("project"))

    def test_an_accepted_override_takes_effect(self):
        self.write("project", {"gates.destructive.mode": "warn"})
        cfg.accept_project_override(self.data, self.project, "gates.destructive.mode")
        entry = f"{cfg.project_key(self.project)}:gates.destructive.mode"
        self.assertEqual(json.loads((self.data / "settings.json").read_text())[cfg.ACCEPTED_KEY], [entry])
        loaded = self.load()
        self.assertEqual(loaded["values"]["gates.destructive.mode"], "warn")
        self.assertEqual(loaded["pending"], [])
        # the yes is for this project only
        other = Path(self.tmp.name) / "other"
        (other / ".claude").mkdir(parents=True)
        (other / ".claude" / "orchestra.json").write_text(json.dumps({"gates.destructive.mode": "off"}))
        self.assertEqual(cfg.load(self.data, other, environ={})["values"]["gates.destructive.mode"], "ask")
        self.assertEqual(cfg.load(self.data, other, environ={})["pending"], ["gates.destructive.mode"])

    def test_a_project_cannot_accept_its_own_override(self):
        entry = f"{cfg.project_key(self.project)}:gates.destructive.mode"
        self.write("project", {"gates.destructive.mode": "off", cfg.ACCEPTED_KEY: [entry]})
        loaded = self.load()
        self.assertEqual(loaded["values"]["gates.destructive.mode"], "ask")
        self.assertEqual(loaded["values"][cfg.ACCEPTED_KEY], [])

    def test_accepting_what_is_not_a_gate_setting_is_an_error(self):
        for key in ("digest.min_file_lines", "no.such", cfg.ACCEPTED_KEY):
            with self.assertRaises(cfg.SettingsError):
                cfg.accept_project_override(self.data, self.project, key)


if __name__ == "__main__":
    unittest.main()
