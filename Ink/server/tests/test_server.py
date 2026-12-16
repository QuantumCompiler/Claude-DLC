"""Tests of ink_server: python3 -m unittest discover -s Ink/server/tests"""
import http.client
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ink_server import http as ihttp  # noqa: E402
from ink_server import phone  # noqa: E402


class Sample(ihttp.Handler):
    page_policy = "default-src 'none'; base-uri 'none'"

    def do_GET(self):
        if self.path == '/html':
            return self.send(200, b'<p>hi</p>', 'text/html; charset=utf-8')
        if self.path == '/html-own':
            return self.send(200, b'<p>hi</p>', 'text/html; charset=utf-8', "default-src 'self'")
        if self.path.startswith('/who'):
            return self.json(200, {'host': self.host(), 'local': self.local_host(self.server.server_address[1]),
                                   'token': self.token_given(), 'cookie': self.cookie('a')})
        if self.path == '/go':
            return self.redirect(303, '/there', 'a=1; Path=/', no_store=True)
        if self.path == '/go-plain':
            return self.redirect(302, '/there')
        self.json(404, {'error': 'not found'})


class Served(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Sample)
        ihttp.serve_background(self.server)
        self.port = self.server.server_address[1]
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        conn.request('GET', path, headers=headers or {})
        r = conn.getresponse()
        body = r.read()
        conn.close()
        return r, body


class TestSend(Served):
    def test_json_headers(self):
        r, body = self.get('/nothing')
        self.assertEqual(r.status, 404)
        self.assertEqual(r.getheader('Content-Type'), 'application/json')
        self.assertEqual(r.getheader('Content-Length'), str(len(body)))
        self.assertEqual(r.getheader('Cache-Control'), 'no-store')
        self.assertEqual(r.getheader('X-Content-Type-Options'), 'nosniff')
        self.assertIsNone(r.getheader('Content-Security-Policy'))

    def test_html_gets_the_class_policy_or_its_own(self):
        r, _ = self.get('/html')
        self.assertEqual(r.getheader('Content-Security-Policy'), Sample.page_policy)
        r, _ = self.get('/html-own')
        self.assertEqual(r.getheader('Content-Security-Policy'), "default-src 'self'")

    def test_host_token_and_cookie(self):
        r, body = self.get('/who?t=q', {'Cookie': 'x=1; a=two=2 ; b=3', 'Host': f'LocalHost:{self.port}'})
        self.assertIn(b'"local": true', body)
        self.assertIn(b'"token": "q"', body)
        self.assertIn(b'"cookie": "two=2"', body)
        self.assertIn(f'"host": "localhost:{self.port}"'.encode(), body)
        r, body = self.get('/who?t=q', {'X-Token': 'h', 'Host': 'evil.example:1'})
        self.assertIn(b'"local": false', body)
        self.assertIn(b'"token": "h"', body)
        self.assertIn(b'"cookie": null', body)

    def test_redirects(self):
        r, _ = self.get('/go')
        self.assertEqual((r.status, r.getheader('Location'), r.getheader('Set-Cookie')), (303, '/there', 'a=1; Path=/'))
        self.assertEqual((r.getheader('Cache-Control'), r.getheader('Content-Length')), ('no-store', '0'))
        r, _ = self.get('/go-plain')
        self.assertEqual(r.status, 302)
        self.assertIsNone(r.getheader('Set-Cookie'))
        self.assertIsNone(r.getheader('Cache-Control'))


