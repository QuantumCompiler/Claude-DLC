"""The saved tests in the project: saving them, a clone that has only them, and files that were changed, broken or
made to do harm. Made-up projects; no model, no simulator."""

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
from counsel_core import phone  # noqa: E402
from qa_core import QaError, library, replay  # noqa: E402

SECRET = 'made-up-launch-value'


def git(*args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], check=True,
                   capture_output=True)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        env = mock.patch.dict(os.environ, {'CLAUDE_PLUGIN_DATA': str(self.temp / 'data'), 'HOME': str(self.temp)})
        env.start()
        self.addCleanup(env.stop)
        folder = self.temp / 'pantry'
        git('init', '-q', str(folder))
        (folder / 'docs' / 'queue' / 'tickets').mkdir(parents=True)
        (folder / 'docs' / 'queue' / 'tickets' / '7.md').write_text('## Acceptance criteria\n\n- A new item is listed.\n')
        (folder / '.claude' / 'foundry').mkdir(parents=True)
        (folder / '.claude' / 'foundry' / 'qa.toml').write_text(f'[launch]\nenv = {{ CODE = "{SECRET}" }}\n')
        git('-C', str(folder), 'add', '-A')
        git('-C', str(folder), 'commit', '-qm', 'start')
        self.root = library._root(folder)
        self.write_own()

    def test_data(self, typed='Oats', commit='a' * 40):
        def one(n, text):
            return {'id': n, 'text': text, 'action': [{'type': {'into': {'label': 'Name'}, 'text': typed}}],
                    'expect': [{'visible': {'label': 'Oats'}}]}
        data = {'format': replay.FORMAT, 'version': replay.VERSION, 'bundle_id': 'com.example.pantry',
                'commit': commit, 'criteria_sha256': 'x', 'criteria': [one('c01', 'A new item is listed.')],
                'left_out': [], 'ticket': 'docs/queue/tickets/7.md', 'saved_at': '2026-01-01T00:00:00Z'}
        return data

    def put(self, file, data):
        data = {k: v for k, v in data.items() if k != 'sha256'}
        replay._write(file, data | {'sha256': replay.digest(data)})

    def write_own(self, **changes):
        self.put(library._own(self.root, '7')[library.CRITERIA], self.test_data(**changes))

    def save(self, root=None):
        return library.save(root or self.root, '7', asked=True)

    def clone(self):
        git('-C', str(self.root), 'add', '-A')
        git('-C', str(self.root), 'commit', '-qm', 'tests')
        git('clone', '-q', str(self.root), str(self.temp / 'clone'))
        return library._root(self.temp / 'clone')

    @property
    def theirs(self):
        return self.root / 'qa-tests' / '7.json'


class Saving(Base):
    def test_shows_first_and_commits_nothing(self):
        shown = library.save(self.root, '7')
        self.assertEqual((shown['status'], shown['files'][0]['state']), ('ask', 'new'))
        self.assertIn('com.example.pantry', shown['files'][0]['content'])
        self.assertFalse(self.theirs.exists())
        head = library.source.resolve(self.root, 'HEAD')
        self.assertEqual(self.save()['written'], ['qa-tests/7.json'])
        self.assertEqual(library.source.resolve(self.root, 'HEAD'), head)
        self.assertEqual(self.save()['written'], [])

    def test_a_differing_file_is_shown_as_a_diff_and_a_strangers_file_is_left(self):
        self.save()
        self.write_own(commit='b' * 40)
        self.assertIn('bbbb', library.save(self.root, '7')['files'][0]['diff'])
        self.theirs.write_text('{"name": "not a test"}')
        self.assertEqual(self.save()['files'][0]['state'], 'refused')
        self.assertEqual(self.theirs.read_text(), '{"name": "not a test"}')

    def test_no_secret_is_written(self):
        for typed in (SECRET, f'x {SECRET} y', 'ghp_abcdefgh12345678'):
            with self.subTest(typed=typed):
                self.write_own(typed=typed)
                out = self.save()
                self.assertEqual(out['files'][0]['held_back'], ['c01'])
                self.assertFalse(self.theirs.exists())

    def test_the_folder_stays_inside_the_project(self):
        toml = self.root / '.claude' / 'foundry' / 'qa.toml'
        os.symlink(self.temp, self.root / 'out')
        for folder in ('../x', str(self.temp), 'out', '.git/x', '.'):
            with self.subTest(folder=folder):
                toml.write_text(f'[tests]\nfolder = {json.dumps(folder)}\n')
                with self.assertRaises(QaError):
                    self.save()


