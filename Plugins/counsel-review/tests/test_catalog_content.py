import json
import re
import unittest

from support import ROOT

from counsel_core import LEVELS, catalog

BUILTINS = {'bugs', 'security', 'missing-tests', 'breaking-changes', 'error-handling', 'concurrency',
            'performance', 'data-and-migrations', 'dependencies', 'project-rules'}
SECTIONS = ('## Investigate', '## Levels', '## Not a finding', '## Example')
FINDING_KEYS = {'level', 'title', 'file', 'start_line', 'end_line', 'blurb', 'confidence'}


class BuiltinSkillsTest(unittest.TestCase):
    def test_every_builtin_well_formed(self):
        files = {f.stem: f for f in (ROOT / 'review-skills').glob('*.md')}
        self.assertEqual(set(files), BUILTINS)
        for name, f in files.items():
            with self.subTest(skill=name):
                text = f.read_text()
                meta = catalog.frontmatter(text)
                self.assertEqual(meta.get('name'), name)
                self.assertTrue(meta.get('applies'))
                self.assertEqual(meta.get('enabled'), 'true')
                for s in SECTIONS:
                    self.assertIn(s, text)
                for lv in ('**Critical**', '**Medium**', '**Low**'):
                    self.assertIn(lv, text)
                m = re.search(r'## Example\s+```json\n(.*?)\n```', text, re.S)
                self.assertIsNotNone(m, 'example must be a json code block')
                example = json.loads(m.group(1))
                self.assertTrue(FINDING_KEYS <= set(example))
                self.assertIn(example['level'], LEVELS)


if __name__ == '__main__':
    unittest.main()
