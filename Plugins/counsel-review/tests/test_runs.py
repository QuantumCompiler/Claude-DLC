import json
import os
import time
import unittest
from pathlib import Path

from support import DataDirCase, commit, git, make_repo, write

from counsel_core import paths, runs


class RunsTest(DataDirCase):
    def repo(self, change=True):
        repo = make_repo(self.tmp / 'repo')
        write(repo, 'a.py', 'one\n')
        commit(repo, 'base')
        git(repo, 'checkout', '-q', '-b', 'feature')
        if change:
            write(repo, 'a.py', 'one\ntwo\n')
            commit(repo, 'two')
        return repo

    def test_start_writes_state(self):
        repo = self.repo()
        r = runs.start(repo, mode='self', target=None, routine='default', base=None)
        run_dir = Path(r['run_dir'])
        self.assertTrue((run_dir / 'change.json').exists())
        self.assertEqual(r['inputs'], {'mode': 'self', 'target': None, 'routine': 'default',
                                       'forge': None, 'diff_only': False, 'context': []})
        self.assertIn('bugs', [s['name'] for s in r['pool']])
        self.assertFalse(r['empty'])
        state = json.loads((run_dir / 'state.json').read_text())
        self.assertEqual(state['phase'], 'collecting')
        runs.set_phase(r['run_id'], 'reviewing', total=6)
        runs.set_phase(r['run_id'], 'reviewing', done=4)
        state = json.loads((run_dir / 'state.json').read_text())
        self.assertEqual((state['phase'], state['reviewers']), ('reviewing', {'done': 4, 'total': 6}))

    def test_attached_context_is_checked_and_kept(self):
        from counsel_core import archive
        repo = self.repo()
        docs = self.tmp / 'docs'
        (docs / 'sub').mkdir(parents=True)
        (docs / 'spec.md').write_text('# Spec')
        (docs / 'sub' / 'notes.txt').write_text('x')
        (docs / '.hidden').write_text('x')
        note = self.tmp / 'design notes.md'
        note.write_text('hello')
        r = runs.start(repo, mode='self', target=None, routine='default', base=None,
                       context=[str(docs), str(note), str(docs)])  # the same folder twice is kept once
        self.assertEqual(r['inputs']['context'], [{'path': str(docs.resolve()), 'kind': 'folder', 'files': 2},
                                                  {'path': str(note.resolve()), 'kind': 'file', 'size': 5}])
        meta = archive.detail(r['run_id'])['meta']
        self.assertEqual([(c['kind'], c['exists']) for c in meta['context']], [('folder', True), ('file', True)])
        for bad, msg in [([str(self.tmp / 'nope')], 'does not exist'), (['docs'], 'full path')]:
            with self.assertRaisesRegex(ValueError, msg):
                runs.start(repo, mode='self', target=None, routine='default', base=None, context=bad)

    def test_start_empty_change_ends(self):
        repo = self.repo(change=False)
        r = runs.start(repo, mode='self', target=None, routine='default', base=None)
        self.assertTrue(r['empty'])
        self.assertEqual(runs.load_state(r['run_id'])['phase'], 'done')

    def test_bad_inputs_rejected(self):
        repo = self.repo()
        with self.assertRaisesRegex(ValueError, 'mode'):
            runs.start(repo, mode='both', target=None, routine='default', base=None)
        with self.assertRaisesRegex(ValueError, 'target'):
            runs.start(repo, mode='peer', target=None, routine='default', base=None)
        with self.assertRaisesRegex(ValueError, 'routine'):
            runs.start(repo, mode='self', target=None, routine='nope', base=None)

    def test_state_idle_defaults(self):
        repo = self.repo()
        s = runs.state_for(repo)
        self.assertTrue(s['repo'])
        self.assertFalse(s['active'])
        self.assertEqual(s['inputs'], {'mode': 'self', 'target': None, 'routine': 'default',
                                       'forge': None})
        self.assertIsNone(s['counts'])

    def test_state_reports_counts_after_done(self):
        repo = self.repo()
        r = runs.start(repo, mode='self', target=None, routine='default', base=None)
        runs.set_phase(r['run_id'], 'reviewing', total=2, done=1)
        s = runs.state_for(repo)
        self.assertTrue(s['active'])
        self.assertEqual(s['phase'], 'reviewing')
        self.assertNotIn('output', s['inputs'])
        runs.set_counts(r['run_id'], {'critical': 1, 'medium': 3, 'low': 4})
        runs.set_phase(r['run_id'], 'done')
        s = runs.state_for(repo)
        self.assertFalse(s['active'])
        self.assertEqual(s['phase'], 'done')
        self.assertEqual(s['counts'], {'critical': 1, 'medium': 3, 'low': 4})
        self.assertEqual(s['run_id'], r['run_id'])

    def test_old_finished_run_falls_back_to_defaults(self):
        repo = self.repo()
        r = runs.start(repo, mode='self', target=None, routine='default', base=None)
        runs.set_phase(r['run_id'], 'done')
        f = Path(r['run_dir']) / 'state.json'
        st = json.loads(f.read_text())
        st['updated_at'] = time.time() - 16 * 60
        f.write_text(json.dumps(st))
        s = runs.state_for(repo)
        self.assertIsNone(s['phase'])
        self.assertEqual(s['inputs']['routine'], 'default')

    def test_state_outside_repo(self):
        s = runs.state_for(self.tmp)
        self.assertFalse(s['repo'])


if __name__ == '__main__':
    unittest.main()
