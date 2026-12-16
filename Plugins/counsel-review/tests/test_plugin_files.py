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
        self.assertEqual(m['name'], 'counsel-review')
        mk = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
        self.assertEqual(mk['name'], 'counsel-review-local')
        # Orchestra runs the reviews: it comes with the install
        self.assertEqual([d['name'] for d in m['dependencies']], ['orchestra'])
        self.assertIn(m['dependencies'][0]['marketplace'], mk['allowCrossMarketplaceDependenciesOn'])


if __name__ == '__main__':
    unittest.main()
