"""The Library: the build's summary, `entry`, `library`, and the Library page. Temporary folders only: no network."""
import datetime, json, pathlib, re, shutil, subprocess, sys, tempfile, unittest

from test_files_source import GIT_ENV, GOOD, RELEASES, K, ATLAS, git, write_queue
from test_gate import base_config, write_docs
sys.path.insert(0, str(K / 'scripts/atlas_core'))
import gate, library, project_key

PAGE = K / 'assets/library.html'
URL = 'https://claude.ai/artifact/abc'


def atlas(*args):
    return subprocess.run([sys.executable, str(ATLAS), *args], capture_output=True, text=True, env=GIT_ENV)


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work = self.tmp / 'work'; self.work.mkdir()
        self.config = self.work / 'atlas.json'

    def set_config(self, **more):
        self.config.write_text(json.dumps({**base_config(), 'artifact': {'url': URL, 'slug': 'abc'}, **more}))

    def record(self, rec):
        p = self.work / 'atlas/tickets/built-files.json'; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(rec))

    def entry(self):
        return atlas('entry', '--config', str(self.config), '--root', str(self.work))


class SummaryTests(Folder):
    def build(self):
        write_queue(self.work / 'backlog', GOOD, RELEASES); write_docs(self.work); self.set_config()
        r = atlas('build', '--config', str(self.config), '--root', str(self.work))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads((self.work / 'atlas/tickets/built-files.json').read_text())

    def test_the_build_records_what_the_home_page_shows(self):
        rec = self.build()
        # six tickets; #1 closed, #5 cancelled and #6 closed; #3 needs a decision, #4 is to be split first (not a question)
        self.assertEqual(rec['summary'], {'closed': 2, 'total': 5, 'building': 'v0.2.0', 'needs_you': 1, 'cancelled': 1})
        self.assertIn('2<small> of 5</small>', (self.work / 'atlas/index.html').read_text())
        self.assertIn('tickets/built-files.json', rec['files'])

    def test_a_record_with_a_summary_and_an_old_one_are_still_read(self):
        rec = self.build()
        self.assertEqual(gate.read_record(self.work / 'atlas/tickets/built-files.json')['files'], rec['files'])
        self.record(['index.html'])
        self.assertEqual(gate.read_record(self.work / 'atlas/tickets/built-files.json')['files'], ['index.html'])

    def test_a_build_over_an_old_record_removes_its_stale_files_and_adds_the_summary(self):
        self.build()
        (self.work / 'atlas/tickets/stale.json').write_text('{}')
        self.record(['index.html', 'tickets/stale.json'])
        r = atlas('build', '--config', str(self.config), '--root', str(self.work))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.work / 'atlas/tickets/stale.json').exists())
        self.assertIn('summary', json.loads((self.work / 'atlas/tickets/built-files.json').read_text()))


