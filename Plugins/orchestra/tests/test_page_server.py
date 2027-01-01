import http.client
import json
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / 'scripts' / 'page_server.py'
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import confirm_yes  # noqa: E402
from orchestra_core import confirm, settings as cfg  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class SettingsPageServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / 'data'
        self.project = Path(self.tmp.name) / 'project'
        self.project.mkdir()
        site = Path(self.tmp.name) / 'site'  # a small page and asset folder, in place of the built app
        (site / 'assets').mkdir(parents=True)
        (site / 'index.html').write_text('<!doctype html><head><title>Orchestra</title><meta name="token" content="__TOKEN__">'
                                         '<script type="module" src="./assets/x.js"></script></head><body></body>')
        (site / 'assets' / 'x.js').write_text('export {}')
        (site / 'x').write_text('outside the assets folder')
        self.lasting = free_port()  # never the app's own port
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(self.data), '--project', str(self.project),
                                      '--page', str(site / 'index.html'), '--idle', '3', '--port', str(self.lasting)],
                                     stdout=subprocess.PIPE, text=True)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token = info['port'], info['token']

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

    def fetch(self, path, token=False):
        """Status and headers of a GET, with the body."""
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {'Host': f'127.0.0.1:{self.port}'}
        if token:
            headers['X-Token'] = self.token
        c.request('GET', path, headers=headers)
        r = c.getresponse()
        data = r.read()
        out = (r.status, {k.lower(): v for k, v in r.getheaders()}, data.decode())
        c.close()
        return out

    def linked(self) -> str:
        """The path of a fresh link that opens the page once."""
        url = self.call('GET', '/api/link')[1]['url']
        return url[url.index('/?k='):]

    def row(self, described, key):
        return next(r for r in described['settings'] if r['key'] == key)

    def test_open_artifact_refuses_anything_but_an_artifact_address(self):
        for url in ['https://evil.example/artifact/abcdefgh', 'http://claude.ai/artifact/abcdefgh',
                    'https://claude.ai/artifact/short', 'https://claude.ai/artifact/abcdefgh/x',
                    'https://claude.ai/artifact/abcdefgh?x=1', 'claude://claude.ai/artifact/abcdefgh', '', 5, None]:
            self.assertEqual(self.call('POST', '/api/open-artifact', {'url': url})[0], 400, url)
        self.assertEqual(self.call('POST', '/api/open-artifact', [])[0], 400)
        self.assertEqual(self.call('POST', '/api/open-artifact', {'url': 'https://claude.ai/artifact/abcdefgh'},
                                   token=False)[0], 403)

    def test_the_phone_is_not_told_of_a_waiting_standing_permission(self):
        described = {'settings': [{'key': 'conduct.merge_without_asking', 'pending': True, 'pending_value': 'on'},
                                  {'key': 'gates.mr.mode', 'pending': True, 'pending_value': 'off'}]}
        merge, gate = cfg.for_phone(described)['settings']
        self.assertEqual((merge['pending'], 'pending_value' in merge), (False, False))
        self.assertEqual((gate['pending'], gate['pending_value']), (True, 'off'))

    def test_gates_accept_refuses_bad_bodies_and_a_missing_token(self):
        for body in ([], {}, {'keys': []}, {'keys': 'x'}, {'keys': [1]}, {'keys': ['a'], 'revoke': 'yes'}):
            self.assertEqual(self.call('POST', '/api/gates/accept', body)[0], 400, body)
        self.assertEqual(self.call('POST', '/api/gates/accept', {'keys': ['a']}, token=False)[0], 403)

    def test_gates_accept_needs_a_project(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        site = Path(self.tmp.name) / 'site'
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(self.data),
                                      '--page', str(site / 'index.html'), '--idle', '3', '--port', str(self.lasting)],
                                     stdout=subprocess.PIPE, text=True)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token = info['port'], info['token']
        status, body = self.call('POST', '/api/gates/accept', {'keys': ['gates.destructive.mode']})
        self.assertEqual((status, body['error']), (400, 'no project'))

    def test_page_needs_the_token_and_a_local_host(self):
        status, page = self.call('GET', self.linked(), token=False)
        self.assertEqual(status, 200)
        self.assertIn('<title>Orchestra</title>', page)
        self.assertIn(f'content="{self.token}"', page)
        self.assertEqual(self.call('GET', '/api/settings', token=False)[0], 403)
        self.assertEqual(self.call('GET', '/api/settings', host='evil.example:80')[0], 403)

    def test_page_policy_allows_no_inline_script(self):
        status, headers, page = self.fetch(self.linked())
        self.assertEqual(status, 200)
        self.assertIn(f'content="{self.token}"', page)
        policy = headers['content-security-policy']
        script = next(p for p in policy.split(';') if p.strip().startswith('script-src'))
        self.assertEqual(script.strip(), "script-src 'self'")
        self.assertNotIn("'unsafe-inline'", script)
        self.assertIn("img-src 'self' data:", policy)

    def test_assets_need_no_token_but_only_plain_file_names(self):
        status, headers, body = self.fetch('/assets/x.js')
        self.assertEqual(status, 200)
        self.assertTrue(headers['content-type'].startswith('text/javascript'))
        self.assertEqual(headers['cache-control'], 'no-store')
        self.assertEqual(body, 'export {}')
        for path in ('/assets/../x', '/assets/a/b.js', '/assets/missing.js', '/assets/%2e%2e/x', '/assets/x.txt'):
            self.assertEqual(self.fetch(path)[0], 404, path)
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        c.request('GET', '/assets/x.js', headers={'Host': 'evil.example:80'})
        self.assertEqual(c.getresponse().status, 403)
        c.close()
        self.assertEqual(self.fetch('/api/home')[0], 403)

    def test_custom_css_is_linked_only_when_it_exists(self):
        self.assertEqual(self.fetch('/custom.css')[0], 404)
        self.assertNotIn('custom.css', self.fetch('/orchestra')[2])
        (self.data / 'ui').mkdir(parents=True)
        (self.data / 'ui' / 'custom.css').write_text(':root { --ink-accent: red }')
        (self.data / 'ui' / 'secret.txt').write_text('not for the page')
        status, headers, body = self.fetch('/custom.css')
        self.assertEqual(status, 200)
        self.assertTrue(headers['content-type'].startswith('text/css'))
        self.assertEqual(headers['cache-control'], 'no-store')
        self.assertEqual(body, ':root { --ink-accent: red }')
        page = self.fetch('/orchestra')[2]
        self.assertIn('<link rel="stylesheet" href="custom.css"></head>', page)
        self.assertLess(page.index('<script'), page.index('custom.css'))
        for path in ('/ui/custom.css', '/ui/secret.txt', '/secret.txt', '/custom.css/../ui/secret.txt'):
            status, _, body = self.fetch(path, token=True)
            self.assertEqual(status, 404, path)  # no other file of ui/ is served
            self.assertNotIn('not for the page', body)
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        c.request('GET', '/custom.css', headers={'Host': 'evil.example:80'})
        self.assertEqual(c.getresponse().status, 403)
        c.close()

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
        for path in ('/api/home', '/api/runs', '/api/costs', '/api/measurements', '/api/activity', '/api/plan-limits', '/api/models'):
            self.assertEqual(self.call('GET', path, token=False)[0], 403, path)
            self.assertEqual(self.call('GET', path)[0], 200, path)
        self.assertEqual(self.call('GET', '/api/run?session=..&run=x')[0], 404)
        self.assertEqual(self.call('GET', '/api/nothing')[0], 404)

    def write_gate_log(self, entries):
        (self.data / 'gates').mkdir(parents=True, exist_ok=True)
        (self.data / 'gates' / 'log.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in entries))

    def test_gate_log_is_empty_when_the_file_is_missing(self):
        self.assertEqual(self.call('GET', '/api/gates/log'), (200, {'entries': []}))
        self.assertEqual(self.call('GET', '/api/gates/log', token=False)[0], 403)

    def test_gate_log_is_newest_first_and_limited(self):
        self.write_gate_log([{'t': f'2026-12-19T10:00:{i:02d}Z', 'gate': 'config', 'action': 'ask', 'tool': 'Edit',
                              'subject': f's{i}', 'reason': 'r', 'session': 'abcdefghijkl', 'project': '/x'} for i in range(5)])
        status, d = self.call('GET', '/api/gates/log')
        self.assertEqual(status, 200)
        self.assertEqual([e['subject'] for e in d['entries']], ['s4', 's3', 's2', 's1', 's0'])
        self.assertEqual(d['entries'][0]['session'], 'abcdefgh')
        self.assertEqual(set(d['entries'][0]), {'t', 'gate', 'action', 'tool', 'subject', 'reason', 'session'})
        self.assertEqual([e['subject'] for e in self.call('GET', '/api/gates/log?limit=2')[1]['entries']], ['s4', 's3'])

    def test_gate_log_cuts_long_text(self):
        self.write_gate_log([{'t': 'x', 'gate': 'g', 'action': 'deny', 'tool': 'Bash', 'subject': 's' * 500, 'reason': 'r' * 500, 'session': 'q'}])
        e = self.call('GET', '/api/gates/log')[1]['entries'][0]
        self.assertEqual((len(e['subject']), len(e['reason'])), (200, 300))

    def test_yeses_are_listed_and_can_only_be_taken_back(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        from orchestra_core import approvals
        self.data.mkdir(parents=True, exist_ok=True)
        with approvals.locked(self.data) as (_, add):
            add({'kind': 'grant', 'id': '0123456789', 'scope': 'run', 'session': '', 'project': '', 'group': 'g',
                 'how': 'message', 'asked_in': 's'})
        got = self.call('GET', '/api/approvals')[1]['approvals']
        self.assertEqual([(y['call'], y['open']) for y in got], [('0123456789', True)])
        self.assertEqual(self.call('POST', '/api/approvals', {'id': 'x'})[0], 404)
        self.assertEqual(self.call('POST', '/api/approvals/withdraw', {'n': 'all'})[0], 400)
        after = self.call('POST', '/api/approvals/withdraw', {'n': got[0]['n']})[1]['approvals']
        self.assertFalse(after[0]['open'])

    def test_gate_log_is_refused_to_the_phone(self):
        import os
        import threading
        from http.server import ThreadingHTTPServer
        from unittest import mock
        sys.path.insert(0, str(ROOT / 'scripts'))
        import page_server
        from orchestra_core import phone
        data = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(data, ignore_errors=True))
        with mock.patch.dict(os.environ, {'CLAUDE_HUB_DIR': str(data / 'hub')}):
            port_box = [0]
            server = ThreadingHTTPServer(('127.0.0.1', 0), page_server.make_handler(
                't', 'page', port_box, data, None, [0.0], ['127.0.0.1'], phone.Attempts()))
            port_box[0] = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                conn = http.client.HTTPConnection('127.0.0.1', port_box[0])
                conn.request('GET', '/api/gates/log', headers={
                    'Host': f'127.0.0.1:{port_box[0]}', 'Cookie': f"orchestra={phone.secret(data)['cookie']}"})
                response = conn.getresponse()
                self.assertEqual(response.status, 403)
                self.assertIn('error', json.loads(response.read()))
            finally:
                server.shutdown()
                server.server_close()

    def test_plan_limits_are_read_from_the_snapshot_alone(self):
        self.assertEqual(self.call('GET', '/api/plan-limits'), (200, {'available': False}))
        self.data.mkdir(parents=True, exist_ok=True)
        soon = time.time() + 3600
        (self.data / 'plan-limits.json').write_text(json.dumps({
            'captured_at': time.time() - 120,
            'five_hour': {'used_percentage': 42, 'resets_at': soon},
            'seven_day': {'used_percentage': 17, 'resets_at': time.time() - 5}}))
        status, d = self.call('GET', '/api/plan-limits')
        self.assertEqual(status, 200)
        self.assertEqual(d['five_hour']['used_percentage'], 42)
        self.assertNotIn('seven_day', d)  # its window has reset
        self.assertGreaterEqual(d['age_seconds'], 120)
        self.assertTrue(d['fresh'])
        (self.data / 'plan-limits.json').write_text(json.dumps({
            'captured_at': time.time() - 3600, 'five_hour': {'used_percentage': 42, 'resets_at': soon}}))
        self.assertFalse(self.call('GET', '/api/plan-limits')[1]['fresh'])

    def test_display_unit_saves_and_is_refused_when_wrong(self):
        status, d = self.call('POST', '/api/settings', {'scope': 'user', 'set': {'display.unit': 'usage'}})
        self.assertEqual(status, 200)
        self.assertEqual(self.row(d, 'display.unit')['value'], 'usage')
        self.assertEqual(self.call('POST', '/api/settings', {'scope': 'user', 'set': {'display.unit': 'euros'}})[0], 400)

    def test_display_period_saves_and_is_refused_when_wrong(self):
        status, d = self.call('POST', '/api/settings', {'scope': 'user', 'set': {'display.period': 'hour'}})
        self.assertEqual(status, 200)
        self.assertEqual(self.row(d, 'display.period')['value'], 'hour')
        self.assertEqual(self.call('POST', '/api/settings', {'scope': 'user', 'set': {'display.period': 'week'}})[0], 400)

    def test_exits_once_the_page_stops_checking_in(self):
        self.assertEqual(self.call('GET', '/api/ping')[0], 200)
        self.proc.wait(timeout=15)
        self.assertEqual(self.proc.returncode, 0)


class GateRoutesTest(unittest.TestCase):
    """The Gates and Settings pages' saves that ask to be confirmed: the server runs in this process, so that the
    question can be patched. A server started as a program is never sent one."""

    call = SettingsPageServerTest.call
    row = SettingsPageServerTest.row

    def setUp(self):
        import threading
        from http.server import ThreadingHTTPServer
        import page_server
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / 'data'
        self.project = Path(tmp.name) / 'project'
        (self.project / '.claude').mkdir(parents=True)
        self.token = 'tok'
        port_box = [0]
        server = ThreadingHTTPServer(('127.0.0.1', 0),
                                     page_server.make_handler(self.token, '', port_box, self.data, self.project, [0.0]))
        server.daemon_threads = True
        self.port = port_box[0] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def project_file(self, values):
        (self.project / '.claude' / 'orchestra.json').write_text(json.dumps(values))

    def test_gates_accept_and_revoke(self):
        self.project_file({'gates.destructive.mode': 'warn'})
        status, d = self.call('GET', '/api/settings')
        self.assertTrue(self.row(d, 'gates.destructive.mode')['pending'])
        with confirm_yes.yes():
            status, d = self.call('POST', '/api/gates/accept', {'keys': ['gates.destructive.mode'], 'revoke': False})
        self.assertEqual(status, 200)
        r = self.row(d, 'gates.destructive.mode')
        self.assertFalse(r['pending'])
        self.assertEqual(r['value'], 'warn')
        with confirm_yes.yes() as ask:
            status, d = self.call('POST', '/api/gates/accept', {'keys': ['gates.destructive.mode'], 'revoke': True})
        ask.assert_not_called()
        self.assertEqual(status, 200)
        self.assertTrue(self.row(d, 'gates.destructive.mode')['pending'])
        self.assertEqual(self.call('POST', '/api/gates/accept', {'keys': ['gates.config.mode']})[0], 400)

    def test_without_a_yes_the_page_changes_nothing(self):
        self.project_file({'gates.destructive.mode': 'warn'})
        with mock.patch.object(confirm, 'ask', return_value=False):
            for path, body in (('/api/gates/accept', {'keys': ['gates.destructive.mode'], 'revoke': False}),
                               ('/api/settings', {'scope': 'user', 'set': {'gates.mr.mode': 'off'}})):
                status, answer = self.call('POST', path, body)
                self.assertEqual((status, answer['error']), (400, confirm.REFUSED), path)
            status, d = self.call('POST', '/api/settings', {'scope': 'user', 'set': {'gates.mr.mode': 'enforce'}})
        self.assertEqual((status, self.row(d, 'gates.mr.mode')['value']), (200, 'enforce'))
        self.assertTrue(self.row(d, 'gates.destructive.mode')['pending'])

    def test_a_confirmed_save_from_the_page_is_made(self):
        with confirm_yes.yes() as ask:
            status, d = self.call('POST', '/api/settings', {'scope': 'user', 'set': {'gates.mr.mode': 'off'}})
        ask.assert_called_once()
        self.assertEqual((status, self.row(d, 'gates.mr.mode')['value']), (200, 'off'))

    def test_a_standing_permission_is_shown_accepted_and_taken_back(self):
        keys = ['conduct.merge_without_asking', 'conduct.start_next_without_asking']
        self.project_file({key: True for key in keys})
        described = self.call('GET', '/api/settings')[1]
        for key in keys:
            row = self.row(described, key)
            self.assertEqual((row['pending'], row['pending_value'], row['value']), (True, 'on', False), key)
        body = {'keys': keys, 'revoke': False}
        self.assertEqual(self.call('POST', '/api/gates/accept', body, token=False)[0], 403)
        self.assertEqual(self.call('POST', '/api/gates/accept', body, host='evil.example:80')[0], 403)
        self.assertTrue(self.row(self.call('GET', '/api/settings')[1], keys[0])['pending'])
        with confirm_yes.yes():
            status, described = self.call('POST', '/api/gates/accept', body)
        self.assertEqual(status, 200)
        for key in keys:
            self.assertEqual((self.row(described, key)['pending'], self.row(described, key)['value']), (False, True), key)
        status, described = self.call('POST', '/api/gates/accept', {'keys': keys, 'revoke': True})
        self.assertEqual(status, 200)
        for key in keys:
            self.assertEqual((self.row(described, key)['pending'], self.row(described, key)['value']), (True, False), key)

    # Each setting a project can ask to loosen outside one gate's mode, and one gate: (key, your own value or None
    # for the default, the project's looser value).
    WAITING = (('enabled', None, False),
               ('nest.workflows', None, 'on'),
               ('nest.drafter_permission_mode', None, 'bypassPermissions'),
               ('playbook.max_usd', 5, 50),
               ('playbook.confirm_step_up', True, False),
               ('personas.owns_mode', None, 'off'),
               ('conduct.merge_without_asking', None, True),
               ('conduct.start_next_without_asking', None, True),
               ('gates.destructive.mode', None, 'warn'))

    def asks(self, key, own, looser):
        """The two settings files for one waiting value; returns your own file."""
        self.data.mkdir(parents=True, exist_ok=True)
        mine = self.data / cfg.USER_SETTINGS_NAME
        mine.write_text(json.dumps({} if own is None else {key: own}))
        self.project_file({key: looser})
        return mine

    def test_every_waiting_setting_is_marked_and_accepted_only_with_a_yes(self):
        for key, own, looser in self.WAITING:
            with self.subTest(key=key):
                mine = self.asks(key, own, looser)
                before = mine.read_bytes()
                self.assertTrue(self.row(self.call('GET', '/api/settings')[1], key)['pending'])
                body = {'keys': [key], 'revoke': False}
                with mock.patch.object(confirm, 'ask', return_value=False) as ask:
                    status, answer = self.call('POST', '/api/gates/accept', body)
                ask.assert_called_once()
                self.assertEqual((status, answer['error']), (400, confirm.REFUSED))
                self.assertEqual(mine.read_bytes(), before)
                with confirm_yes.yes() as ask:
                    status, described = self.call('POST', '/api/gates/accept', body)
                ask.assert_called_once()
                self.assertEqual(status, 200)
                self.assertFalse(self.row(described, key)['pending'])
                self.assertEqual(json.loads(mine.read_text())[cfg.ACCEPTED_KEY], [f'{cfg.project_key(self.project)}:{key}'])

    def test_a_phone_cannot_accept_a_waiting_setting(self):
        import os
        import threading
        from http.server import ThreadingHTTPServer
        import page_server
        from orchestra_core import phone
        self.data.mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, {'CLAUDE_HUB_DIR': str(self.data / 'hub')}):
            port_box = [0]
            server = ThreadingHTTPServer(('127.0.0.1', 0), page_server.make_handler(
                't', 'page', port_box, self.data, self.project, [0.0], ['127.0.0.1'], phone.Attempts()))
            server.daemon_threads = True
            port_box[0] = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            headers = {'Host': f'127.0.0.1:{port_box[0]}', 'Content-Type': 'application/json',
                       'Cookie': f"orchestra={phone.secret(self.data)['cookie']}", 'X-Token': phone.page_key(self.data)}
            for key, own, looser in self.WAITING:
                with self.subTest(key=key):
                    mine = self.asks(key, own, looser)
                    before = mine.read_bytes()
                    with confirm_yes.yes() as ask:
                        conn = http.client.HTTPConnection('127.0.0.1', port_box[0], timeout=20)
                        conn.request('POST', '/api/gates/accept', body=json.dumps({'keys': [key]}), headers=headers)
                        response = conn.getresponse()
                        answer = json.loads(response.read())
                        conn.close()
                    ask.assert_not_called()
                    self.assertEqual((response.status, answer['error']),
                                     (403, 'settings can only be changed on the Mac'))
                    self.assertEqual(mine.read_bytes(), before)

    def test_your_accepted_list_cannot_be_accepted_from_a_project(self):
        mine = self.asks(cfg.ACCEPTED_KEY, None, [f'{cfg.project_key(self.project)}:gates.destructive.mode'])
        before = mine.read_bytes()
        self.assertTrue(self.row(self.call('GET', '/api/settings')[1], cfg.ACCEPTED_KEY)['pending'])
        with confirm_yes.yes() as ask:
            status, _ = self.call('POST', '/api/gates/accept', {'keys': [cfg.ACCEPTED_KEY]})
        ask.assert_not_called()
        self.assertEqual(status, 400)
        self.assertEqual(mine.read_bytes(), before)

    def test_the_gates_page_drops_no_waiting_setting(self):
        page = (ROOT / 'app' / 'src' / 'views' / 'Gates.tsx').read_text(encoding='utf-8')
        # on the Mac every pending row is listed; only a phone's list is narrowed
        self.assertIn("const pending = (described?.settings ?? []).filter(r => r.pending && "
                      "(!remote || r.key.startsWith('gates.')))\n", page)
        self.assertIn('{pending.map(r => (', page)
        self.assertIn("const acceptable = pending.filter(r => r.key !== ACCEPTED_LIST)\n", page)
        self.assertIn('A project file cannot set this. Only your own settings file holds the list of what you accepted.',
                      page)
        self.assertIn('No description yet', page)
        for key, _, _ in self.WAITING[:6]:
            self.assertRegex(page, rf"(?m)^  '?{re.escape(key)}'?: ['\"]", key)


