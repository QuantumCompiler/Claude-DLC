"""The `files` source: a queue of ticket files in the repository. Temporary folders only; the git
repository is made in one, with no global git settings and no network."""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile, unittest

K = pathlib.Path(__file__).resolve().parent.parent
F = K / 'tests/fixtures'
BUILD = K / 'scripts/atlas_core/build.py'
ATLAS = K / 'scripts/atlas.py'
sys.path.insert(0, str(K / 'scripts/atlas_core'))
import backlog, sources

GIT_ENV = {**os.environ, 'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_CONFIG_SYSTEM': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_AUTHOR_NAME': 'Test', 'GIT_AUTHOR_EMAIL': 'test@example.test',
           'GIT_COMMITTER_NAME': 'Test', 'GIT_COMMITTER_EMAIL': 'test@example.test'}
KEYS = ['number', 'title', 'type', 'priority', 'release', 'state', 'flags', 'blocked_by', 'parent', 'created', 'closed']


def ticket(n, title='A ticket', type='story', priority='p1', release='v0.2.0', state='open', flags='[]',
           blocked_by='[]', parent='', created='2026-01-01', closed='', body='## Summary\n\nWords.\n', drop=(), extra=''):
    vals = {'number': n, 'title': json.dumps(title), 'type': type, 'priority': priority, 'release': release,
            'state': state, 'flags': flags, 'blocked_by': blocked_by, 'parent': parent, 'created': created, 'closed': closed}
    head = ''.join(f'{k}: {vals[k]}\n' for k in KEYS if k not in drop)
    return f'---\n{head}{extra}---\n\n{body}'


RELEASES = """# Releases

## v0.1.0
state: shipped
pr: 11
pr-status: merged

First release.

## v0.2.0
state: current

Second **release**.

## Maintenance
state: current
"""

ASK = '## Open questions\n\n| Question | Who |\n| --- | --- |\n| Which one? | `[user]` |\n'

GOOD = {
    1: ticket(1, 'Index', 'story', 'p1', 'v0.1.0', 'closed', created='2026-01-01', closed='2026-01-05'),
    2: ticket(2, 'Query box', 'bug', 'p2', flags='[in-progress]', blocked_by='[1]', body='## Summary\n\nWords.\n\n## Comments\n\n- a comment\n'),
    3: ticket(3, 'Sharing', 'task', 'p3', flags='[needs-decision]', blocked_by='[1, 2]', parent='1', body=ASK),
    4: ticket(4, 'Tidy up', 'story', 'p1', 'Maintenance', flags='[split-first]'),
    5: ticket(5, 'Dropped', 'task', 'p2', 'v0.2.0', 'cancelled', closed='2026-02-01'),
    6: ticket(6, 'A crash on empty input', 'bug', 'p2', 'Maintenance', 'closed', closed='2026-02-02'),
}


def write_queue(qdir, tickets, releases=RELEASES):
    (qdir / 'tickets').mkdir(parents=True)
    for name, text in tickets.items():
        (qdir / 'tickets' / (f'{name}.md' if isinstance(name, int) else name)).write_text(text, encoding='utf-8')
    if releases is not None: (qdir / 'releases.md').write_text(releases, encoding='utf-8')


def git(root, *args):
    r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, env=GIT_ENV)
    assert r.returncode == 0, f'git {args}: {r.stderr}'
    return r.stdout


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = {'project': 'Acme', 'docs': {'dir': 'docs'}, 'source': {'kind': 'files', 'dir': 'backlog'},
                    'links': {'blob_base': 'https://github.com/acme/atlas/blob/main/'}}

    def queue(self, tickets=GOOD, releases=RELEASES, root=None):
        root = root or self.tmp / 'repo'
        write_queue(root / 'backlog', tickets, releases)
        return root

    def problems(self, tickets, releases=RELEASES):
        root = self.tmp / f'q{len(list(self.tmp.iterdir()))}'
        write_queue(root / 'backlog', tickets, releases)
        return backlog.scan(str(root / 'backlog'))[1]

    def write_config(self, cfg=None):
        p = self.tmp / 'atlas.json'; p.write_text(json.dumps(cfg or self.cfg)); return p


