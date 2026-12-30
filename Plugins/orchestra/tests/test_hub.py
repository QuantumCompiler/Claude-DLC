"""The hub: another plugin's app under Orchestra's page server, its API forwarded with its own token."""
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from orchestra_core import hub, project_key as pkey  # noqa: E402

SERVER = ROOT / 'scripts' / 'page_server.py'

# A plugin's own server: says where it is in the hub folder, and answers with what it was asked.
FAKE = '''
import hashlib, hmac, json, os
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _go(self):
        if self.path.startswith('/srv/hello?n='):
            port = self.server.server_address[1]
            text = 'server\\n%s\\n%d\\n' % (self.path.split('=', 1)[1], port)
            out = json.dumps({'proof': hmac.new(b'plugin-secret', text.encode(), hashlib.sha256).hexdigest()}).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(out)))
            self.end_headers()
            return self.wfile.write(out)
        n = int(self.headers.get('Content-Length') or 0)
        body = json.dumps({'method': self.command, 'path': self.path, 'token': self.headers.get('X-Token'),
                           'host': self.headers.get('Host'), 'body': self.rfile.read(n).decode()}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_GET = do_POST = _go
s = HTTPServer(('127.0.0.1', 0), H)
f = os.path.join(os.environ['CLAUDE_HUB_DIR'], 'demo.json')
with open(f, 'w') as fh:
    json.dump({'port': s.server_address[1], 'token': 'plugin-secret', 'pid': os.getpid()}, fh)
s.serve_forever()
'''


def make_plugin(base: Path, page: str) -> Path:
    plugin = base / 'demo'
    (plugin / 'dist' / 'assets').mkdir(parents=True)
    (plugin / 'dist' / 'index.html').write_text(page)
    (plugin / 'dist' / 'assets' / 'a.js').write_text('export {}')
    (plugin / 'secret.js').write_text('outside dist')
    (plugin / 'server.py').write_text(FAKE)
    (plugin / 'persona.json').write_text(json.dumps({'schema': 1, 'id': 'demo', 'title': 'Demo', 'app': {
        'title': 'Demo', 'icon': 'bolt', 'dist': 'dist', 'server': ['server.py'],
        'nav': [{'route': 'reviews', 'label': 'Reviews', 'icon': 'list'}, {'route': '../x'}]}}))
    return plugin


PAGE = ('<!doctype html><head><meta name="token" content="__TOKEN__"><meta name="phone" content="__PHONE__">'
        '<script type="module" src="./assets/a.js"></script></head><body></body>')


