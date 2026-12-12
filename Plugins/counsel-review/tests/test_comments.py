import json
import unittest
from pathlib import Path

from support import DataDirCase

from counsel_core import comments, forge


def f(**over):
    x = {'id': 'F1', 'level': 'critical', 'title': 'Token check skipped', 'file': 'src/x.py', 'start_line': 3,
         'end_line': 4, 'blurb': 'No header gets through.', 'confidence': 'high', 'skills': ['security'],
         'in_diff': True, 'snippet': {'start': 1, 'lines': ['a', 'b', 'c', 'd'], 'flagged': [3, 4]}}
    x.update(over)
    return x


class Runner:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, args, cwd=None, stdin=None):
        self.calls.append({'args': args, 'stdin': json.loads(stdin) if stdin else None})
        for prefix, out in self.answers:
            if args[:len(prefix)] == prefix:
                if isinstance(out, Exception):
                    raise out
                return out
        return '{}'


class CommentsTest(DataDirCase):
    def run_dir(self, found, mode='peer', kind='github'):
        d = self.tmp / 'run'
        d.mkdir(exist_ok=True)
        pr = {'number': 482, 'url': 'https://example/pr/482', 'title': 't', 'author': 'sam'} if mode == 'peer' else None
        (d / 'change.json').write_text(json.dumps({
            'mode': mode, 'forge': kind, 'repo_root': str(self.tmp), 'review_root': str(self.tmp), 'base': 'main',
            'base_sha': 'BASESHA', 'head': 'feature', 'head_sha': 'HEADSHA', 'stats': {'files': 1}, 'files': [], 'pr': pr}))
        counts = {lv: sum(1 for x in found if x['level'] == lv) for lv in ('critical', 'medium', 'low')}
        (d / 'findings.json').write_text(json.dumps({'findings': found, 'rejected': [], 'counts': counts}))
        (d / 'state.json').write_text(json.dumps({'inputs': {'forge': kind}}))
        return d

    def test_inline_vs_summary(self):
        d = self.run_dir([f(), f(id='F2', level='medium', title='Elsewhere', file='src/y.py', in_diff=False)])
        p = comments.build(d, runner=Runner())
        self.assertEqual(p['forge'], 'github')
        self.assertEqual(p['number'], 482)
        [c] = p['inline']
        self.assertEqual((c['path'], c['start_line'], c['line']), ('src/x.py', 3, 4))
        self.assertIn('Elsewhere', p['summary'])
        self.assertNotIn('Token check skipped', p['summary'])
        self.assertIn('| 1 | 1 | 0 |', p['summary'])
        self.assertTrue((d / 'comments.json').exists())

    def test_body_has_level_and_blurb(self):
        d = self.run_dir([f(fix='deny()', fix_lang='ts')])
        body = comments.build(d, runner=Runner())['inline'][0]['body']
        self.assertTrue(body.startswith('**🔴 Critical · Token check skipped**'))
        self.assertIn('No header gets through.', body)
        self.assertIn('```ts\ndeny()\n```', body)

    def test_post_requires_yes(self):
        d = self.run_dir([f()])
        comments.build(d, runner=Runner())
        with self.assertRaisesRegex(ValueError, 'not confirmed'):
            comments.post(d, yes=False, runner=Runner())

    def test_post_github_calls(self):
        d = self.run_dir([f(), f(id='F2', title='Single', start_line=7, end_line=7)])
        comments.build(d, runner=Runner())
        run = Runner([(['gh', 'api'], json.dumps({'html_url': 'https://github.com/acme/app/pull/482#review-1'}))])
        out = comments.post(d, yes=True, runner=run)
        [call] = run.calls
        self.assertIn('repos/{owner}/{repo}/pulls/482/reviews', call['args'])
        body = call['stdin']
        self.assertEqual(body['commit_id'], 'HEADSHA')
        self.assertEqual(body['event'], 'COMMENT')
        multi, single = body['comments']
        self.assertEqual((multi['start_line'], multi['line'], multi['side']), (3, 4, 'RIGHT'))
        self.assertNotIn('start_line', single)
        self.assertEqual(out, {'posted': 2, 'url': 'https://github.com/acme/app/pull/482#review-1'})

    def test_post_gitlab_calls(self):
        d = self.run_dir([f()], kind='gitlab')
        comments.build(d, runner=Runner())
        run = Runner()
        out = comments.post(d, yes=True, runner=run)
        discussion, note = run.calls
        self.assertIn('projects/:id/merge_requests/482/discussions', discussion['args'])
        pos = discussion['stdin']['position']
        self.assertEqual((pos['new_path'], pos['new_line'], pos['head_sha'], pos['base_sha']),
                         ('src/x.py', 4, 'HEADSHA', 'BASESHA'))
        self.assertIn('projects/:id/merge_requests/482/notes', note['args'])
        self.assertIn('counsel-review', note['stdin']['body'])
        self.assertEqual(out['posted'], 1)

    def test_self_finds_open_pr(self):
        d = self.run_dir([f()], mode='self')
        run = Runner([(['gh', 'pr', 'view'], json.dumps({'number': 9, 'url': 'https://github.com/acme/app/pull/9'}))])
        self.assertEqual(comments.build(d, runner=run)['number'], 9)

    def test_self_without_pr_errors(self):
        d = self.run_dir([f()], mode='self')
        run = Runner([(['gh', 'pr', 'view'], forge.ForgeError('no pull requests found for branch "feature"'))])
        with self.assertRaisesRegex(forge.ForgeError, 'no open PR/MR for feature'):
            comments.build(d, runner=run)

    def test_no_forge_errors(self):
        d = self.run_dir([f()], mode='self', kind=None)
        with self.assertRaisesRegex(forge.ForgeError, 'GitHub or GitLab'):
            comments.build(d, runner=Runner())


if __name__ == '__main__':
    unittest.main()
