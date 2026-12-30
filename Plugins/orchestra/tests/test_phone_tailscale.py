"""The phone's page by this Mac's Tailscale names (orchestra_core/tailnet.py), the QR code of the address and the home
screen picture. The client is a fake one and every name is made up."""

import base64
import http.client
import json
import os
import struct
import sys
import unittest
import zlib
from unittest import mock

import test_autonomous_page as base  # puts scripts/ on the path; the module, so its tests are not run again here
from orchestra_core import home_icon, mobile, phone, qr, tailnet

NAME = "my-mac.example-tail.ts.net"
ADDRESS = "100.101.102.103"


def status(name=NAME + ".", ips=(ADDRESS, "fd7a:115c:a1e0::1"), state="Running", magic=True):
    return json.dumps({"BackendState": state, "Self": {"DNSName": name, "TailscaleIPs": list(ips)},
                       "CurrentTailnet": {"MagicDNSEnabled": magic},
                       "Peer": {"x": {"DNSName": "other-mac.example-tail.ts.net.", "TailscaleIPs": ["100.101.102.104"]}}})


class TailCase(base.PageCase):
    serve = base.Routes.serve
    call = base.Routes.call

    def setUp(self):
        super().setUp()
        self.fake = self.base / "tailscale"
        self.says(status())
        for patch in (mock.patch.dict(os.environ, {"ORCHESTRA_TAILSCALE": ""}),
                      mock.patch.object(tailnet, "_command", lambda: str(self.fake))):
            patch.start()
            self.addCleanup(patch.stop)
        tailnet.forget()
        self.addCleanup(tailnet.forget)
        self.save(**{"app.phone_access": "on"})

    def says(self, text, before=""):
        self.fake.write_text(f"#!{sys.executable}\nimport sys, time\n{before}\nsys.stdout.write({text!r})\n")
        self.fake.chmod(0o700)
        tailnet.forget()

    def reads(self, port, host):
        headers = {"Host": f"{host}:{port}", "Cookie": f"orchestra={phone.sign_in_cookie(self.data)}",
                   "X-Token": phone.page_key(self.data)}
        return self.call(port, "GET", "/api/autonomous", headers=headers)[0]

    def raw(self, port, host, path):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        connection.request("GET", path, headers={"Host": f"{host}:{port}"})
        answer = connection.getresponse()
        out = answer.status, answer.read()
        connection.close()
        return out


class Hosts(TailCase):
    def test_each_of_this_macs_names_is_answered(self):
        port = self.serve(hosts=["phone.test"])
        for host in ("phone.test", NAME, "my-mac", ADDRESS):
            self.assertEqual(self.reads(port, host), 200, host)

    def test_no_other_name_is_answered(self):
        port = self.serve(hosts=["phone.test"])
        for host in (f"{NAME}.example.test", "other-mac.example-tail.ts.net", "my-mac.other-tail.ts.net",
                     "other-mac", "100.101.102.104", "x" + NAME, "fd7a:115c:a1e0::1"):
            self.assertEqual(self.reads(port, host), 403, host)

    def test_an_old_name_or_address_stops_being_answered(self):
        with mock.patch.object(tailnet, "TTL_S", 0):
            port = self.serve(hosts=["phone.test"])
            self.assertEqual(self.reads(port, ADDRESS), 200)
            self.says(status(name="renamed.example-tail.ts.net.", ips=["100.99.1.2"]))
            self.assertEqual([self.reads(port, h) for h in (ADDRESS, NAME, "100.99.1.2")], [403, 403, 200])

    def test_the_client_is_not_run_for_every_request(self):
        with mock.patch.object(tailnet, "_ask", wraps=tailnet._ask) as asked:
            port = self.serve(hosts=["phone.test"])
            for _ in range(3):
                self.reads(port, NAME)
        self.assertEqual(asked.call_count, 1)

    def test_a_client_that_gives_no_status_changes_nothing(self):
        port = self.serve(hosts=["phone.test"])
        cases = {"signed out": (status(state="NeedsLogin"), ""), "stopped": (status(state="Stopped"), ""),
                 "failing": (status(), "sys.stdout.write('x'); sys.exit(1)"), "garbled": ("{nonsense", ""),
                 "hung": (status(), "time.sleep(30)")}
        with mock.patch.object(tailnet, "TIMEOUT_S", 1.0):
            for label, (text, before) in cases.items():
                self.says(text, before)
                self.assertEqual((self.reads(port, NAME), self.reads(port, "phone.test")), (403, 200), label)
        with mock.patch.object(tailnet, "_command", lambda: None):
            tailnet.forget()
            self.assertEqual((self.reads(port, NAME), self.reads(port, "phone.test")), (403, 200))

    def test_with_phone_access_off_the_client_is_not_run(self):
        self.save(**{"app.phone_access": "off"})
        with mock.patch.object(tailnet, "_ask") as asked:
            self.assertEqual(phone.anywhere(self.data), [])
            self.assertEqual(phone.anywhere_url(self.data, 8377), "")
        asked.assert_not_called()

    def test_only_well_formed_values_are_taken(self):
        found = tailnet.parse(status(name="not a name.", ips=["192.168.1.5", "8.8.8.8", "nonsense", 5]))
        self.assertEqual(found, {"hosts": [], "address": ""})
        self.assertEqual(tailnet.parse(status(magic=False)), {"hosts": [ADDRESS], "address": ADDRESS})
        for text in ("", "[]", "null", '{"BackendState": "Running", "Self": null}'):
            self.assertEqual(tailnet.parse(text)["hosts"], [], text)


