"""Starting a review on Orchestra's engine, with a stand-in for orchestra.py."""
import json
import os
import unittest
from unittest import mock

import support
import counsel
from counsel_core import engine

FAKE = '''import json, sys
data, command = sys.argv[2], sys.argv[3]
if command == 'pack-start':
    if 'off' in data:
        print(json.dumps({'error': 'Orchestra is off for this session'})); sys.exit(1)
    open(data + '/given.json', 'w').write(open(sys.argv[sys.argv.index('--input') + 1]).read())
    open(data + '/args', 'w').write(' '.join(sys.argv[3:]))
    print(json.dumps({'run_id': 'e1'}))
else:
    print(json.dumps(json.load(open(data + '/answer.json'))))
'''


class Engine(support.DataDirCase):
    STARTER = False

    def install(self, name='engine'):
        data = self.tmp / name
        script = support.write(self.tmp, 'orchestra.py', FAKE)
        data.mkdir()
        support.write(self.tmp / 'hub', 'engine.json', json.dumps({'schema': 1, 'script': str(script), 'data': str(data)}))
        patched = mock.patch.dict(os.environ, {'CLAUDE_HUB_DIR': str(self.tmp / 'hub')})
        patched.start()
        self.addCleanup(patched.stop)
        return data

    def test_without_an_engine_it_says_what_to_enable(self):
        with self.assertRaisesRegex(ValueError, 'enable the orchestra plugin'):
            engine.start({'mode': 'self'})

    def test_orchestra_off_says_what_to_turn_on(self):
        self.install('off')
        with self.assertRaisesRegex(ValueError, 'turn its `enabled` setting on'):
            engine.start({'mode': 'self'})

    def test_paths_are_made_absolute_and_the_session_is_passed(self):
        data = self.install()
        given = engine.want('self', repo='.', context=['~/notes'], base='', clone=False, routine='default')
        self.assertEqual(given, {'mode': 'self', 'repo': os.getcwd(), 'routine': 'default',
                                 'context': [os.path.expanduser('~/notes')]})
        self.assertEqual(engine.start(given, session='s1'), 'e1')
        self.assertEqual(json.loads((data / 'given.json').read_text()), given)
        self.assertIn('--pack counsel-review:review', (data / 'args').read_text())
        self.assertIn('--session s1', (data / 'args').read_text())

    def test_a_run_past_its_time_is_stopped(self):
        data = self.install()
        support.write(data, 'answer.json', json.dumps({'status': 'running'}))
        out = engine.review({'mode': 'self'}, timeout=0)
        self.assertIn('was stopped', out['error'])

    def test_the_commands_the_skill_runs(self):
        data = self.install()
        answer = {'status': 'pass', 'agents': [{'id': 'r-1', 'ok': False}], 'result': {'run_id': 'r1', 'markdown': 'M'}}
        support.write(data, 'answer.json', json.dumps(answer))
        repo = support.make_repo(self.tmp / 'repo')
        started = counsel.cmd_pack_start(counsel.parser()[0].parse_args(
            ['pack-start', '--mode', 'self', '--repo', str(repo), '--skills', 'bugs, security', '--session', 's1']))
        self.assertEqual(started, {'engine_run': 'e1'})
        self.assertEqual(json.loads((data / 'given.json').read_text())['skills'], ['bugs', 'security'])
        seen = counsel.cmd_pack_wait(counsel.parser()[0].parse_args(['pack-wait', '--run', 'e1']))
        self.assertEqual((seen['markdown'], seen['failed_agents']), ('M', ['r-1']))

    def test_a_failed_run_says_what_the_step_said(self):
        data = self.install()
        support.write(data, 'answer.json', json.dumps({'status': 'fail', 'error': 'Step prepare exited with code 1'}))
        engine.keep_reason('e1', 'no review routine named x')
        run, out = engine.begin({'mode': 'self'})
        self.assertEqual((run, out['error']), ('e1', 'no review routine named x'))

    def test_begin_returns_once_the_review_has_its_run(self):
        data = self.install()
        support.write(data, 'answer.json', json.dumps({'status': 'running', 'result': {'run_id': 'r1'}}))
        _, out = engine.begin({'mode': 'self'})
        self.assertEqual(engine.review_id(out), 'r1')


if __name__ == '__main__':
    unittest.main()
