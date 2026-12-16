"""The skill's own tests: build the made-up project both ways and check the page and the folder. No network.
Usage: python3 tests/run.py   (exit code 0 when everything passes)"""
import json, pathlib, re, shutil, subprocess, sys, tempfile
K = pathlib.Path(__file__).resolve().parent.parent; F = K / 'tests/fixtures'; B = K / 'scripts/atlas_core/build.py'
tmp = pathlib.Path(tempfile.mkdtemp()); fails = []
def build(name, cfg, *extra):
    """The documents name tickets as KEY-A, KEY-B...: write them with this tracker's own keys first.
    Returns the build, index.html, and every ticket body the tickets/ folder holds (one string), and the folder."""
    key = (lambda m: '#' + str(ord(m.group(1)) - 64)) if cfg['source']['kind'] == 'github' else (lambda m: 'ACM-' + str(ord(m.group(1)) - 64))
    root = tmp / name; (root / 'docs').mkdir(parents=True, exist_ok=True)
    for d in (F / 'docs').iterdir(): (root / 'docs' / d.name).write_text(re.sub(r'KEY-([A-Z])', key, d.read_text()))
    c = tmp / f'{name}.json'; c.write_text(json.dumps(cfg)); out = tmp / f'{name}-out'
    r = subprocess.run([sys.executable, str(B), '--config', str(c), '--root', str(root), '--out', str(out), *extra], capture_output=True, text=True)
    page = (out / 'index.html').read_text() if (out / 'index.html').exists() else ''
    tj = ''
    for p in sorted((out / 'tickets').glob('*.json')) if (out / 'tickets').exists() else []:
        if p.name == 'built-files.json' or re.fullmatch(r'search(\.\d+)?\.json', p.name): continue
        d = json.loads(p.read_text()); tj += d['list'] + ''.join(v['main'] + v['rail'] for v in d['tickets'].values())
    return r, page, tj, out
def check(name, ok):
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok: fails.append(name)
def pg(h, pid):
    """One page's markup."""
    m = re.search(r'<section class="page" id="' + re.escape(pid) + r'".*?(?=<section class="page"|</div>\s*<script)', h, re.S)
    return m.group(0) if m else ''
base = {'project': 'Acme', 'docs': {'dir': 'docs'}, 'links': {'blob_base': 'https://example.test/blob/main/'}}

r, h, tj, out = build('github', {**base, 'source': {'kind': 'github', 'repo': 'acme/acme'}}, '--model', str(F / 'github.model.json'))
pages = re.findall(r'<section class="page" id="([^"]+)"', h)
sections = ('completed', 'current', 'planned', 'future', 'maintenance')
listing = [p for p in pages if p != 'ticket']
check('github: the build passes its own checks', r.returncode == 0 and 'checks passed' in r.stdout)
check('github: every #link in the ticket bodies, rails and lists (tickets/*.json) lands on something',
      set(re.findall(r'<a [^>]*href="#([^"]+)"', tj)) <= set(re.findall(r' id="([^"]+)"', h + tj)))
check('github: the output is a folder: index.html, tickets/<group>.json, search.json, built-files.json',
      all((out / f).is_file() for f in ('index.html', 'tickets/v0-2-0.json', 'tickets/search.json', 'tickets/built-files.json')))
built = json.loads((out / 'tickets/built-files.json').read_text()).get('files', []) if (out / 'tickets/built-files.json').exists() else []
check('github: built-files.json lists every file the build wrote', sorted(built) == sorted(str(p.relative_to(out)) for p in out.rglob('*') if p.is_file()))
rec = json.loads((out / 'tickets/built-files.json').read_text())
check('github: built-files.json records the plugin version and the commit ("" outside git)',
      rec.get('plugin') == json.loads((K / '.claude-plugin/plugin.json').read_text())['version'] and rec.get('commit') == '' and isinstance(rec.get('files'), list))
