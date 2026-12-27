"""docs.py on a temporary git project: start, the flows check and the copy check. No model, no network."""
import os, pathlib, subprocess, sys, tempfile, unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / 'scripts' / 'docs.py'
TICKET = 'docs/queue/tickets/12.md'
BODY = ('---\nnumber: 12\ntitle: "Water"\n---\n\nPeople forget to water.\n\n## Design\n\n- **Screens:** today.\n')
CODE = 'title = "Today"\nbutton = "Submit"\nrow = "a | b"\n'
FLOWS = '''# Flows: ticket-12

## Sources
- `docs/queue/tickets/12.md`
- app/main.py

## Who
No user data.

## Journeys
### Water a plant
1. The person opens Today.
2. The person marks a plant.

## Screen map
- Today -> Plant
- Plant -> Today

## States
### Today
- Empty: No plants. Add one.
- Loading: Fetching.
- Error: Could not load. Try again.
- Filled: The list.
### Plant
- Empty: No notes.
- Loading: Fetching.
- Error: Could not save. Try again.
- Filled: The plant.
'''
COPY = '''# Copy: ticket-12

| Where | Now | Proposed | Why |
| --- | --- | --- | --- |
| `app/main.py:1` | "Today" | Today | It is right as it is. |
| app/main.py:2 | `Submit` | Water | Says what it does. |
| app/main.py:3 | a \\| b | a or b | Plain words. |
'''
ENV = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't',
       'GIT_COMMITTER_EMAIL': 't@t', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.put(TICKET, BODY)
        self.put('app/main.py', CODE)
        for cmd in (['init', '-q'], ['add', '-A'], ['commit', '-q', '-m', 'x']):
            subprocess.run(['git', '-C', str(self.root), *cmd], check=True, capture_output=True, env=ENV)

    def put(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def run_it(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, capture_output=True, text=True,
                              env=ENV)

    def ok(self, *args):
        done = self.run_it(*args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def problems(self, kind):
        done = self.run_it('check', '--kind', kind)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn('problem(s)', done.stdout)
        return done.stdout


class Start(Case):
    def test_it_prints_the_files_of_the_run(self):
        out = self.ok('start', '--kind', 'flows', '--job', TICKET, '--files', 'app/main.py')
        self.assertEqual(out, f'{TICKET},app/main.py,docs/design/flows/ticket-12.md')
        self.assertTrue((self.root / '.git/atelier-flows.json').is_file())
        self.assertEqual(self.ok('start', '--kind', 'copy', '--name', 'today-screen'),
                         'docs/design/copy/today-screen.md')

    def test_refusals(self):
        for args in (['--name', 'Today'], ['--name', '../x'], ['--name', 'a', '--files', '../outside'],
                     ['--job', 'app/main.py'], ['--job', 'docs/queue/tickets/99.md']):
            done = self.run_it('start', '--kind', 'flows', *args)
            self.assertEqual(done.returncode, 1, args)
            self.assertEqual(done.stdout, '')
        self.assertIn('no snapshot', self.run_it('check', '--kind', 'flows').stderr)


class Flows(Case):
    def setUp(self):
        super().setUp()
        self.ok('start', '--kind', 'flows', '--job', TICKET)

    def bad(self, old, new, message):
        self.assertIn(old, FLOWS)
        self.put('docs/design/flows/ticket-12.md', FLOWS.replace(old, new, 1))
        self.assertIn(message, self.problems('flows'))

    def test_a_good_document_passes(self):
        self.put('docs/design/flows/ticket-12.md', FLOWS)
        self.assertEqual(self.ok('check', '--kind', 'flows'), '0 problem(s)\n')

    def test_each_rule(self):
        self.assertIn('no such document', self.problems('flows'))
        self.bad('# Flows: ticket-12', '# Flows: x', 'the title is not')
        self.bad('## Who\n', '## People\n', 'no `## Who` section')
        self.bad('- app/main.py', '- app/none.py', 'a source is a bullet')
        self.bad('- app/main.py', '- docs/design/flows/ticket-12.md', 'its own source')
        self.bad('- `docs/queue/tickets/12.md`\n- app/main.py\n', '', 'Sources names no file')
        self.bad('No user data.', 'Ann waters plants.', 'Who holds only')
        self.bad('No user data.', f'- "Nobody waters" (source: {TICKET})', 'these words are not in')
        self.bad('1. The person opens Today.\n2. The person marks a plant.', 'Opens it.', 'no numbered step')
        self.bad('### Water a plant\n', '', 'there is no journey')
        self.bad('- Today -> Plant', '- Today -> Rooms', 'Rooms is not a screen')
        self.bad('- Error: Could not save. Try again.', '- Error:', 'has no `- Error:` line')
        self.bad('### Plant\n', '### Rooms\n', 'there is no `### Plant`')
        self.bad('- Today -> Plant\n- Plant -> Today', 'No screens: none.', 'does not say `Screens: none`')

    def test_a_quote_that_is_in_its_file(self):
        self.put('docs/design/flows/ticket-12.md',
                 FLOWS.replace('No user data.', f'- "people  FORGET to water" (source: {TICKET})'))
        self.ok('check', '--kind', 'flows')

    def test_a_ticket_with_no_screens(self):
        self.put(TICKET, BODY.replace('today.', 'none'))
        self.ok('start', '--kind', 'flows', '--job', TICKET)
        self.put('docs/design/flows/ticket-12.md',
                 f'# Flows: ticket-12\n## Sources\n- {TICKET}\n## Who\nNo user data.\n## Screen map\nNo screens: a job.\n')
        self.ok('check', '--kind', 'flows')

    def test_a_change_outside_the_folder(self):
        self.put('docs/design/flows/ticket-12.md', FLOWS)
        self.put('app/main.py', CODE + 'x = 1\n')
        self.assertIn('app/main.py:1: changed outside docs/design/flows/', self.problems('flows'))


class Copy(Case):
    def setUp(self):
        super().setUp()
        self.ok('start', '--kind', 'copy', '--job', TICKET, '--files', 'app/main.py')

    def bad(self, old, new, message):
        self.assertIn(old, COPY)
        self.put('docs/design/copy/ticket-12.md', COPY.replace(old, new, 1))
        self.assertIn(message, self.problems('copy'))

    def test_a_good_document_passes(self):
        self.put('docs/design/copy/ticket-12.md', COPY)
        self.ok('check', '--kind', 'copy')
        self.put('docs/design/copy/ticket-12.md', '# Copy: ticket-12\n\nNo strings: it draws only.\n')
        self.ok('check', '--kind', 'copy')

    def test_each_rule(self):
        self.bad('# Copy: ticket-12', '# Copy', 'the title is not')
        self.bad('| Where | Now |', '| Place | Now |', 'header is')
        self.bad('app/main.py:2', 'app/main.py:1', 'Now is not on line 1')
        self.bad('app/main.py:2', 'app/none.py:2', 'Where is `path:line`')
        self.bad('| Water |', '|  |', 'Proposed is empty')
        self.bad('Says what it does.', '', 'Why is empty')
        self.put('docs/design/copy/ticket-12.md', '# Copy: ticket-12\n')
        self.assertIn('there is no row', self.problems('copy'))

    def test_inner_backticks_stay(self):
        self.put('app/main.py', CODE + 'hint = "Run `init` first"\n')
        self.ok('start', '--kind', 'copy', '--job', TICKET, '--files', 'app/main.py')
        for now in ('Run `init` first', '"Run `init` first"', '`"Run `init` first"`', '`init`'):
            with self.subTest(now=now):
                self.put('docs/design/copy/ticket-12.md', COPY + f'| app/main.py:4 | {now} | Start | Shorter. |\n')
                self.ok('check', '--kind', 'copy')

    def test_edited_code_fails(self):
        self.put('docs/design/copy/ticket-12.md', COPY)
        self.put('app/main.py', CODE + '# edited\n')
        self.assertIn('app/main.py:1: changed outside docs/design/copy/', self.problems('copy'))


if __name__ == '__main__':
    unittest.main()
