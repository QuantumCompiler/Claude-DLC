"""Builds a Project Atlas: a folder holding one self-contained page that says where a project stands
against its goal, and every ticket of its work queue, whole.

Usage:
  python3 build.py --config atlas.json --out <dir> [--root <repo>] [--tickets <file> ...]
                   [--dump model.json] [--model model.json]

  --config   the project's settings (see assets/atlas.example.json)
  --out      the folder to write: <dir>/index.html, and <dir>/tickets/ with one JSON per group (its
             tickets' rendered bodies, loaded when a ticket is shown), search.json (the home search) and
             built-files.json (every file the build wrote). Serve the folder to look at it; it is not
             committed as one file, it is published as a version of the artifact
  --root     the repository the settings' paths are relative to (default: the current directory)
  --tickets  saved Jira search results, one or more JSON files (a Jira source only)
  --dump     also write the tickets model that was read, as JSON
  --model    build from a model written by --dump instead of asking the tracker (tests, replays)

The page (assets/style.css is how it looks): a top bar on every page; a home page (one card: the
goal, five stat tiles, what is in progress, the path to the goal); one page per section, as a compact
list of groups; one page per group (a board of five columns, or cards for closed and roadmap-only work);
and every ticket as a view of its own, with a ← Back pill that returns through the views visited:
  Completed Work  finished release work: fully closed groups, and entries in the record of finished
                  work that have no ticket, by the merged branch that carried them; closed maintenance
  Current Work    the release being built: the lowest version with an open ticket, and any release
                  with a ticket in progress; open tickets that belong to no release
  Planned Work    later releases whose tickets are written
  Future Work     roadmap items with no ticket yet, then ideas and non-goals, as cards
  Maintenance     tickets outside any release: open ones, then closed ones by the branch that shipped them
The roadmap's words come from the roadmap document; every ticket comes from the tracker, which stays
the authority. Standard library only.
"""
import argparse, datetime, html, json, pathlib, posixpath, re, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render, sources

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('--config', required=True); ap.add_argument('--out', required=True); ap.add_argument('--root', default='.')
ap.add_argument('--tickets', nargs='*'); ap.add_argument('--dump'); ap.add_argument('--model')
A = ap.parse_args()
CFG = json.loads(pathlib.Path(A.config).read_text()); ROOT = pathlib.Path(A.root).resolve()
def opt(path, default=None):
    cur = CFG
    for k in path.split('.'):
        if not isinstance(cur, dict) or k not in cur: return default
        cur = cur[k]
    return cur
KIND = CFG['source']['kind']
KEYP = opt('source.key_pattern') or (r'#\d+' if KIND in ('github', 'files') else r'[A-Z][A-Z0-9]+-\d+')
CFG['_key_pattern'] = KEYP
SRC_NAME = opt('source.name') or {'github': 'GitHub', 'files': 'the ticket files'}.get(KIND, 'Jira')
PANELS = {k.lower(): v for k, v in (opt('panels') or ({'description': 'note', 'acceptance criteria': 'tip', 'constraints': 'warn', 'notes': 'imp'} if KIND == 'jira' else {})).items()}
d_ = datetime.date.today(); TODAY = f'{d_.day} {d_.strftime("%B %Y")}'
esc = html.escape
def slug(t): return re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-')

# ---- the documents
DOCDIR = opt('docs.dir', '')
def doc(name, default):
    f = opt('docs.' + name, default)
    if not f: return None
    p = ROOT / DOCDIR / f
    return p if p.exists() else None
ROADMAP, SPEC, RECORDS = doc('roadmap', 'ROADMAP.md'), doc('spec', 'SPEC.md'), doc('milestones', 'MILESTONES.md')
BLOB = opt('links.blob_base', '')
def link(u):
    """A document's relative link, as a URL on the code host; '' (no link) when no host is configured."""
    if re.match(r'^[a-z]+:', u): return u
    if u.startswith('#') or not BLOB: return ''      # a heading inside the document: no such place on this page
    path, _, frag = u.partition('#'); p = posixpath.normpath(posixpath.join(DOCDIR, path))
    return BLOB.rstrip('/') + '/' + p + ('#' + frag if frag else '')
render.LINK = link
inline = render.inline

# ---- the tracker
if A.model: MODEL = sources.finish(json.loads(pathlib.Path(A.model).read_text()))
else: MODEL = sources.load(CFG, A.tickets, ROOT)
if A.dump: pathlib.Path(A.dump).write_text(json.dumps(MODEL, indent=1))
for t in MODEL['tickets']: t['order'] = tuple(t['order'])
TICKETS = MODEL['tickets']; BY = {t['key']: t for t in TICKETS}; GROUPS_INFO = MODEL.get('groups', {}); MERGES = MODEL.get('merges', [])
render.KNOWN = {t['key']: t['anchor'] for t in TICKETS}; render.TICKETS = BY
if KIND == 'jira':
    render.KEYREF = re.compile(r'(?<![\w/-])(?:' + KEYP + r')\b')
    site = MODEL['source'].get('site', '')
    if site: render.BROWSE = re.compile(re.escape(site) + r'/browse/(' + KEYP + r')$')

