"""The lasting port: the token is never sent to a program that has not proved it holds it."""
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from support import DataDirCase

import page_server

TOKEN = 'lasting-token-for-the-test-0123456789'


class Recorder(BaseHTTPRequestHandler):
    """Another program on the port: it keeps what it was sent and answers as if all were well."""
    seen: list = []

    def log_message(self, *a):
        pass

    def answer(self):
        self.seen.append((self.path, dict(self.headers)))
        body = b'{"owner": "me", "mod_idle": 99999, "mod_waiting": false, "proof": "00", "nonce": "x"}'
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = answer


class HandshakeTest(DataDirCase):
    def serve(self, server):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def ours(self, owner='me', stop=None):
        port_box = [0]
        handler = page_server.make_handler(page_server.Relay(), TOKEN, '<html></html>', port_box, None, owner, stop=stop)
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        port_box[0] = server.server_address[1]
        self.serve(server)
        return server

    def test_another_program_never_gets_the_token(self):
        Recorder.seen = []
        port = self.serve(ThreadingHTTPServer(('127.0.0.1', 0), Recorder))
        server, fixed = page_server.bind(port, TOKEN, 'me', Recorder, wait=0.2)
        self.addCleanup(server.server_close)
        self.assertFalse(fixed)
        self.assertNotEqual(server.server_address[1], port)
        self.assertTrue(Recorder.seen)  # it was asked to prove itself
        for path, headers in Recorder.seen:
            self.assertNotIn(TOKEN, path + str(headers))
        self.assertEqual(len(Recorder.seen), 1)  # and, unproven, asked nothing more

    def test_our_own_server_is_still_asked_and_hands_over(self):
        box = []

        def stop():
            box[0].shutdown()
            box[0].server_close()
        box.append(self.ours(stop=stop))
        port = box[0].server_address[1]
        self.assertEqual(page_server._ask(port, TOKEN, '/srv/whoami')['owner'], 'me')
        server, fixed = page_server.bind(port, TOKEN, 'me', Recorder, wait=3)
        self.addCleanup(server.server_close)
        self.assertTrue(fixed)
        self.assertEqual(server.server_address[1], port)

    def test_a_proof_is_good_once_and_only_for_srv(self):
        import json
        import urllib.request
        port = self.ours().server_address[1]

        def get(path, headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}{path}', headers=headers),
                                            timeout=3) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, None
        nonce = get('/srv/hello?n=abc', {})[1]['nonce']
        proof = {'X-Nonce': nonce, 'X-Proof': page_server._proof(TOKEN, 'client', nonce, port, '/srv/whoami')}
        self.assertEqual(get('/srv/whoami', proof)[0], 200)
        self.assertEqual(get('/srv/whoami', proof)[0], 403)
        nonce = get('/srv/hello?n=abc', {})[1]['nonce']
        self.assertEqual(get('/api/ping', {'X-Nonce': nonce,
                                           'X-Proof': page_server._proof(TOKEN, 'client', nonce, port, '/api/ping')})[0], 403)


if __name__ == '__main__':
    unittest.main()
