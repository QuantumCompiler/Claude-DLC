"""The publish gate, and the record a build leaves. Local bare remotes in temporary folders: no network."""
import json, pathlib, re, shutil, subprocess, sys, tempfile, unittest

from test_files_source import GIT_ENV, GOOD, RELEASES, F, K, ATLAS, BUILD, git, ticket, write_queue
sys.path.insert(0, str(K / 'scripts/atlas_core'))
import gate

CONFIG = '.claude/charter/atlas.json'
PLUGIN_VERSION = json.loads((K / '.claude-plugin/plugin.json').read_text())['version']


def write_docs(root):
    """The made-up project's documents, naming the queue's tickets by number."""
    n = {'A': 1, 'B': 2, 'D': 4, 'M': 6}
    (root / 'docs').mkdir(parents=True, exist_ok=True)
    for d in (F / 'docs').iterdir():
        text = re.sub(r'\[KEY-([A-Z])\]\(https://example\.test/t/KEY-[A-Z]\)', lambda m: f'[#{n[m.group(1)]}](../backlog/tickets/{n[m.group(1)]}.md)', d.read_text())
        (root / 'docs' / d.name).write_text(re.sub(r'\(KEY-([A-Z])\)', lambda m: f'(#{n[m.group(1)]})', text))


def base_config(**more):
    return {'project': 'Acme', 'requires': '0.1.0', 'out': 'atlas', 'docs': {'dir': 'docs'},
            'source': {'kind': 'files', 'dir': 'backlog'}, 'gate': {'clean': ['.claude/charter']},
            'links': {'blob_base': 'https://github.com/acme/atlas/blob/main/'}, **more}


class Repo(unittest.TestCase):
    """work/ is a clone of remote.git, on main, with the queue, documents and config committed and pushed."""
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.remote = self.tmp / 'remote.git'; self.work = self.tmp / 'work'
        subprocess.run(['git', 'init', '-q', '--bare', str(self.remote)], check=True, env=GIT_ENV)
        subprocess.run(['git', '-C', str(self.remote), 'symbolic-ref', 'HEAD', 'refs/heads/main'], check=True, env=GIT_ENV)
        write_queue(self.work / 'backlog', GOOD, RELEASES); write_docs(self.work)
        git(self.work, 'init', '-q'); git(self.work, 'checkout', '-q', '-b', 'main')
        self.config = self.work / CONFIG; self.set_config(base_config())
        git(self.work, 'remote', 'add', 'origin', str(self.remote)); git(self.work, 'push', '-q', '-u', 'origin', 'main')

    def set_config(self, cfg):
        self.config.parent.mkdir(parents=True, exist_ok=True); self.config.write_text(json.dumps(cfg))
        git(self.work, 'add', '-A'); git(self.work, 'commit', '-q', '-m', 'config')

    def commit(self, name='more'):
        (self.work / f'{name}.txt').write_text(name); git(self.work, 'add', '-A'); git(self.work, 'commit', '-q', '-m', name)
        return git(self.work, 'rev-parse', 'HEAD').strip()

    def head(self): return git(self.work, 'rev-parse', 'HEAD').strip()

    def edit(self, path, name='edit'):
        """Commit a change to one of the atlas's inputs (appends a line to `path`); returns the new HEAD."""
        p = self.work / path; p.write_text(p.read_text() + f'\n{name}\n')
        git(self.work, 'add', '-A'); git(self.work, 'commit', '-q', '-m', name)
        return self.head()

    def digest(self, commit):
        return gate.sources_digest(self.work, self.config, json.loads(self.config.read_text()), commit)

    def queue_file(self): return 'backlog/tickets/' + sorted(p.name for p in (self.work / 'backlog/tickets').glob('*.md'))[0]

    def gate(self, *extra):
        return subprocess.run([sys.executable, str(ATLAS), 'gate', '--config', str(self.config), '--root', str(self.work), *extra],
                              capture_output=True, text=True, env=GIT_ENV)

    def live(self, **rec):
        p = self.tmp / 'live.json'; p.write_text(json.dumps(rec)); return str(p)

    def refused(self, r, text):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 1, r.stdout); self.assertTrue(lines[0].startswith('refuse: '), r.stdout)
        self.assertIn(text, lines[0])


