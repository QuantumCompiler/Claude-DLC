"""Ticket 75: Compass's spec has a fifth section, `## Success measures`. Charter's own spec format and check are unchanged, and
`charter:spec-to-tickets` reads a four-section spec (Charter's own, as its fallback writes it) and a five-section one alike."""
import pathlib, shutil, subprocess, sys, tempfile, unittest

K = pathlib.Path(__file__).resolve().parent.parent
ATLAS = K / 'scripts/atlas.py'
sys.path.insert(0, str(K.parent / 'orchestra' / 'scripts'))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_draft_check import SPEC as FOUR  # the four sections Charter's own copy of the format writes
from test_files_source import GIT_ENV

FIVE = FOUR.replace('## Open questions', '## Success measures\n- Boils in under a minute, read from the kettle log, on 2027-01-31.\n\n## Open questions')


class Sections(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.root, True)
        subprocess.run(['git', '-C', str(self.root), 'init', '-q'], check=True, capture_output=True, env=GIT_ENV)
        (self.root / 'docs/specs').mkdir(parents=True)

    def draft_check(self, text):
        (self.root / 'docs/specs/kettle.md').write_text(text)
        r = subprocess.run([sys.executable, str(ATLAS), 'draft-check', 'specs', '--root', str(self.root)], capture_output=True, text=True)
        return r.returncode, r.stdout

    def test_charters_check_passes_a_four_and_a_five_section_spec(self):
        self.assertEqual(self.draft_check(FOUR)[0], 0)
        self.assertEqual(self.draft_check(FIVE)[0], 0)

    def test_charters_check_still_wants_its_four_sections_and_not_a_fifth(self):
        code, out = self.draft_check(FIVE.replace('## Scope\nIn: boiling. Out: tea.\n\n', ''))
        self.assertEqual(code, 1); self.assertIn('no "## Scope" heading', out); self.assertNotIn('Success', out)

    def test_charters_own_spec_format_is_not_changed(self):
        text = (K / 'implementation-skills/spec-format.md').read_text()
        self.assertIn('these four headings', text); self.assertNotIn('Success measures', text)

    def test_spec_to_tickets_takes_either_spec_as_its_job(self):
        from orchestra_core import routines
        path = K / 'routines/spec-to-tickets.toml'
        routine = routines.parse_routine(path.read_text(), path)
        for name, spec in (('four', FOUR), ('five', FIVE)):
            title, job = routines.read_job(spec, [])
            self.assertEqual(title, 'Kettle', name)
            rules = routines.build_rules(routine, [], job, title, ['docs/specs/kettle.md'], None)
            self.assertIn('## Acceptance criteria', rules['job'], name)
            self.assertEqual(('## Success measures' in rules['job']), name == 'five')


if __name__ == '__main__':
    unittest.main()
