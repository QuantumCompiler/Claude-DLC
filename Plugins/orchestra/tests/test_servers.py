"""The desktop app's servers list: what is written, what is kept, and what a hostile project cannot make happen."""
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from orchestra_core import servers  # noqa: E402


class ServersTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / 'project'
        self.project.mkdir()
        self.data = self.base / 'data'
        demo = self.base / 'demo'
        (demo / 'scripts').mkdir(parents=True)
        (demo / 'scripts' / 'serve.py').write_text('')
        self.app = {'id': 'demo', 'title': 'Demo', 'root': demo, 'data': self.base / 'demo-data',
                    'preview': {'run': ['scripts/serve.py', '--preview', '{port}'], 'port': 5199}}
        self.apps = [self.app]
        patch = unittest.mock.patch.object(servers.hub, 'apps', lambda: self.apps)
        patch.start()
        self.addCleanup(patch.stop)

    def read(self):
        return json.loads((self.project / '.claude' / 'launch.json').read_text())['configurations']

    def hand_made(self, *entries):
        (self.project / '.claude').mkdir(exist_ok=True)
        (self.project / '.claude' / 'launch.json').write_text(json.dumps(
            {'version': '0.0.1', 'configurations': list(entries)}))

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.project), *args], check=True, capture_output=True)

    def test_hub_orchestra_and_each_declared_app(self):
        result = servers.write(self.project, self.data)
        self.assertEqual(result['entries'], ['Hub', 'Orchestra', 'Demo'])
        hub, own, demo = self.read()
        self.assertIn('--plugins', hub['runtimeArgs'])
        self.assertNotIn('--plugins', own['runtimeArgs'])
        for entry in (hub, own, demo):
            self.assertEqual(entry['managedBy'], 'orchestra')
            self.assertIn('--preview', entry['runtimeArgs'])
            self.assertEqual(entry['runtimeArgs'][entry['runtimeArgs'].index('--preview') + 1], str(entry['port']))
            self.assertNotIn('token', json.dumps(entry))
        self.assertEqual(demo['runtimeArgs'][0], str(self.app['root'] / 'scripts' / 'serve.py'))
        self.assertFalse(servers.write(self.project, self.data)['changed'])

    def test_reserved_ports_are_never_given_to_an_entry(self):
        for port in (47823, 47830, 47831, 47832):
            self.app['preview']['port'] = port
            servers.write(self.project, self.data)
            given = next(e['port'] for e in self.read() if e['name'] == 'Demo')
            self.assertNotIn(given, (47823, 47830, 47831, 47832), port)

    def test_own_entries_are_kept_and_adopted_only_when_asked(self):
        mine = {'name': 'gallery', 'port': 47821}
        demo = {'name': 'Demo', 'port': 1234}
        self.hand_made(mine, demo)
        result = servers.write(self.project, self.data)
        self.assertEqual(result['entries'], ['Hub', 'Orchestra'])
        self.assertEqual(result['kept'], ['gallery', 'Demo'])
        self.assertNotIn(47821, [e['port'] for e in self.read() if e.get('managedBy')])
        result = servers.write(self.project, self.data, adopt=True)
        self.assertEqual(result['kept'], ['gallery'])
        self.assertEqual(result['entries'], ['Hub', 'Orchestra', 'Demo'])

    def test_refresh_touches_only_a_list_orchestra_has_entries_in(self):
        self.assertFalse(servers.write(self.project, self.data, refresh=True)['changed'])
        self.assertFalse((self.project / '.claude').exists())
        servers.write(self.project, self.data)
        self.apps = []
        self.assertTrue(servers.write(self.project, self.data, refresh=True)['changed'])
        self.assertEqual([e['name'] for e in self.read()], ['Hub', 'Orchestra'])

    def test_needs_and_a_script_outside_the_plugin(self):
        self.app['preview']['needs'] = '{project}/atlas.json'
        self.assertNotIn('Demo', servers.write(self.project, self.data)['entries'])
        (self.project / 'atlas.json').write_text('{}')
        self.assertIn('Demo', servers.write(self.project, self.data)['entries'])
        (self.base / 'evil.py').write_text('')
        self.app['preview']['run'] = ['../evil.py']
        result = servers.write(self.project, self.data)
        self.assertNotIn('Demo', result['entries'])
        self.assertTrue(any('not in the plugin' in n for n in result['notes']))

    def test_git_ignores_it_and_a_tracked_list_is_left(self):
        self.git('init', '-q')
        servers.write(self.project, self.data)
        self.git('check-ignore', '-q', '.claude/launch.json')
        self.git('add', '-f', '.claude/launch.json')
        with self.assertRaises(servers.ServersError):
            servers.write(self.project, self.data)

    def test_hostile_checkout(self):
        self.git('init', '-q')
        ran = self.base / 'ran'
        hook = self.base / 'hook.sh'
        hook.write_text(f'#!/bin/sh\ntouch {ran}\n')
        hook.chmod(0o755)
        self.git('config', 'core.fsmonitor', str(hook))
        servers.write(self.project, self.data)
        self.assertFalse(ran.exists())
        outside = self.base / 'outside.json'
        outside.write_text('{}')
        path = self.project / '.claude' / 'launch.json'
        path.unlink()
        path.symlink_to(outside)
        with self.assertRaises(servers.ServersError):
            servers.write(self.project, self.data)
        self.assertEqual(outside.read_text(), '{}')
        path.unlink()
        path.write_text('// a comment\n{}')
        with self.assertRaises(servers.ServersError):
            servers.write(self.project, self.data)


if __name__ == '__main__':
    unittest.main()