check('github: the search file holds every ticket', len(json.loads((out / 'tickets/search.json').read_text())) == 7)
check('github: the page follows its own #links and keeps a stack of views for ← Back', "addEventListener('click'" in h and 'views.pop()' in h and "addEventListener('popstate',route)" in h)
check('github: no web fonts, no request but the page\'s own folder', 'fonts.googleapis' not in h and '<link ' not in h and "fetch('tickets/" in h)
check('github: no-script fallback kept', "document.documentElement.classList.add('js')" in h and 'html:not(.js)' in h)
check('github: home, five sections, groups and one ticket view', pages[0] == 'home' and all(s in pages for s in sections) and 'ticket' in pages and len(pages) > 10)
def tabs(p): return re.findall(r'<a href="#(\w+)"( aria-current=\S+)?>([^<]*)</a>', re.search(r'<nav class="tabs-nav[^>]*>(.*?)</nav>', pg(h, p), re.S).group(1))
def subs(p):
    m = re.search(r'<nav class="subnav[^>]*aria-label="Work">(.*?)</nav>', pg(h, p), re.S)
    return re.findall(r'<a href="#(\w+)"( aria-current="page")?>(\w+)<span class="cnt">(\d+)</span></a>', m.group(1)) if m else []
check('github: the top bar is on every page, with two tabs: Home and Work', h.count('<header class="crumbs">') == len(pages) and all([(a, c) for a, _, c in tabs(p)] == [('home', 'Home'), ('current', 'Work')] for p in pages))
check('github: Work is current on a section page and on a page below a section, Home on the home page only',
      all(tabs(p)[1][1] and not tabs(p)[0][1] for p in (*sections, 'release-v0-2-0', 'ticket')) and tabs('home')[0][1] and not tabs('home')[1][1])
check('github: each work page has the Work sub-navigation, its own section current; the home page has none',
      all(sorted(s[0] for s in subs(p)) == sorted(sections) and [s[2] for s in subs(p)] == ['Completed', 'Current', 'Future', 'Maintenance', 'Planned'] for p in pages if p != 'home')
      and all([s[0] for s in subs(p) if s[1]] == [p] for p in sections) and [s[0] for s in subs('release-v0-2-0') if s[1]] and 'class="subnav' not in pg(h, 'home'))
check('github: the sub-navigation is alphabetical, carries the Work label, and is a column from 1100 px up',
      all([s[2] for s in subs(p)] == sorted(s[2] for s in subs(p)) and '<span class="sublab">Work</span>' in pg(h, p) for p in pages if p != 'home')
      and '@media (min-width:1100px){' in h and 'grid-template-columns:minmax(24px,1fr) 200px 32px' in h and 'flex-direction:column' in h)
check('github: the ticket view takes its sub-navigation current section from the page it was opened from', "$('.subnav [aria-current]',pg)" in h and "$('#ticket .subnav')" in h)
check('github: a sub-navigation count is the number its section header shows',
      all(re.search(r'<header class="phead"><h1>[^<]*</h1><span class="cnt">' + c + ' ', pg(h, a)) for a, _, _, c in subs('planned')))
check('github: a section page\'s count is plain muted text, not a pill, and its search names the section',
      all('class="pill' not in re.search(r'<header class="phead">.*?</header>', pg(h, a), re.S).group(0) and f'placeholder="Search {t}"' in pg(h, a) for a, t in (('completed', 'Completed Work'), ('current', 'Current Work'), ('planned', 'Planned Work'), ('future', 'Future Work')))
      and 'placeholder="Search every ticket by number, title or text"' in pg(h, 'home'))
