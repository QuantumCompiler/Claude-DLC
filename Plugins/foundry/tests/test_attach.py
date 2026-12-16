import json
import subprocess
import sys
import unittest
from pathlib import Path

from support import DataDirCase
import test_comments
from test_comments import f

from counsel_core import attach, triage

SCRIPTS = Path(__file__).resolve().parent.parent / 'scripts'


class AttachTest(DataDirCase):
    STARTER = False

    def setUp(self):
        super().setUp()
        self.tmp = self.tmp.resolve()  # macOS: /var is /private/var

    def files(self):
        root = self.tmp / 'spec'
        (root / 'notes').mkdir(parents=True)
        (root / 'README.md').write_text('Refunds must never exceed the invoice.\n')
        (root / 'notes' / 'b.txt').write_text('Owner checks on every money route.\n')
        (root / 'logo.png').write_bytes(b'\x89PNG\r\n\x1a\n\0\0\0')
        (root / '.secret').write_text('hidden')
        (root / 'node_modules').mkdir()
        (root / 'node_modules' / 'x.js').write_text('skip me')
        return root

    def test_a_folder_reads_its_text_files_and_leaves_out_the_rest(self):
        root = self.files()
        got = attach.bundle([str(root)])
        self.assertIn(f'<file path="{root}/README.md">\nRefunds must never exceed the invoice.', got['text'])
        self.assertIn('Owner checks on every money route.', got['text'])
        self.assertEqual(got['read'], [str(root / 'README.md'), str(root / 'notes' / 'b.txt')])
        self.assertEqual(got['skipped'], [{'path': str(root / 'logo.png'), 'why': 'not a text file'}])
        for gone in ('hidden', 'skip me'):
            self.assertNotIn(gone, got['text'])

    def test_one_file_and_the_limits(self):
        root = self.files()
        big = root / 'big.txt'
        big.write_text('x' * (attach.FILE_MAX + 50))
        got = attach.bundle([{'path': str(big)}])
        self.assertIn('[… cut here: the file goes on]', got['text'])
        self.assertLess(len(got['text']), attach.FILE_MAX + 200)
        many = self.tmp / 'many'
        many.mkdir()
        for i in range(attach.FILES_MAX + 5):
            (many / f'{i:03}.txt').write_text('a')
        got = attach.bundle([str(many)])
        self.assertEqual(len(got['read']), attach.FILES_MAX)
        self.assertIn('the rest of', got['skipped'][-1]['path'])

    def test_refuses_what_it_cant_attach(self):
        for raw, msg in [(['rel/path'], 'not a full path'), ([str(self.tmp / 'nope')], 'does not exist'),
                         ('a', 'list'), ([3], 'full path'),
                         ([str(self.tmp / f'f{i}') for i in range(attach.MAX_ITEMS + 1)], 'at most')]:
            with self.assertRaisesRegex(ValueError, msg):
                attach.items(raw)

    def test_the_command_prints_the_bundle(self):
        root = self.files()
        out = subprocess.run([sys.executable, str(SCRIPTS / 'counsel.py'), 'attach', 'read', '--items', json.dumps([str(root / 'README.md')])],
                             capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout)['read'], [str(root / 'README.md')])


class AttachToCommentTest(DataDirCase):
    run_dir = test_comments.CommentsTest.run_dir

    def setUp(self):
        super().setUp()
        self.tmp = self.tmp.resolve()

    def test_claude_gets_the_attachments_with_its_brief_for_that_comment_only(self):
        d = self.run_dir([f()])
        spec = self.tmp / 'spec.md'
        spec.write_text('The rule.')
        triage.save(d, 'F1', added=True, note='Cite the spec.', attach=[str(spec)])
        self.assertEqual(triage.load(d)['findings']['F1']['attach'], [{'path': str(spec), 'kind': 'file'}])
        g = triage.picked(d)['findings'][0]
        self.assertEqual(g['brief']['attachments'], [str(spec)])
        triage.written(d, 'F1', 'Refunds must check the owner, as the spec says.')
        triage.save(d, 'F1', attach=[])  # a changed attachment drops Claude's text
        g = triage.picked(d)['findings'][0]
        self.assertTrue(g['pending'])
        self.assertEqual(g['brief']['attachments'], [])
        # A typed comment goes as you wrote it: nothing is read for it.
        triage.save(d, 'F1', attach=[str(spec)], write='typed', note='My words.')
        self.assertEqual(triage.picked(d)['findings'][0]['brief']['attachments'], [])
        with self.assertRaisesRegex(ValueError, 'does not exist'):
            triage.save(d, 'F1', attach=[str(self.tmp / 'gone.md')])


if __name__ == '__main__':
    unittest.main()
