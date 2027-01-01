"""An out-of-date app server restarts itself on the next load of its page (a hub server stops). Each test runs a
copy of the plugin from a temp folder, with its own data, config, hub and home folders; no inbox and no phone."""
import base64
import hashlib
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from counsel_core import page_fresh  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOLDING = 'Starting the new version'


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def build(root: Path, name: str, assets: bool = True) -> None:
    """A small built page naming assets/<name>.js, in place of the copy's app/dist."""
    dist = root / 'app' / 'dist'
    shutil.rmtree(dist, ignore_errors=True)
    (dist / 'assets').mkdir(parents=True)
    (dist / 'index.html').write_text('<!doctype html><head><meta name="token" content="__TOKEN__">'
                                     f'<script type="module" src="./assets/{name}.js"></script></head><body></body>')
    if assets:
        (dist / 'assets' / f'{name}.js').write_text('export {}')


def set_version(root: Path, version: str) -> None:
    file = root / '.claude-plugin' / 'plugin.json'
    file.write_text(json.dumps({**json.loads(file.read_text()), 'version': version}))


def copy_plugin(to: Path) -> Path:
    shutil.copytree(ROOT, to, ignore=shutil.ignore_patterns('node_modules', 'tests', '__pycache__'))
    build(to, 'old')
    set_version(to, '1.0.0')
    return to


class PageRestartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.root = copy_plugin(self.base / 'cache' / '1.0.0')
        self.proc = None

    def tearDown(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait()
            self.proc.stdout.close()
        self.tmp.cleanup()

    def start(self, lasting=None, extra=()):
        env = {**os.environ, 'HOME': str(self.base / 'home'), 'CLAUDE_CONFIG_DIR': str(self.base / 'config'),
               'CLAUDE_HUB_DIR': str(self.base / 'hub'), 'CLAUDE_PLUGIN_DATA': str(self.base / 'data')}
        env.pop('FOUNDRY_APP_AGAIN', None)
        self.proc = subprocess.Popen(
            [sys.executable, str(self.root / 'scripts' / 'page_server.py'), '--idle', '60', '--port',
             str(lasting or free_port()), '--no-inbox', *extra], stdout=subprocess.PIPE, text=True, env=env)
        info = json.loads(self.proc.stdout.readline())
        self.port, self.token, self.fixed = info['port'], info['token'], info['fixed']
        self.link = info['url'][info['url'].index('/?k='):]

    def get(self, path):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        try:
            c.request('GET', path, headers={'Host': f'127.0.0.1:{self.port}', 'X-Token': self.token})
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            c.close()

    def served_build(self):
        """The mark of the page this server process read at start."""
        return json.loads(self.get('/api/ping')[1])['build']

    def pid(self):
        return json.loads(self.get('/srv/whoami')[1])['pid']

    def until_new(self, path, asset):
        """The page at `path` once the restarted server answers with it."""
        end = time.monotonic() + 30
        while time.monotonic() < end:
            try:
                status, body = self.get(path)
                if status == 200 and f'assets/{asset}.js' in body:
                    return body
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(0.2)
        self.fail('the new page did not come')

    def assert_restarts(self):
        before = self.served_build()
        self.assertIn('assets/old.js', self.get('/foundry')[1])
        build(self.root, 'new')
        set_version(self.root, '1.0.1')
        status, held = self.get(self.link)
        self.assertEqual(status, 200)
        self.assertIn(HOLDING, held)
        # reloaded by script, which keeps the address's #view; the page's policy allows that script by its hash
        script = held.split('<script>')[1].split('</script>')[0]
        self.assertIn('location.reload()', script)
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"'sha256-{digest}'", page_fresh.HOLDING_POLICY)
        self.assertNotIn(self.token, held)
        self.assertEqual(held.count('<script'), 1)  # the reload, and nothing of the app
        page = self.until_new(self.link, 'new')
        self.assertIn(f'content="{self.token}"', page)  # the same one-time link, not spent by the holding page
        self.assertEqual(self.get('/assets/new.js'), (200, 'export {}'))
        self.assertIsNone(self.proc.poll())
        self.assertEqual(self.pid(), self.proc.pid)
        self.assertNotEqual(self.served_build(), before)

    def test_a_new_version_is_taken_up_on_the_next_load(self):
        self.start()
        self.assertTrue(self.fixed)
        self.assert_restarts()

    def test_a_server_off_its_lasting_port_comes_back_on_the_same_port(self):
        with socket.socket() as taken:
            taken.bind(('127.0.0.1', 0))
            self.start(lasting=taken.getsockname()[1])
            self.assertFalse(self.fixed)
            self.assertNotEqual(self.port, taken.getsockname()[1])
            self.assert_restarts()

    def test_a_used_link_stays_used_after_a_restart(self):
        self.start()
        url = json.loads(self.get('/api/link')[1])['url']
        unused = url[url.index('/?k='):]
        self.assertIn(f'content="{self.token}"', self.get(self.link)[1])  # spent
        build(self.root, 'new')
        set_version(self.root, '1.0.1')
        self.assertIn(HOLDING, self.get('/foundry')[1])
        self.until_new('/foundry', 'new')
        status, body = self.get(self.link)
        self.assertEqual(status, 302)
        self.assertNotIn(self.token, body)
        self.assertIn(f'content="{self.token}"', self.get(unused)[1])

    def test_nothing_changed_means_no_restart(self):
        self.start()
        before = self.served_build()
        for _ in range(3):
            self.assertIn('assets/old.js', self.get('/foundry')[1])
        self.assertEqual(self.served_build(), before)

    def test_a_page_whose_assets_are_missing_is_waited_for(self):
        self.start()
        before = self.served_build()
        build(self.root, 'new', assets=False)
        for _ in range(2):
            self.assertIn(HOLDING, self.get(self.link)[1])
        time.sleep(1)
        self.assertEqual(self.served_build(), before)
        (self.root / 'app' / 'dist' / 'assets' / 'new.js').write_text('export {}')
        self.assertIn(HOLDING, self.get(self.link)[1])
        self.assertIn(f'content="{self.token}"', self.until_new(self.link, 'new'))

    def test_an_installed_copy_moves_to_the_newest_installed_one(self):
        self.start()
        new = copy_plugin(self.base / 'cache' / '1.0.1')
        build(new, 'newest')
        set_version(new, '1.0.1')
        installed = self.base / 'config' / 'plugins' / 'installed_plugins.json'
        installed.parent.mkdir(parents=True)
        installed.write_text(json.dumps({'plugins': {'foundry@local': [{'installPath': str(new)}]}}))
        self.assertIn(HOLDING, self.get(self.link)[1])
        self.assertIn(f'content="{self.token}"', self.until_new(self.link, 'newest'))
        self.assertEqual(self.get('/assets/newest.js')[0], 200)
        self.assertEqual(self.pid(), self.proc.pid)

    def test_an_out_of_date_hub_server_stops(self):
        self.start(extra=('--hub', '--idle', '1'))
        time.sleep(2.5)
        self.assertIsNone(self.proc.poll())  # nothing changed
        build(self.root, 'new')
        set_version(self.root, '1.0.1')
        self.assertEqual(self.proc.wait(timeout=20), 0)


if __name__ == '__main__':
    unittest.main()
