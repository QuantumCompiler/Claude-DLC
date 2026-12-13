import shutil
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, STORE, DataDirCase

from counsel_core import catalog, manage, paths, routines, settings, store

BUGS = (STORE / 'skills' / 'bugs.md').read_text()


class ManageTest(DataDirCase):
    def mine(self, kind, name, text):
        d = paths.local_dir('skills' if kind == 'skill' else 'routines')
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{name}{'.md' if kind == 'skill' else '.toml'}"
        f.write_text(text)
        return f

    def test_editing_a_store_skill_keeps_its_store_keys_and_deleting_it_removes_it(self):
        w = manage.where('skill', 'bugs')
        self.assertEqual((w['source'], w['delete_means']), ('store', 'removes it, as the Store does (install it again any time)'))
        with self.assertRaisesRegex(ValueError, 'store key'):
            manage.save_skill('bugs', w['text'].replace('author: QuantumCompiler\n', ''), sha=w['sha'])
        out = manage.save_skill('bugs', w['text'].replace('# Bugs', '# Bugs, my way'), sha=w['sha'])
        self.assertEqual((out['was'], out['source'], Path(out['path']).parent), ('store', 'store', store.install_dir('skill')))
        self.assertIn('author: QuantumCompiler', Path(out['path']).read_text())
        self.assertEqual(store._state('skill', 'bugs', None, store.lock())['edited'], True)
        out = manage.delete('skill', 'bugs')
        self.assertEqual((out['removed'], out['taken_out_of']), (['skill/bugs'], ['default']))
        self.assertIn('taken out of default', out['how'])
        self.assertNotIn('bugs', catalog.skills())
        self.assertEqual(routines.load('default')['skills'][:2], ['security', 'missing-tests'])

    def test_a_skill_is_checked_kept_to_its_name_and_never_overwritten_from_a_stale_page(self):
        f = self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        w = manage.where('skill', 'contrast')
        with self.assertRaisesRegex(ValueError, 'the "## Levels" section is missing'):
            manage.save_skill('contrast', w['text'].replace('## Levels', '## Grades'), sha=w['sha'])
        with self.assertRaisesRegex(ValueError, 'must stay contrast'):
            manage.save_skill('contrast', w['text'].replace('name: contrast', 'name: other'), sha=w['sha'])
        manage.save_skill('contrast', w['text'].replace('# Bugs', '# Contrast'), sha=w['sha'])
        with self.assertRaisesRegex(ValueError, 'changed since you opened it'):
            manage.save_skill('contrast', w['text'], sha=w['sha'])
        self.assertIn('# Contrast', f.read_text())

    def test_deleting_yours_takes_it_out_of_its_routines_and_moves_it_to_the_trash(self):
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        front = self.mine('routine', 'front', '# Front end.\nskills = ["contrast", "bugs"]\nhunter = true\n')
        solo = self.mine('routine', 'solo', 'skills = ["contrast"]\n')
        self.assertEqual(manage.where('skill', 'contrast')['used_by'], ['front', 'solo'])
        with self.assertRaisesRegex(ValueError, 'contrast is the only skill solo runs; give it another skill, or delete that routine, first'):
            manage.delete('skill', 'contrast')
        self.assertIn('"contrast"', front.read_text())  # nothing changed
        solo.unlink()
        out = manage.delete('skill', 'contrast')
        self.assertEqual(out['taken_out_of'], ['front'])
        self.assertEqual(front.read_text(), '# Front end.\nskills = ["bugs"]\nhunter = true\n')
        self.assertTrue(Path(out['trash']).is_file())
        self.assertTrue(str(out['trash']).startswith(str(paths.local_dir('trash'))))
        self.assertNotIn('contrast', catalog.skills())
        settings.save({'routine': 'front'}, [])
        with self.assertRaisesRegex(ValueError, 'is the default routine; pick another'):
            manage.delete('routine', 'front')
        settings.save({}, ['routine'])
        self.assertIn('trash', manage.delete('routine', 'front')['how'])

    def test_a_routine_is_saved_from_the_form_and_the_default_cant_be_deleted(self):
        w = manage.where('routine', 'default')
        self.assertEqual(w['source'], 'store')
        with self.assertRaisesRegex(ValueError, 'no review skill named nope'):
            manage.save_routine('default', {'skills': ['nope'], 'hunter': True, 'min_level': 'low'}, sha=w['sha'])
        with self.assertRaisesRegex(ValueError, 'pick at least one skill'):
            manage.save_routine('default', {'skills': [], 'hunter': True, 'min_level': 'low'})
        manage.save_routine('default', {'title': 'Mine', 'skills': ['bugs', 'security'], 'hunter': False, 'min_level': 'medium', 'notes': 'Careful.'}, sha=w['sha'])
        r = routines.load('default')
        self.assertEqual((r['title'], r['skills'], r['hunter'], r['min_level'], r['notes'], routines.source('default')),
                         ('Mine', ['bugs', 'security'], False, 'medium', 'Careful.', 'store'))
        self.assertIn('version = "1.0.0"', Path(r['path']).read_text())
        with self.assertRaisesRegex(ValueError, 'is the default routine; pick another'):
            manage.delete('routine', 'default')

    def test_a_store_routine_keeps_its_store_keys_and_shows_as_edited(self):
        src = Path(self.tmp) / 'store-src'
        shutil.copytree(ROOT.parent.parent / 'Store' / 'counsel-review', src)
        with mock.patch.object(store, 'source', lambda: store.Folder(src)), mock.patch.object(store, 'plugin_version', lambda: '0.4.0'):
            store.install('routine', 'ui-changes', yes=True)
            w = manage.where('routine', 'ui-changes')
            self.assertEqual((w['source'], w['delete_means']), ('store', 'removes it, as the Store does (install it again any time)'))
            manage.save_routine('ui-changes', {'skills': ['accessibility', 'bugs'], 'hunter': True, 'min_level': 'medium'}, sha=w['sha'])
            text = Path(w['path']).read_text()
            self.assertIn('author = "QuantumCompiler"', text)
            item = next(i for i in store.listing()['items'] if i['name'] == 'ui-changes')
            self.assertEqual(item['state'], 'edited')
            self.assertEqual(manage.delete('routine', 'ui-changes')['removed'], ['routine/ui-changes'])
            self.assertNotIn('routine/ui-changes', store.lock()['items'])


    def test_renaming_a_skill_updates_the_routines_settings_and_old_lookups(self):
        from counsel_core import renames, rerun, runs
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        self.mine('routine', 'front', 'name = "Front end"\nskills = [\n  "contrast",\n  "bugs",\n]\nhunter = false\n')
        self.mine('routine', 'other', 'skills = ["security"]\n')
        out = manage.rename('skill', 'contrast', 'color-contrast')
        self.assertEqual((out['name'], out['routines_updated'], out['settings_updated']), ('color-contrast', ['front'], []))
        self.assertNotIn('contrast', catalog.skills())
        self.assertIn('name: color-contrast', Path(out['path']).read_text())
        front = routines.load('front')
        self.assertEqual((front['title'], front['skills'], front['hunter']), ('Front end', ['color-contrast', 'bugs'], False))
        self.assertEqual(renames.follow('skill', 'contrast', catalog.skills().__contains__), 'color-contrast')
        self.assertEqual(manage.rename('skill', 'color-contrast', 'contrast')['name'], 'contrast')
        self.assertEqual(renames.load()['skill'], {'color-contrast': 'contrast'})  # never a loop back to itself

    def test_renaming_a_routine_moves_the_default_and_old_names_still_load(self):
        self.mine('routine', 'front', 'name = "Front end"\nskills = ["bugs"]\n')
        settings.save({'routine': 'front'}, [])
        manage.rename('routine', 'front', 'ui')
        self.assertEqual(settings.load()['routine'], 'ui')
        self.assertEqual((routines.load('front')['name'], routines.load('front')['title']), ('ui', 'Front end'))
        self.assertNotIn('front', routines.names())

    def test_a_rename_is_refused_for_taken_names_and_bad_names_and_changes_nothing(self):
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        self.mine('routine', 'front', 'skills = ["contrast"]\n')
        for kind, name, new, why in (('skill', 'contrast', 'security', 'already the name'), ('skill', 'contrast', 'Has Space', 'letters, digits and dashes'),
                                     ('routine', 'front', 'default', 'already the name'), ('skill', 'bugs', 'contrast', 'already the name')):
            with self.subTest(kind=kind, new=new), self.assertRaisesRegex(ValueError, why):
                manage.rename(kind, name, new)
        self.assertEqual(routines.load('front')['skills'], ['contrast'])
        self.assertEqual(catalog.skills()['bugs']['source'], 'store')

    def test_the_default_routine_renamed_stays_the_default(self):
        w = manage.where('routine', 'default')
        out = manage.save_routine('default', {'skills': ['bugs'], 'hunter': False, 'min_level': 'medium'}, sha=w['sha'], new_name='standard')
        self.assertEqual((out['name'], out['source'], settings.load()['routine'], routines.names()), ('standard', 'local', 'standard', ['standard']))
        self.assertEqual(routines.load('default')['name'], 'standard')  # an old review's Run again still finds it
        self.assertNotIn('routine/default', store.lock()['items'])

    def test_a_failed_step_puts_everything_back(self):
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        front = self.mine('routine', 'front', 'skills = ["contrast"]\n')
        from counsel_core import renames
        with mock.patch.object(renames, 'record', side_effect=OSError('disk full')), self.assertRaises(OSError):
            manage.rename('skill', 'contrast', 'color-contrast')
        self.assertEqual((sorted(catalog.skills())[-1:], front.read_text()), (['security'], 'skills = ["contrast"]\n'))
        self.assertIn('contrast', catalog.skills())
        self.assertNotIn('color-contrast', catalog.skills())

    def test_several_skills_are_added_to_taken_out_of_and_deleted_together(self):
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        front = self.mine('routine', 'front', '# Mine.\nskills = ["bugs"]\nhunter = true\n')
        self.mine('routine', 'every', 'skills = "all"\n')
        out = manage.add_to_routine('front', ['contrast', 'bugs', 'security'])
        self.assertEqual((out['added'], out['had']), (['contrast', 'security'], ['bugs']))
        self.assertEqual(front.read_text(), '# Mine.\nskills = ["bugs", "contrast", "security"]\nhunter = true\n')
        with self.assertRaisesRegex(ValueError, 'every already runs every installed skill'):
            manage.add_to_routine('every', ['bugs'])
        with self.assertRaisesRegex(ValueError, 'no review skill named telepathy'):
            manage.add_to_routine('front', ['telepathy'])
        self.assertEqual(manage.take_out_of_routine('front', ['security', 'missing-tests'])['taken_out'], ['security'])
        with self.assertRaisesRegex(ValueError, 'would leave front with no skill'):
            manage.take_out_of_routine('front', ['bugs', 'contrast'])
        with self.assertRaisesRegex(ValueError, 'would leave front with no skill'):
            manage.delete_skills(['bugs', 'contrast'])
        self.assertIn('contrast', catalog.skills())  # nothing deleted
        out = manage.delete_skills(['contrast', 'performance'])
        self.assertEqual((out['deleted'], out['taken_out_of']), (['contrast', 'performance'], ['default', 'front']))
        self.assertEqual(routines.load('front')['skills'], ['bugs'])

    def test_a_new_routine_is_made_from_the_form_and_never_replaces_one(self):
        form = {'title': 'Front end', 'skills': ['bugs', 'security'], 'hunter': False, 'min_level': 'medium', 'notes': ''}
        out = manage.new_routine('Front-End', form)
        self.assertEqual((out['source'], routines.load('Front-End')['skills'], routines.load('Front-End')['hunter']),
                         ('local', ['bugs', 'security'], False))
        with self.assertRaisesRegex(ValueError, 'differ only in capitals'):
            manage.new_routine('front-end', form)
        with self.assertRaisesRegex(ValueError, 'default is already the name of a routine'):
            manage.new_routine('default', form)
        with self.assertRaisesRegex(ValueError, 'give it a name'):
            manage.new_routine('', form)
        with self.assertRaisesRegex(ValueError, 'pick at least one skill'):
            manage.new_routine('empty', dict(form, skills=[]))
        spec = self.tmp / 'spec.md'
        spec.write_text('x')
        manage.new_routine('Attached', dict(form, attach=[str(spec)]))
        self.assertEqual(routines.load('Attached')['attach'], [str(spec.resolve())])
        w = manage.where('routine', 'Attached')
        manage.save_routine('Attached', dict(form, attach=[]), sha=w['sha'])
        self.assertEqual(routines.load('Attached')['attach'], [])
        with self.assertRaisesRegex(ValueError, 'attachment: .* does not exist'):
            manage.new_routine('Gone', dict(form, attach=[str(self.tmp / 'gone.md')]))
        manage.new_routine('Ordered', dict(form, skills=['security', 'bugs']))  # the order you set is the order kept
        self.assertEqual(routines.load('Ordered')['skills'], ['security', 'bugs'])
        from counsel_core import catalog
        self.assertEqual([k['name'] for k in catalog.pool(routines.load('Ordered'))], ['security', 'bugs'])

    def test_saving_with_a_new_name_renames_then_saves(self):
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        w = manage.where('skill', 'contrast')
        out = manage.save_skill('contrast', w['text'].replace('# Bugs', '# Contrast'), sha=w['sha'], new_name='color-contrast')
        self.assertEqual(out['name'], 'color-contrast')
        self.assertIn('# Contrast', Path(out['path']).read_text())
        with self.assertRaisesRegex(ValueError, 'Levels'):  # a bad text renames nothing
            manage.save_skill('color-contrast', out['text'].replace('## Levels', '## X'), new_name='other')
        self.assertIn('color-contrast', catalog.skills())
        self.mine('routine', 'front', 'skills = ["bugs"]\n')
        r = manage.where('routine', 'front')
        out = manage.save_routine('front', {'title': 'UI', 'skills': ['bugs'], 'hunter': True, 'min_level': 'medium'}, sha=r['sha'], new_name='ui')
        self.assertEqual((out['name'], routines.load('ui')['min_level']), ('ui', 'medium'))

    def test_renaming_a_store_skill_makes_it_yours_and_updates_the_store_routine(self):
        src = Path(self.tmp) / 'store-src'
        shutil.copytree(ROOT.parent.parent / 'Store' / 'counsel-review', src)
        with mock.patch.object(store, 'source', lambda: store.Folder(src)), mock.patch.object(store, 'plugin_version', lambda: '0.4.0'):
            store.install('routine', 'ui-changes', yes=True)
            out = manage.rename('skill', 'accessibility', 'a11y')
            self.assertEqual((out['source'], out['left_store'], out['routines_updated']), ('local', True, ['ui-changes']))
            self.assertNotIn('author:', out['text'])
            self.assertEqual(routines.load('ui-changes')['skills'][0], 'a11y')
            self.assertNotIn('skill/accessibility', store.lock()['items'])
            items = {i['name']: i['state'] for i in store.listing()['items']}
            self.assertEqual((items['accessibility'], items['ui-changes']), ('available', 'edited'))


    def test_names_can_have_capitals_but_not_two_that_differ_only_in_them(self):
        from counsel_core import create
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        self.mine('routine', 'front', 'skills = ["contrast"]\n')
        out = manage.rename('skill', 'contrast', 'Contrast')  # only the capitals: renamed in place
        self.assertEqual((out['name'], Path(out['path']).name, routines.load('front')['skills']), ('Contrast', 'Contrast.md', ['Contrast']))
        self.assertEqual([f.name for f in paths.local_dir('skills').iterdir()], ['Contrast.md'])
        self.assertIn('name: Contrast', Path(out['path']).read_text())
        manage.rename('routine', 'front', 'UI-Checks')
        self.assertEqual(routines.load('UI-Checks')['skills'], ['Contrast'])
        for kind, name, new, hit in (('skill', 'Contrast', 'Security', 'security'), ('skill', 'Contrast', 'BUGS', 'bugs'),
                                     ('routine', 'UI-Checks', 'Default', 'default')):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, f'{hit} is already the name .* only in capitals'):
                manage.rename(kind, name, new)
        with self.assertRaisesRegex(ValueError, 'letters, digits and dashes'):
            manage.rename('skill', 'Contrast', 'Has Space')
        draft = {'skills': [], 'routine': {'name': 'ui-checks', 'skills': ['bugs'], 'hunter': True, 'min_level': 'low', 'notes': ''}}
        self.assertTrue(any('UI-Checks already exists' in p for p in create.check(draft)))

    def test_a_failed_capitals_only_rename_puts_the_old_name_and_text_back(self):
        f = self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        before = f.read_text()
        from counsel_core import renames
        with mock.patch.object(renames, 'record', side_effect=OSError('disk full')), self.assertRaises(OSError):
            manage.rename('skill', 'contrast', 'Contrast')
        self.assertEqual(([p.name for p in paths.local_dir('skills').iterdir()], f.read_text()), (['contrast.md'], before))


if __name__ == '__main__':
    unittest.main()
