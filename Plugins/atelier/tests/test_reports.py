import datetime, json, pathlib, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'reports.py'
sys.path.insert(0, str(ROOT.parent / 'orchestra' / 'scripts'))
sys.path.insert(0, str(ROOT / 'scripts'))

import reports  # noqa: E402

TODAY = datetime.date.today().isoformat()
INDEX = """export { Button, IconButton, type ButtonProps } from './components/Button'
export { Table, type Column } from './components/Table'
export { TextField, Toggle } from './components/Field'
export { formatUsd } from './format'
export type { Theme } from './theme'
"""


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = pathlib.Path(tmp.name).resolve()
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())

    def files(self):
        return {p.relative_to(self.repo).as_posix(): p.read_bytes() for p in self.repo.rglob('*')
                if p.is_file() and '.git' not in p.relative_to(self.repo).parts}

    def step(self, kind):
        return subprocess.run([sys.executable, str(SCRIPT), kind], input=json.dumps({'input': {'repo': str(self.repo)}}),
                              capture_output=True, text=True, timeout=120)

    def result(self, kind):
        done = self.step(kind)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)['result']

    def found(self, kind):
        return {(f['file'], f['start_line'], f['title']) for f in self.result(kind)['findings']}

    def report(self, folder):
        return (self.repo / 'docs' / 'design' / folder / f'{TODAY}.md').read_text()


class InkDriftTests(Project):
    def test_raw_colours_and_fonts_by_line(self):
        self.write('app/a.css', 'a {\n  color: #fff;\n  background: oklch(0.5 0.1 20);\n  font-family: Arial;\n}\n'
                                'b { font-family: var(--ink-font-ui); }\nc { font-family: inherit; }\n#add:hover { gap: 0 }\n')
        self.assertEqual(self.found('ink-drift'), {('app/a.css', 2, 'raw colour'), ('app/a.css', 3, 'raw colour'),
                                                   ('app/a.css', 4, 'raw font')})

    def test_raw_sizes_in_css_style_strings_and_style_objects(self):
        self.write('app/a.css', '@media (max-width: 720px) {\n  a { margin: 0 0px; }\n}\nb { padding: 1.5rem; }\n')
        self.write('app/b.tsx', 'const A = () => <div style={{\n  width: 36,\n  flex: 1, opacity: 0.5, zIndex: 2,\n'
                                '  lineHeight: 1.4, order: 3, margin: 0,\n  border: \'1px solid\',\n'
                                '  height: open ? 200 : 0,\n}} />\nconst s = "gap: 4pt"\nconst data = { width: 5 }\n')
        self.write('app/c.html', '<p style="margin: 2em">x</p>\n')
        self.assertEqual(self.found('ink-drift'), {
            ('app/a.css', 4, 'raw size'), ('app/b.tsx', 2, 'raw size'), ('app/b.tsx', 5, 'raw size'),
            ('app/b.tsx', 6, 'raw size'), ('app/b.tsx', 8, 'raw size'), ('app/c.html', 1, 'raw size')})

    def test_comments_are_not_scanned(self):
        self.write('app/a.tsx', '// #fff\n/* width: 3px\n   <button> */\nconst A = () => <p>{/* #000 */}</p>\n'
                                'const u = "http://x" // rgb(0,0,0)\n')
        self.write('app/b.html', '<!-- <p style="color: #fff"> -->\n<style>/* a { color: #000; } */</style>\n')
        self.assertEqual(self.found('ink-drift'), set())

    def test_one_line_is_listed_once_per_kind(self):
        self.write('app/a.css', 'a { color: #fff; border-color: #000; margin: 1px 2px; }\n')
        result = self.result('ink-drift')
        self.assertEqual(sorted(f['title'] for f in result['findings']), ['raw colour', 'raw size'])
        self.assertEqual(result['counts'], {'critical': 0, 'medium': 1, 'low': 1})

    def test_hand_rolled_parts_ink_has_in_app_files_only(self):
        jsx = ('<button onClick={() => a > b} />\n<input type="file" />\n<input type="hidden" /><input type="range" />\n'
               '<input\n  type="checkbox" />\n<dialog />\n<p>{"<table>"}</p>\n')
        self.write('app/a.tsx', jsx)
        self.write('Ink/react/src/b.tsx', jsx)
        self.write('Ink/react/src/index.ts', INDEX)
        result = self.result('ink-drift')
        self.assertEqual({(f['file'], f['start_line'], f['title'], f['level']) for f in result['findings']},
                         {('app/a.tsx', 1, 'may be hand-rolled: <button>', 'low'),
                          ('app/a.tsx', 4, 'may be hand-rolled: <input>', 'low')})
        self.assertIn('Toggle', result['findings'][1]['blurb'])

    def test_the_vendored_index_is_read_without_ink(self):
        self.write('plug/app/vendor/ink/react/index.ts', INDEX)
        self.write('plug/app/src/a.tsx', '<table />\n')
        self.assertEqual(self.found('ink-drift'), {('plug/app/src/a.tsx', 1, 'may be hand-rolled: <table>')})

    def test_what_is_skipped(self):
        for rel in ('src/a.css', 'app/node_modules/a.css', 'app/vendor/a.css', 'app/dist/a.css', 'app/build/a.css',
                    'app/tests/a.css', 'app/fixtures/a.css', 'app/a.test.tsx', 'app/a.spec.ts', 'Ink/tokens/app/a.css',
                    'Ink/brands/app/a.css', 'app/ignored.css'):
            self.write(rel, 'a { color: #fff; }\n')
        self.write('.gitignore', 'ignored.css\n')
        self.assertEqual(self.found('ink-drift'), set())
        self.assertIn('Nothing to scan', self.report('drift'))

    def test_a_file_that_cannot_be_read_is_listed(self):
        self.write('app/a.css', b'\xff\xfe\x00')
        self.write('app/b.css', 'a { gap: 0 }\n')
        self.result('ink-drift')
        report = self.report('drift')
        self.assertIn('## Not scanned', report)
        self.assertIn('`app/a.css`', report)

    def test_only_the_report_changes_and_a_second_run_replaces_it(self):
        self.write('app/a.css', 'a { color: #fff; }\n')
        before = self.files()
        result = self.result('ink-drift')
        out = f'docs/design/drift/{TODAY}.md'
        self.assertEqual(result['outputs'], [out])
        first = self.report('drift')
        self.result('ink-drift')
        after = self.files()
        self.assertEqual(after.pop(out).decode(), first)
        self.assertEqual(after, before)

    def test_a_linked_folder_or_report_is_refused(self):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        (self.repo / 'docs').symlink_to(other.name)
        done = self.step('ink-drift')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('is a link', done.stderr)
        self.assertEqual(list(pathlib.Path(other.name).iterdir()), [])
        (self.repo / 'docs').unlink()
        self.write('app/a.css', 'a {}\n')
        (self.repo / 'docs/design/drift').mkdir(parents=True)
        (self.repo / f'docs/design/drift/{TODAY}.md').symlink_to(self.repo / 'app/a.css')
        self.assertNotEqual(self.step('ink-drift').returncode, 0)
        self.assertEqual((self.repo / 'app/a.css').read_text(), 'a {}\n')