class TestAsset(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = self.root / 'assets'
        self.assets.mkdir()
        (self.assets / 'app.js').write_bytes(b'1')
        (self.assets / 'a.txt').write_bytes(b'x')
        (self.root / 'secret.js').write_bytes(b'no')

    def test_a_plain_file_of_a_known_type(self):
        self.assertEqual(ihttp.asset(self.assets, 'app.js'), (b'1', 'text/javascript; charset=utf-8'))

    def test_refusals(self):
        for name in ('', 'a.txt', 'missing.js', '../secret.js', 'sub/app.js', 'sub\\app.js', 'app.js\0', '..js', '.'):
            self.assertIsNone(ihttp.asset(self.assets, name), name)
        self.assertIsNone(ihttp.asset(None, 'app.js'))

    def test_a_link_out_of_the_folder_is_refused(self):
        link = self.assets / 'out.js'
        try:
            link.symlink_to(self.root / 'secret.js')
        except OSError:
            self.skipTest('no symlinks here')
        self.assertIsNone(ihttp.asset(self.assets, 'out.js'))


class TestCustomCss(unittest.TestCase):
    def test_before_head_or_at_the_end(self):
        link = '<link rel="stylesheet" href="custom.css">'
        self.assertEqual(ihttp.with_custom_css('<head></head>x', True), f'<head>{link}</head>x')
        self.assertEqual(ihttp.with_custom_css('<p>', True), '<p>' + link)
        self.assertEqual(ihttp.with_custom_css('<head></head></head>', True, 'custom.css').count(link), 1)
        self.assertIn('href="/custom.css"', ihttp.with_custom_css('<head></head>', True, '/custom.css'))

    def test_absent_leaves_the_page(self):
        self.assertEqual(ihttp.with_custom_css('<head></head>', False), '<head></head>')


class TestSecret(unittest.TestCase):
    def test_made_once_private_and_the_parent_made(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'deeper' / 'phone.json'
            first = phone.secret(path)
            self.assertEqual(len(first['code']), 6)
            self.assertTrue(first['cookie'])
            self.assertEqual(phone.secret(path), first)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse(path.with_name('phone.json.tmp').exists())

    def test_a_broken_file_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'phone.json'
            path.write_text('[1]')
            made = phone.secret(path)
            self.assertTrue(made['code'] and made['cookie'])
            self.assertEqual(phone.secret(path), made)


class TestAttempts(unittest.TestCase):
    def test_five_wrong_codes_lock_for_five_minutes(self):
        now = [0.0]
        a = phone.Attempts(clock=lambda: now[0])
        for _ in range(phone.Attempts.TRIES):
            self.assertEqual(a.check('1', '000000'), 'wrong')
        self.assertEqual(a.check('000000', '000000'), 'locked')
        now[0] = phone.Attempts.LOCKED_S - 1
        self.assertEqual(a.check('000000', '000000'), 'locked')
        now[0] = phone.Attempts.LOCKED_S + 1
        self.assertEqual(a.check('000000', '000000'), 'ok')

    def test_a_right_code_resets_the_count(self):
        a = phone.Attempts()
        for _ in range(phone.Attempts.TRIES - 1):
            a.check('1', '000000')
        self.assertEqual(a.check('000000', '000000'), 'ok')
        for _ in range(phone.Attempts.TRIES - 1):
            self.assertEqual(a.check('1', '000000'), 'wrong')
        self.assertEqual(a.check('000000', '000000'), 'ok')


class TestListener(unittest.TestCase):
    def make(self, port):
        return ThreadingHTTPServer(('127.0.0.1', port), Sample)

    def test_opens_closes_and_moves(self):
        listener = phone.Listener()
        self.addCleanup(listener.close)
        self.assertFalse(listener.update(False, 0, self.make))
        self.assertIsNone(listener.server)
        self.assertTrue(listener.update(True, 0, self.make))
        first = listener.server
        self.assertIsNotNone(first)
        self.assertTrue(first.daemon_threads)
        self.assertTrue(phone.listening(first.server_address[1]))
        listener.update(True, 0, self.make)  # the port asked for (0) is not the one held: it moves
        self.assertIsNotNone(listener.server)
        listener.update(False, 0, self.make)
        self.assertIsNone(listener.server)

    def test_the_same_port_stays(self):
        listener = phone.Listener()
        self.addCleanup(listener.close)
        listener.update(True, 0, self.make)
        port = listener.server.server_address[1]
        server = listener.server
        listener.update(True, port, self.make)  # already on that port: left as it is
        self.assertIs(listener.server, server)

    def test_a_taken_port_opens_nothing(self):
        held = ThreadingHTTPServer(('127.0.0.1', 0), Sample)
        self.addCleanup(held.server_close)
        port = held.server_address[1]
        listener = phone.Listener()
        self.assertTrue(listener.update(True, port, self.make))
        self.assertIsNone(listener.server)
        self.assertTrue(listener.update(True, 70000, self.make))  # not a port at all
        self.assertIsNone(listener.server)

    def test_close_is_safe_when_closed(self):
        phone.Listener().close()


class TestNames(unittest.TestCase):
    def test_names_are_text(self):
        self.assertTrue(all(isinstance(n, str) and n for n in phone.names()))


if __name__ == '__main__':
    unittest.main()
