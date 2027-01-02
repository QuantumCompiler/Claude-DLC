"""The tester started from the app: asking first, one run at a time, stop, a run that dies, what a phone is offered, the
server with no session, and the runner with a made-up Claude. No model and no simulator."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401  (puts scripts/ on the path)

import tester_server
from counsel_core import phone, qa_tester, qa_tests
from qa_core import Stopped, background, library, record, smoke, tester

ROOT = Path(__file__).resolve().parent.parent

FAKE = '''#!{python}
import json, os, signal, sys
from pathlib import Path
argv = sys.argv[1:]
folder = Path(json.loads(argv[argv.index('--mcp-config') + 1])['mcpServers']['tester']['env']['FOUNDRY_TESTER_RUN'])
plan = json.loads((folder / 'fake.json').read_text())
(folder / 'argv.json').write_text(json.dumps(argv))

def live(phase):
    (folder / 'live.json').write_text(json.dumps(dict(plan['live'], pid=os.getpid(), phase=phase)))

def end(*_):
    live('ended')
    sys.exit(0)

signal.signal(signal.SIGTERM, end)
if plan.get('die'):
    print('no such model', file=sys.stderr)
    sys.exit(1)
live('running')
for line in sys.stdin:
    with open(folder / 'said.txt', 'a') as said:
        said.write(json.loads(line)['message']['content'] + '\\n')
    if plan['answers']:
        print(json.dumps({{'type': 'result', 'result': plan['answers'].pop(0)}}), flush=True)
live('ended')
'''


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        env = mock.patch.dict(os.environ, {'CLAUDE_PLUGIN_DATA': str(self.temp / 'data'), 'HOME': str(self.temp),
                                           'FOUNDRY_QA_CLAUDE_BIN': ''})
        env.start()
        self.addCleanup(env.stop)
        folder = self.temp / 'pantry'
        git = ['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-C', str(folder)]
        subprocess.run(['git', 'init', '-q', str(folder)], check=True)
        (folder / 'App.swift').write_text('struct App {}\n')
        subprocess.run([*git, 'add', 'App.swift'], check=True)
        subprocess.run([*git, 'commit', '-qm', 'one'], check=True)
        self.root = library._root(folder)
        self.id = library._id(self.root)


class Starting(Base):
    def setUp(self):
        super().setUp()
        os.environ['FOUNDRY_QA_CLAUDE_BIN'] = '/usr/bin/true'
        axe = mock.patch.object(smoke, 'why_not', return_value=None)
        axe.start()
        self.addCleanup(axe.stop)
        qa_tester._asked.clear()
        self.spawned = []
        real = subprocess.Popen

        def popen(argv, *a, **k):  # git still runs: only the tester's own process is replaced
            if '_tester' not in argv:
                return real(argv, *a, **k)
            self.spawned.append((argv, k))
            return mock.Mock()
        spawn = mock.patch.object(qa_tester.subprocess, 'Popen', popen)
        spawn.start()
        self.addCleanup(spawn.stop)

    def start(self, yes=(), account=None, request='try signing up'):
        return qa_tester.start(str(self.root), self.id, request, yes, account)

    def spec(self):
        work, = (self.temp / 'data' / 'qa' / 'tester-app').iterdir()
        return work, json.loads((work / 'spec.json').read_text())

    def test_the_project_it_was_opened_from_is_offered(self):
        got = qa_tester.projects(str(self.root))
        self.assertEqual([(p['id'], p['name']) for p in got['projects']], [(self.id, 'pantry')])
        self.assertIn('no shell', got['notice'])

    def test_it_asks_before_building_and_starts_only_on_the_yes(self):
        answer = self.start()
        self.assertEqual((answer['status'], answer['ask']), ('ask', 'run'))
        self.assertIn(str(self.root), answer['line'])
        self.assertEqual(self.spawned, [])
        self.assertEqual(self.start(['run'])['status'], 'started')
        argv, how = self.spawned[0]
        self.assertEqual(argv[-2], '_tester')
        self.assertTrue(how['start_new_session'])
        work, spec = self.spec()
        self.assertEqual((spec['request'], spec['asked'], spec['allow_network'], spec['account']),
                         ('try signing up', True, False, None))
        self.assertEqual(stat.S_IMODE((work / 'spec.json').stat().st_mode), 0o600)

    def test_a_yes_nothing_asked_for_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'nothing asked'):
            self.start(['run'])
        self.start()
        with self.assertRaisesRegex(ValueError, 'nothing asked'):
            self.start(['run', 'network'])
        self.assertEqual(self.spawned, [])

    def test_a_yes_does_not_cover_what_was_not_shown(self):
        settings = self.root / '.claude' / 'foundry'
        settings.mkdir(parents=True)
        (settings / 'qa.toml').write_text('[taps]\nallow = ["Add $5"]\n')
        first = self.start()['line']
        self.assertIn('Add $5', first)
        (settings / 'qa.toml').write_text('[taps]\nallow = ["Add $5", "Bet $9"]\n')
        again = self.start(['run'])
        self.assertEqual(again['status'], 'ask')
        self.assertIn('Bet $9', again['line'])
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-C', str(self.root), 'commit',
                        '-qm', 'two', '--allow-empty'], check=True)
        self.assertEqual(self.start(['run'])['status'], 'ask')
        self.assertEqual(self.spawned, [])
        self.assertEqual(self.start(['run'])['status'], 'started')
        self.assertEqual(self.spec()[1]['allow'], ['Add $5', 'Bet $9'])

    def test_a_test_account_only_when_it_was_made_for_this(self):
        pair = {'email': 'test@example.com', 'password': 'made-up'}
        with self.assertRaisesRegex(ValueError, 'made for this'):
            self.start(account=pair)
        with self.assertRaisesRegex(ValueError, 'both'):
            self.start(account={'email': 'test@example.com', 'made_for_this': True})
        self.start(account=pair | {'made_for_this': True})
        self.start(['run'], pair | {'made_for_this': True})
        self.assertEqual(self.spec()[1]['account'], ['test@example.com', 'made-up'])
        self.assertNotIn('made-up', (self.temp / 'data' / 'qa' / 'page-tester.json').read_text())

    def test_a_request_and_a_project_are_checked(self):
        for project, request in (('0' * 16, 'test it'), (str(self.root), 'test it'), (self.id, ''), (self.id, 'x' * 601),
                                 (None, 'test it')):
            with self.subTest(project=project, request=request[:10]):
                with self.assertRaises(ValueError):
                    qa_tester.start(str(self.root), project, request)

    def test_a_second_start_while_one_runs_is_refused(self):
        held = qa_tester._lock()
        self.addCleanup(os.close, held)
        with self.assertRaisesRegex(ValueError, 'running already'):
            self.start()
        with mock.patch.object(qa_tests, '_here', return_value=self.root), \
                mock.patch.object(library, '_names', return_value=['7']):
            with self.assertRaisesRegex(ValueError, 'already going'):
                qa_tests.run(self.id, '7')

    def test_not_while_a_tests_page_run_is_going(self):
        self.start()
        held = qa_tests._lock()
        self.addCleanup(os.close, held)
        with self.assertRaisesRegex(ValueError, 'already going'):
            self.start(['run'])

    def test_stop_asks_the_run_to_end_and_only_while_it_goes(self):
        with self.assertRaisesRegex(ValueError, 'not running'):
            qa_tester.stop()
        self.start()
        self.start(['run'])
        work, _ = self.spec()
        held = qa_tester._lock()
        try:
            got = qa_tester.stop()['run']
        finally:
            os.close(held)
        self.assertTrue((work / 'stop').exists())
        self.assertTrue(got['running'] and got['stopping'])

    def test_a_run_that_dies_says_so_and_its_simulator_is_swept(self):
        self.start()
        self.start(['run'])  # the made-up process holds no lock: it is as if it had died
        work, _ = self.spec()
        (work / 'runner.err').write_text('Traceback: boom')
        with mock.patch.object(record, 'sweep') as sweep:
            got = qa_tester.state()['run']
            again = qa_tester.state()['run']
        sweep.assert_called_once()
        self.assertFalse(got['running'])
        self.assertEqual(got['end']['status'], 'could not run')
        self.assertIn('boom', got['end']['reason'])
        self.assertEqual(again['end'], got['end'])
        self.assertFalse((work / 'spec.json').exists())


class Runs(Base):
    def report(self, name='r1', **more):
        folder = self.temp / 'data' / 'qa' / 'reports' / name
        folder.mkdir(parents=True)
        (folder / 'tester.json').write_text(json.dumps(
            {'format': 'foundry-qa-tester', 'version': 1, 'request': 'test it', 'ended': 'finished', 'steps': 3,
             'minutes': 1, 'project': 'pantry', 'problems': [{'number': 1, 'kind': 'broken', 'title': 'Nothing saves'},
                                                            {'number': 2, 'kind': 'untried', 'title': 'Buy'}], **more}))
        (folder / 'screen-001.jpg').write_bytes(b'jpg')
        return folder

    def test_the_runs_one_run_and_its_screenshot(self):
        self.report()
        row, = qa_tester.listing()['runs']
        self.assertEqual((row['id'], row['problems'], row['steps']), ('r1', 1, 3))
        self.assertEqual(qa_tester.detail('r1')['problems'][0]['title'], 'Nothing saves')
        self.assertEqual(qa_tester.shot('r1', 'screen-001.jpg'), b'jpg')

    def test_nothing_outside_the_reports_is_read(self):
        folder = self.report()
        (self.temp / 'secret.jpg').write_bytes(b'no')
        (folder / 'screen-002.jpg').symlink_to(self.temp / 'secret.jpg')
        for run, name in (('r1', '../tester.json'), ('r1', 'tester.json'), ('r1', 'screen-002.jpg'),
                          ('..', 'screen-001.jpg'), ('../r1', 'screen-001.jpg'), (str(folder), 'screen-001.jpg')):
            with self.subTest(run=run, name=name):
                with self.assertRaises(ValueError):
                    qa_tester.shot(run, name)

    def test_the_report_writes_what_the_page_shows(self):
        one = tester.Tester(mock.Mock(problems=[]), 'b', self.temp / 'out', 'test it', clock=lambda: 0)
        one.problems = [{'kind': 'odd', 'title': 't', 'detail': 'd', 'times': [True, True], 'steps': ['Step 1: x'],
                         'screenshot': 'screen-001.jpg', 'path': [], 'mark': None}]
        one._summary('finished')
        data = json.loads((self.temp / 'out' / 'tester.json').read_text())
        self.assertEqual((data['format'], data['ended'], data['problems'][0]['number']), ('foundry-qa-tester', 'finished', 1))
        self.assertNotIn('path', data['problems'][0])


class Phone(unittest.TestCase):
    def test_a_phone_can_neither_start_nor_stop(self):
        for may_write in (False, True):
            for path in ('/api/tester/start', '/api/tester/stop'):
                self.assertIsNotNone(phone.allowed('POST', path, may_write))
        self.assertIsNotNone(phone.allowed('GET', '/api/tester/state', False))

    def test_a_phones_page_offers_neither_button(self):
        page = (ROOT / 'app' / 'src' / 'views' / 'Tester.tsx').read_text(encoding='utf-8')
        self.assertIn('{PHONE ? <span style={DIM}>The tester is started and stopped on your Mac.</span>', page)
        self.assertIn('{!PHONE && <div><Button disabled={live.stopping} onClick={stop}>Stop</Button></div>}', page)
        self.assertEqual(page.count('<Start '), 1)
        self.assertEqual(page.count('onClick={stop}'), 1)


def request(name, **arguments):
    return {'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}}


class NoSession(Base):
    def setUp(self):
        super().setUp()
        self.folder = self.temp / 'work'
        self.folder.mkdir()
        background.write(self.folder / 'spec.json', {'project': str(self.root), 'request': 'test it', 'asked': True,
                                                     'account': ['a@example.com', 'made-up']})
        self.server = tester_server.Server(str(self.folder))

    def live(self):
        return json.loads((self.folder / 'live.json').read_text())

    def made(self):
        one = tester.Tester(mock.Mock(problems=[]), 'b', self.temp / 'out', 'test it', clock=lambda: 0)
        one.look = mock.Mock(return_value=('a screen', self.picture()))
        return one

    def picture(self):
        file = self.temp / 'p.jpg'
        file.write_bytes(b'jpg')
        return file

    def test_only_the_guards_tools_exist(self):
        tools = self.server.handle({'id': 1, 'method': 'tools/list'})['result']['tools']
        self.assertEqual(sorted(t['name'] for t in tools), sorted(background.TOOLS))
        with mock.patch.object(tester, 'start') as start:
            for name in ('start', 'stop', 'progress'):
                self.assertTrue(self.server.handle(request(name))['result']['isError'])
        start.assert_not_called()

    def test_the_run_starts_on_the_first_tool_and_once(self):
        one = self.made()
        with mock.patch.object(tester, 'start', return_value=(one, lambda: [])) as start:
            self.server.handle(request('look'))
            self.server.handle(request('look'))
        start.assert_called_once()
        self.assertEqual(start.call_args.args[5], ('a@example.com', 'made-up'))
        self.assertFalse((self.folder / 'spec.json').exists())
        live = self.live()
        self.assertEqual((live['phase'], live['pid'], live['out']), ('running', os.getpid(), str(self.temp / 'out')))
        self.assertNotIn('made-up', (self.folder / 'live.json').read_text())

    def test_a_start_that_fails_is_recorded_and_not_tried_again(self):
        with mock.patch.object(tester, 'start', side_effect=ValueError('the build failed')) as start:
            self.server.handle(request('look'))
            answer = self.server.handle(request('act', action='tap'))
        start.assert_called_once()
        self.assertIn('the build failed', answer['result']['content'][0]['text'])
        self.assertIn('the build failed', self.live()['error'])

    def test_buttons_that_were_not_agreed_to_start_nothing(self):
        background.write(self.folder / 'spec.json', {'project': str(self.root), 'request': 'test it', 'asked': True,
                                                     'allow': [], 'questions': {}})
        one, close = self.made(), mock.Mock(return_value=[])
        one.allow = ['Bet $9']
        with mock.patch.object(tester, 'start', return_value=(one, close)):
            answer = self.server.handle(request('look'))
        close.assert_called_once()
        self.assertIn('not the ones you agreed to', answer['result']['content'][0]['text'])

    def test_a_server_started_again_leaves_the_ended_run_as_it_was(self):
        with mock.patch.object(tester, 'start', return_value=(self.made(), lambda: [])):
            self.server.handle(request('look'))
        before = (self.folder / 'live.json').read_text()
        again = tester_server.Server(str(self.folder))
        with mock.patch.object(tester, 'start') as start:
            answer = again.handle(request('look'))
        again.live('ended')
        start.assert_not_called()
        self.assertIn('has ended', answer['result']['content'][0]['text'])
        self.assertEqual((self.folder / 'live.json').read_text(), before)

    def test_a_stop_while_building_is_not_swallowed(self):
        with mock.patch.object(tester, 'start', side_effect=Stopped('SIGTERM')):
            with self.assertRaises(Stopped):
                self.server.handle(request('look'))


class Runner(Base):
    def run_with(self, plan, request='test it', stop=False):
        folder = self.temp / 'work'
        folder.mkdir()
        binary = self.temp / 'claude'
        binary.write_text(FAKE.format(python=sys.executable))
        binary.chmod(0o755)
        plan.setdefault('live', {'steps': 3, 'problems': []})
        if plan['live']:
            plan['live'].setdefault('out', str(self.temp / 'out'))
        (folder / 'fake.json').write_text(json.dumps(plan))
        background.write(folder / 'spec.json', {'request': request, 'budget': 2})
        if stop:
            def stopping():
                while not (folder / 'said.txt').exists():
                    time.sleep(0.05)
                (folder / 'stop').touch()
            threading.Thread(target=stopping, daemon=True).start()
        end = background.run(folder, self.temp / 'data', binary=str(binary), grace=10)
        self.folder = folder
        return end

    def said(self):
        return (self.folder / 'said.txt').read_text().splitlines()

    def test_the_words_a_session_would_give_it(self):
        problem = {'kind': 'broken', 'title': 'x', 'times': []}
        end = self.run_with({'answers': ['MORE', 'DONE', 'DONE', 'CHECKED'],
                             'live': {'steps': 5, 'untried': 2, 'problems': [problem]}})
        self.assertEqual((end['status'], end['reason']), ('ended', None))
        self.assertEqual(self.said(), ['test it', 'go on', 'go on: there are controls not tried', 'check your problems'])
        self.assertEqual(json.loads((self.folder / 'end.json').read_text()), end)
        self.assertFalse((self.folder / 'spec.json').exists())

    def test_claude_gets_no_tool_but_the_guards(self):
        self.run_with({'answers': ['DONE']}, request='try signing up')
        argv = json.loads((self.folder / 'argv.json').read_text())
        after = {a: argv[i + 1] for i, a in enumerate(argv[:-1]) if a.startswith('--')}
        self.assertEqual(after['--tools'], '')
        self.assertEqual(after['--setting-sources'], '')
        self.assertEqual(after['--permission-mode'], 'dontAsk')
        self.assertEqual(after['--max-budget-usd'], '2.0')
        self.assertIn('--strict-mcp-config', argv)
        self.assertEqual(after['--allowedTools'], ','.join(f'mcp__tester__{t}' for t in background.TOOLS))
        self.assertEqual(list(json.loads(after['--mcp-config'])['mcpServers']), ['tester'])
        for risky in ('--dangerously-skip-permissions', '--add-dir', '--plugin-dir'):
            self.assertNotIn(risky, argv)
        self.assertNotIn('mcp__plugin', after['--system-prompt'].split('\n', 1)[0])

    def test_an_answer_with_no_run_is_not_a_run(self):
        end = self.run_with({'answers': ['DONE'], 'live': {}})
        self.assertEqual(end['status'], 'could not run')
        self.assertIn('never started', end['reason'])

    def test_stop_ends_the_run(self):
        end = self.run_with({'answers': []}, stop=True)
        self.assertEqual((end['status'], end['reason']), ('stopped', None))
        self.assertEqual(json.loads((self.folder / 'live.json').read_text())['phase'], 'ended')

    def test_a_claude_that_dies_is_not_a_run(self):
        end = self.run_with({'die': True, 'live': {}, 'answers': []})
        self.assertEqual(end['status'], 'could not run')
        self.assertIn('claude.err', end['reason'])


if __name__ == '__main__':
    unittest.main()
