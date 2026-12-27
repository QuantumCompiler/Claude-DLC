"""page_data.py: the data behind Atelier's own page."""
import json, os, pathlib, sys, tempfile, unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / 'scripts'))
import page_data, reports, usability  # noqa: E402

TICKET = '---\nnumber: 41\ntitle: "A screen"\n---\n\nText.\n\n## Design\n\n- **Screens:** one.\n'
CHOSEN = '\n**Chosen:** B, Cards (`docs/design/41/direction-b.html`)\nWhy: easier to scan\n'
README = ('# Mockups for ticket 41: A screen\n\n## A: List\nFor: a long queue\nDiffers: rows\n\n'
          '## B: Cards\nFor: a short queue\nDiffers: cards\n')
PAGE = '<!doctype html><link rel="stylesheet" href="vendor/ink/kit.css"><p>hi</p>'
FLOWS = ('# Flows: ticket-41\n\n## Sources\n- a.md\n\n## Who\nNo user data.\n\n## Journeys\n### One\n1. Open.\n\n'
         '## Screen map\n- Home\n\n## States\n### Home\n- Empty: none\n')
FINDING = {'level': 'low', 'title': 'T', 'file': 'a.md', 'start_line': 1, 'end_line': 1, 'blurb': 'B', 'fix': 'F'}


def tree(folder):
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(folder.rglob('*')) if p.is_file()}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name).resolve()
        self.root, self.data = self.tmp / 'project', self.tmp / 'data'
        self.root.mkdir()
        self.data.mkdir()

    def write(self, rel, text, base=None):
        path = (base or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        return path

    def link(self, rel, target):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, path)

    def mockups(self, ticket=TICKET, readme=README, files=('a', 'b')):
        self.write('docs/queue/tickets/41.md', ticket)
        self.write('docs/design/41/README.md', readme)
        for letter in files:
            self.write(f'docs/design/41/direction-{letter}.html', PAGE)

    def flow(self, run_id='f1', status='paused', ticket='41', project=None, raw=None):
        state = {'run_id': run_id, 'project': str(project or self.root), 'status': status,
                 'started': '2026-01-01T00:00:00Z',
                 'question': {'path': 'choose', 'options': ['A', 'B'], 'text':
                              f'Ticket {ticket}: A screen\nWhich direction should this screen take? Each is a page.'}}
        self.write(f'flows/{run_id}/state.json', json.dumps(state) if raw is None else raw, self.data)

    def run_record(self, run_id, status, started='2026-01-02T00:00:00Z', result=None, usable=True, raw=None):
        pack = 'atelier:usability-review' if usable else 'atelier:ui-review'
        inp = ({'root': str(self.root), 'files': ['a.md'], 'name': 'sign-in'} if usable
               else {'repo': str(self.root), 'base': 'HEAD', 'ticket': 'docs/queue/tickets/41.md'})
        state = {'run_id': run_id, 'pack': pack, 'project': None, 'status': status, 'started': started,
                 'error': None, 'result': result}
        self.write(f'runs/{run_id}/state.json', json.dumps(state) if raw is None else raw, self.data)
        self.write(f'runs/{run_id}/input.json', json.dumps(inp), self.data)

    def listing(self):
        out = page_data.listing(self.root, data=self.data)
        json.dumps(out)
        return out

    def item(self, kind, ident):
        return page_data.item(self.root, kind, ident, data=self.data)

    def design(self):
        return self.listing()['designs'][0]


