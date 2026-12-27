"""mockup.py on a temporary git project, with the two sample directions of tests/fixtures/mockups. No model, no network."""
import os, pathlib, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURES = ROOT / 'tests' / 'fixtures' / 'mockups'
SCRIPT = ROOT / 'scripts' / 'mockup.py'
TICKET, FOLDER = 'docs/queue/tickets/12.md', 'docs/design/12'
BODY = ('---\nnumber: 12\ntitle: "Watering today"\n---\n\n## Acceptance criteria\n\n- See what needs water.\n\n'
        '## Design\n\n- **Screens:** today.\n- **Ink parts:** Card.\n- **States:** all four.\n'
        '- **Checked at:** all sizes.\n\n## Notes\n\nKeep this.\n')
README = ('# Mockups for ticket 12: Watering today\n\n'
          '## A: Today list\nFor: A quick look in the morning.\nDiffers: One list, oldest first.\n\n'
          '## B: Rooms\nFor: Someone watering room by room.\nDiffers: Cards grouped by room.\n')
FILES = [TICKET, f'{FOLDER}/README.md', f'{FOLDER}/direction-a.html', f'{FOLDER}/direction-b.html',
         f'{FOLDER}/vendor/ink/kit.css', f'{FOLDER}/vendor/ink/tokens.css']
ENV = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't',
       'GIT_COMMITTER_EMAIL': 't@t', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve() / 'project'
        self.put(TICKET, BODY)
        self.put('app/main.py', 'print(1)\n')
        for cmd in (['init', '-q'], ['add', '-A'], ['commit', '-q', '-m', 'x']):
            subprocess.run(['git', '-C', str(self.root), *cmd], check=True, capture_output=True, env=ENV)

    def put(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def text(self, path):
        return (self.root / path).read_text(encoding='utf-8')

    def run_it(self, *args):
        done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, env=ENV, capture_output=True,
                              text=True, timeout=120)
        return done.returncode, done.stdout, done.stderr

    def ok(self, *args):
        code, out, err = self.run_it(*args)
        self.assertEqual(code, 0, out + err)
        return out

    def problems(self, *args):
        code, out, err = self.run_it('check', *args)
        self.assertEqual(code, 1, out + err)
        self.assertIn('problem(s)', out)
        return out

    def draw(self):
        """start, then what a good drafter writes."""
        self.ok('start', '--job', TICKET)
        self.put(f'{FOLDER}/README.md', README)
        for x in 'ab':
            self.put(f'{FOLDER}/direction-{x}.html', (FIXTURES / f'direction-{x}.html').read_text(encoding='utf-8'))


class Start(Case):
    def test_it_prints_the_files_and_writes_the_styles_readme_and_snapshot(self):
        self.assertEqual(self.ok('start', '--job', TICKET), ','.join(FILES))
        self.assertEqual(sorted(p.name for p in (self.root / FOLDER / 'vendor' / 'ink').iterdir()),
                         ['base.css', 'kit.css', 'theme.css', 'tokens.css'])
        theme = self.text(f'{FOLDER}/vendor/ink/theme.css')
        light, dark = theme.split(':root:has(#theme-dark:checked)')
        self.assertIn(':root:has(#theme-light:checked)', light)
        for part, scheme, surface in ((light, 'light', '#ffffff'), (dark, 'dark', '#1e1e28')):
            self.assertIn(f'color-scheme: {scheme};', part)
            self.assertIn(f'--ink-surface-1: {surface};', part)
        self.assertNotIn('--ink-space-1', theme)
        readme = self.text(f'{FOLDER}/README.md')
        self.assertIn('# Mockups for ticket 12: Watering today', readme)
        self.assertIn('## B: <name of direction B>', readme)
        self.assertNotIn('## C:', readme)
        self.assertTrue((self.root / '.git' / 'atelier-mockups.json').is_file())

    def test_it_prints_the_flows_of_the_ticket_when_they_exist(self):
        flows = 'docs/design/flows/ticket-12.md'
        self.put(flows, '# Flows: ticket-12\n')
        self.assertEqual(self.ok('start', '--job', TICKET), ','.join([FILES[0], flows, *FILES[1:]]))

    def test_three_directions_later_add_the_c_section(self):
        self.ok('start', '--job', TICKET)
        for args in (['--three'], ['--files', f'x.md,{FOLDER}/direction-c.html']):
            with self.subTest(args=args):
                self.assertIn(f'{FOLDER}/direction-c.html', self.ok('start', '--job', TICKET, *args).split(','))
                self.assertEqual(self.text(f'{FOLDER}/README.md').count('## C:'), 1)

    def test_a_job_outside_the_project_is_refused(self):
        outside = self.root.parent / 'job.md'
        outside.write_text('# x\n')
        code, out, err = self.run_it('start', '--job', str(outside))
        self.assertEqual((code, out), (1, ''))
        self.assertIn('outside the project', err)


