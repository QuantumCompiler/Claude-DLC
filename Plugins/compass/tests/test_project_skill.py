"""Ticket 159: a project's skill in `.claude/orchestra/skills/` wins over the plugin's of the same name."""
import os, pathlib, sys, tempfile, unittest
from unittest import mock

K = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(K.parent / 'orchestra' / 'scripts'))
from orchestra_core import routines  # noqa: E402

SKILL = '---\nname: spec-format\napplies: Writing a spec from an idea\n---\n# The project format\n\n## Rules\n- The project rule.\n'


class ProjectSkill(unittest.TestCase):
    def test_the_projects_spec_format_wins_over_the_plugins(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp).resolve()
            project, data = base / 'project', base / 'data'
            project.mkdir()
            data.mkdir()
            # so that nothing of the real user's is read
            with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(base / 'config'), 'CLAUDE_PLUGIN_DATA': str(data)}):
                # without a copy the plugin's own is found, so the project's has something to win over
                self.assertEqual(routines.skills(project, data, 'compass')['spec-format']['source'], 'compass')

                copy = project / '.claude' / 'orchestra' / 'skills' / 'spec-format.md'
                copy.parent.mkdir(parents=True)
                copy.write_text(SKILL)
                got = routines.skills(project, data, 'compass')['spec-format']

            self.assertEqual((got['source'], got['path'], got['draft']), ('project', str(copy), '- The project rule.'))


if __name__ == '__main__':
    unittest.main()