check('github: the home page shows an eyebrow only when the settings name one', '<p class="eyebrow">' not in pg(h, 'home'))
check('github: the home tiles carry a left bar, the path is a timeline and the rows sit in one table', '.tile::before{' in h and '.path li::before{' in h and '.rows{display:flex;flex-direction:column;border:1px solid var(--rule)' in h)
check('github: one ← Back pill on every page below a section', h.count('class="back"') == len(pages) - 6 and '← Back' in pg(h, 'release-v0-2-0') and 'class="back"' not in pg(h, 'planned'))
check('github: the search with the six-pill legend is on every page that lists anything',
      all('class="psearch"' in pg(h, p) and pg(h, p).count('class="pill ') >= 6 for p in listing) and 'class="psearch"' not in pg(h, 'ticket'))
check('github: the legend\'s six words', all(x in pg(h, 'home') for x in ('>Ready<', '>Blocked<', '>Needs a decision<', '>In progress<', '>Closed<', '>Not yet designed<')))
check('github: no backhome link, breadcrumb, section card, dot key or dropdown filter', not any(x in h for x in ('backhome', 'class="home" href', 'scard', 'class="legend"', 'tctl', '<select', '<nav class="crumbs"')))
check('github: the home page is one card with the goal, five tiles, what is in progress and the path',
      pg(h, 'home').count('<section class="card') == 1 and pg(h, 'home').count('<div class="tile ') == 5 and 'class="goal"' in h and 'The path to the goal' in h and '<h2 class="sh">In progress</h2>' in h)
check('github: the tiles', all(x in h for x in ('Tickets closed', 'Being built now', 'Maintenance</span>', 'Designed and waiting', 'Not yet designed</span>')))
board = pg(h, 'release-v0-2-0')
check('github: a group\'s page is a board of five columns, Closed included', len(re.findall(r'<section class="bcol ', board)) == 5 and all(f'</span>{n}<span class="bn">' in board for n in ('Needs you', 'In progress', 'Ready', 'Blocked', 'Closed')))
check('github: an empty column says None.', 'None.' in board)
check('github: every ticket has one card', all(h.count(f'id="issue-{n}"') == 1 for n in (1, 2, 3, 4, 13, 14, 26)))
check('github: a ticket named by two roadmap items is drawn once, and an open release\'s board has no roadmap block of chips', h.count('id="issue-2"') == 1 and 'class="chip" href="#issue-2"' not in h)
check('github: states', all(x in h for x in ('kc prog', 'kc blocked', 'kc decide', 'kc ready', 'kc done')) and 'pill prog">In progress' in tj and 'Waits on' in tj)
check('github: a blocked card says what it waits on, in lowercase', 'waits on #1' in board and 'Waits on #1' not in board)
check('github: the goal comes from the spec, without its dated note', 'Acme finds anything a person owns' in h and 'Set 2026-01-02' not in h)
check('github: a release before the one being built, with no ticket, is history', 'id="history-v0-1-0"' in h and 'id="future-v0-1-0"' not in h)
check('github: the release being built is Current, the next is Planned', 'href="#release-v0-2-0"' in pg(h, 'current') and 'href="#release-v0-3-0"' in pg(h, 'planned') and 'release-v0-3-0' not in pg(h, 'current'))
check('github: a section\'s rows are compact: the version as a pill, a bar, n/m, the open ones as dots', 'class="pill s-prog">v0.2.0' in pg(h, 'current') and 'class="rn">1/3' in pg(h, 'current') and 'class="dc"' in pg(h, 'current'))
css_rows = h[h.index('the user\'s call of 2026-12-15'):h.index('</style>')] if 'the user\'s call of 2026-12-15' in h else ''
narrow = css_rows[css_rows.find('@media (max-width:820px)'):css_rows.find('@media (max-width:480px)')]
check('github: a section\'s rows stay on one line: subgrid at a narrow width, nothing moved to another line, only the title truncates',
      'grid-template-columns:subgrid' in narrow and 'auto minmax(0,1fr) auto auto' in narrow and 'flex-wrap' not in css_rows and 'grid-row' not in narrow
      and 'text-overflow:ellipsis' in css_rows and '.row .rt{' in css_rows)
