"""The app's short, lasting address: the one-time link, the kept port and key, and which server answers there.

Every test uses its own data folder and a free port, never the app's own."""
import http.client
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from orchestra_core import address, servers  # noqa: E402

SERVER = ROOT / 'scripts' / 'page_server.py'
PAGE = '<!doctype html><head><meta name="token" content="__TOKEN__"><meta name="keep" content="__KEEP__"></head>'


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def get(port, path, headers=None, host=None, method='GET'):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    c.request(method, path, headers={'Host': host or f'127.0.0.1:{port}', **(headers or {})})
    r = c.getresponse()
    out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode()
    c.close()
    return out


class AddressFileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / 'data'
        self.file = self.data / address.FILE

    def test_is_made_once_and_readable_by_you_only(self):
        made = address.app_address(self.data)
        self.assertEqual(made['port'], 47830)
        self.assertGreaterEqual(len(made['token']), 24)
        self.assertEqual(address.app_address(self.data), made)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertIn(47830, servers.RESERVED)

    def test_a_port_given_is_kept(self):
        first = address.app_address(self.data)
        self.assertEqual(address.app_address(self.data, 5000), {**first, 'port': 5000})
        self.assertEqual(address.app_address(self.data)['port'], 5000)
        with self.assertRaises(ValueError):
            address.app_address(self.data, 80)

    def test_a_damaged_file_is_made_again_keeping_a_valid_port(self):
        self.data.mkdir()
        for text, port in (('{not json', 47830), ('[]', 47830), ('{"port": 5001, "token": "short", "v": 1}', 5001),
                           ('{"port": 80, "token": 7}', 47830)):
            self.file.write_text(text)
            made = address.app_address(self.data)
            self.assertEqual(made['port'], port, text)
            self.assertGreaterEqual(len(made['token']), 24, text)
            self.assertEqual(json.loads(self.file.read_text()), made)
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_a_pass_works_once_and_only_for_a_while(self):
        token, used = 'k' * 32, set()
        url = address.link_url(5000, token)
        self.assertNotIn(token, url)
        given = url.partition('?k=')[2]
        self.assertFalse(address.link_ok(given, 5001, token, used))  # another port's
        self.assertFalse(address.link_ok(given, 5000, 'x' * 32, used))
        self.assertTrue(address.link_ok(given, 5000, token, used))
        self.assertFalse(address.link_ok(given, 5000, token, used))  # used
        old = f'{int(time.time()) - 1}.abc'
        self.assertFalse(address.link_ok(f"{old}.{address.proof(token, 'link', old, 5000)}", 5000, token, set()))
        for bad in ('', '.', 'x.y.z', f'²{given}'):
            self.assertFalse(address.link_ok(bad, 5000, token, set()), bad)


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.data = base / 'data'
        self.site = base / 'index.html'
        self.site.write_text(PAGE)
        self.lasting = free_port()

    def serve(self, *extra, port=True):
        proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(self.data), '--page', str(self.site),
                                 *(['--port', str(self.lasting)] if port else []), *extra],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(proc.stderr.close)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc, json.loads(proc.stdout.readline())

    def test_the_link_opens_the_page_once_and_the_key_is_in_no_address(self):
        proc, info = self.serve()
        port, token = info['port'], info['token']
        self.assertEqual((port, info['fixed']), (self.lasting, True))
        self.assertEqual(info['home'], f'http://127.0.0.1:{port}/orchestra')
        for url in (info['url'], info['home']):
            self.assertNotIn(token, url)
        link = info['url'][info['url'].index('/?k='):]
        status, headers, page = get(port, link)
        self.assertEqual(status, 200)
        self.assertIn(f'name="token" content="{token}"', page)
        self.assertIn('name="keep" content="1"', page)
        self.assertNotIn('set-cookie', headers)
        for used in (link, '/', '/?k=nothing', f'/?t={token}'):
            status, headers, body = get(port, used)
            self.assertEqual((status, headers['location']), (302, '/orchestra'), used)
            self.assertNotIn(token, body)
        proc.kill()
        out, err = proc.communicate()
        self.assertNotIn(token, out + err)  # nothing after the first line, and no log line, carries it
        log = self.data / 'logs' / 'page-server.log'
        self.assertNotIn(token, log.read_text() if log.is_file() else '')

    def test_without_the_key_the_short_address_gives_nothing_away(self):
        _, info = self.serve()
        port, token = info['port'], info['token']
        for path in ('/orchestra', f'/orchestra?t={token}'):  # an old link's key is not handed back either
            status, _, page = get(port, path)
            self.assertEqual(status, 200)
            self.assertIn('name="token" content=""', page)
            self.assertNotIn(token, page)
        for path in ('/api/link', '/api/settings', '/api/hub'):
            self.assertEqual(get(port, path)[0], 403, path)
        for path in ('/', '/orchestra', '/srv/hello?n=1'):
            self.assertEqual(get(port, path, host='evil.example:80')[0], 403, path)
        link = info['url'][info['url'].index('/?k='):]
        self.assertEqual(get(port, link, host='evil.example:80')[0], 403)
        self.assertEqual(get(port, '/srv/whoami')[0], 403)
        self.assertEqual(get(port, '/srv/handover', method='POST')[0], 403)
        status, _, body = get(port, '/api/link', {'X-Token': token})
        self.assertEqual(status, 200)
        self.assertNotIn(token, body)

    def test_the_key_outlives_the_server(self):
        proc, first = self.serve()
        proc.kill()
        proc.wait()
        _, second = self.serve(port=False)
        self.assertEqual((second['port'], second['token']), (self.lasting, first['token']))

    def test_a_port_held_by_something_else_is_never_sent_the_key(self):
        heard = []

        class Other(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                heard.append(f'{self.command} {self.path} {self.headers}')
                self.send_response(200)
                self.send_header('Content-Length', '30')
                self.end_headers()
                self.wfile.write(b'{"proof": "x", "nonce": "abc"}')
            do_POST = do_GET

        other = ThreadingHTTPServer(('127.0.0.1', self.lasting), Other)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        _, info = self.serve('--owner', 'a', '--gone', '0')
        self.assertFalse(info['fixed'])
        self.assertNotEqual(info['port'], self.lasting)
        self.assertEqual(len(heard), 1)
        self.assertNotIn(info['token'], heard[0])

    def test_the_same_sessions_server_is_handed_the_port(self):
        first, one = self.serve('--owner', 'a')
        _, two = self.serve('--owner', 'a')
        self.assertEqual((two['port'], two['fixed']), (one['port'], True))
        first.wait(timeout=10)

    def test_another_session_takes_it_only_from_a_server_nobody_looks_at(self):
        first, one = self.serve('--owner', 'a')
        _, two = self.serve('--owner', 'b')  # just asked for: not 30 seconds gone
        self.assertFalse(two['fixed'])
        self.assertNotEqual(two['port'], one['port'])
        self.assertIsNone(first.poll())
        _, three = self.serve('--owner', 'c', '--gone', '0')
        self.assertEqual((three['port'], three['fixed']), (one['port'], True))
        first.wait(timeout=10)

    def test_a_sessions_server_at_the_short_address_does_not_stop_for_idleness(self):
        held, _ = self.serve('--owner', 'a', '--idle', '1')
        other, info = self.serve('--owner', 'b', '--idle', '1')
        self.assertFalse(info['fixed'])
        other.wait(timeout=15)
        self.assertIsNone(held.poll())

    def test_a_preview_has_its_own_key_and_keeps_off_the_lasting_port(self):
        _, info = self.serve('--preview', '0')
        self.assertNotEqual(info['port'], self.lasting)
        self.assertEqual(info['url'], info['home'])
        self.assertFalse((self.data / address.FILE).exists())
        kept = address.app_address(self.data, self.lasting)
        _, info = self.serve('--preview', '0')
        self.assertNotEqual(info['token'], kept['token'])
        status, _, page = get(info['port'], '/orchestra')
        self.assertEqual(status, 200)
        self.assertIn(f'content="{info["token"]}"', page)
        self.assertIn('name="keep" content=""', page)  # a preview's key is not kept
        self.assertEqual(get(info['port'], '/')[1]['location'], '/orchestra')
        _, refused = self.serve('--preview', '47830', port=False)
        self.assertIn('error', refused)


if __name__ == '__main__':
    unittest.main()
