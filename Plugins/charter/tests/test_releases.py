"""Releases, the home page and the section pages of a files source, as the reference atlas draws them.
Temporary folders only; each project is a git repository made in one, with no global git settings and no network."""
import json, os, pathlib, re, subprocess, sys, unittest, unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_files_source as T
from test_files_source import ticket, git

RELS = """# Releases

## v0.1.0
state: shipped

v0.1.0 — Foundations laid. The first release.

## v0.2.0
state: shipped
pr: 21
pr-status: merged

Search over everything. More words.

## v0.2.1
state: shipped

Maintenance Patch for a crash. Details.

## v0.2.2
state: shipped

Maintenance Patch for another crash.

## v0.3.0
state: current

Later work.

## v0.4.0
state: current

Even later.

## Maintenance
state: current

## Maintenance: Engine
state: current

## Maintenance: CLI
state: current
"""

TICKETS = {
    1: ticket(1, 'Index', release='v0.1.0', state='closed', closed='2026-01-05'),
    2: ticket(2, 'Query box', release='v0.2.0', state='closed', closed='2026-02-05'),
    3: ticket(3, 'Sharing', release='v0.3.0'),
    4: ticket(4, 'Export', release='v0.4.0'),
}
PATCHES = {
    5: ticket(5, 'A crash', release='v0.2.1', state='closed', closed='2026-02-06'),
    6: ticket(6, 'Another crash', release='v0.2.2', state='closed', closed='2026-02-07'),
}
MAINT = {
    7: ticket(7, 'Engine tidy', release='Maintenance: Engine', flags='[in-progress, in-review]'),
    8: ticket(8, 'Loose upkeep', release='Maintenance'),
}


def pg(h, pid):
    m = re.search(r'<section class="page" id="' + re.escape(pid) + r'".*?(?=<section class="page"|</div>\s*<script)', h, re.S)
    return m.group(0) if m else ''