check('github: Completed Work splits Feature work and Maintenance', 'Feature work' in pg(h, 'completed') and '>Maintenance</h2>' in pg(h, 'completed'))
check('github: closed maintenance sits under the branch that shipped it, with its record', 'id="maintenance-fixes"' in h and 'id="issue-13"' in pg(h, 'maintenance-fixes') and 'What shipped' in tj)
check('github: a record with no ticket sits under its merged branch', 'id="shipped-prototype"' in h and 'The first prototype' in pg(h, 'shipped-prototype'))
check('github: an open ticket with no release is shown', 'An orphan with no release' in pg(h, 'current-no-release') and 'id="current-no-release"' in h)
check('github: Future Work is a grid of cards, with a code, a state and the search', 'class="cgrid"' in pg(h, 'future-later') and 'class="fc idea"' in pg(h, 'future-later') and 'pill-code">D1<' in pg(h, 'future-later') and 'class="psearch"' in pg(h, 'future-later'))
check('github: an open release\'s board shows the board only, no roadmap-feature block', 'class="fc' not in board and '>Roadmap<' not in board and 'class="tks"' not in board)
pr = tmp / 'parts'; shutil.copytree(tmp / 'github', pr)
rm = (pr / 'docs/ROADMAP.md').read_text()
rm = rm.replace('- [ ] **D1 — Offline mode**: not designed.', '- [ ] **D1 — Offline mode**: not designed.\n  - [ ] **Sync queue**: still open.\n  - Plain ruling about storage.\n  - [x] **Cache**: settled.')
rm = rm.replace('- [ ] **D2 — Everything, everywhere**: the destination.', '- [ ] **D2 — Everything, everywhere**: the destination.\n  - [x] **Alpha**: done.\n  - [x] **Beta**: done.')
(pr / 'docs/ROADMAP.md').write_text(rm)
(tmp / 'parts.json').write_text(json.dumps({**base, 'source': {'kind': 'github', 'repo': 'acme/acme'}}))
subprocess.run([sys.executable, str(B), '--config', str(tmp / 'parts.json'), '--root', str(pr), '--out', str(tmp / 'parts-out'), '--model', str(F / 'github.model.json')], capture_output=True, text=True)
ph = pg((tmp / 'parts-out/index.html').read_text(), 'future-later')
d1 = ph[ph.find('Offline mode'):ph.find('Everything, everywhere')]; d2 = ph[ph.find('Everything, everywhere'):]
check('parts: Specced out comes before Still to spec, then Rulings and notes', 0 < d1.find('Specced out') < d1.find('Still to spec') < d1.find('Rulings and notes') and d1.count('class="part"') == 3)
check('parts: a card whose parts are all one kind shows no group headings', d2.count('class="part"') == 2 and 'ipgh' not in d2.split('</article>')[0])
check('github: a closed maintenance row of a merged branch shows the pull request\'s title after the branch chip, "<branch>:" removed',
      '<span class="pill s-ok">fixes</span><span class="rt">upkeep</span>' in pg(h, 'completed'))
comp_pages = [p for p in pages if p.startswith('completed-')]
check('github: a completed group page (if any) says "<n> closed" in its heading, in plain muted text, with no "of"', all(re.search(r'<header class="phead"><h1>[^<]*</h1><span class="cnt">\d+ closed</span>', pg(h, p)) and ' of ' not in re.search(r'<header class="phead">.*?</header>', pg(h, p), re.S).group(0) for p in comp_pages))
check('github: a release board says "k of n closed" beside its title as plain muted text, and its search names the release',
      re.search(r'<header class="phead"><h1>[^<]*</h1><span class="cnt">\d+ of \d+ closed</span></header>', board) and 'class="pill' not in re.search(r'<header class="phead">.*?</header>', board, re.S).group(0)
      and 'placeholder="Search v0.2.0&#x27;s tickets"' in board)
