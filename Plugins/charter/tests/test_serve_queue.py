"""atlas.py build, serve and queue. Temporary folders only; the servers listen on 127.0.0.1 and are stopped."""
import json, os, pathlib, re, shutil, signal, subprocess, sys, tempfile, unittest, urllib.error, urllib.request

K = pathlib.Path(__file__).resolve().parent.parent
F = K / 'tests/fixtures'
ATLAS = K / 'scripts/atlas.py'
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_files_source import CommandTests, GOOD, ticket, write_queue


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.procs = []
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(self.stop_all)
        self.root = self.tmp / 'repo'
        self.root.mkdir()
        self.data = self.tmp / 'data'
        self.cfg = {'project': 'Acme', 'out': 'atlas', 'docs': {'dir': 'docs'}, 'source': {'kind': 'files', 'dir': 'backlog'}}
        self.config = self.write_config(self.cfg)

    def write_config(self, cfg):
        p = self.tmp / 'atlas.json'
        p.write_text(json.dumps(cfg))
        return p

    def stop_all(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
            if p.stdout: p.stdout.close()
        for f in (self.data / 'serve').glob('*.json') if (self.data / 'serve').is_dir() else []:
            try: os.kill(json.loads(f.read_text())['pid'], signal.SIGKILL)
            except (OSError, ValueError): pass

    def atlas(self, *a, config=None):
        return subprocess.run([sys.executable, str(ATLAS), *a[:1 if a[0] != 'queue' else 2], '--config', str(config or self.config),
                               '--root', str(self.root), *a[1 if a[0] != 'queue' else 2:]], capture_output=True, text=True)

    def built(self, text='<html>atlas</html>'):
        (self.root / 'atlas').mkdir(exist_ok=True)
        (self.root / 'atlas/index.html').write_text(text)
        (self.tmp / 'secret.txt').write_text('outside')

    def get(self, url):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, ''


class QueueTests(Base):
    def test_next_lists_ready_tickets_in_the_queues_order(self):
        write_queue(self.root / 'backlog', {
            1: ticket(1, 'Index', release='v0.1.0', state='closed', closed='2026-01-05'),
            2: ticket(2, 'Low', priority='p3'), 3: ticket(3, 'Second', priority='p1'),
            4: ticket(4, 'First', priority='p1', blocked_by='[1]'), 5: ticket(5, 'Blocked', blocked_by='[2]'),
            6: ticket(6, 'Busy', flags='[in-progress]')})
        r = self.atlas('queue', 'next')
        self.assertEqual((r.returncode, r.stdout.splitlines()),
                         (0, ['#3 p1 v0.2.0 Second', '#4 p1 v0.2.0 First', '#2 p3 v0.2.0 Low']), r.stderr)

    def test_next_with_nothing_ready(self):
        write_queue(self.root / 'backlog', {1: ticket(1, flags='[in-progress]')})
        r = self.atlas('queue', 'next')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'nothing ready'))

    def test_next_stops_on_a_broken_queue(self):
        write_queue(self.root / 'backlog', {1: ticket(1, release='v9')})
        r = self.atlas('queue', 'next')
        self.assertEqual(r.returncode, 1)
        self.assertIn("1.md: release: 'v9' not in releases.md", r.stderr)

    def test_a_tracker_source_owns_its_queue(self):
        cfg = self.write_config({**self.cfg, 'source': {'kind': 'github'}})
        for a in (('queue', 'next'), ('queue', 'init'), ('queue', 'new', '--title', 'T', '--type', 'task')):
            r = self.atlas(*a, config=cfg)
            self.assertEqual(r.returncode, 1)
            self.assertIn('belongs to the tracker', r.stderr)
        self.assertFalse((self.root / 'backlog').exists())

    def test_init_writes_an_empty_queue_that_check_accepts_and_refuses_an_existing_one(self):
        r = self.atlas('queue', 'init')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / 'backlog/tickets').is_dir())
        self.assertEqual(len(re.findall(r'^## ', (self.root / 'backlog/releases.md').read_text(), re.M)), 0)
        r = self.atlas('check')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, '0 tickets, 0 problems'))
        (self.root / 'backlog/tickets/1.md').write_text('mine')
        r = self.atlas('queue', 'init')
        self.assertEqual(r.returncode, 1)
        self.assertIn('exists', r.stderr)
        self.assertEqual((self.root / 'backlog/tickets/1.md').read_text(), 'mine')

    def test_new_writes_the_next_numbered_ticket_that_check_accepts(self):
        write_queue(self.root / 'backlog', {1: ticket(1), 4: ticket(4)})
        body = self.tmp / 'body.md'
        body.write_text('## Summary\n\nWords.')
        r = self.atlas('queue', 'new', '--title', 'A "quoted" one', '--type', 'bug', '--priority', 'p1', '--release', 'v0.2.0',
                       '--body-file', str(body))
        self.assertEqual(r.returncode, 0, r.stderr)
        path = pathlib.Path(r.stdout.strip())
        self.assertEqual(path.resolve(), (self.root / 'backlog/tickets/5.md').resolve())
        text = path.read_text()
        self.assertIn('title: "A \\"quoted\\" one"\n', text)
        self.assertRegex(text, r'created: \d{4}-\d\d-\d\d\n')
        self.assertTrue(text.endswith('---\n\n## Summary\n\nWords.\n'))
        r = self.atlas('check')
        self.assertEqual((r.returncode, r.stdout.strip()), (0, '3 tickets, 0 problems'))

    def test_new_in_an_empty_queue_is_number_one_and_takes_the_first_unshipped_release(self):
        write_queue(self.root / 'backlog', {})
        r = self.atlas('queue', 'new', '--title', 'First', '--type', 'task')
        self.assertEqual(r.returncode, 0, r.stderr)
        text = (self.root / 'backlog/tickets/1.md').read_text()
        self.assertIn('release: v0.2.0\n', text)
        self.assertIn('priority: p2\n', text)

    def test_new_refuses_an_invalid_value_and_writes_nothing(self):
        write_queue(self.root / 'backlog', {1: ticket(1)})
        for extra in (['--type', 'epic'], ['--type', 'bug', '--priority', 'p9'], ['--type', 'bug', '--release', 'v9']):
            r = self.atlas('queue', 'new', '--title', 'T', *extra)
            self.assertEqual(r.returncode, 1)
            self.assertIn('nothing written', r.stderr)
            self.assertEqual(os.listdir(self.root / 'backlog/tickets'), ['1.md'])

    def test_new_refuses_when_the_queue_would_have_a_problem(self):
        write_queue(self.root / 'backlog', {1: ticket(1)}, releases='# Releases\n')
        r = self.atlas('queue', 'new', '--title', 'T', '--type', 'bug', '--release', 'v0.2.0')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(os.listdir(self.root / 'backlog/tickets'), ['1.md'])