class Check(Case):
    def test_a_status_behind_a_disclosure_in_a_table_is_refused(self):
        self.draw()
        page = f'{FOLDER}/direction-a.html'
        good = self.text(page)
        hidden = ('<table class="ink-table"><tr><td>Spec<details><summary>Details</summary>'
                  '<span class="ink-badge">Not reviewed</span></details></td></tr></table>')
        self.put(page, good.replace('</body>', hidden + '</body>'))
        self.assertIn('a status is shown in the row', self.problems())
        shown = ('<table class="ink-table"><tr><td>Spec <span class="ink-badge">Not reviewed</span></td></tr></table>'
                 '<details><summary>Log</summary><span class="ink-badge">old</span></details>')
        self.put(page, good.replace('</body>', shown + '</body>'))
        self.assertEqual(self.ok('check'), '0 problem(s)\n')

    def test_menu_items_and_columns_the_design_does_not_list_are_refused(self):
        self.draw()
        page = f'{FOLDER}/direction-a.html'
        good = self.text(page)
        frame = ('<aside class="ink-side" data-frame="app"><span class="ink-group">App</span>'
                 '<span class="ink-item"><span>Today</span><span>3</span></span></aside>')
        table = '<table class="ink-table"><tr><th>Name</th><th>Reviewed</th></tr></table>'
        self.put(page, good.replace('</body>', frame + table + '</body>'))
        self.assertEqual(self.ok('check'), '0 problem(s)\n')  # a design with no such line asks nothing
        self.put(TICKET, self.text(TICKET) + '\n## Design\n\n- Menu: Home\n- **Columns:** `Name`, Last review.\n')
        self.ok('start', '--job', TICKET)
        self.put(page, good.replace('</body>', frame + table + '</body>'))
        self.put(f'{FOLDER}/README.md', README)
        out = self.problems()
        self.assertIn("the menu item 'Today' is not in the design", out)
        self.assertIn("the column 'Reviewed' is not in a `Columns:` line", out)
        self.assertNotIn("the column 'Name'", out)
        self.assertIn('draw it as <aside', out)  # direction b has no app menu

    def test_the_two_fixtures_pass(self):
        self.draw()
        self.assertEqual(self.ok('check'), '0 problem(s)\n')

    def test_each_rule_of_a_direction_file(self):
        self.draw()
        page = f'{FOLDER}/direction-a.html'
        good = self.text(page)
        head, body = '</head>', '</body>'
        for old, new, want in (
                ('<!doctype html>', '', 'no <!doctype html>'),
                ('<html lang="en">', '<html>', 'no <html lang>'),
                ('name="viewport"', 'name="other"', 'no viewport meta'),
                ('<title>Direction A: Today list</title>', '', 'no <title>'),
                ('<link rel="stylesheet" href="vendor/ink/kit.css">', '', 'kit.css is not linked'),
                (head, '<link rel="icon" href="x.png">' + head, 'a <link> other than'),
                (body, '<script>1</script>' + body, '<script> is not allowed'),
                (body, '<iframe></iframe>' + body, '<iframe> is not allowed'),
                (body, '<object></object>' + body, '<object> is not allowed'),
                (body, '<embed>' + body, '<embed> is not allowed'),
                (head, '<base target="_blank">' + head, '<base> is not allowed'),
                (body, '<img src="data:," srcset="a.png 1x">' + body, '`srcset` loads'),
                (body, '<video poster="a.png"></video>' + body, '`poster` loads'),
                (body, '<svg><path fill="url(https://x/y.svg#a)"/></svg>' + body, 'url(#id) in the attribute `fill`'),
                (body, '<svg><path stroke="url(a.svg#f)"/></svg>' + body, 'url(#id) in the attribute `stroke`'),
                (body, '<svg><path filter="url(a.svg#f)"/></svg>' + body, 'url(#id) in the attribute `filter`'),
                (body, '<svg><path mask="url(a.svg#f)"/></svg>' + body, 'url(#id) in the attribute `mask`'),
                (body, '<svg><path clip-path="url(a.svg#f)"/></svg>' + body, 'url(#id) in the attribute `clip-path`'),
                ('<div class="mk-states">', '<div class="mk-states"><div id="more-empty" data-state="empty"></div>',
                 'the empty state has no text and no aria-label'),
                (body, '<form action="x"></form>' + body, '`action` sends a form'),
                (head, '<meta http-equiv="refresh" content="0">' + head, 'meta http-equiv'),
                ('<h1>', '<h1 onclick="x()">', 'event attribute'),
                (body, '<img src="https://example.com/a.png">' + body, '`src` loads'),
                (body, '<a href="//example.com/">x</a>' + body, 'loads from outside'),
                (head, '<style>@import "a.css";</style>' + head, '@import'),
                (head, '<style>p { background: url(a.png); }</style>' + head, 'url()'),
                ('<h1>', '<h1 style="color: #ff0000">', 'raw colour'),
                ('<h1>', '<h1 style="color: red">', 'raw colour'),
                (head, '<style>p { background: rgb(0 0 0); }</style>' + head, 'raw colour'),
                (body, '<svg><path fill="#000"/></svg>' + body, 'raw colour in the attribute `fill`'),
                ('<h1>', '<h1 style="margin: 12px">', 'raw size'),
                (body, '<img width="20" src="data:,">' + body, 'raw size in the attribute `width`'),
                ('<h1>', '<h1 style="font-family: Arial">', 'raw font'),
                (head, '<style>p { font-weight: 700; }</style>' + head, 'raw font'),
                (body, '<font face="x">y</font>' + body, '<font> is not allowed'),
                ('data-state="error"', 'data-state="broken"', 'data-state="error"'),
                ('<a href="#empty">Empty</a>', '', 'no link leads to the state #empty'),
                ('id="theme-dark"', 'id="theme-night"', 'theme-dark'),
                ('href="#loading">Try again', 'href="#nowhere">Try again', 'dead link'),
                ('href="#loading">Try again', 'href="#">Try again', 'dead link'),
                ('href="#loading">Try again', 'href="javascript:void(0)">Try again', 'dead link'),
                ('href="#loading">Try again', 'href="gone.html">Try again', 'leads out of the page'),
                ('href="#loading">Try again', 'href="direction-b.html#empty">Try again', 'leads out of the page'),
                ('id="theme-auto"', 'id="theme-light"', 'used twice')):
            with self.subTest(new=new, want=want):
                self.assertIn(old, good)
                self.put(page, good.replace(old, new, 1))
                out = self.problems()
                self.assertIn(want, out)
                self.assertRegex(out, rf'{page}:\d+: ')

    def test_what_is_allowed(self):
        self.draw()
        page = f'{FOLDER}/direction-a.html'
        self.put(page, self.text(page).replace(
            '</head>', '<style>/* #fff 4px */ #add { margin: 0 0px; width: 50%; color: var(--ink-text); font: inherit; }\n'
            '@media (max-width: 480px) { .x { padding: var(--ink-space-2); } }</style></head>').replace(
            '</body>', '<svg><path fill="currentColor" stroke="none" filter="url(#f)" clip-path="url(\'#c\')"/></svg></body>'))
        self.assertEqual(self.ok('check'), '0 problem(s)\n')

    def test_the_folder_and_the_readme(self):
        self.draw()
        page, kit = f'{FOLDER}/direction-b.html', f'{FOLDER}/vendor/ink/kit.css'
        for path, text, want in (
                ('app/main.py', 'print(2)\n', 'changed outside docs/design/'),
                ('new.txt', 'x\n', 'changed outside docs/design/'),
                (kit, self.text(kit) + 'a {}\n', 'differs from what'),
                (f'{FOLDER}/vendor/ink/more.css', '', 'is not a file `start` writes'),
                (page, self.text(f'{FOLDER}/direction-a.html'), 'same tags and classes'),
                (f'{FOLDER}/direction-c.html', self.text(page), 'does not name this direction'),
                (f'{FOLDER}/README.md', README.replace('For: A quick look in the morning.\n', ''), 'no `For:`'),
                (f'{FOLDER}/README.md', README.replace('Differs: One list, oldest first.\n', ''), 'no `Differs:`'),
                (f'{FOLDER}/README.md', README.replace('Today list', '<name>'), 'placeholder'),
                (f'{FOLDER}/README.md', README + '\n## C: Third\nFor: x.\nDiffers: y.\n', 'has no file'),
                (f'{FOLDER}/README.md', README.split('## B')[0], 'fewer than two')):
            with self.subTest(path=path, want=want):
                old = self.text(path) if (self.root / path).is_file() else None
                self.put(path, text)
                self.assertIn(want, self.problems())
                if old is None:
                    (self.root / path).unlink()
                else:
                    self.put(path, old)
        self.ok('check')

    def test_a_ticket_with_no_screen(self):
        self.put(TICKET, BODY.replace('today.', 'none.'))
        self.ok('start', '--job', TICKET)
        self.put(f'{FOLDER}/README.md', '# Mockups for ticket 12: Watering today\n\nNo screens: a script only.\n')
        self.ok('check')
        self.assertEqual(self.ok('options'), 'continue\nstop\n')
        self.assertIn('no screen', self.ok('show', '--job', TICKET))
        before = self.text(TICKET)
        self.ok('record', '--job', TICKET, '--answer', 'continue')
        self.assertEqual(self.text(TICKET), before)
        for said in ('none — a script only.', 'none – a script only.', 'none - a script only.'):
            with self.subTest(said=said):
                self.put(TICKET, BODY.replace('today.', said))
                self.ok('start', '--job', TICKET)  # a ticket edited after start is a change outside docs/design/
                self.ok('check')
        self.put(TICKET, BODY)
        self.ok('start', '--job', TICKET)
        self.assertIn('Screens: none', self.problems())


