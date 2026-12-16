import http.client
import json
import re
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / 'scripts' / 'page_server.py'


def free_port() -> int:
    import socket
    with socket.socket() as sk:
        sk.bind(('127.0.0.1', 0))
        return sk.getsockname()[1]


class AppServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / 'data'
        self.repo = Path(self.tmp.name) / 'repo'
        self.repo.mkdir()
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)
        # A store in a local folder, so no test touches the network.
        self.store = Path(self.tmp.name) / 'store'
        import shutil
        shutil.copytree(ROOT.parent.parent / 'Store' / 'counsel-review', self.store)
        import re
        for f in self.store.glob('*/*'):
            f.write_text(re.sub(r'min-plugin(: | = ")[0-9.]+', r'min-plugin\g<1>0.1.0', f.read_text()))
        from support import install_starter
        install_starter(self.data, self.store)
        sys.path.insert(0, str(ROOT / 'scripts'))
        from counsel_core import store
        store.write_index(self.store)
        env = {**os.environ, 'CLAUDE_PLUGIN_DATA': str(self.data), 'COUNSEL_REVIEW_STORE': str(self.store)}
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--cwd', str(self.repo), '--idle', '3', '--port', str(free_port()), '--no-inbox'],
                                     stdout=subprocess.PIPE, text=True, env=env)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token, self.url, self.home = info['port'], info['token'], info['url'], info['home']

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()

    def call(self, method, path, body=None, token=True, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=40)
        headers = {'Host': host or f'127.0.0.1:{self.port}', 'Content-Type': 'application/json'}
        if token:
            headers['X-Token'] = self.token
        c.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if r.getheader('Content-Type', '').startswith('application/json') else data.decode())

    def test_inbox(self):
        status, v = self.call('GET', '/api/inbox')
        self.assertEqual(status, 200)
        self.assertEqual((v['items'], v['on'], v['every'], v['checked_at']), ([], True, 10, None))
        status, v = self.call('POST', '/api/inbox', {'do': 'dismiss', 'key': 'github:github.com/a/b#1'})
        self.assertEqual(status, 400)
        self.assertIn('check again', v['error'])
        self.assertEqual(self.call('POST', '/api/inbox', {'do': 'nothing'})[0], 400)
        self.assertEqual(self.call('POST', '/api/inbox', {'do': 'restore'})[0], 200)

    def test_auto_policies(self):
        status, v = self.call('GET', '/api/auto')
        self.assertEqual(status, 200)
        self.assertEqual((v['policies'], v['daily_limit'], v['started_today'], v['claude']), ([], 10, 0, None))
        self.assertIn('default', v['routines'])
        pol = dict(v['defaults'], name='app-auto', repos=['github.com/acme/app'], routine='default')
        status, v = self.call('POST', '/api/auto', {'do': 'save', 'policy': pol})
        self.assertEqual(status, 200)
        [p] = v['policies']
        self.assertEqual((p['name'], p['on'], p['mode'], p['problems']), ('app-auto', False, 'draft', []))
        status, v = self.call('POST', '/api/auto', {'do': 'save', 'policy': dict(pol, repos=['nope'])})
        self.assertEqual(status, 400)
        self.assertIn('nope is not a repository', v['error'])
        self.assertEqual(self.call('POST', '/api/auto', {'do': 'delete', 'name': 'app-auto'})[1]['policies'], [])
        self.assertEqual(self.call('POST', '/api/auto', {'do': 'run'})[0], 400)

    def raw(self, path, cookie=None, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Host': host or f'127.0.0.1:{self.port}'}
        if cookie:
            headers['Cookie'] = cookie
        c.request('GET', path, headers=headers)
        r = c.getresponse()
        body = r.read().decode()
        c.close()
        return r.status, r.getheader('Location'), r.getheader('Set-Cookie'), body

    def test_the_token_link_leaves_a_cookie_and_the_app_lives_at_counsel_review(self):
        self.assertTrue(self.url.startswith(f'http://127.0.0.1:{self.port}/?t='))
        self.assertEqual(self.home, f'http://127.0.0.1:{self.port}/counsel-review')
        # The token link: a cookie only this address can read, then the clean address.
        status, where, cookie, _ = self.raw(f'/?t={self.token}')
        self.assertEqual((status, where), (302, '/counsel-review'))
        self.assertEqual(cookie, f'counsel_review={self.token}; Path=/; Max-Age=34560000; HttpOnly; SameSite=Strict')
        jar = f'counsel_review={self.token}'
        status, _, _, page = self.raw('/counsel-review', cookie=jar)
        self.assertEqual(status, 200)
        self.assertIn(f'content="{self.token}"', page)
        self.assertNotIn('__BUILD__', page)  # the page knows its version, to reload into a new one
        self.assertIn('<div id="root">', page)  # the React app; its views come from files under /assets/
        self.assertIn('<title>Counsel Review</title>', page)
        self.assertEqual(self.raw('/', cookie=jar)[:2], (302, '/counsel-review'))
        self.assertEqual(self.raw('/counsel-review?t=' + self.token)[:2], (302, '/counsel-review'))
        # No cookie, a wrong one, or another host: no page, and no token in what comes back.
        for path, c, host in [('/counsel-review', None, None), ('/counsel-review', 'counsel_review=nope', None),
                              ('/', None, None), ('/?t=wrong', None, None),
                              ('/counsel-review', jar, 'evil.example:80')]:
            status, _, set_cookie, body = self.raw(path, cookie=c, host=host)
            self.assertIn(status, (401, 403), path)
            self.assertIsNone(set_cookie)
            self.assertNotIn(self.token, body)
        self.assertIn('Run <code>/counsel-review</code>', self.raw('/counsel-review')[3])
        # The API still wants the token itself; the cookie alone isn't enough.
        self.assertEqual(self.call('GET', '/api/overview', token=False)[0], 403)
        self.assertEqual(self.call('GET', '/api/overview', host='evil.example:80')[0], 403)
        self.assertEqual(self.raw('/counsel-review', cookie=jar, host=f'localhost:{self.port}')[0], 200)

    def test_the_old_classic_address_is_an_unknown_path(self):
        jar = f'counsel_review={self.token}'
        for c, host in [(None, None), ('counsel_review=nope', None), (jar, None), (jar, 'evil.example:80')]:
            status, _, set_cookie, body = self.raw('/counsel-review/classic', cookie=c, host=host)
            self.assertIn(status, (403, 404))
            self.assertIsNone(set_cookie)
            self.assertNotIn(self.token, body)
            self.assertNotIn('<div id="root">', body)
        # Not even the token link makes it a page.
        self.assertIn(self.raw('/counsel-review/classic?t=' + self.token)[0], (403, 404))

    def policy(self, path, cookie):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        c.request('GET', path, headers={'Host': f'127.0.0.1:{self.port}', 'Cookie': cookie})
        r = c.getresponse()
        r.read()
        c.close()
        return r.getheader('Content-Security-Policy')

    def test_the_page_runs_no_inline_script(self):
        jar = f'counsel_review={self.token}'
        policy = self.policy('/counsel-review', jar)
        script = [d for d in policy.split(';') if d.strip().startswith('script-src')][0]
        self.assertEqual(script.strip(), "script-src 'self'")
        self.assertNotIn("'unsafe-inline'", script)

    def test_assets_come_from_the_pages_assets_folder_without_a_token(self):
        tmp = Path(self.tmp.name) / 'built'
        (tmp / 'assets').mkdir(parents=True)
        (tmp / 'index.html').write_text('<div id="root"></div>')
        (tmp / 'assets' / 'app.js').write_text('console.log(1)')
        (tmp / 'assets' / 'app.css').write_text('a{}')
        (tmp / 'assets' / 'x.exe').write_text('no')
        (tmp / 'secret.js').write_text('no')
        env = {**os.environ, 'CLAUDE_PLUGIN_DATA': str(Path(self.tmp.name) / 'data2')}
        port = free_port()
        proc = subprocess.Popen([sys.executable, str(SERVER), '--cwd', str(self.repo), '--idle', '3', '--port', str(port),
                                 '--no-inbox', '--page', str(tmp / 'index.html')], stdout=subprocess.PIPE, text=True, env=env)
        try:
            json.loads(proc.stdout.readline())

            def get(path, host=None):
                c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
                c.request('GET', path, headers={'Host': host or f'127.0.0.1:{port}'})  # no token, no cookie
                r = c.getresponse()
                out = (r.status, r.getheader('Content-Type'), r.getheader('Cache-Control'),
                       r.getheader('X-Content-Type-Options'), r.read().decode())
                c.close()
                return out
            self.assertEqual(get('/assets/app.js'), (200, 'text/javascript; charset=utf-8', 'no-store', 'nosniff', 'console.log(1)'))
            self.assertEqual(get('/assets/app.css')[:2], (200, 'text/css; charset=utf-8'))
            for path in ['/assets/../secret.js', '/assets/a%2Fb.js', '/assets/..%2Fsecret.js', '/assets/x.exe',
                         '/assets/missing.js', '/assets/', '/assets/%5Capp.js']:
                self.assertEqual(get(path)[0], 404, path)
            self.assertEqual(get('/assets/app.js', host='evil.example:80')[0], 403)
            # The API still wants the token.
            self.assertEqual(get('/api/overview')[0], 403)
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()

    def test_mod_state_reaches_the_page_and_page_events_reach_the_mod(self):
        got = {}
        t = threading.Thread(target=lambda: got.update(page=self.call('GET', '/api/state?since=0')[1]))
        t.start()
        time.sleep(0.2)
        state = {'chat': None, 'nav': {'view': 'reviews', 'seq': 1}}
        self.assertEqual(self.call('POST', '/mod/state', state)[1], {'version': 1})
        t.join(5)
        self.assertEqual(got['page'], {'version': 1, 'state': state})
        events = [{'kind': 'new_chat', 'args': 'a new routine'}, {'kind': 'say', 'text': 'A mix'},
                  {'kind': 'say', 'text': 'Use this checklist', 'attach': ['/tmp/checklist.md']},
                  {'kind': 'send_review', 'id': '20261212-144747-5e1d'},
                  {'kind': 'send_review', 'id': '20261212-144747-5e1d', 'what': 'report'}]
        for e in events:
            self.assertEqual(self.call('POST', '/api/event', e)[0], 200)
        self.assertEqual(self.call('GET', '/mod/events?wait=1')[1], {'events': events})
        self.assertEqual(self.call('GET', '/mod/events?wait=0.2')[1], {'events': []})
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'rm -rf'})[0], 400)
        for bad in ('/a', ['rel/a'], [3], ['/a'] * 21):
            self.assertEqual(self.call('POST', '/api/event', {'kind': 'say', 'text': 'x', 'attach': bad})[0], 400)
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'start_review', 'mode': ['self']})[0], 400)
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'start_review', 'clone': 'yes'})[0], 400)
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'start_review', 'repo': 7})[0], 400)
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'start_review', 'context': '/a'})[0], 400)
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'start_review', 'context': ['/a', 3]})[0], 400)
        self.assertEqual(self.call('POST', '/api/tokens', {'kind': 'bitbucket', 'do': 'save', 'token': 'x'})[0], 400)
        self.assertEqual(self.call('POST', '/api/tokens', {'kind': 'github', 'do': 'save', 'token': 'too short'})[0], 400)
        code, st = self.call('GET', '/api/tokens')
        self.assertEqual((code, st['github']['set']), (200, False))
        for bad in ({'skills': ['Bad Name']}, {'from': 'yesterday'}, {'others': 'maybe'}, {'carry': 'yes'}):
            self.assertEqual(self.call('POST', '/api/event', {'kind': 'start_review', **bad})[0], 400)
        # a start the server takes runs on Orchestra's engine; with none here, it says what to turn on
        code, out = self.call('POST', '/api/event', {'kind': 'start_review', 'mode': 'self', 'skills': ['bugs'],
                                                     'from': '20261212-144747-5e1d', 'carry': True, 'others': 'judge'})
        self.assertEqual(code, 400)
        self.assertIn('enable the orchestra plugin', out['error'])
        self.assertEqual(self.call('POST', '/api/event', {'kind': 'send_review', 'id': '; rm -rf'})[0], 400)

    def test_the_store_routes_need_the_token_and_install_only_through_post(self):
        self.assertEqual(self.call('GET', '/api/store', token=False)[0], 403)
        self.assertEqual(self.call('POST', '/api/store/install', {'kind': 'skill', 'name': 'accessibility'}, token=False)[0], 403)
        code, ls = self.call('GET', '/api/store')
        self.assertEqual((code, ls['offline']), (200, False))
        states = {i['name']: i['state'] for i in ls['items']}
        self.assertEqual((states['accessibility'], states['ui-changes']), ('available', 'available'))
        self.assertEqual(states['bugs'], 'installed')  # the starter
        code, item = self.call('GET', '/api/store/item?kind=routine&name=ui-changes')
        self.assertEqual([p['name'] for p in item['plan']], ['ui-changes', 'accessibility'])
        self.assertEqual((item['about']['skills'], item['about']['min_level']), (['accessibility', 'bugs', 'missing-tests'], 'low'))
        self.assertEqual(item['plan'][1]['about']['title'], 'Accessibility')
        self.assertEqual(item['kept'], [])
        self.assertFalse((self.data / 'store' / 'routines' / 'ui-changes.toml').exists())  # reading never installs
        self.assertEqual(self.call('GET', '/api/store/item?kind=plugin&name=x')[0], 400)
        self.assertEqual(self.call('POST', '/api/store/install', {'kind': 'routine', 'name': 'ui-changes'})[0], 400)
        code, out = self.call('POST', '/api/store/install', {'kind': 'routine', 'name': 'ui-changes', 'commit': item['commit']})
        self.assertEqual((code, out['installed']), (200, True))
        self.assertEqual(self.call('GET', '/api/store/item?kind=skill&name=accessibility')[1]['item']['state'], 'installed')
        code, out = self.call('POST', '/api/store/remove', {'kind': 'skill', 'name': 'accessibility'})
        self.assertEqual(code, 400)
        self.assertIn('used by ui-changes (store)', out['error'])
        code, out = self.call('POST', '/api/store/copy', {'kind': 'skill', 'name': 'accessibility', 'new': 'my-a11y'})
        self.assertEqual(code, 200)
        skills = {k['name']: k['source'] for k in self.call('GET', '/api/routines')[1]['skills']}
        self.assertEqual((skills['accessibility'], skills['my-a11y'], skills['bugs']), ('store', 'local', 'store'))

    def test_the_starter_is_offered_until_the_default_routine_can_run(self):
        self.assertEqual(self.call('GET', '/api/starter')[1]['needed'], False)
        (self.data / 'store' / 'skills' / 'bugs.md').unlink()
        d = self.call('GET', '/api/starter')[1]
        self.assertEqual((d['needed'], d['missing']), (True, ['bugs']))
        m = self.call('GET', '/api/store/missing')[1]
        self.assertEqual([p['name'] for p in m['plan']], ['bugs'])
        self.assertEqual(m['plan'][0]['about']['title'], 'Bugs')
        self.assertTrue(m['plan'][0]['about']['applies'])
        self.assertEqual(self.call('POST', '/api/store/install-skills', {'names': ['bugs']})[0], 400)  # needs the commit read
        code, out = self.call('POST', '/api/store/install-skills', {'names': ['bugs'], 'commit': m['commit']})
        self.assertEqual((code, out['installed']), (200, True))
        self.assertEqual(self.call('GET', '/api/starter')[1]['needed'], False)
        import shutil
        shutil.rmtree(self.data / 'store')
        d = self.call('GET', '/api/starter')[1]
        self.assertEqual((d['needed'], d['missing']), (True, []))
        self.assertIn('Nothing is installed yet', d['why'])

    def test_says_whether_a_page_is_open(self):
        self.assertEqual(self.call('GET', '/mod/page')[1], {'seen_ago': None})
        self.call('GET', '/api/ping')
        self.assertLess(self.call('GET', '/mod/page')[1]['seen_ago'], 5)
        self.call('GET', '/api/bye')  # the page closed
        self.assertEqual(self.call('GET', '/mod/page')[1], {'seen_ago': None})
        self.assertEqual(self.call('GET', '/api/bye', token=False)[0], 403)

    def test_reads_the_review_state_routines_and_skills(self):
        status, o = self.call('GET', '/api/overview')
        self.assertEqual(status, 200)
        self.assertTrue(o['state']['repo'])
        self.assertIsNone(o['state']['run_id'])
        self.assertIn('default', o['routines'])
        self.assertEqual(o['defaults']['mode'], 'self')
        status, rv = self.call('GET', '/api/reviews')
        self.assertEqual((status, rv['running'], rv['reviews']), (200, [], []))
        self.assertEqual(self.call('GET', '/api/review?id=../../etc')[0], 400)
        self.assertEqual(self.call('POST', '/api/review/delete', {'id': 'nope'})[0], 400)
        self.assertEqual(self.call('POST', '/api/review/delete', ['x'])[0], 400)
        status, sr = self.call('GET', '/api/search?q=timing&scope=routines')
        self.assertIn('security', [x['title'] for x in sr['results']])
        self.assertEqual(self.call('GET', '/api/search?q=x&scope=nope')[0], 400)
        self.assertEqual(self.call('POST', '/api/triage', {'id': '../x', 'finding': 'F1', 'verdict': 'valid'})[0], 400)
        self.assertEqual(self.call('POST', '/api/triage', {'id': '20260101-000000-abcd', 'finding': 'F1'})[0], 400)
        status, r = self.call('GET', '/api/routines')
        self.assertIn('bugs', [k['name'] for k in r['skills']])
        self.assertIn('default', [x['name'] for x in r['routines']])
        status, one = self.call('GET', '/api/routine?name=default')
        self.assertIn('bugs', one['pool'])
        status, k = self.call('GET', '/api/skill?name=bugs')
        self.assertIn('## Investigate', k['text'])
        status, err = self.call('GET', '/api/skill?name=nope')
        self.assertEqual(status, 400)
        self.assertIn('nope', err['error'])
        self.assertEqual(self.call('GET', '/api/routine?name=../../etc')[0], 400)

    def test_saves_the_settings_through_their_checks(self):
        status, d = self.call('POST', '/api/settings', {'set': {'hunter_model': 'haiku'}, 'reset': []})
        self.assertEqual(status, 200)
        self.assertEqual(next(r for r in d['settings'] if r['key'] == 'hunter_model')['value'], 'haiku')
        text = (self.data / 'settings.toml').read_text()
        status, err = self.call('POST', '/api/settings', {'set': {'hunter_model': 'fax', 'mode': 'peer'}, 'reset': []})
        self.assertEqual(status, 400)
        self.assertEqual((self.data / 'settings.toml').read_text(), text)  # all or nothing
        self.assertEqual(self.call('POST', '/api/settings', {'set': {'mode': 3}})[0], 400)
        status, rs = self.call('GET', '/api/routines')
        bugs = next(k for k in rs['skills'] if k['name'] == 'bugs')
        self.assertEqual((rs['default_routine'], bugs['source']), ('default', 'store'))
        self.assertNotIn('on', bugs)

    def test_bulk_actions_on_skills(self):
        code, out = self.call('POST', '/api/manage/bulk', {'do': 'take-out', 'routine': 'default', 'names': ['bugs', 'security']})
        self.assertEqual((code, out['taken_out']), (200, ['bugs', 'security']))
        code, out = self.call('POST', '/api/manage/bulk', {'do': 'add', 'routine': 'default', 'names': ['bugs']})
        self.assertEqual((code, out['added']), (200, ['bugs']))
        code, out = self.call('POST', '/api/manage/bulk', {'do': 'delete', 'names': ['security']})
        self.assertEqual((code, out['deleted']), (200, ['security']))
        self.assertEqual(self.call('POST', '/api/manage/bulk', {'do': 'add', 'names': ['bugs']})[0], 400)  # which routine?
        self.assertEqual(self.call('POST', '/api/manage/bulk', {'do': 'zap', 'names': ['bugs']})[0], 400)

    def test_exits_once_the_mod_stops_asking(self):
        self.call('GET', '/mod/events?wait=0.1')
        self.proc.wait(timeout=15)
        self.assertEqual(self.proc.returncode, 0)



