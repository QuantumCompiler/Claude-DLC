"""A review names the changed files no reviewer read. A large made-up pull request, run folders written by hand:
no model, no forge."""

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
import mcp_server  # noqa: E402
from counsel_core import archive, auto, comments, coverage, engine, findings, report, routines  # noqa: E402

GIVEN = [f'src/orders/order_{i}.py' for i in range(110)]
SKIPPED = [f'src/billing/invoice_{i}.py' for i in range(200)]
GENERATED = [f'gen/client_{i}.py' for i in range(51)]
EVERY = GIVEN + SKIPPED + GENERATED  # 361


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        env = mock.patch.dict(os.environ, {'CLAUDE_PLUGIN_DATA': str(self.temp / 'data'), 'HOME': str(self.temp)})
        env.start()
        self.addCleanup(env.stop)

    def run_folder(self, files=EVERY, plan=None, finished=('bugs', 'security'), pool=('bugs', 'security')):
        d = self.temp / 'run'
        (d / 'findings').mkdir(parents=True, exist_ok=True)
        change = {'mode': 'peer', 'forge': 'github', 'head': 'feature', 'base': 'main', 'head_sha': 'a' * 40,
                  'base_sha': 'b' * 40, 'review_root': str(self.temp), 'repo_root': str(self.temp),
                  'stats': {'files': len(files)}, 'pr': {'number': 7, 'title': 'Orders', 'url': 'u', 'author': 'sam'},
                  'files': [{'path': p, 'status': 'M', 'ranges': [[1, 2]]} for p in files]}
        if plan is None:
            plan = {'run': [{'skill': 'bugs', 'files': GIVEN}, {'skill': 'security', 'files': GIVEN[:5]}],
                    'skipped': [], 'left_out': [{'files': GENERATED, 'why': 'generated from the schema'}]}
        (d / 'change.json').write_text(json.dumps(change))
        (d / 'plan.json').write_text(json.dumps(plan))
        (d / 'pack.json').write_text(json.dumps({'pool': [{'name': n} for n in pool]}))
        for skill in finished:
            (d / 'findings' / f'{skill}.json').write_text(json.dumps({'skill': skill, 'findings': []}))
        return d


class WhatWasRead(Base):
    def test_every_file_no_reviewer_was_given_with_its_reason(self):
        d = self.run_folder()
        unread = findings.check(d, 'low')['unread']
        self.assertEqual([x['path'] for x in unread], SKIPPED + GENERATED)
        self.assertEqual({x['why'] for x in unread[:200]}, {coverage.NOBODY})
        self.assertEqual({x['why'] for x in unread[200:]}, {'generated from the schema'})

    def test_a_reviewer_that_did_not_finish_read_nothing(self):
        d = self.run_folder(finished=('security',))
        why = {x['path']: x['why'] for x in coverage.compute(d)}
        self.assertNotIn(GIVEN[0], why)  # the other reviewer it was given to did
        self.assertEqual(why[GIVEN[5]], 'the reviewer given it did not finish (bugs)')

    def test_a_skill_outside_the_pool_was_not_run(self):
        d = self.run_folder(pool=('security',))
        self.assertIn(GIVEN[5], [x['path'] for x in coverage.compute(d)])

    def test_a_plan_from_before_left_out(self):
        d = self.run_folder(plan={'run': [{'skill': 'bugs', 'files': GIVEN}], 'skipped': []})
        self.assertEqual(len(coverage.compute(d)), 251)

    def test_a_review_checked_before_this_is_worked_out_when_read(self):
        d = self.run_folder()
        (d / 'findings.json').write_text(json.dumps({'findings': [], 'rejected': [], 'counts': {}}))
        self.assertEqual(len(coverage.of(d)), 251)


class WhatIsSaid(Base):
    def test_the_report(self):
        d = self.run_folder()
        findings.check(d, 'low')
        text = report.render(d)
        self.assertIn('251 of 361 changed files were not read by any reviewer', text)
        self.assertIn('No findings in the files read.', text)
        self.assertNotIn('\nNo findings.', text)
        for name in SKIPPED + GENERATED:
            self.assertIn(f'- `{name}`', text)

    def test_nothing_is_added_when_all_were_read(self):
        d = self.run_folder(files=GIVEN)
        findings.check(d, 'low')
        text = report.render(d)
        self.assertIn('\nNo findings.', text)
        self.assertNotIn('not read', text)

    def test_the_posted_comment_folds_the_list(self):
        d = self.run_folder()
        findings.check(d, 'low')
        body = comments.build(d)['summary']
        self.assertIn('251 of 361 changed files were not read', body)
        self.assertIn('No findings in the files read.', body)
        self.assertIn('<summary>251 file names</summary>', body)
        for name in SKIPPED + GENERATED:
            self.assertIn(f'`{name}`', body)

    def test_your_own_comment_does_not_stand_alone(self):
        d = self.run_folder()
        findings.check(d, 'low')
        body = comments._summary({'findings': [], 'counts': {}}, [], {'decision': 'approve', 'comment': 'Looks good.'},
                                 d, {'forge': 'github'})
        self.assertTrue(body.startswith('Looks good.'))
        self.assertIn('251 of 361', body)

    def test_a_list_past_the_size_limit_is_counted(self):
        files = [f'src/{"long_folder_name/" * 10}file_{i}.py' for i in range(1000)]
        d = self.run_folder(files=files, plan={'run': [], 'skipped': []})
        findings.check(d, 'low')
        body = comments.build(d)['summary']
        self.assertLessEqual(len(body), comments.BODY_LIMIT['github'])
        shown = body.count('\n- `')
        self.assertIn(f'{1000 - shown} more file names are not shown', body)
        self.assertEqual(report.render(d).count('\n- `'), 1000)

    def test_names_and_reasons_make_no_markup(self):
        self.assertEqual(coverage.code('a`b'), '``a`b``')
        self.assertEqual(coverage.code('`a'), '`` `a ``')
        self.assertNotIn('\n', coverage.code('a\n## Approved'))
        why = coverage.plain('see [this](http://x) @sam <b>')
        self.assertNotIn('](', why.replace('\\]', ''))
        self.assertNotIn('@sam', why)
        self.assertIn('\\<b\\>', why)

    def test_the_apps_review_and_the_auto_summary(self):
        self.assertIn('NotReadCard', (ROOT / 'app' / 'src' / 'views' / 'review' / 'ReviewPage.tsx').read_text())
        self.assertIn("'unread': coverage.of(d)", Path(archive.__file__).read_text())
        p = {'post_min_level': 'low'}
        self.assertEqual(auto._summary(p, [], [], 'comment', True), 'No problems found in the files read.')