class Designs(Base):
    def test_not_chosen_and_the_item(self):
        self.mockups()
        row = self.design()
        self.assertEqual((row['id'], row['title'], row['choice']['state'], row['recordable']),
                         ('41', 'A screen', 'not-chosen', True))
        self.assertEqual([(d['letter'], d['name'], d['for'], d['exists']) for d in row['directions']],
                         [('A', 'List', 'a long queue', True), ('B', 'Cards', 'a short queue', True)])
        one = self.item('design', '41')
        self.assertIn('**Screens:**', one['section'])
        html = one['directions'][0]['html']
        self.assertIn('<style>', html)
        self.assertNotIn('<link', html)
        self.assertIsNone(self.item('design', '../41'))

    def test_waiting_then_chosen(self):
        self.mockups()
        self.flow()
        self.flow('other', project=self.tmp)
        choice = self.design()['choice']
        self.assertEqual((choice['state'], choice['run_id']), ('waiting', 'f1'))
        self.flow(status='pass')
        self.write('docs/queue/tickets/41.md', TICKET + CHOSEN)
        choice = self.design()['choice']
        self.assertEqual((choice['state'], choice['letter'], choice['name'], choice['why']),
                         ('chosen', 'B', 'Cards', 'easier to scan'))

    def test_unreadable_flow_record_means_waiting_cannot_be_told(self):
        self.mockups()
        self.flow(raw='{')
        out = self.listing()
        self.assertEqual(out['designs'][0]['choice']['state'], 'unknown')
        self.assertFalse(out['records']['complete'])

    def test_direction_without_a_file(self):
        self.mockups(files=('a',))
        row = self.design()
        self.assertEqual([d['exists'] for d in row['directions']], [True, False])
        self.assertFalse(row['recordable'])
        self.assertIsNone(self.item('design', '41')['directions'][1]['html'])

    def test_folder_without_a_ticket_and_design_without_folder(self):
        self.write('docs/design/settings-job/README.md', README)
        self.write('docs/queue/tickets/2.md', '# Two\n\n## Design\n\nScreens: none\n')
        self.write('docs/queue/tickets/3.md', '# Three\n')
        rows = {r['id']: r for r in self.listing()['designs']}
        self.assertEqual(sorted(rows), ['2', 'settings-job'])
        self.assertEqual(rows['2']['choice']['state'], 'no-screens')
        self.assertIsNone(rows['settings-job']['ticket'])

    def test_queue_from_the_atlas_config(self):
        self.write('.claude/charter/atlas.json', json.dumps({'source': {'kind': 'files', 'dir': 'work'}}))
        self.write('work/tickets/7.md', '# Seven\n\n## Design\n\nText.\n')
        self.assertEqual(self.design()['ticket'], 'work/tickets/7.md')

    def test_bad_files(self):
        self.mockups(readme='nothing here\n')
        self.write('docs/queue/tickets/5.md', b'\xff\xfe')
        rows = {r['id']: r for r in self.listing()['designs']}
        self.assertIn('does not follow the format', rows['41']['error'])
        self.assertIn('not UTF-8', rows['5']['error'])
        self.assertEqual(rows['5']['choice']['state'], 'unknown')

    def test_links_that_lead_out_are_refused(self):
        outside = self.write('secret.md', '# Secret\n\n## Design\n\nsecret\n', self.tmp)
        self.mockups(files=('a',))
        self.link('docs/design/41/direction-b.html', outside)
        self.link('docs/queue/tickets/9.md', outside)
        self.link('docs/design/flows/x.md', outside)
        self.link('docs/design/reviews', self.tmp)
        out = self.listing()
        self.assertNotIn('secret\\n', json.dumps(out))
        rows = {r['id']: r for r in out['designs']}
        self.assertIn('leads out', rows['9']['error'])
        self.assertIn('leads out', rows['41']['directions'][1]['error'])
        self.assertIn('leads out', out['flows'][0]['error'])
        self.assertEqual(out['usability'], [])
        self.assertTrue(any('leads out' in p for p in out['problems']))
        self.assertIsNone(self.item('flow', 'x')['text'])
        self.assertIsNone(self.item('design', '41')['directions'][1]['html'])


