"""Atlas pages built from Jira and from a roadmap with labelled lines; every ticket here is made up. No network."""
import json, pathlib, re, subprocess, sys, tempfile, unittest

K = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(K / 'scripts/atlas_core'))
import sources

HTML = ('<h2>Aim</h2><p><a href="https://example.test/plan">The plan</a> covers <strong>search</strong>; '
        'see <a href="https://acme.atlassian.net/browse/ACM-1">ACM-1</a> and https://example.test/a/very/long/address.</p>'
        '<ul><li>first point</li></ul>')
MARKDOWN = '## Description\n\n[A link](https://example.test/x) at the start, with <br> kept.\n\n* a point'

def issue(key, summary, kind, description, parent=None):
    fields = {'summary': summary, 'issuetype': {'name': kind}, 'description': description,
              'status': {'name': 'To Do', 'statusCategory': {'key': 'new'}}, 'labels': [], 'issuelinks': []}
    if parent: fields['parent'] = {'key': parent, 'fields': {'summary': '', 'issuetype': {'name': 'Epic'}}}
    return {'key': key, 'fields': fields, 'webUrl': f'https://acme.atlassian.net/browse/{key}'}

def issues(epic_description):
    return [issue('ACM-100', 'v0.1.0', 'Epic', epic_description), issue('ACM-1', 'Build the index', 'Story', 'What it is.', 'ACM-100')]

def build(tmp, result, roadmap=None):
    """The finished build, index.html ('' when none was written)."""
    (tmp / 'docs').mkdir(exist_ok=True)
    if roadmap: (tmp / 'docs/ROADMAP.md').write_text(roadmap, encoding='utf-8')
    (tmp / 'jira.json').write_text(json.dumps(result))
    (tmp / 'atlas.json').write_text(json.dumps({'project': 'Acme', 'goal': 'Find anything.', 'docs': {'dir': 'docs'}, 'source': {'kind': 'jira'}}))
    r = subprocess.run([sys.executable, str(K / 'scripts/atlas_core/build.py'), '--config', str(tmp / 'atlas.json'), '--root', str(tmp),
                        '--out', str(tmp / 'out'), '--tickets', str(tmp / 'jira.json')], capture_output=True, text=True)
    page = tmp / 'out/index.html'
    return r, page.read_text(encoding='utf-8') if page.exists() else ''

def section(page, pid):
    m = re.search(r'<section class="page" id="' + re.escape(pid) + r'".*?(?=<section class="page"|</div>\s*<script)', page, re.S)
    return m.group(0) if m else ''

class Temp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.tmp = pathlib.Path(d.name)

class EpicDescription(Temp):
    def test_html_is_drawn_as_text_with_working_links(self):
        r, page = build(self.tmp, {'issues': {'nodes': issues(HTML)}})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lead = re.search(r'<div class="gdesc">.*?</div>', section(page, 'release-v0-1-0'), re.S).group(0)
        for escaped in ('&lt;p', '&lt;a', '&lt;/', '&lt;ul', '&lt;strong'): self.assertNotIn(escaped, lead)
        self.assertIn('<a href="https://example.test/plan">The plan</a>', lead)
        self.assertIn('<strong>search</strong>', lead)
        self.assertIn('<li>first point</li>', lead)
        self.assertIn('<a href="https://acme.atlassian.net/browse/ACM-1">ACM-1</a>', lead)      # the key inside stays one link
        self.assertIn('<a href="https://example.test/a/very/long/address">https://example.test/a/very/long/address</a>.', lead)

    def test_markdown_is_unchanged(self):
        (self.tmp / 'jira.json').write_text(json.dumps({'issues': issues(MARKDOWN)}))
        model = sources.jira({}, [str(self.tmp / 'jira.json')])
        self.assertEqual(model['groups']['v0.1.0']['description'], MARKDOWN)

SITE = 'https://acme.atlassian.net/browse/'
ON1 = '<a class="ref" href="#issue-acm-1">ACM-1</a>'                  # ACM-1 and ACM-4 are on the page
ON4 = '<a class="ref" href="#issue-acm-4">ACM-4</a>'
OFF9 = f'<a href="{SITE}ACM-9">ACM-9</a>'                            # ACM-9 is not; ACM-100 is the epic
OFF100 = f'<a href="{SITE}ACM-100">ACM-100</a>'
def a(url, words=None): return f'<a href="{url}">{words or url}</a>'

