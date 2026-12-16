import os
import time
import unittest

from support import DataDirCase

from counsel_core import catalog, paths, routines, settings


class SettingsTest(DataDirCase):
    def test_defaults(self):
        s = settings.load()
        self.assertEqual(s['mode'], 'self')
        self.assertEqual(s['routine'], 'default')
        self.assertNotIn('output', s)  # gone: every review opens in the app
        self.assertEqual(s['gitlab_hosts'], [])

    def test_local_settings_override(self):
        (paths.data_dir() / 'settings.toml').write_text('output = "md"\nmode = "peer"\ngitlab_hosts = ["git.work.example"]\n')
        s = settings.load()
        self.assertNotIn('output', s)  # an old settings file still loads
        self.assertEqual(s['gitlab_hosts'], ['git.work.example'])
        self.assertEqual(s['mode'], 'peer')

    def test_bad_setting_value_errors(self):
        (paths.data_dir() / 'settings.toml').write_text('mode = "fax"\n')
        with self.assertRaisesRegex(ValueError, 'mode'):
            settings.load()


    def test_save_defaults_keeps_other_lines(self):
        f = paths.data_dir() / 'settings.toml'
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('# mine\nmode = "peer"\ngitlab_hosts = ["git.example.com"]\n')
        settings.save_defaults(mode='self', routine='default')
        s = settings.load()
        self.assertEqual((s['mode'], s['routine'], s['gitlab_hosts']),
                         ('self', 'default', ['git.example.com']))
        self.assertIn('# mine', f.read_text())

    def test_save_defaults_validates(self):
        with self.assertRaisesRegex(ValueError, 'mode'):
            settings.save_defaults(mode='fax')
        with self.assertRaisesRegex(ValueError, 'nope'):
            settings.save_defaults(routine='nope')
        self.assertFalse((paths.data_dir() / 'settings.toml').exists())


class RoutineTest(DataDirCase):
    def test_default_routine(self):
        r = routines.load('default')
        self.assertEqual(r['skills'][:2], ['bugs', 'security'])
        self.assertIs(r['hunter'], True)
        self.assertEqual(r['min_level'], 'low')

    def test_local_routine_and_names(self):
        d = paths.data_dir() / 'routines'
        d.mkdir(parents=True)
        (d / 'pre-release.toml').write_text(
            'name = "pre-release"\nskills = ["security", "bugs"]\nhunter = false\nmin-level = "medium"\nnotes = "Release."\n')
        time.sleep(0.01)
        (d / 'quick.toml').write_text('name = "quick"\nskills = ["bugs"]\n')
        self.assertEqual(routines.names(), ['default', 'quick', 'pre-release'])
        r = routines.load('pre-release')
        self.assertEqual(r['skills'], ['security', 'bugs'])
        self.assertIs(r['hunter'], False)
        self.assertEqual(r['min_level'], 'medium')
        self.assertEqual(r['notes'], 'Release.')
        self.assertIs(routines.load('quick')['hunter'], True)

    def test_unknown_routine_errors(self):
        with self.assertRaisesRegex(ValueError, 'nope'):
            routines.load('nope')

    def test_routine_with_unknown_skill_errors(self):
        d = paths.data_dir() / 'routines'
        d.mkdir(parents=True)
        (d / 'odd.toml').write_text('name = "odd"\nskills = ["telepathy"]\n')
        with self.assertRaisesRegex(ValueError, 'telepathy'):
            catalog.pool(routines.load('odd'))


class CatalogTest(DataDirCase):
    def test_builtins_listed(self):
        names = set(catalog.skills())
        self.assertIn('bugs', names)
        self.assertIn('security', names)

    def test_local_skill_overrides_builtin(self):
        d = paths.data_dir() / 'skills'
        d.mkdir(parents=True)
        (d / 'bugs.md').write_text('---\nname: bugs\napplies: my own bugs\n---\nbody\n')
        s = catalog.skills()['bugs']
        self.assertTrue(s['local'])
        self.assertEqual(s['applies'], 'my own bugs')
        self.assertEqual(os.path.dirname(s['path']), str(d))

    def test_all_means_every_installed_skill_and_an_old_enabled_line_is_ignored(self):
        d = paths.data_dir() / 'skills'
        d.mkdir(parents=True)
        (d / 'readability.md').write_text('---\nname: readability\napplies: naming\nenabled: false\n---\n')
        self.assertNotIn('readability', {s['name'] for s in catalog.pool(routines.load('default'))})  # default names its own
        pool = {s['name'] for s in catalog.pool({'name': 'every', 'skills': 'all'})}
        self.assertIn('readability', pool)
        self.assertIn('bugs', pool)


if __name__ == '__main__':
    unittest.main()