class RefusalTests(Repo):
    def test_the_passing_case_names_the_folder_the_commit_and_the_branch(self):
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), f'ok: atlas built from {self.head()} on main')
        self.assertTrue((self.work / 'atlas/index.html').is_file())

    def test_ahead_of_the_upstream_is_fine(self):
        self.commit(); self.assertEqual(self.gate().returncode, 0)

    def test_detached_head(self):
        git(self.work, 'checkout', '-q', '--detach'); self.refused(self.gate(), 'HEAD is detached')

    def test_no_upstream(self):
        git(self.work, 'checkout', '-q', '-b', 'feature'); self.refused(self.gate(), 'branch feature has no upstream')

    def test_the_upstream_cannot_be_fetched(self):
        git(self.work, 'remote', 'set-url', 'origin', str(self.tmp / 'nowhere.git'))
        self.refused(self.gate(), 'cannot fetch origin/main')

    def test_behind_the_upstream_says_to_pull(self):
        other = self.tmp / 'other'; git(self.tmp, 'clone', '-q', str(self.remote), str(other))
        (other / 'x.txt').write_text('x'); git(other, 'add', '-A'); git(other, 'commit', '-q', '-m', 'x'); git(other, 'push', '-q')
        r = self.gate()
        self.refused(r, 'main is 1 commit behind origin/main; run `git pull --ff-only`')

    def test_changes_under_gate_clean_are_listed(self):
        cfgdir = self.work / '.claude/charter'
        (cfgdir / 'notes.txt').write_text('x')                              # untracked
        self.config.write_text(self.config.read_text() + '\n')              # unstaged
        (cfgdir / 'staged.txt').write_text('y'); git(self.work, 'add', str(cfgdir / 'staged.txt'))   # staged
        r = self.gate()
        self.refused(r, 'uncommitted changes under gate.clean:')
        for name in ('notes.txt', 'staged.txt', 'atlas.json'): self.assertIn(name, r.stdout)

    def test_pycache_and_paths_outside_gate_clean_are_ignored(self):
        (self.work / '.claude/charter/__pycache__').mkdir(); (self.work / '.claude/charter/__pycache__/a.pyc').write_text('x')
        (self.work / 'docs/ROADMAP.md').write_text((self.work / 'docs/ROADMAP.md').read_text() + '\n')
        self.assertEqual(self.gate().returncode, 0)

    def test_the_plugin_is_older_than_requires(self):
        self.set_config(base_config(requires='99.0.0'))
        self.refused(self.gate(), f'the installed plugin is {PLUGIN_VERSION}; this atlas requires 99.0.0 or newer')

    def test_the_plugin_is_older_than_the_live_page(self):
        r = self.gate('--live', self.live(plugin='99.0.0', commit=self.head(), files=[]))
        self.refused(r, f'the installed plugin is {PLUGIN_VERSION}, older than 99.0.0 that built the live page')

    def test_the_live_commit_is_not_an_ancestor(self):
        side = self.work
        git(side, 'checkout', '-q', '-b', 'side'); other = self.edit('backlog/tickets/' + self.queue_file().split('/')[-1], 'side'); git(side, 'checkout', '-q', 'main')
        self.refused(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit=other, files=[])), 'is not an ancestor of HEAD')

    def test_the_live_commit_is_unknown_to_this_clone(self):
        self.refused(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit='deadbeef' * 5, files=[])), 'which this clone does not have')

    def test_diverged_overrides_only_the_two_ancestry_refusals(self):
        git(self.work, 'checkout', '-q', '-b', 'side'); other = self.edit(self.queue_file(), 'side'); git(self.work, 'checkout', '-q', 'main')
        live =self.live(plugin='99.0.0', commit=other, files=[])
        r = self.gate('--live', live, '--diverged')
        self.assertEqual(r.returncode, 0, r.stdout); self.assertIn('note: --diverged', r.stdout); self.assertTrue(r.stdout.splitlines()[-1].startswith('ok: '))
        r = self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit='deadbeef' * 5, files=[]), '--diverged')
        self.assertEqual(r.returncode, 0, r.stdout)
        (self.work / '.claude/charter/x.txt').write_text('x')
        self.refused(self.gate('--live', live, '--diverged'), 'uncommitted changes under gate.clean')

    def branch_with_roadmap_change(self):
        git(self.work, 'checkout', '-q', '-b', 'feature'); f = self.edit('docs/ROADMAP.md', 'feature')
        git(self.work, 'checkout', '-q', 'main'); return f

    def passes_with_note(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('note: the live page was built from', r.stdout); self.assertNotIn('refuse', r.stdout)
        self.assertTrue(r.stdout.splitlines()[-1].startswith('ok: '))

    def test_a_squash_merged_branch_passes_without_diverged(self):
        f = self.branch_with_roadmap_change()
        git(self.work, 'merge', '--squash', 'feature'); git(self.work, 'commit', '-q', '-m', 'squash'); git(self.work, 'push', '-q')
        self.passes_with_note(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit=f, sources=self.digest(f), files=[])))

    def test_a_rebase_merged_branch_passes_after_main_moved_in_unrelated_files(self):
        f = self.branch_with_roadmap_change()
        self.commit('unrelated'); git(self.work, 'cherry-pick', f); git(self.work, 'push', '-q')
        self.passes_with_note(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit=f, sources=self.digest(f), files=[])))

    def test_a_squash_merge_passes_when_the_live_commit_is_not_in_this_clone(self):
        f = self.branch_with_roadmap_change()
        git(self.work, 'merge', '--squash', 'feature'); git(self.work, 'commit', '-q', '-m', 'squash')
        self.passes_with_note(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit='deadbeef' * 5, sources=self.digest(f), files=[])))

    def test_a_record_without_sources_is_compared_by_its_commit_s_content(self):
        f = self.branch_with_roadmap_change()
        git(self.work, 'merge', '--squash', 'feature'); git(self.work, 'commit', '-q', '-m', 'squash')
        self.passes_with_note(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit=f, files=[])))

    def test_a_queue_change_main_never_received_is_refused(self):
        git(self.work, 'checkout', '-q', '-b', 'feature'); f = self.edit(self.queue_file(), 'feature'); git(self.work, 'checkout', '-q', 'main')
        self.commit('unrelated')
        self.refused(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit=f, sources=self.digest(f), files=[])), 'is not an ancestor of HEAD')
        self.refused(self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit='deadbeef' * 5, sources=self.digest(f), files=[])), 'which this clone does not have')

    def test_a_live_ancestor_passes(self):
        old = self.head(); self.commit()
        r = self.gate('--live', self.live(plugin=PLUGIN_VERSION, commit=old, files=[]))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_the_old_bare_list_is_noted_and_the_gate_goes_on(self):
        r = self.gate('--live', self.live_list(['index.html', 'tickets/search.json']))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(r.stdout.splitlines()[0].startswith('note: ')); self.assertTrue(r.stdout.splitlines()[-1].startswith('ok: '))

    def live_list(self, files):
        p = self.tmp / 'live-list.json'; p.write_text(json.dumps(files)); return str(p)

    def test_a_failing_build_is_refused(self):
        (self.work / 'backlog/tickets/2.md').write_text(ticket(2, release='v9'))
        self.refused(self.gate(), 'the build failed: ')

    def test_the_order_of_the_refusals(self):
        self.set_config(base_config(requires='99.0.0'))
        (self.work / '.claude/charter/x.txt').write_text('x')
        self.refused(self.gate(), 'uncommitted changes')                 # dirty comes before requires
        git(self.work, 'checkout', '-q', '--detach')
        self.refused(self.gate(), 'HEAD is detached')                    # and detached before dirty

    def test_build_problem(self):
        self.assertIsNone(gate.build_problem(0, 'checks passed', ''))
        self.assertIn('CHECKS FAILED: links', gate.build_problem(0, 'wrote\nCHECKS FAILED: links to nothing', ''))
        self.assertEqual(gate.build_problem(1, '', 'a\nlast words\n'), 'last words')

    def test_versions(self):
        self.assertTrue(gate.older('0.9.0', '1.0.0') and gate.older('1.0', '1.0.1') and gate.older('1.2.9', '1.10.0'))
        self.assertFalse(gate.older('1.0', '1.0.0') or gate.older('2.0.0', '1.9.9'))