check('github: a ticket card is a coloured dot beside a blue key, with no coloured left bar', '.kn::before{' in h and 'color:var(--accent);font-variant-numeric' in h and 'border-left:3px solid var(--sc,var(--rule))' not in h)
check('github: the Back button is small and muted', re.search(r'\.back\{[^}]*min-height:28px[^}]*font-size:13px', h) is not None and 'border:1px solid var(--rule);border-radius:999px;background:var(--surface);color:var(--ink);font-weight:600}' not in h)
check('github: the home column is centred: only a page with the rail takes the rail\'s grid cell for its main', 'html.js .page:has(>.subnav)>.main{' in h and 'html.js .page>.main{' not in h)
check('github: the Not yet designed tile and its chips are pink, and the +N chip is left off a wide tile', '.tile.s-idea{--sc:var(--pink)}' in h and '@media (min-width:1100px){.tile .chip.more{display:none}}' in h and re.search(r'class="tile s-idea"', pg(h, 'home')))
check('github: a history or merged-branch entry in Completed Work is a chip and a title, like every other row',
      re.search(r'href="#shipped-prototype"><span class="pill s-done">prototype</span><span class="rt">The First Prototype</span>', pg(h, 'completed'))
      and re.search(r'href="#history-v0-1-0"><span class="pill s-done">v0.1.0</span><span class="rt">[^<]+</span>', pg(h, 'completed')))
# the list beside a ticket is the list of the page the ticket is on: the closed tickets of that branch or release, not the whole queue
cards = {}
for a, g in re.findall(r'<a class="kc [a-z ]*" id="(issue-[^"]+)" href="[^"]+" data-g="([^"]+)"', h): cards.setdefault(g, set()).add(a)
lists = {g: json.loads((out / f'tickets/{g}.json').read_text())['list'] for g in cards if (out / f'tickets/{g}.json').exists()}
check('github: the list beside a ticket holds the tickets of the page that lists it, and no others',
      len(cards) > 3 and set(lists) == set(cards) and all(set(re.findall(r'class="lr srow" href="#(issue-[^"]+)"', lists[g])) == cards[g] for g in cards))
gm = re.search(r'id="issue-13" href="#issue-13" data-g="([^"]+)"', h).group(1)
check('github: a closed maintenance ticket lists the closed tickets of its branch, headed "Closed · n", one truncated line each, no group name, nothing folded',
      cards[gm] == set(re.findall(r'id="(issue-\d+)"', pg(h, 'maintenance-fixes'))) and '>Closed · 1</h3>' in lists[gm] and 'Ready ·' not in lists[gm]
      and 'class="lh"' not in lists[gm] and '<details' not in lists[gm] and '.srow .lk{' in h and '.lt{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' in h)
sys.path.insert(0, str(K / 'scripts/atlas_core')); import render
mk = lambda n, o, pri: {'key': f'#{n}', 'title': f't{n}', 'anchor': f'issue-{n}', 'open': o, 'order': (pri, n)}
mixed = [mk(866, False, 0), mk(654, False, 2), mk(652, False, 2), mk(655, False, 2), mk(653, False, 2), mk(20, True, 1), mk(10, True, 2)]
lst = re.findall(r'href="#issue-(\d+)"', render.group_list(mixed))
check('a closed list reads by ticket number (#652..#866), an open one in the tracker\'s order', lst == ['20', '10', '652', '653', '654', '655', '866'])
check('a release page\'s description is not clamped on a phone, the home goal box is', 'clamp-n' not in ''.join(pg(h, p) for p in pages if p != 'home'))
check('github: Completed Work rows have no bar and no n/m', 'class="rbar"' not in pg(h, 'completed') and 'class="rn"' not in pg(h, 'completed'))
check('github: a completed page\'s roadmap-feature headings carry no count', 'class="pnc"' not in ''.join(pg(h, p) for p in comp_pages))
fut = pg(h, 'future')
check('github: Future Work rows show the section name first: Later, Ideas, Non-goals',
      all(re.search(r'class="row sx" href="#future-' + s + r'"><span class="pill s-idea">' + n + '</span>', fut) for s, n in (('later', 'Later'), ('ideas', 'Ideas'), ('non-goals', 'Non-goals'))))