class ReleaseBase(T.Base):
    def build(self, tickets, cfg=None, releases=RELS, tags=(), merge=None, roadmap=None):
        """A project of these tickets, made a git repository, built; returns (process, index.html, output folder)."""
        root = self.queue(tickets, releases); (root / 'docs').mkdir(exist_ok=True)
        if roadmap: (root / 'docs' / 'ROADMAP.md').write_text(roadmap, encoding='utf-8')
        git(root, 'init', '-q'); git(root, 'checkout', '-q', '-b', 'main'); git(root, 'add', '-A'); git(root, 'commit', '-q', '-m', 'Start')
        if merge:
            number, branch = merge
            git(root, 'checkout', '-q', '-b', branch); (root / f'{branch}.txt').write_text('x'); git(root, 'add', '-A'); git(root, 'commit', '-q', '-m', 'Work')
            git(root, 'checkout', '-q', 'main')
            git(root, 'merge', '-q', '--no-ff', '-m', f'Merge pull request #{number} from acme/{branch}', '-m', 'Search', branch)
        for t in tags: git(root, 'tag', t)
        self.cfg.update(cfg or {}); out = self.tmp / 'out'
        r = subprocess.run([sys.executable, str(T.BUILD), '--config', str(self.write_config()), '--root', str(root), '--out', str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r, (out / 'index.html').read_text(), out


class TagRuleTests(ReleaseBase):
    TAG = {'releases': {'shipped_by': 'tag'}}

    def test_closed_is_the_default_rule(self):
        _, h, _ = self.build(TICKETS, tags=['v0.1.0'])
        self.assertIn('id="completed-v0-2-0"', h); self.assertNotIn('id="release-v0-2-0"', h)

    def test_a_version_under_review_is_current(self):
        _, h, _ = self.build(TICKETS, self.TAG, tags=['v0.1.0'])
        self.assertIn('id="completed-v0-1-0"', h)                      # tagged: shipped
        self.assertIn('id="release-v0-2-0"', h); self.assertNotIn('id="completed-v0-2-0"', h)   # no tag, above the highest, closed: under review
        self.assertIn('href="#release-v0-2-0"', pg(h, 'current')); self.assertIn('href="#release-v0-3-0"', pg(h, 'planned'))   # v0.3.0 is not started
        self.assertIn('href="#release-v0-4-0"', pg(h, 'planned')); self.assertNotIn('v0-2-0', pg(h, 'planned'))
        self.assertIn('1 of 1 closed; in review', pg(h, 'home')); self.assertIn('1 releases shipped', pg(h, 'home'))

    def test_every_released_version_tag_is_counted(self):
        _, h, _ = self.build({**TICKETS, **PATCHES}, self.TAG, tags=['v0.1.0', 'v0.2.1', 'v0.2.2'])
        home = pg(h, 'home')
        self.assertIn('3 releases shipped', home)                  # the patches count too
        self.assertRegex(home, r'<a class="chip" href="#history-v0-2-1">v0.2.1</a><a class="chip" href="#history-v0-2-2">v0.2.2</a>|'
                               r'<a class="chip" href="#completed-v0-2-1">v0.2.1</a><a class="chip" href="#completed-v0-2-2">v0.2.2</a>')
        self.assertIn('<a class="chip more" href="#completed">+1</a>', home)

    def test_patch_tags_are_counted_under_the_default_rule(self):
        _, h, _ = self.build({**TICKETS, **PATCHES}, tags=['v0.1.0', 'v0.2.1', 'v0.2.2'])
        home = pg(h, 'home')
        self.assertRegex(home, r'[3-9] releases shipped')
        self.assertRegex(home, r'<a class="chip" href="#(history|completed)-v0-2-1">v0\.2\.1</a><a class="chip" href="#(history|completed)-v0-2-2">v0\.2\.2</a>')

    def test_a_version_below_the_highest_tag_is_not_under_review(self):
        _, h, _ = self.build(TICKETS, self.TAG, tags=['v0.2.0'])
        self.assertIn('id="completed-v0-1-0"', h); self.assertNotIn('id="release-v0-1-0"', h)
        self.assertIn('id="completed-v0-2-0"', h)

    def test_the_tag_pattern(self):
        _, h, _ = self.build(TICKETS, {'releases': {'shipped_by': 'tag', 'tag_pattern': 'rel-{version}'}}, tags=['v0.1.0'])
        self.assertIn('id="release-v0-1-0"', h)                         # "v0.1.0" is not a tag of this pattern: under review
        self.setUp(); _, h, _ = self.build(TICKETS, {'releases': {'shipped_by': 'tag', 'tag_pattern': 'rel-{version}'}}, tags=['rel-0.1.0'])
        self.assertIn('id="completed-v0-1-0"', h)


class CompletedTests(ReleaseBase):
    def test_patch_releases_are_maintenance_newest_first(self):
        _, h, _ = self.build({**TICKETS, **PATCHES})
        page = pg(h, 'completed'); feat, _, maint = page.partition('>Maintenance</h2>')
        self.assertIn('href="#completed-v0-1-0"', feat); self.assertNotIn('v0-2-1', feat)
        self.assertTrue(0 < maint.index('href="#completed-v0-2-2"') < maint.index('href="#completed-v0-2-1"'))
        self.assertIn('Everything finished, in two categories', page)

    def test_the_patch_marker_is_configurable(self):
        _, h, _ = self.build({**TICKETS, **PATCHES}, {'maintenance': {'patch_marker': 'Hotfix'}})
        self.assertIn('href="#completed-v0-2-1"', pg(h, 'completed').partition('Feature work')[2])
        self.assertNotIn('>Maintenance</h2>', pg(h, 'completed'))

    def test_rows_and_headings_say_only_how_many_closed(self):
        _, h, _ = self.build({**TICKETS, **PATCHES})
        page = pg(h, 'completed')
        self.assertNotIn('class="rbar"', page); self.assertNotIn('class="rn"', page)
        self.assertRegex(page, r'href="#completed-v0-1-0"><span class="pill s-done">v0.1.0</span><span class="rt">Foundations laid</span><span class="pill s-done">1 closed</span>')
        head = re.search(r'<header class="phead">.*?</header>', pg(h, 'completed-v0-2-0'), re.S).group(0)
        self.assertIn('>1 closed<', head); self.assertNotIn(' of ', head)
        self.assertNotIn('class="pnc"', pg(h, 'completed-v0-2-0'))                  # a roadmap-feature heading has no count

    def test_the_count_is_every_closed_ticket(self):
        _, h, _ = self.build({**TICKETS, **PATCHES})
        self.assertRegex(pg(h, 'completed'), r'class="cnt">4 finished')


class TitleTests(ReleaseBase):
    def test_a_release_is_titled_by_the_first_sentence_of_its_story(self):
        _, h, _ = self.build({**TICKETS, **PATCHES})
        self.assertIn('v0.1.0 · Foundations laid', pg(h, 'completed-v0-1-0'))     # the version is not said twice
        self.assertIn('v0.2.0 · Search over everything', pg(h, 'completed-v0-2-0'))
        self.assertIn('class="rt">Foundations laid<', pg(h, 'completed'))
        self.assertNotIn('Foundations laid', pg(h, 'home'))                       # the path shows the roadmap's tagline, not the story

    def test_a_release_page_lead_is_the_story_once_finished(self):
        _, h, _ = self.build(TICKETS)
        self.assertIn('Search over everything. More words.', pg(h, 'completed-v0-2-0'))
        self.assertNotIn('Later work.', pg(h, 'release-v0-3-0'))                  # a board shows the roadmap's words, not the story

    def test_the_brand(self):
        _, h, _ = self.build(TICKETS)
        self.assertIn('class="brand" href="#home">Acme Atlas<', h)
        self.setUp(); _, h, _ = self.build(TICKETS, {'brand': 'Acme Plans'})
        self.assertIn('class="brand" href="#home">Acme Plans<', h)


class MaintenanceTests(ReleaseBase):
    PRODUCTS = {'maintenance': {'products': [['engine', 'Engine'], ['cli', 'CLI'], ['ios', 'iOS']]}}

    def test_the_files_source_labels_a_product(self):
        root = self.queue({**TICKETS, **MAINT}, RELS)
        by = {t['key']: t for t in T.sources.files(self.cfg, root)['tickets']}
        self.assertIn('product:engine', by['#7']['labels']); self.assertIn('in-review', by['#7']['labels'])
        self.assertEqual([l for l in by['#8']['labels'] if l.startswith('product:')], [])

    def test_one_board_per_product(self):
        _, h, _ = self.build({**TICKETS, **MAINT}, self.PRODUCTS)
        m = pg(h, 'maintenance')
        self.assertIn('Planned upkeep outside any release, by the product it targets.', m)
        self.assertIn('href="#maintenance-engine"', m); self.assertIn('1 planned', m)
        self.assertEqual(m.count('Nothing planned'), 2); self.assertIn('No product named yet', m)
        self.assertIn('id="issue-7"', pg(h, 'maintenance-engine')); self.assertIn('id="issue-8"', pg(h, 'maintenance-unassigned'))
        self.assertIn('No maintenance is planned for this product.', pg(h, 'maintenance-cli'))
        self.assertRegex(m, r'class="cnt">2 planned')

    def test_no_product_named_yet_only_when_a_ticket_has_none(self):
        _, h, _ = self.build({k: v for k, v in {**TICKETS, **MAINT}.items() if k != 8}, self.PRODUCTS)
        self.assertNotIn('No product named yet', h); self.assertNotIn('maintenance-unassigned', h)

    def test_without_products_it_is_grouped_as_before(self):
        _, h, _ = self.build({**TICKETS, **MAINT})
        self.assertIn('id="maintenance-open"', h); self.assertNotIn('Nothing planned', h)


class InProgressTests(ReleaseBase):
    def test_building_and_in_review(self):
        tickets = {**TICKETS, **MAINT, 3: ticket(3, 'Sharing', release='v0.3.0', flags='[in-progress]')}
        _, h, _ = self.build(tickets)
        home = pg(h, 'home')
        self.assertRegex(home, r'Sharing</span><span class="stage">Building<'); self.assertRegex(home, r'Engine tidy</span><span class="stage">In review<')
        self.assertIn("as of this page's last build", home)

    def test_nothing_in_progress(self):
        _, h, _ = self.build(TICKETS)
        self.assertIn('Nothing is in progress right now.', pg(h, 'home'))

    OPEN = RELS.replace('state: shipped\npr: 21\npr-status: merged', 'state: open\npr: 21\npr-status: in CI')
    CLOSED = RELS.replace('state: shipped\npr: 21', 'state: closed\npr: 21')

    def test_a_pull_request_line(self):
        _, h, _ = self.build({**TICKETS, 3: ticket(3, 'Sharing', release='v0.3.0', flags='[in-progress]')}, releases=self.OPEN)
        home = pg(h, 'home')
        self.assertIn('v0.2.0: <a href="https://github.com/acme/atlas/pull/21">pull request 21</a> <span class="pill prstat">in CI</span>', home)
        self.assertIn('Stages and pull request status as of', home)
        self.assertNotIn('pull request 11', home)

    def test_a_closed_and_released_release_has_no_line(self):
        _, h, _ = self.build(TICKETS, releases=self.CLOSED)
        home = pg(h, 'home')
        self.assertNotIn('pull request 21', home)
        self.assertNotIn("as of this page's last build", home)               # no line and nothing in progress: no note

    def test_a_release_not_yet_shipped_keeps_its_line(self):
        rels = RELS.replace('state: current\n\nLater work.', 'state: closed\npr: 31\npr-status: ready to merge\n\nLater work.')
        _, h, _ = self.build(TICKETS, releases=rels)
        self.assertIn('v0.3.0: <a href="https://github.com/acme/atlas/pull/31">pull request 31</a>', pg(h, 'home'))

    def test_a_merge_in_git_says_merged(self):
        self.setUp()
        _, h, _ = self.build(TICKETS, {'merges': True}, releases=self.OPEN, merge=(21, 'search'))
        self.assertIn('<span class="pill prstat">merged</span>', pg(h, 'home'))


class TaglineTests(ReleaseBase):
    ROAD = '# Roadmap\n\n### v0.1.0 — Early days\n\nx\n\n### v0.3.0 — sharing\n\nx\n\n### v0.4.0\n\nx\n'

    def test_the_path_and_the_tile_show_the_roadmap_tagline(self):
        _, h, _ = self.build(TICKETS, roadmap=self.ROAD)
        home = pg(h, 'home')
        self.assertIn('<span class="sn">v0.1.0</span><span class="stg">Early days</span>', home)
        self.assertIn('sharing · 0 of 1 closed', home)
        self.assertNotIn('Search over everything', home)                       # the story is not used here

    def test_nothing_shows_when_the_roadmap_gives_no_tagline(self):
        _, h, _ = self.build(TICKETS, roadmap=self.ROAD)
        home = pg(h, 'home')
        self.assertIn('<span class="sn">v0.4.0</span><span class="stg"></span>', home)
        self.setUp(); _, h, _ = self.build(TICKETS)
        self.assertIn('<span class="ts">0 of 1 closed', pg(h, 'home'))        # no roadmap: no tagline, no " · "


class PathTests(ReleaseBase):
    def test_planned_releases_fold_after_the_limit(self):
        _, h, _ = self.build(TICKETS, {'path': {'planned_shown': 0}})
        self.assertIn('1 more releases', pg(h, 'home')); self.assertIn('v0.4.0 to v0.4.0, designed and waiting', pg(h, 'home'))
        self.setUp(); _, h, _ = self.build(TICKETS)
        self.assertNotIn('more releases', pg(h, 'home'))

    def test_every_shipped_release_is_listed_by_default(self):
        _, h, _ = self.build({**TICKETS, **PATCHES})
        home = pg(h, 'home')
        for v in ('v0.1.0', 'v0.2.0', 'v0.2.1', 'v0.2.2'): self.assertIn(f'<span class="sn">{v}</span>', home)
        self.assertNotIn('earlier releases', home)


class SovereignMatchTests(ReleaseBase):
    """Where the page differed from the reference's: Future Work cards, the Designed and waiting chips, Ideas, Details."""
    LATER = """# Roadmap

### Later

- [ ] **D1 — Offline mode**: not designed.
  - [x] **Sync** the engine.
  - **Cache** (designed in part) half of it.
  - **Index** (designed in v0.3.0) done.
  - [ ] **Queue**: not drafted.
  - **Locks**: still open.
  - Ruled: no accounts.
  - [Sharing](backlog/tickets/3.md) — waits on sharing.
- [ ] **D2 — Other**: see [a](backlog/tickets/1.md) and [b](backlog/tickets/3.md).
- [ ] **D3 — Third**: nothing yet.
"""

    def test_every_sub_item_is_a_part_grouped_and_labelled(self):
        _, h, _ = self.build(TICKETS, roadmap=self.LATER)
        later = pg(h, 'future-later'); d1 = later[later.find('Offline mode'):later.find('Other')]
        self.assertTrue(0 < d1.find('Specced out') < d1.find('Still to spec') < d1.find('Rulings and notes'))
        self.assertEqual(d1.count('class="part"'), 7)                      # the sub-item naming a ticket is a part too
        self.assertRegex(d1, r'class="pnc">7<')
        for pill in ('Designed in part', 'Designed', 'Not drafted', 'Ruled', 'Note'): self.assertIn(f'>{pill}</span>', d1)
        specced = d1[d1.find('Specced out'):d1.find('Still to spec')]
        self.assertIn('<b>Sync</b>', specced); self.assertIn('<b>Index</b>', specced); self.assertNotIn('<b>Cache</b>', specced)
        self.assertEqual(re.findall(r'<b>Locks</b></div>', d1), ['<b>Locks</b></div>'])      # no pill without a sign
        self.assertIn('1 open', d1)

    def test_a_card_is_never_closed_and_lists_open_tickets_first(self):
        _, h, _ = self.build(TICKETS, roadmap=self.LATER)
        later = pg(h, 'future-later'); d2 = later[later.find('Other'):later.find('Third')]
        self.assertIn('>1 open</span>', d2); self.assertNotIn('class="fc done', later)
        self.assertRegex(d2, r'>#3</a>\s*<a[^>]*>#1</a>')
        d3 = later[later.find('Third'):]
        self.assertIn('>Not yet designed</span>', d3)

    def test_the_planned_tile_chips_carry_their_open_counts(self):
        _, h, _ = self.build(TICKETS)
        home = pg(h, 'home')
        self.assertRegex(home, r'<a class="chip" href="#release-v0-4-0">v0\.4\.0<span>1</span></a>')
        self.assertIn('<div class="tile s-warn"><a class="tlink" href="#planned">', home)   # the tile is a div, its label and figure one link

    def test_tile_links_and_chips_point_at_existing_pages(self):
        _, h, _ = self.build(TICKETS)
        home = pg(h, 'home')
        self.assertNotIn('<a class="tile', home)
        hrefs = re.findall(r'href="#([^"]+)"', home[home.find('class="tiles'):home.find('class="tiles') + home[home.find('class="tiles'):].find('</div></div>') + 1])
        self.assertTrue(hrefs)
        for href in hrefs:
            self.assertIn(f'id="{href}"', h)

    def test_the_closed_chips_go_to_completed_work_or_stay_spans(self):
        TAG = {'releases': {'shipped_by': 'tag'}}
        _, h, _ = self.build(TICKETS, TAG, releases=RELS + '\n## v9.9.9\nstate: current\n', tags=['v0.1.0', 'v0.3.0', 'v9.9.9'])
        home = pg(h, 'home'); tile = home[home.find('Tickets closed'):home.find('Maintenance</span>')]
        self.assertNotIn('href="#release-v0-3-0"', tile)            # tagged but still open: no Completed Work page
        self.assertIn('<span class="chip">v9.9.9</span>', tile)      # no page at all
        self.assertIn('<a class="chip more" href="#completed">+1</a>', tile)
        self.setUp(); _, h, _ = self.build(TICKETS, TAG, tags=['v0.1.0', 'v0.3.0'])
        tile = pg(h, 'home'); tile = tile[tile.find('Tickets closed'):tile.find('Maintenance</span>')]
        self.assertIn('<span class="chip">v0.3.0</span>', tile)
        self.assertRegex(tile, r'<a class="chip" href="#(history|completed)-v0-1-0">v0\.1\.0</a>')

    def test_the_maintenance_finished_text_is_a_link_only_when_work_is_finished(self):
        done = {9: ticket(9, 'Done upkeep', release='Maintenance', state='closed', closed='2026-02-08')}
        _, h, _ = self.build({**TICKETS, **MAINT, **done})
        self.assertIn('<a href="#maintenance">1 finished</a>', pg(h, 'home'))
        self.setUp(); _, h, _ = self.build({**TICKETS, **MAINT})
        home = pg(h, 'home')
        self.assertIn('0 finished', home); self.assertNotIn('>0 finished</a>', home)

    NOTYET = """# Roadmap

### Later

- [ ] **A1 — Alpha**: x.
- [ ] **A2 — Beta**: y.
- [ ] **A3 — Gamma**: z.
"""

    def test_the_not_yet_designed_chip_and_more_go_to_future(self):
        _, h, _ = self.build(TICKETS, roadmap=self.NOTYET)
        home = pg(h, 'home')
        self.assertRegex(home, r'<a class="chip" href="#future">[^<]+</a>')
        self.assertIn('<a class="chip more" href="#future">+2</a>', home)

    def test_the_count_sits_inside_its_chip_with_a_gap(self):
        _, h, _ = self.build(TICKETS)
        self.assertIn('.tc .chip span{margin-left:5px;', h)
        self.assertRegex(pg(h, 'home'), r'<a class="chip" href="#release-v0-4-0">v0\.4\.0<span>1</span></a>')

    IDEAS = """# Roadmap

## Ideas

- *Designed:* Dark mode; follows the system.
- *Built:* Export. Done.
- A plain `code` title (see x): more words.
"""

    def test_an_idea_takes_its_status_as_its_pill(self):
        _, h, _ = self.build(TICKETS, roadmap=self.IDEAS)
        ideas = pg(h, 'future-ideas')
        self.assertIn('<h4>Dark mode</h4><span class="pill decide">Designed</span>', ideas)
        self.assertIn('follows the system.', ideas); self.assertNotIn('*Designed', ideas); self.assertNotIn('Designed:', ideas)
        self.assertIn('<span class="pill ready">Built</span>', ideas)
        self.assertIn('<h4>A plain <code>code</code> title</h4><span class="pill idea">Idea</span>', ideas)
        self.assertIn('more words.', ideas)

    def test_details_say_opened_for_an_open_ticket_and_closed_for_a_closed_one(self):
        _, _, out = self.build(TICKETS)
        text = ''.join(p.read_text() for p in (out / 'tickets').glob('*.json'))
        self.assertIn('<dt>Opened</dt><dd>2026-01-01</dd>', text); self.assertIn('<dt>Closed</dt><dd>2026-01-05</dd>', text)
        self.assertNotIn('<dt>Updated</dt>', text)


class SharedVersionTests(ReleaseBase):
    """Releases with one version number keep the order of releases.md, whatever Python's hash seed."""
    CFG = {'release_pattern': r'^\D*(\d+)\.(\d+)(?:\.(\d+))?$'}
    RELEASES = '# Releases\n' + ''.join(f'\n## {n} 1.0\nstate: current\n\nWords.\n' for n in ('Zeta', 'Alpha', 'Mid', 'Beta'))

    def building(self, tickets):
        seen = set()
        for seed in ('0', '1', '2', '3', '4', '5'):
            with unittest.mock.patch.dict(os.environ, {'PYTHONHASHSEED': seed}):
                self.setUp()
                _, _, out = self.build(tickets, self.CFG, releases=self.RELEASES)
            seen.add(json.loads((out / 'tickets' / 'built-files.json').read_text())['summary']['building'])
        return seen

    def test_the_first_in_releases_md_is_the_next_one(self):
        tickets = {n: ticket(n, release=f'{name} 1.0') for n, name in enumerate(('Alpha', 'Zeta', 'Mid'), 1)}
        self.assertEqual(self.building(tickets), {''})                     # nothing is started
        self.setUp(); _, h, _ = self.build(tickets, self.CFG, releases=self.RELEASES)
        self.assertRegex(pg(h, 'home'), r'Next release, not started</span><span class="tn">Zeta 1\.0<')

    def test_the_one_with_work_under_way_is_being_built(self):
        tickets = {1: ticket(1, release='Zeta 1.0'), 2: ticket(2, release='Mid 1.0', flags='[in-progress]')}
        self.assertEqual(self.building(tickets), {'Mid 1.0'})


class BeingBuiltTests(ReleaseBase):
    """What counts as being built, and which questions wait for the user."""
    ASK = T.ASK
    RELEASES = '# Releases\n' + ''.join(f'\n## {v}\nstate: current\n\nWords.\n' for v in ('v1.0.0', 'v1.1.0', 'v1.2.0'))

    def summary(self, tickets, releases=None):
        self.setUp()
        _, h, out = self.build(tickets, releases=releases or self.RELEASES)
        return json.loads((out / 'tickets' / 'built-files.json').read_text())['summary'], h

    def test_an_unstarted_release_is_the_next_one_not_being_built(self):
        s, h = self.summary({1: ticket(1, release='v1.0.0'), 2: ticket(2, release='v1.1.0')})
        self.assertEqual(s['building'], '')
        self.assertIn('Next release, not started', pg(h, 'home')); self.assertNotIn('Being built now', pg(h, 'home'))
        self.assertIn('the next one, v1.0.0, is not started', pg(h, 'current'))

    def test_a_closed_ticket_is_work_under_way(self):
        s, _ = self.summary({1: ticket(1, release='v1.0.0'), 2: ticket(2, release='v1.1.0'),
                             3: ticket(3, release='v1.1.0', state='closed', closed='2026-02-01')})
        self.assertEqual(s['building'], 'v1.1.0')

    def test_a_cancelled_ticket_is_not(self):
        s, _ = self.summary({1: ticket(1, release='v1.0.0'), 2: ticket(2, release='v1.0.0', state='cancelled', closed='2026-02-01')})
        self.assertEqual(s['building'], '')

    def test_an_open_pull_request_still_to_merge_is_being_built(self):
        rels = self.RELEASES.replace('## v1.0.0\nstate: current', '## v1.0.0\nstate: open\npr: 9\npr-status: in CI')
        s, _ = self.summary({1: ticket(1, release='v1.0.0', state='closed', closed='2026-02-01'), 2: ticket(2, release='v1.1.0')}, rels)
        self.assertEqual(s['building'], 'v1.0.0')

    def closed_with(self, lines):
        """The summary for v1.0.0, state closed with these lines, all its tickets closed."""
        rels = self.RELEASES.replace('## v1.0.0\nstate: current', '## v1.0.0\nstate: closed\n' + lines)
        return self.summary({1: ticket(1, release='v1.0.0', state='closed', closed='2026-02-01'), 2: ticket(2, release='v1.1.0')}, rels)[0]

    def test_a_closed_release_whose_pull_request_is_still_to_merge_is_being_built(self):
        for status in ('draft', 'in CI', 'ready to merge'):
            self.assertEqual(self.closed_with(f'pr: 814\npr-status: {status}')['building'], 'v1.0.0', status)

    def test_a_closed_release_with_a_merged_pull_request_is_not(self):
        self.assertEqual(self.closed_with('pr: 814\npr-status: merged')['building'], '')

    def test_a_pr_line_with_no_status_is_refused(self):
        probs = self.problems({1: ticket(1, release='v1.0.0')}, self.RELEASES.replace('## v1.0.0\nstate: current', '## v1.0.0\nstate: closed\npr: 814'))
        self.assertIn('releases.md: v1.0.0: pr-status: missing', probs)

    def test_a_release_kept_for_later(self):
        rels = self.RELEASES.replace('## v1.0.0\nstate: current', '## v1.0.0\nstate: current\nlater: yes')
        closed = ticket(3, release='v1.0.0', state='closed', closed='2026-02-01')
        s, h = self.summary({1: ticket(1, release='v1.0.0'), 2: ticket(2, release='v1.1.0'), 3: closed}, rels)
        self.assertEqual(s['building'], '')
        self.assertIn('the next one, v1.1.0, is not started', pg(h, 'current'))
        self.assertNotIn('later: yes', h)
        s, _ = self.summary({1: ticket(1, release='v1.0.0', flags='[in-progress]'), 2: ticket(2, release='v1.1.0')}, rels)
        self.assertEqual(s['building'], 'v1.0.0')

    def test_the_later_line_takes_only_yes(self):
        probs = self.problems({1: ticket(1, release='v1.0.0')}, self.RELEASES.replace('## v1.0.0\nstate: current', '## v1.0.0\nstate: current\nlater: soon'))
        self.assertIn("releases.md: v1.0.0: later: 'soon' is not 'yes'", probs)

    def test_only_questions_of_the_releases_being_built_or_next_need_you(self):
        ask = lambda n, v: ticket(n, release=v, flags='[needs-decision]', body=self.ASK)
        s, _ = self.summary({1: ticket(1, release='v1.0.0', flags='[in-progress]'), 2: ask(2, 'v1.0.0'), 3: ask(3, 'v1.1.0'),
                             4: ask(4, 'v1.2.0'), 5: ask(5, 'Maintenance')}, self.RELEASES + '\n## Maintenance\nstate: current\n')
        self.assertEqual(s['needs_you'], 2)

    def test_split_first_is_not_a_question(self):
        s, h = self.summary({1: ticket(1, release='v1.0.0', flags='[split-first]'), 2: ticket(2, release='v1.0.0', flags='[in-progress]')})
        self.assertEqual(s['needs_you'], 0)
        board = pg(h, 'release-v1-0-0')
        self.assertIn('<a class="kc blocked" id="issue-1"', board); self.assertNotIn('<a class="kc decide"', board)
        self.assertIn('1 to be split first', pg(h, 'home'))


class MergedTests(ReleaseBase):
    """Closed tickets are not enough: the merge has to show."""
    OPEN = '# Releases\n\n## v0.3.0\nstate: open\n\nWords.\n'
    CLOSED = OPEN.replace('state: open', 'state: closed')
    DONE = {1: ticket(1, release='v0.3.0', state='closed', closed='2026-02-01')}

    def summary(self, out):
        return json.loads((out / 'tickets' / 'built-files.json').read_text())['summary']

    def again(self, out):
        """Build the project of self.build once more, as its files and refs stand now."""
        r = subprocess.run([sys.executable, str(T.BUILD), '--config', str(self.write_config()), '--root', str(self.tmp / 'repo'), '--out', str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return self.summary(out)['building']

    def commit_releases(self, text, message):
        root = self.tmp / 'repo'
        (root / 'backlog' / 'releases.md').write_text(text, encoding='utf-8'); git(root, 'commit', '-q', '-am', message)

    def test_all_closed_and_an_open_section_is_under_review(self):
        _, h, out = self.build(self.DONE, releases=self.OPEN)
        self.assertEqual(self.summary(out)['building'], 'v0.3.0')
        self.assertIn('id="release-v0-3-0"', h); self.assertIn('No release has shipped yet', pg(h, 'home'))
        self.assertIn('1 of 1 closed; in review', pg(h, 'home'))

    def test_closed_on_the_branch_only_then_on_the_default_branch(self):
        _, _, out = self.build(self.DONE, releases=self.OPEN)
        root = self.tmp / 'repo'
        git(root, 'checkout', '-q', '-b', 'release'); self.commit_releases(self.CLOSED, 'Close')
        self.assertEqual(self.again(out), 'v0.3.0')
        git(root, 'checkout', '-q', 'main'); git(root, 'merge', '-q', '--no-ff', '-m', 'Merge', 'release')
        git(root, 'checkout', '-q', '--detach', 'HEAD~1')
        self.assertEqual(self.again(out), '')

    def test_a_tag_of_the_release_is_enough_and_a_foreign_one_is_ignored(self):
        _, h, out = self.build(self.DONE, releases=self.OPEN, tags=['v0.3.0', 'v2.6'])
        self.assertEqual(self.summary(out)['building'], '')
        self.assertIn('1 releases shipped', pg(h, 'home')); self.assertNotIn('v2.6', h)

    def test_a_ticked_roadmap_is_not_a_merge(self):
        road = '# Roadmap\n\n### v0.3.0\n\n- [x] **A1 — Alpha**: x.\n'
        _, _, out = self.build(self.DONE, releases=self.OPEN, roadmap=road)
        self.assertEqual(self.summary(out)['building'], 'v0.3.0')

    def test_a_shorter_tag_does_not_name_the_release(self):
        rels = self.OPEN.replace('v0.3.0', 'v1.0.0')
        _, _, out = self.build({1: ticket(1, release='v1.0.0', state='closed', closed='2026-02-01')}, releases=rels, tags=['v1.0'])
        self.assertEqual(self.summary(out)['building'], 'v1.0.0')

    def test_an_unnamed_tag_below_every_release_still_counts(self):
        _, h, _ = self.build(self.DONE, {'releases': {'shipped_by': 'tag'}}, releases=self.OPEN, tags=['v0.0.1', 'v0.3.0', 'v2.6'])
        home = pg(h, 'home')
        self.assertIn('2 releases shipped', home); self.assertIn('v0.0.1', home); self.assertNotIn('v2.6', home)

    def test_a_foreign_tag_does_not_hide_a_version_under_review(self):
        _, _, out = self.build(self.DONE, {'releases': {'shipped_by': 'tag'}}, releases=self.OPEN, tags=['v2.6'])
        self.assertEqual(self.summary(out)['building'], 'v0.3.0')

    def test_shipped_by_tag_with_the_releases_tags(self):
        _, _, out = self.build(self.DONE, {'releases': {'shipped_by': 'tag'}}, releases=self.OPEN, tags=['v0.3.0'])
        self.assertEqual(self.summary(out)['building'], '')

    def test_with_no_git_closed_tickets_are_enough(self):
        root = self.queue(self.DONE, self.OPEN); out = self.tmp / 'out'
        self.assertEqual(self.again(out), '')
        self.assertIsNone(T.sources.on_main(self.cfg, root))


if __name__ == '__main__':
    unittest.main()
