"""Only web and mail addresses become links; the preview answers only to this computer's names."""
import http.client
import sys
import tempfile
import threading
import unittest.mock
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts' / 'atlas_core'))
import render  # noqa: E402
import serve  # noqa: E402

OTHER = ('javascript:alert(1)', 'JavaScript:alert(1)', ' javascript:alert(1)', 'java\x01script:alert(1)',
         '\x0bJAVA\tSCRIPT:x', 'data:text/html,x', 'vbscript:x', 'file:///etc/hosts')
FINE = ('https://example.com/a', 'HTTP://example.com', 'mailto:a@example.com', 'docs/a.md', '#part', '../a:b')


class LinkTest(unittest.TestCase):
    def test_only_web_and_mail_addresses_are_kept(self):
        for u in OTHER:
            self.assertEqual(render.safe_url(u), '', repr(u))
        for u in FINE:
            self.assertEqual(render.safe_url(u), u)

    def test_a_markdown_link_to_another_scheme_is_text(self):
        for u in ('javascript:alert`1`', 'JavaScript:x', 'data:text/html;base64,eA=='):
            out = render.inline(f'see [this]({u})')
            self.assertNotIn('<a ', out, u)
            self.assertIn('this', out)
        self.assertIn('<a href="https://example.com">', render.inline('[x](https://example.com)'))

    def test_a_tickets_own_address_is_checked_too(self):
        t = {'key': '#1', 'url': 'javascript:x', 'group': 'r', 'open': True, 'labels': [], 'assignees': []}
        with unittest.mock.patch.object(render, 'gate', lambda t: ''), \
                unittest.mock.patch.object(render, 'counts', lambda t: ''):
            self.assertNotIn('javascript', render.rail(t))


class HostTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        (Path(d.name) / 'index.html').write_text('atlas')
        server = ThreadingHTTPServer(('127.0.0.1', 0), serve.handler_for(d.name))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def status(self, host, method='GET'):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        c.putrequest(method, '/index.html', skip_host=True)
        if host is not None:
            c.putheader('Host', host)
        c.endheaders()
        try:
            return c.getresponse().status
        finally:
            c.close()

    def test_only_this_computers_names_at_this_port(self):
        p = self.port
        for host in (f'127.0.0.1:{p}', f'localhost:{p}', f'LOCALHOST:{p}', f'[::1]:{p}'):
            self.assertEqual(self.status(host), 200, host)
        for host in (f'evil.example:{p}', '127.0.0.1', f'127.0.0.1:{p + 1}', f'localhost.evil.example:{p}', None):
            for method in ('GET', 'HEAD'):
                self.assertEqual(self.status(host, method), 403, host)


if __name__ == '__main__':
    unittest.main()
