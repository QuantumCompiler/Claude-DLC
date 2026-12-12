import contextlib
import io
import json

from support import DataDirCase

import counsel
from counsel_core import catalog, paths, settings


class SettingsPaneTest(DataDirCase):
    def file(self):
        return (paths.data_dir() / 'settings.toml').read_text()

    def rows(self):
        return {r['key']: r for r in settings.describe()['settings']}

    def test_describe(self):
        rows = self.rows()
        self.assertEqual([r['key'] for r in settings.describe()['settings']],
                         ['mode', 'routine', 'output', 'hunter_model', 'reviewer_model', 'gitlab_hosts'])
        self.assertEqual(rows['mode']['options'], ['self', 'peer'])
        self.assertIn('default', rows['routine']['options'])
        self.assertEqual(rows['reviewer_model']['value'], 'inherit')
        self.assertFalse(rows['mode']['set'])
        skills = {s['name']: s for s in settings.describe()['skills']}
        self.assertTrue(skills['security']['on'])
        self.assertTrue(skills['security']['applies'])

    def test_save_typed_values_and_keep_comments(self):
        (paths.data_dir() / 'settings.toml').write_text('# mine\nmode = "peer"\n')
        settings.save({'output': 'md', 'gitlab_hosts': 'git.a.example, git.b.example', 'hunter_model': 'haiku'}, [])
        s = settings.load()
        self.assertEqual((s['mode'], s['output'], s['hunter_model']), ('peer', 'md', 'haiku'))
        self.assertEqual(s['gitlab_hosts'], ['git.a.example', 'git.b.example'])
        self.assertTrue(self.file().startswith('# mine\n'))
        self.assertTrue(self.rows()['output']['set'])

    def test_reset_drops_the_line_including_a_hyphenated_one(self):
        (paths.data_dir() / 'settings.toml').write_text('mode = "peer"\nhunter-model = "opus"\n')
        settings.save({}, ['mode', 'hunter_model'])
        self.assertEqual(self.file().strip(), '')
        self.assertEqual(settings.load()['hunter_model'], 'sonnet')

    def test_save_refuses_bad_values_and_saves_nothing(self):
        (paths.data_dir() / 'settings.toml').write_text('mode = "peer"\n')
        for bad in [{'mode': 'both'}, {'output': 'pdf'}, {'routine': 'nope'}, {'hunter_model': 'gpt'},
                    {'gitlab_hosts': 'https://git.example/x'}, {'skills_off': 'security, nosuch'}, {'colour': 'x'}]:
            with self.assertRaises(ValueError, msg=bad):
                settings.save({'output': 'md', **bad}, [])
        self.assertEqual(self.file(), 'mode = "peer"\n')

    def test_skills_off(self):
        settings.save({'skills_off': 'security, performance'}, [])
        skills = {s['name']: s for s in settings.describe()['skills']}
        self.assertFalse(skills['security']['on'])
        self.assertTrue(skills['bugs']['on'])
        self.assertNotIn('security', [s['name'] for s in catalog.pool({'name': 'default', 'skills': 'all'})])
        settings.save({'skills_off': ''}, [])
        self.assertTrue(catalog.skills()['security']['enabled'])

    def test_cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            counsel.main(['settings', '--all', '--set', 'output=md', '--set', 'skills_off=bugs'])
        d = json.loads(out.getvalue())
        self.assertEqual({r['key']: r['value'] for r in d['settings']}['output'], 'md')
        self.assertFalse({s['name']: s for s in d['skills']}['bugs']['on'])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            counsel.main(['settings'])
        self.assertEqual(json.loads(out.getvalue()), {'mode': 'self', 'routine': 'default', 'output': 'md'})
