"""page_server.py: the server of Compass's own page."""
import http.client, json, os, pathlib, re, socket, stat, subprocess, sys, tempfile, unittest
from urllib.parse import quote

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parent / 'orchestra' / 'scripts'))
SERVER = PLUGIN / 'scripts' / 'page_server.py'
PAGE = '<html><head><meta name="token" content="__TOKEN__"><meta name="x" content="__BUILD__"></head></html>'


def tree(folder):
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(folder.rglob('*')) if p.is_file()}


class Base(unittest.TestCase):
    ARGS = ['--preview', '0']

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name).resolve()
        self.hub, self.root = self.tmp / 'hub', self.tmp / 'project'
        self.write(self.root / 'docs/specs/a.md', '# A spec\n\n## Goal\nA goal.\n')
        self.write(self.tmp / 'secret.md', '# Secret\n')
        self.write(self.tmp / 'dist/index.html', PAGE)
        self.write(self.tmp / 'dist/assets/app.js', 'ok()')
        self.write(self.tmp / 'dist/secret.js', 'secret()')
        self.register('proj-1', [str(self.tmp / 'gone'), 'relative', str(self.root)])

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def register(self, key, paths):
        self.write(self.hub / 'projects' / key / 'orchestra.json',
                   json.dumps({'plugin': 'orchestra', 'project': {'key': key, 'name': 'Proj', 'paths': paths}}))

    def start(self, args=None):
        env = {**os.environ, 'CLAUDE_HUB_DIR': str(self.hub), 'CLAUDE_CONFIG_DIR': str(self.tmp / 'config')}
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--page', str(self.tmp / 'dist/index.html'),
                                      *(self.ARGS if args is None else args)], env=env, text=True,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop)
        line = json.loads(self.proc.stdout.readline())
        self.port, self.token, self.url = line['port'], line.get('token', ''), line['url']  # no key at the lasting address

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()

    def ask(self, path, method='GET', token=None, host=None, body=None):
        """(status, headers, body bytes). token None: the right one; '' : none."""
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            conn.putheader('Host', f'127.0.0.1:{self.port}' if host is None else host)
            if token != '':
                conn.putheader('X-Token', self.token if token is None else token)
            if body is not None:
                conn.putheader('Content-Length', str(len(body)))
            conn.endheaders(body)
            r = conn.getresponse()
            return r.status, dict(r.headers), r.read()
        finally:
            conn.close()

    def get(self, path, **kw):
        status, _, body = self.ask(path, **kw)
        return status, json.loads(body)