class GalleryCheckTests(Project):
    def ink(self):
        self.write('Ink/react/src/index.ts', INDEX)
        self.write('Ink/tokens/tokens.json', json.dumps(
            {'base': {'space-1': '4px', 'space-2': '8px', 'radius-s': '8px', 'border': '1px'},
             'light': {'text': '#000', 'accent': '#111'}, 'dark': {'text': '#fff', 'accent': '#eee'}}, indent=2))
        self.write('Ink/gallery/src/Gallery.tsx',
                   "import {\n  Button, IconButton, Table, TextField, formatUsd,\n} from '@ink/react'\n"
                   "// <Table /> --ink-border\nconst steps = [1, 2] as const\n"
                   "export const G = () => <Button>{steps.map(n => <i key={n} style={{ width: `var(--ink-space-${n})` }} />)}\n"
                   "  <TextField /> {['text'].map(k => k)} var(--ink-radius-s)</Button>\n")

    def test_exports_without_a_page_and_tokens_without_a_swatch(self):
        self.ink()
        result = self.result('gallery-check')
        self.assertEqual({(f['title'], f['level'], f['file'], f['start_line']) for f in result['findings']}, {
            ('no gallery page: IconButton', 'medium', 'Ink/react/src/index.ts', 1),
            ('no gallery page: Table', 'medium', 'Ink/react/src/index.ts', 2),
            ('no gallery page: Toggle', 'medium', 'Ink/react/src/index.ts', 3),
            ('no gallery page: formatUsd', 'low', 'Ink/react/src/index.ts', 4),
            ('no swatch: border', 'low', 'Ink/tokens/tokens.json', 6),
            ('no swatch: accent', 'low', 'Ink/tokens/tokens.json', 10)})

    def test_only_the_report_changes(self):
        self.ink()
        before = self.files()
        out = self.result('gallery-check')['outputs'][0]
        after = self.files()
        del after[out]
        self.assertEqual((out, after), (f'docs/design/gallery/{TODAY}.md', before))

    def test_nothing_to_check_is_said(self):
        self.assertEqual(self.result('gallery-check')['findings'], [])
        self.assertIn('nothing to check', self.report('gallery'))


class PluginTests(unittest.TestCase):
    def test_orchestra_loads_both_packs(self):
        from orchestra_core import packs
        jobs = json.loads((ROOT / 'persona.json').read_text())['jobs']
        for job in ('ink-drift', 'gallery-check'):
            pack = packs.check_pack(json.loads((ROOT / jobs[job]).read_text()), {'root': ROOT, 'name': 'atelier'},
                                    f'atelier:{job}')
            self.assertEqual(pack['steps'][0]['id'], 'check')

    def test_both_scan_this_repository(self):
        repo = ROOT.parent.parent  # the scans alone: no report is written into the repository
        for scan in (reports.ink_drift, reports.gallery_check):
            findings, scanned, _ = scan(repo)
            self.assertGreater(scanned, 0, scan.__name__)
            self.assertTrue(all(f['level'] in ('medium', 'low') for f in findings))


if __name__ == '__main__':
    unittest.main()