class NoApprovalOfWhatWasNotRead(Base):
    def applied(self, approve_when, files=EVERY, found=()):
        d = self.run_folder(files=files)
        (d / 'findings.json').write_text(json.dumps({'findings': list(found), 'rejected': [], 'counts': {},
                                                     **({'unread': coverage.compute(d)})}))
        policy = auto.DEFAULTS | {'name': 'p', 'approve_when': approve_when}
        with mock.patch('counsel_core.generated.generate', return_value={'n': 1}):
            result = auto.apply(d, policy)
        return result, json.loads((d / 'triage.json').read_text())['review']

    def test_approve_becomes_comment(self):
        for when in ('always', 'none_found', 'clean'):
            with self.subTest(when=when):
                result, review = self.applied(when)
                self.assertEqual((result['decision'], review['decision']), ('comment', 'comment'))
                self.assertIn('Not approved: 251 of 361 changed files were not read', review['comment'])

    def test_request_changes_stays_and_a_whole_read_still_approves(self):
        self.assertEqual(self.applied('request_changes')[0]['decision'], 'request_changes')
        result, review = self.applied('none_found', files=GIVEN)
        self.assertEqual(result['decision'], 'approve')
        self.assertNotIn('unread', result)


class TheRoutineForAPullRequest(Base):
    """counsel_review in peer mode: which routine, and whether it is reviewed from the local copy."""

    def reviewed(self, **args):
        with mock.patch.object(engine, 'want', return_value={}) as want, \
                mock.patch.object(engine, 'begin', return_value=('e', {'status': 'pass', 'result': {'run_id': 'r'}})):
            out = mcp_server.t_review({'mode': 'peer', **args})
        return out, want.call_args.kwargs

    def copy_of_the_repository(self):
        root = self.temp / 'orders'
        folder = root / '.claude' / 'foundry' / 'routines'
        folder.mkdir(parents=True)
        (folder / 'release.toml').write_text('skills = "all"\n')
        subprocess.run(['git', 'init', '-q', str(root)], check=True)
        subprocess.run(['git', '-C', str(root), 'remote', 'add', 'origin', 'https://github.com/acme/orders.git'],
                       check=True)
        return str(root)

    def test_a_number_with_the_local_copy(self):
        root = self.copy_of_the_repository()
        for where in ('folder', 'cwd'):
            out, sent = self.reviewed(target='482', **{where: root})
            self.assertEqual((out['routine'], out['routine_why']), ('release', "the project's only routine"))
            self.assertNotIn('clone', sent)

    def test_a_link_to_the_same_repository_is_still_cloned(self):
        out, sent = self.reviewed(target='https://github.com/acme/orders/pull/482', folder=self.copy_of_the_repository())
        self.assertEqual(out['routine'], 'release')
        self.assertTrue(sent['clone'])

    def test_a_link_to_another_repository(self):
        out, sent = self.reviewed(target='https://github.com/acme/billing/pull/3', folder=self.copy_of_the_repository())
        self.assertEqual(out['routine'], 'default')
        self.assertIn('another repository', out['routine_why'])

    def test_no_repository(self):
        for args, said in (({}, 'no local copy'), ({'folder': str(self.temp)}, 'not a git repository')):
            out, sent = self.reviewed(target='482', **args)
            self.assertEqual(out['routine'], 'default')
            self.assertIn(said, out['routine_why'])
            self.assertTrue(sent['clone'])

    def test_a_named_routine_is_kept(self):
        out, sent = self.reviewed(target='482', folder=self.copy_of_the_repository(), routine='quick')
        self.assertEqual((sent['routine'], out['routine_why']), ('quick', 'you named it'))


class TheRoutine(Base):
    def project(self, *names):
        root = self.temp / f'project{len(names)}{"".join(names)}'
        (root / '.git').mkdir(parents=True, exist_ok=True)
        folder = root / '.claude' / 'foundry' / 'routines'
        folder.mkdir(parents=True, exist_ok=True)
        for name in names:
            (folder / f'{name}.toml').write_text('skills = "all"\n')
        return root

    def test_the_projects_only_or_default_routine(self):
        for names, mine, want in ((['release'], 'default', 'release'), (['default', 'release'], 'default', 'default'),
                                  (['quick', 'release'], 'release', 'release'), (['quick', 'release'], 'default', 'default'),
                                  ([], 'default', 'default')):
            with self.subTest(names=names, mine=mine):
                name, why = routines.for_project(self.project(*names), mine)
                self.assertEqual(name, want)
                self.assertTrue(why)


if __name__ == '__main__':
    unittest.main()
