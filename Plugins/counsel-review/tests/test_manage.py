import shutil
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, DataDirCase

from counsel_core import catalog, manage, paths, routines, settings, store

BUGS = (ROOT / 'review-skills' / 'bugs.md').read_text()


class ManageTest(DataDirCase):
    def mine(self, kind, name, text):
        d = paths.local_dir('skills' if kind == 'skill' else 'routines')
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{name}{'.md' if kind == 'skill' else '.toml'}"
        f.write_text(text)
        return f

    def test_editing_a_builtin_saves_your_version_and_deleting_it_brings_the_builtin_back(self):
        w = manage.where('skill', 'bugs')
        self.assertEqual((w['source'], w['can_delete']), ('builtin', False))
        with self.assertRaisesRegex(ValueError, 'built in and can’t be deleted; turn it off with its switch in Routines & Skills'):
            manage.delete('skill', 'bugs')
        out = manage.save_skill('bugs', BUGS.replace('# Bugs', '# Bugs, my way'), sha=w['sha'])
        self.assertEqual((out['was'], out['source'], out['overrides_builtin']), ('builtin', 'local', True))
        self.assertEqual(catalog.skills()['bugs']['source'], 'local')
        self.assertIn('Bugs, my way', (ROOT / 'review-skills' / 'bugs.md').read_text().replace('# Bugs\n', '# Bugs, my way\n'))
        self.assertNotIn('my way', (ROOT / 'review-skills' / 'bugs.md').read_text())
        gone = manage.delete('skill', 'bugs')
        self.assertEqual(gone['how'], 'the built-in is used again')
        self.assertEqual(catalog.skills()['bugs']['source'], 'builtin')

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

    def test_deleting_yours_moves_it_to_the_trash_and_is_refused_while_a_routine_names_it(self):
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        self.mine('routine', 'front', 'skills = ["contrast", "bugs"]\n')
        with self.assertRaisesRegex(ValueError, 'front uses it; take it out of that routine first, or delete it anyway'):
            manage.delete('skill', 'contrast')
        out = manage.delete('skill', 'contrast', force=True)
        self.assertTrue(Path(out['trash']).is_file())
        self.assertTrue(str(out['trash']).startswith(str(paths.local_dir('trash'))))
        self.assertNotIn('contrast', catalog.skills())
        settings.save({'routine': 'front'}, [])
        with self.assertRaisesRegex(ValueError, 'is the default routine; pick another'):
            manage.delete('routine', 'front')
        settings.save({}, ['routine'])
        self.assertIn('trash', manage.delete('routine', 'front')['how'])

    def test_a_routine_is_saved_from_the_form_and_the_builtin_default_stays(self):
        w = manage.where('routine', 'default')
        self.assertEqual(w['source'], 'builtin')
        with self.assertRaisesRegex(ValueError, 'no review skill named nope'):
            manage.save_routine('default', {'skills': ['nope'], 'hunter': True, 'min_level': 'low'}, sha=w['sha'])
        with self.assertRaisesRegex(ValueError, 'pick at least one skill'):
            manage.save_routine('default', {'skills': [], 'hunter': True, 'min_level': 'low'})
        manage.save_routine('default', {'title': 'Mine', 'skills': ['bugs', 'security'], 'hunter': False, 'min_level': 'medium', 'notes': 'Careful.'}, sha=w['sha'])
        r = routines.load('default')
        self.assertEqual((r['title'], r['skills'], r['hunter'], r['min_level'], r['notes'], routines.source('default')),
                         ('Mine', ['bugs', 'security'], False, 'medium', 'Careful.', 'local'))
        self.assertIn('skills = "all"', (ROOT / 'routines' / 'default.toml').read_text())
        self.assertEqual(manage.delete('routine', 'default')['how'], 'the built-in is used again')
        self.assertEqual(routines.load('default')['skills'], 'all')

    def test_a_store_routine_keeps_its_store_keys_and_shows_as_edited(self):
        src = Path(self.tmp) / 'store-src'
        shutil.copytree(ROOT.parent.parent / 'Store' / 'counsel-review', src)
        with mock.patch.object(store, 'source', lambda: store.Folder(src)), mock.patch.object(store, 'plugin_version', lambda: '0.2.0'):
            store.install('routine', 'ui-changes', yes=True)
            w = manage.where('routine', 'ui-changes')
            self.assertEqual((w['source'], w['delete_means']), ('store', 'removes it, as the Store does'))
            manage.save_routine('ui-changes', {'skills': ['accessibility', 'bugs'], 'hunter': True, 'min_level': 'medium'}, sha=w['sha'])
            text = Path(w['path']).read_text()
            self.assertIn('author = "QuantumCompiler"', text)
            item = next(i for i in store.listing()['items'] if i['name'] == 'ui-changes')
            self.assertEqual(item['state'], 'edited')
            with self.assertRaisesRegex(ValueError, 'ui-changes uses it'):
                manage.delete('skill', 'accessibility')
            self.assertEqual(manage.delete('routine', 'ui-changes')['removed'], ['routine/ui-changes'])
            self.assertNotIn('routine/ui-changes', store.lock()['items'])


    def test_renaming_a_skill_updates_the_routines_settings_and_old_lookups(self):
        from counsel_core import renames, rerun, runs
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        self.mine('routine', 'front', 'name = "Front end"\nskills = [\n  "contrast",\n  "bugs",\n]\nhunter = false\n')
        self.mine('routine', 'other', 'skills = ["security"]\n')
        settings.save({'skills_off': 'contrast'}, [])
        out = manage.rename('skill', 'contrast', 'color-contrast')
        self.assertEqual((out['name'], out['routines_updated'], out['settings_updated']), ('color-contrast', ['front'], ['skills_off']))
        self.assertNotIn('contrast', catalog.skills(apply_off=False))
        self.assertIn('name: color-contrast', Path(out['path']).read_text())
        front = routines.load('front')
        self.assertEqual((front['title'], front['skills'], front['hunter']), ('Front end', ['color-contrast', 'bugs'], False))
        self.assertEqual(settings.load()['skills_off'], ['color-contrast'])
        self.assertEqual(renames.follow('skill', 'contrast', catalog.skills(apply_off=False).__contains__), 'color-contrast')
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
        self.assertEqual(catalog.skills()['bugs']['source'], 'builtin')

    def test_a_builtin_skill_renamed_is_yours_under_the_new_name_and_deleting_it_brings_the_builtin_back(self):
        from counsel_core import renames
        self.mine('routine', 'front', 'skills = ["bugs", "security"]\n')
        settings.save({'skills_off': 'bugs'}, [])
        out = manage.rename('skill', 'bugs', 'logic')
        self.assertEqual((out['source'], out['stands_in_for'], out['hid_builtin'], out['routines_updated']), ('local', 'bugs', 'bugs', ['front']))
        self.assertNotIn('bugs', catalog.skills())
        self.assertIn('name: logic', Path(out['path']).read_text())
        self.assertIn('name: bugs', (ROOT / 'review-skills' / 'bugs.md').read_text())  # the plugin's file is untouched
        self.assertEqual((routines.load('front')['skills'], settings.load()['skills_off']), (['logic', 'security'], ['logic']))
        with self.assertRaisesRegex(ValueError, 'a built-in, renamed to logic'):
            manage.rename('skill', 'security', 'bugs')
        manage.rename('skill', 'logic', 'logic-checks')  # renamed again: the built-in stays hidden behind the new name
        self.assertEqual(renames.hidden('skill'), {'bugs': 'logic-checks'})
        gone = manage.delete('skill', 'logic-checks')
        self.assertIn('the built-in bugs is back', gone['how'])
        self.assertEqual((catalog.skills()['bugs']['source'], routines.load('front')['skills'], settings.load()['skills_off']),
                         ('builtin', ['bugs', 'security'], ['bugs']))
        self.assertEqual(renames.hidden('skill'), {})
        self.assertNotIn('logic-checks', catalog.skills())

    def test_the_default_routine_renamed_stays_the_default_and_renaming_it_back_restores_the_builtin(self):
        w = manage.where('routine', 'default')
        out = manage.save_routine('default', {'skills': ['bugs'], 'hunter': False, 'min_level': 'medium'}, sha=w['sha'], new_name='standard')
        self.assertEqual((out['name'], settings.load()['routine'], routines.names()[0]), ('standard', 'standard', 'standard'))
        self.assertNotIn('default', routines.names())
        self.assertEqual(routines.load('default')['name'], 'standard')  # an old review's Run again still finds it
        self.assertEqual(routines.load('standard')['title'], 'standard')
        back = manage.rename('routine', 'standard', 'default')
        self.assertEqual((back['restored_builtin'], back['overrides_builtin'], settings.load()['routine']), ('default', True, 'default'))
        self.assertEqual(routines.load('default')['skills'], ['bugs'])  # your edits, now as your version of the built-in
        manage.delete('routine', 'default')
        self.assertEqual(routines.load('default')['skills'], 'all')

    def test_a_failed_step_puts_everything_back(self):
        self.mine('skill', 'contrast', BUGS.replace('name: bugs', 'name: contrast'))
        front = self.mine('routine', 'front', 'skills = ["contrast"]\n')
        settings.save({'skills_off': 'contrast'}, [])
        with mock.patch.object(settings, 'save', side_effect=OSError('disk full')), self.assertRaises(OSError):
            manage.rename('skill', 'contrast', 'color-contrast')
        self.assertEqual((sorted(catalog.skills(apply_off=False))[-1:], front.read_text(), settings.load()['skills_off']),
                         (['security'], 'skills = ["contrast"]\n', ['contrast']))
        self.assertIn('contrast', catalog.skills(apply_off=False))
        self.assertNotIn('color-contrast', catalog.skills(apply_off=False))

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
        with mock.patch.object(store, 'source', lambda: store.Folder(src)), mock.patch.object(store, 'plugin_version', lambda: '0.2.0'):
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
