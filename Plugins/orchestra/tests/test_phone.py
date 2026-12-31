"""The app on your phone: off by default, a code to sign in, read only."""

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import phone  # noqa: E402

os.environ["ORCHESTRA_TAILSCALE"] = "off"  # these tests, and the server they start, never run the client


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SignInRulesTest(unittest.TestCase):
    def test_off_by_default_and_not_turned_on_by_a_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(phone.wanted(Path(tmp))[0])

    def test_info(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            text = phone.info(data, "http://127.0.0.1:1/?t=x")
            self.assertIn("This computer: http://127.0.0.1:1/?t=x", text)
            self.assertIn("Phone: off. Turn on 'Open on your phone' in /orchestra:create settings.", text)
            self.assertIn("This computer: run /orchestra:info open (the app's mod did not answer)",
                          phone.info(data, None))
            (data / "settings.json").write_text('{"app.phone_access": true}')
            text = phone.info(data, None)
            self.assertIn(":8377", text)
            self.assertIn("Code: " + phone.secret(data)["code"], text)

    def test_the_addresses_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            self.assertEqual(phone.addresses(data), {"home": "", "away": ""})
            (data / "settings.json").write_text('{"app.phone_access": true}')
            made = phone.addresses(data)
            self.assertEqual(made, {"home": f"http://{phone.names()[0]}:8377", "away": ""})
            run = subprocess.run([sys.executable, str(ROOT / "scripts" / "orchestra.py"), "--data", tmp,
                                  "phone-addresses"], capture_output=True, text=True)
            self.assertEqual(json.loads(run.stdout), made)
            self.assertNotIn(phone.secret(data)["code"], run.stdout)

    def test_the_address_is_in_lowercase(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "settings.json").write_text('{"app.phone_access": true}')
            with mock.patch.object(phone, "names", lambda: ["Example-Mac.local"]):
                self.assertEqual(phone.addresses(Path(tmp))["home"], "http://example-mac.local:8377")

    def test_five_wrong_codes_lock_it(self):
        now = [0.0]
        a = phone.Attempts(clock=lambda: now[0])
        self.assertEqual([a.check("0", "123456") for _ in range(5)], ["wrong"] * 5)
        self.assertEqual(a.check("123456", "123456"), "locked")
        now[0] = 301
        self.assertEqual(a.check("123456", "123456"), "ok")

    def test_the_secret_is_kept_and_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = phone.secret(Path(tmp))
            self.assertEqual(first, phone.secret(Path(tmp)))
            self.assertRegex(first["code"], r"^\d{6}$")
            self.assertEqual((Path(tmp) / phone.FILE).stat().st_mode & 0o777, 0o600)


class PhoneServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.port = free_port()
        (self.data / "settings.json").write_text(json.dumps({"app.phone_access": True, "app.phone_port": self.port}))
        self.proc = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "page_server.py"), "--data", str(self.data),
                                      "--idle", "1", "--port", str(free_port())], stdout=subprocess.PIPE, text=True)
        self.proc.stdout.readline()
        self.host = f"{phone.names()[0]}:{self.port}"
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

    def tearDown(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()

    def call(self, method, path, body=None, host=None, cookie=None, key=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        headers = {"Host": host or self.host}
        if cookie:
            headers["Cookie"] = cookie
            if key:
                headers["X-Token"] = phone.page_key(self.data)  # what the signed-in page sends
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        out = (r.status, r.read().decode(), r.getheader("Set-Cookie"))
        c.close()
        return out

    def test_signs_in_by_code_and_only_reads(self):
        self.assertIn('action="/signin"', self.call("GET", "/")[1])
        self.assertEqual(self.call("GET", "/api/home")[0], 403)
        code = phone.secret(self.data)["code"]
        wrong = f"{(int(code) + 1) % 10**6:06d}"
        self.assertEqual(self.call("POST", "/signin", f"code={wrong}")[0], 403)
        status, page, cookie = self.call("POST", "/signin", f"code={code}")
        self.assertEqual(status, 200)
        self.assertIn(f'content="{phone.page_key(self.data)}"', page)
        cookie = cookie.split(";")[0]
        status, body, _ = self.call("GET", "/api/home", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIsNone(json.loads(body)["phone"])
        self.assertNotIn(code, body)
        self.assertEqual(self.call("GET", "/api/home", cookie=cookie, key=False)[0], 403)  # the cookie alone
        self.assertIn('action="/signin"', self.call("GET", "/signin", cookie=cookie)[1])
        self.assertIn('content=""', self.call("GET", "/", cookie=cookie)[1])
        save = json.dumps({"scope": "user", "set": {"enabled": "off"}})
        self.assertEqual(self.call("POST", "/api/settings", save, cookie=cookie)[0], 403)
        self.assertEqual(self.call("GET", "/api/home", cookie=cookie, host="evil.example:80")[0], 403)

    def test_plan_limits_need_the_sign_in_like_every_other_page(self):
        self.assertEqual(self.call("GET", "/api/plan-limits")[0], 403)
        code = phone.secret(self.data)["code"]
        cookie = self.call("POST", "/signin", f"code={code}")[2].split(";")[0]
        status, body, _ = self.call("GET", "/api/plan-limits", cookie=cookie)
        self.assertEqual((status, json.loads(body)), (200, {"available": False}))
        self.assertEqual(self.call("GET", "/api/plan-limits", cookie=cookie, host="evil.example:80")[0], 403)

    def test_stays_up_while_it_is_on(self):
        time.sleep(3)
        self.assertIsNone(self.proc.poll())


if __name__ == "__main__":
    unittest.main()
