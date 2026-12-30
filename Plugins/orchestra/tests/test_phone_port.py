"""The phone's port goes to the newest running version. Real servers on test ports and a test data folder."""

import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import address, phone, phone_port  # noqa: E402

OLDER, NEWER = "9.1.0", "9.10.0"  # compared as numbers, not as text


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Versions(unittest.TestCase):
    def test_as_numbers(self):
        self.assertGreater(phone_port.version_of(NEWER), phone_port.version_of(OLDER))
        for bad in ("", "1.x", None, 3):
            self.assertEqual(phone_port.version_of(bad), ())
        self.assertTrue(phone_port.version_of(phone_port.own_version()))


class Listener:
    def __init__(self, taken=False):
        self.server, self.taken = None, taken

    def update(self, on, port, make_server):
        if on and not self.taken:
            self.server = port
        return on

    def close(self):
        self.server = None


class Rules(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.asked, self.answers = [], {}

    def keeper(self, version, taken=False):
        def ask(port, token, path, method="GET"):
            self.asked.append((port, path))
            return self.answers.get(path)

        return phone_port.Keeper(self.data, "t", version, 1111, Listener(taken), None, ask=ask)

    def note(self, name, version):
        (self.data / name).write_text(json.dumps({"version": version, "port": 2222}))

    def test_equal_versions_leave_each_other_alone(self):
        self.note(phone_port.HOLDER, OLDER)
        keeper = self.keeper(OLDER, taken=True)
        keeper.update(True, 3333)
        self.assertEqual(self.asked, [])
        self.assertFalse(keeper.release(OLDER))

    def test_it_stands_back_while_a_newer_one_answers(self):
        self.note(phone_port.NEWEST, NEWER)
        self.answers[phone_port.ASK] = {"version": NEWER}
        keeper = self.keeper(OLDER)
        keeper.update(True, 3333)
        self.assertIsNone(keeper.listener.server)

    def test_a_newer_note_nobody_answers_for_is_replaced(self):
        self.note(phone_port.NEWEST, NEWER)
        keeper = self.keeper(OLDER)
        keeper.update(True, 3333)
        self.assertEqual(keeper.listener.server, 3333)
        self.assertEqual(json.loads((self.data / phone_port.NEWEST).read_text())["version"], OLDER)

    def test_a_deeply_nested_note_or_answer_reads_as_none(self):
        deep = "[" * 100000
        (self.data / phone_port.NEWEST).write_text(deep)
        self.assertEqual(self.keeper(OLDER)._read(phone_port.NEWEST), ((), 0))
        opener = mock.Mock()
        opener.open.side_effect = lambda *a, **k: io.BytesIO(deep[:60000].encode())
        with mock.patch.object(address.urllib.request, "build_opener", return_value=opener):
            self.assertIsNone(address.ask(1111, "t", phone_port.ASK))

    def test_a_question_that_takes_too_long_is_given_up(self):
        done = threading.Event()
        self.addCleanup(done.set)
        keeper = phone_port.Keeper(self.data, "t", OLDER, 1111, Listener(), None,
                                   ask=lambda *a: done.wait(30) and None)
        self.note(phone_port.NEWEST, NEWER)
        with mock.patch.object(phone_port, "DEADLINE_S", 0.2):
            began = time.monotonic()
            keeper.update(True, 3333)
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(keeper.listener.server, 3333)

    def test_after_giving_it_up_it_does_not_open_at_once(self):
        keeper = self.keeper(OLDER)
        keeper.update(True, 3333)
        self.assertTrue(keeper.release(NEWER))
        keeper.update(True, 3333)
        self.assertIsNone(keeper.listener.server)


class TwoServers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.data = self.temp / "data"
        self.data.mkdir()
        self.port, self.lasting = free_port(), free_port()
        self.setting(True)
        self.host = f"{phone.names()[0]}:{self.port}"

    def setting(self, on):
        (self.data / "settings.json").write_text(json.dumps({"app.phone_access": on, "app.phone_port": self.port}))

    def start(self, version, mark):
        """A copy of the plugin that says it is `version`, serving a page that says `mark`; its loopback port."""
        root = self.temp / mark
        shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns("app", "tests", "node_modules", "__pycache__"))
        file = root / ".claude-plugin" / "plugin.json"
        file.write_text(json.dumps({**json.loads(file.read_text()), "version": version}))
        page = root / "page.html"
        page.write_text(f"<html><head></head><body>{mark} __TOKEN__ __KEEP__</body></html>")
        proc = subprocess.Popen(
            [sys.executable, str(root / "scripts" / "page_server.py"), "--data", str(self.data), "--page", str(page),
             "--port", str(self.lasting), "--gone", "600", "--idle", "600"],
            stdout=subprocess.PIPE, text=True, env={**os.environ, "ORCHESTRA_TAILSCALE": "off"})

        def stop():
            proc.kill()
            proc.wait()
            proc.stdout.close()

        self.addCleanup(stop)
        return json.loads(proc.stdout.readline())["port"]

    def call(self, port, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request(method, path, body=body, headers=headers or {})
            r = c.getresponse()
            return r.status, r.read().decode(), r.getheader("Set-Cookie")
        finally:
            c.close()

    def served_by(self, cookie):
        """Which server's page the signed-in phone gets; None when nothing answers."""
        try:
            status, page, _ = self.call(self.port, "GET", "/", headers={"Host": self.host, "Cookie": cookie})
        except (OSError, http.client.HTTPException):
            return None
        return next((mark for mark in ("older", "newer") if status == 200 and mark in page), None)

    def wait_for(self, found, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if found():
                return True
            time.sleep(0.2)
        return False

    def listening(self):
        return phone.listening(self.port)

    def sign_in(self):
        self.assertTrue(self.wait_for(self.listening))
        code = phone.secret(self.data)["code"]
        status, _, cookie = self.call(self.port, "POST", "/signin", f"code={code}", {"Host": self.host})
        self.assertEqual(status, 200)
        return cookie.split(";")[0]

    def test_the_newer_one_gets_the_port_and_the_sign_in_is_kept(self):
        old = self.start(OLDER, "older")
        cookie = self.sign_in()
        self.assertEqual(self.served_by(cookie), "older")
        self.start(NEWER, "newer")
        self.assertTrue(self.wait_for(lambda: self.served_by(cookie) == "newer"))
        time.sleep(11)  # two of the older one's turns
        self.assertEqual(self.served_by(cookie), "newer")
        self.assertEqual(self.call(old, "GET", "/api/ping")[0], 403)  # the older server still serves

    def test_an_older_one_never_takes_it(self):
        self.start(NEWER, "newer")
        cookie = self.sign_in()
        self.start(OLDER, "older")
        time.sleep(11)
        self.assertEqual(self.served_by(cookie), "newer")

    def test_without_proof_nothing_changes(self):
        old = self.start(OLDER, "older")
        cookie = self.sign_in()
        for headers in ({}, {"X-Nonce": "1", "X-Proof": "2"}):
            self.assertEqual(self.call(old, "POST", phone_port.RELEASE + "99.0.0", "{}", headers)[0], 403)
        self.assertEqual(self.served_by(cookie), "older")

    def test_with_phone_access_off_it_closes_everywhere(self):
        self.start(OLDER, "older")
        self.sign_in()
        self.start(NEWER, "newer")
        self.setting(False)
        self.assertTrue(self.wait_for(lambda: not self.listening()))
        time.sleep(6)
        self.assertFalse(self.listening())


if __name__ == "__main__":
    unittest.main()
