import json
import re
import unittest

from support import ROOT

from counsel_core import catalog


def meta(rel):
    return catalog.frontmatter((ROOT / rel).read_text())


class PluginFilesTest(unittest.TestCase):
    def test_frontmatter(self):
        for rel in ('agents/counsel-hunter.md', 'agents/counsel-reviewer.md',
                    'skills/review/SKILL.md', 'skills/routines/SKILL.md'):
            with self.subTest(file=rel):
                m = meta(rel)
                self.assertTrue(m.get('name'))
                self.assertTrue(m.get('description'))
        self.assertIn('--routine', meta('skills/review/SKILL.md').get('argument-hint', ''))
        self.assertEqual(meta('agents/counsel-hunter.md')['model'], 'sonnet')
        self.assertEqual(meta('agents/counsel-reviewer.md')['model'], 'inherit')

    def test_three_visible_commands_and_their_tables(self):
        skills = sorted((ROOT / 'skills').glob('*/SKILL.md'))
        visible = [s.parent.name for s in skills if meta(s.relative_to(ROOT)).get('user-invocable') != 'false']
        self.assertEqual(visible, ['create', 'info', 'run'])
        for s in skills:
            for ref in re.findall(r'`(references/[a-z-]+\.md)`', s.read_text()):
                self.assertTrue((s.parent / ref).is_file(), f'{s.parent.name} names {ref}')
            for name in re.findall(r'the skill `foundry:([a-z-]+)`', s.read_text()):
                self.assertTrue((ROOT / 'skills' / name / 'SKILL.md').is_file(), f'{s.parent.name} names {name}')

    def test_stage_agents(self):
        front = lambda n: (ROOT / 'agents' / f'{n}.md').read_text().split('\n---\n', 1)
        for draft, strong in (('implement', 'implement-strong'), ('draft', 'draft-strong')):
            self.assertEqual(front(draft)[1], front(strong)[1], 'a step up has the same instructions')
            self.assertIn('model: claude-sonnet-5-5', front(draft)[0])
            self.assertIn('model: inherit', front(strong)[0])
        self.assertNotIn('Bash', front('implement')[0])
        self.assertIn('model: inherit', front('implement-review')[0])
        self.assertIn('model: claude-haiku-5-5', front('inventory')[0])
        for job in ('implement', 'port'):
            pack = json.loads((ROOT / f'packs/{job}.json').read_text())
            for name in pack['agents'].values():
                self.assertIn(f'name: {name}', front(name)[0])

    def test_skill_names_commands(self):
        text = (ROOT / 'skills/review/SKILL.md').read_text()
        for sub in ('pack-start', 'pack-wait', 'pack-stop', 'comments', 'post'):
            self.assertRegex(text, rf'counsel\.py"? {sub}\b', sub)
        self.assertIn('--yes', text)
        gate = (ROOT / 'assets/gate-review.md').read_text()
        for sub in ('start', 'phase', 'check', 'render', 'cleanup'):
            self.assertRegex(gate, rf'counsel\.py"? {sub}\b', sub)
        self.assertIn('findings/<skill>.json', gate)
        self.assertIn('plan.json', gate)

    def test_cli_knows_every_command_the_skills_use(self):
        import counsel
        known = set(counsel.COMMANDS)
        for rel in ('skills/review/SKILL.md', 'assets/gate-review.md', 'skills/routines/SKILL.md', 'agents/counsel-hunter.md',
                    'agents/counsel-reviewer.md'):
            for sub in re.findall(r'counsel\.py"? ([a-z-]+)', (ROOT / rel).read_text()):
                self.assertIn(sub, known, f'{rel} uses unknown subcommand {sub}')

    def test_manifest(self):
        m = json.loads((ROOT / '.claude-plugin/plugin.json').read_text())
        self.assertEqual(m['name'], 'foundry')
        mk = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
        self.assertEqual(mk['name'], 'foundry-local')
        # Orchestra runs the reviews: it comes with the install
        self.assertEqual([d['name'] for d in m['dependencies']], ['orchestra'])
        self.assertIn(m['dependencies'][0]['marketplace'], mk['allowCrossMarketplaceDependenciesOn'])


if __name__ == '__main__':
    unittest.main()
