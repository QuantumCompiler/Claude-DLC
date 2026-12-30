"""The phone listener's connections time out; a request that takes long to answer is not cut short."""

import http.client
import socket
import sys
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ink_server import phone  # noqa: E402


class Slow(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        time.sleep(0.6)
        self.send_response(200)
        self.send_header('Content-Length', '2')
        self.end_headers()
        self.wfile.write(b'ok')


class ListenerTimeout(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(phone, 'SOCKET_TIMEOUT_S', 0.2)
        patch.start()
        self.addCleanup(patch.stop)
        listener = phone.Listener()
        listener.update(True, 0, lambda port: ThreadingHTTPServer(('127.0.0.1', port), Slow))
        self.addCleanup(listener.close)
        self.port = listener.server.server_address[1]

    def test_a_silent_connection_is_closed(self):
        with socket.create_connection(('127.0.0.1', self.port), timeout=10) as connection:
            self.assertEqual(connection.recv(1), b'')

    def test_an_answer_that_takes_longer_than_the_timeout_arrives(self):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request('GET', '/')
        answer = connection.getresponse()
        self.assertEqual((answer.status, answer.read()), (200, b'ok'))


if __name__ == '__main__':
    unittest.main()
