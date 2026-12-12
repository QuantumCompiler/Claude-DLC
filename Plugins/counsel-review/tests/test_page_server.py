import http.client
import os
import tempfile
import json
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / 'scripts' / 'page_server.py'


class CreatorServerTest(unittest.TestCase):
    def setUp(self):
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--idle', '3'], stdout=subprocess.PIPE, text=True)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token, self.url = info['port'], info['token'], info['url']

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()

    def call(self, method, path, body=None, token=True, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=40)
        headers = {'Host': host or f'127.0.0.1:{self.port}', 'Content-Type': 'application/json'}
        if token:
            headers['X-Token'] = self.token
        c.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if r.getheader('Content-Type', '').startswith('application/json') else data.decode())

    def test_page_needs_the_token_and_a_local_host(self):
        self.assertTrue(self.url.startswith(f'http://127.0.0.1:{self.port}/?t='))
        status, page = self.call('GET', f'/?t={self.token}', token=False)
        self.assertEqual(status, 200)
        self.assertIn(f'content="{self.token}"', page)
        self.assertEqual(self.call('GET', '/', token=False)[0], 403)
        self.assertEqual(self.call('GET', '/api/state?since=0', host='evil.example:80')[0], 403)
        self.assertEqual(self.call('GET', f'/?t={self.token}', token=False, host=f'localhost:{self.port}')[0], 200)

    def test_state_flows_to_the_page_and_events_to_the_mod(self):
        got = {}
        t = threading.Thread(target=lambda: got.update(page=self.call('GET', '/api/state?since=0')[1]))
        t.start()
        time.sleep(0.2)
        self.assertEqual(self.call('POST', '/mod/state', {'lines': [{'who': 'creator', 'text': 'Hi'}]})[1], {'version': 1})
        t.join(5)
        self.assertEqual(got['page'], {'version': 1, 'state': {'lines': [{'who': 'creator', 'text': 'Hi'}]}})
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'say', 'text': 'New routine'})[0], 200)
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'pick', 'picked': ['bugs']})[0], 200)
        self.assertEqual(self.call('GET', '/mod/events?wait=1')[1],
                         {'events': [{'kind': 'say', 'text': 'New routine'}, {'kind': 'pick', 'picked': ['bugs']}]})
        self.assertEqual(self.call('GET', '/mod/events?wait=0.2')[1], {'events': []})
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'rm -rf'})[0], 400)

    def test_exits_once_the_mod_stops_asking(self):
        self.call('GET', '/mod/events?wait=0.1')
        self.proc.wait(timeout=15)
        self.assertEqual(self.proc.returncode, 0)



class SettingsPageTest(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.TemporaryDirectory()
        env = {**os.environ, 'CLAUDE_PLUGIN_DATA': self.data.name}
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--kind', 'settings', '--idle', '3'],
                                     stdout=subprocess.PIPE, text=True, env=env)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token = info['port'], info['token']

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.data.cleanup()

    call = CreatorServerTest.call

    def test_serves_the_settings_page(self):
        status, page = self.call('GET', f'/?t={self.token}', token=False)
        self.assertEqual(status, 200)
        self.assertIn('counsel-review: settings', page)

    def test_reads_and_saves_through_the_settings_checks(self):
        status, d = self.call('GET', '/api/settings')
        self.assertEqual(status, 200)
        self.assertEqual({r['key'] for r in d['settings']} >= {'mode', 'output', 'hunter_model'}, True)
        status, d = self.call('POST', '/api/settings', {'set': {'output': 'md', 'skills_off': 'bugs'}, 'reset': []})
        self.assertEqual(status, 200)
        self.assertEqual(next(r for r in d['settings'] if r['key'] == 'output')['value'], 'md')
        self.assertFalse(next(k for k in d['skills'] if k['name'] == 'bugs')['on'])
        text = (Path(self.data.name) / 'settings.toml').read_text()
        self.assertIn('output = "md"', text)
        status, err = self.call('POST', '/api/settings', {'set': {'output': 'fax', 'mode': 'peer'}, 'reset': []})
        self.assertEqual(status, 400)
        self.assertIn('output', err['error'])
        self.assertEqual((Path(self.data.name) / 'settings.toml').read_text(), text)  # all or nothing
        status, d = self.call('POST', '/api/settings', {'set': {}, 'reset': ['output']})
        self.assertEqual(next(r for r in d['settings'] if r['key'] == 'output')['value'], 'session')
        self.assertEqual(self.call('POST', '/api/settings', {'set': {'output': 3}})[0], 400)

    def test_stays_up_while_the_page_pings_and_exits_after(self):
        for _ in range(3):
            time.sleep(1.5)
            self.assertEqual(self.call('GET', '/api/ping')[0], 200)
        self.proc.wait(timeout=15)
        self.assertEqual(self.proc.returncode, 0)


if __name__ == '__main__':
    unittest.main()
