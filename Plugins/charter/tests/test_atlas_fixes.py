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