class Requests(Base):
    def setUp(self):
        super().setUp()
        self.start()

    def test_wrong_or_missing_token(self):
        for path in ('/api/projects', '/api/listing?project=proj-1', '/api/item?project=proj-1&kind=spec&id=a'):
            for token in ('', 'wrong'):
                self.assertEqual(self.get(path, token=token)[0], 403, path)
        self.assertEqual(self.get('/api/projects?t=wrong', token='')[0], 403)
        self.assertEqual(self.get(f'/api/projects?t={self.token}', token='')[0], 200)

    def test_wrong_host(self):
        for host in ('example.com', f'example.com:{self.port}', '127.0.0.1', f'127.0.0.1:{self.port + 1}', ''):
            for path in ('/', '/api/projects', '/assets/app.js', '/srv/hello?n=a'):
                self.assertEqual(self.ask(path, host=host)[0], 403, (host, path))
        self.assertEqual(self.ask('/api/projects', host=f'localhost:{self.port}')[0], 200)

    def test_only_get_is_answered(self):
        for method in ('HEAD', 'POST', 'PUT', 'DELETE', 'OPTIONS', 'PATCH', 'TRACE', 'BREW'):
            body = b'{}' if method in ('POST', 'PUT', 'PATCH') else None
            for path in ('/', '/api/listing?project=proj-1', '/srv/hello?n=a'):
                self.assertEqual(self.ask(path, method=method, body=body)[0], 405, (method, path))

    def test_projects(self):
        self.register('no-folder', [str(self.tmp / 'gone')])
        self.assertEqual(self.get('/api/projects'), (200, {'projects': [{'key': 'proj-1', 'name': 'Proj'}]}))

    def test_listing_and_item(self):
        before = tree(self.root)
        status, out = self.get('/api/listing?project=proj-1')
        self.assertEqual((status, out['picked'], out['key'], out['project']), (200, True, 'proj-1', str(self.root)))
        self.assertEqual([r['id'] for r in out['specs']], ['a'])
        status, row = self.get('/api/item?project=proj-1&kind=spec&id=a')
        self.assertEqual((status, row['title']), (200, 'A spec'))
        self.assertIn('A goal.', row['text'])
        self.assertEqual(tree(self.root), before)

    def test_no_project_picked(self):
        for path in ('/api/listing', '/api/listing?project=', '/api/item?kind=spec&id=a'):
            status, out = self.get(path)
            self.assertEqual((status, out['picked']), (200, False), path)

    def test_unknown_project_and_paths_as_project(self):
        self.register('no-folder', [str(self.tmp / 'gone')])
        for key in ('nope', 'no-folder', 'here', '.', '..', '../projects/proj-1', str(self.root)):
            for path in ('/api/listing?project=', '/api/item?kind=spec&id=a&project='):
                self.assertEqual(self.get(path + quote(key, safe=''))[0], 404, key)

    def test_ids_and_kinds_outside_the_listed_ones(self):
        for ident in ('nope', '../../../secret', '../specs/a', 'a.md', str(self.tmp / 'secret'), ''):
            status, out = self.get(f'/api/item?project=proj-1&kind=spec&id={quote(ident, safe="")}')
            self.assertEqual(status, 404, ident)
            self.assertNotIn('text', out)
        self.assertEqual(self.get('/api/item?project=proj-1&kind=file&id=a')[0], 404)
        self.assertEqual(self.get('/api/nothing')[0], 404)

    def test_page_and_its_rules(self):
        status, headers, body = self.ask('/compass', token='')
        self.assertEqual(status, 200)
        self.assertIn(f'content="{self.token}"', body.decode())
        self.assertNotIn('__BUILD__', body.decode())
        for rule in ("script-src 'self';", "connect-src 'self';", "frame-ancestors 'self'"):
            self.assertIn(rule, headers['Content-Security-Policy'])

    def test_assets_stay_in_their_folder(self):
        self.assertEqual(self.ask('/assets/app.js', token='')[::2], (200, b'ok()'))
        (self.tmp / 'dist/assets/link.js').symlink_to(self.tmp / 'dist/secret.js')
        for name in ('../secret.js', '..%2Fsecret.js', '%2E%2E%2Fsecret.js', '..%2Findex.html', 'link.js',
                     quote(str(self.tmp / 'dist/secret.js'), safe=''), 'none.js', ''):
            status, _, body = self.ask(f'/assets/{name}')
            self.assertEqual(status, 404, name)
            self.assertNotIn(b'secret()', body)

    def test_a_missing_page_is_a_404(self):
        (self.tmp / 'dist/index.html').unlink()
        self.assertEqual(self.ask('/compass')[0], 404)


