"""Ticket 74: idea-to-publish step 1 follows Compass; Charter's spec copy is deprecated but works; descriptions say Program."""
import json, os, pathlib, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGINS = ROOT.parent
sys.path.insert(0, str(PLUGINS / 'orchestra' / 'scripts'))
from orchestra_core import flows, personas, routines  # noqa: E402


class Step1(unittest.TestCase):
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

    def step1(self, enabled, compass=True):
        if compass: shutil.copytree(PLUGINS / 'compass', self.beside / 'compass', ignore=shutil.ignore_patterns('node_modules', 'tests', '.git'), dirs_exist_ok=True)
        (self.data / 'settings.json').write_text(json.dumps({'personas.enabled': enabled}))
        table = flows.graph('charter:idea-to-publish', self.project, self.data, {'flows.max_depth': 5})
        return table['charter:idea-to-publish']['step'][0]['run']

    def test_compass_enabled_runs_compass(self):
        self.assertEqual(self.step1(['charter', 'compass']), 'compass:idea-to-spec')

    def test_compass_installed_but_off_runs_charters_own(self):
        self.assertEqual(self.step1(['charter']), 'charter:idea-to-spec')

    def test_compass_not_installed_runs_charters_own(self):
        self.assertEqual(self.step1(['charter', 'compass'], compass=False), 'charter:idea-to-spec')

    def test_later_steps_read_the_spec_from_step_outputs(self):
        flow = (ROOT / 'routines/idea-to-publish.toml').read_text()
        self.assertIn('{spec.outputs}', flow)
        self.assertIn('ask = "Write tickets', flow); self.assertIn('ask = "Implement these tickets', flow)
        self.assertIn('{files}', flow.split('[[step]]')[1])  # a project's own docs paths can be named


class Words(unittest.TestCase):
    def read(self, rel): return (ROOT / rel).read_text()

    def test_copies_are_marked_deprecated_and_still_there(self):
        self.assertIn('DEPRECATED', self.read('routines/idea-to-spec.toml'))
        self.assertIn('deprecated', self.read('implementation-skills/spec-format.md'))
        self.assertIn('Deprecated', self.read('skills/run/references/spec.md'))

    def test_run_spec_row_points_to_compass_with_a_way_without_it(self):
        row = [l for l in self.read('skills/run/SKILL.md').splitlines() if l.startswith('| Write a spec')][0]
        self.assertIn('/compass:run', row); self.assertIn('references/spec.md', row)
        self.assertIn('Otherwise', self.read('skills/run/references/spec.md'))

    def test_program_manager_in_readme_info_and_description(self):
        for rel in ('README.md', 'skills/info/SKILL.md', '.claude-plugin/plugin.json', '.claude-plugin/marketplace.json'):
            self.assertIn('Program Manager', self.read(rel), rel)

    def test_ticket_81_records_the_window(self):
        self.assertIn('Charter 0.5.0', (ROOT.parents[1] / 'docs/queue/tickets/81.md').read_text())


if __name__ == '__main__':
    unittest.main()
