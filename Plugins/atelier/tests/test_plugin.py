import json, pathlib, re, shutil, subprocess, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFESTS = ROOT / '.claude-plugin'
sys.path.insert(0, str(ROOT.parent / 'orchestra' / 'scripts'))


def load(path):
    return json.loads(path.read_text())


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.plugin = load(MANIFESTS / 'plugin.json')
        self.market = load(MANIFESTS / 'marketplace.json')
        self.persona = load(ROOT / 'persona.json')

    def test_names_and_versions_agree(self):
        self.assertEqual(self.plugin['name'], 'atelier')
        self.assertEqual(self.market['plugins'][0]['name'], 'atelier')
        self.assertEqual(self.market['name'], 'atelier-local')
        self.assertEqual(self.market['plugins'][0]['version'], self.plugin['version'])
        self.assertRegex(self.plugin['version'], r'^\d+\.\d+\.\d+$')
        self.assertEqual(self.persona['id'], 'atelier')

    def test_depends_on_orchestra_and_allows_its_marketplace(self):
        self.assertEqual([d['name'] for d in self.plugin['dependencies']], ['orchestra'])
        self.assertIn('orchestra-local', self.market['allowCrossMarketplaceDependenciesOn'])

    def test_every_gate_has_a_job_pack_file_and_every_job_resolves(self):
        for g in self.persona['gates']:
            self.assertIn(g, self.persona['jobs'])
        for job, rel in self.persona['jobs'].items():
            self.assertTrue((ROOT / rel).is_file(), job)

    def test_skills_are_the_three_commands(self):
        self.assertEqual(sorted(p.name for p in (ROOT / 'skills').iterdir()), ['create', 'design', 'info'])
        for skill in (ROOT / 'skills').glob('*/SKILL.md'):
            self.assertNotIn('user-invocable: false', skill.read_text(), skill.parent.name)

    def test_the_verb_is_design_and_the_rest_of_the_persona_is_unchanged(self):
        self.assertEqual(self.persona['verb'], 'design')
        self.assertEqual(sorted(self.persona['routines']),
                         ['copy', 'flows', 'gallery-check', 'ink-drift', 'mockups', 'screen-design', 'ui-review',
                          'ui-spec', 'usability-review'])
        self.assertEqual(self.persona['gates'], ['ui-review'])
        self.assertEqual(self.persona['jobs'], {'design': 'packs/design.json', 'mockup': 'packs/mockup.json',
                                                'ui-review': 'packs/ui-review.json',
                                                'usability-review': 'packs/usability-review.json',
                                                'ink-drift': 'packs/ink-drift.json',
                                                'gallery-check': 'packs/gallery-check.json'})
        for name in ('ink-drift', 'gallery-check'):
            self.assertEqual(self.persona['activities'][name], {'word': 'Checking'})
        self.assertEqual(self.persona['owns'], ['docs/design/**'])
        for name in ('mockup', 'mockups', 'screen-design', 'flows'):
            self.assertEqual(self.persona['activities'][name], {'word': 'Designing'})
        self.assertEqual(self.persona['activities']['copy'], {'word': 'Writing'})
        self.assertEqual(self.persona['activities']['usability-review'], {'word': 'Reviewing'})

    def test_the_version(self):
        self.assertEqual(self.plugin['version'], '1.5.1')
        self.assertEqual(self.plugin['dependencies'][0]['version'], '>=0.93.0')

    def test_the_mockup_pack_is_a_stage_pack_capped_at_six_dollars(self):
        from orchestra_core import stages
        pack = stages.load('atelier:mockup')
        self.assertEqual((pack['max_usd'], pack['agents']['draft']), ('6', 'atelier:mockup'))
        for name in ('brief', 'changed', 'diff-file', 'diff-inline', 'draft', 'fix', 'from-check', 'from-review',
                     'inventory', 'log', 'review', 'round'):
            self.assertTrue((ROOT / 'prompts' / 'mockup' / f'{name}.md').is_file(), name)

    def test_design_then_build_runs_screen_design(self):
        from orchestra_core import routines
        path = ROOT / 'routines' / 'design-then-build.toml'
        flow = routines.parse_routine(path.read_text(), path)
        self.assertEqual((flow['step'][0]['run'], flow['budget_usd']), ('atelier:screen-design', 16))

    def test_the_vendored_ink_copy_is_current(self):
        node, sync = shutil.which('node'), ROOT.parent.parent / 'Ink' / 'scripts' / 'sync.mjs'
        if not node or not sync.is_file() or not (ROOT.parent.parent / 'Ink' / 'tokens' / 'dist').is_dir():
            self.skipTest('node or a built Ink is not here')
        done = subprocess.run([node, str(sync), '--check', 'Plugins/atelier'], cwd=ROOT.parent.parent,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_routines_and_skills_named_exist(self):
        for toml in (ROOT / 'routines').glob('*.toml'):
            text = toml.read_text()
            for name in re.findall(r'skills = \[(.*?)\]', text):
                for s in re.findall(r'"([^"]+)"', name):
                    self.assertTrue((ROOT / 'implementation-skills' / f'{s}.md').is_file(), s)

    def test_a_design_run_is_capped_at_two_dollars(self):
        self.assertEqual(load(ROOT / 'packs' / 'design.json')['max_usd'], 2)

    def test_the_design_steps_pass_a_cap_to_the_run(self):
        text = (ROOT / 'skills/design/references/ticket.md').read_text()
        self.assertIn('--max-usd <dollars>', text)

    def test_orchestra_loads_the_design_pack_and_the_gate_pack(self):
        from orchestra_core import packs
        self.assertEqual(packs.check_pack(load(ROOT / 'packs' / 'ui-review.json'),
                                          {'root': ROOT, 'name': 'atelier'}, 'atelier:ui-review')['steps'][0]['id'], 'check')

    def test_orchestra_accepts_the_gate_and_reads_the_routines(self):
        from orchestra_core import playbook, routines, personas
        playbook.check_persona_gates([{'persona': 'atelier', 'routine': 'ui-review'}])
        for name in ('ui-spec', 'mockups', 'screen-design', 'design-then-build', 'flows', 'copy'):
            r = routines.parse_routine((ROOT / 'routines' / f'{name}.toml').read_text(), ROOT / 'routines' / f'{name}.toml')
            self.assertEqual(r['name'], name)
        self.assertEqual(sorted(personas.skill_files('atelier')),
                         ['copy-format', 'design-format', 'flow-format', 'mockup-format'])


if __name__ == '__main__':
    unittest.main()