class Clone(Base):
    def setUp(self):
        super().setUp()
        self.save()
        self.copy = self.clone()

    def test_lists_the_tests_marked_from_the_project(self):
        entry = library.listing(self.copy)['tickets'][0]
        self.assertEqual((entry['source'], entry['from_project'], entry['differs']), ('project', True, False))
        self.assertEqual(library._files(self.copy, '7')[library.CRITERIA], self.copy / 'qa-tests' / '7.json')
        self.assertEqual(library._ticket_of(self.copy, '7', None), str(self.copy / 'docs/queue/tickets/7.md'))

    def test_a_result_stays_in_the_data_folder_and_takes_the_mark_away(self):
        before = (self.copy / 'qa-tests' / '7.json').read_bytes()
        library.note({'commit': 'a' * 40, 'status': 'pass', 'replayed': True,
                      'criteria': [{'verdict': 'pass', 'text': 'A new item is listed.'}]},
                     self.copy, self.copy / 'docs/queue/tickets/7.md')
        self.assertFalse(library.listing(self.copy)['tickets'][0]['from_project'])
        self.assertEqual((self.copy / 'qa-tests' / '7.json').read_bytes(), before)
        status = subprocess.run(['git', '-C', str(self.copy), 'status', '--porcelain'], capture_output=True, text=True)
        self.assertEqual(status.stdout, '')


class FromOutside(Base):
    def setUp(self):
        super().setUp()
        self.save()

    def test_when_the_copies_differ_both_are_listed_and_the_user_is_asked(self):
        self.put(self.theirs, self.test_data(typed='Rice'))
        entry = library.listing(self.root)['tickets'][0]
        self.assertEqual((entry['differs'], entry['use'], entry['source']), (True, None, 'yours'))
        self.assertTrue(library.undecided(self.root, '7'))
        library.use(self.root, '7', 'project')
        self.assertEqual(library._files(self.root, '7')[library.CRITERIA], self.theirs)
        self.put(self.theirs, self.test_data(typed='Figs'))  # a change makes it ask again
        self.assertTrue(library.undecided(self.root, '7'))

    def test_a_changed_or_broken_file_shows_its_problem(self):
        for text in (self.theirs.read_text().replace('Oats', 'Eggs'), '{', '[' * 100000):
            with self.subTest(text=text[:20]):
                self.theirs.write_text(text)
                library._own(self.root, '7')[library.CRITERIA].unlink(missing_ok=True)
                self.assertTrue(library.listing(self.root)['tickets'][0]['problem'])

    def test_a_hostile_file_gets_nothing(self):
        library._own(self.root, '7')[library.CRITERIA].unlink()
        data = self.test_data()
        data['criteria'][0] |= {'launch_args': ['--wipe'], 'env': {'A': 'b'}, 'allow_taps': ['Buy']}
        self.put(self.theirs, data)
        saved = replay.peek(self.theirs)['criteria'][0]
        self.assertIn('a key it must not', replay.refused(saved, 25))
        data = self.test_data() | {'ticket': '../../outside.md'}
        (self.temp / 'outside.md').write_text('x')
        self.put(self.theirs, data)
        self.assertEqual(library._ticket_of(self.root, '7', None), '7')

    def test_a_link_is_not_followed(self):
        library._own(self.root, '7')[library.CRITERIA].unlink()
        self.theirs.rename(self.temp / 'elsewhere.json')
        os.symlink(self.temp / 'elsewhere.json', self.theirs)
        self.assertIn('link', library.listing(self.root)['tickets'][0]['problem'])


class Phone(unittest.TestCase):
    def test_a_phone_cannot_save_or_choose(self):
        for may_write in (False, True):
            for path in ('/api/tests/save', '/api/tests/use'):
                self.assertIsNotNone(phone.allowed('POST', path, may_write))


if __name__ == '__main__':
    unittest.main()
