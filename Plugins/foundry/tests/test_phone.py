import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import page_server  # noqa: E402
from counsel_core import phone, settings  # noqa: E402

PAGE = ('<meta name="token" content="__TOKEN__"><meta name="build" content="__BUILD__">'
        '<meta name="phone" content="__PHONE__">')


class PhoneTest(unittest.TestCase):
    """The phone's listener: a code to sign in, the Mac's names only, reads only, and never the token."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {'CLAUDE_PLUGIN_DATA': self.tmp.name})
        self.env.start()
        self.token = 'T' * 32
        self.attempts = phone.Attempts()
        port = [0]
        handler = page_server.make_handler(page_server.Relay(), self.token, PAGE, port, None,
                                           phone_hosts=['mac.local', '192.168.1.20'], attempts=self.attempts)
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        port[0] = self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.env.stop()
        self.tmp.cleanup()

    def call(self, method, path, body=None, host='mac.local', cookie=None, kind='application/json', token=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Host': f'{host}:{self.port}', 'Content-Type': kind}
        if cookie:
            headers['Cookie'] = cookie
            if path.startswith('/api/') or path.startswith(('/mod/', '/srv/')):
                token = token or phone.page_key()  # what the signed-in page sends
        if token:
            headers['X-Token'] = token
        data = body if isinstance(body, (str, type(None))) else json.dumps(body)
        c.request(method, path, body=data, headers=headers)
        r = c.getresponse()
        out = (r.status, dict(r.getheaders()), r.read().decode())
        c.close()
        return out

    def sign_in(self, code=None):
        return self.call('POST', '/signin', f"code={code or phone.secret()['code']}", kind='application/x-www-form-urlencoded')

    def cookie(self):
        status, headers, page = self.sign_in()
        self.assertEqual(status, 200)
        self.assertIn(f'content="{phone.page_key()}"', page)  # handed over here, once
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        return headers['Set-Cookie'].split(';')[0]

    def test_the_page_asks_for_the_code_then_serves_the_app_without_the_token(self):
        status, _, body = self.call('GET', '/foundry')
        self.assertEqual(status, 200)
        self.assertIn('Type the code shown on your Mac', body)
        self.assertNotIn(self.token, body)
        status, _, body = self.call('GET', '/foundry', cookie=self.cookie())
        self.assertEqual(status, 200)
        self.assertIn('<meta name="phone" content="1">', body)
        self.assertIn('<meta name="token" content="">', body)
        self.assertNotIn(self.token, body)
        self.assertNotIn(phone.page_key(), body)

    def test_the_old_address_leads_to_the_new_one_signed_in_or_not(self):
        status, headers, body = self.call('GET', '/counsel-review?x=1')
        self.assertEqual((status, headers['Location'], body), (302, 'foundry?x=1', ''))
        self.assertNotIn('Set-Cookie', headers)

    def test_the_cookie_alone_opens_nothing(self):
        c = self.cookie()
        headers = {'Host': f'mac.local:{self.port}', 'Cookie': c}
        con = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        con.request('GET', '/api/reviews', headers=headers)
        self.assertEqual(con.getresponse().status, 403)
        con.close()
        self.assertIn('Type the code', self.call('GET', '/signin', cookie=c)[2])  # how a phone gets its key again

    def test_the_token_opens_nothing_and_another_host_name_is_refused(self):
        self.assertEqual(self.call('GET', '/api/reviews', token=self.token)[0], 403)
        self.assertIn('Type the code', self.call('GET', f'/?t={self.token}')[2])
        self.assertEqual(self.call('GET', '/foundry', host='evil.example')[0], 403)
        self.assertEqual(self.call('GET', '/counsel-review', host='evil.example')[0], 403)
        self.assertEqual(self.call('GET', '/api/reviews', host='evil.example', cookie=self.cookie())[0], 403)
        self.assertEqual(self.call('GET', '/api/reviews', cookie='counsel_review_phone=wrong')[0], 403)

    def test_five_wrong_codes_lock_it_for_five_minutes(self):
        for _ in range(4):
            self.assertEqual(self.sign_in('000000' if phone.secret()['code'] != '000000' else '111111')[0], 403)
        self.assertEqual(self.sign_in('999999' if phone.secret()['code'] != '999999' else '888888')[0], 403)
        self.assertEqual(self.sign_in()[0], 429)  # even the right code, while locked
        self.attempts.until = 0
        self.assertEqual(self.sign_in()[0], 200)

    def test_it_reads_and_never_changes_or_sees_tokens(self):
        c = self.cookie()
        self.assertEqual(self.call('GET', '/api/reviews', cookie=c)[0], 200)
        self.assertEqual(self.call('GET', '/api/settings', cookie=c)[0], 200)
        for path in ('/api/tokens', '/api/folders', '/api/repo', '/api/pr', '/api/auto/people', '/api/store/missing',
                     '/api/store/update', '/api/review/rerun', '/srv/whoami', '/mod/events', '/mod/page', '/api/bye'):
            status, _, body = self.call('GET', path, cookie=c)
            self.assertEqual(status, 403, path)
            self.assertRegex(body, 'Read only on your phone|Not from your phone')
        for path in ('/api/settings', '/api/tokens', '/api/triage', '/api/review/decision', '/api/review/generate',
                     '/api/event', '/api/auto', '/api/app/update', '/api/app/refresh', '/api/store/install',
                     '/api/manage/delete', '/srv/handover', '/mod/state'):
            status, _, body = self.call('POST', path, {'x': 1}, cookie=c)
            self.assertEqual(status, 403, path)
        self.assertNotIn('phone_access = "on"', (Path(self.tmp.name) / 'settings.toml').read_text()
                         if (Path(self.tmp.name) / 'settings.toml').exists() else '')

    def test_look_and_change_lets_it_change_things_but_never_secrets_or_its_own_access(self):
        settings.save({'phone_writes': 'on'}, [])
        c = self.cookie()
        self.assertIn('<meta name="phone" content="2">', self.call('GET', '/foundry', cookie=c)[2])
        status, _, body = self.call('POST', '/api/settings', {'set': {'signature': 'From my phone'}, 'reset': []}, cookie=c)
        self.assertEqual(status, 200, body)
        self.assertEqual(settings.load()['signature'], 'From my phone')
        for change in ({'set': {'phone_writes': 'off'}, 'reset': []}, {'set': {}, 'reset': ['phone_access']},
                       {'set': {'phone_port': '9000'}, 'reset': []}):
            status, _, body = self.call('POST', '/api/settings', change, cookie=c)
            self.assertEqual(status, 403, change)
            self.assertIn('Not from your phone', body)
        self.assertEqual(settings.load()['phone_writes'], 'on')
        for method, path in (('GET', '/api/tokens'), ('POST', '/api/tokens'), ('GET', '/mod/events'), ('POST', '/mod/state'),
                             ('POST', '/srv/handover'), ('GET', '/srv/whoami')):
            self.assertEqual(self.call(method, path, {} if method == 'POST' else None, cookie=c)[0], 403, path)
        self.assertEqual(self.call('POST', '/api/settings', {'set': {'signature': 'x'}, 'reset': []})[0], 403)  # no cookie

    def test_a_qr_link_signs_in_once_and_runs_out(self):
        key = phone.LINKS.make()
        self.assertEqual(self.call('GET', f'/join?k={key}', host='evil.example')[0], 403)
        status, headers, _ = self.call('GET', f'/join?k={key}')
        self.assertEqual(status, 200)
        c = headers['Set-Cookie'].split(';')[0]
        self.assertIn('content="1"', self.call('GET', '/foundry', cookie=c)[2])
        status, _, body = self.call('GET', f'/join?k={key}')  # once only
        self.assertEqual(status, 403)
        self.assertIn('has been used or has run out', body)
        self.assertEqual(self.call('GET', '/join?k=made-up')[0], 403)
        self.assertEqual(self.call('GET', '/api/phone/qr', cookie=c)[0], 403)  # the phone can't make one

    def test_links_run_out_and_only_the_newest_few_stay(self):
        now = [0.0]
        links = phone.Links(clock=lambda: now[0])
        old = links.make()
        now[0] = phone.LINK_S + 1
        self.assertFalse(links.use(old))
        keys = [links.make() for _ in range(7)]
        self.assertFalse(links.use(keys[0]))
        self.assertTrue(links.use(keys[-1]))
        self.assertFalse(links.use(None))

    def test_the_mac_gets_a_qr_code_only_while_phone_access_is_on(self):
        from counsel_core import qr
        with self.assertRaisesRegex(ValueError, 'Phone access is off'):
            phone.qr_link()
        settings.save({'phone_access': 'on'}, [])
        with mock.patch.object(phone, 'names', return_value=['mac.local', '192.168.1.20']):
            r = phone.qr_link()
        self.assertRegex(r['url'], r'^http://192\.168\.1\.20:8378/join\?k=[\w-]+$')
        self.assertEqual(r['rows'], qr.encode(r['url']))
        self.assertTrue(phone.LINKS.use(r['url'].split('k=')[1]))

    def test_the_code_and_cookie_are_kept_for_you_only(self):
        s = phone.secret()
        self.assertRegex(s['code'], r'^[0-9]{6}$')
        self.assertEqual(phone.secret(), s)
        self.assertEqual((Path(self.tmp.name) / phone.FILE).stat().st_mode & 0o777, 0o600)


class PhoneSettingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {'CLAUDE_PLUGIN_DATA': self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_off_by_default_on_its_own_port(self):
        self.assertEqual(phone.wanted(), (False, 8378))
        self.assertIn('Phone: off', phone.info('http://127.0.0.1:47823/'))

    def test_turned_on_and_a_bad_port_refused(self):
        settings.save({'phone_access': 'on', 'phone_port': '9100'}, [])
        self.assertEqual(phone.wanted(), (True, 9100))
        with mock.patch.object(phone, 'names', return_value=['mac.local']), mock.patch.object(phone, 'listening', return_value=True):
            text = phone.info(None)
        self.assertIn('Phone (same Wi-Fi): http://mac.local:9100', text)
        self.assertIn(f"Code: {phone.secret()['code']}", text)
        for bad in ('80', 'abc', '70000'):
            with self.assertRaisesRegex(ValueError, 'port number from 1024 to 65535'):
                settings.save({'phone_port': bad}, [])
        with self.assertRaisesRegex(ValueError, 'phone_access must be one of on, off'):
            settings.save({'phone_access': 'yes'}, [])

    def test_a_broken_settings_file_keeps_it_off(self):
        (Path(self.tmp.name) / 'settings.toml').write_text('phone_access = "on"\nphone_port = "1"\n')
        self.assertEqual(phone.wanted(), (False, 0))


if __name__ == '__main__':
    unittest.main()