class Build(Case):
    def test_it_writes_self_contained_copies_the_gate_passes(self):
        self.draw()
        printed = self.ok('build', '--job', TICKET).split()
        self.assertEqual(printed, [f'{FOLDER}/dist/direction-a.html', f'{FOLDER}/dist/direction-b.html'])
        copy = self.text(printed[0])
        self.assertNotIn('<link', copy)
        self.assertIn('--ink-accent:', copy)
        self.assertIn('.mk-states', copy)
        self.assertEqual(self.ok('check'), '0 problem(s)\n')
        sys.path.insert(0, str(SCRIPT.parent))
        import atelier
        self.assertEqual(atelier.review(str(self.root), 'HEAD', ticket=TICKET)['findings'], [])

    def test_a_copy_that_is_not_what_build_makes_fails_the_check(self):
        self.draw()
        self.ok('build', '--job', TICKET)
        self.put(f'{FOLDER}/dist/direction-a.html', '<p style="color: #fff">x</p>')
        self.assertIn(f'{FOLDER}/dist/direction-a.html:1: is not what `build` makes', self.problems())
        self.ok('build', '--job', TICKET)
        self.put(f'{FOLDER}/dist/extra.html', 'x')
        self.assertIn(f'{FOLDER}/dist/extra.html:1:', self.problems())