class UnexpectedErrorTest(unittest.TestCase):
    def test_a_view_that_raises_answers_500_json_and_is_logged(self):
        import threading
        from http.server import ThreadingHTTPServer
        sys.path.insert(0, str(ROOT / 'scripts'))
        import page_server as ps
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name) / 'data'

        def broken(_data):
            raise KeyError('orchestra')
        old = ps.views.measurements
        ps.views.measurements = broken
        self.addCleanup(setattr, ps.views, 'measurements', old)
        port_box = [0]
        server = ThreadingHTTPServer(('127.0.0.1', 0), ps.make_handler('tok', '', port_box, data, None, [0.0]))
        server.daemon_threads = True
        port_box[0] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        c = http.client.HTTPConnection('127.0.0.1', port_box[0], timeout=20)
        c.request('GET', '/api/measurements', headers={'Host': f'127.0.0.1:{port_box[0]}', 'X-Token': 'tok'})
        r = c.getresponse()
        body = json.loads(r.read())
        c.close()
        self.assertEqual(r.status, 500)
        self.assertEqual(body, {'error': "Orchestra could not build this page (KeyError: 'orchestra')."})
        log = (data / 'logs' / 'page-server.log').read_text()
        self.assertIn('KeyError', log)
        self.assertIn('Traceback', log)


