"""Stop everything from the phone, the phone page's one button: ticket 135."""

import unittest
from unittest import mock

import test_autonomous_page as base  # puts scripts/ on the path; the module, so its tests are not run again here
from orchestra_core import approvals, confirm, gates, phone, settings as cfg, stop_all

KEY = "app.phone_stop"
STOP = "/api/autonomous/stop"


class PhoneCase(base.PageCase):
    serve = base.Routes.serve
    call = base.Routes.call

    def setUp(self):
        super().setUp()
        self.turn_on()

    def switch_on(self):
        self.save(**{KEY: "on"})

    def phone(self):
        """(port, the headers the phone's own page sends once signed in)."""
        port = self.serve(hosts=["phone.test"])
        return port, {"Host": f"phone.test:{port}", "Origin": f"http://phone.test:{port}",
                      "Cookie": f"orchestra={phone.sign_in_cookie(self.data)}",
                      "X-Token": phone.page_key(self.data)}

    def press(self, port, headers, body=None, path=STOP, method="POST"):
        return self.call(port, method, path, {} if body is None else body, headers)

    def stops(self):
        return [(e["stopped"], e["how"]) for e in approvals.read(self.data) if e.get("kind") == "stop"]

    def stopped(self):
        return stop_all.state(self.data)["stopped"]


class Off(PhoneCase):
    def test_it_is_off_by_default_and_the_page_has_no_button(self):
        self.assertFalse(phone.stop_wanted(self.data))
        port, headers = self.phone()
        self.assertEqual(self.press(port, headers), (403, {"error": "settings can only be changed on the Mac"}))
        self.assertFalse(self.stopped())
        self.assertFalse(self.call(port, "GET", "/api/autonomous", headers=headers)[1]["phone_stop"])

    def test_a_projects_file_cannot_turn_it_on(self):
        self.save("project", **{KEY: "on"})
        self.assertFalse(phone.stop_wanted(self.data))
        port, headers = self.phone()
        self.assertEqual(self.press(port, headers)[0], 403)
        self.assertFalse(self.stopped())


class On(PhoneCase):
    def setUp(self):
        super().setUp()
        self.switch_on()

    def test_the_button_stops_everything_and_is_recorded_as_the_phones(self):
        port, headers = self.phone()
        self.assertTrue(self.call(port, "GET", "/api/autonomous", headers=headers)[1]["phone_stop"])
        status, page = self.press(port, headers)
        self.assertEqual((status, page["remote"], page["stopped"]["stopped"], page["stopped"]["how"]),
                         (200, True, True, "phone"))
        self.assertNotIn("resume", page["stopped"])
        self.assertEqual(self.stops(), [(True, "phone")])

    def test_a_press_puts_a_recorded_stops_markers_in_place(self):
        stop_all.stop(self.data, how="app")
        marks = [self.data.joinpath(*mark) for mark in stop_all.MARKS]
        for mark in marks:
            mark.unlink()
        port, headers = self.phone()
        self.assertEqual(self.press(port, headers)[0], 200)
        self.assertTrue(all(mark.exists() for mark in marks))
        self.assertEqual(self.stops(), [(True, "app")])

    def test_the_computers_page_has_no_phone_button(self):
        self.assertFalse(self.page()["phone_stop"])

    def test_it_cannot_resume(self):
        port, headers = self.phone()
        self.press(port, headers)
        for body in ({}, {"resume": True}, {"stopped": False}):
            self.assertEqual(self.press(port, headers, body)[0], 200, body)
        self.assertEqual(self.press(port, headers, path="/api/autonomous/resume")[0], 403)
        self.assertTrue(self.stopped())
        self.assertEqual(self.stops(), [(True, "phone")])

    def refused(self, *paths):
        port, headers = self.phone()
        before = (approvals.read(self.data), self.files(), self.state())
        for path in paths:
            self.assertEqual(self.press(port, headers, path=path)[0], 403, path)
        self.assertEqual((approvals.read(self.data), self.files(), self.state()), before)

    def test_it_cannot_start_anything(self):
        self.refused("/api/autonomous/on", "/api/models/check", "/api/open-artifact", "/srv/handover")

    def test_it_cannot_approve_anything(self):
        self.refused("/api/gates/accept", "/api/models/approve", "/api/approvals/withdraw", "/api/flavor/accept")

    def test_it_cannot_change_anything(self):
        self.refused("/api/settings", "/api/hide", "/api/autonomous/read", "/api/flavor/add", "/api/models/dismiss",
                     "/api/models/undo")

    def test_it_cannot_loosen_a_gate_or_be_asked_to_confirm(self):
        port, headers = self.phone()
        before = self.files()
        with mock.patch.object(confirm, "ask", return_value=True) as ask:
            for path, body in (("/api/settings", {"scope": "user", "set": {"gates.mr.mode": "off"}}),
                               ("/api/gates/accept", {"keys": ["gates.mr.mode"]})):
                self.assertEqual(self.press(port, headers, body, path)[0], 403, path)
        ask.assert_not_called()
        self.assertEqual(self.files(), before)

    def test_what_it_sends_changes_nothing_about_the_stop(self):
        port, headers = self.phone()
        status, page = self.press(port, headers, {"how": "app", "project": str(self.repo), "stopped": False})
        self.assertEqual((status, page["stopped"]["how"]), (200, "phone"))

    def test_only_the_exact_path_and_method(self):
        port, headers = self.phone()
        for path in (STOP + "/", STOP + "?x=1", "/api/autonomous"):
            self.assertEqual(self.press(port, headers, path=path)[0], 403, path)
        self.assertEqual(self.press(port, headers, method="GET")[0], 404)
        self.assertFalse(self.stopped())

    def test_it_needs_the_sign_in_the_key_the_host_and_its_own_origin(self):
        port, headers = self.phone()
        for name, value in (("Cookie", "orchestra=wrong"), ("X-Token", "wrong"), ("X-Token", base.TOKEN),
                            ("Host", f"other.test:{port}"), ("Origin", "http://other.test"), ("Origin", "null")):
            self.assertEqual(self.press(port, {**headers, name: value})[0], 403, (name, value))
        without = {k: v for k, v in headers.items() if k != "Origin"}
        self.assertEqual(self.press(port, without)[0], 403)
        self.assertFalse(self.stopped())