class Choose(Case):
    def test_options_and_the_question(self):
        self.draw()
        self.assertEqual(self.ok('options', '--job', TICKET), 'A\nB\n')
        out = self.ok('show', '--job', TICKET)
        for want in ('Ticket 12: Watering today', 'A: Today list', 'B: Rooms', f'{FOLDER}/dist/direction-a.html',
                     f'{FOLDER}/dist/direction-b.html', 'A quick look in the morning.', 'Cards grouped by room.',
                     'Light/Dark', 'Answer A or B, or stop'):
            self.assertIn(want, out)

    def test_record_writes_the_two_lines_and_replaces_them(self):
        self.draw()
        self.ok('record', '--job', TICKET, '--answer', 'b')
        lines = f'**Chosen:** B, Rooms (`{FOLDER}/direction-b.html`)\nWhy: Someone watering room by room.\n'
        want = BODY.replace('all sizes.\n', 'all sizes.\n\n' + lines)
        self.assertEqual(self.text(TICKET), want)
        self.ok('record', '--job', TICKET, '--answer', 'B')
        self.assertEqual(self.text(TICKET), want)
        self.ok('record', '--job', TICKET, '--answer', 'A', '--why', 'It is\n## shorter.')
        self.assertEqual(self.text(TICKET), BODY.replace(
            'all sizes.\n', f'all sizes.\n\n**Chosen:** A, Today list (`{FOLDER}/direction-a.html`)\n'
            'Why: It is ## shorter.\n'))

    def test_record_refuses_and_writes_nothing(self):
        self.draw()
        for ticket, answer in ((BODY, 'C'), (BODY, 'continue'), (BODY, ''), (BODY.replace('## Design', '## Plan'), 'A'),
                               (BODY + '\n## Design\n\nAgain.\n', 'A')):
            with self.subTest(answer=answer, ticket=ticket[-30:]):
                self.put(TICKET, ticket)
                self.assertEqual(self.run_it('record', '--job', TICKET, '--answer', answer)[0], 1)
                self.assertEqual(self.text(TICKET), ticket)