class EntryTests(Folder):
    SUMMARY = {'closed': 5, 'total': 9, 'building': 'v1.0.0, v1.1.0', 'needs_you': 2}

    def built(self, **cfg):
        self.set_config(**cfg); self.record({'plugin': '0.1.0', 'commit': '', 'files': ['index.html'], 'summary': self.SUMMARY})

    def remote(self, url, name='origin'):
        git(self.work, 'init', '-q'); git(self.work, 'remote', 'add', name, url)

    def ok(self):
        r = self.entry(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); return json.loads(r.stdout)

    def test_the_row_holds_the_figures_the_url_and_the_time(self):
        self.built(); before = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        out = self.ok(); d = out['data']
        self.assertEqual(set(out), {'path', 'data', 'replaces'})
        self.assertEqual({k: d[k] for k in d if k != 'published'},
                         {'name': 'Acme', 'url': URL, 'closed': 5, 'total': 9, 'building': 'v1.0.0, v1.1.0', 'needs_you': 2})
        when = datetime.datetime.strptime(d['published'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
        self.assertLess(abs((when - before).total_seconds()), 60)

    def key(self, root=None):
        return project_key.identify(root or self.work)['key']

    def test_the_id_is_the_project_key_whatever_the_form_of_the_remote(self):
        keys = set()
        for url in ('https://github.com/acme/atlas.git', 'https://github.com/acme/atlas', 'git@github.com:acme/atlas.git',
                    'ssh://git@github.com/acme/atlas.git', 'https://user:tok@github.com/acme/atlas/'):
            with self.subTest(url=url):
                shutil.rmtree(self.work / '.git', True); self.built(); self.remote(url)
                self.assertEqual(self.ok()['path'], 'atlases/' + self.key()); keys.add(self.key())
        self.assertEqual(len(keys), 1)

    def test_the_key_is_the_same_from_a_repository_and_its_worktree(self):
        self.built(); self.remote('https://github.com/acme/atlas.git')
        git(self.work, 'commit', '-q', '--allow-empty', '-m', 'start')
        wt = self.tmp / 'wt'; git(self.work, 'worktree', 'add', '-q', str(wt))
        self.assertEqual(self.key(wt), self.key())
        p = wt / 'atlas/tickets/built-files.json'; p.parent.mkdir(parents=True)
        p.write_text(json.dumps({'files': ['index.html'], 'summary': self.SUMMARY}))
        r = atlas('entry', '--config', str(self.config), '--root', str(wt))
        self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(json.loads(r.stdout)['path'], 'atlases/' + self.key())

    def test_the_same_owner_and_name_on_two_hosts_give_two_keys(self):
        self.built(); self.remote('https://github.com/acme/atlas.git')
        first = self.ok()['path']
        shutil.rmtree(self.work / '.git'); self.remote('https://gitlab.example.com/acme/atlas.git')
        self.assertNotEqual(self.ok()['path'], first)

    def test_replaces_holds_the_old_ids_and_the_aliases_without_the_new_path_or_duplicates(self):
        self.built(project='Acme'); self.remote('https://github.com/acme/atlas.git')
        out = self.ok(); ident = project_key.identify(self.work)
        self.assertEqual(out['replaces'], ['atlases/acme-atlas'] + ['atlases/' + a for a in ident['aliases']])
        self.assertNotIn(out['path'], out['replaces']); self.assertEqual(len(out['replaces']), len(set(out['replaces'])))

    def test_replaces_without_a_remote_has_the_id_from_the_project_once(self):
        self.built(project='My Project: v2/β!')
        self.assertEqual(self.ok()['replaces'][0], 'atlases/MyProjectv2')
        self.built(project='..'); self.assertEqual(self.ok()['replaces'][0], 'atlases/project')

    def test_an_origin_remote_is_the_old_id_over_another_remote(self):
        self.built(); self.remote('https://github.com/zed/first.git', 'first')
        self.assertIn('atlases/zed-first', self.ok()['replaces'])
        git(self.work, 'remote', 'add', 'origin', 'https://github.com/acme/atlas.git')
        self.assertIn('atlases/acme-atlas', self.ok()['replaces']); self.assertNotIn('atlases/zed-first', self.ok()['replaces'])

    def test_a_remote_old_id_keeps_only_valid_characters(self):
        self.built(); self.remote('https://github.com/ac me/at$las.git')
        self.assertIn('atlases/acme-atlas', self.ok()['replaces'])

    def test_no_artifact_url_is_refused(self):
        self.built(); cfg = json.loads(self.config.read_text()); cfg['artifact'] = {}; self.config.write_text(json.dumps(cfg))
        r = self.entry(); self.assertNotEqual(r.returncode, 0); self.assertIn('artifact.url', r.stderr); self.assertEqual(r.stdout, '')

    def test_an_atlas_not_built_is_refused(self):
        self.set_config()
        r = self.entry(); self.assertNotEqual(r.returncode, 0); self.assertIn('not built', r.stderr); self.assertEqual(r.stdout, '')

    def test_a_record_without_a_summary_is_refused(self):
        self.set_config()
        for rec in ({'plugin': '0.1.0', 'commit': '', 'files': []}, ['index.html']):
            with self.subTest(rec=rec):
                self.record(rec); r = self.entry()
                self.assertNotEqual(r.returncode, 0); self.assertIn('no summary', r.stderr); self.assertEqual(r.stdout, '')


class RegistryTests(Folder):
    """published registers the project in the hub; never the real home folder."""
    SUMMARY = EntryTests.SUMMARY

    def built(self, **cfg):
        self.set_config(**cfg); self.record({'plugin': '0.1.0', 'commit': '', 'files': ['index.html'], 'summary': self.SUMMARY})

    def remote(self, url, name='origin'):
        git(self.work, 'init', '-q'); git(self.work, 'remote', 'add', name, url)

    def key(self):
        return project_key.identify(self.work)['key']

    def published(self, hub):
        return subprocess.run([sys.executable, str(ATLAS), 'published', '--version', 'v1', '--config', str(self.config),
                               '--root', str(self.work), '--data', str(self.tmp / 'data')],
                              capture_output=True, text=True, env={**GIT_ENV, 'CLAUDE_HUB_DIR': str(hub)})

    def test_published_stamps_the_key_and_writes_the_registry(self):
        self.built(); self.remote('https://github.com/acme/atlas.git'); hub = self.tmp / 'hub'
        r = self.published(hub); self.assertEqual(r.returncode, 0, r.stderr)
        key = self.key()
        rec = json.loads(next((self.tmp / 'data/published').glob('*.json')).read_text())
        self.assertEqual(rec['project'], key)
        reg = json.loads((hub / 'projects' / key / 'charter.json').read_text())
        self.assertEqual(reg['plugin'], 'charter'); self.assertEqual(reg['project']['key'], key)
        self.assertEqual(reg['summary'], [{'label': 'tickets closed', 'value': 5}, {'label': 'tickets total', 'value': 9},
                                          {'label': 'waiting for you', 'value': 2}])

    def test_published_succeeds_when_the_hub_cannot_be_written_or_the_atlas_has_no_summary(self):
        self.built(); blocked = self.tmp / 'blocked'; blocked.write_text('a file, not a folder')
        r = self.published(blocked); self.assertEqual(r.returncode, 0, r.stderr)
        self.record({'files': ['index.html']}); hub = self.tmp / 'hub'
        r = self.published(hub); self.assertEqual(r.returncode, 0, r.stderr)

    def publish_here(self, root, hub, temporary):
        """Run `published` in this process with the hub named, `temporary` the folders that count as throwaway and
        the hub taken for the person's own."""
        import argparse, contextlib, io, os
        from unittest import mock
        import plan
        args = argparse.Namespace(version='v1', config=str(self.config), root=str(root), data=str(self.tmp / 'data'))
        out = io.StringIO()
        with mock.patch.dict(os.environ, {'CLAUDE_HUB_DIR': str(hub)}), \
                mock.patch.object(project_key, 'real_hub', lambda h: True), \
                mock.patch.object(project_key, 'throwaway', lambda p: bool(p) and str(p).startswith(tuple(temporary))), \
                contextlib.redirect_stdout(out):
            code = plan.published(args)
        return code, out.getvalue()

    def test_a_temporary_worktree_of_a_real_repository_is_recorded_with_the_main_folder(self):
        main = self.tmp / 'main'; main.mkdir(); wt = self.tmp / 'wt'
        git(main, 'init', '-q'); git(main, 'remote', 'add', 'origin', 'https://github.com/acme/atlas.git')
        git(main, 'commit', '--allow-empty', '-q', '-m', 'one'); git(main, 'worktree', 'add', '-q', str(wt))
        self.set_config(); p = wt / 'atlas/tickets/built-files.json'; p.parent.mkdir(parents=True)
        p.write_text(json.dumps({'files': ['index.html'], 'summary': self.SUMMARY}))
        hub = self.tmp / 'hub'
        code, out = self.publish_here(wt, hub, [str(wt), str(wt.resolve())])
        self.assertEqual(code, 0); self.assertNotIn('not recorded', out)
        key = project_key.identify(main)['key']
        reg = json.loads((hub / 'projects' / key / 'charter.json').read_text())
        self.assertEqual(reg['project']['paths'], [str(main.resolve())])
        self.assertEqual(reg['url'], URL)
        self.assertEqual(reg['summary'][0], {'label': 'tickets closed', 'value': 5})

    def test_a_wholly_temporary_repository_is_not_recorded_and_published_says_so(self):
        self.built(); self.remote('https://github.com/acme/atlas.git'); hub = self.tmp / 'hub'
        code, out = self.publish_here(self.work, hub, [str(self.tmp), str(self.tmp.resolve())])
        self.assertEqual(code, 0); self.assertIn('note: not recorded in the hub: ', out)
        self.assertFalse((hub / 'projects').exists())

    def test_serve_with_a_data_folder_writes_the_registry(self):
        import time
        self.built(); self.remote('https://github.com/acme/atlas.git'); hub = self.tmp / 'hub'
        (self.work / 'atlas' / 'index.html').write_text('<html></html>')
        p = subprocess.Popen([sys.executable, str(ATLAS), 'serve', '--config', str(self.config), '--root', str(self.work),
                              '--data', str(self.tmp / 'data')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True, env={**GIT_ENV, 'CLAUDE_HUB_DIR': str(hub)})
        try:
            self.assertTrue(p.stdout.readline().startswith('http://127.0.0.1:'))
            path = hub / 'projects' / self.key() / 'charter.json'
            for _ in range(100):
                if path.is_file(): break
                time.sleep(0.1)
            reg = json.loads(path.read_text())
            self.assertEqual(reg['plugin'], 'charter')
            self.assertEqual(reg['summary'][0], {'label': 'tickets closed', 'value': 5})
        finally:
            p.kill(); p.wait(); p.stdout.close()


class LibraryTests(Folder):
    def lib(self, *args):
        return atlas('library', '--data', str(self.tmp / 'data'), *args)

    def test_none_until_it_is_set_then_what_was_set(self):
        r = self.lib(); self.assertEqual((r.returncode, r.stdout.strip()), (0, 'none'))
        r = self.lib('--set', '--slug', 'lib-1', '--url', URL); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((self.tmp / 'data/library.json').read_text()), {'slug': 'lib-1', 'url': URL})
        r = self.lib(); self.assertEqual(json.loads(r.stdout), {'slug': 'lib-1', 'url': URL})
        self.lib('--set', '--slug', 'lib-2', '--url', URL + '2')
        self.assertEqual(json.loads(self.lib().stdout), {'slug': 'lib-2', 'url': URL + '2'})

    def test_set_needs_a_slug_and_a_url(self):
        for extra in (['--slug', 's'], ['--url', URL], []):
            r = self.lib('--set', *extra); self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.tmp / 'data/library.json').exists())

    def test_an_unreadable_record_is_none(self):
        (self.tmp / 'data').mkdir(); (self.tmp / 'data/library.json').write_text('{not json')
        self.assertEqual(self.lib().stdout.strip(), 'none')

    def test_the_data_folder_defaults_to_the_plugin_data_variable(self):
        env = {**GIT_ENV, 'CLAUDE_PLUGIN_DATA': str(self.tmp / 'env')}
        subprocess.run([sys.executable, str(ATLAS), 'library', '--set', '--slug', 's', '--url', URL], env=env, check=True, capture_output=True)
        self.assertTrue((self.tmp / 'env/library.json').is_file())
        r = subprocess.run([sys.executable, str(ATLAS), 'library'], env=env, capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)['slug'], 's')

    def test_page_prints_the_path_and_the_version_of_the_page(self):
        r = atlas('library', '--page'); self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(pathlib.Path(d['path']).resolve(), PAGE.resolve())
        self.assertEqual(d['version'], int(re.search(r'<meta name="charter-library" content="(\d+)">', PAGE.read_text()).group(1)))


