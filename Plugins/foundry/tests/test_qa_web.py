"""Web QA with no network, no browser and no npm: the install, the server, the request filter, the elements and the
verdicts on saved reads, and the command line. Node, where there is one, runs the driver against a stub Playwright."""
import contextlib
import http.client
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import qa  # noqa: E402
from qa_core import axe, drive, model, observe, plan, verdict, web, web_device, web_install, web_server  # noqa: E402

SAMPLE = ROOT / 'sample' / 'qa' / 'web'
DRIVER = ROOT / 'scripts' / 'qa_core' / 'web_driver.js'

NPM = '''import json, os, sys
from pathlib import Path
with open(os.environ['STUB_LOG'], 'a') as f:
    f.write(json.dumps(['npm', sys.argv[1:], os.getcwd(), os.environ.get('npm_config_registry')]) + chr(10))
for name in ('playwright', 'playwright-core'):
    folder = Path('node_modules') / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'package.json').write_text(json.dumps({'version': '1.66.1'}))
(Path('node_modules') / 'playwright-core' / 'browsers.json').write_text(
    json.dumps({'browsers': [{'name': 'chromium-headless-shell', 'revision': '1234'}]}))
'''
NODE = '''import json, os, sys
from pathlib import Path
with open(os.environ['STUB_LOG'], 'a') as f:
    f.write(json.dumps(['node', sys.argv[1:], os.getcwd(), os.environ['PLAYWRIGHT_BROWSERS_PATH']]) + chr(10))
folder = Path(os.environ['PLAYWRIGHT_BROWSERS_PATH']) / 'chromium_headless_shell-1234'
folder.mkdir(parents=True, exist_ok=True)
(folder / 'INSTALLATION_COMPLETE').write_text('')
'''


class Temporary(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()

    def patch(self, **env):
        patched = mock.patch.dict(os.environ, env)
        patched.start()
        self.addCleanup(patched.stop)

    def command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = qa.main(['web', *args])
        return code, out.getvalue(), err.getvalue()


class InstallTest(Temporary):
    def setUp(self):
        super().setUp()
        stubs = self.tmp / 'bin'
        stubs.mkdir()
        for name, body in (('npm', NPM), ('node', NODE)):
            (stubs / name).write_text(f'#!{sys.executable}\n{body}')
            (stubs / name).chmod(0o755)
        self.log = self.tmp / 'log'
        self.log.write_text('')
        self.patch(PATH=str(stubs), HOME=str(self.tmp / 'home'), CLAUDE_PLUGIN_DATA=str(self.tmp / 'data'),
                   STUB_LOG=str(self.log))

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_without_a_yes_nothing_is_installed(self):
        code, out, _ = self.command('install')
        said = json.loads(out)
        self.assertEqual((code, said['status']), (3, 'ask'))
        self.assertIn('1.66.1', said['line'])
        self.assertEqual(said['commands'], ['npm ci --ignore-scripts --no-audit --no-fund',
                                            'node node_modules/playwright/cli.js install --only-shell chromium'])
        self.assertEqual(self.calls(), [])
        self.assertFalse(web_install.folder().exists())

    def test_with_a_yes_the_pinned_commands_run(self):
        code, out, err = self.command('install', '--yes')
        self.assertEqual(code, 0, out + err)
        npm, node = self.calls()
        folder = str(web_install.folder())
        self.assertEqual(npm, ['npm', ['ci', '--ignore-scripts', '--no-audit', '--no-fund'], folder,
                               'https://registry.npmjs.org/'])
        self.assertEqual(node, ['node', ['node_modules/playwright/cli.js', 'install', '--only-shell', 'chromium'],
                                folder, str(web_install.folder() / 'browsers')])
        for name in ('package.json', 'package-lock.json'):
            self.assertEqual((web_install.folder() / name).read_bytes(),
                             (ROOT / 'assets' / 'qa-web' / name).read_bytes())
        self.assertIsNone(web_install.problem())

    def test_a_cached_browser_of_the_revision_is_copied(self):
        cached = self.tmp / 'home' / 'Library' / 'Caches' / 'ms-playwright' / 'chromium_headless_shell-1234'
        cached.mkdir(parents=True)
        (cached / 'INSTALLATION_COMPLETE').write_text('')
        code, out, _ = self.command('install', '--yes')
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)['copied_from_cache'])
        self.assertEqual([c[0] for c in self.calls()], ['npm'])
        self.assertFalse((web_install.browsers() / cached.name).is_symlink())

    def test_other_commands_refuse_and_install_nothing(self):
        for args in (('verify', '--dir', 'x', '--plan', 'y'), ('run', '--dir', 'x', '--ticket', 'y')):
            code, out, _ = self.command(*args)
            self.assertEqual(code, 2)
            self.assertIn('web install', json.loads(out)['reason'])
        self.assertEqual(self.calls(), [])

    def test_another_version_is_refused(self):
        self.command('install', '--yes')
        (web_install.folder() / 'node_modules' / 'playwright' / 'package.json').write_text('{"version": "1.0.0"}')
        self.assertIn('1.0.0, not 1.66.1', web_install.problem())

    def test_the_shipped_version(self):
        for name in ('package.json', 'package-lock.json'):
            text = (ROOT / 'assets' / 'qa-web' / name).read_text()
            self.assertIn(f'"playwright": "{web_install.VERSION}"', text)


