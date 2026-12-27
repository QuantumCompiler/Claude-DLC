"""Ticket 81: Charter's own spec writer is removed. With Compass on, the flow and the old name reach Compass; with it
off, both say to turn it on. Descriptions say Program Manager (ticket 74)."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGINS = ROOT.parent
sys.path.insert(0, str(PLUGINS / 'orchestra' / 'scripts'))
from orchestra_core import flows, personas, routines  # noqa: E402

TURN_ON = 'Writing a spec needs Compass: turn it on by adding `compass` to the setting `personas.enabled`.'


class Removal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        base = pathlib.Path(tmp.name); self.beside = base / 'plugins'; self.beside.mkdir()
        self.data, self.project = base / 'data', base / 'project'
        self.data.mkdir(); (self.project / '.claude/orchestra/routines').mkdir(parents=True)
        (self.project / '.claude/orchestra/routines/ticket.toml').write_text('check = ["true"]\n')
        shutil.copytree(PLUGINS / 'orchestra', self.beside / 'orchestra', ignore=shutil.ignore_patterns('node_modules', 'tests', '.git'))
        shutil.copytree(ROOT, self.beside / 'charter', ignore=shutil.ignore_patterns('node_modules', 'tests', '.git', 'vendor'))
        self.cfg = base / 'config'
        for p in (mock.patch.object(personas, 'PLUGIN_ROOT', self.beside / 'orchestra'),
                  mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.cfg)})):
            p.start(); self.addCleanup(p.stop)

    def setting(self, enabled, compass=True):
        if compass: shutil.copytree(PLUGINS / 'compass', self.beside / 'compass', ignore=shutil.ignore_patterns('node_modules', 'tests', '.git'), dirs_exist_ok=True)
        (self.data / 'settings.json').write_text(json.dumps({'personas.enabled': enabled}))

    def flow(self):
        return flows.graph('charter:idea-to-publish', self.project, self.data, {'flows.max_depth': 5})

    def old_name(self):
        return routines.load('charter:idea-to-spec', self.project, self.data)

    def test_with_compass_on_the_flow_starts_with_compass(self):
        self.setting(['charter', 'compass'])
        self.assertEqual(self.flow()['charter:idea-to-publish']['step'][0]['run'], 'compass:idea-to-spec')

    def test_with_compass_on_the_old_name_resolves_with_a_notice(self):
        self.setting(['charter', 'compass'])
        r = self.old_name()
        self.assertEqual(r['name'], 'compass:idea-to-spec')
        self.assertEqual(r['alias'], {'from': 'charter:idea-to-spec', 'to': 'compass:idea-to-spec'})
        self.assertIn('compass:idea-to-spec', r['notice'])

    def refused(self):
        for call, error in ((self.flow, flows.FlowError), (self.old_name, routines.RoutineError)):
            with self.assertRaises(error) as ctx:
                call()
            self.assertIn('compass', str(ctx.exception))

    def test_compass_installed_but_off_is_refused_by_name(self):
        self.setting(['charter'])
        self.refused()

    def test_compass_not_installed_is_refused_by_name(self):
        self.setting(['charter', 'compass'], compass=False)
        self.refused()

    def test_later_steps_read_the_spec_from_step_outputs(self):
        flow = (ROOT / 'routines/idea-to-publish.toml').read_text()
        self.assertIn('{spec.outputs}', flow)
        self.assertIn('ask = "Write tickets', flow); self.assertIn('ask = "Implement these tickets', flow)
        self.assertIn('{files}', flow.split('[[step]]')[1])  # a project's own docs paths can be named


class Words(unittest.TestCase):
    def read(self, rel): return (ROOT / rel).read_text()

    def test_the_removed_files_are_gone(self):
        for rel in ('routines/idea-to-spec.toml', 'implementation-skills/spec-format.md', 'skills/run/references/spec.md'):
            self.assertFalse((ROOT / rel).exists(), rel)

    def test_draft_check_specs_is_refused(self):
        r = subprocess.run([sys.executable, str(ROOT / 'scripts/atlas.py'), 'draft-check', 'specs'], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('invalid choice', r.stderr)

    def test_the_skills_say_to_turn_compass_on(self):
        for rel in ('skills/run/SKILL.md', 'skills/run/references/idea-to-publish.md'):
            self.assertIn(TURN_ON, self.read(rel), rel)
        row = [l for l in self.read('skills/run/SKILL.md').splitlines() if l.startswith('| Write a spec')][0]
        self.assertIn('/compass:run', row)

    def test_program_manager_in_readme_info_and_description(self):
        for rel in ('README.md', 'skills/info/SKILL.md', '.claude-plugin/plugin.json', '.claude-plugin/marketplace.json'):
            self.assertIn('Program Manager', self.read(rel), rel)

    def test_ticket_81_records_the_window(self):
        self.assertIn('Charter 0.5.0', (ROOT.parents[1] / 'docs/queue/tickets/81.md').read_text())


if __name__ == '__main__':
    unittest.main()
