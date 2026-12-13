import socket
import sys
import unittest
from pathlib import Path

from support import DataDirCase

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import cli  # noqa: E402
import page_server  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class CliTest(DataDirCase):
    def setUp(self):
        super().setUp()
        page_server.app_address(free_port())  # this test's own lasting port, never the real one

    def tearDown(self):
        cli.stop()
        super().tearDown()

    def test_start_status_stop(self):
        self.assertIsNone(cli.running())
        out = cli.start(extra=['--no-inbox'])
        self.assertFalse(out['already'])
        who = cli.running()
        self.assertEqual(who['owner'], 'cli')
        self.assertTrue(cli.start(extra=['--no-inbox'])['already'])  # one server, not two
        self.assertEqual(cli.stop(), {'stopped': True, 'owner': 'cli'})
        self.assertIsNone(cli.running())
        self.assertTrue(cli.stop()['none'])

    def test_it_keeps_running_without_a_session(self):
        cli.start(extra=['--no-inbox'])
        import time
        time.sleep(6)  # past one idle check, which would stop a session's server with --idle 5
        self.assertIsNotNone(cli.running())


if __name__ == '__main__':
    unittest.main()
