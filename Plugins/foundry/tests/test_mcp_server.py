import json
import sys
import unittest
from pathlib import Path

from support import DataDirCase

SCRIPTS = Path(__file__).resolve().parent.parent / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import mcp_server  # noqa: E402


def call(name, args=None, mid=7):
    return mcp_server.handle({'jsonrpc': '2.0', 'id': mid, 'method': 'tools/call',
                              'params': {'name': name, 'arguments': args or {}}})


def text(reply):
    return json.loads(reply['result']['content'][0]['text']) if not reply['result']['isError'] \
        else reply['result']['content'][0]['text']


class McpTest(DataDirCase):
    def test_handshake_and_tool_list(self):
        init = mcp_server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                  'params': {'protocolVersion': '2025-06-18'}})
        self.assertEqual(init['result']['protocolVersion'], '2025-06-18')
        self.assertEqual(init['result']['serverInfo']['name'], 'counsel-review')
        self.assertIsNone(mcp_server.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'}))
        tools = mcp_server.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})['result']['tools']
        names = {t['name'] for t in tools}
        self.assertEqual(names, set(mcp_server.TOOLS))
        for t in tools:
            self.assertEqual(t['inputSchema']['type'], 'object')
            self.assertFalse(t['inputSchema']['additionalProperties'])

    def test_unknown_method_and_tool(self):
        self.assertEqual(mcp_server.handle({'jsonrpc': '2.0', 'id': 3, 'method': 'nope'})['error']['code'], -32601)
        self.assertEqual(call('counsel_nope')['error']['code'], -32602)

    def test_post_needs_the_user_s_yes_in_the_words_it_asks(self):
        for bad in ({'run_id': 'r'}, {'run_id': 'r', 'confirm': 'yes'}, {'run_id': 'r', 'confirm': True}):
            out = call('counsel_post', bad)
            self.assertTrue(out['result']['isError'])
            self.assertIn('not posted', out['result']['content'][0]['text'])

    def test_self_review_needs_a_folder_that_exists(self):
        out = call('counsel_review', {'mode': 'self'})
        self.assertIn('folder', out['result']['content'][0]['text'])
        out = call('counsel_review', {'mode': 'self', 'folder': str(self.tmp / 'missing')})
        self.assertIn('is not a folder', out['result']['content'][0]['text'])
        out = call('counsel_review', {'mode': 'sideways', 'target': 'x'})
        self.assertIn('mode is self', out['result']['content'][0]['text'])

    def test_read_tools_report_a_missing_run_as_an_error(self):
        out = call('counsel_findings', {'run_id': '20990101-000000-zzzz'})
        self.assertTrue(out['result']['isError'])

    def test_routines_come_back_as_json(self):
        out = call('counsel_routines')
        self.assertFalse(out['result']['isError'])
        self.assertIn('routines', text(out))


if __name__ == '__main__':
    unittest.main()