class ServerTest(Temporary):
    def setUp(self):
        super().setUp()
        self.site = self.tmp / 'site'
        (self.site / 'sub').mkdir(parents=True)
        (self.site / 'index.html').write_text('home')
        (self.site / 'sub' / 'a.json').write_text('{}')
        (self.tmp / 'secret').write_text('secret')
        (self.site / 'out').symlink_to(self.tmp / 'secret')
        (self.site / 'up').symlink_to(self.tmp)

    def ask(self, origin, method, path, host=None):
        connection = http.client.HTTPConnection(origin.split('//')[1], timeout=10)
        try:
            connection.request(method, path, headers={'Host': host} if host else {})
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def test_get_and_head_of_a_copy_only(self):
        with web_server.served(self.site) as origin:
            self.assertRegex(origin, r'^http://127\.0\.0\.1:\d+$')
            self.assertEqual(self.ask(origin, 'GET', '/'), (200, b'home'))
            self.assertEqual(self.ask(origin, 'HEAD', '/sub/a.json'), (200, b''))
            (self.site / 'index.html').write_text('changed')
            self.assertEqual(self.ask(origin, 'GET', '/index.html?x=1'), (200, b'home'))
            for method in ('POST', 'PUT', 'DELETE', 'PATCH', 'OPTIONS'):
                self.assertEqual(self.ask(origin, method, '/')[0], 405, method)
            for path in ('/sub', '/sub/', '/../secret', '/%2e%2e/secret', '/sub/..%2f..%2fsecret', '/out',
                         '/up/secret', '//etc/hosts', '/a%00'):
                self.assertEqual(self.ask(origin, 'GET', path)[0], 404, path)
            self.assertEqual(self.ask(origin, 'GET', '/', host='evil.test')[0], 403)
        with self.assertRaises(OSError):
            self.ask(origin, 'GET', '/')

    def test_a_folder_without_a_page_is_refused(self):
        with self.assertRaises(web.QaError):
            with web_server.served(self.tmp):
                pass


# a Playwright that records what it is asked, for the driver
STUB = '''
const fs = require('fs');
const log = (v) => fs.appendFileSync(process.env.STUB_LOG, JSON.stringify(v) + '\\n');
const page = { on: () => {}, goto: async (u) => log(['goto', u]), waitForLoadState: async () => {} };
const context = {
  on: () => {},
  newPage: async () => page,
  route: async (glob, handler) => {
    for (const url of ['http://127.0.0.1:5/a', 'http://127.0.0.1:6/a', 'http://localhost:5/', 'https://example.com/',
      'ws://127.0.0.1:5/']) {
      await handler({ request: () => ({ url: () => url }), continue: () => log(['go', url]),
        abort: () => log(['abort', url]) });
    }
  },
  routeWebSocket: async (match, handler) => handler({ close: () => log(['socket closed', match.test('ws://x/')]) }),
};
module.exports = { chromium: {
  launch: async (o) => { log(['launch', o]); return {
    newContext: async (c) => { log(['context', c]); return context; }, close: async () => log(['close']) }; },
} };
'''