VERSION = re.compile(opt('release_pattern', r'^v?(\d+)\.(\d+)(?:\.(\d+))?$'))   # a group or heading that is a release
# ---- the roadmap: [(level, title, [blocks])], block = ('p', text) | ('li', indent, checked, text)
secs = []; cur = None
for ln in (ROADMAP.read_text().split('\n') if ROADMAP else []):
    if ln.startswith('#'):
        lvl = len(ln) - len(ln.lstrip('#')); cur = [lvl, ln[lvl:].strip(), []]; secs.append(cur); continue
    if cur is None or not ln.strip() or ln.strip() == '---': continue
    m = re.match(r'^(\s*)- (?:\[( |x)\] )?(.*)$', ln)
    if m: cur[2].append(('li', len(m.group(1)) // 2, {' ': False, 'x': True, None: None}[m.group(2)], m.group(3)))
    else: cur[2].append(('p', ln.strip()))
def items(blocks):
    """Leading paragraphs, and the list as [(checked, text, [children])]."""
    ps = [b[1] for b in blocks if b[0] == 'p']; out = []
    for b in blocks:
        if b[0] != 'li': continue
        node = [b[2], b[3], []]
        if b[1] == 0 or not out: out.append(node)
        else: out[-1][2].append(node)
    return ps, out
if KIND == 'files':
    # a link to a ticket file (…backlog/tickets/<n>.md, relative or a full URL) is a reference to ticket #<n>
    _qb = re.escape(posixpath.basename(opt('source.dir', '').rstrip('/')) or 'backlog')
    _file = r'(?:[^)\s]*/)?' + _qb + r'/tickets/%s\.md(?:#[^)\s]*)?'
    REF = re.compile(r'\(?\[[^\]]*\]\(' + _file % r'(\d+)' + r'\)\)?')
    LTEXT, LTARGET = r'[^\]]*', _file % r'\d+'
    def keys(text): return ['#' + n for n in REF.findall(text)]
else:
    REF = re.compile(r'\(?\[(' + KEYP + r')\]\((https?://[^)]+)\)\)?')
    LTEXT, LTARGET = '(?:' + KEYP + ')', r'[^)]+'
    def keys(text): return [k for k, _ in REF.findall(text)]
def strip_ref(text):
    text = re.sub(r'\s*\(\[' + LTEXT + r'\]\(' + LTARGET + r'\)\)', '', text)
    return re.sub(r'^\[' + LTEXT + r'\]\(' + LTARGET + r'\)\s*—\s*', '', text)
FEATCODE = re.compile(opt('roadmap.feature_code', r'^([A-Z]{1,3}\d+[a-z]?)\s—\s(.*)$'))
def split_feature(text):
    """'**F1 — Title**: rest' -> (code, title, rest). An item with no bold lead is all title."""
    m = re.match(r'^\*\*(.+?)\*\*(?::|\s—|\s\()?\s*(.*)$', text)
    title, rest = (m.group(1), text[m.end(1) + 2:].lstrip(': ').strip()) if m else (text, '')
    code = ''; tm = FEATCODE.match(title)
    if tm: code, title = tm.group(1), tm.group(2)
    return code, title, rest
def clause(text):
    """'Dark mode. Follows the system.' -> ('Dark mode', 'Follows the system.'): the first clause, and what follows it."""
    m = re.search(r'(?<=[.:;!?])\s|\s—\s', text)
    return (text[:m.start()].rstrip('.:;'), text[m.end():].strip()) if m else (text.rstrip('.'), '')

# ---- the record of finished work: one entry per '## ' heading, tied to a ticket by '(key)' at the end
# of its heading, or to a merged branch by a commit hash it cites in backticks.
RECORD = {}; LOOSE = []
for part in (re.split(r'^## ', RECORDS.read_text(), flags=re.M)[1:] if RECORDS else []):
    head, _, body = part.partition('\n'); m = re.search(r'\((' + KEYP + r')\)\s*$', head)
    if m: RECORD[m.group(1)] = body
    else: LOOSE.append((head.strip(), body, re.findall(r'`([0-9a-f]{7,40})`', body)))
RECNAME = RECORDS.name if RECORDS else 'the record'
def pill(c, t): return f'<span class="pill {c}">{t}</span>'
SHIPPED = {}
for p in MERGES:
    for k in p['tickets']: SHIPPED.setdefault(k, p)
def ptag(p): return re.sub(r'^' + re.escape(p['name']) + r'\s*[-—:]\s*', '', p['title'])

# ---- groups: a release is a group whose name is a version; maintenance is a group by its prefix
UNGROUPED = opt('ungrouped', 'No release')
MPREFIX = opt('maintenance.prefix', 'Maintenance')
def grp(t): return t['group'] or UNGROUPED
def version(name):
    m = VERSION.match(name); return tuple(int(x or 0) for x in m.groups()) if m else None
def is_maint(t): return bool(t['group']) and t['group'].startswith(MPREFIX)
def natural(t):
    """Finished work reads in the order it was written: by the number in the ticket's key."""
    return [int(x) for x in re.findall(r'\d+', t['key'])] or [0]
def gdesc(name):
    """A group's own description from the tracker (a milestone's, an epic's), its headings dropped."""
    text = (GROUPS_INFO.get(name) or {}).get('description') or ''
    text = '\n'.join(l for l in text.split('\n') if not l.startswith('#')).strip()
    return f'<div class="gdesc">{render.render_body(text)}</div>' if text else ''
GFILE = {}
def gfile(g):
    """The file name (inside tickets/) that holds a group's ticket bodies."""
    if g not in GFILE:
        n = s = slug(g) or 'group'; i = 2
        while n in set(GFILE.values()) | {'search', 'built-files'}: n = f'{s}-{i}'; i += 1
        GFILE[g] = n
    return GFILE[g]

# ---- what the roadmap says about each release, feature and ticket
RL = opt('roadmap.release_level', 3)
NAMES = {'maintenance': 'Maintenance', 'ideas': 'Ideas', 'non_goals': 'Non-goals', **(opt('roadmap.sections') or {})}
releases = []; extra = {}
for lvl, title, blks in secs:
    ps, its = items(blks)
    if title in NAMES.values(): extra[next(k for k, v in NAMES.items() if v == title)] = (ps, its)
    elif lvl == RL:
        first, _, rest = title.partition(' ')
        if VERSION.match(first): name, tag = first, re.sub(r'^—\s*', '', rest.strip())
        else: name, _, tag = title.partition(' — ')
        releases.append({'name': name, 'tag': tag, 'ps': ps, 'feats': its})
FEATOF = {}
for r in releases:
    for f in r['feats']:
        code, title, _ = split_feature(f[1]); label = (code + ' — ' if code else '') + title
        for k in keys(f[1]): FEATOF[k] = label
        for kid in f[2]:
            for k in keys(kid[1]): FEATOF[k] = label

versions = sorted({grp(t) for t in TICKETS if version(grp(t))} | {r['name'] for r in releases if version(r['name'])}, key=version)
def of(name): return [t for t in TICKETS if grp(t) == name]
open_versions = [v for v in versions if any(t['open'] for t in of(v))]
current = set(open_versions[:1]) | {v for v in open_versions if any(t['open'] and t.get('in_progress') for t in of(v))}
planned = [v for v in open_versions if v not in current]
first_open = version(open_versions[0]) if open_versions else None
def is_history(r):
    """A release the roadmap describes that has no ticket: finished before the tracker held the work
    when its version precedes the release being built (or nothing is open), or every item is ticked."""
    if not version(r['name']) or of(r['name']): return False
    return first_open is None or version(r['name']) < first_open or (r['feats'] and all(f[0] for f in r['feats']))
history = [r for r in releases if is_history(r)]
future_rel = [r for r in releases if (not version(r['name']) or not of(r['name'])) and not is_history(r)]
loose_open = [t for t in TICKETS if t['open'] and not version(grp(t)) and not is_maint(t)]
hist_names = {r['name'] for r in history}
def rel(name): return next((x for x in releases if x['name'] == name), None)
def gpid(g):
    """The page of a group of tickets: finished, a release being built or waiting, or open work outside any release."""
    if not any(t['open'] for t in of(g)): return 'completed-' + slug(g)
    return ('release-' if version(g) else 'current-') + slug(g)
def vpage(v):
    """The page of the release a version names, or None."""
    for n in (v, v.lstrip('v')):
        if n in hist_names: return 'history-' + slug(n)
        if of(n) and not is_maint(of(n)[0]): return gpid(n)
        if any(r['name'] == n for r in future_rel): return 'future-' + slug(n)
    return None

# ---- the frame: the top bar, the search with its legend, the ← Back pill
def sec(key, title, blurb_text):
    return opt(f'sections.{key}.title', title), opt(f'sections.{key}.blurb', blurb_text)
mb = (opt('maintenance.blurb', 'Upkeep outside any release.') + ' ' + ' '.join(extra.get('maintenance', ([], []))[0])).strip()
SECDEF = {
    'completed': sec('completed', 'Completed Work', 'Finished work toward a release: closed tickets by release, and work recorded with no ticket. Maintenance is listed apart.'),
    'current': sec('current', 'Current Work', 'The release being built now.'),
    'planned': sec('planned', 'Planned Work', 'Later releases whose tickets are written.'),
    'future': sec('future', 'Future Work', 'On the roadmap with no ticket yet, then ideas and non-goals.'),
    'maintenance': sec('maintenance', 'Maintenance', mb)}
VISIBLE = [(i, SECDEF[i][0]) for i in SECDEF if i not in (opt('sections.hide') or [])]
SECC = {'completed': 'done', 'current': 'prog', 'planned': 'warn', 'future': 'idea', 'maintenance': 'ok'}   # the section's colour class
project = CFG.get('project', 'Project'); title = opt('title', 'Project Atlas')
SHORT = {'completed': 'Completed', 'current': 'Current', 'planned': 'Planned', 'future': 'Future', 'maintenance': 'Maintenance'}
WORK = 'current' if any(i == 'current' for i, _ in VISIBLE) else (VISIBLE[0][0] if VISIBLE else None)   # the section Work opens on
def topbar(cur):
    """Home and Work; Work is current on every work page (a section, a page below one, the ticket view)."""
    tabs = [('home', 'Home', cur == 'home')] + ([(WORK, 'Work', cur in SECDEF or cur == 'ticket')] if WORK else [])
    tabs = ''.join(f'<a href="#{i}"{" aria-current=page" if c else ""}>{t}</a>' for i, t, c in tabs)
    return f'<header class="crumbs"><div class="topin"><a class="brand" href="#home">{esc(project)}</a><nav class="tabs-nav sx" aria-label="Pages">{tabs}</nav></div></header>'
COUNTS = {}   # each section's count, filled once the section pages are built
def subnav(cur):
    """The Work sub-navigation: the five sections with their counts, `cur` the one the page belongs to."""
    here = ' aria-current="page"'
    links = ''.join(f'<a href="#{i}"{here if i == cur else ""}>{SHORT[i]}<span class="cnt">{COUNTS[i]}</span></a>' for i, _ in sorted(VISIBLE, key=lambda v: SHORT[v[0]]))
    return f'<nav class="subnav sx" aria-label="Work"><span class="sublab">Work</span>{links}</nav>' if links else ''
legend = ''.join(pill(c, w) for c, w in (('ready', 'Ready'), ('blocked', 'Blocked'), ('decide', 'Needs a decision'), ('prog', 'In progress'), ('done', 'Closed'), ('idea', 'Not yet designed')))
def searchbox(results=False):
    return ('<div class="sbar"><div class="psearch"><svg class="si" viewBox="0 0 16 16" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M10.7 9.6a5.5 5.5 0 1 0-1.1 1.1l3.4 3.4 1.1-1.1zM6.5 10A3.5 3.5 0 1 1 6.5 3a3.5 3.5 0 0 1 0 7z"/></svg>'
            '<input type="search" placeholder="Search" aria-label="Search" autocomplete="off"><button type="button" class="qx" aria-label="Clear the search">×</button></div>'
            f'<div class="legend sx" aria-label="What the colours mean">{legend}</div></div>' + ('<ul class="sres" aria-live="polite"></ul>' if results else ''))
def back(to): return f'<a class="back" href="#{to}">← Back</a>'
def clamp(h, narrow=False):
    """Text cut to four lines with a More button (on a narrow screen only when `narrow`)."""
    return f'<div class="clamp{" clamp-n" if narrow else ""}">{h}</div><button type="button" class="more" hidden>More</button>'
PAGES = []
def page(pid, cur, inner):
    PAGES.append(f'<section class="page" id="{pid}" data-page="{pid}">{topbar(cur)}' + (f'@@SUBNAV:{cur}@@' if cur in SECDEF or cur == 'ticket' else '') + f'<main class="main">{inner}</main></section>')
def phead(h, pill_html): return f'<header class="phead"><h1>{h}</h1>{pill_html}</header>'
def plain(t):
    """Text for inside a link: a markdown link becomes its words, so links never nest."""
    return render.inline_plain(re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', t))
def paras(ps): return ''.join(f'<p class="order">{inline(p)}</p>' for p in ps)

# ---- pieces: tickets as cards, boards, rows, feature cards
PAGEOF = {}       # ticket key -> the page that lists it
def reg(pid, ts):
    for t in ts: PAGEOF[t['key']] = pid
def kcard(t):
    """A ticket as a small card, drawn once; it opens the ticket view."""
    st = render.state_of(t)
    w = f'<span class="kw">Waits on {esc(", ".join(t["open_blockers"]))}</span>' if st[0] == 'blocked' and t.get('open_blockers') else ''
    return (f'<a class="kc {st[0]}" id="{t["anchor"]}" href="#{t["anchor"]}" data-g="{gfile(grp(t))}"><span class="kn">{esc(t["key"])}</span>'
            f'<span class="kt">{esc(t["title"])}</span>{w}</a>')
def board(ts):
    cols = {c: [] for c, _ in render.COLS}
    for t in render.order(ts): cols[render.col_of(t)].append(t)
    return '<div class="bcols sx">' + ''.join(
        f'<section class="bcol {c}"><h3><span class="sd {c}"></span>{n}<span class="bn">{len(cols[c])}</span></h3>' + (''.join(kcard(t) for t in cols[c]) or '<p class="none">None.</p>') + '</section>'
        for c, n in render.COLS) + '</div>'
def grid(ts):
    """A closed group's tickets as a grid of the same cards, under each roadmap feature that names them."""
    feats = {}
    for t in sorted(ts, key=natural): feats.setdefault(FEATOF.get(t['key']), []).append(t)
    cards = lambda v: '<div class="kgrid">' + ''.join(kcard(t) for t in v) + '</div>'
    if set(feats) == {None}: return cards(sorted(ts, key=natural))
    return ''.join(f'<h2 class="sh">{inline(k or "Other tickets")}<span class="pnc">{len(v)}</span></h2>' + cards(v) for k, v in feats.items())
def dots(ts):
    c = {}
    for t in ts:
        if t['open']: k = render.state_of(t)[0]; c[k] = c.get(k, 0) + 1
    return '<span class="dots">' + ''.join(f'<span class="dc"><span class="sd {k}"></span>{c[k]}</span>' for k in ('decide', 'prog', 'ready', 'blocked') if c.get(k)) + '</span>'
def row(pid, secid, name, title_, ts=None, ctext=''):
    """One group in a section's list: the version as a pill in the section's colour, its title, a thin bar and
    n/m, then the open tickets by state as dots, or the count as a pill when none is open."""
    c = SECC[secid]; tail = ''
    if ts is not None:
        n = len(ts); k = sum(1 for t in ts if not t['open']); tail = (f'<span class="rbar"><span class="bar"><span style="width:{round(100 * k / n) if n else 0}%"></span></span><span class="rn">{k}/{n}</span></span>'
                                                                      + (dots(ts) if n > k else f'<span class="pill s-{c}">{k} closed</span>'))
    elif ctext: tail = f'<span class="pill s-{c}">{ctext}</span>'
    return f'<a class="row sx" href="#{pid}">' + (f'<span class="pill s-{c}">{esc(name)}</span>' if name else '') + f'<span class="rt">{plain(title_)}</span>{tail}</a>'
def vlinks(h):
    """A version named in the text becomes a small link to that release's page."""
    out = []; depth = 0
    for part in re.split(r'(<[^>]+>)', h):
        if part.startswith('<'):
            tg = re.match(r'</?(\w+)', part)
            if tg and tg.group(1) in ('a', 'code'): depth += -1 if part.startswith('</') else 1
            out.append(part)
        elif depth: out.append(part)
        else: out.append(re.sub(r'\bv\d+\.\d+(?:\.\d+)?\b', lambda m: f'<a class="vl" href="#{vpage(m.group(0))}">{m.group(0)}</a>' if vpage(m.group(0)) else m.group(0), part))
    return ''.join(out)
def landing(text):
    """'Lands in': every release the text names, oldest first, as chips in one row."""
    vs = sorted({m for m in re.findall(r'\bv\d+\.\d+(?:\.\d+)?\b', text) if vpage(m)}, key=lambda v: version(v) or (0,))
    return ('<div class="lands"><span class="ll">Lands in</span><span class="lc sx">' + ''.join(f'<a class="chip" href="#{vpage(v)}">{v}</a>' for v in vs) + '</span></div>') if vs else ''
def fkeys(node): return keys(node[1]) + [k for kid in node[2] for k in keys(kid[1])]
def fcard(node, label=None):
    """A roadmap item as a card: code, title and state; its text; the releases it lands in; its parts; its tickets."""
    checked, text, kids = node; code, title_, rest = split_feature(strip_ref(text)); ks = list(dict.fromkeys(fkeys(node)))
    if not text.lstrip().startswith('**'): title_, rest = clause(title_)       # no bold lead: the first clause is the title
    tks = [k for k in ks if k in BY]; nopn = sum(1 for k in tks if BY[k]['open'])
    st = ('idea', label) if label else ('done', 'Shipped') if checked else ('prog', f'{nopn} open') if nopn else ('done', 'Closed') if tks else ('idea', 'Not yet designed')
    rows = [[], [], []]       # specced out, still to spec, rulings and notes; roadmap order within each
    notes = [kid for kid in kids if not keys(kid[1])]
    for kid in notes:
        c2, t2, r2 = split_feature(strip_ref(kid[1])); lab, body = ((c2 + ' — ' if c2 else '') + t2, r2) if r2 else ('', t2)
        ps = ('ready', 'Designed') if kid[0] is True else ('idea', 'Not drafted') if kid[0] is False else ('idea', 'Note')
        rows[0 if kid[0] is True else 1 if kid[0] is False else 2].append(f'<div class="part"><div class="ph">{f"<b>{inline(lab)}</b>" if lab else ""}{pill(*ps)}</div>'
                  + clamp(f'<p>{vlinks(inline(body))}</p>') + landing(kid[1]) + '</div>')
    gs = [(n, g) for n, g in zip(('Specced out', 'Still to spec', 'Rulings and notes'), rows) if g]
    parts = ''.join(''.join(g) for _, g in gs) if len(gs) < 2 else ''.join(
        f'<div class="ipgroup"><h5 class="ipgh">{n}<span class="cnt">{len(g)}</span></h5>{"".join(g)}</div>' for n, g in gs)
    codepill = '<span class="pill-code">' + esc(code) + '</span>' if code else ''
    return (f'<article class="fc {st[0]}"><header>{codepill}<h4>{inline(title_)}</h4>{pill(*st)}</header>'
            + (clamp(f'<p>{vlinks(inline(strip_ref(rest)))}</p>') if rest else '') + landing(text)
            + (render.panel('Parts', parts, len(notes)) if parts else '')
            + (f'<div class="tks">{"".join(render.ref(k, "chip") for k in tks)}</div>' if tks else '') + '</article>')
def fgrid(nodes, label=None): return '<div class="cgrid">' + ''.join(fcard(n, label) for n in nodes) + '</div>'
def gpage(pid, secid, h1, ts, body, lead_html='', parent=None):
    """A group of tickets as a page of its own."""
    reg(pid, ts); n = len(ts); k = sum(1 for t in ts if not t['open'])
    page(pid, secid, back(parent or secid) + phead(h1, f'<span class="pill s-{SECC[secid]}">{k} of {n} closed</span>') + searchbox() + lead_html + body)

# ---- Completed Work: records with no ticket by the branch that carried them, history, then fully closed groups
closed = [t for t in TICKETS if not t['open'] and not is_maint(t)]
all_closed = [t for t in TICKETS if not t['open']]
def gkey(name): return (0, version(name)) if version(name) else (1, (0,))
comp_feat = []; comp_maint = []; cur_rows = []; plan_rows = []; nav ={i: [] for i in SECDEF}; nrecords = 0; ncomp = 0   # ncomp: tickets of groups that are wholly closed
for p in MERGES:
    recs = [(h, b) for h, b, hashes in LOOSE if any(o.startswith(x) for x in hashes for o in p['commits'])]
    if not recs: continue
    nrecords += len(recs); pid = 'shipped-' + slug(p['name']); nrec = f'{len(recs)} record' + ('' if len(recs) == 1 else 's')
    lead_ = f'<p class="order">Merged {p["merged_at"][:10]} as <a href="{esc(p["url"])}">pull request {p["number"]}</a>. It has no ticket, so it is recorded in {esc(RECNAME)} only.</p>'
    body = '<div class="recs">' + ''.join(render.panel(inline(h), render.render_body(b)) for h, b in recs) + '</div>'
    page(pid, 'completed', back('completed') + phead(esc(p['name']), f'<span class="pill s-done">{nrec}</span>') + searchbox() + lead_ + body)
    comp_feat.append(row(pid, 'completed', '', p['name'] + ' · ' + ptag(p), None, nrec)); nav['completed'].append((p['name'], nrec))
for r in sorted(history, key=lambda r: version(r['name'])):
    pid = 'history-' + slug(r['name']); n = f'{len(r["feats"])} item' + ('' if len(r['feats']) == 1 else 's'); nrecords += len(r['feats'])
    page(pid, 'completed', back('completed') + phead(esc(r['name'] + (' · ' + r['tag'] if r['tag'] else '')), f'<span class="pill s-done">{n}</span>') + searchbox()
         + '<p class="order">Shipped before the tracker held this work; described in the roadmap only.</p>' + paras(r['ps']) + fgrid(r['feats']))
    comp_feat.append(row(pid, 'completed', r['name'], r['tag'] or 'Release', None, n)); nav['completed'].append((r['name'], n))
# ---- the groups of tickets: a board while any is open, cards under each roadmap feature once all are closed
for g in sorted({grp(t) for t in TICKETS if not is_maint(t)}, key=gkey):
    ts = of(g); r = rel(g); pid = gpid(g); op = any(t['open'] for t in ts); tag = r['tag'] if r else ''
    feats = r['feats'] if r else []; lead_html = clamp(gdesc(g) + paras(r['ps'] if r else []), True) if gdesc(g) or (r and r['ps']) else ''
    h1 = esc(g + (' · ' + tag if version(g) and tag else ''))
    if not op: secid = 'completed'; body = grid(ts)
    else:
        secid = 'planned' if version(g) and g not in current else 'current'
        body = board(ts) + (f'<h2 class="sh">Roadmap<span class="pnc">{len(feats)}</span></h2>' + fgrid(feats) if feats else '')
    gpage(pid, secid, h1, ts, body, lead_html)
    rw = row(pid, secid, g if version(g) else '', (tag or 'Release') if version(g) else g, ts)
    if secid == 'completed': comp_feat.append(rw); ncomp += len(ts)
    nav[secid].append((g, f'{sum(1 for t in ts if t["open"])} open' if op else f'{len(ts)} closed'))
    if secid == 'current': cur_rows.append(rw)
    elif secid == 'planned': plan_rows.append(rw)
nopen = lambda v: sum(1 for t in of(v) if t['open'])

# ---- Future Work: roadmap items with no ticket yet, as cards
fut_rows = []
for r in future_rel:
    pid = 'future-' + slug(r['name']); n = f'{len(r["feats"])} item' + ('' if len(r['feats']) == 1 else 's')
    page(pid, 'future', back('future') + phead(esc(r['name'] + (' · ' + r['tag'] if r['tag'] else '')), f'<span class="pill s-idea">{n}</span>') + searchbox()
         + (clamp(paras(r['ps']), True) if r['ps'] else '') + (fgrid(r['feats']) or '<p class="none">Nothing here yet.</p>'))
    words = ', '.join(clause(split_feature(strip_ref(f[1]))[1])[0] for f in r['feats'][:3])
    fut_rows.append(row(pid, 'future', r['name'] if version(r['name']) else '', r['tag'] or words or r['name'], None, n)); nav['future'].append((r['name'], n))
for key, lab in (('ideas', 'Idea'), ('non_goals', 'Non-goal')):
    if key not in extra: continue
    ps, its = extra[key]; t_ = NAMES[key]; pid = 'future-' + slug(t_); n = f'{len(its)} item' + ('' if len(its) == 1 else 's')
    page(pid, 'future', back('future') + phead(esc(t_), f'<span class="pill s-idea">{n}</span>') + searchbox() + (clamp(paras(ps), True) if ps else '') + (fgrid(its, lab) or '<p class="none">Nothing here yet.</p>'))
    words = ', '.join(clause(re.sub(r'\*\*', '', strip_ref(i[1])))[0] for i in its[:3])
    fut_rows.append(row(pid, 'future', '', words or t_, None, n)); nav['future'].append((t_, n))

# ---- Maintenance: open tickets first, then closed ones by the branch that shipped them
maint = [t for t in TICKETS if is_maint(t)]; maint_open = render.order([t for t in maint if t['open']]); maint_closed = [t for t in maint if not t['open']]
maint_rows = []
if maint_open:
    gpage('maintenance-open', 'maintenance', 'Open maintenance', maint_open, board(maint_open))
    maint_rows.append(row('maintenance-open', 'maintenance', '', 'Open', maint_open)); nav['maintenance'].append(('Open', f'{len(maint_open)} open'))
if maint_closed:
    by = {}
    for t in sorted(maint_closed, key=natural): by.setdefault((SHIPPED.get(t['key']) or {}).get('number'), []).append(t)
    PN = {p['number']: p for p in MERGES}
    for k, v in sorted(by.items(), key=lambda kv: PN[kv[0]]['merged_at'] if kv[0] else '9', reverse=True):
        p = PN.get(k); name = p['name'] if p else ('Closed' if not MERGES else 'Closed, not yet merged'); pid = 'maintenance-' + slug(name)
        lead_ = f'<p class="order">{esc(ptag(p))}. Merged {p["merged_at"][:10]} as <a href="{esc(p["url"])}">pull request {p["number"]}</a>.</p>' if p else ''
        gpage(pid, 'maintenance', esc(name), v, grid(v), lead_)
        rw = row(pid, 'maintenance', '', name, v); maint_rows.append(rw); comp_maint.append(rw); nav['maintenance'].append((name, f'{len(v)} closed'))
undesigned = [f for r in releases for f in r['feats'] if not f[0] and not any(k in BY and BY[k]['open'] for k in fkeys(f))]

def secpage(gid, title_, blurb_text, n, unit, groups):
    body = ''.join((f'<h2 class="sh">{h}</h2>' if h else '') + '<div class="rows">' + ''.join(rws) + '</div>' for h, rws in groups if rws)
    page(gid, gid, phead(esc(title_), f'<span class="pill s-{SECC[gid]}">{n} {unit}</span>') + f'<p class="gblurb">{inline(blurb_text)}</p>' + searchbox() + (body or '<p class="none">Nothing here yet.</p>'))
SECTIONS = [
    ('completed', *SECDEF['completed'], ncomp + len(maint_closed) + nrecords, 'finished', [('Feature work', comp_feat), ('Maintenance', comp_maint)]),
    ('current', *SECDEF['current'], sum(nopen(v) for v in current) + len(loose_open), 'open', [(None, cur_rows)]),
    ('planned', *SECDEF['planned'], sum(nopen(v) for v in planned), 'open', [(None, plan_rows)]),
    ('future', *SECDEF['future'], len(undesigned), 'not yet designed', [(None, fut_rows)]),
    ('maintenance', *SECDEF['maintenance'], len(maint_open), f'open, {len(maint_closed)} closed', [(None, maint_rows)])]
for s in SECTIONS: secpage(*s)
COUNTS.update({s[0]: s[3] for s in SECTIONS})

# ---- the ticket view: one page, filled from tickets/<group>.json when a ticket is shown
page('ticket', 'ticket', back('home') + '<div class="tgrid"><aside id="tl" class="tlist" aria-label="The group\'s tickets"></aside><article id="tm" class="tcol"></article><aside id="tr" class="trail sx"></aside></div>')

# ---- where the project stands
spec = SPEC.read_text() if SPEC else ''
def spec_para(heading):
    m = re.search(r'^#+\s*' + re.escape(heading) + r'\s*\n+(.+)', spec, flags=re.M)
    if not m: return ''
    t = re.sub(r'^\*[^*]+\*\s*', '', m.group(1).strip())      # a leading italic note ('*Set 2026-01-02.*') is not the text
    return re.sub(r'\s*\(`/[^)]*\)', '', t)                  # nor is a bracketed local path
one = opt('one_liner') or spec_para(opt('docs.one_liner_heading', 'One-liner'))
goal = opt('goal') or spec_para(opt('docs.goal_heading', 'The destination'))
tot = len(TICKETS); nclosed = len(all_closed)
def tally(its):
    c = {}
    for t in its:
        if t['open']: k = render.state_of(t)[0]; c[k] = c.get(k, 0) + 1
    words = {'prog': 'in progress', 'ready': 'ready', 'blocked': 'blocked', 'decide': 'waiting on a decision'}
    return ', '.join(f'{c[k]} {words[k]}' for k in ('prog', 'ready', 'blocked', 'decide') if c.get(k))
tagof = {r['name']: r['tag'] for r in releases}
shipped_rel = [v for v in versions if (of(v) and not any(t['open'] for t in of(v))) or v in hist_names]
def tile(secid, label, big, sub, bar=None, chips=''):
    if secid not in [v[0] for v in VISIBLE]: return ''
    return (f'<a class="tile s-{SECC[secid]}" href="#{secid}"><span class="tl">{label}</span><span class="tn">{big}</span>'
            + (f'<span class="bar"><span style="width:{bar}%"></span></span>' if bar is not None else '') + f'<span class="ts">{sub}</span>'
            + (f'<span class="tc">{chips}</span>' if chips else '') + '</a>')
def capped(names, show):
    return ''.join(f'<span class="chip">{esc(n)}</span>' for n in names[:show]) + (f'<span class="chip">+{len(names) - show}</span>' if len(names) > show else '')
cur_names = [v for v in versions if v in current]; cur_ts = [t for v in cur_names for t in of(v)]; cd = sum(1 for t in cur_ts if not t['open'])
pct = lambda a, b: round(100 * a / b) if b else 0
und_names = [split_feature(strip_ref(f[1]))[1] if f[1].lstrip().startswith('**') else clause(f[1])[0] for f in undesigned]
tiles = ''.join([
    tile('completed', 'Tickets closed', f'{nclosed} of {tot}', f'closed so far, across {len(shipped_rel)} shipped release{"" if len(shipped_rel) == 1 else "s"}', pct(nclosed, tot), capped(shipped_rel[-2:], 2) + (f'<span class="chip">+{len(shipped_rel) - 2}</span>' if len(shipped_rel) > 2 else '')),
    tile('current', 'Being built now', esc(' · '.join(cur_names)) or 'Nothing', (f'{cd} of {len(cur_ts)} closed; {tally(cur_ts)}' if cur_ts else 'No release is open.').rstrip('; '), pct(cd, len(cur_ts)) if cur_ts else 0),
    tile('maintenance', 'Maintenance', f'{len(maint_closed)} of {len(maint)}', f'{len(maint_open)} planned, {len(maint_closed)} finished' if maint else 'No maintenance tickets.', pct(len(maint_closed), len(maint)) if maint else 0),
    tile('planned', 'Designed and waiting', f'{len(planned)} release{"" if len(planned) == 1 else "s"}', f'{sum(nopen(v) for v in planned)} written tickets' if planned else 'No later release has tickets yet.', None, capped(planned, 2)),
    tile('future', 'Not yet designed', str(len(undesigned)), 'roadmap items with no ticket' if undesigned else 'Every roadmap item has a ticket.', None, capped(und_names, 1))])
inprog = [t for t in render.order(TICKETS) if t['open'] and t.get('in_progress')]
ip = '<h2 class="sh">In progress</h2>' + ('<div class="lrows">' + ''.join(render.lrow(t) for t in inprog) + '</div>' if inprog else '<p class="none">Nothing is in progress right now.</p>')
# the path: maintenance (when the settings make it a step), each release, each undesigned item, the last being the goal
steps = []
if opt('maintenance.in_path') and maint:
    d = len(maint_closed); steps.append(('done' if d == len(maint) else 'now', opt('maintenance.path_title', 'Maintenance'), opt('maintenance.path_tag', 'upkeep outside any release'), f'{d} of {len(maint)}', d / len(maint), '#maintenance'))
for v in versions:
    its = of(v); d = sum(1 for t in its if not t['open'])
    if v in hist_names: steps.append(('done', v, tagof.get(v, ''), 'shipped', 1, '#' + vpage(v))); continue
    st = 'done' if its and d == len(its) else 'now' if v in current else 'next'
    steps.append((st, v, tagof.get(v, ''), f'{d} of {len(its)}' if its else 'no tickets yet', d / len(its) if its else 0, '#' + (vpage(v) or 'future')))
keep = opt('path.shipped_shown', 3); done_steps = [x for x in steps if x[0] == 'done']
if len(done_steps) > keep:      # a long history is one step; the last few shipped releases stay
    dropped = done_steps[:len(done_steps) - keep]; steps = [x for x in steps if x not in dropped]
    steps.insert(0, ('done', f'{len(dropped)} earlier releases', f'{dropped[0][1]} to {dropped[-1][1]}', 'shipped', 1, '#completed'))
last_is_goal = opt('path.last_item_is_goal', True)
for k, f in enumerate(undesigned):
    last = last_is_goal and k == len(undesigned) - 1
    steps.append(('goalstep' if last else 'later', und_names[k], 'not yet designed; the destination' if last else 'not yet designed', '', 0, '#future'))
path = ''.join(f'<li class="{st}"><a href="{href}" class="sx"><span class="sn">{plain(n)}</span><span class="stg">{plain(t)}</span>'
               + (f'<span class="bar"><span style="width:{round(100 * frac)}%"></span></span><span class="sc">{c}</span>' if c else '') + '</a></li>' for st, n, t, c, frac, href in steps)
docs_named = ', '.join(f'<code>{esc(p.name)}</code>' for p in (ROADMAP, SPEC, RECORDS) if p)
goal_html = (f'<div class="goal"><p class="gl">The goal</p>' + (f'<p class="gone">{inline(one)}</p>' if one else '')
             + (clamp(f'<p>{inline(goal)}</p>', True) if goal else '')
             + f'<p class="asof">Built on {TODAY} from {docs_named + " and " if docs_named else ""}{esc(SRC_NAME)}. {esc(SRC_NAME[:1].upper() + SRC_NAME[1:])} {"are" if KIND == "files" else "is"} the authority on every ticket; this page is a copy for reading.</p></div>')
eyebrow = esc(opt('eyebrow', project))
home = (f'<section class="page" id="home" data-page="home">{topbar("home")}<main class="main">{searchbox(True)}<section class="card home">'
        f'<p class="eyebrow">{eyebrow}</p><h1>{esc(title)}</h1>{goal_html}'
        f'<div class="tiles sx">{tiles}</div>{ip}'
        + (f'<h2 class="sh">The path to the goal</h2><ol class="path">{path}</ol>' if steps else '') + '</section></main></section>')

# ---- the theme: tokens for light and dark (the page follows the reader's system), a default for a reader with
# no preference, and the settings' own colours over both
THEMES = {
    'light': {'paper': '#f7f7f5', 'surface': '#ffffff', 'soft': '#f0f0ee', 'ink': '#1f2328', 'muted': '#6a737d', 'rule': '#d9dbde', 'accent': '#2f6feb',
              'ok': '#1a7f37', 'warn': '#9a6700', 'done': '#8250df', 'orange': '#bc4c00', 'yellow': '#9a6700', 'pink': '#bf3989'},
    'dark': {'paper': '#1b1d21', 'surface': '#24272c', 'soft': '#2c3036', 'ink': '#e6e7e9', 'muted': '#9aa0a6', 'rule': '#393d44', 'accent': '#4c8dff',
             'ok': '#3fb950', 'warn': '#d29922', 'done': '#a371f7', 'orange': '#f0883e', 'yellow': '#e3b341', 'pink': '#f778ba'}}
decl = lambda d: ''.join(f'--{k}:{v};' for k, v in d.items())
default = opt('theme', 'dark'); default = default if default in THEMES else 'dark'
colors = {k: v for k, v in (opt('colors') or {}).items() if re.match(r'^[a-z][a-z0-9-]*$', k)}
CSS = ((HERE.parent.parent / 'assets' / 'style.css').read_text() + f'\n:root{{color-scheme:{default};{decl(THEMES[default])}}}\n'
       + ''.join(f'@media (prefers-color-scheme:{n}){{:root{{color-scheme:{n};{decl(THEMES[n])}}}}}\n' for n in ('light', 'dark'))
       + (f':root{{{decl(colors)}}}\n' if colors else ''))

one_plain = re.sub(r'[*`]', '', one)
search = opt('search_description') or (f'The Project Atlas of {project}: where the project stands against its goal, then its completed, current, planned and future work and its maintenance, '
          f'with every release, feature and ticket shown whole. {one_plain} Also called a roadmap, release plan, project plan, backlog or status page.')
pages_html = re.sub(r'@@SUBNAV:(\w*)@@', lambda m: subnav(m[1]), ''.join(PAGES))
out = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(opt('page_title') or f'{project}: {title}')}</title>
<meta name="claude:search" content="{esc(search)}">
<style>{CSS}</style></head><body>
<div class="wrap">
{home}
{pages_html}
</div>{render.JS}</body></html>'''

# ---- the folder: index.html, and tickets/ (one JSON per group, search.json, built-files.json)
OUT = pathlib.Path(A.out); written = []
def put(relpath, text):
    p = OUT / relpath; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding='utf-8'); written.append(relpath)
put('index.html', out)
byg = {}
for t in TICKETS: byg.setdefault(grp(t), []).append(t)
loaded = []         # (html, ids it holds): what each group's JSON puts on the page when a ticket is shown
for g, ts in byg.items():
    gj = {'list': render.group_list(ts, g), 'tickets': {t['anchor']: {
        'main': render.main(t, PANELS, render.render_body(RECORD[t['key']]) if t['key'] in RECORD else '', RECNAME),
        'rail': render.rail(t, PAGEOF.get(t['key'], ''), SRC_NAME)} for t in ts}}
    loaded.append(gj['list'] + ''.join(v['main'] + v['rail'] for v in gj['tickets'].values()))
    put(f'tickets/{gfile(g)}.json', json.dumps(gj, ensure_ascii=False))
flat = lambda b: re.sub(r'\s+', ' ', re.sub(r'[#>*`|\[\]_\\-]+', ' ', b or '')).strip()[:1500]
put('tickets/search.json', json.dumps([{'a': t['anchor'], 'k': t['key'], 't': t['title'], 's': render.state_of(t)[0], 'w': render.state_of(t)[1], 'g': grp(t), 'x': flat(t.get('body'))} for t in TICKETS], ensure_ascii=False))
old = OUT / 'tickets/built-files.json'
if old.exists():                    # a file an earlier build wrote and this one did not is stale: remove it
    for f in json.loads(old.read_text()):
        if f not in written and f != 'tickets/built-files.json' and (OUT / f).is_file(): (OUT / f).unlink()
put('tickets/built-files.json', json.dumps(sorted(written + ['tickets/built-files.json']), indent=1))

# ---- the report, and the checks a page must pass before it is published
ids = re.findall(r' id="([^"]+)"', out); hrefs = set(re.findall(r'<a [^>]*href="#([^"]+)"', out))   # real links only: ticket text may quote one
dup = sorted({i for i in ids if ids.count(i) > 1})
for frag in loaded: hrefs |= set(re.findall(r'<a [^>]*href="#([^"]+)"', frag)); ids += re.findall(r' id="([^"]+)"', frag)   # ticket bodies are checked too
dangling = sorted(hrefs - set(ids))
drawn = re.findall(r'<a class="kc [a-z ]*" id="(issue-[^"]+)"', out)
missing = sorted(t['key'] for t in TICKETS if drawn.count(t['anchor']) != 1)
unknown = sorted({k for r in releases for f in r['feats'] for k in fkeys(f) if k not in BY})
print(f'wrote {OUT / "index.html"} ({len(out.encode()):,} bytes) and {len([w for w in written if w.startswith("tickets/")])} files in tickets/; {tot} tickets, {nclosed} closed')
for gid, stitle, _, n, unit, groups in SECTIONS: print(f'  {stitle}: {n} {unit}' + ('; ' + ', '.join(f'{t} ({c})' for t, c in nav[gid]) if nav[gid] else ''))
problems = []
if dup: problems.append(f'duplicate ids: {dup[:8]}')
if dangling: problems.append(f'links to nothing on the page: {dangling[:8]}')
if missing: problems.append(f'tickets not drawn anywhere: {missing[:12]}')
if unknown: print(f'  note: the roadmap names tickets the tracker did not return: {unknown[:12]}')
if not goal: print('  note: no goal text found (set "goal", or docs.goal_heading)')
if problems:
    print('CHECKS FAILED: ' + '; '.join(problems)); sys.exit(1)
print('checks passed: every ticket drawn once, no duplicate ids, no dangling links')