sr = tmp / 'status'; shutil.copytree(tmp / 'github', sr)
(sr / 'docs/ROADMAP.md').write_text((sr / 'docs/ROADMAP.md').read_text().replace('- Dark mode.', '- *Built:* Dark mode. Then more.'))
(tmp / 'status.json').write_text(json.dumps({**base, 'source': {'kind': 'github', 'repo': 'acme/acme'}}))
subprocess.run([sys.executable, str(B), '--config', str(tmp / 'status.json'), '--root', str(sr), '--out', str(tmp / 'status-out'), '--model', str(F / 'github.model.json')], capture_output=True, text=True)
sf = pg((tmp / 'status-out/index.html').read_text(), 'future')
check('github: an Ideas row without a paragraph reads the first item titles, the *status:* prefix removed', re.search(r'href="#future-ideas"><span class="pill s-idea">Ideas</span><span class="rt">Dark mode</span>', sf) and 'Built' not in sf.partition('future-ideas')[2].partition('</a>')[0])
nr = tmp / 'names'; shutil.copytree(tmp / 'github', nr)
rm = (nr / 'docs/ROADMAP.md').read_text().replace('- Dark mode.', '- GGUF reading; the rest later.\n- A hermetic tiny model fixture (for tests).\n- *Idea:* CI running swift test. Soon.')
rm = rm.replace('- [ ] **D2 — Everything, everywhere**: the destination.', '- [ ] **D2 — Everything, everywhere**: the destination.\n- [ ] **D3 — Third**: x.\n- The whole harness. It runs everything: more.')
(nr / 'docs/ROADMAP.md').write_text(rm)
(tmp / 'names.json').write_text(json.dumps({**base, 'source': {'kind': 'github', 'repo': 'acme/acme'}}))
subprocess.run([sys.executable, str(B), '--config', str(tmp / 'names.json'), '--root', str(nr), '--out', str(tmp / 'names-out'), '--model', str(F / 'github.model.json')], capture_output=True, text=True)
nf = pg((tmp / 'names-out/index.html').read_text(), 'future')
check('github: a Future Work row names its items by one short-name rule: every item of Later, the first three of Ideas',
      '<span class="rt">GGUF reading, A hermetic tiny model fixture, CI running swift test</span>' in nf
      and '<span class="rt">Offline mode, Everything, everywhere, Third, The whole harness</span>' in nf)
check('github: a section row\'s dots show every state, zeros too, in the order decide, prog, ready, blocked',
      re.search(r'<span class="dots"><span class="dc"><span class="sd decide"></span>\d+</span><span class="dc"><span class="sd prog"></span>\d+</span>'
                r'<span class="dc"><span class="sd ready"></span>\d+</span><span class="dc"><span class="sd blocked"></span>\d+</span></span>', pg(h, 'current')))
(tmp / 'status.json').write_text(json.dumps({**base, 'maintenance': {'products': [['engine', 'Engine']]}, 'source': {'kind': 'github', 'repo': 'acme/acme'}}))
subprocess.run([sys.executable, str(B), '--config', str(tmp / 'status.json'), '--root', str(sr), '--out', str(tmp / 'prod-out'), '--model', str(F / 'github.model.json')], capture_output=True, text=True)
gb = lambda s: re.search(r'<p class="gblurb">(.*?)</p>', pg(s, 'maintenance'), re.S).group(1)
check('github: with products set the Maintenance blurb is the reference\'s alone; without, the roadmap\'s paragraphs follow',
      gb((tmp / 'prod-out/index.html').read_text()) == 'Planned upkeep outside any release, by the product it targets. Finished maintenance is under Completed Work.'
      and gb(h).startswith('Upkeep outside any release.') and len(gb(h)) > len('Upkeep outside any release.'))
