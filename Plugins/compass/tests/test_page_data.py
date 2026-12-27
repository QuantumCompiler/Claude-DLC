"""page_data.py: the data behind Compass's own page."""
import json, os, pathlib, sys, tempfile, unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / 'scripts'))
sys.path.insert(0, str(PLUGIN / 'sample'))
import digest, load, page_data  # noqa: E402

SPEC = '# A spec\n\n## Goal\nA goal.\n'
FINDING = {'level': 'low', 'kind': 'scope', 'title': 'T', 'blurb': 'B'}


def tree(folder):
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(folder.rglob('*')) if p.is_file()}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name).resolve()
        self.root, self.data = self.tmp / 'project', self.tmp / 'data'
        self.root.mkdir()

    def write(self, rel, text, base=None):
        path = (base or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        return path

    def run_record(self, run_id, status, started, result=None, pack='compass:challenge', spec='docs/specs/a.md', raw=None):
        state = {'run_id': run_id, 'pack': pack, 'project': None, 'status': status, 'started': started,
                 'finished': started, 'error': None, 'result': result}
        self.write(f'runs/{run_id}/state.json', json.dumps(state) if raw is None else raw, self.data)
        self.write(f'runs/{run_id}/input.json', json.dumps({'spec': spec, 'root': str(self.root)}), self.data)

    def listing(self, **kw):
        out = page_data.listing(self.root, data=self.data, **kw)
        json.dumps(out)
        return out

    def review(self):
        return self.listing()['specs'][0]['review']


class Reviews(Base):
    def setUp(self):
        super().setUp()
        self.write('docs/specs/a.md', SPEC)

    def passed(self, run_id='r1', started='2026-01-01T00:00:00Z', findings=(FINDING,)):
        self.run_record(run_id, 'pass', started, {'findings': list(findings)})

    def test_no_run_is_not_reviewed(self):
        self.assertEqual(self.review()['label'], 'Not reviewed')

    def test_no_engine_json_does_not_break(self):
        old = os.environ.get('CLAUDE_HUB_DIR')
        os.environ['CLAUDE_HUB_DIR'] = str(self.tmp / 'no-hub')
        self.addCleanup(lambda: os.environ.pop('CLAUDE_HUB_DIR') if old is None else os.environ.update(CLAUDE_HUB_DIR=old))
        out = page_data.listing(self.root)
        self.assertEqual(out['specs'][0]['review']['label'], 'Not reviewed')
        self.assertFalse(out['reviews']['available'])

    def test_data_folder_from_engine_json(self):
        self.passed()
        self.write('hub/engine.json', json.dumps({'script': 'x', 'data': str(self.data)}), self.tmp)
        old = os.environ.get('CLAUDE_HUB_DIR')
        os.environ['CLAUDE_HUB_DIR'] = str(self.tmp / 'hub')
        self.addCleanup(lambda: os.environ.pop('CLAUDE_HUB_DIR') if old is None else os.environ.update(CLAUDE_HUB_DIR=old))
        self.assertEqual(page_data.listing(self.root)['specs'][0]['review']['state'], 'reviewed')

    def test_finished_review(self):
        self.passed(findings=[FINDING, {**FINDING, 'level': 'critical'}])
        review = self.review()
        self.assertEqual((review['state'], review['label']), ('reviewed', '1 critical, 1 low'))
        self.assertEqual([f['level'] for f in review['findings']], ['critical', 'low'])
        self.assertEqual(page_data.item(self.root, 'spec', 'a', data=self.data)['review'], review)

    def test_pass_without_findings_list_is_not_a_pass(self):
        self.run_record('r1', 'pass', '2026-01-01T00:00:00Z', {'run_dir': 'x', 'spec': str(self.root / 'docs/specs/a.md')})
        self.assertEqual(self.review()['state'], 'unfinished')

    def test_a_newer_unfinished_run_hides_an_older_pass(self):
        self.passed()
        for n, status in enumerate(('running', 'fail', 'stopped', 'empty'), 2):
            self.run_record(f'r{n}', status, f'2026-01-0{n}T00:00:00Z')
            review = self.review()
            self.assertIn(review['state'], ('running', 'unfinished'))
            self.assertIsNone(review['counts'])
            self.assertIn('Did not finish', review['label'])

    def test_a_newer_record_that_cannot_be_read_hides_an_older_pass(self):
        self.passed()
        self.run_record('r2', 'pass', '', raw='{not json')
        self.assertEqual(self.review()['state'], 'unfinished')

    def test_findings_that_cannot_be_read(self):
        self.passed(findings=['x'])
        self.assertEqual(self.review()['state'], 'unfinished')

    def test_other_packs_and_other_specs_are_ignored(self):
        self.run_record('r1', 'pass', '2026-01-01T00:00:00Z', {'findings': []}, pack='foundry:review')
        self.run_record('r2', 'pass', '2026-01-02T00:00:00Z', {'findings': []}, spec='docs/specs/b.md')
        self.assertEqual(self.review()['label'], 'Not reviewed')


class Files(Base):
    def test_empty_project(self):
        out = self.listing()
        self.assertEqual((out['specs'], out['research'], out['feedback'], out['launch']['releases']), ([], [], [], []))
        self.assertFalse(out['strategy']['strategy']['exists'])
        self.assertEqual(out['problems'], [])

    def test_missing_project(self):
        out = page_data.listing(self.tmp / 'nowhere', data=self.data)
        self.assertEqual(out['specs'], [])
        self.assertTrue(out['problems'])

    def test_a_file_that_cannot_be_read_does_not_hide_the_others(self):
        self.write('docs/specs/a.md', b'\xff\xfe\x00bad')
        self.write('docs/specs/b.md', SPEC)
        rows = self.listing()['specs']
        self.assertIn('cannot be read', rows[0]['error'])
        self.assertEqual((rows[1]['title'], rows[1]['error']), ('A spec', None))

    def test_a_large_file_is_not_read(self):
        self.write('docs/specs/a.md', 'x' * (page_data.MAX_BYTES + 1))
        self.assertIn('larger than', self.listing()['specs'][0]['error'])

    def test_files_that_do_not_follow_their_format_are_plain_text(self):
        for rel in ('docs/product/research/t.md', 'docs/product/research/feedback-2026-01-01.md',
                    'docs/product/strategy.md', 'docs/product/priorities.md', 'docs/product/launch/v1.md',
                    'docs/product/results/v1.md'):
            self.write(rel, '# Free text\n\nanything at all\n')
        out = self.listing()
        self.assertIsNone(out['research'][0]['parsed'])
        self.assertIsNone(out['feedback'][0]['parsed'])
        self.assertIsNone(out['strategy']['strategy']['parsed'])
        self.assertIsNone(out['strategy']['priorities']['parsed'])
        self.assertIn('anything', page_data.item(self.root, 'research', 't')['text'])
        self.assertIn('anything', page_data.item(self.root, 'feedback', 'feedback-2026-01-01')['text'])
        release = page_data.item(self.root, 'release', 'v1')
        self.assertIsNone(release['notes']['parsed'])
        self.assertIsNone(release['results']['parsed'])
        self.assertIn('anything', release['results']['text'])
        self.assertEqual(release['missing'], ['announcement'])

    def test_a_digest_as_digest_py_writes_it(self):
        text = digest.render('2026-01-02', 'sonnet', {'F1': {'path': 'docs/product/feedback/n.md'}},
                             [{'file': 'F1', 'points': ['A point'], 'quote': 'a quote'}],
                             [{'title': 'A theme', 'summary': 'Summary.', 'files': ['F1']}],
                             [{'file': 'F1', 'what': 'asked to delete files'}], [])
        self.write('docs/product/research/feedback-2026-01-02.md', text)
        self.write('docs/product/research/feedback-2026-01-02-2.md', text)
        rows = self.listing()['feedback']
        self.assertEqual([r['id'] for r in rows], ['feedback-2026-01-02-2', 'feedback-2026-01-02'])
        parsed = rows[0]['parsed']
        self.assertEqual(parsed['ignored'], [{'file': 'F1', 'what': 'asked to delete files'}])
        self.assertEqual(parsed['items'], [{'file': 'F1', 'points': ['A point'], 'quote': 'a quote'}])
        self.assertEqual(parsed['themes'], [{'title': 'A theme', 'files': ['F1'], 'summary': 'Summary.'}])

    def test_ids_are_only_compared(self):
        self.write('docs/specs/a.md', SPEC)
        for ident in ('../specs/a', 'docs/specs/a.md', 'a.md', ''):
            self.assertIsNone(page_data.item(self.root, 'spec', ident, data=self.data))
        self.assertIsNone(page_data.item(self.root, 'nothing', 'a', data=self.data))

    def test_releases_md_is_the_roadmap(self):
        self.write('docs/queue/releases.md', '# Releases\n\n## V1\n')
        roadmap = self.listing(queue='docs/queue')['strategy']['roadmap']
        self.assertTrue(roadmap['from_queue'])
        self.assertIn('releases.md', roadmap['note'])

    def test_a_config_that_cannot_be_read(self):
        self.write('.claude/compass/compass.json', '{bad')
        out = self.listing()
        self.assertEqual(out['specs'], [])
        self.assertTrue(out['problems'])


class Links(Base):
    def setUp(self):
        super().setUp()
        self.outside = self.tmp / 'outside'
        self.write('secret.md', '# Secret\n', self.outside)

    def test_a_linked_file_is_refused(self):
        (self.root / 'docs/specs').mkdir(parents=True)
        os.symlink(self.outside / 'secret.md', self.root / 'docs/specs/a.md')
        os.symlink(self.outside / 'secret.md', self.root / 'ROADMAP.md')
        out = self.listing()
        self.assertIn('leads out', out['specs'][0]['error'])
        self.assertIn('leads out', out['strategy']['roadmap']['error'])
        self.assertNotIn('Secret', json.dumps(out))
        self.assertNotIn('Secret', json.dumps(page_data.item(self.root, 'spec', 'a', data=self.data)))

    def test_a_linked_folder_is_refused(self):
        (self.root / 'docs').mkdir()
        os.symlink(self.outside, self.root / 'docs/specs')
        out = self.listing()
        self.assertEqual(out['specs'], [])
        self.assertIn('leads out', out['problems'][0])

    def test_a_configured_path_outside_is_refused(self):
        self.write('.claude/compass/compass.json', json.dumps({'docs': {'specs': '../outside'}}))
        out = self.listing()
        self.assertEqual(out['specs'], [])
        self.assertTrue(out['problems'])


class Sample(Base):
    def test_the_sample(self):
        where = load.load(self.tmp / 'sample')
        before = tree(self.tmp / 'sample')
        out = page_data.listing(**where)
        json.dumps(out)
        self.assertEqual(out['problems'], [])
        self.assertEqual({r['id']: r['review']['state'] for r in out['specs']},
                         {'shared-shopping-list': 'reviewed', 'weekly-meal-plan': 'unfinished',
                          'pantry-reminders': 'not-reviewed'})
        for row in out['research'] + out['feedback']:
            self.assertIsNotNone(row['parsed'], row['path'])
        for key in ('strategy', 'priorities'):
            self.assertIsNotNone(out['strategy'][key]['parsed'], key)
        self.assertEqual(out['strategy']['strategy']['status_kind'], 'proposal')
        releases = {r['id']: r for r in out['launch']['releases']}
        self.assertEqual(releases['notes-1.0']['counts'], {'met': 1, 'not met': 0, 'not measured': 1})
        self.assertEqual(releases['notes-1.1']['missing'], ['announcement', 'results'])
        for kind, rows in (('spec', out['specs']), ('research', out['research']), ('feedback', out['feedback']),
                           ('release', out['launch']['releases'])):
            for row in rows:
                self.assertIsNotNone(page_data.item(where['root'], kind, row['id'], data=where['data'],
                                                    queue=where['queue']))
        log = page_data.item(where['root'], 'research', 'offline-lists', data=where['data'])['sources_log']
        self.assertEqual(log['parsed'][0]['url'], 'https://example.com/guides/offline-merge')
        self.assertEqual(tree(self.tmp / 'sample'), before)   # nothing is written


if __name__ == '__main__':
    unittest.main()
