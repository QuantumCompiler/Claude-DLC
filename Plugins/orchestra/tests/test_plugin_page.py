"""The page the hub draws for a plugin with no app of its own."""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from orchestra_core import hub, packs, personas, plugin_page, servers  # noqa: E402

SERVER = ROOT / 'scripts' / 'page_server.py'
DRAWN = {'title': 'Sketch', 'icon': 'sparkle'}


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value))


def make_plugin(base: Path, name: str, app: dict) -> Path:
    root = base / 'cache' / name
    write(root / 'persona.json', {'schema': 1, 'id': name, 'title': name.title(), 'verb': 'review', 'app': app,
                                  'routines': {'draw': 'Draws with claude-sonnet-5-6, in claude-code'}})
    write(root / '.claude-plugin' / 'plugin.json', {'name': name, 'version': '2.3.4'})
    return root


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.config, self.hub, self.data = self.base / 'config', self.base / 'hub', self.base / 'data'
        self.data.mkdir()
        self.hub.mkdir()
        self.root = make_plugin(self.base, 'sketch', DRAWN)
        self.install({'sketch': self.root})
        env = unittest.mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.config),
                                                    'CLAUDE_HUB_DIR': str(self.hub)})
        env.start()
        self.addCleanup(env.stop)
        # no plugin beside Orchestra: the checkout this test runs in has its own
        for module in (packs, personas):
            patch = unittest.mock.patch.object(module, 'PLUGIN_ROOT', self.base / 'beside' / 'orchestra')
            patch.start()
            self.addCleanup(patch.stop)

    def install(self, plugins: dict) -> None:
        write(self.config / 'plugins' / 'installed_plugins.json',
              {'plugins': {f'{name}@market': [{'installPath': str(root)}] for name, root in plugins.items()}})

    def page(self, project=None) -> dict:
        return plugin_page.describe(self.data, 'sketch', project)


class ListingTest(Base):
    def listed(self) -> dict:
        return {p['id']: p for p in hub.listing(ROOT / 'app')}

    def test_a_title_and_an_icon_are_a_drawn_page(self):
        self.assertEqual(self.listed()['sketch'], {'id': 'sketch', 'title': 'Sketch', 'icon': 'sparkle', 'nav': [],
                                                   'embed': False, 'note': None, 'ink': None, 'page': True})

    def test_listed_when_installed_and_off_not_when_only_beside(self):
        write(self.config / 'settings.json', {'enabledPlugins': {'sketch@market': False}})
        self.assertIn('sketch', self.listed())
        self.install({})
        beside = self.base / 'beside' / 'sketch'
        write(beside / 'persona.json', {'app': DRAWN})
        self.assertNotIn('sketch', self.listed())
        self.assertIsNone(self.page())

    def test_other_apps_list_as_before(self):
        built = make_plugin(self.base, 'built', {'title': 'Built', 'icon': 'doc', 'dist': 'dist'})
        write(built / 'dist' / 'index.html', '<!doctype html>')
        linked = make_plugin(self.base, 'linked', {'title': 'Linked', 'icon': 'chart', 'note': 'elsewhere'})
        self.install({'sketch': self.root, 'built': built, 'linked': linked})
        listed = self.listed()
        self.assertEqual((listed['built']['page'], listed['built']['embed']), (False, True))
        self.assertEqual((listed['linked']['page'], listed['linked']['note']), (False, 'elsewhere'))
        write(self.config / 'settings.json', {'enabledPlugins': {'built@market': False, 'linked@market': False}})
        self.assertEqual(sorted(self.listed()), ['sketch'])

    def test_no_app_to_serve_or_preview(self):
        with self.assertRaises(hub.HubError):
            hub.find('sketch')
        entries, notes = servers.wanted(self.base, self.data, set(), set())
        self.assertEqual([e['name'] for e in entries], ['Hub', 'Orchestra'])
        self.assertEqual(notes, [])


