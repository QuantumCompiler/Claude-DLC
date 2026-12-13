import unittest

from support import STORE

from counsel_core import validate

GOOD = (STORE / 'skills' / 'bugs.md').read_text()


class ValidateTest(unittest.TestCase):
    def test_every_store_skill_and_routine_passes(self):
        for f in sorted((STORE / 'skills').glob('*.md')):
            with self.subTest(skill=f.stem):
                self.assertEqual(validate.skill_file(f.read_text()), [])
        for f in sorted((STORE / 'routines').glob('*.toml')):
            with self.subTest(routine=f.stem):
                self.assertEqual(validate.routine_file(f.read_text()), [])

    def test_broken_skills_say_what_to_fix(self):
        cases = [
            ('no frontmatter', GOOD.split('---', 2)[2], 'must start with frontmatter'),
            ('bad name', GOOD.replace('name: bugs', 'name: Bugs!'), 'letters, digits and dashes'),
            ('no applies', GOOD.replace('applies:', 'applied:'), 'no applies line'),
            ('no title', GOOD.replace('# Bugs', 'Bugs'), 'no title'),
            ('no section', GOOD.replace('## Not a finding', '## Not findings'), '"## Not a finding" section is missing'),
            ('no level', GOOD.replace('**Low**', 'Low'), 'finding Low'),
            ('bad json', GOOD.replace('"level": "critical",', '"level": "critical"'), 'not valid JSON'),
            ('no blurb', GOOD.replace('"blurb":', '"about":'), 'level (critical, medium or low), title and blurb'),
            ('too big', GOOD + 'x' * 33000, 'over 32 KB'),
        ]
        for what, text, msg in cases:
            with self.subTest(what):
                problems = validate.skill_file(text)
                self.assertTrue(any(msg in p for p in problems), problems)

    def test_routines_and_store_keys(self):
        self.assertEqual(validate.routine_file('skills = ["bugs"]\nhunter = false\nmin-level = "medium"\n'), [])
        self.assertIn('not valid TOML', validate.routine_file('skills = [')[0])
        self.assertEqual(validate.routine_file('skills = 3\nmin-level = "huge"\nhunter = "yes"\n'),
                         ['skills must be "all" or a list of skill names', 'min-level must be one of critical, medium, low',
                          'hunter must be true or false'])
        self.assertEqual(validate.routine_file('attach = ["/a/spec.md", "~/notes"]\n'), [])
        self.assertEqual(validate.routine_file('attach = ["spec.md"]\n'), ['attach must be a list of full paths, like ["/Users/me/specs/api.md"]'])
        self.assertEqual(validate.routine_file('attach = ' + str(['/a'] * 21).replace("'", '"') + '\n'), ['attach can hold at most 20 folders and files'])
        from counsel_core import store
        text = 'name = "x"\nskills = ["bugs"]\nattach = ["/a/spec.md"]\nversion = "1.0.0"\nauthor = "kim"\nmin-plugin = "0.2.0"\n'
        self.assertIn('attach: a store routine can’t carry attachments; they are paths on one computer', store.item_problems('routine', 'x', text))
        self.assertEqual(validate.store_meta({'version': '1.0.0', 'author': 'kim', 'min-plugin': '0.2.0'}), [])
        self.assertEqual(validate.store_meta({'version': '1.0', 'author': ' '}),
                         ["version '1.0' must be a version like 1.0.0", 'min-plugin is missing (like 1.0.0)',
                          'author is missing: who wrote it, such as your GitHub handle'])
        self.assertLess(validate.semver('0.9.12'), validate.semver('0.10.0'))


if __name__ == '__main__':
    unittest.main()
