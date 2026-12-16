"""Which project a review belongs to, and what the plugin writes to the hub."""
import json
import os
import unittest
from unittest import mock

import support
from support import commit, git, make_repo, write

from counsel_core import change, project, project_key, runs

ORIGIN = 'https://github.com/acme/widget.git'
LINK = 'https://github.com/acme/widget/pull/5'


class ProjectCase(support.DataDirCase):
    def setUp(self):
        super().setUp()
        self._old_hub = os.environ.get('CLAUDE_HUB_DIR')
        self.hub = self.tmp / 'hub'
        os.environ['CLAUDE_HUB_DIR'] = str(self.hub)

    def tearDown(self):
        if self._old_hub is None:
            os.environ.pop('CLAUDE_HUB_DIR', None)
        else:
            os.environ['CLAUDE_HUB_DIR'] = self._old_hub
        super().tearDown()

    def repo(self, name='widget', origin=None):
        r = make_repo(self.tmp / name)
        write(r, 'a.txt', 'one\n')
        commit(r)
        if origin:
            git(r, 'remote', 'add', 'origin', origin)
        write(r, 'a.txt', 'two\n')
        return r

    def start(self, r):
        return runs.start(r, 'self', None, 'default', 'main')

    def entry(self, key):
        return json.loads((self.hub / 'projects' / key / 'foundry.json').read_text())


class KeyTests(ProjectCase):
    def test_self_review_uses_the_key_of_the_repository(self):
        r = self.repo()
        out = self.start(r)
        self.assertEqual(runs.load_state(out['run_id'])['project_key'], project_key.identify(r)['key'])

    def test_origin_remote_gives_the_remote_key(self):
        r = self.repo(origin=ORIGIN)
        p = project.of_review(r)
        self.assertEqual(p['kind'], 'remote')
        self.assertEqual(p['key'], project_key.identify(r)['key'])

    def test_clone_and_diff_only_match_a_local_clone(self):
        local = self.repo(origin=ORIGIN)
        want = project_key.identify(local)['key']
        fresh = self.repo('fresh', origin=ORIGIN)
        from_clone = project.of_review(fresh, LINK, clone=True)
        from_link = project.of_review(None, LINK, diff_only=True)
        self.assertEqual(from_clone['key'], want)
        self.assertEqual(from_link['key'], want)
        for p in (from_clone, from_link):
            self.assertEqual((p['path'], p['common_dir'], p['parent'], p['aliases']), ('', None, None, []))
            project_key.register(self.hub, 'foundry', p)
        text = json.dumps(self.entry(want))
        self.assertNotIn(str(self.tmp), text)

    def test_clone_without_a_remote_falls_back_to_the_link(self):
        bare = self.repo('nolink')
        self.assertEqual(project.of_review(bare, LINK, clone=True)['key'],
                         project.of_review(None, LINK, diff_only=True)['key'])


class StartPathTests(ProjectCase):
    def changed(self):
        return {'mode': 'peer', 'forge': 'github', 'base': 'main', 'head': 'pr', 'head_sha': 'abc',
                'uncommitted': False, 'stats': {}, 'review_root': None, 'files': [], 'pr': None,
                'repo_root': None, 'diff_only': False, 'diff_file': None}

    def test_diff_only_start_records_the_link_project(self):
        want = project_key.identify(self.repo(origin=ORIGIN))['key']
        with mock.patch.object(change, 'collect_diff', return_value=self.changed() | {'diff_only': True}):
            out = runs.start(None, 'peer', LINK, 'default', 'main', diff_only=True)
        state = runs.load_state(out['run_id'])
        self.assertEqual(state['project_key'], want)
        self.assertNotIn(str(self.tmp), json.dumps(self.entry(want)))

    def test_clone_start_records_the_project_without_the_temporary_path(self):
        want = project_key.identify(self.repo(origin=ORIGIN))['key']
        fresh = self.repo('fresh', origin=ORIGIN)
        with mock.patch.object(change, 'clone_for', return_value=fresh), \
                mock.patch.object(change, 'collect_peer', return_value=self.changed()), \
                mock.patch.object(change, 'drop_clone', return_value=True):
            out = runs.start(None, 'peer', LINK, 'default', 'main', clone=True)
        state = runs.load_state(out['run_id'])
        self.assertEqual(state['project_key'], want)
        self.assertEqual(state['project']['path'], '')
        self.assertNotIn(str(fresh), json.dumps(self.entry(want)))


