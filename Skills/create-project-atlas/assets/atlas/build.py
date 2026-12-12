"""Builds a Project Atlas: one self-contained HTML page that says where a project stands against its
goal and holds every ticket of its work queue, whole.

Usage:
  python3 build.py --config atlas.json --out atlas.html [--root <repo>] [--tickets <file> ...]
                   [--dump model.json] [--model model.json]

  --config   the project's settings (references/settings.md in the skill)
  --out      the page to write; it is not committed, it is published as a version of the artifact
  --root     the repository the settings' paths are relative to (default: the current directory)
  --tickets  saved Jira search results, one or more JSON files (a Jira source only)
  --dump     also write the tickets model that was read, as JSON
  --model    build from a model written by --dump instead of asking the tracker (tests, replays)

The page: a home page (the goal, where the project stands, the path to the goal, a legend, a search
over every ticket, one card per section), then one page per section, each with a way back home:
  Completed Work  finished release work: closed tickets by release and feature, and entries in the
                  record of finished work that have no ticket, by the merged branch that carried them
  Current Work    the release being built: the lowest version with an open ticket, and any release
                  with a ticket in progress; open tickets that belong to no release
  Planned Work    later releases whose tickets are written
  Future Work     roadmap items with no ticket yet, then ideas and non-goals
  Maintenance     tickets outside any release: open ones, then closed ones whole, by the branch that
                  shipped them, each with its entry from the record of finished work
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
KEYP = opt('source.key_pattern') or (r'#\d+' if KIND == 'github' else r'[A-Z][A-Z0-9]+-\d+')
CFG['_key_pattern'] = KEYP
SRC_NAME = opt('source.name') or ('GitHub' if KIND == 'github' else 'Jira')
PANELS = {k.lower(): v for k, v in (opt('panels') or ({'description': 'note', 'acceptance criteria': 'tip', 'constraints': 'warn', 'notes': 'imp'} if KIND == 'jira' else {})).items()}
TODAY = datetime.date.today().strftime('%-d %B %Y')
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
else: MODEL = sources.load(CFG, A.tickets)
if A.dump: pathlib.Path(A.dump).write_text(json.dumps(MODEL, indent=1))
for t in MODEL['tickets']: t['order'] = tuple(t['order'])
TICKETS = MODEL['tickets']; BY = {t['key']: t for t in TICKETS}; GROUPS_INFO = MODEL.get('groups', {}); MERGES = MODEL.get('merges', [])
render.KNOWN = {t['key']: t['anchor'] for t in TICKETS}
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
REF = re.compile(r'\(?\[(' + KEYP + r')\]\((https?://[^)]+)\)\)?')
def keys(text): return [k for k, _ in REF.findall(text)]
def strip_ref(text):
    text = re.sub(r'\s*\(\[(?:' + KEYP + r')\]\([^)]+\)\)', '', text)
    return re.sub(r'^\[(?:' + KEYP + r')\]\([^)]+\)\s*—\s*', '', text)
FEATCODE = re.compile(opt('roadmap.feature_code', r'^([A-Z]{1,3}\d+[a-z]?)\s—\s(.*)$'))
def split_feature(text):
    """'**F1 — Title**: rest' -> (code, title, rest). An item with no bold lead is all title."""
    m = re.match(r'^\*\*(.+?)\*\*(?::|\s—|\s\()?\s*(.*)$', text)
    title, rest = (m.group(1), text[m.end(1) + 2:].lstrip(': ').strip()) if m else (text, '')
    code = ''; tm = FEATCODE.match(title)
    if tm: code, title = tm.group(1), tm.group(2)
    return code, title, rest

# ---- the record of finished work: one entry per '## ' heading, tied to a ticket by '(key)' at the end
# of its heading, or to a merged branch by a commit hash it cites in backticks.
RECORD = {}; LOOSE = []
for part in (re.split(r'^## ', RECORDS.read_text(), flags=re.M)[1:] if RECORDS else []):
    head, _, body = part.partition('\n'); m = re.search(r'\((' + KEYP + r')\)\s*$', head)
    if m: RECORD[m.group(1)] = body
    else: LOOSE.append((head.strip(), body, re.findall(r'`([0-9a-f]{7,40})`', body)))
RECNAME = RECORDS.name if RECORDS else 'the record'
def record_html(k):
    if k not in RECORD: return ''
    return f'<div class="callout rec"><h3>What shipped <span class="src">from {esc(RECNAME)}</span></h3>{render.render_body(RECORD[k])}</div>'
DRAWN = set()
def pill(c, t): return f'<span class="pill {c}">{t}</span>'
def tcard(t):
    """A ticket is drawn whole once. Named again (two roadmap items share it), it is a reference to that card."""
    if t['key'] in DRAWN:
        return f'<p class="seen">{render.ref(t["key"], "chip")}<span>{esc(t["title"])}</span>{pill(*render.state_of(t))}<span class="cnt">shown above</span></p>'
    DRAWN.add(t['key'])
    return render.card(t, BLURB.get(t['key'], ''), record_html(t['key']), SRC_NAME, PANELS)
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
BLURB = {}; FEATOF = {}
def blurb(text): return inline(re.sub(r'^\*\*[^*]+\*\*\s*—\s*', '', strip_ref(text)))
for r in releases:
    for f in r['feats']:
        code, title, _ = split_feature(f[1]); label = (code + ' — ' if code else '') + title
        for k in keys(f[1]): FEATOF[k] = label
        for kid in f[2]:
            for k in keys(kid[1]): FEATOF[k] = label; BLURB[k] = blurb(kid[1])
for it in extra.get('maintenance', ([], []))[1]:
    for k in keys(it[1]): BLURB[k] = blurb(it[1])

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

# ---- pieces
def fkeys(node): return keys(node[1]) + [k for kid in node[2] for k in keys(kid[1])]
def feature(node):
    checked, text, kids = node; code, title, rest = split_feature(strip_ref(text)); ks = fkeys(node)
    openks = [k for k in ks if k in BY and BY[k]['open']]; closedks = [k for k in ks if k in BY and not BY[k]['open']]
    st = ('done', 'Shipped') if checked else ('open', f'{len(openks)} open') if openks else ('idea', 'Not yet designed')
    notes = [kid for kid in kids if not keys(kid[1])]
    subs = ('<ul class="subs">' + ''.join(f'<li class="note"><span class="box note" aria-hidden="true"></span><span class="t">{inline(kid[1])}</span></li>' for kid in notes) + '</ul>') if notes else ''
    shipped = f'<p class="shipped">Closed tickets named here: {"".join(render.ref(k, "chip") for k in closedks)}</p>' if closedks else ''
    cards = ''.join(tcard(BY[k]) for k in openks)
    head = f'<header>{f"<span class=code>{esc(code)}</span>" if code else ""}<h4>{inline(title)}</h4>{pill(*st)}</header>'
    return f'<article class="feat {st[0]}">{head}<p>{inline(strip_ref(rest))}</p>{subs}{shipped}{f"<div class=tlist>{cards}</div>" if cards else ""}</article>'
def sub(sid, title, tag, count, body, opened=False):
    return (f'<details class="sub" id="{sid}"{" open" if opened else ""}><summary><h3>{esc(title)}</h3>'
            f'{f"<span class=tag>{inline(tag)}</span>" if tag else ""}<span class="cnt">{count}</span></summary><div class="subbody">{body}</div></details>')
def progress(done, total):
    pct = round(100 * done / total) if total else 0
    return f'<div class="prog" role="img" aria-label="{done} of {total} tickets closed"><span class="bar"><span style="width:{pct}%"></span></span><span class="pl">{done} of {total} closed</span></div>'
def paras(ps): return ''.join(f'<p class="order">{inline(p)}</p>' for p in ps)
def tlist(ts): return '<div class="tlist">' + ''.join(tcard(t) for t in ts) + '</div>'
def release_block(name, opened):
    r = next((x for x in releases if x['name'] == name), {'name': name, 'tag': '', 'ps': [], 'feats': []})
    its = of(name); op = [t for t in its if t['open']]; named = {k for f in r['feats'] for k in fkeys(f)}
    rest = render.order([t for t in op if t['key'] not in named])
    body = gdesc(name) + paras(r['ps']) + progress(len(its) - len(op), len(its)) + ''.join(feature(f) for f in r['feats'])
    if rest: body += (f'<h4 class="minor">{"Other tickets in this release" if r["feats"] else "Tickets, in build order"}</h4>' + tlist(rest))
    return sub('release-' + slug(name), name, r['tag'], f'{len(op)} open of {len(its)}', body, opened)

# ---- Completed Work: records with no ticket by the branch that carried them, then closed tickets by group and feature
closed = [t for t in TICKETS if not t['open'] and not is_maint(t)]
all_closed = [t for t in TICKETS if not t['open']]
def gkey(name): return (0, version(name)) if version(name) else (1, (0,))
completed_subs = []; completed_nav = []; nrecords = 0
for p in MERGES:
    recs = [(h, b) for h, b, hashes in LOOSE if any(o.startswith(x) for x in hashes for o in p['commits'])]
    if not recs: continue
    nrecords += len(recs); sid = 'shipped-' + slug(p['name']); nrec = f'{len(recs)} record' + ('' if len(recs) == 1 else 's')
    body = (f'<p class="order">Merged {p["merged_at"][:10]} as <a href="{esc(p["url"])}">pull request {p["number"]}</a>. '
            f'It has no ticket, so it is recorded in {esc(RECNAME)} only.</p><div class="tlist">')
    body += ''.join(f'<details class="ticket done record"><summary><span class="num">record</span><span class="tt2">{inline(h)}</span>{pill("done", "Shipped")}</summary>'
                    f'<div class="tbody">{render.render_body(b)}</div></details>' for h, b in recs) + '</div>'
    completed_nav.append((sid, p['name'], nrec)); completed_subs.append(sub(sid, p['name'], ptag(p), nrec, body))
for r in sorted(history, key=lambda r: version(r['name'])):
    sid = 'history-' + slug(r['name']); n = f'{len(r["feats"])} item' + ('' if len(r['feats']) == 1 else 's')
    completed_nav.append((sid, r['name'], n)); nrecords += len(r['feats'])
    completed_subs.append(sub(sid, r['name'], r['tag'], n, '<p class="order">Shipped before the tracker held this work; described in the roadmap only.</p>' + paras(r['ps']) + ''.join(feature(f) for f in r['feats'])))
for g in sorted({grp(t) for t in closed}, key=gkey):
    its = sorted([t for t in closed if grp(t) == g], key=natural)
    feats = {}
    for t in its: feats.setdefault(FEATOF.get(t['key']), []).append(t)
    if set(feats) == {None}: body = ''.join(tcard(t) for t in its)
    else: body = ''.join(f'<details class="feat-done"><summary><h4>{inline(k or "Other tickets")}</h4><span class="cnt">{len(v)}</span></summary>{tlist(v)}</details>' for k, v in feats.items())
    sid = 'completed-' + slug(g); completed_nav.append((sid, g, f'{len(its)} closed'))
    completed_subs.append(sub(sid, g, '', f'{len(its)} closed', gdesc(g) + f'<div class="tlist">{body}</div>'))

# ---- Current, Planned, Future
nopen = lambda v: sum(1 for t in of(v) if t['open'])
current_subs = [release_block(v, True) for v in versions if v in current]
current_nav = [('release-' + slug(v), v, f'{nopen(v)} open') for v in versions if v in current]
by_group = {}
for t in loose_open: by_group.setdefault(grp(t), []).append(t)
for g, its in by_group.items():
    sid = 'current-' + slug(g); current_nav.append((sid, g, f'{len(its)} open'))
    current_subs.append(sub(sid, g, '', f'{len(its)} open', gdesc(g) + tlist(render.order(its)), True))
planned_subs = [release_block(v, False) for v in planned]; planned_nav = [('release-' + slug(v), v, f'{nopen(v)} open') for v in planned]
future_subs = []; future_nav = []
for r in future_rel:
    sid = 'future-' + slug(r['name']); future_nav.append((sid, r['name'], f'{len(r["feats"])} items'))
    future_subs.append(sub(sid, r['name'], r['tag'], f'{len(r["feats"])} items', paras(r['ps']) + ''.join(feature(f) for f in r['feats']), True))
for key in ('ideas', 'non_goals'):
    if key in extra:
        ps, its = extra[key]; t = NAMES[key]; sid = 'future-' + slug(t); n = f'{len(its)}' if its else ''
        future_nav.append((sid, t, n))
        future_subs.append(sub(sid, t, '', n, paras(ps) + ('<ul class="plain">' + ''.join(f'<li>{inline(i[1])}</li>' for i in its) + '</ul>' if its else '')))

# ---- Maintenance: open tickets first, then closed ones whole, nested by the branch that shipped them
maint = [t for t in TICKETS if is_maint(t)]; maint_open = render.order([t for t in maint if t['open']]); maint_closed = [t for t in maint if not t['open']]
maint_subs = []; maint_nav = []
if maint_open:
    maint_nav.append(('maintenance-open', 'Open', f'{len(maint_open)} open'))
    maint_subs.append(sub('maintenance-open', 'Open', '', f'{len(maint_open)} open', tlist(maint_open), True))
if maint_closed:
    by = {}
    for t in sorted(maint_closed, key=natural): by.setdefault((SHIPPED.get(t['key']) or {}).get('number'), []).append(t)
    PN = {p['number']: p for p in MERGES}; body = ''
    for k, v in sorted(by.items(), key=lambda kv: PN[kv[0]]['merged_at'] if kv[0] else '9', reverse=True):
        p = PN.get(k); name = p['name'] if p else ('Closed' if not MERGES else 'Closed, not yet merged')
        lead = f'<p class="order">{esc(ptag(p))}. Merged {p["merged_at"][:10]} as <a href="{esc(p["url"])}">pull request {p["number"]}</a>.</p>' if p else ''
        body += (f'<details class="feat-done" id="maintenance-{slug(name)}" open><summary><h4>{esc(name)}</h4><span class="cnt">{len(v)}</span></summary>{lead}{tlist(v)}</details>')
    maint_nav.append(('maintenance-completed', 'Completed', f'{len(maint_closed)} closed'))
    maint_subs.append(sub('maintenance-completed', 'Completed', '', f'{len(maint_closed)} closed', body, True))
undesigned = [f for r in releases for f in r['feats'] if not f[0] and not any(k in BY and BY[k]['open'] for k in fkeys(f))]

def sec(key, title, blurb_text):
    return opt(f'sections.{key}.title', title), opt(f'sections.{key}.blurb', blurb_text)
mb = (opt('maintenance.blurb', 'Upkeep outside any release.') + ' ' + ' '.join(extra.get('maintenance', ([], []))[0])).strip()
SECTIONS = [
    ('completed', *sec('completed', 'Completed Work', 'Finished work toward a release: closed tickets by release, and work recorded with no ticket. Maintenance has its own section.'), len(closed) + nrecords, 'finished', completed_subs, completed_nav),
    ('current', *sec('current', 'Current Work', 'The release being built now.'), sum(nopen(v) for v in current) + len(loose_open), 'open', current_subs, current_nav),
    ('planned', *sec('planned', 'Planned Work', 'Later releases whose tickets are written.'), sum(nopen(v) for v in planned), 'open', planned_subs, planned_nav),
    ('future', *sec('future', 'Future Work', 'On the roadmap with no ticket yet, then ideas and non-goals.'), len(undesigned), 'not yet designed', future_subs, future_nav),
    ('maintenance', *sec('maintenance', 'Maintenance', mb), len(maint_open), f'open, {len(maint_closed)} closed', maint_subs, maint_nav)]
SECTIONS = [s for s in SECTIONS if s[0] not in (opt('sections.hide') or [])]
CARD_ROWS = opt('card_rows', 6)   # a card lists its last few groups; the section's page holds them all
def page(gid, title, blurb_text, n, unit, subs, nav):
    """One section as a page of its own: a bar back home and across to the other sections, then its groups."""
    body = ''.join(subs) or '<p class="order">Nothing here yet.</p>'
    others = ''.join(f'<a href="#{s[0]}"{" aria-current=page" if s[0] == gid else ""}>{esc(s[1])}</a>' for s in SECTIONS)
    return (f'<section class="page" id="{gid}" data-page="{gid}"><nav class="crumbs" aria-label="Sections"><a class="home" href="#home">← Home</a>{others}</nav>'
            f'<header class="phead"><h1>{esc(title)}</h1><span class="cnt">{n} {unit}</span></header><p class="gblurb">{inline(blurb_text)}</p>'
            f'{render.CONTROLS}{body}<p class="backhome"><a class="home" href="#home">← Back to the home page</a></p></section>')
cards = ''.join(f'<a class="scard {gid}" href="#{gid}"><span class="sct">{esc(title)}</span><span class="scn"><b>{n}</b> {unit}</span><span class="scb">{inline(blurb_text)}</span>'
                + ('<span class="scl">' + ''.join(f'<span><span>{esc(t)}</span><span class="cnt">{c}</span></span>' for sid, t, c in nav[-CARD_ROWS:]) + (f'<span><span>and {len(nav) - CARD_ROWS} more</span></span>' if len(nav) > CARD_ROWS else '') + '</span>' if nav else '') + '<span class="go">Open →</span></a>'
                for gid, title, blurb_text, n, unit, subs, nav in SECTIONS)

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
    words = {'prog': 'in progress', 'ready': 'ready to build', 'blocked': 'blocked by another ticket', 'decide': 'waiting on a decision'}
    return ', '.join(f'{c[k]} {words[k]}' for k in ('prog', 'ready', 'blocked', 'decide') if c.get(k))
tagof = {r['name']: r['tag'] for r in releases}
lines = []
hist_names = {r['name'] for r in history}
shipped_rel = [v for v in versions if (of(v) and not any(t['open'] for t in of(v))) or v in hist_names]
lines.append(f'<strong>{nclosed} of {tot}</strong> tickets are closed. ' + (f'Releases shipped: {", ".join(shipped_rel)}.' if 0 < len(shipped_rel) <= 4 else f'{len(shipped_rel)} releases have shipped, the latest {shipped_rel[-1]}.' if shipped_rel else 'No release has shipped yet.'))
for v in versions:
    if v in current:
        its = of(v); lines.append(f'<strong>Being built now: <a href="#release-{slug(v)}">{esc(v)}</a></strong>{" — " + inline(tagof[v]) if tagof.get(v) else ""}. {len(its) - nopen(v)} of {len(its)} tickets closed; {tally(its)}.')
if by_group: lines.append('<strong>Open outside any release:</strong> ' + ', '.join(f'<a href="#current-{slug(g)}">{esc(g)}</a> ({len(its)})' for g, its in by_group.items()) + '.')
if maint and 'maintenance' in [s[0] for s in SECTIONS]: lines.append(f'<strong><a href="#maintenance">{esc(SECTIONS[-1][1])}</a>:</strong> {len(maint_open)} open, {len(maint_closed)} closed.')
if planned: lines.append('<strong>Designed and waiting:</strong> ' + ', '.join(f'<a href="#release-{slug(v)}">{esc(v)}</a> ({nopen(v)} ticket{"" if nopen(v) == 1 else "s"})' for v in planned) + '.')
if undesigned: lines.append(f'<strong>Not yet designed:</strong> {len(undesigned)} items between there and the goal: ' + ', '.join(inline(split_feature(f[1])[1]) for f in undesigned) + '.')
# the path: maintenance (when the settings make it a step), each release, each undesigned item, the last being the goal
steps = []
if opt('maintenance.in_path') and maint:
    d = len(maint_closed); steps.append(('done' if d == len(maint) else 'now', opt('maintenance.path_title', 'Maintenance'), opt('maintenance.path_tag', 'upkeep outside any release'), f'{d} of {len(maint)}', d / len(maint), '#maintenance'))
for v in versions:
    its = of(v); d = sum(1 for t in its if not t['open'])
    if v in hist_names: steps.append(('done', v, tagof.get(v, ''), 'shipped', 1, '#history-' + slug(v))); continue
    st = 'done' if its and d == len(its) else 'now' if v in current else 'next'
    where = '#completed-' if st == 'done' else '#release-' if its else '#future-'
    steps.append((st, v, tagof.get(v, ''), f'{d} of {len(its)}' if its else 'no tickets yet', d / len(its) if its else 0, where + slug(v)))
keep = opt('path.shipped_shown', 3); done_steps = [x for x in steps if x[0] == 'done']
if len(done_steps) > keep:      # a long history is one step; the last few shipped releases stay
    dropped = done_steps[:len(done_steps) - keep]; steps = [x for x in steps if x not in dropped]
    steps.insert(0, ('done', f'{len(dropped)} earlier releases', f'{dropped[0][1]} to {dropped[-1][1]}', 'shipped', 1, '#completed'))
last_is_goal = opt('path.last_item_is_goal', True)
for k, f in enumerate(undesigned):
    last = last_is_goal and k == len(undesigned) - 1
    steps.append(('goalstep' if last else 'later', split_feature(f[1])[1], 'not yet designed; the destination' if last else 'not yet designed', '', 0, '#future'))
def plain(t):
    """Text for inside a link: a markdown link becomes its words, so links never nest."""
    return render.inline_plain(re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', t))
path = ''.join(f'<li class="{st}"><a href="{href}"><span class="sn">{plain(n)}</span><span class="stg">{plain(t)}</span>'
               + (f'<span class="bar"><span style="width:{round(100 * frac)}%"></span></span><span class="sc">{c}</span>' if c else '') + '</a></li>' for st, n, t, c, frac, href in steps)

# ---- the theme: the stylesheet's variables, overridden by a preset and then by the settings' own colours
THEMES = {
    'dark': {'scheme': 'dark', 'paper': '#101614', 'surface': '#18201d', 'ink': '#e6ece9', 'muted': '#9aa8a3', 'rule': '#2c3733', 'accent': '#5cc9b3', 'accent-soft': '#16332d',
             'done': '#7fcb8e', 'done-soft': '#173020', 'open': '#e6b756', 'open-soft': '#3a2d0e', 'idea': '#aab3be', 'idea-soft': '#252b33', 'ready': '#5cc9b3', 'ready-soft': '#16332d',
             'blocked': '#aab3be', 'blocked-soft': '#252b33', 'decide': '#e6b756', 'decide-soft': '#3a2d0e', 'prog': '#8fb4f0', 'prog-soft': '#1a2740', 'imp': '#b79cf0'},
    'light': {'scheme': 'light', 'paper': '#f6f7f5', 'surface': '#ffffff', 'ink': '#17201c', 'muted': '#586660', 'rule': '#d6ddd9', 'accent': '#0c6f5d', 'accent-soft': '#d9f0ea',
              'done': '#1d7032', 'done-soft': '#dcf2e0', 'open': '#855600', 'open-soft': '#f9e9c6', 'idea': '#515c6b', 'idea-soft': '#e8ecf1', 'ready': '#0c6f5d', 'ready-soft': '#d9f0ea',
              'blocked': '#515c6b', 'blocked-soft': '#e8ecf1', 'decide': '#855600', 'decide-soft': '#f9e9c6', 'prog': '#245bb5', 'prog-soft': '#dfe9fa', 'imp': '#6b46c1'}}
theme = {**THEMES[opt('theme', 'dark')], **(opt('colors') or {})}
CSS = (HERE / 'style.css').read_text() + '\n:root{color-scheme:' + theme.pop('scheme') + ';' + ''.join(f'--{k}:{v};' for k, v in theme.items()) + '}\n'

project = CFG.get('project', 'Project'); title = opt('title', 'Project Atlas')
docs_named = ', '.join(f'<code>{esc(p.name)}</code>' for p in (ROADMAP, SPEC, RECORDS) if p)
search = opt('search_description') or (f'The Project Atlas of {project}: where the project stands against its goal, then its completed, current, planned and future work and its maintenance, '
          f'with every release, feature and ticket shown whole. {re.sub(r'[*`]', '', one)} Also called a roadmap, release plan, project plan, backlog or status page.')
legend = ''.join(pill(c, w) for c, w in (('ready', 'Ready'), ('blocked', 'Blocked'), ('decide', 'Needs a decision'), ('prog', 'In progress'), ('done', 'Closed'), ('idea', 'Not yet designed')))
fonts = '' if opt('fonts') is False else ('<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700'
                                          '&family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet">')
goal_html = f'<div class="goal"><p class="gl">The goal</p><p>{inline(goal)}</p></div>' if goal else ''
out = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(opt('page_title') or f'{project}: {title}')}</title>
<meta name="claude:search" content="{esc(search)}">
{fonts}
<style>{CSS}</style></head><body>
<div class="wrap">
<section class="page" id="home" data-page="home">
<header class="top"><p class="eyebrow">{esc(opt('eyebrow', project))}</p><h1>{esc(title)}</h1>
<p class="lede">{inline(one)}</p>
<p class="asof">Built on {TODAY} from {docs_named + ' and ' if docs_named else ''}{esc(SRC_NAME)}. {esc(SRC_NAME)} is the authority on every ticket; this page is a copy for reading.</p></header>
<section class="status" aria-labelledby="st-h"><h2 id="st-h">Where the project stands</h2>
{goal_html}
<div class="stand">{''.join(f"<p>{l}</p>" for l in lines)}</div>
{f'<h3 class="pathh">The path to the goal</h3><ol class="path">{path}</ol>' if steps else ''}
</section>
<div class="legend">{legend}</div>
<section class="find" aria-labelledby="find-h"><h2 id="find-h">Find a ticket</h2>
<input id="gq" type="search" placeholder="Search every ticket by number, title or text" aria-label="Search every ticket">
<ul id="gres" class="gres" aria-live="polite"></ul></section>
<nav class="scards" aria-label="Sections">{cards}</nav>
</section>
{''.join(page(*s) for s in SECTIONS)}
</div>{render.JS}</body></html>'''
pathlib.Path(A.out).write_text(out)

# ---- the report, and the checks a page must pass before it is published
ids = re.findall(r' id="([^"]+)"', out); hrefs = set(re.findall(r'<a [^>]*href="#([^"]+)"', out))   # real links only: ticket text may quote one
dup = sorted({i for i in ids if ids.count(i) > 1}); dangling = sorted(hrefs - set(ids))
drawn = set(re.findall(r'<details class="ticket [a-z ]*" id="(issue-[^"]+)"', out))
missing = sorted(t['key'] for t in TICKETS if t['anchor'] not in drawn)
unknown = sorted({k for r in releases for f in r['feats'] for k in fkeys(f) if k not in BY})
print(f'wrote {A.out} ({len(out.encode()):,} bytes); {tot} tickets, {nclosed} closed')
for gid, stitle, _, n, unit, subs, nav in SECTIONS: print(f'  {stitle}: {n} {unit}' + ('; ' + ', '.join(f'{t} ({c})' for _, t, c in nav) if nav else ''))
problems = []
if dup: problems.append(f'duplicate ids: {dup[:8]}')
if dangling: problems.append(f'links to nothing on the page: {dangling[:8]}')
if missing: problems.append(f'tickets not drawn anywhere: {missing[:12]}')
if unknown: print(f'  note: the roadmap names tickets the tracker did not return: {unknown[:12]}')
if not goal: print('  note: no goal text found (set "goal", or docs.goal_heading)')
if problems:
    print('CHECKS FAILED: ' + '; '.join(problems)); sys.exit(1)
print('checks passed: every ticket drawn once, no duplicate ids, no dangling links')