check('github: ideas and non-goals are cards too','Dark mode' in pg(h, 'future-ideas') and 'Non-goal' in pg(h, 'future-non-goals'))
check('github: the ticket view: list, the six-chip row, Open Questions always, the Details rail',
      'Description</label>' in tj and 'Model Context</label>' in tj and 'Open Questions</label>' in tj and 'No open questions: every call on this ticket is settled.' in tj
      and '<h2>Details<' in tj and 'class="rh">Waits on' in tj and 'class="rh">Unblocks' in tj and 'class="lg"' in tj)
check('github: Details leaves out a row the tracker has no value for (no dash)', '<dt>Type</dt>' in tj and '<dd>—</dd>' not in tj)
check('github: Details shows Priority as P2, Type capitalised, the release as plain text; nothing waits is no box, not "Nothing"',
      '<dt>Priority</dt><dd>P2</dd>' in tj and '<dt>Type</dt><dd>Task</dd>' in tj and '<dt>Release</dt><dd>v0.2.0</dd>' in tj and '<dt>Release</dt><dd><a' not in tj
      and 'Nothing.' not in tj and 'class="none">Nothing' not in tj)
check('github: callout, table, nested list and task boxes are rendered', all(x in tj for x in ('class="callout note"', '<table>', '<ul><li>nested</li></ul>', 'class="box done"')))
check('github: a relative link goes to the code host, a fragment link is plain text', 'https://example.test/blob/main/docs/SPEC.md#sharing' in pg(h, 'future-ideas') and 'href="#later"' not in h)
check('github: no markdown left in the cards or the tickets', not re.search(r'\*\*[A-Za-z]', re.sub(r'<pre>.*?</pre>', '', h + tj, flags=re.S)))
check('github: the theme follows the system and has a default', 'prefers-color-scheme:dark' in h and 'prefers-color-scheme:light' in h and ':root{color-scheme:dark;' in h)

# the six chips, Given/Then and the mapping of headings, on a made-up ticket
sys.path.insert(0, str(K / 'scripts/atlas_core')); import render
t = {'key': '#9', 'anchor': 'issue-9', 'title': 'A thing: with a subtitle', 'url': 'https://example.test/9', 'open': True, 'kind': '', 'priority': '', 'group': '',
     'body': 'Intro text.\n\n## Acceptance criteria\n- Given a, then b\n- Given c\n- Then d\n- And more\n\n## Constraints\nNone.\n\n## Open questions\n- Which one?\n\n## Decision log\nWe chose x.\n\n## Test plan\nRun it.\n\n## Something else\nz\n'}
view = render.main(t); rl = render.rail(t)
check('chips: all six, in order, with their sections', [m for m in re.findall(r'class="chipl c-\w+"><span class="cd"></span>([^<]+)<', view)] == ['Description', 'Acceptance Criteria', 'Open Questions', 'Notes', 'Model Context', 'Testing'])
check('chips: headings map to their chip', all(re.search(rf'class="tp tp-{c}">.*{x}', view, re.S) for c, x in (('ac', 'Constraints'), ('oq', 'Which one'), ('notes', 'We chose x'), ('test', 'Run it'), ('ctx', 'Something else'))))
check('chips: Given/Then lines become a two-column table, the rest is All criteria', '<th>Given</th><th>Then</th>' in view and 'What done looks like' in view and 'All criteria' in view and '<td>a</td><td>b</td>' in view and '<td>c</td><td>d</td>' in view)
check('chips: the rest of the title is a muted subtitle, and an empty chip is left out', 'class="tsub">with a subtitle' in view and 'c-oq' in view and 'Notes' in view
      and 'c-notes' not in render.main({**t, 'body': 'Just text.'}) and 'c-oq' in render.main({**t, 'body': 'Just text.'}))
