"""The page server's QA runs: the list, one run, its screenshots, and what a request cannot reach."""
import contextlib
import http.client
import importlib.util
import io
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.parse import quote

from support import ROOT, DataDirCase

import page_server  # noqa: E402
from counsel_core import qa_runs  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\nmade up'
TOKEN = 'T' * 32


def result(**more):
    base = {'run': 'x', 'commit': 'abc123', 'project': 'app', 'ticket': '001', 'status': 'fail', 'reason': None,
            'criteria': [], 'findings': [], 'sweep': None, 'problems': [], 'cost': None}
    return base | more


def criterion(n, verdict, shot=None):
    return {'id': f'c{n:02d}', 'text': 'It works.', 'verdict': verdict, 'reason': 'because', 'evidence': ['seen'],
            'screenshot': shot, 'observed': {'screen': {'visible': {'label': 'Home'}}}, 'opinion': None,
            'steps': [{'phase': 'go', 'step': {'tap': {'label': 'Go'}}, 'done': True}]}


class QaRunsCase(DataDirCase):
    STARTER = False

    def setUp(self):
        super().setUp()
        self.reports = self.data / 'qa' / 'reports'
        port = [0]
        handler = page_server.make_handler(page_server.Relay(), TOKEN, '', port, None)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        port[0] = self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def get(self, path, token=True):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        c.request('GET', path, headers={'X-Token': TOKEN} if token else {})
        r = c.getresponse()
        body, kind = r.read(), r.getheader('Content-Type')
        c.close()
        return r.status, json.loads(body) if kind.startswith('application/json') else body

    def make(self, run, data=None, at=None, shots=()):
        folder = self.reports / run
        folder.mkdir(parents=True)
        for name in shots:
            (folder / name).write_bytes(PNG)
        if data is not None:
            (folder / 'result.json').write_text(data if isinstance(data, str) else json.dumps(data))
            if at:
                os.utime(folder / 'result.json', (at, at))
        return folder


class QaRunsTest(QaRunsCase):
    def test_no_reports_folder_is_an_empty_list_and_nothing_is_made(self):
        self.assertEqual(self.get('/api/qa/runs'), (200, {'runs': []}))
        self.assertFalse((self.data / 'qa').exists())

    def test_it_needs_the_token(self):
        self.make('a1', result(), shots=['c01.png'])
        for path in ('/api/qa/runs', '/api/qa/run?id=a1', '/api/qa/shot?id=a1&file=c01.png'):
            self.assertEqual(self.get(path, token=False)[0], 403, path)

    def test_the_list_newest_first(self):
        self.make('old', result(criteria=[criterion(1, 'pass'), criterion(2, 'could not check')]), at=1000)
        self.make('new', result(status='pass', criteria=[criterion(1, 'pass')],
                                findings=[{'status': 'proven', 'level': 'Low'}]), at=2000)
        self.make('going')  # no result yet
        status, v = self.get('/api/qa/runs')
        self.assertEqual(status, 200)
        self.assertEqual([r['id'] for r in v['runs']], ['new', 'old'])
        self.assertEqual(v['runs'][0], {'id': 'new', 'at': 2000, 'ticket': '001', 'project': 'app', 'commit': 'abc123',
                                        'status': 'pass', 'reason': None, 'findings': 1, 'damaged': False,
                                        'counts': {'pass': 1, 'fail': 0, 'could not check': 0}})
        self.assertEqual(v['runs'][1]['counts'], {'pass': 1, 'fail': 0, 'could not check': 1})

    def test_one_run(self):
        folder = self.reports / 'a1'
        other = self.make('b2', result(), shots=['c01.png'])
        finding = {'status': 'suspected', 'level': 'Medium', 'kind': 'cut off', 'screen': 'Home', 'what': 'w',
                   'evidence': 'e', 'screenshot': str(other / 'c01.png'), 'variants': ['dark']}
        self.make('a1', result(criteria=[criterion(1, 'fail', str(folder / 'c01.png')),
                                         criterion(2, 'fail', str(folder / '..' / 'b2' / 'c01.png')),
                                         criterion(3, 'fail', '/etc/hosts'),
                                         criterion(4, 'fail', str(folder / 'link.png'))], findings=[finding]),
                  shots=['c01.png'])
        (folder / 'link.png').symlink_to(other / 'c01.png')
        status, v = self.get('/api/qa/run?id=a1')
        self.assertEqual(status, 200, v)
        self.assertEqual([c['screenshot'] for c in v['criteria']], ['c01.png', None, None, None])
        self.assertEqual(v['criteria'][0]['steps'], [{'phase': 'go', 'step': 'tap Go', 'done': True}])
        self.assertEqual(v['criteria'][0]['evidence'], ['seen'])
        self.assertIn('Home', v['criteria'][0]['observed'])
        self.assertEqual((v['findings'][0]['screenshot'], v['findings'][0]['variants'], v['findings'][0]['also']),
                         (None, ['dark'], []))
        self.assertEqual(self.get('/api/qa/shot?id=a1&file=c01.png'), (200, PNG))

    def test_an_older_run_has_no_project(self):
        data = result()
        del data['project']
        self.make('a1', data)
        self.assertEqual(self.get('/api/qa/run?id=a1')[1]['project'], '')

    def test_a_missing_run_and_a_damaged_one_are_told_apart(self):
        self.make('good', result(), at=1000)
        for run, data in (('text', 'not json'), ('list', []), ('types', result(criteria='many')),
                          ('verdict', result(criteria=[criterion(1, 'maybe')])), ('nan', '{"status": NaN}'),
                          ('deep', '[' * 100000), ('large', ' ' * (qa_runs.MAX_RESULT + 1))):
            self.make(run, data)
            status, v = self.get(f'/api/qa/run?id={run}')
            self.assertEqual(status, 422, run)
            self.assertIn('damaged', v['error'])
        status, v = self.get('/api/qa/runs')
        self.assertEqual(status, 200)
        self.assertEqual(sorted(r['id'] for r in v['runs'] if r['damaged']),
                         ['deep', 'large', 'list', 'nan', 'text', 'types', 'verdict'])
        self.assertTrue(all(r['reason'] for r in v['runs'] if r['damaged']))
        status, v = self.get('/api/qa/run?id=gone')
        self.assertEqual(status, 404)
        self.assertNotIn('damaged', v['error'])

    def test_a_request_reaches_no_file_outside_the_run(self):
        folder = self.make('a1', result(), shots=['c01.png'])
        (self.data / 'qa' / 'secret.png').write_bytes(PNG)
        (folder / 'link.png').symlink_to(self.data / 'qa' / 'secret.png')
        (folder / 'sub').mkdir()
        (folder / 'sub' / 'in.png').write_bytes(PNG)
        (folder / 'folder.png').mkdir()
        (self.reports / 'linked').symlink_to(folder)
        for name in ('../secret.png', '..', '.png', 'sub/in.png', str(folder / 'c01.png'), 'sub\\in.png',
                     '%2e%2e%2fsecret.png', 'c01.png\0', 'result.json', 'report.md', ''):
            status, v = self.get(f'/api/qa/shot?id=a1&file={quote(name, safe="")}')
            self.assertEqual(status, 400, name)
        self.assertEqual(self.get('/api/qa/shot?id=a1&file=..%2Fsecret.png')[0], 400)
        for name in ('link.png', 'folder.png', 'none.png'):
            self.assertEqual(self.get(f'/api/qa/shot?id=a1&file={name}')[0], 404, name)
        for run in ('..', '.', '../reports/a1', '%2e%2e', 'a1/..', ''):
            self.assertEqual(self.get(f'/api/qa/run?id={quote(run, safe="")}')[0], 400, run)
            self.assertEqual(self.get(f'/api/qa/shot?id={quote(run, safe="")}&file=c01.png')[0], 400, run)
        self.assertEqual(self.get('/api/qa/run?id=linked')[0], 404)
        self.assertEqual(self.get('/api/qa/shot?id=linked&file=c01.png')[0], 404)
        self.assertEqual([r['id'] for r in self.get('/api/qa/runs')[1]['runs']], ['a1'])

    def test_a_symlinked_result_is_damaged_and_not_followed(self):
        other = self.make('b2', result(ticket='secret'))
        folder = self.make('a1')
        (folder / 'result.json').symlink_to(other / 'result.json')
        status, v = self.get('/api/qa/run?id=a1')
        self.assertEqual(status, 422)
        self.assertNotIn('secret', v['error'])