class HubServerTest(unittest.TestCase):
    PREVIEW = False
    EXTRA: list = []

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        config, self.hub, data = base / 'config', base / 'hub', base / 'data'
        plugin = make_plugin(base, PAGE)
        (config / 'plugins').mkdir(parents=True)
        self.hub.mkdir()
        data.mkdir()
        (config / 'plugins' / 'installed_plugins.json').write_text(json.dumps(
            {'plugins': {'demo@demo-local': [{'installPath': str(plugin)}]}}))
        env = {**os.environ, 'CLAUDE_CONFIG_DIR': str(config), 'CLAUDE_HUB_DIR': str(self.hub)}
        args = [sys.executable, str(SERVER), '--data', str(data), '--idle', '5']
        if self.PREVIEW:
            args += ['--preview', '0', *self.EXTRA]
        else:
            with socket.socket() as s:  # a free port, never the app's own
                s.bind(('127.0.0.1', 0))
                args += ['--port', str(s.getsockname()[1])]
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, text=True, env=env)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token = info['port'], info['token']

    def tearDown(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        record = self.hub / 'demo.json'
        if record.exists():
            os.kill(json.loads(record.read_text())['pid'], signal.SIGKILL)
        self.tmp.cleanup()

    def get(self, path, token=False, method='GET', body=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {'Host': f'127.0.0.1:{self.port}'}
        if token:
            headers['X-Token'] = self.token
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read().decode()
        out = r.status, dict((k.lower(), v) for k, v in r.getheaders()), data
        c.close()
        return out


class PluginOrderTest(unittest.TestCase):
    def test_plugins_are_listed_by_title_ignoring_case(self):
        titles = {'a': 'Foundry', 'b': 'compass', 'c': 'Charter', 'd': 'Atelier'}
        with unittest.mock.patch.object(hub, '_names', lambda: set(titles)), \
                unittest.mock.patch.object(hub, '_installed_names', lambda: set(titles)), \
                unittest.mock.patch.object(hub, 'app_of', lambda name: {'id': name, 'title': titles[name]}):
            self.assertEqual([a['title'] for a in hub.apps()], ['Atelier', 'Charter', 'compass', 'Foundry'])


class HubTest(HubServerTest):
    def test_lists_the_app_without_paths_or_tokens(self):
        status, _, body = self.get('/api/hub', token=True)
        demo = next(p for p in json.loads(body)['plugins'] if p['id'] == 'demo')
        self.assertEqual(demo, {'id': 'demo', 'title': 'Demo', 'icon': 'bolt', 'embed': True, 'ink': None, 'note': None,
                                'page': False, 'nav': [{'route': 'reviews', 'label': 'Reviews', 'icon': 'list'}]})

    def test_a_framed_page_carries_a_key_of_its_own_and_the_hubs_rules(self):
        self.assertEqual(self.get('/p/demo/')[0], 403)
        frame = json.loads(self.get('/api/hub', token=True)[2])['frame']
        self.assertNotEqual(frame, self.token)
        status, headers, page = self.get(f'/p/demo/?t={frame}')
        self.assertEqual(status, 200)
        self.assertIn(f'name="token" content="{frame}"', page)
        self.assertNotIn(self.token, page)
        self.assertEqual(self.get(f'/p/demo/api/x?t={frame}')[0], 200)
        self.assertEqual(self.get(f'/api/hub?t={frame}')[0], 403)  # it opens the plugin pages only
        self.assertIn('name="phone" content=""', page)
        self.assertEqual(headers['content-security-policy'], hub.POLICY)

    def test_only_files_of_the_built_app(self):
        self.assertEqual(self.get('/p/demo/assets/a.js')[0], 200)
        for path in ('/p/demo/../demo/secret.js', '/p/demo/%2e%2e/secret.js', '/p/demo/index.html', '/p/none/'):
            self.assertNotEqual(self.get(path, token=True)[0], 200, path)
        self.assertEqual(self.get('/p/demo/assets/a.js', token=False)[0], 200)

    def test_a_server_that_cannot_prove_it_holds_the_token_is_never_sent_it(self):
        from orchestra_core import hub as core
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, folder, True)
        heard = []

        class Other(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                heard.append(f'{self.path} {self.headers}')
                self.send_response(200)
                self.send_header('Content-Length', '14')
                self.end_headers()
                self.wfile.write(b'{"proof": "x"}')

        other = HTTPServer(('127.0.0.1', 0), Other)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        (folder / 'demo.json').write_text(json.dumps(
            {'port': other.server_address[1], 'token': 'plugin-secret', 'pid': os.getpid()}))
        self.assertIsNone(core._record(folder, 'demo'))
        self.assertEqual(len(heard), 1)
        self.assertNotIn('plugin-secret', heard[0])

    def test_forwards_the_api_with_the_plugins_token(self):
        self.assertEqual(self.get('/p/demo/api/x')[0], 403)
        status, _, body = self.get(f'/p/demo/api/reviews?t={self.token}&n=1')
        asked = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual((asked['path'], asked['token']), ('/api/reviews?t=plugin-secret&n=1', 'plugin-secret'))
        self.assertTrue(asked['host'].startswith('127.0.0.1:'))
        asked = json.loads(self.get('/p/demo/api/post', token=True, method='POST', body='{"a":1}')[2])
        self.assertEqual((asked['method'], asked['body'], asked['token']), ('POST', '{"a":1}', 'plugin-secret'))
        self.assertEqual(self.get('/p/demo/api/%2e%2e/x', token=True)[0], 502)


class PreviewHubTest(HubServerTest):
    PREVIEW = True

    def test_a_preview_forwards_to_no_plugin(self):
        self.assertEqual(json.loads(self.get('/api/hub', token=True)[2])['plugins'], [])
        self.assertEqual(self.get('/p/demo/api/x', token=True)[0], 404)
        self.assertFalse((self.hub / 'demo.json').exists())


class ReadingPreviewTest(HubServerTest):
    PREVIEW = True
    EXTRA = ['--plugins']

    def test_the_hub_preview_shows_plugins_and_only_reads_from_them(self):
        self.assertIn('demo', [p['id'] for p in json.loads(self.get('/api/hub', token=True)[2])['plugins']])
        self.assertEqual(self.get('/p/demo/api/x', token=True)[0], 200)
        status, _, body = self.get('/p/demo/api/event', token=True, method='POST', body='{"kind": "start_review"}')
        self.assertEqual(status, 403)
        self.assertIn('only reads', body)


class RegistryTest(unittest.TestCase):
    def test_projects_and_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            here = base / 'repo'
            here.mkdir()
            project = pkey.identify(here)
            pkey.register(base / 'hub', 'orchestra', project, summary=[{'label': 'runs', 'value': 2}])
            listed = hub.projects(base / 'hub', only={'orchestra'})
            self.assertEqual([(p['key'], p['plugins'][0]['summary']) for p in listed],
                             [(project['key'], [{'label': 'runs', 'value': '2'}])])
            keys = hub.Keys(base / 'hub')
            self.assertEqual(keys(str(here)), project['key'])
            self.assertEqual(keys(str(here / 'gone' / 'deeper')), project['key'])  # inside a known one
            self.assertEqual(keys('/no/such/place'), '')
            self.assertEqual(keys(str(here), recorded='other'), 'other')


class LocalAtlasTest(unittest.TestCase):
    def project(self, base: Path, config, out='docs/atlas', index=True) -> Path:
        (base / '.claude' / 'charter').mkdir(parents=True)
        (base / '.claude' / 'charter' / 'atlas.json').write_text(config if isinstance(config, str) else json.dumps(config))
        (base / out).mkdir(parents=True, exist_ok=True)
        if index:
            (base / out / 'index.html').write_text('<html></html>')
        return base

    def test_finds_the_build_and_skips_gone_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            self.project(base / 'p', {'out': 'docs/atlas'})
            found = hub.local_atlas([str(base / 'gone'), str(base / 'p')])
            self.assertEqual(found, base / 'p' / 'docs' / 'atlas')
            self.assertEqual(hub.atlas_file([str(base / 'p')])[1], 'text/html; charset=utf-8')

    def test_ignores_an_out_that_leaves_the_project_or_has_no_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            for n, out in enumerate(('../elsewhere', 'a/../b', str(base / 'abs'), '', 7)):
                (base / 'elsewhere').mkdir(exist_ok=True)
                (base / 'elsewhere' / 'index.html').write_text('x')
                (base / 'abs').mkdir(exist_ok=True)
                (base / 'abs' / 'index.html').write_text('x')
                self.project(base / f'p{n}', {'out': out}, out='docs')
                self.assertIsNone(hub.local_atlas([str(base / f'p{n}')]), out)
            self.project(base / 'noindex', {'out': 'docs/atlas'}, index=False)
            self.project(base / 'bad', '{not json')
            self.project(base / 'list', '[]')
            for name in ('noindex', 'bad', 'list'):
                self.assertIsNone(hub.local_atlas([str(base / name)]), name)
            outside = base / 'outside'
            outside.mkdir()
            (outside / 'index.html').write_text('x')
            self.project(base / 'link', {'out': 'docs/atlas'}, out='docs')
            (base / 'link' / 'docs' / 'atlas').symlink_to(outside)
            self.assertIsNone(hub.local_atlas([str(base / 'link')]))

    def test_atlas_file_reads_only_the_atlas_and_its_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            p = self.project(base / 'p', {'out': 'docs/atlas'})
            (p / 'docs' / 'atlas' / 'a.json').write_text('{}')
            (p / 'docs' / 'atlas' / 'a.py').write_text('x')
            (p / 'docs' / 'secret.txt').write_text('x')
            paths = [str(p)]
            self.assertEqual(hub.atlas_file(paths, 'a.json'), (b'{}', 'application/json'))
            for rel in ('a.py', '../secret.txt', '/etc/hosts', 'missing.json', 'tickets'):
                self.assertIsNone(hub.atlas_file(paths, rel), rel)

    def test_the_search_lists_anchors_over_shards_and_every_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            p = self.project(base / 'p', {'out': 'docs/atlas'})
            tickets = p / 'docs' / 'atlas' / 'tickets'
            tickets.mkdir()
            (tickets / 'search.json').write_text(json.dumps({'shards': ['search.1.json', 'search.2.json']}))
            (tickets / 'search.1.json').write_text(json.dumps([{'a': 'issue-1', 'k': '#1', 't': 'One', 's': 'done'}]))
            (tickets / 'search.2.json').write_text(json.dumps(
                [{'a': 'issue-2', 'k': '#2', 't': 'Two', 's': 'prog'}, {'k': '#3', 't': 'Three', 's': 'prog'}]))
            paths = [str(p)]
            self.assertEqual(hub.atlas_anchors(paths), {'1': 'issue-1', '2': 'issue-2'})
            self.assertEqual(hub.atlas_flagged(paths), [{'key': '#2', 'title': 'Two', 'anchor': 'issue-2'},
                                                        {'key': '#3', 'title': 'Three', 'anchor': None}])
            (tickets / 'search.2.json').write_text('{not json')
            self.assertEqual((hub.atlas_anchors(paths), hub.atlas_flagged(paths)), ({}, None))

    def test_projects_mark_local_for_charter_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            p = self.project(base / 'p', {'out': 'docs/atlas'})
            project = pkey.identify(p)
            pkey.register(base / 'hub', 'orchestra', project)
            pkey.register(base / 'hub', 'charter', project)
            (listed,) = hub.projects(base / 'hub', only={'orchestra', 'charter'})
            self.assertEqual({u['plugin']: u['local'] for u in listed['plugins']}, {'orchestra': False, 'charter': True})


class PollutionTest(unittest.TestCase):
    def test_a_clone_of_a_local_repository_is_that_repositorys_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            git = lambda *a: subprocess.run(['git', *a], check=True, capture_output=True)  # noqa: E731
            git('init', '-q', str(base / 'first'))
            git('-C', str(base / 'first'), 'remote', 'add', 'origin', 'https://github.com/someone/thing.git')
            git('-C', str(base / 'first'), '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'x', '--allow-empty')
            git('-C', str(base / 'first'), 'worktree', 'add', '-q', str(base / 'work-tree'))
            git('clone', '-q', str(base / 'work-tree'), str(base / 'clone'))
            keys = {pkey.identify(base / n)['key'] for n in ('first', 'work-tree', 'clone')}
            self.assertEqual(len(keys), 1)
            self.assertEqual(pkey.identify(base / 'clone')['name'], 'thing')

    def test_the_persons_own_hub_takes_no_throwaway_folder(self):
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.object(pkey, 'real_hub', return_value=True):
            base = Path(tmp).resolve()
            self.assertIsNone(pkey.register(base / 'hub', 'orchestra', pkey.identify(base)))
            self.assertFalse((base / 'hub').exists())
            link = pkey.from_remote('https://github.com/someone/thing')  # a PR review: no folder
            self.assertIsNotNone(pkey.register(base / 'hub', 'foundry', link))

    def test_old_fixtures_are_left_out_and_a_project_can_be_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            project = pkey.identify(base)
            pkey.register(base / 'hub', 'orchestra', project, url='https://claude.ai/artifact/x')
            with unittest.mock.patch.object(pkey, 'real_hub', return_value=True):
                self.assertEqual(hub.projects(base / 'hub', only={'orchestra'}), [])
            (listed,) = hub.projects(base / 'hub', only={'orchestra'})
            self.assertEqual((listed['hidden'], listed['plugins'][0]['url']), (False, 'https://claude.ai/artifact/x'))
            hub.hide(base / 'hub', project['key'], True)
            self.assertTrue(hub.projects(base / 'hub', only={'orchestra'})[0]['hidden'])
            hub.hide(base / 'hub', project['key'], False)
            self.assertFalse(hub.projects(base / 'hub', only={'orchestra'})[0]['hidden'])
            with self.assertRaises(hub.HubError):
                hub.hide(base / 'hub', '../x', True)


class AtlasAnchorSourceTest(unittest.TestCase):
    """The app's check of a ticket's anchor, read from its source: Python cannot run the view. The pattern is tried
    with Python's `re`, which reads it as the browser does when the whole string must match."""

    def test_only_a_tickets_anchor_reaches_the_frames_address(self):
        source = (ROOT / 'app' / 'src' / 'views' / 'AtlasViewer.tsx').read_text()
        pattern = re.search(r'^const ANCHOR = /\^(.+)\$/$', source, re.M).group(1)
        self.assertEqual(pattern, 'issue-[a-z0-9-]+')
        for good in ('issue-127', 'issue-fix-2'):
            self.assertTrue(re.fullmatch(pattern, good), good)
        for bad in ('', 'issue-', 'ticket-1', 'Issue-1', 'issue-1\n', 'issue-1#x', 'issue-1/..', 'issue-1?t=x',
                    'x issue-1', '"><script>'):
            self.assertIsNone(re.fullmatch(pattern, bad), repr(bad))
        self.assertIn("const at = anchor && ANCHOR.test(anchor) ? `#${anchor}` : ''", source)
        self.assertIn('index.html${at}`', source)


class TicketLinkSourceTest(unittest.TestCase):
    """The links of Charter's page and the route that reads them, from the view's source: Python cannot run it."""

    def setUp(self):
        self.source = (ROOT / 'app' / 'src' / 'views' / 'Linked.tsx').read_text()

    def test_a_link_opens_the_atlas_at_the_ticket_or_at_its_start(self):
        self.assertIn('const atlas = `#/charter/atlas/${encodeURIComponent(work.key)}`', self.source)
        self.assertIn('const atlasAt = (anchor: string | null) => '
                      '(anchor ? `${atlas}/${encodeURIComponent(anchor)}` : atlas)', self.source)
        self.assertIn('<a href={atlasAt(job.anchor)}>{ticket(job.ticket)}</a>', self.source)
        self.assertIn('<a href={atlasAt(t.anchor)}><Mono>{t.key}</Mono></a>', self.source)
        self.assertNotIn('href={atlas}', self.source)  # no link left that drops the ticket

    def test_the_phone_gets_a_plain_line_for_work_in_progress(self):
        self.assertIn('(LOCAL ? <WorkingNow hub={hub} project={project} /> : (', self.source)
        self.assertIn('Work in progress is shown on your Mac.', self.source)

    def test_the_route_gives_the_viewer_the_project_and_the_anchor(self):
        self.assertIn("const [key, anchor] = route.slice('atlas/'.length).split('/').map(part => {", self.source)
        self.assertIn('try { return decodeURIComponent(part) } catch { return part }', self.source)
        self.assertIn('return <AtlasViewer hub={hub} projectKey={key} anchor={anchor} />', self.source)


class PhoneButtonsTest(unittest.TestCase):
    """What keeps buttons that change something off the phone. The views are read from their source."""

    def test_a_framed_app_is_told_of_a_phone_that_only_reads_and_the_mac_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp)
            (dist / 'index.html').write_text(PAGE)
            app = {'dist': dist}
            self.assertIn('name="phone" content="1"', hub.page(app, 't', False, phone=True).decode())
            self.assertIn('name="phone" content=""', hub.page(app, 't', False).decode())
        self.assertIn('hub.custom_css(app) is not None, phone=remote)', SERVER.read_text())

    def test_projects_has_no_hide_or_show_button_on_the_phone(self):
        source = (ROOT / 'app' / 'src' / 'views' / 'Projects.tsx').read_text()
        self.assertIn("...(LOCAL ? [{ key: 'show', header: 'Action'", source)
        self.assertIn('{LOCAL && <Button onClick={() => hide(project.key, !project.hidden)}>', source)
        self.assertEqual(source.count('<Button'), 2)  # both are the two above
        self.assertEqual(source.count('Changes are made on your Mac.'), 1)


class PhoneHubTest(unittest.TestCase):
    def test_the_phone_gets_no_create_tab_and_the_mac_keeps_it(self):
        import page_server
        from http.server import ThreadingHTTPServer
        from orchestra_core import phone
        nav = [{'route': r, 'label': r, 'icon': 'doc'} for r in ('create', 'reviews')]
        listed = [{'id': 'foundry', 'title': 'Foundry', 'icon': 'doc', 'nav': nav, 'embed': True, 'ink': None,
                   'note': None, 'page': False}]
        with tempfile.TemporaryDirectory() as tmp, \
                unittest.mock.patch.object(page_server.hub, 'listing', lambda _: listed):
            data = Path(tmp) / 'data'
            data.mkdir()

            def tabs(hosts):
                port_box = [0]
                handler = page_server.make_handler('t', 'page', port_box, data, None, [0.0], hosts, phone.Attempts())
                server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
                port_box[0] = server.server_address[1]
                threading.Thread(target=server.serve_forever, daemon=True).start()
                headers = {'Host': f'127.0.0.1:{port_box[0]}', 'X-Token': 't'}
                if hosts:
                    headers['Cookie'] = f"orchestra={phone.secret(data)['cookie']}"
                    headers['X-Token'] = phone.page_key(data)
                try:
                    c = http.client.HTTPConnection('127.0.0.1', port_box[0], timeout=20)
                    c.request('GET', '/api/hub', headers=headers)
                    body = json.loads(c.getresponse().read())
                    c.close()
                finally:
                    server.shutdown()
                    server.server_close()
                return [n['route'] for n in body['plugins'][0]['nav']]

            self.assertEqual(tabs(['127.0.0.1']), ['reviews'])
            self.assertEqual(tabs(None), ['create', 'reviews'])
        app = (ROOT / 'app' / 'src' / 'App.tsx').read_text()
        self.assertIn("if (plugin && !LOCAL && route.split(/[/?]/)[0] === 'create')", app)

    def test_the_phone_listener_forwards_nothing_of_an_unlisted_plugin(self):
        import page_server
        import threading
        from http.server import ThreadingHTTPServer
        from orchestra_core import phone
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / 'data'
            data.mkdir()
            port_box = [0]
            handler = page_server.make_handler('t', 'page', port_box, data, None, [0.0], ['127.0.0.1'], phone.Attempts())
            server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
            port_box[0] = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                cookie = f"orchestra={phone.secret(data)['cookie']}"

                def call(path, method='GET'):
                    c = http.client.HTTPConnection('127.0.0.1', port_box[0], timeout=20)
                    c.request(method, path, headers={'Host': f'127.0.0.1:{port_box[0]}', 'Cookie': cookie,
                                                      'X-Token': phone.page_key(data)})
                    r = c.getresponse()
                    out = r.status, r.read().decode()
                    c.close()
                    return out

                self.assertEqual(call('/p/counsel-review/')[0], 404)
                self.assertEqual(call('/p/counsel-review/api/state')[0], 404)
                self.assertEqual(call('/p/counsel-review/api/post', 'POST')[0], 403)
                listed = {p['id'] for p in json.loads(call('/api/hub')[1])['plugins']}
                self.assertLessEqual(listed, {'atelier', 'charter', 'compass', 'foundry'})
            finally:
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    unittest.main()