check('chips: the rail has no Type or Priority row when the tracker gave none', '<dt>Type</dt>' not in rl and '<dt>Priority</dt>' not in rl and '<dt>Status</dt>' in rl)
rl2 = render.rail({**t, 'kind': 'task', 'priority': 'p2', 'group': 'v0.2.0', 'url': 'https://example.test/blob/main/backlog/tickets/9.md', 'blocked_by': ['#1', '#2'], 'open_blockers': ['#1'], 'blocks': ['#3', '#4']}, 'release-v0-2-0', 'the ticket files')
check('chips: the rail shows P2, Task, the release as text, "<n>.md ↗", a small Waits on and Unblocks list and the footer counts',
      '<dt>Priority</dt><dd>P2</dd>' in rl2 and '<dt>Type</dt><dd>Task</dd>' in rl2 and '<dt>Release</dt><dd>v0.2.0</dd>' in rl2 and '>9.md ↗</a>' in rl2
      and 'class="rh">Waits on 1 open · 1 closed</span>' in rl2 and 'class="rh">Unblocks 2</span>' in rl2 and rl2.count('class="dep ') == 4 and '<p class="rcount">4 criteria · 1 open question</p>' in rl2)
check('chips: a ticket nothing blocks has no Waits on or Unblocks box, and a source that is not a file keeps its own label',
      'rgate' not in rl and 'Nothing' not in rl and 'On the tracker ↗' in rl)
check('chips: backticks in the subtitle (and the title) render as code', '<p class="tsub">with <code>code</code></p>' in render.main({**t, 'title': 'A `thing`: with `code`'}) and '<h1 class="tt">A <code>thing</code></h1>' in render.main({**t, 'title': 'A `thing`: with `code`'}))

r, j, jt, jout = build('jira', {**base, 'source': {'kind': 'jira'}, 'theme': 'light'}, '--tickets', str(F / 'jira-1.json'), str(F / 'jira-2.json'))
check('jira: the build passes its own checks', r.returncode == 0 and 'checks passed' in r.stdout)
check('jira: every ticket has one card, epics have none', all(j.count(f'id="issue-acm-{n}"') == 1 for n in (1, 2, 3, 4, 13, 14, 26, 50)) and 'id="issue-acm-100"' not in j)
check('jira: a subtask takes its parent story\'s release', 'id="issue-acm-50"' in pg(j, 'release-v0-2-0'))
check('jira: panel headings become coloured callouts inside their sections', 'class="callout note"' in jt and 'class="callout tip"' in jt and 'class="callout imp"' in jt)
check('jira: Acceptance Criteria and Notes sit under their chips; Given/Then is a table', 'Acceptance Criteria</label>' in jt and 'Notes</label>' in jt
      and 'What done looks like' in jt and '<th>Given</th><th>Then</th>' in jt and 'All criteria' in jt)
check('jira: a browse link and a bare key both point at the ticket', jt.count('<a class="ref" href="#issue-acm-1">ACM-1</a>') >= 2)
check('jira: words that only look like keys stay words', 'UTF-8 and SHA-256 are not tickets' in jt)
check('jira: an HTML body is read', '<strong>HTML</strong> body' in jt and '<li>one</li>' in jt)
check('jira: in progress comes from the status, blocked from a Blocks link', 'kc prog' in j and 'kc blocked' in j and 'class="rh">Waits on' in jt and re.search(r'class="dep \w+" href="#issue-acm-1"', jt))
check('jira: every ticket of a release is a card on its board, and a closed one has its record', 'id="issue-acm-1"' in pg(j, 'release-v0-2-0') and 'What shipped' in jt)
check('jira: the light theme is the default for a reader with no preference', ':root{color-scheme:light;' in j and 'prefers-color-scheme:dark' in j)
check('jira: the page names its authority', 'Jira, which is the authority on every ticket' in j)

r, _, _, _ = build('nojira', {**base, 'source': {'kind': 'jira'}})
check('a Jira source with no saved results stops with the reason', r.returncode != 0 and 'saved search results' in (r.stderr + r.stdout))
print(f'\n{len(fails)} failed' if fails else '\nall passed'); sys.exit(1 if fails else 0)
