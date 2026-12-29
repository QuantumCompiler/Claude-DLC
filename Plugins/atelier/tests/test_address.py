"""The app's short, lasting address: the one-time link, the kept port and key, and which server answers there.

Every test uses its own data folder and a free port; the app's own port is only asked of a preview, which refuses."""
import http.client
import json
import os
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
import address  # noqa: E402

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
        self.assertEqual((address.FILE, made['port'], address.HOME), ('app.json', 47831, '/atelier'))
        self.assertGreaterEqual(len(made['token']), 24)
        self.assertEqual(address.app_address(self.data), made)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_a_port_given_is_kept(self):
        first = address.app_address(self.data)
        self.assertEqual(address.app_address(self.data, 5000), {**first, 'port': 5000})
        self.assertEqual(address.app_address(self.data)['port'], 5000)
        with self.assertRaises(ValueError):
            address.app_address(self.data, 80)

    def test_a_damaged_file_is_made_again_keeping_a_valid_port(self):
        self.data.mkdir()
        for text, port in (('{not json', 47831), ('[]', 47831), ('{"port": 5001, "token": "short", "v": 1}', 5001),
                           ('{"port": 80, "token": 7}', 47831)):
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
        self.base = Path(tmp.name)
        self.data = self.base / 'data'
        self.site = self.base / 'index.html'
        self.site.write_text(PAGE)
        self.lasting = free_port()

    def serve(self, *extra, port=True, data=True):
        env = {**os.environ, 'CLAUDE_HUB_DIR': str(self.base / 'hub'), 'CLAUDE_CONFIG_DIR': str(self.base / 'config')}
        env.pop('CLAUDE_PLUGIN_DATA', None)
        proc = subprocess.Popen([sys.executable, str(SERVER), '--page', str(self.site),
                                 *(['--data', str(self.data)] if data else []),
                                 *(['--port', str(self.lasting)] if port else []), *extra], env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(proc.stderr.close)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc, json.loads(proc.stdout.readline())

    def key(self) -> str:
        return json.loads((self.data / address.FILE).read_text())['token']

    def test_the_link_opens_the_page_once_and_the_key_is_in_no_address(self):
        proc, info = self.serve()
        port, token = info['port'], self.key()
        self.assertEqual(sorted(info), ['fixed', 'home', 'pid', 'port', 'url'])
        self.assertEqual((port, info['fixed'], info['pid']), (self.lasting, True, proc.pid))
        self.assertEqual(info['home'], f'http://127.0.0.1:{port}/atelier')
        self.assertNotIn(token, json.dumps(info))
        link = info['url'][info['url'].index('/?k='):]
        status, headers, page = get(port, link)
        self.assertEqual(status, 200)
        self.assertIn(f'name="token" content="{token}"', page)
        self.assertIn('name="keep" content="1"', page)
        self.assertNotIn('set-cookie', headers)
        for used in (link, '/', '/?k=nothing', f'/?t={token}'):
            status, headers, body = get(port, used)
            self.assertEqual((status, headers['location'], headers['cache-control']),
                             (302, '/atelier', 'no-store'), used)
            self.assertNotIn(token, body)
        proc.kill()
        out, err = proc.communicate()
        self.assertNotIn(token, out + err)  # nothing after the first line, and no log line, carries it

    def test_an_expired_pass_opens_nothing(self):
        _, info = self.serve()
        port, token = info['port'], self.key()
        old = f'{int(time.time()) - 1}.abc'
        status, headers, _ = get(port, f"/?k={old}.{address.proof(token, 'link', old, port)}")
        self.assertEqual((status, headers['location']), (302, '/atelier'))

    def test_without_the_key_the_short_address_gives_nothing_away(self):
        _, info = self.serve()
        port, token = info['port'], self.key()
        for path in ('/atelier', f'/atelier?t={token}'):  # an old link's key is not handed back either
            status, _, page = get(port, path)
            self.assertEqual(status, 200)
            self.assertIn('name="token" content=""', page)
            self.assertIn('name="keep" content=""', page)
            self.assertNotIn(token, page)
        self.assertEqual(get(port, '/api/projects')[0], 403)
        self.assertEqual(get(port, '/api/projects', {'X-Token': token})[0], 200)
        link = info['url'][info['url'].index('/?k='):]
        for path in ('/', '/atelier', link, '/srv/hello?n=1', '/srv/whoami'):
            self.assertEqual(get(port, path, host='evil.example:80')[0], 403, path)
        self.assertEqual(get(port, '/srv/handover', host='evil.example:80', method='POST')[0], 403)
        self.assertEqual(get(port, '/srv/whoami')[0], 403)
        self.assertEqual(get(port, '/srv/handover', method='POST')[0], 403)
        for path in ('/', '/atelier', '/api/projects'):
            self.assertEqual(get(port, path, {'X-Token': token}, method='POST')[0], 405, path)
        self.assertEqual(get(port, '/srv/handover', method='PUT')[0], 405)
        self.assertIn(token, get(port, link)[2])  # the wrong Host did not use it up

    def test_a_handover_needs_a_proof_and_each_nonce_works_once(self):
        proc, info = self.serve()
        port, token = info['port'], self.key()

        def headers(path, key=token, role='client'):
            nonce = json.loads(get(port, '/srv/hello?n=mine')[2])['nonce']
            return {'X-Nonce': nonce, 'X-Proof': address.proof(key, role, nonce, port, path)}
        for bad in (headers('/srv/whoami'), headers('/srv/handover', key='x' * 32),
                    headers('/srv/handover', role='server')):
            self.assertEqual(get(port, '/srv/handover', bad, method='POST')[0], 403)
        self.assertIsNone(proc.poll())
        once = headers('/srv/whoami')
        self.assertEqual(get(port, '/srv/whoami', once)[0], 200)
        self.assertEqual(get(port, '/srv/whoami', once)[0], 403)
        self.assertEqual(get(port, '/srv/handover', headers('/srv/handover'), method='POST')[0], 200)
        proc.wait(timeout=10)

    def test_the_key_outlives_the_server(self):
        proc, first = self.serve()
        token = self.key()
        proc.kill()
        proc.wait()
        _, second = self.serve(port=False)
        self.assertEqual((second['port'], self.key()), (first['port'], token))
        self.assertEqual(get(second['port'], '/api/projects', {'X-Token': token})[0], 200)
        self.assertEqual((self.data / address.FILE).stat().st_mode & 0o777, 0o600)

    def test_without_data_the_folder_is_under_the_claude_folder(self):
        self.serve(data=False)
        self.assertTrue((self.base / 'config/plugins/data/atelier-atelier-local' / address.FILE).is_file())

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
        self.assertNotIn(self.key(), heard[0])

    def test_the_same_sessions_server_is_handed_the_port(self):
        first, one = self.serve('--owner', 'a')
        _, two = self.serve('--owner', 'a')
        self.assertEqual((two['port'], two['fixed']), (one['port'], True))
        first.wait(timeout=10)

    def test_another_session_takes_it_only_from_a_server_nobody_looks_at(self):
        first, one = self.serve('--owner', 'a')
        _, two = self.serve('--owner', 'b')  # just started: not 30 seconds gone
        self.assertFalse(two['fixed'])
        self.assertNotEqual(two['port'], one['port'])
        self.assertIsNone(first.poll())
        _, three = self.serve('--owner', 'c', '--gone', '0')
        self.assertEqual((three['port'], three['fixed']), (one['port'], True))
        first.wait(timeout=10)

    def test_a_pages_ping_keeps_its_server_from_being_taken(self):
        first, one = self.serve('--owner', 'a')
        port, token = one['port'], self.key()
        self.assertEqual(get(port, '/api/ping')[0], 403)
        self.assertEqual(get(port, '/api/ping', {'X-Token': 'x' * 32})[0], 403)
        time.sleep(3.5)  # past the second server's --gone
        status, _, body = get(port, '/api/ping', {'X-Token': token})
        self.assertEqual((status, json.loads(body)), (200, {'ok': True, 'pid': first.pid}))
        _, two = self.serve('--owner', 'b', '--gone', '3')
        self.assertFalse(two['fixed'])
        self.assertIsNone(first.poll())

    def test_a_preview_has_its_own_key_and_keeps_off_the_lasting_port(self):
        _, info = self.serve('--preview', '0')
        self.assertNotEqual(info['port'], self.lasting)
        self.assertFalse((self.data / address.FILE).exists())
        kept = address.app_address(self.data, self.lasting)
        _, info = self.serve('--preview', '0')
        self.assertNotEqual(info['token'], kept['token'])
        for path in ('/', '/atelier'):
            status, _, page = get(info['port'], path)
            self.assertEqual(status, 200, path)
            self.assertIn(f'name="token" content="{info["token"]}"', page)
            self.assertIn('name="keep" content=""', page)  # a preview's key is not kept
        self.assertEqual(address.app_address(self.data), kept)
        proc, refused = self.serve('--preview', '47831', port=False)
        self.assertIn('error', refused)
        self.assertEqual(proc.wait(timeout=10), 1)

    def test_the_hubs_server_makes_no_app_json(self):
        _, info = self.serve('--hub')
        self.assertFalse((self.data / address.FILE).exists())
        self.assertFalse((self.base / 'config').exists())
        self.assertEqual(info['url'], f'http://127.0.0.1:{info["port"]}/?t={info["token"]}')
        self.assertIn('name="keep" content=""', get(info['port'], f'/?t={info["token"]}')[2])
        self.assertEqual(sorted(json.loads(get(info['port'], '/srv/hello?n=a')[2])), ['proof'])
        self.assertEqual(get(info['port'], '/srv/handover', method='POST')[0], 405)


if __name__ == '__main__':
    unittest.main()
