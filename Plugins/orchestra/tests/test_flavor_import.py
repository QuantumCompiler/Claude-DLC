"""Flavor memory import: feedback and user notes become pending suggestions; the memory files are never touched."""

import http.client
import json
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

from orchestra_core import flavor as fl  # noqa: E402


def note(name, kind, description, body='Body.', nested=True):
    typed = f'metadata:\n  type: {kind}' if nested else f'type: {kind}'
    return f'---\nname: {name}\ndescription: {description}\n{typed}\n---\n\n{body}\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.data = self.base / 'data'
        self.data.mkdir()
        self.root = self.base / 'claude'
        self.mem = self.root / 'projects' / '-a-b' / 'memory'
        self.mem.mkdir(parents=True)
        files = {
            'ui.md': note('Dark UI', 'feedback', 'Keep the design calm and dark.'),
            'who.md': note('Who', 'user', 'Taylor prefers short replies.', nested=False),
            'arch.md': note('Layers', 'feedback', 'Keep each layer small.', body='architecture'),
            'proj.md': note('Proj', 'project', 'A project fact.'),
            'ref.md': note('Ref', 'reference', 'A reference.'),
            'MEMORY.md': '- [UI](ui.md) index line\n',
        }
        for name, text in files.items():
            (self.mem / name).write_text(text)
        self.before = {p.name: p.read_text() for p in self.mem.iterdir()}

    def tearDown(self):
        self.tmp.cleanup()


class ImportTest(Base):
    def test_feedback_and_user_notes_are_queued_others_ignored(self):
        self.assertEqual(fl.import_memory(self.data, self.root), (3, 0))
        found = {s['text']: s for s in fl.suggestions(self.data, None, 'pending')}
        self.assertEqual(set(found), {'Keep the design calm and dark.', 'Taylor prefers short replies.',
                                      'Keep each layer small.'})
        ui = found['Keep the design calm and dark.']
        self.assertEqual((ui['category'], ui['source'], ui['evidence']), ('ui', 'memory-import', 'ui.md'))
        self.assertEqual(found['Keep each layer small.']['category'], 'architecture')
        self.assertEqual(found['Taylor prefers short replies.']['category'], 'process')

    def test_a_rerun_adds_none(self):
        fl.import_memory(self.data, self.root)
        self.assertEqual(fl.import_memory(self.data, self.root), (0, 3))
        self.assertEqual(len(fl.suggestions(self.data)), 3)

    def test_entries_and_dismissed_suggestions_are_skipped(self):
        fl.add(self.data, fl.GLOBAL, 'ui', 'Keep the design calm and dark.')
        item, _ = fl.suggest(self.data, fl.GLOBAL, 'process', 'Taylor prefers short replies.')
        fl.dismiss(self.data, item['id'])
        self.assertEqual(fl.import_memory(self.data, self.root), (1, 2))

    def test_long_descriptions_are_cut_and_files_stay_unchanged(self):
        (self.mem / 'long.md').write_text(note('Long', 'feedback', 'x' * 500))
        self.before['long.md'] = (self.mem / 'long.md').read_text()
        fl.import_memory(self.data, self.root)
        self.assertIn('x' * 400, [s['text'] for s in fl.suggestions(self.data)])
        self.assertEqual({p.name: p.read_text() for p in self.mem.iterdir()}, self.before)

    def test_a_missing_root_queues_nothing(self):
        self.assertEqual(fl.import_memory(self.data, self.base / 'nowhere'), (0, 0))

    def test_the_command_prints_the_counts(self):
        done = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'orchestra.py'), 'flavor', 'import-memory',
                               '--root', str(self.root)], capture_output=True, text=True,
                              env={'PATH': '/usr/bin:/bin', 'CLAUDE_PLUGIN_DATA': str(self.data),
                                   'CLAUDE_PROJECT_DIR': str(self.base)})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('3 queued', done.stdout)
        self.assertEqual({p.name: p.read_text() for p in self.mem.iterdir()}, self.before)


class EndpointTest(Base):
    def setUp(self):
        super().setUp()
        site = self.base / 'site'
        site.mkdir()
        (site / 'index.html').write_text('<html><meta name="token" content="__TOKEN__"></html>')
        with socket.socket() as s:  # a free port, never the app's own
            s.bind(('127.0.0.1', 0))
            port = str(s.getsockname()[1])
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(self.data), '--project',
                                      str(self.base), '--page', str(site / 'index.html'), '--idle', '3', '--port', port],
                                     stdout=subprocess.PIPE, text=True)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token = info['port'], info['token']

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        super().tearDown()

    def post(self, body, token=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {'Host': f'127.0.0.1:{self.port}', 'Content-Type': 'application/json'}
        if token:
            headers['X-Token'] = self.token
        c.request('POST', '/api/flavor/import-memory', body=json.dumps(body), headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data)

    def test_the_endpoint_queues_and_reports_counts(self):
        self.assertEqual(self.post({'root': str(self.root)}), (200, {'queued': 3, 'skipped': 0}))
        self.assertEqual(self.post({'root': str(self.root)}), (200, {'queued': 0, 'skipped': 3}))
        self.assertEqual({p.name: p.read_text() for p in self.mem.iterdir()}, self.before)

    def test_it_needs_the_token_and_text_for_root(self):
        self.assertEqual(self.post({}, token=False)[0], 403)
        self.assertEqual(self.post({'root': 5})[0], 400)

    def test_the_phone_cannot_import(self):
        from orchestra_core import phone
        port_box = [0]
        handler = __import__('page_server').make_handler('t', 'page', port_box, self.data, None, [0.0],
                                                         ['127.0.0.1'], phone.Attempts())
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        port_box[0] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            headers = {'Host': f'127.0.0.1:{port_box[0]}', 'Content-Type': 'application/json',
                       'Cookie': f"orchestra={phone.secret(self.data)['cookie']}"}
            c = http.client.HTTPConnection('127.0.0.1', port_box[0], timeout=20)
            c.request('POST', '/api/flavor/import-memory', body=json.dumps({'root': str(self.root)}), headers=headers)
            r = c.getresponse()
            r.read()
            c.close()
            self.assertEqual(r.status, 403)
            self.assertEqual(fl.suggestions(self.data), [])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