class ModelTests(Base):
    def test_fields(self):
        root = self.queue()
        m = sources.files(self.cfg, root)
        self.assertEqual(m['source'], {'kind': 'files', 'name': 'the ticket files'})
        by = {t['key']: t for t in m['tickets']}
        self.assertEqual(list(by), ['#1', '#2', '#3', '#4', '#5', '#6'])
        t = by['#2']
        self.assertEqual((t['title'], t['kind'], t['priority'], t['group'], t['labels']), ('Query box', 'bug', 'p2', 'v0.2.0', ['in-progress']))
        self.assertEqual(t['url'], 'https://github.com/acme/atlas/blob/main/backlog/tickets/2.md')
        self.assertTrue(t['open'] and not t['cancelled'] and t['in_progress'] and not t['needs_decision'] and not t['split_first'])
        self.assertEqual(t['blocked_by'], ['#1'])
        self.assertIn('## Comments', t['body'])
        self.assertEqual((t['closed_at'], t['updated_at']), ('', '2026-01-01'))
        self.assertEqual(by['#1']['closed_at'], '2026-01-05'); self.assertFalse(by['#1']['open'])
        self.assertTrue(by['#3']['needs_decision']); self.assertTrue(by['#4']['split_first'])
        self.assertTrue(by['#5']['cancelled'] and not by['#5']['open'])
        self.assertEqual(by['#1']['order'], (0, 1)); self.assertEqual(by['#2']['order'], (1, 2)); self.assertEqual(by['#3']['order'], (2, 3))
        self.assertEqual(by['#3']['blocked_by'], ['#1', '#2'])

    def test_finish_completes_the_model(self):
        m = sources.finish(sources.files(self.cfg, self.queue()))
        by = {t['key']: t for t in m['tickets']}
        self.assertEqual(by['#3']['open_blockers'], ['#2'])
        self.assertEqual(by['#1']['blocks'], ['#2', '#3'])
        self.assertEqual(by['#2']['anchor'], 'issue-2')

    def test_no_blob_base_gives_no_url(self):
        del self.cfg['links']
        m = sources.files(self.cfg, self.queue())
        self.assertEqual({t['url'] for t in m['tickets']}, {''})

    def test_groups_are_the_releases(self):
        g = sources.files(self.cfg, self.queue())['groups']
        self.assertEqual(list(g), ['v0.1.0', 'v0.2.0', 'Maintenance'])
        self.assertEqual(g['v0.1.0'], {'description': 'First release.', 'url': '', 'state': 'shipped', 'pr': 11, 'pr_status': 'merged'})
        self.assertEqual(g['v0.2.0']['description'], 'Second **release**.')
        self.assertEqual((g['v0.2.0']['pr'], g['v0.2.0']['pr_status'], g['v0.2.0']['state']), (None, '', 'current'))

    def test_source_name_can_be_set(self):
        self.cfg['source']['name'] = 'Our queue'
        self.assertEqual(sources.files(self.cfg, self.queue())['source']['name'], 'Our queue')

    def test_a_broken_queue_stops_with_its_problems(self):
        root = self.queue({**GOOD, 2: ticket(2, type='epic')})
        with self.assertRaises(SystemExit) as e: sources.files(self.cfg, root)
        self.assertIn("2.md: type: 'epic' is not one of bug, story, task", str(e.exception))

    def test_load_knows_the_kind(self):
        m = sources.load(self.cfg, None, self.queue())
        self.assertEqual(len(m['tickets']), 6); self.assertEqual(m['merges'], [])
        self.assertEqual(m['tickets'][0]['anchor'], 'issue-1')


