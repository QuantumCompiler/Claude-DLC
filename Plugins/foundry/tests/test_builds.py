"""Foundry's build side (counsel_core/builds.py) over the real engine: the command New implementation makes, the files a
project's builds can use, and Create's engineering kinds."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from counsel_core import builds, engine, kinds, project  # noqa: E402

ORCHESTRA = ROOT.parent / 'orchestra' / 'scripts' / 'orchestra.py'
RULES = '# Tidy\n## Job\nTidy it.\n## Files\nREADME.md\n## Check\ntrue\n'


class Builds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        patch = mock.patch.object(engine, 'find', return_value=(ORCHESTRA, self.data))
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_command_the_form_means(self):
        cwd = str(self.root)
        self.assertEqual(builds.command({'what': 'add a\ndark  mode'}, cwd), '/foundry:run implement add a dark mode')
        self.assertEqual(builds.command({'what': 'x', 'routine': 'ink'}, cwd), '/foundry:run implement --routine ink x')
        for body in ({}, {'routine': 'ink'}, {'what': 'x', 'routine': 'a b'}, {'what': 'x', 'rules': '/etc/passwd'},
                     {'what': 'x' * 5000}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                builds.command(body, cwd)

    def test_create_saves_a_rules_file_the_form_can_then_name(self):
        kind = kinds.get('rules')
        problems, draft = kind['check']({'name': 'tidy', 'text': RULES})
        self.assertEqual(problems, [])
        self.assertIn('Saved', kind['save'](draft))
        path = str(self.data / 'rules' / 'tidy.md')
        self.assertEqual(builds.command({'rules': path}, str(self.root)), f'/foundry:run implement --rules "{path}"')
        self.assertEqual([x['name'] for x in kind['existing']()], ['tidy'])
        self.assertIn('already', kind['check']({'name': 'tidy', 'text': RULES})[0][0])

    def test_no_kind_is_a_placeholder(self):
        self.assertEqual([k['id'] for k in kinds.listing() if k.get('note')], [])

    def test_projects_count_builds_and_keep_working_without_the_engine(self):
        rows = [{'key': 'a', 'name': 'a', 'started': '2026-01-02T00:00:00Z'}]
        answer = {'projects': [{'key': 'b', 'name': 'b', 'reviews': 1, 'running': 0, 'last_used': 1}], 'unknown': 0}
        with mock.patch.object(builds, 'runs', return_value={'runs': rows}):
            got = builds.with_builds(answer, None)['projects']
        self.assertEqual([(p['key'], p['reviews'], p['builds']) for p in got], [('a', 0, 1), ('b', 1, 0)])
        with mock.patch.object(builds, 'runs', side_effect=engine.EngineError('no engine')):
            self.assertEqual(builds.with_builds(answer, None), answer)

    def test_all_projects_lists_every_projects_files_once(self):
        folder = self.root / 'other'
        (folder / '.claude' / 'orchestra' / 'rules').mkdir(parents=True)
        (folder / '.claude' / 'orchestra' / 'rules' / 'theirs.md').write_text(RULES)
        builds.save('rules', {'name': 'mine', 'text': RULES})
        rows = {'runs': [{'key': 'other-1', 'name': 'other', 'project': str(folder)}]}
        with mock.patch.object(builds, 'runs', return_value=rows):
            got = builds.library(None)['rules']
        self.assertEqual([(x['name'], x['source']) for x in got], [('mine', 'yours'), ('theirs', 'other')])

    def test_the_default_build_routine(self):
        self.assertEqual(builds.default(), '')
        with self.assertRaises(ValueError):
            builds.set_default('a b', None)
        with self.assertRaisesRegex(ValueError, 'no implementation routine'):
            builds.set_default('nope', None)

    def _project(self, name, routine):
        folder = self.root / name
        files = folder / '.claude' / 'orchestra' / 'routines'
        files.mkdir(parents=True)
        (files / f'{routine}.toml').write_text(f'name = "{routine}"\nkind = "build"\nskills = []\ncheck = ["true"]\n')
        return str(folder)

    def test_another_projects_routine_can_be_the_default_from_all_projects_or_its_own(self):
        here, theirs = self._project('mine', 'ours'), self._project('sovereign', 'sovereign-item')
        rows = {'runs': [{'key': 'sov', 'name': 'sovereign', 'project': theirs}]}
        with mock.patch.object(builds, 'runs', return_value=rows):
            got = builds.library(here)['routines']
            self.assertEqual({(x['name'], x['project']) for x in got},
                             {('ours', 'mine'), ('sovereign-item', 'sovereign')})
            for cwd, key in ((here, ''), (None, ''), (here, 'sov')):
                with self.subTest(cwd=cwd, key=key):
                    self.assertEqual(builds.set_default('sovereign-item', cwd, key), {'default': 'sovereign-item'})

    def test_a_default_this_project_does_not_have_is_kept_without_an_error(self):
        here, theirs = self._project('mine', 'ours'), self._project('sovereign', 'sovereign-item')
        builds.set_default('sovereign-item', theirs)
        got = builds.library(here, 'here')
        self.assertEqual(got['default'], 'sovereign-item')
        self.assertEqual([x['name'] for x in got['routines']], ['ours'])

    def test_a_projects_own_default_travels_with_it(self):
        here = self._project('mine', 'ours')
        theirs = self._project('other', 'theirs')
        builds.set_default('theirs', theirs)  # yours
        (Path(here) / '.claude' / 'orchestra' / 'defaults.json').write_text('{"build_routine": "ours"}')
        got = builds.library(here, 'here')
        self.assertEqual((got['default'], got['default_from']), ('ours', 'project'))
        self.assertEqual(builds.default(here), 'ours')
        self.assertEqual(builds.default(theirs), 'theirs')
        with mock.patch.object(builds, 'runs', return_value={'runs': []}):
            every = builds.library(here)
        self.assertEqual(every['default'], 'theirs')
        self.assertEqual([x['name'] for x in every['routines'] if x.get('project_default')], ['ours'])

    def test_a_run_in_a_worktree_reads_the_main_checkouts_files(self):
        main = self._project('repo', 'current')
        tree = self._project('tree', 'behind')
        (Path(tree) / '.git').write_text(f'gitdir: {main}/.git/worktrees/tree\n')
        rows = {'runs': [{'key': 'r', 'name': 'repo', 'project': tree}]}
        with mock.patch.object(builds, 'runs', return_value=rows):
            self.assertEqual(builds.folder_of(None, 'r'), main)
        self.assertEqual(builds.main_checkout(main), main)

    def test_the_sessions_own_project_is_its_folder(self):
        self.assertEqual(builds.folder_of('/x', ''), '/x')
        self.assertEqual(builds.folder_of('/x', 'here'), '/x')


if __name__ == '__main__':
    unittest.main()