# (markdown written, paragraph drawn)
LINKS = [
    (f'Bare {SITE}ACM-1.', f'Bare {ON1}.'),
    (f'Self [{SITE}ACM-1]({SITE}ACM-1) and [{SITE}ACM-9]({SITE}ACM-9).', f'Self {ON1} and {OFF9}.'),
    (f'Angle <{SITE}ACM-1> <{SITE}ACM-9>', f'Angle {ON1} {OFF9}'),
    (f'Epic {SITE}ACM-100, (see {SITE}ACM-9)?', f'Epic {OFF100}, (see {OFF9})?'),
    (f"The {SITE}ACM-1's and {SITE}ACM-9’s notes", f"The {ON1}'s and {OFF9}’s notes"),
    (f'**{SITE}ACM-1** and **{SITE}ACM-9**', f'<strong>{ON1}</strong> and <strong>{OFF9}</strong>'),
    (f'Range {SITE}ACM-1–{SITE}ACM-4 and {SITE}ACM-1—done', f'Range {ON1}–{ON4} and {ON1}—done'),
    (f'Asked: {SITE}ACM-1? Yes.', f'Asked: {ON1}? Yes.'),
]
# URLs that go on past the key, links with words of their own, and other URLs: all drawn as ordinary links
PLAIN = [(u, a(u)) for u in (f'{SITE}ACM-1?focus=2', f'{SITE}ACM-1#part', f'{SITE}ACM-1/more', f'{SITE}ACM-1a',
                             f'{SITE}ACM-9.json', 'https://example.test/browse/ACM-1')] + [
    (f'[The plan](https://example.test/plan)', a('https://example.test/plan', 'The plan')),
    (f'[this one]({SITE}ACM-1)', a(f'{SITE}ACM-1', 'this one')),
    (f'[{SITE}ACM-1?a=1]({SITE}ACM-1?a=1)', a(f'{SITE}ACM-1?a=1')),
]
TEXT = '\n\n'.join(written for written, _ in LINKS + PLAIN)
INLINE = f'See <a href="{SITE}ACM-1">{SITE}ACM-1</a>, <a href="https://example.test/x">the plan</a>,<br><strong>bold</strong> <b>b</b> <em>em</em> <i>i</i> <code>a &lt; b</code>.'
INLINE_DRAWN = (f'<p>See {ON1}, {a("https://example.test/x", "the plan")}, <strong>bold</strong> <strong>b</strong> '
                '<em>em</em> <em>i</em> <code>a &lt; b</code>.</p>')

class TicketLinks(Temp):
    def drawn(self, epic, body):
        """The release's description, and the ticket bodies of its page."""
        nodes = [issue('ACM-100', 'v0.1.0', 'Epic', epic), issue('ACM-1', 'Build the index', 'Story', body, 'ACM-100'),
                 issue('ACM-4', 'Search it', 'Story', 'What it is.', 'ACM-100')]
        r, page = build(self.tmp, {'issues': nodes})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lead = re.search(r'<div class="gdesc">.*?</div>', section(page, 'release-v0-1-0'), re.S).group(0)
        tickets = json.loads((self.tmp / 'out/tickets/v0-1-0.json').read_text(encoding='utf-8'))['tickets']
        return lead, ''.join(t['main'] for t in tickets.values())

    def test_a_ticket_url_shows_as_its_key_and_other_links_are_unchanged(self):
        lead, body = self.drawn(TEXT, TEXT)
        for written, html in LINKS + PLAIN:
            with self.subTest(written=written):
                self.assertIn(f'<p>{html}</p>', lead)
                self.assertIn(f'<p>{html}</p>', body)

    def test_inline_only_html_is_converted(self):
        lead, body = self.drawn(INLINE, INLINE)
        self.assertIn(INLINE_DRAWN, lead)
        self.assertIn(INLINE_DRAWN, body)

    def test_markdown_that_mentions_a_tag_is_unchanged(self):
        for text in ('Write `<b>x</b>` for bold.', '```\n<a href="https://example.test">x</a>\n```', 'A lone <b> in prose &amp; more.',
                     'The `<p>` tag.', 'One <b>\n\nand </b> another.', 'See <https://example.test/x>.'):
            with self.subTest(text=text): self.assertEqual(sources.html_to_markdown(text), text)

    def test_only_the_paired_tag_is_converted(self):
        self.assertEqual(sources.html_to_markdown('A lone <b> then <b>bold</b>, and `<i>y</i>`.'), 'A lone <b> then **bold**, and `<i>y</i>`.')