class ModelsRouteTest(unittest.TestCase):
    """GET /api/models and POST /api/models/check, in process, with the fetch replaced: no network."""

    def setUp(self):
        import threading
        from http.server import ThreadingHTTPServer
        sys.path.insert(0, str(ROOT / 'scripts'))
        import page_server as ps
        from orchestra_core import phone
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name) / 'data'
        data.mkdir()
        self.asked = []

        def offline(url):
            self.asked.append(url)
            raise ps.discovery.DiscoveryError('offline')
        old = ps.discovery.fetch
        ps.discovery.fetch = offline
        self.addCleanup(setattr, ps.discovery, 'fetch', old)

        def serve(*extra):
            port_box = [0]
            server = ThreadingHTTPServer(('127.0.0.1', 0), ps.make_handler('tok', '', port_box, data, None, [0.0], *extra))
            server.daemon_threads = True
            port_box[0] = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            return port_box[0]

        self.port = serve()
        self.phone_port = serve(['127.0.0.1'], phone.Attempts())
        self.cookie = 'orchestra=' + phone.secret(data)['cookie']

    def call(self, method, path, port, headers, send=b'{}'):
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
        c.request(method, path, body=send if method == 'POST' else None,
                  headers={'Host': f'127.0.0.1:{port}', **headers})
        r = c.getresponse()
        body = json.loads(r.read())
        c.close()
        return r.status, body

    def test_model_answers_are_refused_to_the_phone_and_without_the_token(self):
        for action in ('approve', 'dismiss', 'undo'):
            path = f'/api/models/{action}'
            self.assertEqual(self.call('POST', path, self.port, {})[0], 403, action)
            self.assertEqual(self.call('POST', path, self.phone_port, {'Cookie': self.cookie})[0], 403, action)

    def test_model_answers_refuse_bad_bodies_and_what_is_not_proposed(self):
        token = {'X-Token': 'tok'}
        for action, send in (('approve', b'nope'), ('approve', b'[]'), ('approve', b'{"family": "sonnet"}'),
                             ('dismiss', b'{"family": "sonnet", "model": 1}'),
                             ('undo', b'{"family": "sonnet", "model": "x"}'),
                             ('approve', b'{"family": "sonnet", "model": "x"}'),
                             ('dismiss', b'{"family": "none", "model": "x"}'),
                             ('undo', b'{"family": "sonnet"}')):
            status, body = self.call('POST', f'/api/models/{action}', self.port, token, send)
            self.assertEqual(status, 400, (action, send))
            self.assertTrue(body['error'])

    def test_check_now_records_the_failure_and_the_status_shows_it(self):
        token = {'X-Token': 'tok'}
        status, body = self.call('GET', '/api/models', self.port, token)
        self.assertEqual((status, body['checked_at'], body['proposals']), (200, None, []))
        status, body = self.call('POST', '/api/models/check', self.port, token)
        self.assertEqual((status, body['ok'], body['error']), (200, False, 'offline'))
        self.assertIsNotNone(body['checked_at'])

    def test_check_now_needs_the_token_and_is_refused_to_the_phone(self):
        self.assertEqual(self.call('POST', '/api/models/check', self.port, {})[0], 403)
        self.assertEqual(self.call('POST', '/api/models/check', self.phone_port, {'Cookie': self.cookie})[0], 403)
        self.assertEqual(self.asked, [])


class OpenArtifactTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        import page_server
        self.ps = page_server

    def test_artifact_id(self):
        for url, want in [('https://claude.ai/artifact/abc_DEF-12', 'abc_DEF-12'),
                          ('https://claude.ai/artifact/abcdefgh/', 'abcdefgh'),
                          ('https://claude.ai/code/artifact/abcdefgh', 'abcdefgh'),
                          ('https://claude.ai/artifact/abcdefg', None),
                          ('https://claude.ai/artifact/' + 'a' * 65, None),
                          ('https://claude.ai/artifact/abcdefgh\n', None)]:
            self.assertEqual(self.ps.artifact_id(url), want, url)

    def test_opens_through_open_on_macos_only(self):
        calls = []

        def fake(args, **kw):
            calls.append((args, kw))
            return subprocess.CompletedProcess(args, 0)
        old_run, old_platform = self.ps.subprocess.run, self.ps.sys.platform
        try:
            self.ps.subprocess.run = fake
            self.ps.sys.platform = 'darwin'
            self.assertTrue(self.ps.open_artifact('abcdefgh'))
            self.assertEqual(calls[0][0], ['open', 'https://claude.ai/artifact/abcdefgh'])
            self.assertIn('timeout', calls[0][1])
            self.ps.sys.platform = 'linux'
            self.assertFalse(self.ps.open_artifact('abcdefgh'))
            self.assertEqual(len(calls), 1)
            self.ps.sys.platform = 'darwin'
            self.ps.subprocess.run = lambda args, **kw: subprocess.CompletedProcess(args, 1)
            self.assertFalse(self.ps.open_artifact('abcdefgh'))
        finally:
            self.ps.subprocess.run, self.ps.sys.platform = old_run, old_platform


