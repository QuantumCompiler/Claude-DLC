"""A phone's sign-in: it lasts 30 days, and Sign out all phones ends every one. Stop keeps the last held list."""

import time
import unittest
from unittest import mock

import test_autonomous_page as base  # puts scripts/ on the path; the module, so its tests are not run again here
from orchestra_core import phone, settings as cfg, stop_all

DAY = 24 * 3600
OUT = "/api/phone/signout"


class SignInCase(base.PageCase):
    serve = base.Routes.serve
    call = base.Routes.call

    def headers(self, port, cookie):
        return {"Host": f"phone.test:{port}", "Cookie": f"orchestra={cookie}", "X-Token": phone.page_key(self.data)}

    def reads(self, port, headers):
        return self.call(port, "GET", "/api/autonomous", headers=headers)[0]

    def later(self, seconds):
        now = time.time() + seconds
        return mock.patch.object(phone.time, "time", lambda: now)


class Lasting(SignInCase):
    def test_a_sign_in_ends_after_30_days(self):
        cookie = phone.sign_in_cookie(self.data)
        with self.later(29 * DAY):
            self.assertTrue(phone.signed_in(self.data, cookie))
        with self.later(31 * DAY):
            self.assertFalse(phone.signed_in(self.data, cookie))

    def test_a_cookie_counts_only_as_it_was_signed(self):
        cookie = phone.sign_in_cookie(self.data)
        made, mark = cookie.split(".")
        for other in (f"{int(made) + 1}.{mark}", f"{made}.{'0' * len(mark)}", f"{made}.", "nonsense", "", None):
            self.assertFalse(phone.signed_in(self.data, other), other)

    def test_an_earlier_versions_sign_in_lasts_30_days_from_when_first_seen(self):
        cookie = phone.secret(self.data)["cookie"]  # what an earlier version handed out
        self.assertTrue(phone.signed_in(self.data, cookie))
        with self.later(29 * DAY):
            self.assertTrue(phone.signed_in(self.data, cookie))
        with self.later(31 * DAY):
            self.assertFalse(phone.signed_in(self.data, cookie))

    def test_with_no_earlier_sign_in_only_signed_cookies_count(self):
        phone.signins(self.data)
        self.assertFalse(phone.signed_in(self.data, phone.secret(self.data)["cookie"]))


class SignOut(SignInCase):
    def test_an_old_cookie_is_refused_after_signing_out(self):
        port = self.serve(hosts=["phone.test"])
        earlier = self.headers(port, phone.secret(self.data)["cookie"])
        signed = self.headers(port, phone.sign_in_cookie(self.data))
        self.assertEqual((self.reads(port, earlier), self.reads(port, signed)), (200, 200))
        code, key = phone.secret(self.data)["code"], phone.page_key(self.data)
        phone.sign_out_all(self.data)
        self.assertNotEqual(phone.secret(self.data)["code"], code)
        self.assertNotEqual(phone.page_key(self.data), key)
        for headers in (earlier, signed):
            self.assertEqual(self.reads(port, headers), 403)
            self.assertEqual(self.reads(port, {**headers, "X-Token": phone.page_key(self.data)}), 403)
        self.assertEqual(self.reads(port, self.headers(port, phone.sign_in_cookie(self.data))), 200)

    def test_the_computers_page_signs_out_and_changes_no_setting(self):
        self.save(**{"app.phone_access": "on", "app.phone_stop": "on"})
        before = cfg.load(self.data, None)["values"]
        cookie = phone.sign_in_cookie(self.data)
        port = self.serve()
        self.assertEqual(self.call(port, "POST", OUT, {}), (200, {"ok": True}))
        self.assertFalse(phone.signed_in(self.data, cookie))
        self.assertEqual(cfg.load(self.data, None)["values"], before)

    def test_the_phone_is_refused(self):
        self.save(**{"app.phone_stop": "on"})
        cookie = phone.sign_in_cookie(self.data)
        port = self.serve(hosts=["phone.test"])
        headers = {**self.headers(port, cookie), "Origin": f"http://phone.test:{port}"}
        self.assertEqual(self.call(port, "POST", OUT, {}, headers)[0], 403)
        self.assertTrue(phone.signed_in(self.data, cookie))


class Held(SignInCase):
    def test_the_next_stop_keeps_the_last_list_of_held_sessions(self):
        self.turn_on()
        stop_all.stop(self.data)
        stop_all.note_held(self.data, "first", str(self.repo), "held")
        self.terminal("resume")
        stop_all.stop(self.data)
        stop_all.note_held(self.data, "second", str(self.repo), "held")
        stop_all.stop(self.data)  # pressed again while stopped: both stay
        self.assertEqual([one["session"] for one in stop_all.held_sessions(self.data)], ["first", "second"])

    def test_a_session_held_again_stays_listed_after_the_stop_that_follows(self):
        self.turn_on()
        for _ in range(2):
            stop_all.stop(self.data)
            stop_all.note_held(self.data, "again", str(self.repo), "held")
            self.terminal("resume")
        stop_all.stop(self.data)
        self.assertEqual([one["session"] for one in stop_all.held_sessions(self.data)], ["again"])


if __name__ == "__main__":
    unittest.main()
