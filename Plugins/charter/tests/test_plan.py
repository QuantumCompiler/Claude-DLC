"""plan, published and status. Temporary folders only: no network."""
import hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

import test_gate as G
from test_files_source import ATLAS, GIT_ENV, GOOD, RELEASES, K, git, ticket, write_queue
sys.path.insert(0, str(K / 'scripts/atlas_core'))
import plan


def sha(text): return hashlib.sha256(text.encode()).hexdigest()


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'repo'; self.out = self.root / 'atlas'
        self.files = {'index.html': 'page', 'tickets/a.json': 'aaa', 'tickets/b.json': 'bbbb', 'tickets/search.json': '[]'}
        self.cfg = self.tmp / 'atlas.json'; self.cfg.write_text(json.dumps({'out': 'atlas'}))
        self.write(self.files)

    def write(self, files):
        for rel, text in files.items():
            p = self.out / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
        rec = {'plugin': '0.1.0', 'commit': '', 'files': sorted(list(files) + ['tickets/built-files.json'])}
        (self.out / 'tickets/built-files.json').write_text(json.dumps(rec))

    def entry(self, rel, text=None, **more):
        text = self.files[rel] if text is None else text
        return {'path': rel, 'sha256': sha(text), 'size': len(text), **more}

    def live(self):
        """What the artifact holds when it matches the folder exactly."""
        return {e['path']: e for e in (self.entry(r) for r in self.files)} | {'tickets/built-files.json': {
            'path': 'tickets/built-files.json', 'sha256': plan.sha256_file(self.out / 'tickets/built-files.json'), 'size': 1}}

    def make(self, live):
        files = set(json.loads((self.out / 'tickets/built-files.json').read_text())['files'])
        return plan.make_plan(self.out, files, live)

    def sent(self, p): return [f['as'] for b in p['batches'] for f in b]

    def test_search_json_goes_after_the_shards_it_names(self):
        self.files = {'index.html': 'page', 'tickets/search.json': '{"shards": []}', 'tickets/search.1.json': '[]', 'tickets/search.2.json': '[]'}
        self.write(self.files)
        for live in (None, {'index.html': {'path': 'index.html', 'sha256': 'x'}}):
            with mock.patch.object(plan, 'MAX_FILES', 1):       # every file is its own call: the order is the order of the calls
                p = self.make(live)
            s = self.sent(p)
            self.assertGreater(s.index('tickets/search.json'), s.index('tickets/search.2.json'))
            self.assertGreater(s.index('tickets/search.json'), s.index('tickets/search.1.json'))
            self.assertTrue(all(len(b) == 1 for b in p['batches']))
        self.assertEqual(self.sent(p)[-1], 'index.html')        # on a republish

    def test_a_first_publish_sends_everything_with_index_first(self):
        p = self.make(None)
        self.assertEqual(len(p['batches']), 1)
        self.assertEqual(p['batches'][0][0]['as'], 'index.html')
        self.assertEqual(sorted(self.sent(p)), sorted(list(self.files) + ['tickets/built-files.json']))
        self.assertEqual((p['remove'], p['unchanged']), ([], 0))
        self.assertEqual(p['batches'][0][0]['path'], str(self.out / 'index.html'))
        self.assertEqual(p['bytes'], sum(f.stat().st_size for f in self.out.rglob('*') if f.is_file()))

    def test_nothing_changed_is_empty_batches(self):
        p = self.make(self.live())
        self.assertEqual(p, {'batches': [], 'remove': [], 'unchanged': 5, 'bytes': 0})

    def test_changed_new_removed_and_unchanged(self):
        live = self.live()
        live['tickets/a.json'] = self.entry('tickets/a.json', 'old a')           # changed
        del live['tickets/b.json']                                               # new
        live['tickets/gone.json'] = {'path': 'tickets/gone.json', 'sha256': 'x', 'size': 1}                  # removed
        live['tickets/typed.json'] = {'path': 'tickets/typed.json', 'sha256': 'x', 'size': 1, 'of_type': 'x'}   # marked: left alone
        live['other.txt'] = {'path': 'other.txt', 'sha256': 'x', 'size': 1}      # outside index.html and tickets/: left alone
        p = self.make(live)
        self.assertEqual(sorted(self.sent(p)), ['tickets/a.json', 'tickets/b.json'])
        self.assertEqual(p['remove'], ['tickets/gone.json'])
        self.assertEqual(p['unchanged'], 3)
        self.assertEqual(p['bytes'], len('aaa') + len('bbbb'))

    def test_on_a_republish_index_is_in_the_last_batch(self):
        live = self.live()
        live['index.html'] = self.entry('index.html', 'old page'); live['tickets/a.json'] = self.entry('tickets/a.json', 'old a')
        with mock.patch.object(plan, 'MAX_FILES', 1):
            p = self.make(live)
        self.assertEqual([[f['as'] for f in b] for b in p['batches']], [['tickets/a.json'], ['index.html']])

    def test_index_html_is_never_removed(self):
        (self.out / 'tickets/built-files.json').write_text(json.dumps({'files': ['tickets/a.json']}))
        live = {'index.html': {'path': 'index.html', 'sha256': 'x'}, 'tickets/old.json': {'path': 'tickets/old.json', 'sha256': 'x'}}
        self.assertEqual(plan.make_plan(self.out, {'tickets/a.json'}, live)['remove'], ['tickets/old.json'])

    def test_batches_obey_the_file_count_and_the_byte_limit(self):
        with mock.patch.object(plan, 'MAX_FILES', 2):
            p = self.make(None)
        self.assertEqual([len(b) for b in p['batches']], [2, 2, 1]); self.assertEqual(p['batches'][0][0]['as'], 'index.html')
        with mock.patch.object(plan, 'MAX_BYTES', 8):
            p = self.make(None)
        sizes = [sum((self.out / f['as']).stat().st_size for f in b) for b in p['batches']]
        self.assertTrue(len(sizes) > 1 and all(s <= 8 or len(b) == 1 for s, b in zip(sizes, p['batches'])), sizes)
        self.assertEqual(sum(len(b) for b in p['batches']), 5)

    def test_a_file_over_the_size_limit_stops_with_its_name(self):
        with mock.patch.object(plan, 'MAX_FILE', 3):
            with self.assertRaises(SystemExit) as e: self.make(None)
        self.assertIn('index.html', str(e.exception)); self.assertIn('MiB', str(e.exception))   # the first file over 3 bytes

    def test_a_big_file_that_is_unchanged_is_not_an_error(self):
        with mock.patch.object(plan, 'MAX_FILE', 3):
            p = self.make(self.live())
        self.assertEqual(p['batches'], [])

    def test_the_command_reads_a_list_or_an_object_and_prints_one_json_object(self):
        for shape in (lambda l: list(l.values()), lambda l: {'files': list(l.values()), 'version': 'v1'}):
            lf = self.tmp / 'live-files.json'; lf.write_text(json.dumps(shape(self.live())))
            r = subprocess.run([sys.executable, str(ATLAS), 'plan', '--config', str(self.cfg), '--root', str(self.root), '--live-files', str(lf)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), {'batches': [], 'remove': [], 'unchanged': 5, 'bytes': 0})
        r = subprocess.run([sys.executable, str(ATLAS), 'plan', '--config', str(self.cfg), '--root', str(self.root)], capture_output=True, text=True)
        self.assertEqual(set(json.loads(r.stdout)), {'batches', 'remove', 'unchanged', 'bytes'})
        self.assertEqual(json.loads(r.stdout)['batches'][0][0]['as'], 'index.html')

    def test_the_command_reads_the_old_bare_list_record(self):
        (self.out / 'tickets/built-files.json').write_text(json.dumps(['index.html', 'tickets/a.json']))
        r = subprocess.run([sys.executable, str(ATLAS), 'plan', '--config', str(self.cfg), '--root', str(self.root)], capture_output=True, text=True)
        self.assertEqual(sorted(f['as'] for b in json.loads(r.stdout)['batches'] for f in b), ['index.html', 'tickets/a.json'])


class PublishedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'repo'; self.data = self.tmp / 'data'
        write_queue(self.root / 'backlog', GOOD, RELEASES); G.write_docs(self.root)
        git(self.root, 'init', '-q'); git(self.root, 'add', '-A'); git(self.root, 'commit', '-q', '-m', 'start')
        self.cfg = self.tmp / 'atlas.json'; self.cfg.write_text(json.dumps(G.base_config()))

    def run_cmd(self, *args, env=None):
        return subprocess.run([sys.executable, str(ATLAS), *args, '--config', str(self.cfg), '--root', str(self.root)], capture_output=True, text=True, env=env or GIT_ENV)

    def status(self):
        r = self.run_cmd('status', '--data', str(self.data)); self.assertEqual(r.returncode, 0, r.stderr); return r.stdout.strip()

    def publish(self, version='v1'):
        r = self.run_cmd('published', '--version', version, '--data', str(self.data)); self.assertEqual(r.returncode, 0, r.stderr)

    def test_never_published(self):
        self.assertEqual(self.status(), 'never published')

    def test_published_records_what_went_out(self):
        self.publish('ver-7')
        files = list((self.data / 'published').glob('*.json'))
        self.assertEqual(len(files), 1)
        rec = json.loads(files[0].read_text())
        self.assertEqual((rec['version'], rec['commit'], rec['plugin']), ('ver-7', git(self.root, 'rev-parse', 'HEAD').strip(), G.PLUGIN_VERSION))
        self.assertRegex(rec['time'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$'); self.assertRegex(rec['sources'], r'^[0-9a-f]{64}$')
        self.publish('ver-8')                               # the same repository and config: the same record, replaced
        self.assertEqual(len(list((self.data / 'published').glob('*.json'))), 1)

    def test_the_name_differs_by_repository_and_config(self):
        a = plan.record_path(self.data, self.root, self.cfg)
        self.assertEqual(a, plan.record_path(self.data, self.root, self.cfg))
        self.assertNotEqual(a, plan.record_path(self.data, self.root, self.tmp / 'other.json'))
        self.assertNotEqual(a, plan.record_path(self.data, self.tmp / 'repo2', self.cfg))

    def test_current_then_stale_after_a_ticket_edit(self):
        self.publish(); self.assertEqual(self.status(), 'current')
        (self.root / 'backlog/tickets/2.md').write_text(ticket(2, title='Changed'))
        self.assertEqual(self.status(), 'stale: queue changed')
        self.publish(); self.assertEqual(self.status(), 'current')

    def test_stale_after_a_new_tag(self):
        self.publish(); git(self.root, 'tag', 'v0.1.0')
        self.assertEqual(self.status(), 'stale: git tags changed')

    def test_stale_after_a_document_or_the_config_changes(self):
        self.publish()
        rm = self.root / 'docs/ROADMAP.md'; rm.write_text(rm.read_text() + '\nmore\n')
        self.cfg.write_text(json.dumps(G.base_config(brand='X')))
        self.assertEqual(self.status(), 'stale: config, docs/ROADMAP.md changed')

    def test_a_tracker_source_says_it_was_not_checked(self):
        self.cfg.write_text(json.dumps(G.base_config(source={'kind': 'github', 'repo': 'acme/acme'})))
        self.publish()
        self.assertEqual(self.status(), 'current; the tracker was not checked')
        git(self.root, 'tag', 'v0.2.0')
        self.assertEqual(self.status(), 'stale: git tags changed; the tracker was not checked')

    def test_the_data_folder_comes_from_the_environment_or_the_command_stops(self):
        env = {k: v for k, v in GIT_ENV.items() if k != 'CLAUDE_PLUGIN_DATA'}
        r = self.run_cmd('published', '--version', 'v1', env=env)
        self.assertNotEqual(r.returncode, 0); self.assertIn('CLAUDE_PLUGIN_DATA', r.stderr)
        r = self.run_cmd('status', env=env)
        self.assertNotEqual(r.returncode, 0); self.assertIn('--data', r.stderr)
        r = self.run_cmd('published', '--version', 'v1', env={**env, 'CLAUDE_PLUGIN_DATA': str(self.data)})
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue((self.data / 'published').is_dir())


if __name__ == '__main__':
    unittest.main()
