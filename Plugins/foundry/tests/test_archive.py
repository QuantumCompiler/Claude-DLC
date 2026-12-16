import unittest
import json
import time
from pathlib import Path

from support import DataDirCase, commit, git, make_repo, write

from counsel_core import project, archive, runs


class ArchiveTest(DataDirCase):
    def repo(self, name='repo'):
        repo = make_repo(self.tmp / name)
        write(repo, 'a.py', 'one\n')
        commit(repo, 'base')
        git(repo, 'checkout', '-q', '-b', 'feature')
        write(repo, 'a.py', 'one\ntwo\n')
        commit(repo, 'two')
        return repo

    def review(self, repo, finish=True):
        r = runs.start(repo, mode='self', target=None, routine='default', base=None)
        d = Path(r['run_dir'])
        (d / 'plan.json').write_text(json.dumps({'run': [{'skill': 'bugs', 'files': ['a.py'], 'why': 'logic'}],
                                                 'skipped': [{'skill': 'dependencies', 'why': 'no manifest'}]}))
        (d / 'findings' / 'bugs.json').write_text(json.dumps({'findings': [
            {'level': 'medium', 'title': 'Two is wrong', 'file': 'a.py', 'start_line': 2, 'end_line': 2,
             'blurb': 'It should be three.', 'confidence': 'high'},
            {'level': 'low', 'title': 'Off the end', 'file': 'a.py', 'start_line': 90, 'end_line': 91,
             'blurb': 'Nowhere.', 'confidence': 'low'}]}))
        if finish:
            from counsel_core import findings, routines
            out = findings.check(d, routines.load('default')['min_level'])
            runs.set_counts(r['run_id'], out['counts'])
            runs.set_phase(r['run_id'], 'done')
        return r['run_id']

    def test_several_are_deleted_all_or_nothing(self):
        repo = self.repo()
        a, b = self.review(repo), self.review(repo)
        with self.assertRaisesRegex(ValueError, 'no run'):
            archive.delete_many([a, '20261201-100002-cccc'])
        self.assertTrue(runs.run_dir(a).is_dir())
        running = self.review(repo, finish=False)
        with self.assertRaisesRegex(ValueError, 'still running'):
            archive.delete_many([a, running])
        self.assertTrue(runs.run_dir(a).is_dir())
        self.assertEqual(archive.delete_many([a, b, a]), {'deleted': [a, b]})
        self.assertFalse((runs.runs_dir() / a).exists() or (runs.runs_dir() / b).exists())

    def test_you_choose_what_happens_after_the_review(self):
        from counsel_core import triage
        repo = self.repo()
        run_id = self.review(repo)
        d = runs.run_dir(run_id)
        r = archive.detail(run_id, str(repo))
        self.assertFalse(r['post']['possible'])  # no GitHub or GitLab remote here
        self.assertIn('remote', r['post']['why_not'])
        self.assertEqual((r['outcome']['posted'], r['outcome']['report'], r['final']), (False, None, None))
        # Markdown is made from a generated report only.
        with self.assertRaisesRegex(ValueError, 'generate a report first'):
            archive.export_md(run_id)
        fid = archive.detail(run_id)['findings'][0]['id']
        triage.save(d, fid, added=True)
        self.assertEqual(archive.generate_report(run_id), {'needs_claude': [fid], 'to_decide': []})
        triage.save(d, fid, write='typed', note='Make it three.')
        self.assertEqual(archive.generate_report(run_id), {'report': 1})
        r = archive.detail(run_id)
        self.assertTrue(r['final']['fresh'])
        self.assertEqual((r['final']['n'], r['outcome']['report']['n']), (1, 1))
        out = archive.export_md(run_id)
        self.assertIn('Make it three.', out['markdown'])
        self.assertEqual(archive.detail(run_id)['outcome']['markdown'], out['path'])
        self.assertEqual(archive.detail(run_id)['outcome']['exports'][0]['report'], 1)
        # Viewing it: by its number, never by a path.
        self.assertEqual(archive.read_export(run_id, '1')['markdown'], out['markdown'])
        self.assertEqual(archive.detail(run_id)['history']['reports'][0]['exports'][0]['n'], 1)
        for bad in ('2', '0', '../etc/passwd'):
            with self.assertRaises(ValueError):
                archive.read_export(run_id, bad)
        Path(out['path']).unlink()
        with self.assertRaisesRegex(ValueError, 'no longer there'):
            archive.read_export(run_id, 1)
        archive.save_for_later(run_id)
        self.assertTrue(archive.listing(str(repo))['reviews'][0]['outcome']['saved_at'])

    def test_where_comments_could_go(self):
        self.assertEqual(archive.post_target({'forge': 'gitlab', 'pr': {'number': 97}})['label'], 'MR !97')
        self.assertEqual(archive.post_target({'forge': 'github', 'head': 'feat'})['label'], 'the open PR for feat')
        self.assertFalse(archive.post_target({'forge': 'github', 'head': 'feat', 'uncommitted': True})['possible'])

    def test_lists_reviews_across_repositories_with_running_ones_apart(self):
        a, b = self.repo('a'), self.repo('b')
        done_a = self.review(a)
        time.sleep(1.1)  # run ids and start times are by the second
        running_b = self.review(b, finish=False)
        out = archive.listing(str(a))
        self.assertEqual(out['current_repo'], project.here(str(a)))
        self.assertEqual([r['run_id'] for r in out['running']], [running_b])
        self.assertEqual([r['run_id'] for r in out['reviews']], [done_a])
        self.assertEqual(sorted(x['name'] for x in out['repos']), ['a', 'b'])
        row = out['reviews'][0]
        self.assertEqual((row['status'], row['what']['title'], row['counts']['medium']), ('done', 'feature', 1))

    def test_a_review_in_full(self):
        repo = self.repo()
        run_id = self.review(repo)
        r = archive.detail(run_id, str(repo))
        self.assertTrue(r['same_repo'])
        self.assertEqual([f['title'] for f in r['findings']], ['Two is wrong'])
        self.assertEqual(len(r['rejected']), 1)
        self.assertEqual(r['plan']['skipped'][0]['skill'], 'dependencies')
        self.assertEqual(r['history'], {'reports': [], 'posts': [], 'fresh': False})  # nothing generated or posted yet
        self.assertFalse(archive.detail(run_id, str(self.tmp))['same_repo'])
        m = r['meta']
        self.assertEqual((m['repo']['name'], m['head'], m['base'], m['source'], m['pr']), ('repo', 'feature', 'main', 'your checkout', None))
        self.assertTrue(m['head_sha'] and m['base_sha'])

    def test_a_stale_unfinished_review_is_abandoned(self):
        self.assertEqual(archive.status({'phase': 'reviewing', 'updated_at': 0}, now=runs.STALE + 1), 'abandoned')
        self.assertEqual(archive.status({'phase': 'reviewing', 'updated_at': 10}, now=20), 'running')
        self.assertEqual(archive.status({'phase': 'failed'}), 'failed')

    def test_deletes_a_finished_review_but_not_a_running_one(self):
        repo = self.repo()
        done = self.review(repo)
        running = self.review(repo, finish=False)
        with self.assertRaisesRegex(ValueError, 'still running'):
            archive.delete(running)
        self.assertEqual(archive.delete(done), {'deleted': done})
        self.assertFalse((runs.runs_dir() / done).exists())
        for bad in ('../x', 'nope', ''):
            with self.assertRaises(ValueError):
                archive.delete(bad)

    def test_peer_titles_name_the_pr(self):
        w = archive.what({'inputs': {'mode': 'peer', 'target': '!97'}},
                         {'forge': 'gitlab', 'pr': {'number': 97, 'title': 'Fix it', 'url': 'u'}})
        self.assertEqual((w['title'], w['subtitle']), ('MR !97', 'Fix it'))
        self.assertEqual(archive.what({'inputs': {'mode': 'peer', 'target': '482'}}, None)['title'], 'PR/MR 482')