class PageTest(Base):
    def project(self) -> Path:
        folder = self.base / 'repo'
        folder.mkdir()
        write(self.hub / 'projects' / 'repo-1' / 'orchestra.json',
              {'plugin': 'orchestra', 'project': {'name': 'repo', 'paths': [str(folder)]}, 'last_used': '2026-12-01'})
        return folder

    def test_on_or_off_for_the_user_and_the_project(self):
        folder = self.project()
        page = self.page()
        self.assertEqual((page['title'], page['version'], page['plugin_on']), ('Sketch', '2.3.4', True))
        self.assertEqual(page['enable'], 'claude plugin enable sketch@market')
        write(self.config / 'settings.json', {'enabledPlugins': {'sketch@market': False}})
        self.assertFalse(self.page()['plugin_on'])
        write(folder / '.claude' / 'settings.json', {'enabledPlugins': {'sketch@market': True}})
        self.assertTrue(self.page('repo-1')['plugin_on'])
        self.assertFalse(self.page('unknown')['plugin_on'])
        write(folder / '.claude' / 'settings.local.json', {'enabledPlugins': {'sketch@market': False}})
        self.assertFalse(self.page('repo-1')['plugin_on'])

    def test_routines_on_follows_personas_enabled(self):
        self.assertFalse(self.page()['routines_on'])
        write(self.data / 'settings.json', {'personas.enabled': ['sketch']})
        self.assertTrue(self.page()['routines_on'])

    def test_commands_start_and_routines(self):
        write(self.root / 'skills' / 'info' / 'SKILL.md', '---\nname: info\ndescription: for the model\n---\n')
        write(self.root / 'skills' / 'review' / 'SKILL.md', '---\nargument-hint: "[claude-opus-5-6]"\n---\n')
        write(self.root / 'skills' / 'hidden' / 'SKILL.md', '---\nuser-invocable: false\n---\n')
        write(self.root / 'commands' / 'go.md', 'no front matter')
        write(self.root / 'routines' / 'draw.toml', 'description = "not used"')
        write(self.root / 'routines' / 'ink.toml', 'description = "Inks with claude-haiku-4-5-20251001"')
        write(self.root / 'routines' / 'torn.toml', 'description = ')
        page = self.page()
        self.assertEqual(page['commands'], [{'name': '/sketch:go', 'hint': ''}, {'name': '/sketch:info', 'hint': ''},
                                            {'name': '/sketch:review', 'hint': '[Opus 5.6]'}])
        self.assertEqual(page['start'], '/sketch:review')
        self.assertEqual(page['routines'], [
            {'name': 'sketch:draw', 'description': 'Draws with Sonnet 5.6, in claude-code'},
            {'name': 'sketch:ink', 'description': 'Inks with Haiku 4.5'},
            {'name': 'sketch:torn', 'description': ''}])
        (self.root / 'skills' / 'review' / 'SKILL.md').unlink()
        self.assertEqual(self.page()['start'], '/sketch:go')

    def test_a_plugin_with_nothing_else_has_empty_parts(self):
        (self.root / '.claude-plugin' / 'plugin.json').write_text('{broken')
        page = self.page()
        self.assertEqual((page['version'], page['commands'], page['start'], page['runs']), ('', [], '', []))

    def test_runs_of_this_plugin_and_project(self):
        for session, routine, key in (('a', 'sketch:draw', 'repo-1'), ('b', 'sketch:draw', 'else-2'),
                                      ('c', 'other:draw', 'repo-1')):
            write(self.data / 'playbook' / f'{session}.json',
                  {'run_id': session, 'rules': {'title': session}, 'routine': {'name': routine},
                   'started': f'2026-12-0{ord(session) - 96}T00:00:00Z', 'project_key': key})
        self.project()
        self.assertEqual([r['session'] for r in self.page()['runs']], ['b', 'a'])
        self.assertEqual([r['session'] for r in self.page('repo-1')['runs']], ['a'])


class EndpointTest(unittest.TestCase):
    def serve(self, *extra):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        config = base / 'config'
        root = make_plugin(base, 'sketch', DRAWN)
        write(config / 'plugins' / 'installed_plugins.json',
              {'plugins': {'sketch@market': [{'installPath': str(root)}]}})
        (base / 'data').mkdir()
        env = {**os.environ, 'CLAUDE_CONFIG_DIR': str(config), 'CLAUDE_HUB_DIR': str(base / 'hub')}
        with socket.socket() as s:  # a free port, never the app's own (a preview ignores it)
            s.bind(('127.0.0.1', 0))
            port = str(s.getsockname()[1])
        proc = subprocess.Popen([sys.executable, str(SERVER), '--data', str(base / 'data'), '--idle', '5', '--port', port,
                                 *extra], stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        info = json.loads(proc.stdout.readline())

        def get(path):
            c = http.client.HTTPConnection('127.0.0.1', info['port'], timeout=20)
            c.request('GET', path, headers={'Host': f"127.0.0.1:{info['port']}", 'X-Token': info['token']})
            r = c.getresponse()
            out = r.status, json.loads(r.read())
            c.close()
            return out
        return get

    def test_answers_for_a_drawn_page_only(self):
        get = self.serve()
        status, page = get('/api/plugin?id=sketch')
        self.assertEqual((status, page['id']), (200, 'sketch'))
        self.assertEqual(get('/api/plugin?id=none')[0], 404)
        self.assertEqual(get('/api/plugin?id=orchestra')[0], 404)

    def test_a_closed_hub_answers_nothing(self):
        self.assertEqual(self.serve('--preview', '0')('/api/plugin?id=sketch')[0], 404)


if __name__ == '__main__':
    unittest.main()