@unittest.skipUnless(shutil.which('node'), 'there is no Node')
class DriverTest(Temporary):
    def test_a_new_browser_reaches_only_its_server(self):
        stub, log = self.tmp / 'stub.js', self.tmp / 'log'
        stub.write_text(STUB)
        log.write_text('')
        self.patch(STUB_LOG=str(log), CLAUDE_PLUGIN_DATA=str(self.tmp / 'data'))
        device = web_device.Browser('http://127.0.0.1:5', [shutil.which('node'), str(DRIVER), str(stub)])
        try:
            device.open()
            device.open()
            with self.assertRaises(web.QaError):
                device._call('evaluate', text='1')
        finally:
            device.stop()
        said = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual([s[1] for s in said if s[0] == 'go'], ['http://127.0.0.1:5/a'] * 2)
        self.assertEqual(len([s for s in said if s[0] == 'abort']), 8)
        context = next(s[1] for s in said if s[0] == 'context')
        self.assertEqual((context['serviceWorkers'], context['acceptDownloads']), ('block', False))
        self.assertNotIn('storageState', context)
        self.assertIn(['socket closed', True], said)
        self.assertEqual(len([s for s in said if s[0] == 'launch']), 2)
        self.assertEqual(len([s for s in said if s[0] == 'close']), 2)


def png(path: Path, width: int, height: int, boxes: list) -> None:
    """White, with stripes in each box."""
    rows = []
    for y in range(height):
        row = bytearray(b'\xff' * width * 3)
        for x0, y0, w, h in boxes:
            if y0 <= y < y0 + h:
                for x in range(x0, x0 + w, 4):
                    row[x * 3:x * 3 + 6] = b'\x00' * 6
        rows.append(b'\x00' + bytes(row))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))


def node(kind, label, y, height=30):
    return {'type': kind, 'AXLabel': label, 'AXValue': None, 'AXUniqueId': None, 'enabled': True,
            'frame': {'x': 0, 'y': y, 'width': 200 if height else 0, 'height': height}}


class Pages:
    """A device that answers from a list of nodes."""

    def __init__(self, nodes, covered=()):
        self.nodes, self.covered, self.notes = nodes, covered, set()

    def describe(self, point=None):
        if point is None:
            return {'type': 'Application', 'AXLabel': 'Page', 'children': self.nodes,
                    'frame': {'x': 0, 'y': 0, 'width': 200, 'height': 300}}
        return [n for n in self.nodes if n['AXLabel'] not in self.covered
                and n['frame']['y'] <= point[1] < n['frame']['y'] + n['frame']['height']]

    def screenshot(self, path):
        png(Path(path), 200, 300, [(0, n['frame']['y'], 200, 30) for n in self.nodes
                                   if n['frame']['height'] and n['AXLabel'] not in self.covered])


class VerdictTest(Temporary):
    PLAN = {'id': 'c', 'start': [{'visible': {'label': 'Inbox', 'type': 'Heading'}}],
            'action': [{'tap': {'label': 'Sync'}}], 'screen': {'visible': {'label': 'Inbox', 'type': 'Heading'}},
            'expect': [{'visible': {'label': 'Sync finished'}}]}
    BEFORE = [node('Heading', 'Inbox', 70), node('Button', 'Sync', 120)]

    def read(self, nodes, t=0, covered=()):
        return observe.read(Pages(nodes, covered), self.PLAN, True, t, self.tmp / 'shot.png')

    def judge(self, after, covered=()):
        before = self.read(self.BEFORE)
        step = {'step': self.PLAN['action'][0], 'phase': 'action', 'read': before, 'done': True, 'problem': None}
        trace = {'problem': None, 'before': [before, before], 'peek': [], 'steps': [step], 'crashed': False,
                 'wait_seconds': 10, 'after': [self.read(after, t, covered) for t in (1, 11)]}
        return verdict.judge(self.PLAN, trace)

    def test_the_elements_have_the_form_of_axe(self):
        found = axe.elements(Pages([node('Button', 'Sync', 120), node('StaticText', 'gone', 0, 0)]).describe())
        self.assertEqual([(e['type'], e['label'], e['on_screen']) for e in found],
                         [('Application', 'Page', True), ('Button', 'Sync', True), ('StaticText', 'gone', False)])

    def test_the_verdicts(self):
        result = node('StaticText', 'Sync finished', 170)
        self.assertEqual(self.judge(self.BEFORE + [result])['verdict'], verdict.PASS)
        self.assertEqual(self.judge(self.BEFORE)['verdict'], verdict.FAIL)
        self.assertEqual(self.judge(self.BEFORE + [result], covered=('Sync finished',))['verdict'], verdict.UNSURE)
        hidden = node('StaticText', 'Sync finished', 0, 0)
        self.assertEqual(self.judge(self.BEFORE + [hidden])['verdict'], verdict.UNSURE)

    def test_a_fail_is_held_back_where_the_elements_tell_less(self):
        failed = {'verdict': verdict.FAIL, 'reason': 'still false', 'evidence': []}
        self.assertEqual(web.held_back(failed, set()), failed)
        self.assertEqual(web.held_back(failed, {'a canvas'})['verdict'], verdict.UNSURE)
        crashed = failed | {'reason': 'the app crashed'}
        self.assertEqual(web.held_back(crashed, {'a canvas'}), crashed)