class Documents(Base):
    def test_missing_folders(self):
        out = self.listing()
        self.assertEqual((out['designs'], out['flows'], out['usability'], out['drift'], out['problems']),
                         ([], [], [], [], []))

    def test_flows(self):
        self.write('docs/design/flows/ticket-41.md', FLOWS)
        self.write('docs/design/flows/loose.md', 'just words\n')
        rows = {r['id']: r for r in self.listing()['flows']}
        self.assertEqual(rows['ticket-41']['parsed']['sections'][0], {'heading': 'Sources', 'text': '- a.md'})
        self.assertIsNone(rows['loose']['parsed'])
        self.assertEqual(self.item('flow', 'loose')['text'], 'just words\n')

    def summary(self, findings):
        counts = {x: sum(f['level'] == x for f in findings) for x in usability.LEVELS}
        self.write('docs/design/reviews/sign-in.md', usability.summary('sign-in', ['a.md'], findings, counts, 0))

    def review(self):
        return self.listing()['usability'][0]['result']

    def test_usability_file(self):
        self.summary([FINDING])
        self.assertEqual((self.review()['state'], self.review()['label']), ('reviewed', '1 low'))
        self.summary([])
        self.assertEqual(self.review()['label'], 'No findings')
        self.write('docs/design/reviews/sign-in.md', 'other\n')
        self.assertEqual(self.review()['state'], 'unknown')

    def test_a_newer_unfinished_run_hides_the_older_file(self):
        self.summary([])
        for status in ('running', 'fail', 'stopped'):
            self.run_record('r1', status)
            self.assertIn(self.review()['state'], ('running', 'unfinished'))

    def test_unreadable_run_records_show_nothing_as_passed(self):
        self.summary([])
        self.run_record('u1', 'pass', result={'findings': []}, usable=False)
        self.write('runs/broken/state.json', '{', self.data)
        out = self.listing()
        self.assertEqual(out['usability'][0]['result']['state'], 'unknown')
        self.assertEqual(out['ui_reviews']['runs'][0]['result']['state'], 'unknown')

    def test_folders_without_a_record_do_not_block_a_pass(self):
        self.summary([])
        self.run_record('u1', 'pass', result={'findings': []}, usable=False)
        self.write('runs/20260101T000000Z-on-abc/20260101T000000Z-on-abc.json', '{}', self.data)
        (self.data / 'runs' / 'empty').mkdir()
        (self.data / 'flows' / 'empty').mkdir(parents=True)
        out = self.listing()
        self.assertEqual(out['usability'][0]['result']['state'], 'reviewed')
        self.assertEqual(out['ui_reviews']['runs'][0]['result']['state'], 'reviewed')
        self.assertEqual((out['records']['complete'], out['records']['note']), (True, None))

    def test_no_records_folder_shows_nothing_as_passed(self):
        self.summary([])
        out = page_data.listing(self.root, data=self.tmp / 'none')
        self.assertEqual(out['usability'][0]['result']['state'], 'unknown')
        self.assertFalse(out['records']['available'])

    def test_design_reviews(self):
        self.run_record('u1', 'pass', result={'findings': [{**FINDING, 'level': 'medium'}]}, usable=False)
        self.run_record('u2', 'pass', '2026-01-03T00:00:00Z', {}, usable=False)
        self.run_record('u3', 'pass', '2026-01-04T00:00:00Z', usable=False, raw='{')
        runs = self.listing()['ui_reviews']['runs']
        states = {r['id']: r['result']['state'] for r in runs}
        self.assertEqual(states, {'u1': 'reviewed', 'u2': 'unfinished', 'u3': 'unfinished'})
        self.assertEqual(self.item('ui-review', 'u1')['ticket'], '41')

    def drift(self, date, findings=(), scanned=2, skipped=None):
        counts = {x: sum(f['level'] == x for f in findings) for x in usability.LEVELS}
        text = reports.report('Ink drift', date, 'Nothing to scan: no UI files.', list(findings), counts, scanned,
                              skipped or {})
        self.write(f'docs/design/drift/{date}.md', text)

    def test_drift(self):
        found = {'level': 'medium', 'title': 'raw colour', 'file': 'app/a.css', 'start_line': 3, 'fix': 'Use a token.'}
        self.drift('2026-01-01')
        self.drift('2026-01-02', [found])
        self.drift('2026-01-03', skipped={'app/b.css': 'a link'})
        self.drift('2026-01-04', scanned=0, skipped={'app/b.css': 'a link'})
        self.drift('2026-01-05', scanned=0)
        self.write('docs/design/drift/2026-01-06.md', 'No findings\n')
        rows = self.listing()['drift']
        self.assertEqual([r['state'] for r in rows],
                         ['unreadable', 'nothing', 'nothing', 'partial', 'findings', 'clean'])
        self.assertEqual(rows[4]['findings'][0]['line'], 3)

    def test_nothing_is_written(self):
        self.mockups()
        self.flow()
        self.summary([])
        before = tree(self.tmp)
        self.listing()
        self.item('design', '41')
        self.assertEqual(tree(self.tmp), before)


if __name__ == '__main__':
    unittest.main()
