import json
import re
import shutil
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, DataDirCase

from counsel_core import catalog, create, paths, routines, store

SEED = ROOT.parent.parent / 'Store' / 'counsel-review'


class StoreTest(DataDirCase):
    """Every test reads a store in a local folder: store.source() is replaced, so nothing touches the network."""

    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp) / 'store-src'
        shutil.copytree(SEED, self.folder)
        for f in list(self.folder.glob('*/*')):
            f.write_text(re.sub(r'min-plugin(: | = ")[0-9.]+', r'min-plugin\g<1>0.1.0', f.read_text()))
        store.write_index(self.folder)
        from support import install_starter
        install_starter(self.data, self.folder)  # as installed from this folder, so nothing shows an update
        self.src = mock.patch.object(store, 'source', lambda: store.Folder(self.folder))
        self.src.start()

    def tearDown(self):
        self.src.stop()
        super().tearDown()

    def add(self, rel, text):
        f = self.folder / rel
        f.write_text(text)
        store.write_index(self.folder)
        return f

    def bump(self, rel, old, new):
        f = self.folder / rel
        self.add(rel, f.read_text().replace(old, new))

    def state(self, k):
        return next(i for i in store.listing()['items'] if f"{i['kind']}/{i['name']}" == k)

    def test_install_shows_every_file_first_then_writes_it_and_locks_it(self):
        pre = store.install('skill', 'accessibility')
        self.assertFalse(pre['installed'])
        self.assertIn('# Accessibility', pre['plan'][0]['text'])
        self.assertFalse((paths.local_dir('store') / 'skills' / 'accessibility.md').exists())
        out = store.install('skill', 'accessibility', yes=True, commit=pre['commit'])
        self.assertTrue(out['installed'])
        s = catalog.skills()['accessibility']
        self.assertEqual((s['source'], s['local']), ('store', False))
        entry = store.lock()['items']['skill/accessibility']
        self.assertEqual((entry['source'], entry['commit'], entry['version'], entry['with']), ('folder', pre['commit'], '1.0.0', None))
        self.assertEqual(self.state('skill/accessibility')['state'], 'installed')
        self.assertEqual(catalog.skills()['bugs']['source'], 'store')
        # create counts store items among the names already taken
        self.assertTrue(any('already exists' in p for p in create.check({'skills': [{'name': 'accessibility'}], 'routine': None})))

    def test_a_routine_brings_the_skills_it_needs_and_only_those(self):
        pre = store.show('routine', 'ui-changes')
        self.assertEqual(pre['also'], ['accessibility'])
        out = store.install('routine', 'ui-changes', yes=True)
        self.assertEqual([p['name'] for p in out['plan']], ['ui-changes', 'accessibility'])
        self.assertEqual(store.lock()['items']['skill/accessibility']['with'], 'routine/ui-changes')
        r = routines.load('ui-changes')
        self.assertEqual([s['name'] for s in catalog.pool(r)], ['accessibility', 'bugs', 'missing-tests'])
        self.assertIn('ui-changes', routines.names())
        self.assertEqual(routines.source('ui-changes'), 'store')
        # Removing the routine offers the skill that came with it, and removes it only when asked.
        self.assertEqual(store.removal('routine', 'ui-changes'), {'item': 'routine/ui-changes', 'used_by': [], 'came_with': ['accessibility']})
        self.assertEqual(store.remove('routine', 'ui-changes', with_skills=['accessibility'])['removed'], ['routine/ui-changes', 'skill/accessibility'])
        self.assertFalse({'routine/ui-changes', 'skill/accessibility'} & set(store.lock()['items']))
        self.assertNotIn('accessibility', catalog.skills())

    def test_a_routine_needing_a_skill_found_nowhere_is_refused(self):
        self.bump('routines/ui-changes.toml', '"missing-tests"]', '"missing-tests", "telepathy"]')
        with self.assertRaisesRegex(ValueError, 'nowhere, not even in the store: telepathy'):
            store.install('routine', 'ui-changes', yes=True)

    def test_a_bad_checksum_installs_nothing_at_all(self):
        (self.folder / 'skills' / 'accessibility.md').write_text('---\nname: accessibility\n---\nchanged after the index\n')
        with self.assertRaisesRegex(ValueError, 'doesn’t match the store’s checksum'):
            store.install('routine', 'ui-changes', yes=True)
        before = store.lock()['items']
        self.assertFalse((paths.local_dir('store') / 'skills' / 'accessibility.md').exists())
        self.assertFalse((paths.local_dir('store') / 'routines' / 'ui-changes.toml').exists())
        self.assertEqual(store.lock()['items'], before)

    def test_installing_one_you_have_replaces_yours_after_saying_so(self):
        from counsel_core import settings
        with self.assertRaisesRegex(ValueError, 'bugs is already installed'):
            store.install('skill', 'bugs', yes=True)
        mine = paths.local_dir('skills')
        mine.mkdir(parents=True)
        (mine / 'Accessibility.md').write_text((self.folder / 'skills' / 'accessibility.md').read_text().replace('name: accessibility', 'name: Accessibility'))
        pre = store.install('skill', 'accessibility')
        self.assertEqual((pre['plan'][0]['action'], pre['plan'][0]['replaces']), ('replace', 'Accessibility'))
        out = store.install('skill', 'accessibility', yes=True, commit=pre['commit'])
        self.assertTrue(Path(out['trashed'][0]).is_file())  # yours is in the trash, not erased
        self.assertFalse((mine / 'Accessibility.md').exists())
        self.assertEqual(catalog.skills()['accessibility']['source'], 'store')
        # Your Default routine: the store's default replaces it, and stays the default routine.
        rd = paths.local_dir('routines')
        rd.mkdir(parents=True)
        (paths.local_dir('store') / 'routines' / 'default.toml').unlink()
        lk = store.lock(); lk['items'].pop('routine/default'); store._save_lock(lk)
        (rd / 'Default.toml').write_text('name = "Default"\nskills = ["bugs"]\nhunter = true\nmin-level = "low"\n')
        settings.save({'routine': 'Default'}, [])
        self.assertEqual(store.install('routine', 'default')['plan'][0]['replaces'], 'Default')
        out = store.install('routine', 'default', yes=True)
        self.assertEqual((out['default_routine'], settings.load()['routine']), ('default', 'default'))
        self.assertEqual(routines.source('default'), 'store')
        self.assertFalse((rd / 'Default.toml').exists())
        # A store item that appears as yours later wins, and the store marks its item shadowed.
        (mine / 'accessibility.md').write_text((self.folder / 'skills' / 'accessibility.md').read_text())
        st = self.state('skill/accessibility')
        self.assertEqual((st['state'], st['shadowed_by']), ('shadowed', 'yours'))
        self.assertEqual(catalog.skills()['accessibility']['source'], 'local')

    def test_a_routines_skills_are_installed_updated_or_replaced_by_their_author(self):
        mine = paths.local_dir('skills')
        mine.mkdir(parents=True)
        # Yours by the same author is replaced; yours by someone else is kept and used.
        (mine / 'accessibility.md').write_text((self.folder / 'skills' / 'accessibility.md').read_text())
        (mine / 'missing-tests.md').write_text((self.folder / 'skills' / 'missing-tests.md').read_text().replace('author: QuantumCompiler', 'author: someone-else'))
        (paths.local_dir('store') / 'skills' / 'missing-tests.md').unlink()
        lk = store.lock(); lk['items'].pop('skill/missing-tests'); store._save_lock(lk)
        # An installed skill with a newer version in the store is updated.
        self.bump('skills/bugs.md', 'version: 1.0.0', 'version: 1.1.0')
        pre = store.install('routine', 'ui-changes')
        self.assertEqual([(p['name'], p['action'], p['from_version']) for p in pre['plan']],
                         [('ui-changes', 'install', None), ('accessibility', 'replace', None), ('bugs', 'update', '1.0.0')])
        self.assertIn('missing-tests: your own missing-tests is kept', pre['kept'][0])
        out = store.install('routine', 'ui-changes', yes=True, commit=pre['commit'])
        self.assertEqual(store.lock()['items']['skill/bugs']['version'], '1.1.0')
        self.assertEqual(store.lock()['items']['skill/bugs']['with'], 'routine/default')  # where it first came from
        self.assertEqual(store.lock()['items']['skill/accessibility']['with'], 'routine/ui-changes')
        self.assertEqual({s['name']: s['source'] for s in catalog.pool(routines.load('ui-changes'))},
                         {'accessibility': 'store', 'bugs': 'store', 'missing-tests': 'local'})
        self.assertEqual(len(out['trashed']), 1)

    def test_update_shows_the_diff_and_refuses_hand_edits_unless_forced(self):
        store.install('skill', 'accessibility', yes=True)
        self.bump('skills/accessibility.md', 'version: 1.0.0', 'version: 1.1.0\n')
        self.bump('skills/accessibility.md', 'the kind of break', 'the sort of break')
        self.assertEqual(self.state('skill/accessibility')['state'], 'update')
        pre = store.update()
        self.assertEqual((pre['updated'], pre['changes'][0]['from'], pre['changes'][0]['to']), (False, '1.0.0', '1.1.0'))
        self.assertIn('-Find changes that make the interface harder', pre['changes'][0]['diff'])
        installed = paths.local_dir('store') / 'skills' / 'accessibility.md'
        installed.write_text(installed.read_text() + '\nMy own note.\n')
        self.assertEqual(self.state('skill/accessibility')['state'], 'edited')
        out = store.update(yes=True)
        self.assertFalse(out['updated'])
        self.assertIn('edited by hand', out['refused'][0])
        out = store.update('skill/accessibility', yes=True, force=True)
        self.assertTrue(out['updated'])
        self.assertIn('the sort of break', installed.read_text())
        self.assertEqual((store.lock()['items']['skill/accessibility']['version'], self.state('skill/accessibility')['state']), ('1.1.0', 'installed'))

    def test_remove_is_refused_while_a_routine_names_the_skill(self):
        store.install('skill', 'accessibility', yes=True)
        mine = paths.local_dir('routines')
        mine.mkdir(parents=True)
        (mine / 'front.toml').write_text('skills = ["accessibility", "bugs"]\n')
        with self.assertRaisesRegex(ValueError, r'used by front \(yours\)'):
            store.remove('skill', 'accessibility')
        self.assertEqual(store.remove('skill', 'accessibility', force=True)['removed'], ['skill/accessibility'])
        with self.assertRaisesRegex(ValueError, 'not installed'):
            store.remove('skill', 'accessibility')

    def test_an_item_for_a_newer_plugin_is_refused(self):
        self.bump('skills/accessibility.md', 'min-plugin: 0.1.0', 'min-plugin: 9.0.0')
        self.assertTrue(self.state('skill/accessibility')['too_new'])
        with self.assertRaisesRegex(ValueError, 'needs counsel-review 9.0.0 or later'):
            store.install('skill', 'accessibility', yes=True)

    def test_copy_to_mine_drops_the_store_keys(self):
        store.install('routine', 'ui-changes', yes=True)
        out = store.copy('skill', 'accessibility', 'my-a11y')
        text = Path(out['to']).read_text()
        self.assertIn('name: my-a11y', text)
        self.assertNotIn('author:', text)
        self.assertEqual(catalog.skills()['my-a11y']['source'], 'local')
        r = Path(store.copy('routine', 'ui-changes', 'my-ui')['to']).read_text()
        self.assertIn('name = "my-ui"', r)
        self.assertNotIn('version', r)
        with self.assertRaisesRegex(ValueError, 'already the name'):
            store.copy('skill', 'accessibility', 'bugs')

    def test_offline_shows_the_cached_index_and_installs_nothing(self):
        store.listing()
        with mock.patch.object(store.Folder, 'pin', side_effect=store.Offline('no network')):
            ls = store.listing()
            in_store = len(json.loads((self.folder / 'store.json').read_text())['items'])
            self.assertEqual((ls['offline'], ls['error'], len(ls['items'])), (True, 'no network', in_store))
            with self.assertRaisesRegex(store.Offline, 'nothing can be installed'):
                store.install('skill', 'accessibility', yes=True)

    def test_a_broken_index_is_refused_whole(self):
        ix = json.loads((self.folder / 'store.json').read_text())
        ix['items'][0]['path'] = '../../../etc/passwd'
        (self.folder / 'store.json').write_text(json.dumps(ix))
        with self.assertRaisesRegex(ValueError, 'broken entry'):
            store.install('skill', 'accessibility', yes=True)

    def test_several_skills_install_in_one_step_after_reading_them(self):
        removed = store.remove('skill', 'bugs', force=True)['removed'] + store.remove('skill', 'security', force=True)['removed']
        self.assertEqual(removed, ['skill/bugs', 'skill/security'])
        pre = store.install_skills(['bugs', 'security', 'bugs'])
        self.assertEqual(([p['name'] for p in pre['plan']], pre['installed']), (['bugs', 'security'], False))
        self.assertNotIn('bugs', catalog.skills())
        out = store.install_skills(['bugs', 'security'], yes=True, commit=pre['commit'])
        self.assertTrue(out['installed'])
        self.assertEqual((catalog.skills()['bugs']['source'], store.lock()['items']['skill/security']['with']), ('store', None))
        with self.assertRaisesRegex(ValueError, 'bugs is already installed'):
            store.install_skills(['bugs'])
        with self.assertRaisesRegex(ValueError, 'no review skill named telepathy'):
            store.install_skills(['telepathy'])

    def test_findings_name_their_skills_plainly(self):
        from counsel_core import report  # every skill comes from the store now, so none is marked as such
        self.assertEqual(report.skill_names({'skills': ['accessibility', 'bugs'], 'store_skills': ['accessibility']}), 'accessibility, bugs')

    def test_the_folder_named_in_the_environment_is_the_source(self):
        self.src.stop()
        try:
            with mock.patch.dict('os.environ', {'COUNSEL_REVIEW_STORE': str(self.folder)}):
                self.assertIsInstance(store.source(), store.Folder)
            with mock.patch.dict('os.environ', {}, clear=False):
                import os
                os.environ.pop('COUNSEL_REVIEW_STORE', None)
                self.assertIsInstance(store.source(), store.GitHub)
        finally:
            self.src.start()

    def test_publish_prepares_the_file_and_the_commands_and_sends_nothing(self):
        from support import make_repo
        clone = make_repo(Path(self.tmp) / 'clone')
        shutil.copytree(SEED, clone / 'Store' / 'counsel-review')
        mine = paths.local_dir('skills')
        mine.mkdir(parents=True)
        text = (self.folder / 'skills' / 'accessibility.md').read_text()
        (mine / 'contrast.md').write_text(store._with_keys('skill', text, {'version': '0.0.1'}).replace('name: accessibility', 'name: contrast')
                                          .replace('version: 0.0.1\n', ''))
        with self.assertRaisesRegex(ValueError, 'needs --author'):
            store.publish('skill', 'contrast', clone, '')
        with mock.patch('subprocess.run') as run:
            out = store.publish('skill', 'contrast', clone, 'kim')
            run.assert_not_called()
        f = clone / 'Store' / 'counsel-review' / 'skills' / 'contrast.md'
        self.assertIn('version: 1.0.0\nauthor: kim\nmin-plugin: ' + store.plugin_version() + '\n---', f.read_text())
        self.assertEqual(out['problems'], [])
        self.assertIn('contrast', [i['name'] for i in json.loads((clone / 'Store' / 'counsel-review' / 'store.json').read_text())['items']])
        self.assertEqual(out['commands'][1], 'git switch -c store/skill-contrast')
        self.assertTrue(out['commands'][-1].startswith('gh pr create --repo QuantumCompiler/Claude-DLC'))
        self.assertEqual(store.publish('skill', 'contrast', clone, 'kim')['version'], '1.1.0')
        with self.assertRaisesRegex(ValueError, 'publish a higher version'):
            store.publish('skill', 'contrast', clone, 'kim', version='1.0.5')
        with self.assertRaisesRegex(ValueError, 'only your own'):
            store.publish('skill', 'bugs', clone, 'kim')
        with self.assertRaisesRegex(ValueError, 'not a clone of Claude-DLC'):
            store.publish('skill', 'contrast', Path(self.tmp), 'kim')
        # A routine of yours, too.
        routines_dir = paths.local_dir('routines')
        routines_dir.mkdir(parents=True)
        (routines_dir / 'front.toml').write_text('skills = ["contrast", "bugs"]\nhunter = false\n')
        out = store.publish('routine', 'front', clone, 'kim')
        r = (clone / 'Store' / 'counsel-review' / 'routines' / 'front.toml').read_text()
        self.assertIn('author = "kim"', r)
        self.assertEqual(out['problems'], [])

    def test_the_official_source_only_runs_git_ls_remote_and_reads_raw_githubusercontent(self):
        with mock.patch('subprocess.run') as run:
            run.return_value = mock.Mock(returncode=0, stdout='a' * 40 + '\trefs/heads/main\n', stderr='')
            self.assertEqual(store.GitHub().pin(), 'a' * 40)
            self.assertEqual(run.call_args.args[0], ['git', 'ls-remote', store.REPO, store.REF])
        with mock.patch('urllib.request.urlopen') as op:
            op.return_value.__enter__.return_value.read.return_value = b'x' * 10
            store.GitHub().read('b' * 40, 'skills/a.md', 100)
            self.assertEqual(op.call_args.args[0].full_url,
                             'https://raw.githubusercontent.com/QuantumCompiler/Claude-DLC/' + 'b' * 40 + '/Store/counsel-review/skills/a.md')


if __name__ == '__main__':
    unittest.main()