class BuildTests(Base):
    def test_build_writes_into_out_and_reports(self):
        write_queue(self.root / 'backlog', GOOD)
        CommandTests.docs(self, self.root)
        r = self.atlas('build')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.root / 'atlas/index.html').is_file())
        self.assertIn('wrote ', r.stdout)
        self.assertIn('checks passed', r.stdout)

    def test_build_exits_with_the_builders_code_and_writes_nothing_for_a_broken_queue(self):
        write_queue(self.root / 'backlog', {1: ticket(1, release='v9')})
        r = self.atlas('build')
        self.assertEqual(r.returncode, 1)
        self.assertIn("1.md: release: 'v9' not in releases.md", r.stderr)
        self.assertFalse((self.root / 'atlas/index.html').exists())

    def test_build_needs_an_out_folder(self):
        cfg = self.write_config({k: v for k, v in self.cfg.items() if k != 'out'})
        r = self.atlas('build', config=cfg)
        self.assertEqual(r.returncode, 1)
        self.assertIn('no "out" folder', r.stderr)


class ServeTests(Base):
    def start(self, *extra):
        p = subprocess.Popen([sys.executable, str(ATLAS), 'serve', '--config', str(self.config), '--root', str(self.root), *extra],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(p)
        return p, p.stdout.readline().strip()

    def test_it_answers_on_127_0_0_1_and_nothing_outside_the_folder(self):
        self.built()
        (self.root / 'atlas/tickets').mkdir()
        (self.root / 'atlas/tickets/a.json').write_text('[1]')
        p, line = self.start()
        self.assertRegex(line, r'^http://127\.0\.0\.1:\d+/index\.html$')
        self.assertEqual(self.get(line), (200, '<html>atlas</html>'))
        base = line.rsplit('/', 1)[0]
        self.assertEqual(self.get(base + '/tickets/a.json'), (200, '[1]'))
        for bad in ('/../secret.txt', '/%2e%2e/secret.txt', '/..%2fsecret.txt', '/tickets/../../secret.txt'):
            self.assertEqual(self.get(base + bad)[0], 404, bad)
        os.symlink(self.tmp / 'secret.txt', self.root / 'atlas/link.txt')
        self.assertEqual(self.get(base + '/link.txt')[0], 404)
        port = int(re.search(r':(\d+)/', line).group(1))
        self.assertEqual(p.stdout.close(), None)
        p.terminate(); p.wait()
        self.assertIsNotNone(p.poll())
        with self.assertRaises(OSError):
            urllib.request.urlopen(f'http://127.0.0.1:{port}/index.html', timeout=2)

    def test_no_built_index_stops_with_the_reason(self):
        r = subprocess.run([sys.executable, str(ATLAS), 'serve', '--config', str(self.config), '--root', str(self.root)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn('index.html is not there; build first', r.stderr)

    def test_background_prints_the_address_returns_and_is_reused(self):
        self.built()
        run = lambda: subprocess.run([sys.executable, str(ATLAS), 'serve', '--config', str(self.config), '--root', str(self.root),
                                      '--background', '--data', str(self.data)], capture_output=True, text=True, timeout=30)
        a = run()
        self.assertEqual(a.returncode, 0, a.stderr)
        url = a.stdout.strip()
        self.assertRegex(url, r'^http://127\.0\.0\.1:\d+/index\.html$')
        self.assertEqual(self.get(url), (200, '<html>atlas</html>'))
        rec = json.loads(next((self.data / 'serve').glob('*.json')).read_text())
        b = run()
        self.assertEqual(b.stdout.strip(), url)
        self.assertEqual(len(list((self.data / 'serve').glob('*.json'))), 1)
        # stopped: the state file is stale, so a new server starts
        os.kill(rec['pid'], signal.SIGKILL)
        for _ in range(50):
            try: os.kill(rec['pid'], 0)
            except OSError: break
            import time; time.sleep(0.1)
        c = run()
        self.assertEqual(c.returncode, 0, c.stderr)
        self.assertEqual(self.get(c.stdout.strip())[0], 200)
        self.assertNotEqual(json.loads(next((self.data / 'serve').glob('*.json')).read_text())['pid'], rec['pid'])

    def test_background_needs_a_data_folder(self):
        self.built()
        env = {k: v for k, v in os.environ.items() if k != 'CLAUDE_PLUGIN_DATA'}
        r = subprocess.run([sys.executable, str(ATLAS), 'serve', '--config', str(self.config), '--root', str(self.root), '--background'],
                           capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn('CLAUDE_PLUGIN_DATA', r.stderr)


if __name__ == '__main__':
    unittest.main()
