"""A project's own copy of the design format wins over Atelier's (skills/create/SKILL.md)."""

import pathlib, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent / 'orchestra' / 'scripts'))

OWN = """---
name: design-format
---

# The project's design format

## Rules

- The project's own rule.
"""


class ProjectSkillTests(unittest.TestCase):
    def test_a_projects_skill_of_the_same_name_wins_over_the_plugins(self):
        from orchestra_core import routines
        with tempfile.TemporaryDirectory() as tmp:
            project, data = pathlib.Path(tmp) / 'project', pathlib.Path(tmp) / 'data'
            project.mkdir()
            data.mkdir()
            # without the project's copy the name is the plugin's, so there is something to win over
            self.assertEqual(routines.skills(project, data, 'atelier')['design-format']['source'], 'atelier')
            own = project / '.claude' / 'orchestra' / 'skills' / 'design-format.md'
            own.parent.mkdir(parents=True)
            own.write_text(OWN)
            found = routines.skills(project, data, 'atelier')['design-format']
            self.assertEqual((found['source'], found['path']), ('project', str(own)))
            self.assertEqual(found['draft'], "- The project's own rule.")


if __name__ == '__main__':
    unittest.main()