class CheckTests(Base):
    def has(self, tickets, text, releases=RELEASES):
        probs = self.problems(tickets, releases)
        self.assertTrue(any(text in p for p in probs), f'{text!r} not in {probs}')

    def test_a_sound_queue_has_no_problems(self):
        self.assertEqual(self.problems(GOOD), [])

    def test_header_problems(self):
        self.has({1: 'no header here'}, '1.md: no front matter')
        self.has({1: ticket(1, extra='colour: red\n')}, '1.md: colour: unknown key')
        self.has({1: ticket(1, extra='type: bug\n')}, '1.md: type: repeated key')
        self.has({1: ticket(1, extra='just words\n')}, "header line 'just words' is not 'key: value'")
        self.has({1: ticket(1, drop=('priority',))}, '1.md: priority: missing')
        self.has({1: ticket(1, type='epic')}, "1.md: type: 'epic' is not one of bug, story, task")
        self.has({1: ticket(1, priority='p9')}, '1.md: priority: ')
        self.has({1: ticket(1, state='done')}, "1.md: state: 'done' is not one of cancelled, closed, open")
        self.has({1: ticket(1, flags='[fast]')}, "1.md: flags: unknown flag 'fast'")
        self.has({1: ticket(1, flags='fast')}, '1.md: flags: not a list')
        self.has({1: ticket(1, created='yesterday')}, "1.md: created: not a YYYY-MM-DD date: 'yesterday'")
        self.has({1: ticket(1, blocked_by='[x]')}, "1.md: blocked_by: not a number: 'x'")
        self.has({1: ticket(1).replace('title: "A ticket"', 'title: A ticket')}, '1.md: title: not a JSON-quoted title')
        self.has({1: ticket(1, release='')}, '1.md: release: empty')

    def test_file_and_number_problems(self):
        self.has({'abc.md': ticket(1)}, 'abc.md: file name is not <number>.md')
        self.has({'0.md': ticket(1)}, '0.md: file name is not <number>.md')
        self.has({2: ticket(5)}, '2.md: number: 5 disagrees with the file name')
        self.has({2: ticket(3), 3: ticket(3)}, '2.md and 3.md: number: 3 is in more than one file')
        self.assertEqual(self.problems({1: ticket(1), 'notes.txt': 'x'}), [])

    def test_links_between_tickets(self):
        self.has({1: ticket(1, release='v9')}, "1.md: release: 'v9' not in releases.md")
        self.has({1: ticket(1, blocked_by='[7]')}, '1.md: blocked_by: #7 does not exist')
        self.has({1: ticket(1, blocked_by='[1]')}, '1.md: blocked_by: blocked by itself')
        self.has({1: ticket(1, parent='7')}, '1.md: parent: #7 does not exist')
        self.has({1: ticket(1, blocked_by='[2]'), 2: ticket(2, blocked_by='[1]')}, 'blocked_by: cycle through #')

    def test_flags_against_state_and_questions(self):
        self.has({1: ticket(1, body=ASK)}, '1.md: flags: needs-decision does not match the [user] rows')
        self.has({1: ticket(1, flags='[needs-decision]')}, '1.md: flags: needs-decision does not match the [user] rows')
        self.assertEqual(self.problems({1: ticket(1, flags='[needs-decision]', body=ASK)}), [])
        self.has({1: ticket(1, state='closed', flags='[in-progress]')}, '1.md: flags: closed but in-progress')
        self.has({1: ticket(1, state='cancelled', flags='[in-progress, in-review]')}, '1.md: flags: closed but in-review')
        self.has({1: ticket(1, flags='[in-review]')}, '1.md: flags: in-review without in-progress')

    def test_releases_md_lines(self):
        t = {1: ticket(1)}
        self.has(t, 'releases.md: v0.2.0: pr-status: missing', RELEASES.replace('state: current\n\nSecond', 'state: current\npr: 4\n\nSecond'))
        self.has(t, 'releases.md: v0.1.0: pr: missing', RELEASES.replace('pr: 11\n', ''))
        self.has(t, 'releases.md: v0.1.0: pr: repeated', RELEASES.replace('pr: 11\n', 'pr: 11\npr: 12\n'))
        self.has(t, "releases.md: v0.1.0: pr: not a pull request number: 'x'", RELEASES.replace('pr: 11', 'pr: x'))
        self.has(t, "releases.md: v0.1.0: pr-status: 'late' is not one of draft, in CI, merged, ready to merge",
                 RELEASES.replace('pr-status: merged', 'pr-status: late'))
        self.assertEqual(self.problems(t, RELEASES.replace('pr: 11', 'pr: 11 ')), [])

    def test_a_missing_releases_md_or_tickets_folder_is_a_problem_not_a_traceback(self):
        self.assertTrue(any(p.startswith('releases.md: cannot be read') for p in self.problems({1: ticket(1)}, None)))
        empty = self.tmp / 'empty'; empty.mkdir()
        T, probs = backlog.scan(str(empty))
        self.assertEqual(T, {}); self.assertTrue(probs[0].startswith('tickets: cannot be read'))
        self.assertEqual(backlog.releases(str(empty)), [])

    def test_ordering_helpers(self):
        T, _ = backlog.scan(str(self.queue() / 'backlog'))
        self.assertEqual(sorted(T, key=lambda n: backlog.order_key(T[n]))[:2], [1, 4])
        self.assertEqual(backlog.open_blockers(T[3], T), [2])
        self.assertTrue(backlog.is_ready(T[2], T) is False and backlog.load(str(self.tmp / 'repo/backlog')) == T)


