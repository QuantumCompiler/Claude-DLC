"""The app's Tests page: the data of the saved QA tests and its changes. Made-up projects; no model, no simulator."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from counsel_core import phone, qa_tests  # noqa: E402
from qa_core import library, replay  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        env = mock.patch.dict(os.environ, {'CLAUDE_PLUGIN_DATA': str(self.temp / 'data'), 'HOME': str(self.temp)})
        env.start()
        self.addCleanup(env.stop)
        folder = self.temp / 'pantry'
        subprocess.run(['git', 'init', '-q', str(folder)], check=True)
        self.root = library._root(folder)
        self.id = library._id(self.root)
        self.save('7')
        library.remember(self.root)

    def save(self, key):
        criteria = [{'id': 'c01', 'text': 'A new item is listed.', 'action': [
            {'type': {'into': {'label': 'Password', 'type': 'TextField'}, 'text': 'hunter-two'}},
            {'tap': {'label': 'Save', 'type': 'Button'}}], 'expect': [{'visible': {'label': 'Oats'}}]}]
        data = {'format': replay.FORMAT, 'version': replay.VERSION, 'bundle_id': 'com.example.pantry',
                'commit': 'a' * 40, 'criteria_sha256': 'x', 'criteria': criteria,
                'left_out': [{'id': 'c02', 'text': 'It looks nice.', 'reason': 'only looking can settle it'}]}
        data['sha256'] = replay.digest(data)
        file = library._files(self.root, key)[library.CRITERIA]
        replay._write(file, data)
        return file

    def tickets(self):
        return qa_tests.projects()['projects'][0]['tickets']


class Listing(Base):
    def test_a_project_with_its_steps_in_words_and_left_out_reasons(self):
        got = qa_tests.projects()
        project = got['projects'][0]
        self.assertEqual((project['id'], project['name'], project['gone']), (self.id, 'pantry', False))
        criteria = project['tickets'][0]['criteria']
        self.assertEqual(criteria['tests'][0]['steps'], [
            'Type a hidden value into the field “Password”', 'Tap the button “Save”', 'Expect that “Oats” is on screen'])
        self.assertEqual(criteria['left_out'][0]['reason'], 'only looking can settle it')
        self.assertNotIn('hunter-two', json.dumps(got))
        self.assertIn('only that the screen', got['screen_tests_mean'])

    def test_a_damaged_file_shows_its_problem(self):
        library._files(self.root, '7')[library.CRITERIA].write_text('{')
        self.assertIn('could not be read', self.tickets()[0]['criteria']['problem'])

    def test_a_project_that_is_gone_is_still_shown(self):
        (self.root / '.git').rename(self.temp / 'moved')
        project = qa_tests.projects()['projects'][0]
        self.assertTrue(project['gone'])
        self.assertEqual(project['tickets'][0]['ticket'], '7')
        with self.assertRaisesRegex(ValueError, 'gone'):
            qa_tests.run(self.id, '7')

    def test_the_screenshot_stays_under_the_reports(self):
        reports = self.temp / 'data' / 'qa' / 'reports' / 'r1'
        reports.mkdir(parents=True)
        (reports / 'c01.png').write_bytes(b'png')
        (self.temp / 'secret.png').write_bytes(b'no')
        results = library._folder(self.root, 'results') / '7.json'
        for name, want in (('r1/c01.png', b'png'), ('../../../secret.png', None), (str(self.temp / 'secret.png'), None)):
            with self.subTest(name=name):
                replay._write(results, [{'shot': name}])
                if want:
                    self.assertEqual(qa_tests.shot(self.id, '7'), want)
                else:
                    with self.assertRaises(ValueError):
                        qa_tests.shot(self.id, '7')


class Changes(Base):
    def test_hostile_ids_and_tickets_are_refused(self):
        for project, ticket in (('../x', '7'), (str(self.root), '7'), (self.id, '../7'), (self.id, '/etc/passwd'),
                                (self.id, '--asked'), ('0' * 16, '7')):
            with self.subTest(project=project, ticket=ticket):
                for act in (qa_tests.run, qa_tests.remove, qa_tests.back):
                    with self.assertRaises(ValueError):
                        act(project, ticket)

    def test_remove_asks_first_and_can_be_brought_back(self):
        self.assertEqual(qa_tests.remove(self.id, '7')['status'], 'ask')
        self.assertEqual(len(self.tickets()), 1)
        self.assertEqual(qa_tests.remove(self.id, '7', True)['status'], 'ok')
        self.assertEqual(qa_tests.projects()['projects'][0]['removed'], ['7'])
        qa_tests.back(self.id, '7')
        self.assertEqual(len(self.tickets()), 1)

    def test_a_run_is_the_replaying_command_with_no_yes_of_its_own(self):
        with mock.patch.object(qa_tests, 'subprocess') as spawned:  # git still runs: only this module's is replaced
            qa_tests.run(self.id, '7')
        argv = spawned.Popen.call_args.args[0]
        self.assertEqual(argv[2:], ['tests', '--project', str(self.root), '--', 'run', '7'])

    def test_a_yes_only_answers_what_was_asked(self):
        with self.assertRaisesRegex(ValueError, 'nothing asked'):
            qa_tests.run(self.id, '7', ['run'])
        with mock.patch.object(qa_tests, 'subprocess') as spawned:
            qa_tests.run(self.id, '7')
            out = self.temp / 'data' / 'qa' / 'page-run.out'
            out.write_text(json.dumps({'status': 'ask', 'ask': 'run', 'line': 'QA builds it.'}))
            with self.assertRaisesRegex(ValueError, 'nothing asked'):
                qa_tests.run(self.id, '7', ['run', 'network'])
            qa_tests.run(self.id, '7', ['run'])
        self.assertIn('--asked', spawned.Popen.call_args.args[0])
        self.assertNotIn('--allow-network', spawned.Popen.call_args.args[0])

    def test_never_two_runs_at_once(self):
        held = qa_tests._lock()
        self.addCleanup(os.close, held)
        for act in (qa_tests.run, qa_tests.remove):
            with self.assertRaisesRegex(ValueError, 'run is'):
                act(self.id, '7')


class Phone(unittest.TestCase):
    def test_a_phone_only_looks_at_both_levels(self):
        for may_write in (False, True):
            for path in ('/api/tests/run', '/api/tests/remove', '/api/tests/back'):
                self.assertIsNotNone(phone.allowed('POST', path, may_write))
            self.assertIsNone(phone.allowed('GET', '/api/tests', may_write))


if __name__ == '__main__':
    unittest.main()
