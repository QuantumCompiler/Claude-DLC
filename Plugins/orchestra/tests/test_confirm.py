"""Gate settings ask you to confirm. The question is always patched here: no test asks the Mac."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import confirm_yes  # noqa: E402,F401 (programs started from here ask nothing)
import orchestra  # noqa: E402
from orchestra_core import confirm, controller, settings  # noqa: E402


def answer(value: bool):
    return mock.patch.object(confirm, "ask", return_value=value)


class ConfirmTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.project = Path(tmp.name) / "project"
        self.project.mkdir()

    def save(self, scope, values, resets=()):
        settings.save(self.data, self.project, scope, values, list(resets))

    def in_force(self, key):
        return settings.load(self.data, self.project, environ={}, overlaid=False)["values"][key]

    def project_file(self, values):
        path = self.project / settings.PROJECT_SETTINGS_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values))

    def test_every_gate_key_has_a_direction_or_is_harmless(self):
        gates = {k for k in settings.load_defaults() if k.startswith("gates.") and k != settings.ACCEPTED_KEY}
        self.assertEqual(gates, confirm.DIRECTED | confirm.HARMLESS)
        self.assertFalse(confirm.DIRECTED & confirm.HARMLESS)

    def command(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.project), "settings", *args])
        return code, out.getvalue()

    def test_the_command_line_asks(self):
        with answer(False) as ask:
            code, out = self.command("--set", "gates.mr.mode=off")
        ask.assert_called_once()
        self.assertEqual(code, 0, out)  # the command's convention without --text: the error is in the answer
        self.assertIn(confirm.REFUSED, json.loads(out)["error"])
        self.assertEqual(self.in_force("gates.mr.mode"), "ask")
        with answer(False):
            code, out = self.command("--set", "gates.mr.mode=off", "--text")
        self.assertNotEqual(code, 0, out)
        self.assertIn(confirm.REFUSED, out)
        self.assertEqual(self.in_force("gates.mr.mode"), "ask")
        with answer(False) as ask:
            self.assertEqual(self.command("--set", "gates.mr.mode=enforce")[0], 0)
        ask.assert_not_called()
        with answer(True):
            self.assertEqual(self.command("--set", "gates.mr.mode=off")[0], 0)
        self.assertEqual(self.in_force("gates.mr.mode"), "off")

    def test_loosening_without_a_yes_changes_nothing(self):
        with answer(False) as ask:
            with self.assertRaises(confirm.Refused):
                self.save("user", {"gates.mr.mode": "off"})
        ask.assert_called_once()
        self.assertIn("gates.mr.mode", ask.call_args[0][0])
        self.assertEqual(self.in_force("gates.mr.mode"), "ask")
        self.assertFalse((self.data / settings.USER_SETTINGS_NAME).exists())

    def test_loosening_with_a_yes_is_saved(self):
        with answer(True):
            self.save("user", {"gates.mr.mode": "off"})
        self.assertEqual(self.in_force("gates.mr.mode"), "off")

    def test_tightening_asks_nothing(self):
        with answer(False) as ask:
            self.save("user", {"gates.mr.mode": "enforce"})
        ask.assert_not_called()

    def test_any_change_of_who_may_merge_asks(self):
        with answer(True):
            self.save("user", {"gates.mr.who": "session_after_checks"})
        with answer(False) as ask:
            with self.assertRaises(confirm.Refused):
                self.save("user", {"gates.mr.who": "user"})
        ask.assert_called_once()

    def test_taking_back_and_turning_a_standing_permission_off_ask_nothing(self):
        key = "conduct.merge_without_asking"
        self.project_file({key: True, "gates.mr.who": "session_after_checks"})
        with answer(True):
            settings.accept_overrides(self.data, self.project, [key, "gates.mr.who"])
        with answer(False) as ask:
            settings.revoke_overrides(self.data, self.project, [key, "gates.mr.who"])
        ask.assert_not_called()
        with answer(True):
            self.save("user", {key: "on"})
        with answer(False) as ask:
            self.save("user", {key: "off"})
        ask.assert_not_called()

    def test_removing_your_only_me_while_merging_is_permitted_asks(self):
        with answer(True):
            self.save("user", {"conduct.merge_without_asking": "on"})
        with answer(False) as ask:
            self.save("user", {"gates.mr.who": "user"})
            ask.assert_not_called()
            with self.assertRaises(confirm.Refused):
                self.save("user", {}, ["gates.mr.who"])
        ask.assert_called_once()

    def test_reset_to_a_looser_value_asks(self):
        with answer(False):
            self.save("user", {"gates.mr.mode": "enforce"})
            with self.assertRaises(confirm.Refused):
                self.save("user", {}, ["gates.mr.mode"])
        self.assertEqual(self.in_force("gates.mr.mode"), "enforce")

    def test_a_waiting_project_value_asks_when_accepted(self):
        with answer(False) as ask:
            self.save("project", {"gates.mr.mode": "off"})
            ask.assert_not_called()
            with self.assertRaises(confirm.Refused):
                settings.accept_overrides(self.data, self.project, ["gates.mr.mode"])
        self.assertEqual(self.in_force("gates.mr.mode"), "ask")
        with answer(True):
            settings.accept_overrides(self.data, self.project, ["gates.mr.mode"])
        self.assertEqual(self.in_force("gates.mr.mode"), "off")
        with answer(False) as ask:
            settings.revoke_overrides(self.data, self.project, ["gates.mr.mode"])
        ask.assert_not_called()

    def test_a_change_made_while_waiting_is_refused(self):
        def meanwhile(message):
            self.project_file({"gates.mr.mode": "enforce"})
            return True

        with mock.patch.object(confirm, "ask", side_effect=meanwhile):
            with self.assertRaises(confirm.Refused):
                self.save("user", {"gates.mr.mode": "off"})
        self.assertFalse((self.data / settings.USER_SETTINGS_NAME).exists())

    def test_while_waiting_a_tightening_goes_through_and_a_second_question_is_refused(self):
        seen = []

        def meanwhile(message):
            self.save("user", {"gates.config.mode": "enforce"})
            with self.assertRaises(confirm.Refused) as caught:
                self.save("user", {"gates.outward.mode": "off"})
            seen.append(str(caught.exception))
            return True

        with mock.patch.object(confirm, "ask", side_effect=meanwhile):
            self.save("user", {"gates.mr.mode": "off"})
        self.assertEqual(seen, [confirm.BUSY])
        self.assertEqual(self.in_force("gates.mr.mode"), "off")
        self.assertEqual(self.in_force("gates.config.mode"), "enforce")
        self.assertEqual(self.in_force("gates.outward.mode"), "ask")

    def asked(self, scope, values):
        """The message of the question a save puts, refused; None when it puts none."""
        with answer(False) as ask:
            try:
                self.save(scope, values)
            except confirm.Refused:
                return ask.call_args[0][0]
        ask.assert_not_called()
        return None

    def test_a_save_writes_only_the_file_it_names(self):
        user = self.data / settings.USER_SETTINGS_NAME
        with answer(False):
            self.save("user", {"gates.mr.mode": "enforce"})
        user.chmod(0o640)
        path = self.project / settings.PROJECT_SETTINGS_REL
        path.parent.mkdir(parents=True)
        path.with_name(path.name + ".tmp").symlink_to(user)
        before = user.read_bytes()
        self.assertIsNone(self.asked("project", {"gates.mr.mode": "off"}))
        self.assertEqual(user.read_bytes(), before)
        self.assertFalse(path.is_symlink())
        other = self.project / "other.json"
        other.write_text("{}")
        path.unlink()
        path.symlink_to(other)
        self.assertIsNone(self.asked("project", {"gates.mr.mode": "enforce"}))
        self.assertEqual(other.read_text(), "{}")
        self.assertFalse(path.is_symlink())
        self.assertIsNone(self.asked("user", {"gates.config.mode": "enforce"}))
        self.assertEqual(user.stat().st_mode & 0o777, 0o640)

    def test_the_plan_limits_that_would_apply_are_judged(self):
        low = {"gates.plan_limit.five_hour_warn": "40", "gates.plan_limit.five_hour_stop": "50"}
        self.assertIsNone(self.asked("user", low))
        self.assertIn("five_hour_stop", self.asked("user", {"gates.plan_limit.five_hour_stop": "30"}))

    def test_any_change_of_the_classes_of_heavy_work_asks(self):
        classes = self.in_force("gates.resource.classes")
        message = self.asked("user", {"gates.resource.classes": ", ".join(["free:^xcodebuild", *classes])})
        self.assertIn("free:^xcodebuild", message)

    def test_raising_the_flow_budget_asks(self):
        self.assertIsNone(self.asked("user", {"flows.budget_usd": "5"}))
        self.assertIn("flows.budget_usd", self.asked("user", {"flows.budget_usd": "100"}))

    def test_moving_from_asking_to_stopping_asks_nothing(self):
        for key in ("gates.budget.at_cap", "gates.fix_round.at_limit"):
            with self.subTest(key=key):
                with answer(True):
                    self.save("user", {key: "ask"})
                self.assertIsNone(self.asked("user", {key: "stop"}))
                self.assertIn(key, self.asked("user", {key: "ask"}))

    def test_automation_times_are_judged_by_what_they_cover(self):
        windows, quiet = "gates.automation.windows", "gates.automation.quiet_hours"
        self.assertIsNone(self.asked("user", {windows: "08:00-22:00"}))
        self.assertIsNone(self.asked("user", {windows: "09:00-17:00"}))
        self.assertIsNotNone(self.asked("user", {windows: "09:00-18:00"}))
        self.assertIsNone(self.asked("user", {quiet: "23:00-06:00"}))
        self.assertIsNone(self.asked("user", {quiet: "22:00-07:00"}))
        self.assertIsNotNone(self.asked("user", {quiet: "23:00-07:00"}))

    def test_each_key_has_one_line_and_every_key_is_named(self):
        message = self.asked("user", {"gates.mr.mode": "off"})
        self.assertEqual(message.count("gates.mr.mode"), 1)
        message = confirm.message_for([(f"gates.key{n}", "x becomes y") for n in range(20)])
        self.assertIn("and 14 more", message)
        for n in range(20):
            self.assertIn(f"gates.key{n}", message)

    def test_each_list_item_is_shown_by_itself(self):
        repos = "me/ok" + " " * 200 + "x, other/repo"
        message = self.asked("user", {"gates.outward.allow_repos": repos})
        self.assertIn('adds 2: "me/ok x", "other/repo"', message)

    def test_an_accepted_value_is_described_as_standing(self):
        self.project_file({"gates.mr.mode": "off"})
        with answer(False) as ask:
            with self.assertRaises(confirm.Refused):
                settings.accept_overrides(self.data, self.project, ["gates.mr.mode"])
        message = ask.call_args[0][0]
        self.assertIn("now or later", message)
        self.assertIn(f"{self.project.resolve().parent.name}/{self.project.name}", message)

    def test_the_backup_of_a_tune_is_what_it_changed(self):
        real = confirm.replace

        def late(*args):
            (self.data / settings.USER_SETTINGS_NAME).write_text('{"gates.mr.mode": "enforce"}')
            real(*args)

        self.data.mkdir()
        with answer(False), mock.patch.object(confirm, "replace", side_effect=late):
            controller.apply(self.data, [{"key": "gate.read_min_bytes", "new": 60000}])
        self.assertEqual(controller.backup_file(self.data).read_text(), '{"gates.mr.mode": "enforce"}')

    def test_undoing_a_tune_that_would_loosen_asks(self):
        with answer(True):
            self.save("user", {"gates.mr.mode": "off"})
        with answer(False):
            controller.apply(self.data, [{"key": "gate.read_min_bytes", "new": 60000}])
        with answer(True):
            self.save("user", {"gates.mr.mode": "enforce"})
        path = self.data / settings.USER_SETTINGS_NAME
        before = path.read_bytes()
        with answer(False) as ask:
            with self.assertRaises(confirm.Refused):
                controller.undo(self.data)
        ask.assert_called_once()
        self.assertEqual(path.read_bytes(), before)
        with answer(True):
            controller.undo(self.data)
        self.assertEqual(self.in_force("gates.mr.mode"), "off")

    def test_a_list_is_described_by_what_changes_and_the_message_stays_short(self):
        before = self.in_force("gates.destructive.patterns")
        with answer(False) as ask:
            with self.assertRaises(confirm.Refused):
                self.save("user", {"gates.destructive.patterns": ", ".join(before[1:])})
        message = ask.call_args[0][0]
        self.assertIn("removes", message)
        self.assertNotIn(before[1], message)
        self.assertLess(len(message), 300)


class AskTest(unittest.TestCase):
    """The program that asks is always patched here."""

    def run_ask(self, **how):
        with mock.patch.object(confirm.sys, "platform", "darwin"), \
                mock.patch.object(confirm, "_osascript", **how) as run:
            return confirm.ask('loosen "a"; return'), run

    def done(self, code, out):
        return {"return_value": subprocess.CompletedProcess([], code, out, "")}

    def test_the_message_is_an_argument(self):
        answered, run = self.run_ask(**self.done(0, "yes\n"))
        self.assertTrue(answered)
        argv = run.call_args[0][0]
        self.assertEqual(argv, ["/usr/bin/osascript", "-l", "JavaScript", "-e", confirm.SCRIPT,
                                'loosen "a"; return'])

    def test_anything_but_a_clear_yes_is_no(self):
        for how in (self.done(1, "yes"), self.done(0, "no"), self.done(0, ""), self.done(0, "yes please"),
                    {"side_effect": subprocess.TimeoutExpired("osascript", confirm.TIMEOUT_S)},
                    {"side_effect": OSError("missing")}):
            with self.subTest(how=how):
                self.assertFalse(self.run_ask(**how)[0])

    def test_the_program_is_given_a_time_limit(self):
        with mock.patch.object(confirm, "_under_test", return_value=False), \
                mock.patch.object(confirm.subprocess, "run") as run:
            confirm._osascript(["x"])
        self.assertEqual(run.call_args[1]["timeout"], confirm.TIMEOUT_S)

    def test_nothing_is_started_during_tests(self):
        with mock.patch.object(confirm.sys, "platform", "darwin"), \
                mock.patch.object(confirm.subprocess, "run") as run:
            self.assertFalse(confirm.ask("x"))
        run.assert_not_called()

    def test_a_program_a_test_starts_knows_it(self):
        plain = ("import os, sys; sys.path.insert(0, sys.argv[1]); import orchestra; "
                 "from orchestra_core import confirm; "
                 "print(confirm._under_test(), os.environ.get(confirm.NO_DIALOG))")
        clean = {k: v for k, v in os.environ.items() if k != confirm.NO_DIALOG}
        for code, env, said in ((plain, clean, "False None"), (plain, {**clean, "CI": "true"}, "False None"),
                                (plain, {**clean, confirm.NO_DIALOG: "1"}, "True 1"),
                                ("import unittest; " + plain, clean, "True 1")):
            done = subprocess.run([sys.executable, "-c", code, str(ROOT / "scripts")], env=env, capture_output=True,
                                  text=True, check=True)
            self.assertEqual(done.stdout.strip(), said)

    def test_not_a_mac_is_no(self):
        with mock.patch.object(confirm.sys, "platform", "linux"), mock.patch.object(confirm, "_osascript") as run:
            self.assertFalse(confirm.ask("x"))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