class LibraryLinkTests(Folder):
    LINK = '<a class="libback" href="' + URL + '">← Library</a>'

    def build(self, data=None, env=None):
        if not (self.work / 'backlog').exists():
            write_queue(self.work / 'backlog', GOOD, RELEASES); write_docs(self.work); self.set_config()
        args = ['build', '--config', str(self.config), '--root', str(self.work)] + (['--data', str(data)] if data else [])
        e = {k: v for k, v in GIT_ENV.items() if k != 'CLAUDE_PLUGIN_DATA'}; e.update(env or {})
        r = subprocess.run([sys.executable, str(ATLAS), *args], capture_output=True, text=True, env=e)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return (self.work / 'atlas/index.html').read_text(encoding='utf-8')

    def record_library(self, url=URL):
        d = self.tmp / 'data'; d.mkdir(exist_ok=True)
        (d / 'library.json').write_text(json.dumps({'slug': 'lib-1', 'url': url}))
        return d

    def test_the_link_is_in_the_top_bar_with_a_record(self):
        page = self.build(data=self.record_library())
        self.assertIn(self.LINK, page)
        self.assertEqual(page.count(self.LINK), page.count('<header class="crumbs">'))

    def test_no_link_and_no_markup_without_a_record(self):
        self.assertNotIn('class="libback"', self.build())
        self.assertNotIn('← Library', self.build(data=self.tmp / 'empty'))

    def test_a_url_that_is_not_claude_ai_is_refused(self):
        for bad in ('http://claude.ai/artifact/x', 'https://evil.example/claude.ai/', 'javascript:alert(1)'):
            self.assertNotIn('class="libback"', self.build(data=self.record_library(bad)), bad)

    def test_the_data_folder_comes_from_the_variable(self):
        d = self.record_library()
        self.assertIn(self.LINK, self.build(env={'CLAUDE_PLUGIN_DATA': str(d)}))



