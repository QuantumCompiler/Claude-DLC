import json
from pathlib import Path

from support import DataDirCase, commit, git, make_repo, write

from counsel_core import findings, routines, runs, search


class SearchTest(DataDirCase):
    def setUp(self):
        super().setUp()
        repo = make_repo(self.tmp / 'shop')
        write(repo, 'a.py', 'one\n')
        commit(repo, 'base')
        git(repo, 'checkout', '-q', '-b', 'feature/cart')
        write(repo, 'a.py', 'one\ntwo\n')
        commit(repo, 'two')
        r = runs.start(repo, mode='self', target=None, routine='default', base=None)
        d = Path(r['run_dir'])
        (d / 'findings' / 'bugs.json').write_text(json.dumps({'findings': [
            {'level': 'critical', 'title': 'Cart total drops cents', 'file': 'a.py', 'start_line': 2, 'end_line': 2,
             'blurb': 'Each line is rounded before the websocket sends it.', 'confidence': 'high'}]}))
        findings.check(d, routines.load('default')['min_level'])
        runs.set_phase(r['run_id'], 'done')
        self.run_id = r['run_id']

    def kinds(self, q, scope='all'):
        return [(x['kind'], x['title']) for x in search.search(q, scope)['results']]

    def test_finds_reviews_and_their_findings_with_links(self):
        res = search.search('cart')['results']
        self.assertEqual(sorted(x['kind'] for x in res), ['finding', 'review'])
        f = next(x for x in res if x['kind'] == 'finding')
        self.assertEqual(f['href'], f"#/reviews/{self.run_id}/finding/{f['href'].rsplit('/', 1)[1]}")
        self.assertIn(('review', 'feature/cart'), self.kinds('cart'))

    def test_every_word_must_match_and_body_text_counts(self):
        hit = search.search('websocket rounded')['results']
        self.assertEqual([x['title'] for x in hit], ['Cart total drops cents'])
        self.assertIn('websocket', hit[0]['snippet'])
        self.assertEqual(self.kinds('websocket nothere'), [])
        self.assertEqual(search.search('   ')['results'], [])

    def test_finds_routines_and_skills_by_their_text(self):
        self.assertIn(('skill', 'security'), self.kinds('timing', 'routines'))
        self.assertIn(('routine', 'default'), self.kinds('default', 'routines'))
        self.assertNotIn('finding', [k for k, _ in self.kinds('cart', 'routines')])
        self.assertNotIn('skill', [k for k, _ in self.kinds('timing', 'reviews')])

    def test_a_routine_matches_what_its_row_shows(self):
        for q in ('hunter picks', 'from low', 'store', 'default', 'missing-tests'):
            self.assertIn(('routine', 'default'), self.kinds(q, 'routines'), q)
        self.assertNotIn(('routine', 'default'), self.kinds('all run', 'routines'))  # the default routine's hunter picks

    def test_refuses_an_unknown_scope(self):
        with self.assertRaisesRegex(ValueError, 'scope'):
            search.search('x', 'everything')