class DesignSnapshot(Case):
    """atelier.py design-check in a flow: tickets the design step did not change are not judged."""

    def script(self, *args):
        done = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'atelier.py'), *args], cwd=self.root, env=ENV,
                              capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout + done.stderr

    def test_only_the_job_and_what_the_run_changed_are_judged(self):
        job, other = 'docs/queue/tickets/13.md', 'docs/queue/tickets/14.md'
        plain = '---\nnumber: 13\n---\n\n## Acceptance criteria\n\n- x\n'
        self.put(job, plain)
        self.put(other, plain)
        self.put(TICKET, BODY.replace('title: "Watering today"', 'title: "Renamed by another step"'))
        self.assertEqual(self.script('design-snapshot', '--job', job)[0], 0)
        self.assertEqual(self.script('design-check')[0], 1)  # the job still has no design
        self.put(job, plain + BODY[BODY.index('\n## Design'):BODY.index('## Notes')])
        self.assertEqual(self.script('design-check'), (0, '0 problem(s)\n'))
        self.put(other, plain + 'changed by the run\n')
        self.assertIn('14.md: no `## Design` section', self.script('design-check')[1])
        self.put(other, plain)
        self.put(TICKET, self.text(TICKET).replace('See what needs water.', 'Something else.'))
        self.assertIn('something outside `## Design` changed', self.script('design-check')[1])


if __name__ == '__main__':
    unittest.main()