class MergeTests(Base):
    def repo(self):
        root = self.queue(); root.mkdir(exist_ok=True)
        git(root, 'init', '-q'); git(root, 'checkout', '-q', '-b', 'main')
        git(root, 'add', '-A'); git(root, 'commit', '-q', '-m', 'Start')
        return root

    def merge(self, root, branch, number, title, commit_msgs, edit=None):
        git(root, 'checkout', '-q', '-b', branch)
        for i, msg in enumerate(commit_msgs):
            if edit and i == len(commit_msgs) - 1: edit()
            else: (root / f'{branch}-{i}.txt').write_text(msg)
            git(root, 'add', '-A'); git(root, 'commit', '-q', '-m', msg)
        git(root, 'checkout', '-q', 'main')
        git(root, 'merge', '-q', '--no-ff', '-m', f'Merge pull request #{number} from acme/{branch}', '-m', title, branch)

    def test_merges_come_from_git_alone(self):
        root = self.repo()
        def close3():
            p = root / 'backlog/tickets/3.md'; p.write_text(p.read_text().replace('state: open', 'state: closed'))
        self.merge(root, 'sharing', 7, 'Share a folder', ['Work on it', 'Share a folder\n\nCloses #3, and mentions #2 and PR #99.'], close3)
        self.merge(root, 'tidy', 8, 'Tidy', ['Tidy up (#4)'])
        self.cfg['merges'] = True
        m = sources.load(self.cfg, None, root)['merges']
        self.assertEqual([x['number'] for x in m], [7, 8])
        a = m[0]
        self.assertEqual((a['name'], a['title'], a['url']), ('sharing', 'Share a folder', 'https://github.com/acme/atlas/pull/7'))
        self.assertEqual(a['tickets'], ['#3']); self.assertEqual(len(a['commits']), 2)
        self.assertTrue(re.match(r'\d{4}-\d\d-\d\dT', a['merged_at']))
        self.assertEqual(m[1]['tickets'], ['#4'])

    def test_merges_only_when_asked(self):
        root = self.repo(); self.merge(root, 'tidy', 8, 'Tidy', ['Tidy up (#4)'])
        self.assertEqual(sources.load(self.cfg, None, root)['merges'], [])

    def test_the_main_branch_is_configurable_and_a_foreign_blob_gives_no_url(self):
        root = self.repo(); self.merge(root, 'tidy', 8, 'Tidy', ['Tidy up (#4)'])
        self.cfg['merges'] = True; self.cfg['releases'] = {'main': 'trunk'}
        self.assertEqual(sources.load(self.cfg, None, root)['merges'], [])
        git(root, 'branch', '-m', 'main', 'trunk')
        self.cfg['links']['blob_base'] = 'https://example.test/blob/main/'
        m = sources.load(self.cfg, None, root)['merges']
        self.assertEqual((len(m), m[0]['url']), (1, ''))

    def test_not_a_git_repository_gives_no_merges(self):
        root = self.queue()
        self.cfg['merges'] = True
        self.assertEqual(sources.load(self.cfg, None, root)['merges'], [])