def make_atlas_project(base: Path) -> tuple[Path, Path]:
    """A registry with one project whose docs/atlas holds a build; returns (hub folder, project folder)."""
    project = base / 'project'
    (project / 'docs' / 'atlas' / 'tickets').mkdir(parents=True)
    (project / '.claude' / 'charter').mkdir(parents=True)
    (project / '.claude' / 'charter' / 'atlas.json').write_text('{"out": "docs/atlas"}')
    (project / 'docs' / 'atlas' / 'index.html').write_text('<html><body><a href="https://x.test">x</a></body></html>')
    (project / 'docs' / 'atlas' / 'tickets' / 'x.json').write_text('{"id": "x"}')
    (project / 'docs' / 'atlas' / 'run.py').write_text('print(1)')
    (project / 'docs' / 'secret.txt').write_text('outside the atlas')
    (base / 'outside.txt').write_text('outside the project')
    (project / 'docs' / 'atlas' / 'link.txt').symlink_to(base / 'outside.txt')
    folder = base / 'hub' / 'projects' / 'demo-key'
    folder.mkdir(parents=True)
    (folder / 'orchestra.json').write_text(json.dumps({
        'project': {'name': 'Demo', 'paths': [str(project)]}, 'plugin': 'orchestra', 'last_used': '2026-01-01'}))
    return base / 'hub', project


class AtlasRouteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.hub, self.project = make_atlas_project(base)
        site = base / 'site'
        site.mkdir()
        (site / 'index.html').write_text('<html><meta name="token" content="__TOKEN__"></html>')
        env = {**__import__('os').environ, 'CLAUDE_HUB_DIR': str(self.hub)}
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(base / 'data'), '--project', str(self.project),
                                      '--page', str(site / 'index.html'), '--idle', '3', '--port', str(free_port())],
                                     stdout=subprocess.PIPE, text=True, env=env)
        self.port = json.loads(self.proc.stdout.readline())['port']

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()

    def get(self, path, method='GET'):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        c.request(method, path, headers={'Host': f'127.0.0.1:{self.port}'})
        r = c.getresponse()
        out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode()
        c.close()
        return out

    def test_the_atlas_is_cut_off_from_the_app(self):
        status, headers, body = self.get('/atlas/demo-key/index.html')
        policy = headers['content-security-policy']
        sandbox = policy.split(';')[0].split()
        self.assertEqual(sandbox[0], 'sandbox')
        self.assertNotIn('allow-same-origin', sandbox)
        self.assertNotIn('allow-top-navigation', sandbox)
        self.assertIn("connect-src 'none'", policy)
        self.assertNotIn('access-control-allow-origin', headers)
        # it cannot fetch, so its ticket files are in the page, ahead of its own scripts
        self.assertIn('"tickets/x.json": "{\\"id\\": \\"x\\"}"', body)
        status, headers, _ = self.get('/api/settings')
        self.assertEqual(status, 403)  # the app answers no page without its token

    def test_ticket_text_cannot_close_the_script_that_carries_it(self):
        (self.project / 'docs' / 'atlas' / 'tickets' / 'x.json').write_text('{"t": "</script><p>"}')
        body = self.get('/atlas/demo-key/index.html')[2]
        self.assertNotIn('</script><p>', body)
        self.assertIn('\\u003c/script>', body)

    def test_serves_the_atlas_without_a_token(self):
        for path in ('/atlas/demo-key/', '/atlas/demo-key/index.html'):
            status, headers, body = self.get(path)
            self.assertEqual(status, 200)
            self.assertIn("script-src 'unsafe-inline'", headers['content-security-policy'])
            self.assertIn("frame-ancestors 'self'", headers['content-security-policy'])
            self.assertIn("a.rel='noopener noreferrer'", body)
            self.assertIn("a.classList.contains('libback')", body)  # ← Library stays in the hub
            self.assertIn("orchestraAtlas:'library'", body)
            self.assertLess(body.index('<script>'), body.index('</body>'))
        status, headers, body = self.get('/atlas/demo-key/tickets/x.json')
        self.assertEqual((status, body, headers['content-type']), (200, '{"id": "x"}', 'application/json'))
        self.assertIn("default-src 'none'", headers['content-security-policy'])

    def test_refuses_what_is_not_the_atlas(self):
        for path in ('/atlas/nope/', '/atlas/demo-key/../secret.txt', '/atlas/demo-key/%2e%2e/secret.txt',
                     '/atlas/demo-key/link.txt', '/atlas/demo-key/run.py', '/atlas/demo-key/missing.json',
                     '/atlas/../', '/atlas/%2e%2e/x'):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertIn(self.get('/atlas/demo-key/', method='POST')[0], (403, 404))

    def test_a_hidden_project_still_serves(self):
        (self.hub / 'projects' / 'demo-key' / 'hidden').touch()
        self.assertEqual(self.get('/atlas/demo-key/')[0], 200)

    def test_the_phone_needs_the_sign_in(self):
        import os
        import threading
        from http.server import ThreadingHTTPServer
        from unittest import mock
        sys.path.insert(0, str(ROOT / 'scripts'))
        import page_server
        from orchestra_core import phone
        data = Path(self.tmp.name) / 'phone-data'
        data.mkdir()
        port_box = [0]
        with mock.patch.dict(os.environ, {'CLAUDE_HUB_DIR': str(self.hub)}):
            handler = page_server.make_handler('t', 'page', port_box, data, None, [0.0], ['127.0.0.1'], phone.Attempts())
            server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
            port_box[0] = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                def call(headers):
                    c = http.client.HTTPConnection('127.0.0.1', port_box[0], timeout=20)
                    c.request('GET', '/atlas/demo-key/', headers={'Host': f'127.0.0.1:{port_box[0]}', **headers})
                    r = c.getresponse()
                    r.read()
                    c.close()
                    return r.status

                self.assertEqual(call({}), 403)
                self.assertEqual(call({'Cookie': f"orchestra={phone.secret(data)['cookie']}"}), 200)
            finally:
                server.shutdown()
                server.server_close()


