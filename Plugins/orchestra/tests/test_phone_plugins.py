"""The other plugins on the phone: their pages and named reads after sign-in, and nothing else.

The server is a real one, with the plugins beside Orchestra in this checkout, a hub, a config folder, a home and a
data folder of its own, and test ports."""
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from orchestra_core import phone, phone_plugins, project_key as pkey  # noqa: E402

os.environ['ORCHESTRA_TAILSCALE'] = 'off'  # these tests, and the server they start, never run the client

APPS = ('atelier', 'compass', 'foundry')  # those with an app; Charter has a page Orchestra draws


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class RulesTest(unittest.TestCase):
    def test_only_named_routes(self):
        for rest in ('', 'custom.css', 'assets/a.js', 'api/listing', 'api/item'):
            self.assertTrue(phone_plugins.listed('atelier', rest), rest)
        for rest in ('api', 'api/', 'api/listing/', 'api/Listing', 'api/%6cisting', 'api/new', 'index.html', 'srv/hello',
                     'assets/../index.html', 'assets/%2e%2e/x', 'assets/%00', 'assets/a%0ab.js'):
            self.assertFalse(phone_plugins.listed('atelier', rest), rest)
        for name in ('charter', 'demo', ''):
            self.assertFalse(phone_plugins.listed(name, ''), name)
            self.assertFalse(phone_plugins.listed(name, 'api/projects'), name)

    def test_foundry_reads_no_more_than_its_own_phone(self):
        source = (ROOT.parent / 'foundry' / 'scripts' / 'counsel_core' / 'phone.py').read_text()
        block = source.split('READS = frozenset({', 1)[1].split('})', 1)[0]
        own = {route.lstrip('/') for route in re.findall(r"'(/api/[^']+)'", block)}
        self.assertLessEqual(phone_plugins.READS['foundry'], own)

    def test_folders_are_taken_out(self):
        value = {'project': '/srv/work/shop', 'problems': ['/srv/work/shop/docs: cannot be read'],
                 'other': 'in /Users/someone/notes.md', 'near': '/srv/work/shop-two',
                 'link': 'https://example.com/home/page', 'n': 3}
        self.assertEqual(phone_plugins.clean(value, [('/srv/work/shop', 'shop')]),
                         {'project': 'shop', 'problems': ['shop/docs: cannot be read'], 'other': 'in notes.md',
                          'near': 'shop-two', 'link': 'https://example.com/home/page', 'n': 3})

    def test_any_other_path_reads_as_its_last_name(self):
        home = str(Path.home())
        cases = {
            f'{home}/Elsewhere/Client Name/spec.md': 'spec.md',
            f'open {home}/Elsewhere/plan.md now': 'open plan.md now',
            f'{home.lower()}/elsewhere/code': 'code',
            '~/Elsewhere/Client Name/spec.md': 'spec.md',
            '/Volumes/My Drive/Client Name/plan.md': 'plan.md',
            '/Users/someone/My Stuff/a b': 'a b',
            "/Users/someone/Ann's Files/a.md": 'a.md',
            '/Users/someone/Elsewhere/': 'Elsewhere',
            'see /Library/Application Support/Thing/x.json': 'see x.json',
            '/etc/thing/hosts': 'hosts',
            '/Applications/Some App.app': 'Some App.app',
            'file:///Users/someone/Elsewhere/x.txt': 'x.txt',
            f'file://{home}/Elsewhere/x.txt': 'x.txt',
            f'vscode://file{home}/Elsewhere/x.txt': 'x.txt',
            'in -Users-someone-Elsewhere-shop': 'in shop',
            '?at=%2FUsers%2Fsomeone%2FElsewhere%2Fx': '?at=x',
            'shop is at /srv/work/shop.': 'shop is at shop.',
        }
        for given, said in cases.items():
            self.assertEqual(phone_plugins.clean(given, [('/srv/work/shop', 'shop')]), said, given)
        self.assertEqual(phone_plugins.clean({'path': '/nowhere listed/Client: A/x.md', 'attach': ['/q/r']}, []),
                         {'path': 'x.md', 'attach': ['r']})

    def test_ordinary_text_is_left_as_it_is(self):
        for text in ('and/or', 'read/write and input/output', 'docs/specs/a.md', './tmp/a', '/api/listing',
                     'GET /users/42/items', 'https://example.com/Users/a/b', 'group%2Fproject', 'a / b', '~5 minutes'):
            self.assertEqual(phone_plugins.clean(text, []), text, text)

    def test_an_answer_is_json_or_nothing(self):
        self.assertIsNone(phone_plugins.answer('foundry', 'api/review', 'image/png', b'x', []))
        self.assertIsNone(phone_plugins.answer('foundry', 'api/review', 'application/json', b'{', []))
        out = phone_plugins.answer('foundry', 'api/settings', 'application/json',
                                   json.dumps({'phone': {'code': '000000'}, 'remote': False}).encode(), [])
        self.assertEqual(json.loads(out), {'phone': None, 'remote': True})


class PhonePluginsServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        config, self.hub, self.data = base / 'config', base / 'hub', base / 'data'
        self.project = base / 'shop'
        for folder in (config, self.hub, self.data, self.project):
            folder.mkdir()
        self.identity = pkey.identify(self.project)
        for plugin in ('orchestra', *APPS, 'charter'):
            pkey.register(self.hub, plugin, self.identity)
        self.port = free_port()
        (self.data / 'settings.json').write_text(json.dumps({'app.phone_access': True, 'app.phone_port': self.port}))
        env = {**os.environ, 'CLAUDE_CONFIG_DIR': str(config), 'CLAUDE_HUB_DIR': str(self.hub), 'HOME': str(base)}
        self.proc = subprocess.Popen([sys.executable, str(ROOT / 'scripts' / 'page_server.py'), '--data', str(self.data),
                                      '--idle', '1', '--port', str(free_port())], stdout=subprocess.PIPE, text=True,
                                     env=env)
        self.proc.stdout.readline()
        self.host = f'{phone.names()[0]}:{self.port}'
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

    def tearDown(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        for name in APPS:  # the plugins' servers these tests started
            record = self.hub / f'{name}.json'
            if record.exists():
                try:
                    os.kill(json.loads(record.read_text())['pid'], signal.SIGKILL)
                except (OSError, ValueError, KeyError):
                    pass
        self.tmp.cleanup()

    def call(self, method, path, body=None, cookie=None, token=None, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=40)
        headers = {'Host': host or self.host}
        if cookie:
            headers['Cookie'] = cookie
        if token:
            headers['X-Token'] = token
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        out = r.status, r.read().decode('utf-8', 'replace'), r.getheader('Set-Cookie')
        c.close()
        return out

    def sign_in(self):
        """(cookie, the page's key, the frames' key)."""
        status, _, cookie = self.call('POST', '/signin', f"code={phone.secret(self.data)['code']}")
        self.assertEqual(status, 200)
        cookie, key = cookie.split(';')[0], phone.page_key(self.data)
        hub = json.loads(self.call('GET', '/api/hub', cookie=cookie, token=key)[1])
        return cookie, key, hub['frame']

    def test_nothing_loads_before_sign_in(self):
        key = phone.page_key(self.data)
        for name in APPS:
            for rest in ('', 'api/projects', 'assets/x.js', 'custom.css'):
                self.assertEqual(self.call('GET', f'/p/{name}/{rest}')[0], 403, (name, rest))
                self.assertEqual(self.call('GET', f'/p/{name}/{rest}', token=key)[0], 403, (name, rest))
        self.assertFalse(any((self.hub / f'{name}.json').exists() for name in APPS))

    def test_the_four_are_listed_in_the_macs_order_and_their_pages_load(self):
        cookie, key, frame = self.sign_in()
        status, body, _ = self.call('GET', '/api/hub', cookie=cookie, token=key)
        hub = json.loads(body)
        self.assertEqual([p['id'] for p in hub['plugins']], ['atelier', 'charter', 'compass', 'foundry'])
        self.assertTrue(hub['plugins'][1]['note'])
        for name in APPS:
            status, page, _ = self.call('GET', f'/p/{name}/?t={frame}', cookie=cookie)
            self.assertEqual(status, 200, name)
            self.assertIn(frame, page)
            self.assertNotIn(key, page)
            for asset in re.findall(r'(?:src|href)="(?:\./|/)?(assets/[^"]+)"', page):
                self.assertEqual(self.call('GET', f'/p/{name}/{asset}', cookie=cookie)[0], 200, asset)
            status, body, _ = self.call('GET', f'/p/{name}/api/projects', cookie=cookie, token=frame)
            self.assertEqual(status, 200, (name, body))
            self.assertEqual(self.call('GET', f'/p/{name}/api/projects', token=frame)[0], 403, name)  # no cookie
        self.assertEqual(self.call('GET', f'/api/hub?t={frame}', cookie=cookie)[0], 403)

    def test_no_folder_of_a_project_is_in_an_answer(self):
        cookie, _, frame = self.sign_in()
        base = str(self.project.parent)
        for name in ('atelier', 'compass'):
            status, body, _ = self.call('GET', f"/p/{name}/api/listing?project={self.identity['key']}",
                                        cookie=cookie, token=frame)
            self.assertEqual(status, 200, (name, body))
            self.assertNotIn(base, body, name)

    def test_charters_page_data_names_no_folder(self):
        cookie, key, _ = self.sign_in()
        status, body, _ = self.call('GET', f"/api/plugin?id=charter&project={self.identity['key']}", cookie=cookie,
                                    token=key)
        self.assertIn(status, (200, 404), body)  # Charter has no drawn page today
        self.assertNotIn(str(self.project.parent), body)

    def test_foundrys_settings_say_no_code(self):
        cookie, _, frame = self.sign_in()
        status, body, _ = self.call('GET', '/p/foundry/api/settings', cookie=cookie, token=frame)
        self.assertEqual(status, 200, body)
        said = json.loads(body)
        self.assertEqual((said['phone'], said['remote']), (None, True))

    def test_each_kind_of_write_is_refused(self):
        cookie, key, frame = self.sign_in()
        routes = {'atelier': ('api/listing', 'srv/handover'), 'compass': ('api/item', 'srv/handover'),
                  'charter': ('api/x',),
                  'foundry': ('api/event', 'api/settings', 'api/tokens', 'api/triage', 'api/review/delete',
                              'api/implementation/start', 'api/manage/save', 'api/store/install', 'api/app/update',
                              'mod/state', 'srv/handover')}
        for name, rests in routes.items():
            for rest in rests:
                for token in (frame, key):
                    status, body, _ = self.call('POST', f'/p/{name}/{rest}', '{}', cookie=cookie, token=token)
                    self.assertEqual((status, json.loads(body)['error']), (403, phone_plugins.READ_ONLY), (name, rest))
            for method in ('PUT', 'DELETE', 'PATCH'):
                self.assertEqual(self.call(method, f'/p/{name}/api/x', cookie=cookie, token=frame)[0], 501, method)
        self.assertFalse(any((self.hub / f'{name}.json').exists() for name in APPS))

    def test_an_unlisted_route_is_refused(self):
        cookie, _, frame = self.sign_in()
        routes = {'atelier': ('api/new', 'srv/hello', 'index.html', 'assets/%00'), 'compass': ('api/new', 'srv/whoami'),
                  'charter': ('', 'api/projects'), 'demo': ('', 'api/projects'),
                  'foundry': ('api/state', 'api/ping', 'api/tokens', 'api/link','api/folders', 'api/repo', 'api/phone/qr', 'api/pr', 'api/inbox',
                              'api/auto', 'api/store', 'api/store/update', 'api/qa/runs', 'mod/events', 'srv/whoami')}
        for name, rests in routes.items():
            for rest in rests:
                self.assertEqual(self.call('GET', f'/p/{name}/{rest}', cookie=cookie, token=frame)[0], 404, (name, rest))
        self.assertFalse(any((self.hub / f'{name}.json').exists() for name in APPS))

    def test_an_unknown_host_is_refused(self):
        cookie, key, frame = self.sign_in()
        for path in ('/api/hub', '/p/atelier/', f'/p/foundry/?t={frame}', '/p/compass/api/projects'):
            self.assertEqual(self.call('GET', path, cookie=cookie, token=key, host='other.example:80')[0], 403, path)


if __name__ == '__main__':
    unittest.main()
