"""`compass.py draft-check specs` and `paths`. Temporary git repositories only, with no global git settings and no network."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest

K = pathlib.Path(__file__).resolve().parent.parent
COMPASS = K / 'scripts' / 'compass.py'
GIT_ENV = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't',
           'GIT_COMMITTER_EMAIL': 't@t', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull}

SPEC = '''# Kettle

## Goal
Boil water on request.

## Scope
In: boiling. Out: tea.

## Acceptance criteria
- It boils in a minute.
- It refuses when empty.

## Success measures
- Boil time, read from the kettle's log, is under a minute for nine in ten boils, checked on 2027-01-31.

## Open questions
None.
'''


def run(root, *args):
    r = subprocess.run([sys.executable, str(COMPASS), *args, '--root', str(root)], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


class Repo(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        subprocess.run(['git', '-C', str(self.root), 'init', '-q'], check=True, capture_output=True, env=GIT_ENV)

    def put(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def commit(self):
        for cmd in (['add', '-A'], ['commit', '-q', '-m', 'x']):
            subprocess.run(['git', '-C', str(self.root), *cmd], check=True, capture_output=True, env=GIT_ENV)

    def paths(self):
        code, out, err = run(self.root, 'paths')
        self.assertEqual(code, 0, err)
        return json.loads(out)


class SpecChecks(Repo):
    def test_a_sound_new_spec_has_no_problems(self):
        self.put('docs/specs/kettle.md', SPEC)
        self.assertEqual(run(self.root, 'draft-check', 'specs')[:2], (0, '0 problems\n'))

    def test_no_changed_spec_is_a_problem(self):
        self.put('docs/specs/kettle.md', SPEC)
        self.commit()
        code, out, _ = run(self.root, 'draft-check', 'specs')
        self.assertEqual(code, 1)
        self.assertIn('no spec is new or changed', out)
        self.assertTrue(out.endswith('1 problems\n'))

    def test_a_modified_spec_is_checked(self):
        self.put('docs/specs/kettle.md', SPEC)
        self.commit()
        self.put('docs/specs/kettle.md', SPEC.replace('## Scope\nIn: boiling. Out: tea.\n\n', ''))
        code, out, _ = run(self.root, 'draft-check', 'specs')
        self.assertEqual(code, 1)
        self.assertIn('docs/specs/kettle.md: no "## Scope" heading', out)

    def test_headings_text_and_list_items(self):
        self.put('docs/specs/kettle.md', SPEC.replace('Boil water on request.\n', '').replace('None.\n', '')
                 .replace('- It boils in a minute.\n- It refuses when empty.', 'It boils.'))
        code, out, _ = run(self.root, 'draft-check', 'specs')
        self.assertEqual(code, 1)
        for line in ('no text under "## Goal"', 'no text under "## Open questions"', '"## Acceptance criteria" has no list item'):
            self.assertIn(line, out)
        self.assertTrue(out.endswith('3 problems\n'))

    def test_a_file_outside_the_specs_folder_is_not_a_spec(self):
        self.put('docs/specs/deep/kettle.md', SPEC)
        self.put('notes/kettle.md', SPEC)
        self.assertIn('no spec is new or changed', run(self.root, 'draft-check', 'specs')[1])


class Config(Repo):
    def test_defaults(self):
        self.assertEqual(self.paths(), {'source': 'defaults', 'dir': '', 'spec': 'SPEC.md', 'roadmap': 'ROADMAP.md',
                                        'specs': 'docs/specs', 'research': 'docs/product/research',
                                        'feedback': 'docs/product/feedback', 'strategy': 'docs/product/strategy.md',
                                        'priorities': 'docs/product/priorities.md', 'goals': 'docs/product/goals.md',
                                        'launch': 'docs/product/launch', 'results': 'docs/product/results',
                                        'roadmap_write': 'ROADMAP.md'})

    def test_research_and_feedback_come_only_from_compass_json(self):
        self.put('.claude/charter/atlas.json', json.dumps({'docs': {'research': 'x', 'feedback': 'y'}}))
        self.assertEqual((self.paths()['research'], self.paths()['feedback']), ('docs/product/research', 'docs/product/feedback'))
        self.put('.claude/compass/compass.json', json.dumps({'docs': {'research': 'r/', 'feedback': 'f/in'}}))
        self.assertEqual((self.paths()['research'], self.paths()['feedback']), ('r', 'f/in'))

    def test_atlas_json_docs_block_is_read(self):
        self.put('.claude/charter/atlas.json', json.dumps({'project': 'Acme', 'docs': {'dir': 'documentation', 'spec': 'GOAL.md'}}))
        p = self.paths()
        self.assertEqual((p['source'], p['spec'], p['roadmap'], p['specs']),
                         ('.claude/charter/atlas.json', 'documentation/GOAL.md', 'documentation/ROADMAP.md', 'docs/specs'))

    def test_compass_json_wins_over_atlas_json(self):
        self.put('.claude/charter/atlas.json', json.dumps({'docs': {'dir': 'documentation'}}))
        self.put('.claude/compass/compass.json', json.dumps({'docs': {'dir': 'product', 'roadmap': 'PLAN.md', 'specs': 'product/specs'}}))
        p = self.paths()
        self.assertEqual((p['source'], p['spec'], p['roadmap'], p['specs']),
                         ('.claude/compass/compass.json', 'product/SPEC.md', 'product/PLAN.md', 'product/specs'))

    def test_the_check_reads_the_configured_specs_folder(self):
        self.put('.claude/compass/compass.json', json.dumps({'docs': {'specs': 'product/specs'}}))
        self.put('docs/specs/kettle.md', SPEC)
        self.assertIn('product/specs: no spec is new or changed', run(self.root, 'draft-check', 'specs')[1])
        self.put('product/specs/kettle.md', SPEC)
        self.assertEqual(run(self.root, 'draft-check', 'specs')[:2], (0, '0 problems\n'))

    def test_an_unreadable_config_is_said(self):
        self.put('.claude/compass/compass.json', '{nope')
        code, _, err = run(self.root, 'paths')
        self.assertNotEqual(code, 0)
        self.assertIn('cannot be read', err)


if __name__ == '__main__':
    unittest.main()