class CommandTests(Base):
    def docs(self, root):
        """The made-up project's documents, naming the queue's tickets by link to their files."""
        n = {'A': 1, 'B': 2, 'D': 4, 'M': 6}
        def link(m):
            i = n[m.group(1)]
            return f'[#{i}](../backlog/tickets/{i}.md)' if i % 2 else f'[#{i}](https://github.com/acme/atlas/blob/main/backlog/tickets/{i}.md)'
        (root / 'docs').mkdir(parents=True, exist_ok=True)
        for d in (F / 'docs').iterdir():
            text = re.sub(r'\[KEY-([A-Z])\]\(https://example\.test/t/KEY-[A-Z]\)', link, d.read_text())
            (root / 'docs' / d.name).write_text(re.sub(r'\(KEY-([A-Z])\)', lambda m: f'(#{n[m.group(1)]})', text))

    def build(self, root):
        out = self.tmp / 'out'
        r = subprocess.run([sys.executable, str(BUILD), '--config', str(self.write_config()), '--root', str(root), '--out', str(out)],
                           capture_output=True, text=True)
        return r, out

    def test_a_full_build_draws_every_ticket_once(self):
        root = self.queue(); self.docs(root)
        r, out = self.build(root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('checks passed: every ticket drawn once', r.stdout)
        self.assertEqual(len(json.loads((out / 'tickets/search.json').read_text())), 6)
        page = (out / 'index.html').read_text()
        self.assertIn('the ticket files in <code>backlog/</code>, which are the authority on every ticket', page)

    def build_with_shard_size(self, root, shard_bytes):
        """Runs build.py in this process with its SHARD_BYTES constant set to shard_bytes; returns (exit code, out)."""
        import contextlib, io
        out = self.tmp / 'out'
        src = BUILD.read_text(encoding='utf-8')
        old = 'SHARD_BYTES = 8 * 1024 * 1024'
        self.assertIn(old, src)
        code = compile(src.replace(old, f'SHARD_BYTES = {shard_bytes}', 1), str(BUILD), 'exec')
        argv, status = sys.argv, 0
        sys.argv = [str(BUILD), '--config', str(self.write_config()), '--root', str(root), '--out', str(out)]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                try: exec(code, {'__name__': '__main__', '__file__': str(BUILD)})
                except SystemExit as e: status = e.code or 0
        finally:
            sys.argv = argv
        return status, out

    def test_an_index_over_the_shard_size_is_split_and_every_entry_kept(self):
        root = self.queue(); self.docs(root)
        status, out = self.build_with_shard_size(root, 400)
        self.assertEqual(status, 0)
        top = json.loads((out / 'tickets/search.json').read_text())
        names = top['shards']
        self.assertGreater(len(names), 1)
        joined = []
        for n in names:
            text = (out / 'tickets' / n).read_text()
            self.assertLessEqual(len(text.encode('utf-8')), 400)
            joined += json.loads(text)
        self.assertEqual(len(joined), 6)
        rec = json.loads((out / 'tickets/built-files.json').read_text())['files']
        self.assertTrue(all('tickets/' + n in rec for n in names))

    def test_the_sharded_output_plans_within_the_limits_and_in_order(self):
        import plan
        root = self.queue(); self.docs(root)
        status, out = self.build_with_shard_size(root, 400)
        self.assertEqual(status, 0)
        names = json.loads((out / 'tickets/search.json').read_text())['shards']
        cfg = self.tmp / 'plan.json'; cfg.write_text(json.dumps({'out': str(out)}))
        r = subprocess.run([sys.executable, str(ATLAS), 'plan', '--config', str(cfg), '--root', str(root)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = json.loads(r.stdout)
        sent = [f['as'] for b in p['batches'] for f in b]
        self.assertEqual(sorted(sent), sorted(json.loads((out / 'tickets/built-files.json').read_text())['files']))
        self.assertTrue(all((out / s).stat().st_size <= plan.MAX_FILE for s in sent))
        self.assertTrue(all(len(b) <= plan.MAX_FILES for b in p['batches']))
        self.assertEqual(sent[0], 'index.html')                                 # a first publish
        # a republish where the page and the list changed, one file to a call
        live = {s: {'path': s, 'sha256': plan.sha256_file(out / s)} for s in sent}
        live['index.html']['sha256'] = live['tickets/search.json']['sha256'] = 'old'
        from unittest import mock
        with mock.patch.object(plan, 'MAX_FILES', 1):
            q = plan.make_plan(out, set(sent), live)
        order = [f['as'] for b in q['batches'] for f in b]
        self.assertEqual(order, ['tickets/search.json', 'index.html'])
        live = {s: {'path': s, 'sha256': 'old'} for s in sent}
        with mock.patch.object(plan, 'MAX_FILES', 1):
            order = [f['as'] for b in plan.make_plan(out, set(sent), live)['batches'] for f in b]
        self.assertEqual(order[-1], 'index.html')
        self.assertTrue(all(order.index('tickets/' + n) < order.index('tickets/search.json') for n in names))

    def test_a_build_needing_fewer_shards_removes_the_stale_ones(self):
        root = self.queue(); self.docs(root)
        status, out = self.build_with_shard_size(root, 400)
        self.assertEqual(status, 0)
        names = json.loads((out / 'tickets/search.json').read_text())['shards']
        self.assertGreater(len(names), 1)
        for n in names: self.assertTrue((out / 'tickets' / n).is_file())
        r, out2 = self.build(root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(out2, out)
        self.assertIsInstance(json.loads((out / 'tickets/search.json').read_text()), list)
        for n in names: self.assertFalse((out / 'tickets' / n).exists(), n)
        rec = json.loads((out / 'tickets/built-files.json').read_text())['files']
        self.assertFalse([f for f in rec if re.match(r'tickets/search\.\d+\.json$', f)])

    def test_a_ticket_file_link_is_a_reference_to_its_ticket(self):
        root = self.queue(); self.docs(root)
        r, out = self.build(root)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('the roadmap names tickets', r.stdout)     # every link named an existing ticket
        self.assertNotIn('[#', (out / 'index.html').read_text())    # and none was left as markdown

    def test_a_broken_queue_stops_the_build(self):
        root = self.queue({**GOOD, 2: ticket(2, release='v9')}); self.docs(root)
        r, out = self.build(root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("2.md: release: 'v9' not in releases.md", r.stderr)
        self.assertFalse((out / 'index.html').exists())

    def test_atlas_check(self):
        root = self.queue(); cfg = self.write_config()
        run = lambda *a: subprocess.run([sys.executable, str(ATLAS), 'check', '--config', str(cfg), *a], capture_output=True, text=True)
        r = run('--root', str(root))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, '5 tickets, 1 cancelled, 0 problems'))
        (root / 'backlog/tickets/2.md').write_text(ticket(2, blocked_by='[2]'))
        r = run('--root', str(root))
        self.assertEqual(r.returncode, 1)
        self.assertIn('2.md: blocked_by: blocked by itself', r.stdout)
        self.assertRegex(r.stdout.splitlines()[-1], r'^5 tickets, 1 cancelled, \d+ problems$')


if __name__ == '__main__':
    unittest.main()