class PageTests(unittest.TestCase):
    text = PAGE.read_text(encoding='utf-8')

    def test_title_and_the_metas(self):
        self.assertIn('<title>Project Atlas Library</title>', self.text)
        self.assertRegex(self.text, r'<meta name="claude:search" content="[^"]+">')
        self.assertRegex(self.text, r'<meta name="viewport" content="[^"]*width=device-width')
        self.assertRegex(self.text, r'<meta name="charter-library" content="[1-9]\d*">')

    def test_it_reads_the_atlases_collection_live_from_the_database(self):
        self.assertIn('const db = ', self.text); self.assertIn('await claude.use("db")', self.text)
        self.assertIn("collection('atlases')", self.text); self.assertIn('onSnapshot', self.text)
        self.assertIn('startsWith(\'https://\')', self.text); self.assertIn('10000', self.text)

    def test_nothing_from_the_database_is_set_as_markup(self):
        for bad in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'eval(', 'new Function'):
            self.assertNotIn(bad, self.text)
        self.assertIn('textContent', self.text)

    def test_no_external_resources(self):
        self.assertNotRegex(self.text, r'(?i)<(link|img|iframe|object|embed)\b')
        self.assertNotRegex(self.text, r'(?i)<script[^>]*\bsrc=')
        self.assertNotRegex(self.text, r'(?i)(src|href)\s*=\s*["\']?(https?:)?//')
        self.assertNotRegex(self.text, r'(?i)url\(|@import')

    def test_it_uses_the_atlas_colour_tokens_for_both_schemes(self):
        build = (K / 'scripts/atlas_core/build.py').read_text()
        for name in ('light', 'dark'):
            theme = re.search(rf"'{name}': \{{(.*?)\}}", build, re.S).group(1)
            for token, value in re.findall(r"'(paper|surface|soft|ink|muted|rule|accent|ok|warn|done)': '(#[0-9a-f]{6})'", theme):
                self.assertIn(f'--{token}:{value}', self.text, f'{name} {token}')
        self.assertIn('prefers-color-scheme:light', self.text)


if __name__ == '__main__':
    unittest.main()