class Run(unittest.TestCase):
    def test_the_client_is_taken_from_its_usual_places_only(self):
        with mock.patch.object(tailnet, "PLACES", (sys.executable,)):
            self.assertEqual(tailnet._command(), sys.executable)
        with mock.patch.object(tailnet, "PLACES", ("/nowhere/tailscale",)), \
                mock.patch.dict(os.environ, {"PATH": os.path.dirname(sys.executable)}):
            self.assertIsNone(tailnet._command())

    def test_the_client_gets_a_small_environment(self):
        with mock.patch.dict(os.environ, {"HOME": "/home/sample", "SAMPLE_VALUE": "x"}):
            given = tailnet._environment()
        self.assertEqual(set(given), {"HOME", "PATH", "TAILSCALE_BE_CLI"})
        self.assertEqual(given["HOME"], "/home/sample")


class Shown(TailCase):
    def test_the_computers_home_shows_the_address_and_its_code_picture(self):
        with mock.patch.object(phone, "names", lambda: ["my-mac.local"]), \
                mock.patch.object(qr, "data_url", return_value="data:picture") as drawn:
            port = self.serve()
            card = self.call(port, "GET", "/api/home")[1]["phone"]
        self.assertEqual(card["anywhere"], f"http://{NAME}:8377")
        self.assertEqual(card["qr"], "data:picture")
        drawn.assert_called_once_with(f"http://{NAME}:8377")  # the address alone

    def test_the_commands_name_the_address(self):
        with mock.patch.object(phone, "names", lambda: ["my-mac.local"]):
            self.assertIn(f"Phone (anywhere, Tailscale): http://{NAME}:8377", phone.info(self.data, None))
            self.assertIn(f"http://{NAME}:8377", mobile.summary(self.data)["phone"]["addresses"])
            self.says("{}")
            self.assertIn(phone.ANYWHERE_HOW, phone.info(self.data, None))

    def test_the_home_screen_picture_needs_no_sign_in_and_nothing_else_opens(self):
        port = self.serve(hosts=["phone.test"])
        for host in ("phone.test", NAME):
            status_code, body = self.raw(port, host, "/apple-touch-icon.png")
            self.assertEqual((status_code, body), (200, home_icon.png()), host)
        self.assertEqual(self.raw(port, "other.example.test", "/apple-touch-icon.png")[0], 403)
        self.assertEqual(self.raw(port, NAME, "/api/home")[0], 403)
        self.assertIn(b'rel="apple-touch-icon"', self.raw(port, NAME, "/")[1])

    def test_the_picture_is_a_png(self):
        data = home_icon.png()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", data[16:24]), (180, 180))
        start = data.index(b"IDAT")
        length = struct.unpack(">I", data[start - 4:start])[0]
        self.assertEqual(len(zlib.decompress(data[start + 4:start + 4 + length])), 180 * (1 + 180 * 3))


class Code(unittest.TestCase):
    """Against published examples of ISO/IEC 18004."""

    def test_error_correction(self):
        annex = [0x10, 0x20, 0x0C, 0x56, 0x61, 0x80] + [0xEC, 0x11] * 5
        self.assertEqual(qr.reed_solomon(annex, 10), [0xA5, 0x24, 0xD4, 0xC1, 0xED, 0x36, 0xC7, 0x87, 0x2C, 0x55])
        hello = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
        self.assertEqual(qr.reed_solomon(hello, 10), [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])

    def test_format_and_version_words(self):
        words = ["101010000010010", "101000100100101", "101111001111100", "101101101001011", "100010111111001",
                 "100000011001110", "100111110010111", "100101010100000"]
        self.assertEqual([format(qr.format_bits(mask), "015b") for mask in range(8)], words)
        self.assertEqual(qr.version_bits(7), 0x07C94)

    def test_where_the_bits_go(self):
        annex = [0x10, 0x20, 0x0C, 0x56, 0x61, 0x80] + [0xEC, 0x11] * 5
        modules, _ = qr.layout(1, annex + qr.reed_solomon(annex, 10))

        def read(places):
            return int("".join("1" if modules[y][x] else "0" for x, y in places), 2)

        def up(bottom):
            return [(x, y) for y in range(bottom, bottom - 4, -1) for x in (20, 19)]

        self.assertEqual([read(up(20)), read(up(16)), read(up(12))], annex[:3])
        self.assertEqual(read([(x, y) for y in range(9, 13) for x in (18, 17)]), annex[3])  # the next pair goes down

    def test_the_fixed_patterns(self):
        modules = qr.encode("http://my-mac.example-tail.ts.net:8377")
        size = len(modules)
        self.assertEqual((size - 17) % 4, 0)
        finder = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
        for left, top in ((0, 0), (size - 7, 0), (0, size - 7)):
            self.assertEqual(["".join("1" if c else "0" for c in row[left:left + 7]) for row in modules[top:top + 7]],
                             finder)
        self.assertEqual([modules[6][x] for x in range(8, size - 8)], [x % 2 == 0 for x in range(8, size - 8)])
        self.assertTrue(modules[size - 8][8])

    def test_the_picture_and_its_limit(self):
        url = qr.data_url("http://my-mac.local:8377")
        svg = base64.b64decode(url.split(",", 1)[1]).decode()
        self.assertIn('fill="#fff"', svg)
        self.assertEqual(len(qr.encode("x" * 213)), 57)
        with self.assertRaises(ValueError):
            qr.encode("x" * 214)


if __name__ == "__main__":
    unittest.main()