class SeededQaRunsTest(QaRunsCase):
    def seed(self):
        spec = importlib.util.spec_from_file_location('sample_seed_qa', ROOT / 'sample' / 'seed.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mod.main(['--seed', '--data', str(self.data)]), 0)

    def test_the_demo_runs(self):
        mine = self.make('0123456789abcdef', result(ticket='mine'), at=1000)
        before = (mine / 'result.json').read_bytes()
        self.seed()
        self.seed()  # twice is the same as once
        self.assertEqual((mine / 'result.json').read_bytes(), before)
        self.assertEqual(len(list(self.reports.iterdir())), 4)
        runs = self.get('/api/qa/runs')[1]['runs']
        self.assertEqual(len(runs), 4)
        self.assertFalse(any(r['damaged'] for r in runs))
        verdicts, statuses, steps, observed, shots = set(), set(), 0, 0, 0
        for r in runs:
            v = self.get(f'/api/qa/run?id={r["id"]}')[1]
            verdicts |= {c['verdict'] for c in v['criteria']}
            statuses |= {f['status'] for f in v['findings']}
            steps += sum(len(c['steps']) for c in v['criteria'])
            observed += sum(1 for c in v['criteria'] if c['observed'])
            sweep = (v['sweep'] or {}).get('checked') or []
            for entry in v['criteria'] + v['findings'] + sweep:
                if entry['screenshot']:
                    status, data = self.get(f'/api/qa/shot?id={r["id"]}&file={entry["screenshot"]}')
                    self.assertEqual((status, data[:4]), (200, b'\x89PNG'))
                    shots += 1
        shown = [e for r in runs for c in self.get(f'/api/qa/run?id={r["id"]}')[1]['criteria'] for e in c['evidence']
                 if r['ticket'] != 'mine']
        self.assertTrue(shown)  # the demo's evidence is in the form a run writes, so the page has words for it
        self.assertTrue(all(e.startswith('Looked for a visible element') for e in shown), shown)
        self.assertEqual(verdicts, {'pass', 'fail', 'could not check'})
        self.assertEqual(statuses, {'proven', 'suspected'})
        self.assertTrue(steps and observed and shots)


if __name__ == '__main__':
    unittest.main()
