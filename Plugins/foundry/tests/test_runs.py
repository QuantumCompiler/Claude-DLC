import json
import os
import shutil
import time
import unittest
from pathlib import Path
from unittest import mock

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
                                       'forge': None, 'diff_only': False, 'context': [], 'skills': None,
                                       'previous': None, 'carry': False, 'others': None, 'store_skills': r['inputs']['store_skills'],
                                       'order': [s['name'] for s in r['pool']], 'context_missing': [], 'clone': None,
                                       'gate_id': None})
        self.assertIn('bugs', r['inputs']['store_skills'])
        self.assertIn('bugs', [s['name'] for s in r['pool']])
        self.assertFalse(r['empty'])
        state = json.loads((run_dir / 'state.json').read_text())
        self.assertEqual(state['phase'], 'collecting')
        runs.set_phase(r['run_id'], 'reviewing', total=6)
        runs.set_phase(r['run_id'], 'reviewing', done=4)
        state = json.loads((run_dir / 'state.json').read_text())
        self.assertEqual((state['phase'], state['reviewers']), ('reviewing', {'done': 4, 'total': 6}))

    def clashing(self):
        """Every id of the same second, the first two tries of it with the same random part."""
        return (mock.patch.object(runs.time, 'strftime', return_value='20260101-000000'),
                mock.patch.object(runs.secrets, 'token_hex', side_effect=['aaaa', 'aaaa', 'bbbb']))

    def test_two_runs_never_share_an_id(self):
        repo = self.repo()
        for headless in (False, True):
            with self.subTest(second_is_headless=headless):
                for d in runs.runs_dir().iterdir():
                    shutil.rmtree(d)
                work = self.tmp / f'work-{headless}'
                clock, random = self.clashing()
                with clock, random:
                    first = runs.start(repo, mode='self', target=None, routine='default', base=None)
                    folder = Path(first['run_dir'])
                    (folder / 'findings' / 'mine.json').write_text('[]')
                    before = {p: p.read_bytes() for p in folder.rglob('*') if p.is_file()}
                    with mock.patch.dict(os.environ, {'COUNSEL_WORK_DIR': str(work)} if headless else {}):
                        second = runs.start(repo, mode='self', target=None, routine='default', base=None)
                self.assertEqual((first['run_id'], second['run_id']), ('20260101-000000-aaaa', '20260101-000000-bbbb'))
                self.assertEqual({p: p.read_bytes() for p in folder.rglob('*') if p.is_file()}, before)
                if headless:
                    self.assertEqual([p.name for p in work.iterdir()], ['20260101-000000-bbbb'])

    def test_a_clash_with_a_running_headless_run(self):
        repo = self.repo()
        clock, random = self.clashing()
        with mock.patch.dict(os.environ, {'COUNSEL_WORK_DIR': str(self.tmp / 'work')}), clock, random:
            first = runs.start(repo, mode='self', target=None, routine='default', base=None)
            state = (Path(first['run_dir']) / 'state.json').read_bytes()
            second = runs.start(repo, mode='self', target=None, routine='default', base=None)
        self.assertNotEqual(first['run_id'], second['run_id'])
        self.assertEqual((Path(first['run_dir']) / 'state.json').read_bytes(), state)

    def test_a_start_that_fails_leaves_no_run_folder(self):
        plain = self.tmp / 'plain'
        plain.mkdir()
        work = self.tmp / 'work'
        for env in ({}, {'COUNSEL_WORK_DIR': str(work)}):
            with mock.patch.dict(os.environ, env), self.assertRaises(Exception):
                runs.start(plain, mode='self', target=None, routine='default', base=None)
            self.assertEqual(list(runs.runs_dir().iterdir()), [])
        self.assertEqual(list(work.iterdir()), [])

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

    def test_the_routines_attachments_come_with_every_review(self):
        from counsel_core import manage, rerun
        repo = self.repo()
        spec = self.tmp / 'team-spec.md'
        spec.write_text('# Rules')
        mine = self.tmp / 'mine.md'
        mine.write_text('x')
        manage.new_routine('with-spec', {'title': '', 'skills': ['bugs'], 'hunter': False, 'min_level': 'low', 'notes': 'Read the spec.',
                                         'attach': [str(spec)]})
        r = runs.start(repo, mode='self', target=None, routine='with-spec', base=None, context=[str(mine)])
        self.assertEqual(r['inputs']['context'], [{'path': str(mine.resolve()), 'kind': 'file', 'size': 1},
                                                  {'path': str(spec.resolve()), 'kind': 'file', 'size': 7, 'from': 'routine'}])
        self.assertEqual(r['inputs']['context_missing'], [])
        # Run again carries only what you attached: the routine brings its own again.
        self.assertEqual([c['path'] for c in rerun.options(r['run_dir'])['context']], [str(mine.resolve())])
        # Attached by you as well: kept once, as yours.
        r = runs.start(repo, mode='self', target=None, routine='with-spec', base=None, context=[str(spec)])
        self.assertEqual([c.get('from') for c in r['inputs']['context']], [None])
        # Gone since: the review goes on without it, and says so.
        spec.unlink()
        r = runs.start(repo, mode='self', target=None, routine='with-spec', base=None)
        self.assertEqual((r['inputs']['context'], r['inputs']['context_missing']), ([], [str(spec.resolve())]))
        # Too many with yours.
        many = []
        for i in range(20):
            (self.tmp / f'n{i}.md').write_text('x')
            many.append(str(self.tmp / f'n{i}.md'))
        spec.write_text('# Rules')
        with self.assertRaisesRegex(ValueError, 'counting the 1 the routine with-spec attaches'):
            runs.start(repo, mode='self', target=None, routine='with-spec', base=None, context=many)

    def test_run_again_with_other_skills_the_last_findings_and_others_comments(self):
        from counsel_core import archive, rerun, triage
        repo = self.repo()
        first = runs.start(repo, mode='self', target=None, routine='default', base=None)
        d1 = Path(first['run_dir'])
        (d1 / 'findings.json').write_text(json.dumps({'findings': [
            {'id': 'F1', 'level': 'medium', 'title': 'Two is wrong', 'file': 'a.py', 'start_line': 2, 'end_line': 2,
             'summary': 's', 'skills': ['bugs']}], 'rejected': [], 'counts': {'critical': 0, 'medium': 1, 'low': 0}}))
        triage.save(d1, 'F1', verdict='valid', note='Real.')
        runs.set_phase(first['run_id'], 'done')
        opts = archive.rerun_options(first['run_id'])
        self.assertEqual((opts['routine'], opts['skills'], opts['previous']['findings'], opts['previous']['judged']), ('default', None, 1, 1))
        self.assertIn('bugs', [s['name'] for s in opts['all_skills']])
        # No PR/MR here: other people's comments can't be read.
        self.assertFalse(opts['others']['possible'])

        # The comments of others, as an open PR would give them: yours are left out.
        pr = json.dumps({'number': 7, 'url': 'u', 'title': 't', 'body': '', 'author': {'login': 'sam'}, 'headRefOid': 'H',
                         'baseRefName': 'main', 'headRefName': 'feature', 'comments': [
                             {'id': 'IC1', 'author': {'login': 'kim'}, 'body': 'Is this tested?', 'url': 'cu', 'createdAt': 'x'},
                             {'id': 'IC2', 'author': {'login': 'me'}, 'body': 'Mine.', 'url': 'cu2', 'createdAt': 'x'}]})
        inline = json.dumps([{'id': 5, 'path': 'a.py', 'line': 2, 'user': {'login': 'kim'}, 'body': 'Off by one?', 'html_url': 'h'},
                             {'id': 6, 'in_reply_to_id': 5, 'path': 'a.py', 'line': 2, 'user': {'login': 'sam'}, 'body': 'No, it is fine.'}])

        def runner(args, cwd=None, stdin=None):
            if args[:3] == ['gh', 'pr', 'view'] and '--json' in args and 'number,url,headRefOid' in args:
                return '{"number": 7, "url": "u", "headRefOid": "H"}'
            if args[:3] == ['gh', 'pr', 'view']:
                return pr
            if args[:3] == ['gh', 'api', 'user']:
                return 'me\n'
            return inline
        change = json.loads((d1 / 'change.json').read_text()) | {'forge': 'github'}
        o = rerun.others(change, d1, 'judge', runner=runner)
        self.assertEqual([(c['id'], c['author'], c['reply_to']) for c in o['comments']], [('c1', 'kim', None), ('c2', 'sam', 'c1'), ('c3', 'kim', None)])

        second = runs.start(repo, mode='self', target=None, routine='default', base=None,
                            skills=['bugs', 'security'], previous=first['run_id'], carry=True)
        d2 = Path(second['run_dir'])
        self.assertEqual([s['name'] for s in second['pool']], ['bugs', 'security'])
        prev = json.loads((d2 / 'previous.json').read_text())
        self.assertEqual((prev['run_id'], prev['findings'][0]['your_verdict'], prev['findings'][0]['your_note']), (first['run_id'], 'valid', 'Real.'))
        meta = archive.detail(second['run_id'])['meta']
        self.assertEqual((meta['skills'], meta['previous']['run_id'], meta['carry']), (['bugs', 'security'], first['run_id'], True))

        # The judge's verdicts are checked against the comments it was given.
        (d2 / 'others.json').write_text(json.dumps(o))
        (d2 / 'judgments.json').write_text(json.dumps({'judgments': [
            {'id': 'c1', 'verdict': 'valid', 'reason': 'There is no test for it.'},
            {'id': 'c9', 'verdict': 'valid'}, {'id': 'c3', 'verdict': 'maybe'}]}))
        self.assertEqual(rerun.check_judgments(d2)['judged'], 1)
        view = archive.detail(second['run_id'])['others']
        self.assertEqual([(c['id'], (c['judgment'] or {}).get('verdict')) for c in view['comments']], [('c1', 'valid'), ('c2', None), ('c3', None)])

        for kw, msg in [({'skills': ['nope']}, 'no skill'), ({'previous': '20990101-000000-ffff'}, 'no review'),
                        ({'carry': True}, 'needs the review'), ({'others': 'maybe'}, 'others must')]:
            with self.assertRaisesRegex(ValueError, msg):
                runs.start(repo, mode='self', target=None, routine='default', base=None, **kw)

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
