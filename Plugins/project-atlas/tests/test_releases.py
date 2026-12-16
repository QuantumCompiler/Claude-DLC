"""Releases, the home page and the section pages of a files source, as the reference atlas draws them.
Temporary folders only; each project is a git repository made in one, with no global git settings and no network."""
import json, pathlib, re, subprocess, sys, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_files_source as T
from test_files_source import ticket, git

RELS = """# Releases

## v0.1.0
state: shipped

v0.1.0 — Foundations laid. The first release.

## v0.2.0
state: current
pr: 21
pr-status: in CI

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
        self.assertIn('href="#release-v0-2-0"', pg(h, 'current')); self.assertIn('href="#release-v0-3-0"', pg(h, 'current'))
        self.assertIn('href="#release-v0-4-0"', pg(h, 'planned')); self.assertNotIn('v0-2-0', pg(h, 'planned'))
        self.assertIn('1 of 1 closed; in review', pg(h, 'home')); self.assertIn('1 releases shipped', pg(h, 'home'))

    def test_every_released_version_tag_is_counted(self):
        _, h, _ = self.build({**TICKETS, **PATCHES}, self.TAG, tags=['v0.1.0', 'v0.2.1', 'v0.2.2'])
        home = pg(h, 'home')
        self.assertIn('3 releases shipped', home)                  # the patches count too
        self.assertIn('<span class="chip">v0.2.1</span><span class="chip">v0.2.2</span>', home)
        self.assertIn('<span class="chip more">+1</span>', home)

    def test_patch_tags_are_counted_under_the_default_rule(self):
        _, h, _ = self.build({**TICKETS, **PATCHES}, tags=['v0.1.0', 'v0.2.1', 'v0.2.2'])
        home = pg(h, 'home')
        self.assertRegex(home, r'[3-9] releases shipped')
        self.assertIn('<span class="chip">v0.2.1</span><span class="chip">v0.2.2</span>', home)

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

    OPEN = RELS.replace('state: current\npr: 21', 'state: open\npr: 21')
    CLOSED = RELS.replace('state: current\npr: 21', 'state: closed\npr: 21')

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


if __name__ == '__main__':
    unittest.main()