class AddressTest(unittest.TestCase):
    """The app keeps one address: the same port and token every time, across sessions."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {**os.environ, 'CLAUDE_PLUGIN_DATA': str(Path(self.tmp.name) / 'data')}
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdout.close()
        self.tmp.cleanup()

    def start(self, *args):
        p = subprocess.Popen([sys.executable, str(SERVER), '--idle', '60', '--no-inbox', *args], stdout=subprocess.PIPE, text=True, env=self.env)
        self.procs.append(p)
        return p, json.loads(p.stdout.readline())

    def state(self, info, since):
        c = http.client.HTTPConnection('127.0.0.1', info['port'], timeout=10)
        c.request('GET', f'/api/state?since={since}', headers={'X-Token': info['token'], 'Host': f"127.0.0.1:{info['port']}"})
        return json.loads(c.getresponse().read())

    def test_a_preview_server_starts_no_reviews(self):
        port = free_port()
        self.start('--preview', str(port))
        host = f'127.0.0.1:{port}'
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
        c.request('GET', '/counsel-review', headers={'Host': host})
        page = c.getresponse().read().decode()
        token = re.search(r'name="token" content="([^"]+)"', page).group(1)
        c.request('POST', '/api/event', body=json.dumps({'kind': 'start_review', 'mode': 'self'}),
                  headers={'Host': host, 'X-Token': token, 'Content-Type': 'application/json'})
        answer = c.getresponse()
        self.assertEqual(answer.status, 403)
        self.assertIn('preview server', answer.read().decode())

    def test_a_server_says_where_it_is_for_the_hub(self):
        hub = Path(self.tmp.name) / 'hub'
        self.env['CLAUDE_HUB_DIR'] = str(hub)
        record = hub / 'counsel-review.json'
        self.start('--preview', str(free_port()))
        self.assertFalse(record.exists())  # a preview gives its token away
        proc, info = self.start('--hub')
        self.assertEqual(json.loads(record.read_text()), {'port': info['port'], 'token': info['token'], 'pid': proc.pid})
        self.assertEqual(record.stat().st_mode & 0o777, 0o600)
        self.assertFalse(info['fixed'])

        def call(method, path, body=None):
            c = http.client.HTTPConnection('127.0.0.1', info['port'], timeout=10)
            c.request(method, path, body=body and json.dumps(body), headers={
                'X-Token': info['token'], 'Host': f"127.0.0.1:{info['port']}", 'Content-Type': 'application/json'})
            r = c.getresponse()
            return r.status, json.loads(r.read())
        self.assertFalse(call('GET', '/api/ping')[1]['session'])
        status, answer = call('POST', '/api/event', {'kind': 'new_chat', 'args': ''})
        self.assertEqual(status, 409)
        self.assertIn('needs a Claude Code session', answer['error'])
        self.assertEqual(call('GET', '/api/projects')[1]['projects'], [])

    def test_the_address_stays_and_moves_to_the_newest_server(self):
        port = free_port()
        a, first = self.start('--port', str(port), '--owner', 'one')
        self.assertEqual((first['port'], first['fixed']), (port, True))
        saved = Path(self.tmp.name) / 'data' / 'app.json'
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(saved.read_text()), {'port': port, 'token': first['token']})
        # Another live session: it gets a free port of its own, and the first keeps the address.
        _, other = self.start('--owner', 'two')
        self.assertEqual((other['fixed'], other['token']), (False, first['token']))
        self.assertNotEqual(other['port'], port)
        # The same session again (a reload): the old server steps aside, and the address is the same.
        _, again = self.start('--owner', 'one')
        self.assertEqual((again['url'], again['fixed']), (first['url'], True))
        self.assertEqual(a.wait(10), 0)
        # A page that was on the old server gets the new one's state at once, not after a long wait.
        t = time.monotonic()
        self.assertEqual(self.state(again, 5)['version'], 0)
        self.assertLess(time.monotonic() - t, 2)
        # A server whose session ended (its mod gone quiet) gives the address up too.
        time.sleep(1.2)
        _, after = self.start('--owner', 'three', '--gone', '1')
        self.assertEqual((after['url'], after['fixed']), (first['url'], True))

if __name__ == '__main__':
    unittest.main()