class LibraryLinkTests(Repo):
    """The gate passes the Library record's folder on to the build: by --data, or by $CLAUDE_PLUGIN_DATA."""
    LINK = '<a class="libback" href="https://claude.ai/artifact/abc">← Library</a>'

    def record_library(self):
        d = self.tmp / 'data'; d.mkdir()
        (d / 'library.json').write_text(json.dumps({'slug': 'lib-1', 'url': 'https://claude.ai/artifact/abc'}))
        return d

    def run_gate(self, *extra, env=None):
        e = {k: v for k, v in GIT_ENV.items() if k != 'CLAUDE_PLUGIN_DATA'}; e.update(env or {})
        return subprocess.run([sys.executable, str(ATLAS), 'gate', '--config', str(self.config), '--root', str(self.work), *extra],
                              capture_output=True, text=True, env=e)

    def page(self): return (self.work / 'atlas/index.html').read_text(encoding='utf-8')

    def test_gate_with_data_builds_the_page_with_the_link(self):
        r = self.run_gate('--data', str(self.record_library()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINK, self.page())

    def test_gate_with_only_the_variable_builds_the_page_with_the_link(self):
        r = self.run_gate(env={'CLAUDE_PLUGIN_DATA': str(self.record_library())})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINK, self.page())

    def test_gate_with_no_record_builds_the_page_without_the_link(self):
        r = self.run_gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('class="libback"', self.page())


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / 'repo'; write_queue(self.root / 'backlog', GOOD, RELEASES); write_docs(self.root)
        self.cfg = self.tmp / 'atlas.json'; self.cfg.write_text(json.dumps(base_config()))
        self.out = self.root / 'atlas'

    def build(self):
        r = subprocess.run([sys.executable, str(BUILD), '--config', str(self.cfg), '--root', str(self.root), '--out', str(self.out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def record(self): return json.loads((self.out / 'tickets/built-files.json').read_text())

    def test_the_record_names_the_plugin_and_an_empty_commit_outside_git(self):
        self.build()
        rec = self.record()
        self.assertEqual((rec['plugin'], rec['commit']), (PLUGIN_VERSION, ''))
        self.assertIn('index.html', rec['files']); self.assertIn('tickets/built-files.json', rec['files'])

    def test_the_record_holds_the_sources_digest(self):
        cfg = self.root / CONFIG; cfg.parent.mkdir(parents=True); cfg.write_text(json.dumps(base_config())); self.cfg = cfg
        git(self.root, 'init', '-q'); git(self.root, 'add', '-A'); git(self.root, 'commit', '-q', '-m', 'x'); self.build()
        want = gate.sources_digest(self.root, cfg, base_config(), self.record()['commit'])
        self.assertEqual(self.record()['sources'], want); self.assertEqual(len(want), 64)
        (self.root / 'docs/ROADMAP.md').write_text('changed\n'); git(self.root, 'commit', '-qam', 'y')
        self.assertNotEqual(gate.sources_digest(self.root, cfg, base_config(), 'HEAD'), want)

    def test_the_sources_are_empty_outside_git(self):
        self.build(); self.assertEqual(self.record()['sources'], '')

    def test_the_record_names_the_full_head_commit(self):
        git(self.root, 'init', '-q'); git(self.root, 'add', '-A'); git(self.root, 'commit', '-q', '-m', 'x')
        self.build()
        self.assertEqual(self.record()['commit'], git(self.root, 'rev-parse', 'HEAD').strip())
        self.assertEqual(len(self.record()['commit']), 40)

    def test_stale_files_are_removed_by_reading_either_record(self):
        self.build()
        for name, form in (('old-list', lambda files: files), ('new-record', lambda files: {'plugin': '0', 'commit': '', 'files': files})):
            stale = self.out / f'tickets/{name}.json'; stale.write_text('[]')
            files = self.record()['files'] + [f'tickets/{name}.json']
            (self.out / 'tickets/built-files.json').write_text(json.dumps(form(files)))
            self.build()
            self.assertFalse(stale.exists(), name)
            self.assertTrue((self.out / 'index.html').is_file())
        self.assertIsInstance(self.record(), dict)


if __name__ == '__main__':
    unittest.main()
