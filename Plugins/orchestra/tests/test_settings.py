import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import confirm_yes  # noqa: E402
from orchestra_core import mr  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.project = Path(self.tmp.name) / "project"
        self.data.mkdir()
        (self.project / ".claude").mkdir(parents=True)
        yes = confirm_yes.yes()
        yes.start()
        self.addCleanup(yes.stop)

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

    def test_unknown_switch_value_is_ignored_and_named(self):
        self.assertTrue(cfg.load(self.data, self.project, environ={"ORCHESTRA": "maybe"})["problems"])

    def test_unknown_setting_is_skipped_and_named(self):
        (self.data / "settings.json").write_text('{"no.such": 1}')
        self.assertTrue(cfg.load(self.data, self.project, environ={})["problems"])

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
        self.assertTrue(cfg.load(self.data, self.project, environ={})["problems"])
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
        self.assertTrue(cfg.load(self.data, self.project, environ={})["problems"])
        with self.assertRaises(cfg.SettingsError):
            cfg.save(self.data, self.project, "user", {"display.period": "week"}, [])

    def test_damaged_file_is_skipped_and_named(self):
        (self.data / "settings.json").write_text("{not json")
        self.assertTrue(cfg.load(self.data, self.project, environ={})["problems"])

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
            self.assertTrue(self.load()["problems"])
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

    def test_a_project_cannot_drop_script_patterns(self):
        default = cfg.load_defaults()["gates.destructive.script_patterns"]
        self.assertIn("\\bshutil\\.rmtree\\s*\\(", default)
        self.assertTrue(cfg._loosens("gates.destructive.script_patterns", default, default[:1]))
        self.write("project", {"gates.destructive.script_patterns": default[:1]})
        loaded = self.load()
        self.assertEqual(loaded["values"]["gates.destructive.script_patterns"], default)
        self.assertEqual(loaded["pending"], ["gates.destructive.script_patterns"])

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

    def test_a_project_files_merging_without_asking_waits_for_the_users_yes(self):
        key = "conduct.merge_without_asking"
        self.write("project", {key: True})
        loaded = self.load()
        self.assertFalse(loaded["values"][key])
        self.assertEqual(loaded["pending"], [key])
        self.assertEqual(mr.effective_who(loaded["values"], loaded["sources"]), "user")
        self.assertIn(f"{cfg.project_key(self.project)}:{key}", cfg.waiting_lines(loaded["pending"], self.project)[0])
        cfg.accept_overrides(self.data, self.project, [key])
        loaded = self.load()
        self.assertTrue(loaded["values"][key])
        self.assertEqual(loaded["pending"], [])
        self.assertEqual(mr.effective_who(loaded["values"], loaded["sources"]), "session_after_checks")

    def test_the_users_own_merging_without_asking_is_in_force(self):
        key = "conduct.merge_without_asking"
        self.write("user", {key: True})
        for project in ({}, {key: True}):
            self.write("project", project)
            loaded = self.load()
            self.assertTrue(loaded["values"][key], project)
            self.assertEqual(loaded["pending"], [], project)
            self.assertEqual(mr.effective_who(loaded["values"], loaded["sources"]), "session_after_checks")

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

    def test_accept_overrides_takes_effect_and_revoke_puts_it_back(self):
        self.write("project", {"gates.destructive.mode": "warn", "gates.config.mode": "off"})
        self.write("user", {cfg.ACCEPTED_KEY: ["elsewhere:gates.mr.mode"]})
        cfg.accept_overrides(self.data, self.project, ["gates.destructive.mode"])
        cfg.accept_overrides(self.data, self.project, ["gates.config.mode"])
        accepted = json.loads((self.data / "settings.json").read_text())[cfg.ACCEPTED_KEY]
        key = cfg.project_key(self.project)
        self.assertEqual(accepted, ["elsewhere:gates.mr.mode", f"{key}:gates.destructive.mode", f"{key}:gates.config.mode"])
        self.assertEqual(self.load()["pending"], [])
        self.assertEqual(self.load()["values"]["gates.destructive.mode"], "warn")
        cfg.revoke_overrides(self.data, self.project, ["gates.destructive.mode"])
        self.assertEqual(self.load()["pending"], ["gates.destructive.mode"])
        accepted = json.loads((self.data / "settings.json").read_text())[cfg.ACCEPTED_KEY]
        self.assertEqual(accepted, ["elsewhere:gates.mr.mode", f"{key}:gates.config.mode"])

    def test_accept_overrides_refuses_what_is_not_pending(self):
        self.write("project", {"gates.destructive.mode": "enforce"})
        for key in ("gates.destructive.mode", "gates.config.mode", "no.such", cfg.ACCEPTED_KEY):
            with self.assertRaises(cfg.SettingsError):
                cfg.accept_overrides(self.data, self.project, [key])
        self.assertFalse((self.data / "settings.json").exists())

    def test_accept_overrides_has_no_duplicates(self):
        self.write("project", {"gates.destructive.mode": "warn"})
        cfg.accept_overrides(self.data, self.project, ["gates.destructive.mode"])
        cfg.revoke_overrides(self.data, self.project, ["gates.destructive.mode"])
        cfg.accept_overrides(self.data, self.project, ["gates.destructive.mode"])
        accepted = json.loads((self.data / "settings.json").read_text())[cfg.ACCEPTED_KEY]
        self.assertEqual(len(accepted), 1)

    def test_a_project_cannot_write_the_accepted_list_through_accept(self):
        self.write("project", {cfg.ACCEPTED_KEY: ["x:gates.destructive.mode"]})
        self.assertEqual(self.load()["pending"], [cfg.ACCEPTED_KEY])
        with self.assertRaises(cfg.SettingsError):
            cfg.accept_overrides(self.data, self.project, [cfg.ACCEPTED_KEY])
        self.assertEqual(self.load()["values"][cfg.ACCEPTED_KEY], [])

    def test_describe_carries_pending_value_only_when_pending(self):
        self.write("project", {"gates.destructive.mode": "off", "gates.config.mode": "enforce"})
        rows = {r["key"]: r for r in cfg.describe(self.data, self.project, environ={})["settings"]}
        self.assertEqual(rows["gates.destructive.mode"]["pending_value"], "off")
        self.assertNotIn("pending_value", rows["gates.config.mode"])
        self.assertNotIn("project_key", rows["gates.destructive.mode"])

    def test_mr_and_scope_defaults_and_choices(self):
        v = self.load()["values"]
        self.assertEqual((v["gates.mr.who"], v["gates.mr.require_ci_green"], v["gates.mr.block_on_critical"]),
                         ("user", True, True))
        self.assertEqual((v["gates.mr.device_checks_required"], v["gates.mr.default_branches"]), ([], ["main", "master"]))
        self.assertEqual((v["gates.scope.mode"], v["gates.scope.max_extra_files"], v["gates.scope.max_changed_lines"],
                          v["gates.scope.at_limit"]), ("warn", 3, 0, "ask"))
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.mr.who", "anyone")
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.scope.at_limit", "go")

    def test_hostile_checkout_cannot_loosen_mr_or_scope(self):
        self.write("user", {"gates.mr.device_checks_required": ["iPhone"], "gates.mr.mode": "enforce",
                            "gates.scope.max_changed_lines": 200, "gates.scope.at_limit": "stop"})
        self.write("project", {"gates.mr.who": "session_after_checks", "gates.mr.require_ci_green": False,
                               "gates.mr.block_on_critical": False, "gates.mr.device_checks_required": [],
                               "gates.mr.default_branches": ["release"], "gates.mr.mode": "warn",
                               "gates.scope.max_extra_files": 9, "gates.scope.max_changed_lines": 0,
                               "gates.scope.at_limit": "ask", "gates.scope.mode": "off"})
        loaded = self.load()
        self.assertEqual(len(loaded["pending"]), 10)
        v = loaded["values"]
        self.assertEqual((v["gates.mr.who"], v["gates.mr.mode"], v["gates.scope.max_changed_lines"],
                          v["gates.scope.at_limit"], v["gates.scope.max_extra_files"]), ("user", "enforce", 200, "stop", 3))

    def test_run_limits_defaults_and_hostile_checkout(self):
        v = cfg.load_defaults()
        self.assertEqual((v["playbook.max_usd"], v["playbook.confirm_step_up"]), (0, False))
        self.assertEqual(cfg.parse_value("playbook.max_usd", "5"), 5)
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("playbook.confirm_step_up", "maybe")
        self.write("user", {"playbook.max_usd": 5, "playbook.confirm_step_up": True})
        self.write("project", {"playbook.max_usd": 50, "playbook.confirm_step_up": False})
        loaded = self.load()
        self.assertEqual(len(loaded["pending"]), 2)
        self.assertEqual((loaded["values"]["playbook.max_usd"], loaded["values"]["playbook.confirm_step_up"]), (5, True))
        self.write("project", {"playbook.max_usd": 0})
        self.assertEqual(len(self.load()["pending"]), 1)  # no limit is looser than any limit
        self.write("project", {"playbook.max_usd": 2, "playbook.confirm_step_up": True})
        loaded = self.load()
        self.assertEqual(len(loaded["pending"]), 0)  # tighter is fine
        self.assertEqual(loaded["values"]["playbook.max_usd"], 2)

    def test_plan_limit_defaults_and_choices(self):
        v = cfg.load_defaults()
        self.assertEqual((v["gates.plan_limit.mode"], v["gates.plan_limit.five_hour_warn"],
                          v["gates.plan_limit.five_hour_stop"], v["gates.plan_limit.weekly_warn"],
                          v["gates.plan_limit.weekly_stop"], v["gates.plan_limit.at_stop"],
                          v["gates.plan_limit.stale_minutes"]), ("warn", 80, 95, 80, 95, "ask", 15))
        for word in ("ask", "finish_stage", "stop"):
            self.assertEqual(cfg.parse_value("gates.plan_limit.at_stop", word), word)
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.plan_limit.at_stop", "downgrade")

    def test_hostile_checkout_cannot_loosen_plan_limit(self):
        self.write("user", {"gates.plan_limit.mode": "enforce", "gates.plan_limit.at_stop": "stop",
                            "gates.plan_limit.five_hour_stop": 90, "gates.plan_limit.stale_minutes": 30})
        self.write("project", {"gates.plan_limit.mode": "warn", "gates.plan_limit.at_stop": "ask",
                               "gates.plan_limit.five_hour_stop": 99, "gates.plan_limit.weekly_warn": 90,
                               "gates.plan_limit.stale_minutes": 5})
        loaded = self.load()
        self.assertEqual(len(loaded["pending"]), 5)
        v = loaded["values"]
        self.assertEqual((v["gates.plan_limit.mode"], v["gates.plan_limit.at_stop"], v["gates.plan_limit.five_hour_stop"],
                          v["gates.plan_limit.weekly_warn"], v["gates.plan_limit.stale_minutes"]),
                         ("enforce", "stop", 90, 80, 30))

    def test_a_project_may_tighten_plan_limit(self):
        self.write("project", {"gates.plan_limit.mode": "enforce", "gates.plan_limit.at_stop": "stop",
                               "gates.plan_limit.five_hour_warn": 50, "gates.plan_limit.weekly_stop": 90,
                               "gates.plan_limit.stale_minutes": 20})
        loaded = self.load()
        self.assertEqual(loaded["pending"], [])
        self.assertEqual(loaded["values"]["gates.plan_limit.at_stop"], "stop")

    def test_cost_gate_defaults_and_choices(self):
        v = cfg.load_defaults()
        self.assertEqual((v["gates.budget.mode"], v["gates.budget.warn_at"], v["gates.budget.cap_usd"],
                          v["gates.budget.at_cap"]), ("warn", ["70", "90"], 0, "ask"))
        self.assertEqual((v["gates.escalation.mode"], v["gates.escalation.allow_step_up"],
                          v["gates.escalation.max_step_ups"], v["gates.escalation.ask_above"]), ("warn", True, 1, "never"))
        self.assertEqual((v["gates.fix_round.mode"], v["gates.fix_round.max_rounds"], v["gates.fix_round.at_limit"]),
                         ("warn", 0, "step_up"))
        self.assertEqual(cfg.parse_value("gates.budget.warn_at", "50, 80"), ["50", "80"])
        for key, word, bad in (("gates.budget.at_cap", "finish_stage", "downgrade"),
                               ("gates.fix_round.at_limit", "ask", "more"),
                               ("gates.escalation.ask_above", "step_up", "always")):
            self.assertEqual(cfg.parse_value(key, word), word)
            with self.assertRaises(cfg.SettingsError):
                cfg.parse_value(key, bad)

    def test_max_step_ups_is_0_or_1(self):
        self.assertEqual(cfg.parse_value("gates.escalation.max_step_ups", "0"), 0)
        self.assertEqual(cfg.parse_value("gates.escalation.max_step_ups", "1"), 1)
        with self.assertRaises(cfg.SettingsError):
            cfg.parse_value("gates.escalation.max_step_ups", "2")
        self.write("user", {"gates.escalation.max_step_ups": 5})
        self.assertTrue(self.load()["problems"])
        with self.assertRaises(cfg.SettingsError):
            cfg.save(self.data, None, "user", {"gates.escalation.max_step_ups": "2"}, [])

    def test_hostile_checkout_cannot_loosen_the_cost_gates(self):
        self.write("user", {"gates.budget.mode": "enforce", "gates.budget.cap_usd": 5, "gates.budget.at_cap": "ask",
                            "gates.budget.warn_at": ["50", "80"], "gates.fix_round.mode": "ask",
                            "gates.fix_round.max_rounds": 2, "gates.fix_round.at_limit": "ask",
                            "gates.escalation.mode": "ask", "gates.escalation.allow_step_up": False,
                            "gates.escalation.max_step_ups": 0, "gates.escalation.ask_above": "step_up"})
        self.write("project", {"gates.budget.mode": "warn", "gates.budget.cap_usd": 50, "gates.budget.at_cap": "stop",
                               "gates.budget.warn_at": ["60", "80"], "gates.fix_round.mode": "off",
                               "gates.fix_round.max_rounds": 0, "gates.fix_round.at_limit": "step_up",
                               "gates.escalation.mode": "warn", "gates.escalation.allow_step_up": True,
                               "gates.escalation.max_step_ups": 1, "gates.escalation.ask_above": "never"})
        loaded = self.load()
        self.assertEqual(len(loaded["pending"]), 11)
        v = loaded["values"]
        self.assertEqual((v["gates.budget.mode"], v["gates.budget.cap_usd"], v["gates.budget.at_cap"],
                          v["gates.budget.warn_at"]), ("enforce", 5, "ask", ["50", "80"]))
        self.assertEqual((v["gates.fix_round.mode"], v["gates.fix_round.max_rounds"], v["gates.fix_round.at_limit"]),
                         ("ask", 2, "ask"))
        self.assertEqual((v["gates.escalation.mode"], v["gates.escalation.allow_step_up"],
                          v["gates.escalation.max_step_ups"], v["gates.escalation.ask_above"]),
                         ("ask", False, 0, "step_up"))

    def test_a_project_may_tighten_the_cost_gates(self):
        self.write("project", {"gates.budget.mode": "enforce", "gates.budget.cap_usd": 5,
                               "gates.budget.warn_at": ["50", "90"], "gates.fix_round.max_rounds": 1,
                               "gates.fix_round.at_limit": "ask", "gates.escalation.ask_above": "step_up",
                               "gates.escalation.allow_step_up": False, "gates.escalation.max_step_ups": 0})
        self.assertEqual(self.load()["pending"], [])

    def test_a_project_may_tighten_mr_and_scope(self):
        self.write("user", {"gates.mr.who": "session_after_checks", "gates.scope.max_changed_lines": 500})
        self.write("project", {"gates.mr.who": "user", "gates.mr.device_checks_required": ["iPhone"],
                               "gates.scope.max_changed_lines": 100, "gates.scope.max_extra_files": 1,
                               "gates.scope.at_limit": "stop"})
        loaded = self.load()
        self.assertEqual(loaded["pending"], [])
        self.assertEqual(loaded["values"]["gates.mr.who"], "user")


if __name__ == "__main__":
    unittest.main()