class GroupTest(unittest.TestCase):
    """Runs of the same branch or PR/MR share a key, and show as one review."""

    def test_same_branch_or_pr_is_one_review(self):
        from counsel_core.archive import group
        self_run = lambda rid, head, root='/r': ({'run_id': rid, 'repo_root': root, 'inputs': {'mode': 'self'}}, {'head': head, 'base': 'HEAD'})
        self.assertEqual(group(*self_run('a', 'v0.0.2')), group(*self_run('b', 'v0.0.2')))
        self.assertNotEqual(group(*self_run('a', 'v0.0.2')), group(*self_run('b', 'v0.0.3')))
        self.assertNotEqual(group(*self_run('a', 'main', '/r1')), group(*self_run('b', 'main', '/r2')))
        peer = lambda rid, url, root: ({'run_id': rid, 'repo_root': root, 'inputs': {'mode': 'peer'}}, {'pr': {'url': url, 'number': 7}})
        # A PR reviewed twice, each time in its own clone, is still one review.
        self.assertEqual(group(*peer('a', 'https://github.com/o/r/pull/7', '/c1')), group(*peer('b', 'https://github.com/o/r/pull/7/', '/c2')))
        self.assertNotEqual(group(*peer('a', 'https://github.com/o/r/pull/7', '/c')), group(*peer('b', 'https://github.com/o/r/pull/8', '/c')))
        self.assertEqual(group({'run_id': 'x', 'inputs': {'mode': 'self'}}, None), 'run:x')

