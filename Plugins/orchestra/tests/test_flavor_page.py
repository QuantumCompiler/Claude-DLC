import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / 'scripts' / 'page_server.py'
sys.path.insert(0, str(ROOT / 'scripts'))

from orchestra_core import flavor  # noqa: E402


class FlavorPageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / 'data'
        project = Path(self.tmp.name) / 'project'
        project.mkdir()
        site = Path(self.tmp.name) / 'site'
        site.mkdir()
        (site / 'index.html').write_text('<html><meta name="token" content="__TOKEN__"></html>')
        with socket.socket() as s:  # a free port, never the app's own
            s.bind(('127.0.0.1', 0))
            port = str(s.getsockname()[1])
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(self.data), '--project', str(project),
                                      '--page', str(site / 'index.html'), '--idle', '3', '--port', port],
                                     stdout=subprocess.PIPE, text=True)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token = info['port'], info['token']

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()

    def call(self, method, path, body=None, token=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {'Host': f'127.0.0.1:{self.port}', 'Content-Type': 'application/json'}
        if token:
            headers['X-Token'] = self.token
        c.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data)

    def post(self, action, body):
        return self.call('POST', f'/api/flavor/{action}', body)

    def test_an_empty_flavor_reads_as_empty(self):
        status, state = self.call('GET', '/api/flavor')
        self.assertEqual(status, 200)
        self.assertEqual((state['scope'], state['categories'], state['suggestions'], state['digest'], state['chars']),
                         ('global', [], [], '', 0))
        self.assertEqual(state['settings'], {'flavor.enabled': True, 'flavor.max_chars': 600})
        self.assertIsInstance(state['projects'], list)
        self.assertFalse(state['remote'])

    def test_needs_the_token(self):
        self.assertEqual(self.call('GET', '/api/flavor', token=False)[0], 403)
        self.assertEqual(self.call('POST', '/api/flavor/add', {'category': 'ui', 'text': 'x'}, token=False)[0], 403)

    def test_add_edit_and_delete_go_through_the_store(self):
        status, state = self.post('add', {'category': 'UI', 'text': 'Keep it compact.', 'strength': 'rule'})
        self.assertEqual(status, 200)
        (cat,) = state['categories']
        self.assertEqual((cat['category'], cat['label']), ('ui', 'UI'))
        entry = cat['entries'][0]
        self.assertEqual((entry['text'], entry['strength'], entry['inherited']), ('Keep it compact.', 'rule', False))
        self.assertIn('[rule] Keep it compact.', state['digest'])
        self.assertEqual(state['chars'], len(state['digest']))
        self.assertEqual(flavor.entries(self.data)[0]['id'], entry['id'])

        status, state = self.post('edit', {'id': entry['id'], 'text': 'Keep it very compact.', 'strength': 'lean'})
        self.assertEqual(state['categories'][0]['entries'][0]['text'], 'Keep it very compact.')
        status, state = self.post('delete', {'id': entry['id']})
        self.assertEqual((status, state['categories']), (200, []))

    def test_bad_input_is_refused_in_plain_words(self):
        for action, body, words in (
                ('add', {'category': 'ui', 'text': ''}, 'empty'),
                ('add', {'category': 'ui', 'text': 'x' * 401}, '400'),
                ('add', {'category': 'ui', 'text': 'x', 'strength': 'loud'}, 'strength'),
                ('add', {'category': 'ui'}, 'text'),
                ('add', {'scope': '../x', 'category': 'ui', 'text': 'x'}, 'project key'),
                ('edit', {'id': 'f-none', 'text': 'x'}, 'no entry'),
                ('delete', {'id': 'f-none'}, 'no entry'),
                ('accept', {'id': 's-none'}, 'no pending suggestion'),
                ('dismiss', {'id': 's-none'}, 'no pending suggestion'),
                ('override', {'scope': 'global', 'id': 'f-none'}, 'only a project'),
                ('override', {'scope': 'demo', 'id': 'f-none'}, 'no global entry'),
        ):
            status, answer = self.post(action, body)
            self.assertEqual(status, 400, (action, body))
            self.assertIn(words, answer['error'])
        self.assertEqual(self.post('nothing', {})[0], 404)
        self.assertEqual(self.call('GET', '/api/flavor?scope=../x')[0], 400)

    def test_a_project_overrides_and_switches_off_global_entries(self):
        a = flavor.add(self.data, 'global', 'ui', 'Compact.', 'rule')
        b = flavor.add(self.data, 'global', 'process', 'Small PRs.')
        status, state = self.call('GET', '/api/flavor?scope=demo')
        inherited = {e['id']: e for c in state['categories'] for e in c['entries']}
        self.assertTrue(all(e['inherited'] for e in inherited.values()))
        self.assertEqual(set(inherited), {a['id'], b['id']})

        status, state = self.post('override', {'scope': 'demo', 'id': a['id'], 'text': 'Roomy.'})
        self.assertEqual(status, 200)
        status, state = self.post('switch-off', {'scope': 'demo', 'id': b['id']})
        rows = {e['id']: e for c in state['categories'] for e in c['entries']}
        self.assertEqual(len(rows), 2)  # the two global entries are replaced by the project's two
        self.assertFalse(any(e['inherited'] for e in rows.values()))
        off = next(e for e in rows.values() if e['overrides'] == b['id'])
        self.assertEqual((off['text'], off['overrides_text']), ('', 'Small PRs.'))
        self.assertIn('Roomy.', state['digest'])
        self.assertNotIn('Small PRs.', state['digest'])
        self.assertIn('Compact.', self.call('GET', '/api/flavor')[1]['digest'])  # global is untouched

        status, state = self.post('delete', {'scope': 'demo', 'id': off['id']})  # restoring it
        self.assertIn('Small PRs.', state['digest'])

    def test_suggestions_are_listed_accepted_with_edits_and_dismissed(self):
        keep, _ = flavor.suggest(self.data, 'global', 'ui', 'Dense tables.', evidence='asked twice')
        drop, _ = flavor.suggest(self.data, 'global', 'process', 'Ask first.')
        flavor.suggest(self.data, 'global', 'process', 'Ask first.')
        status, state = self.call('GET', '/api/flavor')
        self.assertEqual({x['id']: x['count'] for x in state['suggestions']}, {keep['id']: 1, drop['id']: 2})
        self.assertEqual(state['categories'], [])

        status, state = self.post('accept', {'id': keep['id'], 'text': 'Dense tables, please.', 'strength': 'rule'})
        self.assertEqual(status, 200)
        entry = state['categories'][0]['entries'][0]
        self.assertEqual((entry['text'], entry['strength'], entry['evidence']), ('Dense tables, please.', 'rule', 'asked twice'))
        self.assertEqual([x['id'] for x in state['suggestions']], [drop['id']])

        status, state = self.post('dismiss', {'id': drop['id']})
        self.assertEqual((status, state['suggestions']), (200, []))
        self.assertEqual(self.post('accept', {'id': drop['id']})[0], 400)

    def test_the_digest_follows_the_character_limit(self):
        flavor.add(self.data, 'global', 'ui', 'Compact.', 'rule')
        status, state = self.call('GET', '/api/flavor')
        self.assertLessEqual(state['chars'], state['settings']['flavor.max_chars'])

    def test_the_phone_reads_but_never_writes(self):
        from orchestra_core import phone
        flavor.add(self.data, 'global', 'ui', 'Compact.')
        port_box = [0]
        handler = __import__('page_server').make_handler('t', 'page', port_box, self.data, None, [0.0], ['127.0.0.1'], phone.Attempts())
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        port_box[0] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            headers = {'Host': f'127.0.0.1:{port_box[0]}', 'Cookie': f"orchestra={phone.secret(self.data)['cookie']}",
                       'X-Token': phone.page_key(self.data)}

            def call(method, path, body=None):
                c = http.client.HTTPConnection('127.0.0.1', port_box[0], timeout=20)
                c.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
                r = c.getresponse()
                data = r.read()
                c.close()
                return r.status, json.loads(data)

            status, state = call('GET', '/api/flavor')
            self.assertEqual((status, state['remote']), (200, True))
            for action, body in (('add', {'category': 'ui', 'text': 'x'}), ('delete', {'id': 'f-1'}), ('dismiss', {'id': 's-1'})):
                self.assertEqual(call('POST', f'/api/flavor/{action}', body)[0], 403)
            self.assertEqual(len(flavor.entries(self.data)), 1)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
