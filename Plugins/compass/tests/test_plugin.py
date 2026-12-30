import json, pathlib, re, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFESTS = ROOT / '.claude-plugin'
ORCHESTRA = ROOT.parent / 'orchestra'
sys.path.insert(0, str(ORCHESTRA / 'scripts'))


JOBS = {'write': 'packs/write.json', 'challenge': 'packs/challenge.json', 'digest': 'packs/digest.json'}
NO_FILE = {'spec-review', 'research', 'feedback-digest'}   # run by a job pack, or by the live session


def load(path):
    return json.loads(path.read_text())


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.plugin = load(MANIFESTS / 'plugin.json')
        self.market = load(MANIFESTS / 'marketplace.json')
        self.persona = load(ROOT / 'persona.json')

    def test_names_and_versions_agree(self):
        self.assertEqual(self.plugin['name'], 'compass')
        self.assertEqual(self.market['plugins'][0]['name'], 'compass')
        self.assertEqual(self.market['name'], 'compass-local')
        self.assertEqual(self.plugin['version'], '1.12.5')
        self.assertEqual(self.market['plugins'][0]['version'], self.plugin['version'])
        self.assertEqual(self.persona['id'], 'compass')

    def test_depends_on_orchestra_and_allows_its_marketplace(self):
        self.assertEqual(self.plugin['dependencies'],
                         [{'name': 'orchestra', 'marketplace': 'orchestra-local', 'version': '>=0.92.0'}])
        self.assertEqual(self.market['allowCrossMarketplaceDependenciesOn'], ['orchestra-local'])

    def test_persona_declares_its_routine_job_and_files(self):
        self.assertEqual(self.persona['schema'], 1)
        self.assertEqual(sorted(self.persona['routines']), ['feedback-digest', 'idea-to-results', 'idea-to-spec', 'release-notes', 'research',
                                                            'results', 'spec-fix', 'spec-review', 'strategy'])
        self.assertEqual(self.persona['jobs'], JOBS)
        self.assertEqual(self.persona['owns'], ['SPEC.md', 'ROADMAP.md', 'docs/specs/**', 'docs/product/**'])
        for rel in self.persona['jobs'].values():
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_no_alias_in_the_persona(self):
        self.assertNotIn('aliases', self.persona)

    def test_skills_are_the_three_commands(self):
        self.assertEqual(sorted(p.name for p in (ROOT / 'skills').iterdir()), ['create', 'info', 'run'])

    def test_routines_with_no_file_are_the_ones_a_job_pack_runs(self):
        tomls = {t.stem for t in (ROOT / 'routines').glob('*.toml')}
        self.assertEqual(set(self.persona['routines']) - tomls, NO_FILE)

    def test_routines_and_skills_named_exist(self):
        tomls = sorted((ROOT / 'routines').glob('*.toml'))
        self.assertEqual([t.stem for t in tomls], sorted(set(self.persona['routines']) - NO_FILE))
        for toml in tomls:
            text = toml.read_text()
            if 'kind = "flow"' not in text:   # a flow runs other routines and has no pack of its own
                self.assertIn('pack = "compass:write"', text)
            for group in re.findall(r'skills = \[(.*?)\]', text):
                for s in re.findall(r'"([^"]+)"', group):
                    self.assertTrue((ROOT / 'implementation-skills' / f'{s}.md').is_file(), s)

    def test_scripts_use_nothing_of_charter(self):
        for py in (ROOT / 'scripts').rglob('*.py'):
            # a project's own atlas.json may be read; Charter's code and data folder may not
            text = py.read_text().replace('.claude/charter/atlas.json', '')
            self.assertIsNone(re.search(r'^\s*(import|from)\s+(charter|atlas)', text, re.M), py.name)
            self.assertNotRegex(text, r'(?i)plugins/charter|charter[/\\]data|plugin_data.*charter')
            self.assertNotIn('charter', text.lower(), py.name)

    def test_the_persona_is_in_no_default_enabled_list(self):
        defaults = load(ORCHESTRA / 'config' / 'settings.default.json')
        self.assertNotIn('compass', defaults['settings']['personas.enabled']['default'])


class OrchestraTests(unittest.TestCase):
    def test_the_job_pack_names_its_agents_and_prompts(self):
        pack = load(ROOT / 'packs' / 'write.json')
        self.assertEqual(pack['agents'], {'inventory': 'inventory', 'draft': 'draft', 'step_up': 'draft-strong', 'review': 'review'})
        self.assertTrue((ROOT / pack['prompts']).is_dir())
        for agent in pack['agents'].values():
            self.assertTrue((ROOT / 'agents' / f'{agent}.md').is_file(), agent)
        self.assertEqual(load(ROOT / 'persona.json')['jobs'], JOBS)

    def test_orchestra_parses_every_skill_of_the_persona(self):
        # one skill it cannot parse stops every Compass routine, not only the one that names it
        from orchestra_core import routines
        for path in sorted((ROOT / 'implementation-skills').glob('*.md')):
            self.assertEqual(routines.parse_skill(path.read_text(), path)['name'], path.stem)

    def test_orchestra_reads_the_routine_and_the_skill(self):
        from orchestra_core import personas, routines
        path = ROOT / 'routines' / 'idea-to-spec.toml'
        r = routines.parse_routine(path.read_text(), path)
        self.assertEqual((r['name'], r['pack'], r['skills']), ('idea-to-spec', 'compass:write', ['spec-format']))
        self.assertEqual(r['check'], ['python3 {persona}/scripts/compass.py draft-check specs'])
        self.assertEqual(sorted(personas.skill_files('compass')),
                         ['launch-format', 'research-format', 'results-format', 'spec-format', 'strategy-format'])
        path = ROOT / 'routines' / 'strategy.toml'
        r = routines.parse_routine(path.read_text(), path)
        self.assertEqual((r['name'], r['pack'], r['skills']), ('strategy', 'compass:write', ['strategy-format']))
        self.assertEqual(r['check'], ['python3 {persona}/scripts/compass.py strategy-check'])
        for name, skill, check in (('release-notes', 'launch-format', 'notes-check'),
                                   ('results', 'results-format', 'results-check')):
            path = ROOT / 'routines' / f'{name}.toml'
            r = routines.parse_routine(path.read_text(), path)
            self.assertEqual((r['name'], r['pack'], r['skills']), (name, 'compass:write', [skill]))
            self.assertEqual(r['check'], [f'python3 {{persona}}/scripts/compass.py {check}'])
        path = ROOT / 'routines' / 'idea-to-results.toml'
        r = routines.parse_routine(path.read_text(), path)
        self.assertEqual((r['name'], r['kind'], r['budget_usd']), ('idea-to-results', 'flow', 20))

    def test_no_agent_runs_commands_or_reaches_the_web(self):
        for agent in sorted((ROOT / 'agents').glob('*.md')):
            front = agent.read_text().split('---')[1]
            tools = re.search(r'^tools:(.*)$', front, re.M)
            self.assertIsNotNone(tools, agent.name)   # without the line an agent has every tool
            self.assertFalse({t.strip() for t in tools.group(1).split(',')} & {'Bash', 'WebFetch', 'WebSearch'}, agent.name)


if __name__ == '__main__':
    unittest.main()