class ProjectPageLayoutTest(unittest.TestCase):
    """Source-level check only: no browser here, so the 375, 540 and 720px fit is checked by hand."""

    def test_embedded_runs_sit_in_a_block_that_may_shrink(self):
        src = (ROOT / 'app' / 'src' / 'views' / 'Projects.tsx').read_text()
        self.assertRegex(src, r'<div style=\{\{ minWidth: 0 \}\}>\s*<Runs embedded')

    def test_the_atlas_frame_is_sandboxed_without_the_apps_origin(self):
        src = (ROOT / 'app' / 'src' / 'views' / 'AtlasViewer.tsx').read_text()
        self.assertIn('sandbox={SANDBOX}', src)
        value = re.search(r"const SANDBOX = '([^']*)'", src).group(1)
        self.assertNotIn('allow-same-origin', value)
        sys.path.insert(0, str(ROOT / 'scripts'))
        from orchestra_core import hub
        self.assertEqual(value, hub.ATLAS_SANDBOX)

    def test_header_path_wraps(self):
        src = (ROOT / 'app' / 'src' / 'views' / 'Projects.tsx').read_text()
        self.assertRegex(src, r"subtitle=\{<span style=\{\{ overflowWrap: 'anywhere' \}\}><Mono>")


if __name__ == '__main__':
    unittest.main()