class SavedResult(Temp):
    def test_every_shape_is_read(self):
        nodes = issues('About.')
        for result in ({'issues': nodes}, {'issues': {'nodes': nodes}}, {'nodes': nodes}, nodes,
                       {'data': {'issues': nodes}}, {'data': {'issues': {'nodes': nodes}}}):
            (self.tmp / 'jira.json').write_text(json.dumps(result))
            self.assertEqual([t['key'] for t in sources.jira({}, [str(self.tmp / 'jira.json')])['tickets']], ['ACM-1'])

    def test_a_wrapped_result_builds(self):
        r, page = build(self.tmp, {'data': {'issues': {'nodes': issues('About.')}}})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('id="issue-acm-1"', page)

    def test_no_issues_still_stops(self):
        for result in ({'data': {}}, {'data': {'total': 0}}, {'total': 0}):
            (self.tmp / 'jira.json').write_text(json.dumps(result))
            with self.assertRaises(SystemExit) as stop: sources.jira({}, [str(self.tmp / 'jira.json')])
            self.assertIn('no issues found', str(stop.exception))

class LabelledRoadmapLine(Temp):
    def page(self, line):
        r, page = build(self.tmp, {'issues': issues('About.')}, f'# Roadmap\n\n### Later\n\n{line}\n')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return page

    def titles(self, page):
        """The item's title on the home tile, the path, the Future row and its card."""
        tile = re.search(r'<div class="tile s-idea">.*?<a class="chip" href="#future">(.*?)</a>', section(page, 'home'), re.S).group(1)
        path = re.search(r'<a href="#future" class="sx"><span class="sn">(.*?)</span>', page).group(1)
        row = re.search(r'href="#future-later">.*?<span class="rt">(.*?)</span>', section(page, 'future'), re.S).group(1)
        card = re.search(r'<h4>(.*?)</h4>', section(page, 'future-later')).group(1)
        return [tile, path, row, card]

    def test_the_title_is_the_words_after_the_label(self):
        page = self.page('- [ ] **Gate:** a round is playable one-handed.')
        self.assertEqual(self.titles(page), ['A round is playable one-handed'] * 4)
        self.assertIn('<span class="flab">Gate</span>', section(page, 'future-later'))

    def test_only_a_plain_lower_case_first_word_is_capitalised(self):
        for words in ('iOS 27 runs it', 'v1 is approved'):
            with self.subTest(words=words):
                self.assertEqual(self.titles(self.page(f'- [ ] **Gate:** {words}.')), [words] * 4)

    def test_no_words_are_lost_from_the_card(self):
        card = section(self.page('- [ ] **Gate:** a round is playable. Scores are kept.'), 'future-later')
        for words in ('Gate', 'A round is playable', 'Scores are kept.'): self.assertIn(words, card)

    def test_a_label_alone_loses_its_colon(self):
        self.assertEqual(self.titles(self.page('- [ ] **Gate:**')), ['Gate'] * 4)

    def test_titles_are_as_before(self):
        for line in ('**F1 — Title**: rest', '**F1 — Title:** rest', '**Title**: rest', '**Title** — rest'):
            with self.subTest(line=line):
                title = self.titles(self.page(f'- [ ] {line}'))[3]
                self.assertEqual(title.rstrip(':'), 'Title')
                self.assertNotIn('class="flab"', section(self.page(f'- [ ] {line}'), 'future-later'))

class LongAddress(unittest.TestCase):
    def test_descriptions_and_cards_wrap_and_tables_still_scroll(self):
        css = (K / 'assets/style.css').read_text()
        wraps = re.search(r'^([^{\n]*\.gdesc[^{\n]*)\{overflow-wrap:anywhere\}', css, re.M).group(1).split(',')
        for element in ('.order', '.gblurb', '.gdesc', '.fc'): self.assertIn(element, wraps)
        self.assertIn('.gdesc .tw{overflow-wrap:normal}', css)
        self.assertIn('.tw{overflow-x:auto', css)

if __name__ == '__main__': unittest.main()
