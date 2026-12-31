"""The Library's Orchestra card: the address check, `phone-card`, and what the page draws. Made-up names only."""
import json, pathlib, shutil, subprocess, sys, tempfile, unittest

from test_files_source import K, ATLAS
sys.path.insert(0, str(K / 'scripts/atlas_core'))
import library

PAGE = K / 'assets/library.html'
HOME = 'http://example-mac.local:8377'
AWAY = 'http://example-mac.tail0000.ts.net:8377'
GOOD = (HOME, AWAY, 'http://192.168.1.20:8377', 'http://10.0.0.2', 'http://172.16.0.9:1', 'http://100.64.0.1:65535')
BAD = ('https://example-mac.local:8377', 'javascript:alert(1)', 'http://example.com', 'http://8.8.8.8',
       'http://127.0.0.1:8377', 'http://172.32.0.1', 'http://100.128.0.1', 'http://example-mac.local:8377/',
       'http://example-mac.local/signin', 'http://example-mac.local?code=000000', 'http://example-mac.local#x',
       'http://someone@example-mac.local', 'http://example-mac.local:70000', 'http://example-mac.local.example.com',
       'http://ts.net', 'http://example-mac.local\n', '', None, 7)


class AddressTests(unittest.TestCase):
    def test_only_plain_http_on_the_users_own_networks(self):
        for url in GOOD:
            self.assertTrue(library.good_address(url), url)
        for url in BAD:
            self.assertFalse(library.good_address(url), url)


class PhoneCardTests(unittest.TestCase):
    def card(self, content):
        with tempfile.TemporaryDirectory() as tmp:
            f = pathlib.Path(tmp) / 'phone.json'
            if content is not None:
                f.write_text(content if isinstance(content, str) else json.dumps(content))
            r = subprocess.run([sys.executable, str(ATLAS), 'phone-card', '--addresses', str(f)],
                               capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_one_and_two_addresses(self):
        self.assertEqual(self.card({'home': HOME, 'away': ''}), {'path': 'phone/orchestra', 'set': {'home': HOME}})
        self.assertEqual(self.card({'home': HOME, 'away': AWAY}),
                         {'path': 'phone/orchestra', 'set': {'home': HOME, 'away': AWAY}})

    def test_phone_access_off_removes_the_row(self):
        self.assertEqual(self.card({'home': '', 'away': ''}), {'path': 'phone/orchestra', 'delete': True})

    def test_a_refused_address_is_left_out_and_named(self):
        self.assertEqual(self.card({'home': HOME + '/?code=000000', 'away': AWAY}),
                         {'path': 'phone/orchestra', 'set': {'away': AWAY}, 'refused': ['home']})

    def test_no_answer_keeps_what_is_there(self):
        for content in (None, 'Orchestra app', {'home': HOME}, []):
            self.assertEqual(self.card(content), {'keep': True})


STUB = """
const mk = tag => ({tag, children: [], className: '', textContent: '', style: {},
  appendChild(c) { this.children.push(c); return c; }, replaceChildren(...c) { this.children = c; }});
const ids = {msg: mk('p'), cards: mk('div'), phone: mk('div')};
globalThis.document = {getElementById: i => ids[i], createElement: mk, createTextNode: t => ({textContent: t, children: []})};
const rows = JSON.parse(process.argv[2]);
globalThis.claude = {use: async () => ({collection: n => ({onSnapshot: ok => ok({docs: rows[n] || []})})})};
globalThis.setTimeout = () => 0; globalThis.clearTimeout = () => {};
"""
DUMP = """
setImmediate(() => {
  const links = [], words = [];
  const walk = e => { if (e.tag === 'a') links.push([e.textContent, e.href, e.target, e.rel]); else if (e.textContent) words.push(e.textContent); e.children.forEach(walk); };
  walk(ids.phone);
  console.log(JSON.stringify({links, words, projects: ids.cards.children.length}));
});
"""


@unittest.skipUnless(shutil.which('node'), 'needs node to run the page')
class PageCardTests(unittest.TestCase):
    def draw(self, *rows):
        script = PAGE.read_text(encoding='utf-8').split('<script>')[1].split('</script>')[0]
        with tempfile.TemporaryDirectory() as tmp:
            f = pathlib.Path(tmp) / 'page.js'
            f.write_text(STUB + script + DUMP, encoding='utf-8')
            r = subprocess.run(['node', str(f), json.dumps({'phone': list(rows)})], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def link(self, text, url):
        return [text, url, '_blank', 'noopener noreferrer']

    def test_no_row_no_card(self):
        got = self.draw()
        self.assertEqual((got['links'], got['words']), ([], []))

    def test_one_address_and_two(self):
        got = self.draw({'home': HOME})
        self.assertEqual(got['links'], [self.link('Open Orchestra', HOME)])
        self.assertEqual(got['projects'], 1)  # only the "No projects yet" card: this one is not counted
        got = self.draw({'home': HOME, 'away': AWAY})
        self.assertEqual(got['links'], [self.link('Open Orchestra', HOME), self.link('Away from home', AWAY)])

    def test_the_page_checks_as_the_script_does(self):
        for url in GOOD:
            self.assertEqual(len(self.draw({'home': url})['links']), 1, url)
        for url in BAD:
            self.assertEqual(self.draw({'home': url})['links'], [], url)


if __name__ == '__main__':
    unittest.main()