class HubTests(ProjectCase):
    def test_hub_receives_the_count(self):
        r = self.repo(origin=ORIGIN)
        self.start(r)
        out = self.start(r)
        key = runs.load_state(out['run_id'])['project_key']
        self.assertEqual(self.entry(key)['summary'], [{'label': 'reviews', 'value': 2}])

    def test_finishing_registers_again(self):
        r = self.repo()
        out = self.start(r)
        key = runs.load_state(out['run_id'])['project_key']
        (self.hub / 'projects' / key / 'foundry.json').unlink()
        runs.set_phase(out['run_id'], 'done')
        self.assertEqual(self.entry(key)['summary'], [{'label': 'reviews', 'value': 1}])

    def test_no_hub_writes_nothing(self):
        os.environ.pop('CLAUDE_HUB_DIR')
        self.start(self.repo())
        self.assertFalse(self.hub.exists())

    def test_failed_start_does_not_register(self):
        r = self.repo()
        with mock.patch.object(change, 'collect_self', side_effect=ValueError('boom')):
            with self.assertRaises(ValueError):
                self.start(r)
        self.assertFalse(self.hub.exists())


class NeverFailsTests(ProjectCase):
    def test_identify_error_does_not_fail_start(self):
        with mock.patch.object(project_key, 'identify', side_effect=RuntimeError('x')):
            out = self.start(self.repo())
        self.assertIsNone(runs.load_state(out['run_id'])['project_key'])

    def test_register_error_does_not_fail_start(self):
        with mock.patch.object(project_key, 'register', side_effect=RuntimeError('x')):
            out = self.start(self.repo())
        self.assertTrue(out['run_id'])


class ProjectViewTests(ProjectCase):
    """What the app's picker and all-projects view read."""

    def test_reviews_are_filtered_by_project_and_old_ones_get_a_key(self):
        from counsel_core import archive
        a, b = self.repo('one', ORIGIN), self.repo('two', 'https://github.com/acme/other.git')
        first, second = self.start(a)['run_id'], self.start(b)['run_id']
        for run in (first, second):
            runs.set_phase(run, 'done')
        f = runs.run_dir(first) / 'state.json'
        state = json.loads(f.read_text())
        del state['project_key'], state['project']  # a review saved before projects were recorded
        f.write_text(json.dumps(state))
        key = project_key.identify(a)['key']
        self.assertEqual([r['run_id'] for r in archive.listing(str(a), 'here')['reviews']], [first])
        self.assertEqual(json.loads(f.read_text())['project_key'], key)
        self.assertEqual(self.entry(key)['summary'], [{'label': 'reviews', 'value': 1}])
        self.assertEqual(len(archive.listing(str(a))['reviews']), 2)
        got = archive.projects(str(b))
        self.assertEqual(sorted(p['name'] for p in got['projects']), sorted(['widget', 'other']))
        self.assertEqual((got['unknown'], got['here']), (0, project_key.identify(b)['key']))

    def test_a_review_of_a_temporary_clone_is_filed_under_its_repository(self):
        from counsel_core import archive, paths
        mine = self.repo(origin=ORIGIN)
        own = self.start(mine)['run_id']
        theirs = self.start(mine)['run_id']
        clone = make_repo(paths.local_dir('clones') / theirs / 'widget')
        git(clone, 'remote', 'add', 'origin', ORIGIN)
        for run in (own, theirs):
            runs.set_phase(run, 'done')
        f = runs.run_dir(theirs) / 'state.json'
        state = json.loads(f.read_text()) | {'repo_root': str(clone)}
        del state['project_key'], state['project']  # an older record, saved with only the clone's folder
        f.write_text(json.dumps(state))
        out = archive.listing(str(mine))
        key = project_key.identify(mine)['key']
        self.assertEqual(out['repos'], [{'id': key, 'name': 'widget', 'count': 2}])
        self.assertEqual({r['repo_id'] for r in out['reviews']}, {key})
        self.assertEqual(out['current_repo'], key)
        self.assertNotIn(str(clone), json.dumps(self.entry(key)))


if __name__ == '__main__':
    unittest.main()
