"""Cancelled tickets and releases: counted and named apart, never as closed or open work, and nothing at all when there
are none. Temporary folders only; no network."""
import json, pathlib, re, subprocess, sys, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_files_source as T
from test_files_source import ticket, write_queue
from test_releases import ReleaseBase, pg

RELS = '# Releases\n' + ''.join(f'\n## {v}\nstate: {s}\n\n{w}\n' for v, s, w in (
    ('v1.0.0', 'shipped', 'Foundations.'), ('v1.1.0', 'current', 'Search.'), ('v1.2.0', 'cancelled', 'Pentest.'),
    ('v1.3.0', 'current', 'Dropped.'), ('Maintenance', 'current', 'Upkeep.')))
DROP = {'state': 'cancelled', 'closed': '2026-02-01'}
DONE = {'state': 'closed', 'closed': '2026-02-01'}
TICKETS = {
    1: ticket(1, 'Index', release='v1.0.0', **DONE),
    2: ticket(2, 'Old idea', release='v1.0.0', **DROP),
    3: ticket(3, 'Query box', release='v1.1.0', **DONE),
    4: ticket(4, 'Ranking', release='v1.1.0', flags='[in-progress]'),
    5: ticket(5, 'Filters', release='v1.1.0', **DROP),
    6: ticket(6, 'Attack', release='v1.2.0'),                      # open, in a cancelled release
    7: ticket(7, 'Report', release='v1.2.0', **DONE),
    8: ticket(8, 'Nothing left', release='v1.3.0', **DROP),
    9: ticket(9, 'Tidy', release='Maintenance', **DROP),
}


class CancelledTests(ReleaseBase):
    def built(self):
        r, h, out = self.build(TICKETS, releases=RELS)
        return r, h, out, json.loads((out / 'tickets' / 'built-files.json').read_text())['summary']

    def test_totals_leave_cancelled_tickets_out(self):
        r, h, _, s = self.built()
        self.assertEqual((s['closed'], s['total'], s['cancelled']), (2, 3, 6))
        self.assertIn('3 tickets, 2 closed, 6 cancelled', r.stdout)
        home = pg(h, 'home')
        self.assertIn('2<small> of 3</small>', home)
        self.assertIn('1 of 2 closed · 1 cancelled', home)              # the release being built
        self.assertRegex(home, r'<span class="sn">v1\.0\.0</span>.*?<span class="sc">1 of 1 · 1 cancelled</span>')

    def test_rows_pages_and_section_counts(self):
        _, h, _, _ = self.built()
        self.assertIn('<span class="rn">1/2 · 1 cancelled</span>', pg(h, 'current'))
        self.assertIn('>1 closed · 1 cancelled<', pg(h, 'completed'))
        self.assertIn('<span class="cnt">2 finished · 1 cancelled</span>', pg(h, 'completed'))
        self.assertIn('>1 of 2 closed · 1 cancelled<', pg(h, 'release-v1-1-0'))

    def test_a_cancelled_ticket_is_labelled_on_its_release_page(self):
        _, h, out, _ = self.built()
        board = pg(h, 'release-v1-1-0')
        self.assertRegex(board, r'Cancelled<span class="bn">1</span></h3><a class="kc cancelled" id="issue-5".*?<span class="kw">Cancelled</span>')
        self.assertRegex(board, r'Closed<span class="bn">1</span>')
        beside = json.loads((out / 'tickets' / 'v1-1-0.json').read_text(encoding='utf-8'))['list']     # the list beside a ticket
        self.assertIn('Closed · 1', beside); self.assertIn('Cancelled · 1', beside)
        entry = {e['k']: e for e in json.loads((out / 'tickets' / 'search.json').read_text(encoding='utf-8'))}['#6']
        self.assertEqual((entry['s'], entry['w']), ('cancelled', 'Cancelled'))

    def test_cancelled_releases_have_their_own_place(self):
        _, h, _, _ = self.built()
        place = pg(h, 'cancelled'); done = pg(h, 'completed')
        for v in ('v1-2-0', 'v1-3-0'):                                   # by releases.md, and by its tickets
            self.assertIn(f'href="#cancelled-{v}"', place); self.assertNotIn(v, done)
            self.assertNotIn(f'id="release-{v}"', h); self.assertNotIn(f'id="completed-{v}"', h)
        home = pg(h, 'home')
        self.assertIn('1 releases shipped', home)
        path = home[home.find('class="path"'):]
        self.assertNotIn('v1.2.0', path); self.assertNotIn('v1.3.0', path)
        self.assertIn('href="#cancelled"', home)
        self.assertIn('id="issue-6"', pg(h, 'cancelled-v1-2-0'))
        self.assertIn('<span class="cnt">2 cancelled</span>', pg(h, 'cancelled-v1-2-0'))

    def test_maintenance(self):
        _, h, _, _ = self.built()
        self.assertIn('id="issue-9"', pg(h, 'maintenance-cancelled'))
        self.assertIn('open, 0 closed · 1 cancelled', pg(h, 'maintenance'))

    def test_the_queue_offers_nothing_of_a_cancelled_release(self):
        root = self.queue(TICKETS, RELS)
        cfg = str(self.write_config())
        run = lambda *a: subprocess.run([sys.executable, str(T.ATLAS), *a, '--config', cfg, '--root', str(root)],
                                        capture_output=True, text=True)
        r = run('queue', 'next')
        self.assertEqual(r.returncode, 0, r.stderr); self.assertNotIn('#6', r.stdout)
        r = run('check')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, '3 tickets, 6 cancelled, 0 problems'))

    def test_the_library_row(self):
        root = self.queue(TICKETS, RELS)
        self.cfg.update(out='atlas', artifact={'url': 'https://claude.ai/artifact/abc'})
        cfg = str(self.write_config())
        for cmd in ('build', 'entry'):
            r = subprocess.run([sys.executable, str(T.ATLAS), cmd, '--config', cfg, '--root', str(root)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        data = json.loads(r.stdout)['data']
        self.assertEqual((data['closed'], data['total'], data['cancelled']), (2, 3, 6))


class NothingCancelledTests(ReleaseBase):
    def test_no_trace_of_cancelling(self):
        tickets = {1: ticket(1, release='v1.0.0', **DONE), 2: ticket(2, release='v1.1.0', flags='[in-progress]'),
                   3: ticket(3, release='v1.1.0', **DONE)}
        rels = RELS.replace('state: cancelled', 'state: current')
        r, h, out = self.build(tickets, releases=rels)
        # the page's script and stylesheet are every project's; the search box has its own "cancel" pseudo-element
        body = re.sub(r'<style>.*?</style>|<script>.*?</script>', '', h, flags=re.S)
        data = ''.join(p.read_text(encoding='utf-8') for p in (out / 'tickets').glob('*.json'))
        for text in (body, data, r.stdout): self.assertNotIn('cancel', text.lower())
        s = json.loads((out / 'tickets' / 'built-files.json').read_text())['summary']
        self.assertEqual(s, {'closed': 2, 'total': 3, 'building': 'v1.1.0', 'needs_you': 0})
        self.assertIn('2<small> of 3</small>', pg(h, 'home'))
        self.assertIn('<span class="rn">1/2</span>', pg(h, 'current'))


if __name__ == '__main__':
    unittest.main()