class Modes(Base):
    def test_without_a_mode_the_page_needs_the_link(self):
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            port = s.getsockname()[1]
        self.start(['--data', str(self.tmp / 'data'), '--port', str(port)])
        token = json.loads((self.tmp / 'data/app.json').read_text())['token']
        self.assertNotIn(token, self.url)
        for path in ('/compass', f'/compass?t={token}'):
            self.assertNotIn(token, self.ask(path, token='')[2].decode())
        self.assertEqual(self.ask(f'/?t={token}', token='')[0], 302)
        link = self.url[self.url.index('/?k='):]
        self.assertIn(token, self.ask(link, token='')[2].decode())

    def test_here_is_the_given_folder(self):
        self.start(['--preview', '0', '--cwd', str(self.root)])
        self.assertEqual(self.get('/api/projects')[1]['projects'][0]['key'], 'here')
        self.assertEqual([r['id'] for r in self.get('/api/listing?project=here')[1]['specs']], ['a'])

    def test_hub(self):
        from orchestra_core import hub
        self.start(['--hub'])
        record = self.hub / 'compass.json'
        self.assertEqual(json.loads(record.read_text()), {'port': self.port, 'token': self.token, 'pid': self.proc.pid})
        self.assertEqual(stat.S_IMODE(record.stat().st_mode), 0o600)
        self.assertEqual(hub._record(self.hub, 'compass'), (self.port, self.token))   # the proof it checks
        self.assertNotIn(self.token, self.ask('/', token='')[2].decode())
        app = {'id': 'compass', 'title': 'Compass'}
        status, _, body = hub.forward(app, self.hub, 'GET', '/api/listing', 'project=proj-1&t=hubs-own', None, None)
        self.assertEqual((status, json.loads(body)['key']), (200, 'proj-1'))
        self.stop()
        self.assertFalse(record.exists())

    def test_hub_server_stops_when_idle(self):
        self.start(['--hub', '--idle', '0.5'])
        self.assertEqual(self.proc.wait(10), 0)
        self.assertFalse((self.hub / 'compass.json').exists())

    def test_preview_writes_no_record(self):
        self.start()
        self.assertFalse((self.hub / 'compass.json').exists())

    def test_sample(self):
        self.start(['--preview', '0', '--sample'])
        self.assertEqual(self.get('/api/projects')[1]['projects'], [{'key': 'sample', 'name': 'Sample'}])
        status, out = self.get('/api/listing')
        self.assertEqual((status, out['picked']), (200, True))
        for kind, rows in (('spec', out['specs']), ('research', out['research']), ('feedback', out['feedback']),
                           ('release', out['launch']['releases'])):
            self.assertTrue(rows, kind)
            status, row = self.get(f'/api/item?project=sample&kind={kind}&id={quote(rows[0]["id"], safe="")}')
            self.assertEqual((status, row['id']), (200, rows[0]['id']), kind)
        self.assertEqual(self.get('/api/listing?project=proj-1')[0], 404)
        folder = pathlib.Path(out['project'])
        self.assertTrue(folder.is_dir())
        self.stop()
        self.assertFalse(folder.exists())


class Persona(unittest.TestCase):
    def test_the_pages_are_in_alphabetical_order_everywhere(self):
        """persona.json's nav (the hub) and App.tsx's NAV (side menu and tab bar): the same pages, sorted by label."""
        hub = [(n['route'], n['label']) for n in json.loads((PLUGIN / 'persona.json').read_text())['app']['nav']]
        text = (PLUGIN / 'app/src/App.tsx').read_text(encoding='utf-8')
        block = re.search(r'const NAV\b[^=]*=\s*\[(.*?)\n\]', text, re.S).group(1)
        own = re.findall(r"\{\s*id: '([^']+)', label: '([^']+)'", block)
        self.assertEqual(len(own), block.count('{'), 'a page of NAV was not read')
        for pages in (hub, own):
            self.assertEqual(pages, sorted(pages, key=lambda page: page[1].casefold()))
        self.assertEqual(own, hub)

    def test_orchestra_still_accepts_the_persona(self):
        from orchestra_core import hub, personas
        app = hub.app_of('compass')   # its own page, with its built files and its server
        self.assertEqual((app['title'], app['icon'], app.get('page', False)), ('Compass', 'search', False))
        self.assertEqual(app['dist'], PLUGIN / 'app' / 'dist')
        self.assertEqual(app['server'], [str(SERVER), '--hub'])
        self.assertEqual([(n['route'], n['label'], n['icon']) for n in app['nav']],
                         [('feedback', 'Feedback', 'list'), ('launch', 'Launch', 'bolt'),
                          ('research', 'Research', 'search'), ('specs', 'Specs', 'doc'),
                          ('strategy', 'Strategy', 'chart')])
        self.assertEqual(app['preview'], {'run': ['scripts/page_server.py', '--preview', '{port}'], 'port': 47826})
        self.assertTrue(app['embed'])
        for name in personas.activity_names('compass'):
            self.assertIn(name, personas.words('compass'))


if __name__ == '__main__':
    unittest.main()