class CountTest(Temporary):
    def test_a_ruled_out_criterion_is_counted_said_and_not_driven(self):
        said = {'You plan': {'criteria': [{'id': 'c01', 'goal': 'there', 'picture': False}]}}

        def ask(system, content, limit):
            answer = next((v for k, v in said.items() if system.startswith(k)), {'criteria': []})
            return model.Answer(json.dumps(answer), Decimal(0), None)

        words = ["Tapping Sync shows 'Sync finished'."]
        result = {'project': 'site', 'criteria': [{'id': 'c01', 'verdict': verdict.UNSURE, 'reason': None}],
                  'checkable': None}
        err = io.StringIO()
        with mock.patch.object(web, '_criterion') as tried, contextlib.redirect_stderr(err):
            web._ticket(result, mock.Mock(out=self.tmp), model.Budget(Decimal(5)), ask, words)
        tried.assert_not_called()
        self.assertEqual(result['checkable']['criteria'], 0)
        self.assertIn('QA can check 0 of 1 criterion', err.getvalue())


class PromptTest(Temporary):
    def test_the_models_are_told_it_is_a_web_page(self):
        systems = []

        def ask(system, content, limit):
            systems.append(system)
            return model.Answer(json.dumps({'criteria': []}), Decimal(0), None)

        result = {'project': 'site', 'criteria': [{'id': 'c01', 'verdict': verdict.UNSURE, 'reason': None}],
                  'checkable': None}
        with contextlib.redirect_stderr(io.StringIO()):
            web._ticket(result, mock.Mock(out=self.tmp), model.Budget(Decimal(5)), ask, ["Tapping Sync shows 'Done'."])
        self.assertIn('of a web page', systems[0])
        for system in (plan.PLANNER, plan.CHECKER, drive.SYSTEM):
            self.assertNotIn('iOS', web.as_page(system))
        self.assertIn('You drive a web page', web.as_page(drive.SYSTEM))


class SampleTest(unittest.TestCase):
    def test_every_criterion_has_a_plan_that_can_pass_and_a_truth(self):
        criteria = observe.load_plan(SAMPLE / 'plan.json')
        truth = json.loads((SAMPLE / 'truth.json').read_text())['criteria']
        self.assertEqual([c['id'] for c in criteria], list(truth))
        for c in criteria:
            self.assertEqual(verdict.problems(c), [], c['id'])

    def test_the_stand_in_has_the_tickets_criteria(self):
        sys.path.insert(0, str(SAMPLE))
        self.addCleanup(sys.path.remove, str(SAMPLE))
        import importlib.util
        spec = importlib.util.spec_from_file_location('web_stand_in', SAMPLE / 'stand_in.py')
        stand_in = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(stand_in)
        words = plan.ticket_criteria(SAMPLE / 'ticket.md')
        self.assertEqual(words, list(stand_in.base.PLANS))
        for n, text in enumerate(words, 1):
            entry = {'id': f'c{n:02d}', 'text': text} | stand_in.base.PLANS[text]
            self.assertIsNone(plan.guard(entry), text)

    def test_the_proof_fails_on_a_wrong_verdict(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('web_prove', SAMPLE / 'prove.py')
        prove = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(prove)
        truth = {'a': 'pass', 'b': 'fail', 'c': 'could not check'}

        def results(*verdicts):
            return [{'id': i, 'verdict': v} for i, v in zip(truth, verdicts)]

        self.assertEqual(prove.compare(truth, results('pass', 'fail', 'could not check')), [])
        self.assertEqual(prove.compare(truth, results('could not check', 'could not check', 'could not check')), [])
        self.assertEqual(len(prove.compare(truth, results('fail', 'pass', 'pass'))), 3)
        self.assertEqual(len(prove.compare(truth, [])), 3)


if __name__ == '__main__':
    unittest.main()
