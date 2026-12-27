"""This repository's own review routine `ink` (.claude/foundry/): it loads, and its files are well formed."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO = ROOT.parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from counsel_core import catalog, paths, routines, validate  # noqa: E402


class Ink(unittest.TestCase):
    def test_the_routine_is_the_projects_and_its_skills_are_installed(self):
        with paths.project(str(REPO)):
            self.assertEqual(routines.source('ink'), 'project')
            pool = catalog.pool(routines.load('ink'))
            self.assertEqual([s['source'] for s in pool], ['project'] * 3)

    def test_the_files_are_well_formed(self):
        here = REPO / '.claude' / 'foundry'
        self.assertEqual(validate.routine_file((here / 'routines' / 'ink.toml').read_text()), [])
        for f in sorted((here / 'skills').glob('*.md')):
            self.assertEqual(validate.skill_file(f.read_text()), [], f.name)


if __name__ == '__main__':
    unittest.main()
