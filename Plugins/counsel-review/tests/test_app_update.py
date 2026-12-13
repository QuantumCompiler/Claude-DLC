import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from counsel_core import app_update  # noqa: E402


class AppUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.tmp)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.claude = mock.patch.object(app_update, '_claude', return_value='claude')
        self.claude.start()
        self.addCleanup(self.claude.stop)

    def install(self, path, version='0.8.33'):
        f = self.tmp / 'plugins' / 'installed_plugins.json'
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({'version': 2, 'plugins': {'counsel-review@counsel-review-local': [
            {'scope': 'user', 'installPath': str(path), 'version': version}]}}))

    def test_updates_through_claude_and_reads_its_answer(self):
        self.install('/x/0.8.33')
        calls = []

        def run(cmd):
            calls.append(cmd[1:])
            return 0, ('✔ Successfully updated marketplace' if 'marketplace' in cmd else
                       '✔ Plugin "counsel-review" updated from 0.8.33 to 0.8.34 for scope user. Restart to apply changes.')
        self.assertEqual(app_update.update(run), {'updated': True, 'from': '0.8.33', 'to': '0.8.34'})
        self.assertEqual(calls, [['plugin', 'marketplace', 'update', 'counsel-review-local'],
                                 ['plugin', 'update', 'counsel-review@counsel-review-local']])

    def test_up_to_date_and_read_from_a_folder(self):
        self.install('/x/0.8.33')
        out = ('counsel-review is read from its folder, /src/counsel-review: nothing to update. Edits there take effect '
               'at the next session start or /reload-plugins.\n✔ counsel-review is already at the latest version (0.8.33).')
        self.assertEqual(app_update.update(lambda cmd: (0, out)),
                         {'updated': False, 'from': '0.8.33', 'to': '0.8.33', 'folder': '/src/counsel-review'})

    def test_a_failure_is_said_in_the_commands_words(self):
        self.install('/x/0.8.33')
        with self.assertRaisesRegex(ValueError, 'marketplace could not be refreshed: network down'):
            app_update.update(lambda cmd: (1, 'Updating…\nnetwork down'))
        with self.assertRaisesRegex(ValueError, 'isn’t installed'):
            (self.tmp / 'plugins' / 'installed_plugins.json').unlink()
            app_update.update(lambda cmd: (0, ''))

    def test_the_server_moves_to_the_newest_installed_copy_only_from_an_installed_one(self):
        cache = self.tmp / 'cache' / 'counsel-review'
        old, new = cache / '0.8.33', cache / '0.8.34'
        for d in (old, new):
            (d / 'scripts').mkdir(parents=True)
            (d / 'scripts' / 'page_server.py').write_text('')
        self.install(new, '0.8.34')
        with mock.patch.object(app_update, 'ROOT', old.resolve()):
            self.assertEqual(app_update.server_script(), new / 'scripts' / 'page_server.py')
        # A working copy (not in the plugin cache) keeps running from itself: its files are the newest.
        with mock.patch.object(app_update, 'ROOT', (self.tmp / 'src').resolve()):
            self.assertEqual(app_update.server_script(), (self.tmp / 'src').resolve() / 'scripts' / 'page_server.py')


if __name__ == '__main__':
    unittest.main()
