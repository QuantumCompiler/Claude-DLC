"""A project's own review routines and skills: <project>/.claude/foundry/. The project's win over yours and the store's."""
import tempfile
import unittest
from pathlib import Path

from support import STORE, DataDirCase

from counsel_core import catalog, manage, paths, routines

BUGS = (STORE / 'skills' / 'bugs.md').read_text()
ROUTINE = 'name = "Mine"\nskills = ["house"]\nhunter = false\n'


class ProjectLocal(DataDirCase):
    def project(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        (root / '.git').mkdir()
        d = root / '.claude' / 'foundry'
        (d / 'routines').mkdir(parents=True)
        (d / 'skills').mkdir()
        (d / 'routines' / 'house.toml').write_text(ROUTINE)
        (d / 'skills' / 'house.md').write_text(BUGS.replace('name: bugs', 'name: house'))
        return root

    def test_the_projects_routines_and_skills_are_read_and_say_where_they_come_from(self):
        root = self.project()
        self.assertNotIn('house', routines.names())
        with paths.project(root / 'sub'):
            self.assertIn('house', routines.names())  # a folder inside the repository is in the project
        with tempfile.TemporaryDirectory() as other, paths.project(other):
            self.assertNotIn('house', routines.names())  # one that is in no repository is in none
        with paths.project(root):
            self.assertIn('house', routines.names())
            self.assertEqual(routines.source('house'), 'project')
            self.assertEqual(catalog.skills()['house']['source'], 'project')
            self.assertEqual(routines.load('house')['skills'], ['house'])
            self.assertEqual([s['name'] for s in catalog.pool(routines.load('house'))], ['house'])
        self.assertNotIn('house', catalog.skills())

    def test_the_project_wins_on_the_same_name_and_is_read_only(self):
        root = self.project()
        mine = paths.local_dir('routines')
        mine.mkdir(parents=True, exist_ok=True)
        (mine / 'house.toml').write_text('name = "Yours"\nskills = ["bugs"]\n')
        self.assertEqual(routines.load('house')['title'], 'Yours')
        with paths.project(root):
            self.assertEqual(routines.load('house')['title'], 'Mine')
            self.assertEqual(routines.names().count('house'), 1)
            with self.assertRaisesRegex(ValueError, "project's own"):
                manage.delete('routine', 'house')
            w = manage.where('skill', 'house')
            with self.assertRaisesRegex(ValueError, "project's own"):
                manage.save_skill('house', w['text'], sha=w['sha'])


if __name__ == '__main__':
    unittest.main()