class Setting(PhoneCase):
    """Changing the setting from the command line asks first."""

    def run_command(self, command):
        return gates.check({"tool": "Bash", "input": {"command": command}}, self.ctx())

    def settings(self, rest):
        return self.run_command(f'python3 "/plugin/scripts/orchestra.py" --data d --project p settings {rest}')

    def test_set_and_reset_ask(self):
        for rest in (f"--set {KEY}=on", f"--set={KEY}=on", f"--reset {KEY}"):
            decision = self.settings(rest)
            self.assertEqual((decision.action, decision.gate), ("ask", "config"), rest)
            self.assertIn("Stop everything", decision.reason)

    def test_a_command_that_changes_both_names_both_and_one_yes_covers_the_set(self):
        both = f"--set {KEY}=on --set gates.budget.release_cap_usd=5"
        first = self.settings(both)
        self.assertEqual(first.action, "ask")
        self.assertIn("Stop everything", first.reason)
        self.assertIn("budget per release", first.reason)
        self.say_yes(self.settings(f"--set {KEY}=on").id)
        self.assertEqual(self.settings(both).action, "ask")
        self.say_yes(first.id)
        self.assertEqual(self.settings(both).action, "allow")

    def test_reading_does_not(self):
        self.assertEqual(self.settings("--text").action, "allow")
        self.assertEqual(self.run_command(f"grep {KEY} notes.md").action, "allow")

    def test_one_yes_with_the_config_gate_off(self):
        self.save(**{"gates.config.mode": "off"})
        first = self.settings(f"--set {KEY}=on")
        self.assertEqual(first.action, "ask")
        self.say_yes(first.id)
        self.assertEqual(self.settings(f"--set {KEY}=on").action, "allow")
        self.assertEqual(self.settings(f"--set {KEY}=on").action, "ask")

    def test_a_change_is_recorded(self):
        self.switch_on()
        self.assertIn(KEY, [e.get("key") for e in approvals.read(self.data) if e.get("kind") == "setting"])
        self.assertFalse(cfg.load_defaults()[KEY])


if __name__ == "__main__":
    unittest.main()
