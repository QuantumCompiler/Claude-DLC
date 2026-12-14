import http.client
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / 'scripts' / 'page_server.py'


class SettingsPageServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / 'data'
        self.project = Path(self.tmp.name) / 'project'
        self.project.mkdir()
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(self.data), '--project', str(self.project),
                                      '--idle', '3'], stdout=subprocess.PIPE, text=True)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token, self.url = info['port'], info['token'], info['url']

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()

    def call(self, method, path, body=None, token=True, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {'Host': host or f'127.0.0.1:{self.port}', 'Content-Type': 'application/json'}
        if token:
            headers['X-Token'] = self.token
        c.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if r.getheader('Content-Type', '').startswith('application/json') else data.decode())

    def row(self, described, key):
        return next(r for r in described['settings'] if r['key'] == key)

    def test_page_needs_the_token_and_a_local_host(self):
        status, page = self.call('GET', f'/?t={self.token}', token=False)
        self.assertEqual(status, 200)
        self.assertIn('<title>Orchestra</title>', page)
        self.assertIn(f'content="{self.token}"', page)
        self.assertEqual(self.call('GET', '/api/settings', token=False)[0], 403)
        self.assertEqual(self.call('GET', '/api/settings', host='evil.example:80')[0], 403)

    def test_saves_each_scope_through_the_settings_checks(self):
        status, d = self.call('POST', '/api/settings', {'scope': 'user', 'set': {'gate.read_min_bytes': '80000', 'roles.draft': 'Composer'}})
        self.assertEqual(status, 200)
        self.assertEqual(self.row(d, 'gate.read_min_bytes')['value'], 80000)
        self.assertEqual(json.loads((self.data / 'settings.json').read_text()), {'gate.read_min_bytes': 80000, 'roles.draft': 'Composer'})
        status, d = self.call('POST', '/api/settings', {'scope': 'project', 'set': {'digest.enabled': 'off'}})
        self.assertEqual(self.row(d, 'digest.enabled')['value'], False)
        self.assertTrue((self.project / '.claude' / 'orchestra.json').is_file())
        before = (self.data / 'settings.json').read_text()
        status, err = self.call('POST', '/api/settings', {'scope': 'user', 'set': {'gate.read_min_bytes': 'lots', 'roles.draft': 'X'}})
        self.assertEqual(status, 400)
        self.assertIn('whole number', err['error'])
        self.assertEqual((self.data / 'settings.json').read_text(), before)  # all or nothing
        status, err = self.call('POST', '/api/settings', {'scope': 'user', 'set': {'playbook.draft_model': 'x'}})
        self.assertEqual(status, 400)
        status, d = self.call('POST', '/api/settings', {'scope': 'user', 'set': {}, 'reset': ['roles.draft']})
        self.assertEqual(self.row(d, 'roles.draft')['user'], None)
        self.assertEqual(self.call('POST', '/api/settings', {'scope': 'everyone', 'set': {}})[0], 400)

    def test_read_only_pages_need_the_token(self):
        for path in ('/api/home', '/api/runs', '/api/costs', '/api/measurements', '/api/activity'):
            self.assertEqual(self.call('GET', path, token=False)[0], 403, path)
            self.assertEqual(self.call('GET', path)[0], 200, path)
        self.assertEqual(self.call('GET', '/api/run?session=..&run=x')[0], 404)
        self.assertEqual(self.call('GET', '/api/nothing')[0], 404)

    def test_exits_once_the_page_stops_checking_in(self):
        self.assertEqual(self.call('GET', '/api/ping')[0], 200)
        self.proc.wait(timeout=15)
        self.assertEqual(self.proc.returncode, 0)


if __name__ == '__main__':
    unittest.main()
