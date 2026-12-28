"""Ticket 75: Compass's spec has a fifth section, `## Success measures`. `charter:spec-to-tickets` reads a four-section
spec (as older projects hold) and a five-section one alike."""
import pathlib, sys, unittest

K = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(K.parent / 'orchestra' / 'scripts'))

FOUR = '''# Kettle

## Goal
Boil water on request.

## Scope
In: boiling. Out: tea.

## Acceptance criteria
- It boils in a minute.
- It refuses when empty.

## Open questions
None.
'''
FIVE = FOUR.replace('## Open questions', '## Success measures\n- Boils in under a minute, read from the kettle log, on 2027-01-31.\n\n## Open questions')


class Sections(unittest.TestCase):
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
