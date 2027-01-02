"""Builds a Project Atlas: a folder holding one self-contained page that says where a project stands
against its goal, and every ticket of its work queue, whole.

Usage:
  python3 build.py --config atlas.json --out <dir> [--root <repo>] [--tickets <file> ...]
                   [--data <dir>] [--dump model.json] [--model model.json]

  --config   the project's settings (see assets/atlas.example.json)
  --out      the folder to write: <dir>/index.html, and <dir>/tickets/ with one JSON per group (its
             tickets' rendered bodies, loaded when a ticket is shown), search.json (the home search: a list, or
             {"shards": ["search.1.json", ...]} when the list is over SHARD_BYTES, each shard a list) and
             built-files.json (the record of the build: {"plugin": the plugin's version, "commit": HEAD of --root, "" outside
             git, "sources": a sha256 over the git object ids of the config, documents and queue folder at HEAD ("" outside git), "files": every file the build wrote, "summary": {"closed", "total", "building", "needs_you", and "cancelled" only when above 0}: the home page's figures, for the Library; "total" leaves cancelled tickets out}; an older build's bare list of files, or a record without a summary, is read too). Serve the folder to look at it; it is not
             committed as one file, it is published as a version of the artifact
  --root     the repository the settings' paths are relative to (default: the current directory)
  --tickets  saved Jira search results, one or more JSON files (a Jira source only)
  --data     the plugin's data folder (default: $CLAUDE_PLUGIN_DATA): its library.json gives the top bar's ← Library link,
             drawn only for an https://claude.ai/ url
  --dump     also write the tickets model that was read, as JSON
  --model    build from a model written by --dump instead of asking the tracker (tests, replays)

The page (assets/style.css is how it looks): a top bar on every page; a home page (one card: the
goal, five stat tiles, what is in progress, the path to the goal); one page per section, as a compact
list of groups; one page per group (a board of five columns, or cards for closed and roadmap-only work);
and every ticket as a view of its own, with a ← Back pill that returns through the views visited:
  Completed Work  finished release work: fully closed groups, and entries in the record of finished
                  work that have no ticket, by the merged branch that carried them; closed maintenance
  Current Work    the releases being built: a ticket in progress, or (unless releases.md keeps it for later,
                  'later: yes') a ticket closed or a pull request or tag still to come; open tickets that
                  belong to no release
  Planned Work    releases not being built whose tickets are written
  Future Work     roadmap items with no ticket yet, then ideas and non-goals, as cards
  Maintenance     tickets outside any release: open ones, then closed ones by the branch that shipped them
The roadmap's words come from the roadmap document; every ticket comes from the tracker, which stays
the authority. Standard library only.

Settings read here besides those in assets/atlas.example.json (each with its default):
  brand                      the name in the top bar ("<project> Atlas")
  releases.shipped_by        "closed" (a version has shipped when every ticket is closed; see below for a files source)
                             or "tag" (only when a git tag matching releases.tag_pattern exists; a version with no tag,
                             above the highest tag, with no open ticket and one closed is under review, and counts as
                             current). Under either, a tag that names no release of the queue or roadmap is ignored,
                             unless its version is below them all
                             "closed" with a files source in git: the tickets close before the merge, so a version with
                             no open ticket and one closed is under review, and counts as current, until it is surely
                             merged: its section of releases.md is closed ('state: closed' or 'shipped') on the default
                             branch (local refs only), or a tag names it, as written (v1.0 is not v1.0.0), and no other
                             release. With no git, no default branch or no releases.md on it: closed tickets are enough
  releases.tag_pattern       "v{version}": a tag's name, {version} being 1.2.3
  releases.main              "main": the branch whose merge commits are the merged pull requests (files source). When
                             not set, the default branch is read as origin/HEAD, main and master
  maintenance.patch_marker   "Maintenance Patch": a release whose title holds it is maintenance, listed under Completed Work
  maintenance.products       none; [["engine", "Engine"], ...]: Maintenance is one board per product (label "product:<key>")
  maintenance.in_path        false; maintenance.path_title, maintenance.path_tag: the path's maintenance step
  path.planned_shown         5: planned releases the path names before "N more releases"
  path.shipped_shown         0: shipped releases the path names (0 = all); more than that fold into one step
  path.last_item_is_goal     true: the last not-yet-designed item is the destination
"""
import argparse, datetime, html, json, os, pathlib, posixpath, re, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gate, render, sources

SHARD_BYTES = 8 * 1024 * 1024   # one search shard, in UTF-8 bytes (tests run the build with a lower value)

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('--config', required=True); ap.add_argument('--out', required=True); ap.add_argument('--root', default='.')
ap.add_argument('--tickets', nargs='*'); ap.add_argument('--dump'); ap.add_argument('--model')
ap.add_argument('--data', help='the plugin data folder, where library.json records the Library; default: $CLAUDE_PLUGIN_DATA')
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
    if re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', u): return render.safe_url(u)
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
def unlabel(text):
    """('Gate', 'A round is…') for '**Gate:** a round is…': a bold lead whose colon is inside the bold and which
    carries no feature code is a label, not a title, so the line is read as one with no bold lead: the words after
    the label, the first capitalised when it is all lower-case letters. A label with nothing after it is the line, without its colon: ('', 'Gate').
    Any other line comes back as ('', text)."""
    m = re.match(r'^\*\*([^*]+?):\s*\*\*\s*(.*)$', text)
    if not m or FEATCODE.match(m.group(1).strip()): return '', text
    label, words = m.group(1).strip(), m.group(2).strip()
    if not words: return '', label
    first = words.split()[0]
    if first.isalpha() and first.islower(): words = words[0].upper() + words[1:]      # 'iOS', 'v1' and `code` stay as written
    return label, words
def split_feature(text):
    """'**F1 — Title**: rest' -> (code, title, rest). An item with no bold lead is all title; a labelled one
    (unlabel) takes its title from the words after the label."""
    line = unlabel(text)[1]
    if line != text and not line.startswith('**'): return ('', *clause(line))
    text = line
    m = re.match(r'^\*\*(.+?)\*\*(?::|\s—|\s\()?\s*(.*)$', text)
    title, rest = (m.group(1), text[m.end(1) + 2:].lstrip(': ').strip()) if m else (text, '')
    code = ''; tm = FEATCODE.match(title)
    if tm: code, title = tm.group(1), tm.group(2)
    return code, title, rest
def clause(text):
    """'Dark mode. Follows the system.' -> ('Dark mode', 'Follows the system.'): the first clause, and what follows it."""
    m = re.search(r'(?<=[.:;!?])\s|\s—\s', text)
    return (text[:m.start()].rstrip('.:;'), text[m.end():].strip()) if m else (text.rstrip('.'), '')
def short_name(text):
    """The short name of a roadmap item, the one rule for every Future Work row: a bold lead's title (its code removed), else the
    text with a leading *status:* removed, cut at a bracket, ';' or ': ', then at its first clause."""
    text = unlabel(strip_ref(text))[1]
    if text.startswith('**'): name = split_feature(text)[1]
    else: name = re.split(r'\s[(\[]|;|:\s', re.sub(r'\*\*', '', re.sub(r'^\*[^*]+?:?\*:?\s*', '', text)), maxsplit=1)[0]
    return clause(name.strip())[0]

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
def gfile(key, label=None):
    """The file name (inside tickets/) that holds the ticket bodies, and the list beside them, of one page's tickets:
    `key` names the page, `label` (the group or branch the page is about) names the file."""
    if key not in GFILE:
        n = s = slug(label or key) or 'group'; i = 2
        while n in set(GFILE.values()) | {'search', 'built-files'}: n = f'{s}-{i}'; i += 1
        GFILE[key] = n
    return GFILE[key]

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
        code, title, _ = split_feature(strip_ref(f[1])); label = (code + ' — ' if code else '') + title
        for k in keys(f[1]): FEATOF[k] = label
        for kid in f[2]:
            for k in keys(kid[1]): FEATOF[k] = label

# releases that share a version number keep the order of releases.md (the source's groups, else the roadmap)
ORDER = {n: i for i, n in enumerate(dict.fromkeys([*GROUPS_INFO, *(r['name'] for r in releases)]))}
versions = sorted({grp(t) for t in TICKETS if version(grp(t))} | {r['name'] for r in releases if version(r['name'])},
                  key=lambda n: (version(n), ORDER.get(n, len(ORDER)), n))
def of(name): return [t for t in TICKETS if grp(t) == name]
# cancelled tickets are never open work and never count as closed: they are left out of totals and bars, and named apart
def is_gone(t): return not t['open'] and bool(t.get('cancelled'))
def is_done(t): return not t['open'] and not t.get('cancelled')
def counted(ts): return [t for t in ts if not is_gone(t)]
def off_words(n): return f' · {n} cancelled' if n else ''
def cx(ts): return off_words(sum(1 for t in ts if is_gone(t)))
# a cancelled release: releases.md says so, or it has tickets and every one is cancelled. It has a section of its own
CANCELLED = {g for g in {grp(t) for t in TICKETS} | set(GROUPS_INFO) if not g.startswith(MPREFIX)
             and ((GROUPS_INFO.get(g) or {}).get('state') == 'cancelled' or (of(g) and all(is_gone(t) for t in of(g))))}
versions = [v for v in versions if v not in CANCELLED]
def under_way(v): return any(t['open'] and t.get('in_progress') for t in of(v))
open_versions = [v for v in versions if any(t['open'] for t in of(v))]
if open_versions:   # of the lowest number, the release with work under way comes first
    tied = [v for v in open_versions if version(v) == version(open_versions[0])]
    open_versions[:len(tied)] = sorted(tied, key=lambda v: not under_way(v))
# shipped_by "tag": a version has shipped only when a git tag names it; its tickets close on its branch, before the merge
SHIP = opt('releases.shipped_by', 'closed')
_tpre, _, _tpost = opt('releases.tag_pattern', 'v{version}').partition('{version}')
_tagre = re.compile('^' + re.escape(_tpre) + r'(\d+)\.(\d+)(?:\.(\d+))?' + re.escape(_tpost) + '$')
# every tag that names a version, under either rule (a missing patch is 0, as in version())
def tag_versions(names): return {tuple(int(x or 0) for x in m.groups()) for m in (_tagre.match(x) for x in names) if m}
# every release of the queue or the roadmap, by name. A tag of any other version is ignored, whatever the rule, unless it
# is below them all: a release from before the queue
NAMED = {n for n in [*GROUPS_INFO, *versions, *(r['name'] for r in releases)] if version(n) and n not in CANCELLED}
_named = {version(n) for n in NAMED}
TAGGED = {x for x in tag_versions(MODEL.get('tags', [])) if x in _named or x < min(_named, default=())}
RELEASED = TAGGED if SHIP == 'tag' else set()
HIGHEST = max(RELEASED) if RELEASED else ()
def in_review(v):
    """Under review: no tag, above the highest tag, no open ticket, and at least one done."""
    return (SHIP == 'tag' and version(v) not in RELEASED and version(v) > HIGHEST and v not in open_versions
            and any(render.state_of(t)[0] == 'done' for t in of(v)))
MERGED = {p['number'] for p in MERGES}
def kept(v):
    """Kept for later: the release's 'later: yes' line in releases.md."""
    return bool((GROUPS_INFO.get(v) or {}).get('later'))
def pr_coming(v):
    """The release's pull request is still to merge: its pr-status says so, or, with no status, the release is open."""
    i = GROUPS_INFO.get(v) or {}
    if not i.get('pr') or i['pr'] in MERGED: return False
    status = i.get('pr_status')
    return status != 'merged' if status else i.get('state') == 'open'
def has_closed_work(v): return any(render.state_of(t)[0] == 'done' for t in of(v))
# being built: a ticket in progress; or, unless kept for later, a ticket closed or a pull request or tag still to come
ON_MAIN = None if SHIP == 'tag' else MODEL.get('on_main')   # None: it cannot be told, so closed tickets are enough
def parts(m): return tuple(int(x) for x in m.groups() if x is not None)   # as written: 1.0 is not 1.0.0
def merged_in(v):
    """A sure sign that a release was merged: its section is closed on the default branch, or a tag names it and no
    other release. The roadmap's ticks are no sign: they are made on the release branch."""
    if v in ON_MAIN['closed']: return True
    mine = parts(VERSION.match(v))
    return (any(m and parts(m) == mine for m in map(_tagre.match, ON_MAIN['tags']))
            and sum(parts(VERSION.match(n)) == mine for n in NAMED) == 1)
# every ticket closed, but not merged: under review, not shipped
UNMERGED = set() if ON_MAIN is None else {v for v in versions
                                          if v not in open_versions and has_closed_work(v) and not merged_in(v)}
current = ({v for v in open_versions if under_way(v) or not kept(v) and (has_closed_work(v) or pr_coming(v))}
           | {v for v in versions if v not in open_versions and not kept(v) and (in_review(v) or has_closed_work(v) and pr_coming(v))}
           | UNMERGED)
planned = [v for v in open_versions if v not in current]
next_up = next((v for v in planned if not kept(v) and version(v) not in RELEASED), None)
first_open = version(open_versions[0]) if open_versions else None
def is_history(r):
    """A release the roadmap describes that has no ticket: finished before the tracker held the work
    when its version precedes the release being built (or nothing is open), or every item is ticked."""
    if not version(r['name']) or of(r['name']): return False
    return first_open is None or version(r['name']) < first_open or (r['feats'] and all(f[0] for f in r['feats']))
history = [r for r in releases if r['name'] not in CANCELLED and is_history(r)]
future_rel = [r for r in releases if r['name'] not in CANCELLED and (not version(r['name']) or not of(r['name'])) and not is_history(r)]
loose_open = [t for t in TICKETS if t['open'] and not version(grp(t)) and not is_maint(t)]
hist_names = {r['name'] for r in history}
def rel(name): return next((x for x in releases if x['name'] == name), None)
def first_sentence(d):
    d = (d or '').strip(); return re.split(r'(?<=[.!?])\s', d, maxsplit=1)[0].rstrip('.:') if d else ''
def unv(v, t): return re.sub(r'^\s*' + re.escape(v) + r'\s*[:\-—·]\s*', '', t or '')    # a title beside its version, without the version again
def theme(name):
    """A release's name beside its version: the first sentence of its story in releases.md (a files source), else the roadmap's tagline."""
    story = (GROUPS_INFO.get(name) or {}).get('description') if KIND == 'files' else ''
    r = rel(name)
    return unv(name, first_sentence(re.sub(r'[*`]', '', story or '')) or (r['tag'] if r else ''))
def tagline(name):
    """The tagline of a release's roadmap heading ("v0.5.0 — images" gives "images"), or '' when the roadmap gives none."""
    r = rel(name); return (r['tag'] if r else '') or ''
def gist(ps): return first_sentence(plain(ps[0])) if ps else ''
def gpid(g):
    """The page of a group of tickets: finished, a release being built or waiting, open work outside any release, or cancelled."""
    if g in CANCELLED: return 'cancelled-' + slug(g)
    if not any(t['open'] for t in of(g)) and g not in current: return 'completed-' + slug(g)
    return ('release-' if version(g) else 'current-') + slug(g)
def vpage(v):
    """The page of the release a version names, or None."""
    for n in (v, v.lstrip('v')):
        if n in CANCELLED: return gpid(n)
        if n in hist_names: return 'history-' + slug(n)
        if of(n) and not is_maint(of(n)[0]): return gpid(n)
        if any(r['name'] == n for r in future_rel): return 'future-' + slug(n)
    return None

# ---- the frame: the top bar, the search with its legend, the ← Back pill
def sec(key, title, blurb_text):
    return opt(f'sections.{key}.title', title), opt(f'sections.{key}.blurb', blurb_text)
PRODUCTS = [tuple(p) for p in (opt('maintenance.products') or [])]      # [(key, label)]: Maintenance is one board per product
PMARK = opt('maintenance.patch_marker', 'Maintenance Patch')             # a release whose title holds this is a patch: maintenance
mb = opt('maintenance.blurb', 'Planned upkeep outside any release, by the product it targets. Finished maintenance is under Completed Work.' if PRODUCTS else 'Upkeep outside any release.')
if not PRODUCTS: mb = (mb + ' ' + ' '.join(extra.get('maintenance', ([], []))[0])).strip()    # with products the blurb is the reference's alone
SECDEF = {
    'completed': sec('completed', 'Completed Work', 'Everything finished, in two categories: feature work toward a release (closed tickets by release, and work recorded before the queue held tickets), and maintenance: patch releases, then other maintenance by the branch that shipped it.'),
    'current': sec('current', 'Current Work', 'The release being built now.'),
    'planned': sec('planned', 'Planned Work', 'Later releases whose tickets are written.'),
    'future': sec('future', 'Future Work', 'On the roadmap with no ticket yet, then ideas and non-goals.'),
    'maintenance': sec('maintenance', 'Maintenance', mb)}
if CANCELLED: SECDEF['cancelled'] = sec('cancelled', 'Cancelled', 'Releases that were called off. Their tickets are counted as cancelled, not as closed.')
VISIBLE = [(i, SECDEF[i][0]) for i in SECDEF if i not in (opt('sections.hide') or [])]
SECC = {'completed': 'done', 'current': 'prog', 'planned': 'warn', 'future': 'idea', 'maintenance': 'ok', 'cancelled': 'idea'}   # the section's colour class
project = CFG.get('project', 'Project'); title = opt('title', 'Project Atlas')
SHORT = {'completed': 'Completed', 'current': 'Current', 'planned': 'Planned', 'future': 'Future', 'maintenance': 'Maintenance', 'cancelled': 'Cancelled'}
WORK = 'current' if any(i == 'current' for i, _ in VISIBLE) else (VISIBLE[0][0] if VISIBLE else None)   # the section Work opens on
def library_url():
    """The Library's url as Charter recorded it in <data>/library.json, or '' (no data folder, no record, not https://claude.ai/...)."""
    folder = A.data or os.environ.get('CLAUDE_PLUGIN_DATA')
    if not folder: return ''
    try: d = json.loads((pathlib.Path(folder) / 'library.json').read_text(encoding='utf-8'))
    except (OSError, ValueError): return ''
    u = d.get('url') if isinstance(d, dict) else None
    return u if isinstance(u, str) and u.startswith('https://claude.ai/') else ''
LIBRARY = library_url()
def topbar(cur):
    """Home and Work; Work is current on every work page (a section, a page below one, the ticket view). A ← Library link follows when the Library is recorded."""
    tabs = [('home', 'Home', cur == 'home')] + ([(WORK, 'Work', cur in SECDEF or cur == 'ticket')] if WORK else [])
    tabs = ''.join(f'<a href="#{i}"{" aria-current=page" if c else ""}>{t}</a>' for i, t, c in tabs)
    lib = f'<a class="libback" href="{esc(LIBRARY, quote=True)}">← Library</a>' if LIBRARY else ''
    return f'<header class="crumbs"><div class="topin"><a class="brand" href="#home">{esc(opt("brand", project + " Atlas"))}</a><nav class="tabs-nav sx" aria-label="Pages">{tabs}</nav>{lib}</div></header>'
COUNTS = {}   # each section's count, filled once the section pages are built
def subnav(cur):
    """The Work sub-navigation: the five sections with their counts, `cur` the one the page belongs to."""
    here = ' aria-current="page"'
    links = ''.join(f'<a href="#{i}"{here if i == cur else ""}>{SHORT[i]}<span class="cnt">{COUNTS[i]}</span></a>' for i, _ in sorted(VISIBLE, key=lambda v: SHORT[v[0]]))
    return f'<nav class="subnav sx" aria-label="Work"><span class="sublab">Work</span>{links}</nav>' if links else ''
legend = ''.join(pill(c, w) for c, w in (('ready', 'Ready'), ('blocked', 'Blocked'), ('decide', 'Needs a decision'), ('prog', 'In progress'), ('done', 'Closed'), ('idea', 'Not yet designed')))
def searchbox(results=False, placeholder='Search', label=None):
    """The search with its legend; the placeholder names what it searches (the home page: every ticket; a section's list: the section)."""
    return ('<div class="sbar"><div class="psearch"><svg class="si" viewBox="0 0 16 16" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M10.7 9.6a5.5 5.5 0 1 0-1.1 1.1l3.4 3.4 1.1-1.1zM6.5 10A3.5 3.5 0 1 1 6.5 3a3.5 3.5 0 0 1 0 7z"/></svg>'
            f'<input type="search" placeholder="{esc(placeholder)}" aria-label="{esc(label or placeholder)}" autocomplete="off"><button type="button" class="qx" aria-label="Clear the search">×</button></div>'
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
PAGELAB = {}      # page id -> the group or branch the page is about (names its tickets/ file)
def reg(pid, ts, label=None):
    if label: PAGELAB[pid] = label
    for t in ts: PAGEOF[t['key']] = pid
def tfile(t):
    """The tickets/ file of a ticket's own page: the group of tickets the reader sees beside it (the page that lists the ticket, not the ticket's release)."""
    pid = PAGEOF.get(t['key'])
    return gfile(pid or 'group:' + grp(t), PAGELAB.get(pid) or grp(t))
def kcard(t):
    """A ticket as a small card, drawn once; it opens the ticket view. Its page is not known yet: data-g is filled in once every page is built."""
    st = render.state_of(t)
    w = f'<span class="kw">waits on {esc(" ".join(t["open_blockers"]))}</span>' if st[0] == 'blocked' and t.get('open_blockers') else ''
    if st[0] == 'cancelled': w = f'<span class="kw">{st[1]}</span>'
    return (f'<a class="kc {st[0]}" id="{t["anchor"]}" href="#{t["anchor"]}" data-g="@@G:{t["key"]}@@"><span class="kn">{esc(t["key"])}</span>'
            f'<span class="kt">{esc(t["title"])}</span>{w}</a>')
def board(ts):
    cols = {c: [] for c, _ in render.COLS}
    for t in render.order(ts): cols[render.col_of(t)].append(t)
    head = lambda c, n, v: f'<h3><span class="sd {c}"></span>{n}<span class="bn">{len(v)}</span></h3>'
    out = []
    for c, n in render.COLS:
        off = [t for t in cols[c] if is_gone(t)]; here = counted(cols[c])      # cancelled sit under their own heading, below Closed
        out.append(f'<section class="bcol {c}">' + head(c, n, here) + (''.join(kcard(t) for t in here) or '<p class="none">None.</p>')
                   + (head('cancelled', 'Cancelled', off) + ''.join(kcard(t) for t in off) if off else '') + '</section>')
    return '<div class="bcols sx">' + ''.join(out) + '</div>'
def grid(ts):
    """A closed group's tickets as a grid of the same cards, under each roadmap feature that names them."""
    feats = {}
    for t in sorted(ts, key=natural): feats.setdefault(FEATOF.get(t['key']), []).append(t)
    if None in feats: feats[None] = feats.pop(None)        # the tickets no feature names come last
    cards = lambda v: '<div class="kgrid">' + ''.join(kcard(t) for t in v) + '</div>'
    if set(feats) == {None}: return cards(sorted(ts, key=natural))
    return ''.join(f'<h2 class="sh">{inline(k or "Other tickets")}</h2>' + cards(v) for k, v in feats.items())
def dots(ts):
    c = {}
    for t in ts:
        if t['open']: k = render.state_of(t)[0]; c[k] = c.get(k, 0) + 1
    return '<span class="dots">' + ''.join(f'<span class="dc"><span class="sd {k}"></span>{c.get(k, 0)}</span>' for k in ('decide', 'prog', 'ready', 'blocked')) + '</span>'   # every state, zeros too, as the reference shows them

def row(pid, secid, name, title_, ts=None, ctext=''):
    """One group in a section's list: the version as a pill in the section's colour, its title, a thin bar and
    n/m, then the open tickets by state as dots, or the count as a pill when none is open."""
    c = SECC[secid]; tail = ''
    if ts is not None:
        n = len(counted(ts)); k = sum(1 for t in ts if is_done(t)); tail = (f'<span class="rbar"><span class="bar"><span style="width:{round(100 * k / n) if n else 0}%"></span></span><span class="rn">{k}/{n}{cx(ts)}</span></span>'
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
BOLDLEAD = re.compile(r'^\*\*(.+?)\*\*\s*(.*)$', re.S)
STATUS = re.compile(r'^\*([^*]+?):?\*:?\s*(.*)$', re.S)
def part_of(box, text):
    """One sub-item of a roadmap item as a part: (group, html). Group 0 is specced out, 1 still to spec, 2 rulings and notes."""
    m = BOLDLEAD.match(text)
    if not m:
        return 2, (f'<div class="part"><div class="ph">{pill("idea", "Ruled" if text.startswith("Ruled") else "Note")}</div>'
                   + clamp(f'<p>{vlinks(inline(text))}</p>') + landing(text) + '</div>')
    lab, body = m.group(1).rstrip(':'), m.group(2).lstrip(' :,;').strip(); low = body.lower()
    designed = low.startswith('(designed') and not low.startswith('(designed in part')
    ps = (('decide', 'Designed in part') if low.startswith('(designed in part') else ('ready', 'Designed') if low.startswith('(designed') or box is True
          else ('idea', 'Not drafted') if 'not drafted' in lab.lower() or box is False else None)
    return (0 if designed or box is True else 1), (f'<div class="part"><div class="ph"><b>{inline(lab)}</b>{pill(*ps) if ps else ""}</div>'
                                                    + clamp(f'<p>{vlinks(inline(body))}</p>') + landing(text) + '</div>')
def idea_title(text):
    """An idea's title and the text after it: the words up to a bracket, ';' or ': ', links read as their words."""
    flat = re.sub(r'\*\*', '', re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text))
    title_ = re.split(r'\s[(\[]|;|:\s', flat, maxsplit=1)[0].strip().rstrip('.,'); words = title_.split()
    m = re.match(r'^[\s*_`]*' + r'[\s*_`]+'.join(map(re.escape, words)) + r'[*_`]*', text, re.I) if words else None
    return title_[:1].upper() + title_[1:], (text[m.end():].lstrip(' .,;:') if m else text)
def fcard(node, label=None):
    """A roadmap item as a card: code, title and state; its text; the releases it lands in; its parts; its tickets.
    `label` makes it an idea or non-goal: the pill is the label, or the item's own leading *status:*."""
    checked, text, kids = node; text = strip_ref(text); ks = list(dict.fromkeys(fkeys(node)))
    st = None
    if label:
        st = ('idea', label); sm = STATUS.match(text)
        if sm: text = sm.group(2); st = ('ready' if sm.group(1).strip().lower().startswith('built') else 'decide', sm.group(1).strip().rstrip(':'))
    flab, line = unlabel(text)                                                # a label keeps its place in the header
    code, title_, rest = split_feature(line)
    if not line.lstrip().startswith('**'):                                    # no bold lead: the first clause is the title
        title_, rest = idea_title(line) if label else clause(title_)
    tks = [k for k in ks if k in BY]; tks = [k for k in tks if BY[k]['open']] + [k for k in tks if not BY[k]['open']]
    nopn = sum(1 for k in tks if BY[k]['open'])
    st = st or (('done', 'Shipped') if checked else ('prog', f'{nopn} open') if nopn else ('idea', 'Not yet designed'))
    rows = [[], [], []]       # specced out, still to spec, rulings and notes; roadmap order within each
    for kid in kids:
        g, h = part_of(kid[0], kid[1]); rows[g].append(h)
    gs = [(n, g) for n, g in zip(('Specced out', 'Still to spec', 'Rulings and notes'), rows) if g]
    parts = ''.join(''.join(g) for _, g in gs) if len(gs) < 2 else ''.join(
        f'<div class="ipgroup"><h5 class="ipgh">{n}<span class="cnt">{len(g)}</span></h5>{"".join(g)}</div>' for n, g in gs)
    codepill = '<span class="pill-code">' + esc(code) + '</span>' if code else ''
    if flab: codepill += f'<span class="flab">{inline(flab)}</span>'
    return (f'<article class="fc {st[0]}"><header>{codepill}<h4>{inline(title_)}</h4>{pill(*st)}</header>'
            + (clamp(f'<p>{vlinks(inline(rest))}</p>') if rest else '') + landing(text)
            + (render.panel('Parts', parts, len(kids)) if parts else '')
            + (f'<div class="tks">{"".join(render.ref(k, "chip") for k in tks)}</div>' if tks else '') + '</article>')
def fgrid(nodes, label=None): return '<div class="cgrid">' + ''.join(fcard(n, label) for n in nodes) + '</div>'
def gpage(pid, secid, h1, ts, body, lead_html='', parent=None, done=False, name=None):
    """A group of tickets as a page of its own; its heading says, in plain muted text, how many it closed
    ("5 closed" for a finished group, "0 of 7 closed" otherwise); its search names the group ("Search v0.5.0's tickets")."""
    name = name or html.unescape(re.sub(r'<[^>]+>', '', h1)); reg(pid, ts, name); n = len(counted(ts)); k = sum(1 for t in ts if is_done(t))
    words = (f'{n} closed' if done else f'{k} of {n} closed') + cx(ts)
    if ts and not n: words = f'{len(ts)} cancelled'
    page(pid, secid, back(parent or secid) + phead(h1, f'<span class="cnt">{words}</span>') + searchbox(placeholder=f"Search {name}'s tickets") + lead_html + body)

# ---- Completed Work: records with no ticket by the branch that carried them, history, then fully closed groups
all_closed = [t for t in TICKETS if is_done(t)]
gone_rows = []; off = {}     # the cancelled releases' rows; each other section's count of cancelled tickets
def gkey(name): return (0, version(name)) if version(name) else (1, (0,))
comp_feat = []; comp_maint = []; cur_rows = []; plan_rows = []; nav ={i: [] for i in SECDEF}; nrecords = 0; ncomp = 0   # ncomp: tickets of groups that are wholly closed
for p in MERGES:
    recs = [(h, b) for h, b, hashes in LOOSE if any(o.startswith(x) for x in hashes for o in p['commits'])]
    if not recs: continue
    nrecords += len(recs); pid = 'shipped-' + slug(p['name']); nrec = f'{len(recs)} record' + ('' if len(recs) == 1 else 's')
    lead_ = f'<p class="order">Merged {p["merged_at"][:10]} as <a href="{esc(render.safe_url(p["url"]))}">pull request {p["number"]}</a>. It has no ticket, so it is recorded in {esc(RECNAME)} only.</p>'
    body = '<div class="recs">' + ''.join(render.panel(inline(h), render.render_body(b)) for h, b in recs) + '</div>'
    page(pid, 'completed', back('completed') + phead(esc(p['name']), f'<span class="pill s-done">{nrec}</span>') + searchbox() + lead_ + body)
    comp_feat.append(row(pid, 'completed', p['name'], ptag(p), None, nrec)); nav['completed'].append((p['name'], nrec))   # the branch is the chip, like a release
for r in sorted(history, key=lambda r: version(r['name'])):
    pid = 'history-' + slug(r['name']); n = f'{len(r["feats"])} item' + ('' if len(r['feats']) == 1 else 's'); nrecords += len(r['feats'])
    page(pid, 'completed', back('completed') + phead(esc(r['name'] + (' · ' + theme(r['name']) if theme(r['name']) else '')), f'<span class="pill s-done">{n}</span>') + searchbox()
         + '<p class="order">Shipped before the tracker held this work; described in the roadmap only.</p>' + paras(r['ps']) + fgrid(r['feats']))
    comp_feat.append(row(pid, 'completed', r['name'], theme(r['name']) or 'Release', None, n)); nav['completed'].append((r['name'], n))
# ---- the groups of tickets: a board while any is open (or the release is under review), cards under each roadmap
# feature once all are closed
patch_rows = []
for g in sorted({grp(t) for t in TICKETS if not is_maint(t)} | CANCELLED, key=gkey):
    ts = of(g); r = rel(g); pid = gpid(g); op = any(t['open'] for t in ts); tag = theme(g) if version(g) else ''
    gone = g in CANCELLED
    live = not gone and (op or g in current)       # a board, not a list of finished work
    if KIND == 'files':                            # the reference's lead: the roadmap's words on a board, the story of a finished release
        desc = (GROUPS_INFO.get(g) or {}).get('description') or ''
        lead_html = (paras(r['ps']) if r and r['ps'] else '') if live else (f'<p class="order">{esc(desc)}</p>' if desc else '')
    else:
        lead_html = gdesc(g) + paras(r['ps'] if r else [])
    h1 = esc(g + (' · ' + tag if version(g) and tag else ''))
    patch = not live and not gone and bool(PMARK) and PMARK in theme(g)      # a patch release ships maintenance tickets, so it is maintenance
    if gone: secid = 'cancelled'; body = grid(ts) or '<p class="none">No tickets.</p>'
    elif not live: secid = 'completed'; body = grid(ts)
    else:
        secid = 'planned' if version(g) and g not in current else 'current'
        body = board(ts)
    gpage(pid, secid, h1, ts, body, lead_html, done=secid == 'completed', name=g)
    rtitle = (tag or 'Release') if version(g) else g
    closed_words = f'{len(ts)} cancelled' if gone else f'{sum(1 for t in ts if is_done(t))} closed{cx(ts)}'
    rw = row(pid, secid, g if version(g) else '', rtitle, None, closed_words) if secid in ('completed', 'cancelled') else row(pid, secid, g if version(g) else '', rtitle, ts)
    if secid == 'completed': (patch_rows if patch else comp_feat).append(rw); ncomp += len(ts)
    if not gone: off[secid] = off.get(secid, 0) + sum(1 for t in ts if is_gone(t))
    nav[secid].append((('Maintenance: ' if patch else '') + g, f'{sum(1 for t in ts if t["open"])} open' if op else closed_words))
    if secid == 'cancelled': gone_rows.append(rw)
    elif secid == 'current': cur_rows.append(rw)
    elif secid == 'planned': plan_rows.append(rw)
nopen = lambda v: sum(1 for t in of(v) if t['open'])

# ---- Future Work: roadmap items with no ticket yet, as cards
fut_rows = []
for r in future_rel:
    pid = 'future-' + slug(r['name']); n = f'{len(r["feats"])} items'; rtag = theme(r['name'])
    page(pid, 'future', back('future') + phead(esc(r['name'] + (' · ' + rtag if rtag else '')), f'<span class="pill s-idea">{n}</span>') + searchbox()
         + paras(r['ps']) + (fgrid(r['feats']) or '<p class="none">Nothing here yet.</p>'))
    words = ', '.join(short_name(f[1]) for f in r['feats'])
    fut_rows.append(row(pid, 'future', r['name'], rtag or gist(r['ps']) or words or r['name'], None, n)); nav['future'].append((r['name'], n))
for key, lab in (('ideas', 'Idea'), ('non_goals', 'Non-goal')):
    if key not in extra: continue
    ps, its = extra[key]; t_ = NAMES[key]; pid = 'future-' + slug(t_); n = f'{len(its)} items' if its else 'none'
    page(pid, 'future', back('future') + phead(esc(t_), f'<span class="pill s-idea">{n}</span>') + searchbox() + (clamp(paras(ps), True) if ps else '') + (fgrid(its, lab) or '<p class="none">Nothing here yet.</p>'))
    words = ', '.join(short_name(i[1]) for i in its[:3])   # the reference names the first three of these
    fut_rows.append(row(pid, 'future', t_, gist(ps) or words or t_, None, n)); nav['future'].append((t_, n if its else ''))

# ---- Maintenance: open tickets first, then closed ones by the branch that shipped them
maint = [t for t in TICKETS if is_maint(t)]; maint_open = render.order([t for t in maint if t['open']]); maint_closed = [t for t in maint if is_done(t)]
maint_gone = [t for t in maint if is_gone(t)]
maint_rows = []
msec = 'completed' if PRODUCTS else 'maintenance'       # with products, finished maintenance is under Completed Work only
if PRODUCTS:
    # one board per product: the tickets labelled "product:<key>"; a ticket with none is under "No product named yet"
    def product_of(t): return next((k for k, _ in PRODUCTS if 'product:' + k in t['labels']), None)
    for k, name in PRODUCTS + [(None, 'No product named yet')]:
        its = [t for t in maint_open if product_of(t) == k]
        if k is None and not its: continue
        pid = 'maintenance-' + (k or 'unassigned')
        if its:
            reg(pid, its, name)
            page(pid, 'maintenance', back('maintenance') + phead(esc(name), f'<span class="pill s-ok">{len(its)} planned</span>') + searchbox(placeholder=f"Search {name}'s tickets") + board(its))
            maint_rows.append(row(pid, 'maintenance', name, f'{len(its)} planned', its))
        else:
            page(pid, 'maintenance', back('maintenance') + phead(esc(name), '<span class="pill s-ok">nothing planned</span>') + '<p class="order">No maintenance is planned for this product.</p>')
            maint_rows.append(row(pid, 'maintenance', name, 'Nothing planned', None, 'none'))
        nav['maintenance'].append((name, f'{len(its)} planned'))
elif maint_open:
    gpage('maintenance-open', 'maintenance', 'Open maintenance', maint_open, board(maint_open))
    maint_rows.append(row('maintenance-open', 'maintenance', '', 'Open', maint_open)); nav['maintenance'].append(('Open', f'{len(maint_open)} open'))
if maint_closed:
    by = {}
    for t in sorted(maint_closed, key=natural): by.setdefault((SHIPPED.get(t['key']) or {}).get('number'), []).append(t)
    PN = {p['number']: p for p in MERGES}
    for k, v in sorted(by.items(), key=lambda kv: PN[kv[0]]['merged_at'] if kv[0] else '9', reverse=True):
        p = PN.get(k); name = p['name'] if p else ('Closed' if not MERGES else 'Closed, not yet merged'); pid = 'maintenance-' + slug(name)
        lead_ = f'<p class="order">{esc(ptag(p))}. Merged {p["merged_at"][:10]} as <a href="{esc(render.safe_url(p["url"]))}">pull request {p["number"]}</a>.</p>' if p else ''
        gpage(pid, msec, esc(name), v, grid(v), lead_, done=True)
        chip, rt = (name, ptag(p)) if p else ('', name)       # a merged branch is the chip and its pull request's title the row's words
        comp_maint.append(row(pid, msec, chip, rt, None, f'{len(v)} closed')); nav[msec].append((name, f'{len(v)} closed'))
        if not PRODUCTS: maint_rows.append(row(pid, msec, chip, rt, v))
if maint_gone:
    n = f'{len(maint_gone)} cancelled'
    gpage('maintenance-cancelled', 'maintenance', 'Cancelled maintenance', maint_gone, grid(maint_gone))
    maint_rows.append(row('maintenance-cancelled', 'maintenance', '', 'Cancelled', None, n)); nav['maintenance'].append(('Cancelled', n))
undesigned = [f for r in releases if r['name'] not in CANCELLED for f in r['feats'] if not f[0] and not any(k in BY and BY[k]['open'] for k in fkeys(f))]

def secpage(gid, title_, blurb_text, n, unit, groups):
    body = ''.join((f'<h2 class="sh">{h}</h2>' if h else '') + '<div class="rows">' + ''.join(rws) + '</div>' for h, rws in groups if rws)
    page(gid, gid, phead(esc(title_), f'<span class="cnt">{n} {unit}</span>') + f'<p class="gblurb">{inline(blurb_text)}</p>' + searchbox(placeholder=f'Search {title_}') + (body or '<p class="none">Nothing here yet.</p>'))
SECTIONS = [
    ('completed', *SECDEF['completed'], len(all_closed) + nrecords, 'finished' + off_words(off.get('completed')), [('Feature work', comp_feat), ('Maintenance', patch_rows[::-1] + comp_maint)]),
    ('current', *SECDEF['current'], sum(nopen(v) for v in current) + len(loose_open), 'open' + off_words(off.get('current')), [(None, cur_rows)]),
    ('planned', *SECDEF['planned'], sum(nopen(v) for v in planned), 'open' + off_words(off.get('planned')), [(None, plan_rows)]),
    ('future', *SECDEF['future'], len(undesigned), 'not yet designed', [(None, fut_rows)]),
    ('maintenance', *SECDEF['maintenance'], len(maint_open), ('planned' if PRODUCTS else f'open, {len(maint_closed)} closed') + off_words(len(maint_gone)), [(None, maint_rows)])]
if CANCELLED: SECTIONS.append(('cancelled', *SECDEF['cancelled'], sum(len(of(g)) for g in CANCELLED), 'cancelled', [(None, gone_rows)]))
for s in SECTIONS:
    if s[0] == 'current' and next_up and not current: s = (s[0], s[1], f'{s[2]} None is: the next one, {next_up}, is not started.', *s[3:])
    secpage(*s)
COUNTS.update({s[0]: s[3] for s in SECTIONS})

# ---- the ticket view: one page, filled from tickets/<group>.json when a ticket is shown
page('ticket', 'ticket', back('home') + '<div class="tgrid"><aside id="tl" class="tlist" aria-label="The group\'s tickets"></aside><article id="tm" class="tcol"></article><aside id="tr" class="trail"></aside></div>')

# ---- where the project stands
spec = SPEC.read_text() if SPEC else ''
def spec_para(heading):
    m = re.search(r'^#+\s*' + re.escape(heading) + r'\s*\n+(.+)', spec, flags=re.M)
    if not m: return ''
    t = re.sub(r'^\*[^*]+\*\s*', '', m.group(1).strip())      # a leading italic note ('*Set 2026-01-02.*') is not the text
    return re.sub(r'\s*\(`/[^)]*\)', '', t)                  # nor is a bracketed local path
one = opt('one_liner') or spec_para(opt('docs.one_liner_heading', 'One-liner'))
goal = opt('goal') or spec_para(opt('docs.goal_heading', 'The destination'))
tot = len(counted(TICKETS)); nclosed = len(all_closed); ngone = len(TICKETS) - tot
def tally(its):
    c = {}
    for t in its:
        if t['open']:
            k, w = render.state_of(t)
            if w == 'Split first': k = 'split'
            c[k] = c.get(k, 0) + 1
    words = {'prog': 'in progress', 'ready': 'ready to build', 'blocked': 'blocked by another ticket', 'split': 'to be split first',
             'decide': 'waiting on a decision'}
    return ', '.join(f'{c[k]} {words[k]}' for k in ('prog', 'ready', 'blocked', 'split', 'decide') if c.get(k))
# shipped: a git tag names the version (shipped_by "tag"), or every ticket of it is closed and it is not waiting for its merge
# (UNMERGED), and a release described only in the roadmap and finished
def _vname(x): return next((v for v in versions if version(v) == x), 'v%d.%d.%d' % x)
shipped_rel = sorted((_vname(x) for x in RELEASED), key=version) if SHIP == 'tag' else sorted(
    ({v for v in versions if (of(v) and not any(t['open'] for t in of(v))) or v in hist_names} | {_vname(x) for x in TAGGED}) - UNMERGED, key=version)
def tile(secid, label, big, sub, bar=None, chips=''):
    if secid not in [v[0] for v in VISIBLE]: return ''
    # the tile is a div: label and figure are one stretched link to its page (its hit area is the whole tile); the chips and any other link sit above it
    return (f'<div class="tile s-{SECC[secid]}"><a class="tlink" href="#{secid}"><span class="tl">{label}</span><span class="tn">{big}</span></a>'
            + (f'<span class="bar"><span style="width:{bar}%"></span></span>' if bar is not None else '') + (f'<span class="ts">{sub}</span>' if sub else '')
            + (f'<span class="tc">{chips}</span>' if chips else '') + '</div>')
def capped(names, show, count=None, href=None, more=None):
    """The first `show` names as chips; with `count`, each chip's number follows its name in a quieter span.
    `href(name)` gives a chip's page id (None leaves a span); `more` is the page id of the "+N" chip."""
    def chip(n):
        c = esc(n) + (f'<span>{count(n)}</span>' if count else ''); h = href(n) if href else None
        return f'<a class="chip" href="#{h}">{c}</a>' if h else f'<span class="chip">{c}</span>'
    return ''.join(chip(n) for n in names[:show]) + ((f'<a class="chip more" href="#{more}">+{len(names) - show}</a>' if more else f'<span class="chip more">+{len(names) - show}</span>') if len(names) > show else '')
def cpage(v):
    """The Completed Work page of a shipped version (its history or finished-release page), or None."""
    for n in (v, v.lstrip('v')):
        if n in hist_names: return 'history-' + slug(n)
        if of(n) and not is_maint(of(n)[0]) and gpid(n).startswith('completed-'): return gpid(n)
    return None
def nprog(its): return (sum(1 for t in its if t['open'] and t.get('in_progress')), len(its))
cur_names = [v for v in versions if v in current]
pct = lambda a, b: round(100 * a / b) if b else 0
und_names = [split_feature(strip_ref(f[1]))[1] if f[1].lstrip().startswith('**') else clause(f[1])[0] for f in undesigned]
mprog = nprog(maint_open)[0]
tiles = [tile('completed', 'Tickets closed', f'{nclosed}<small> of {tot}</small>', (f'{len(shipped_rel)} releases shipped' if shipped_rel else 'No release has shipped yet') + off_words(ngone), pct(nclosed, tot),
              capped(shipped_rel[-2:], 2, href=cpage) + (f'<a class="chip more" href="#completed">+{len(shipped_rel) - 2}</a>' if len(shipped_rel) > 2 else ''))]
for v in cur_names:
    its = of(v); n = len(counted(its)); d = sum(1 for t in its if is_done(t)); tl = tally(its)
    tiles.append(tile('current', 'Being built now', esc(v), (inline(tagline(v)) + ' · ' if tagline(v) else '') + f'{d} of {n} closed{cx(its)}' + (f'; {tl}' if tl else '; in review'), pct(d, n)))
if not cur_names and next_up:      # nothing is being built: say so, and which release comes next
    its = of(next_up); n = len(counted(its)); d = sum(1 for t in its if is_done(t))
    tiles.append(tile('planned', 'Next release, not started', esc(next_up), (inline(tagline(next_up)) + ' · ' if tagline(next_up) else '') + f'{d} of {n} closed{cx(its)}', pct(d, n)))
_mfin = f'{len(maint_closed)} finished'
if maint_closed: _mfin = f'<a href="#{"completed" if PRODUCTS else "maintenance"}">{_mfin}</a>'      # where the finished maintenance work is listed
tiles.append(tile('maintenance', 'Maintenance', f'{len(maint_open)}<small> planned</small>', (f'{mprog} in progress · ' if mprog else '') + _mfin + off_words(len(maint_gone))))
if planned:
    tiles.append(tile('planned', 'Designed and waiting', f'{len(planned)}<small> releases</small>', f'{sum(nopen(v) for v in planned)} tickets, to {planned[-1]}', None, capped(planned, 2, nopen, vpage, 'planned')))
if undesigned:
    tiles.append(tile('future', 'Not yet designed', f'{len(undesigned)}<small> items</small>', 'between there and the goal', None, capped(und_names, 1, href=lambda n: 'future', more='future')))
if CANCELLED:
    names = sorted(CANCELLED, key=lambda g: (gkey(g), g))
    tiles.append(tile('cancelled', 'Cancelled', f'{sum(len(of(g)) for g in names)}<small> tickets</small>', 'not counted as closed', None, capped(names, 2, href=gpid, more='cancelled')))
tiles = ''.join(tiles)
# In progress: every ticket being built now, wherever it belongs; each is Building, or In review when flagged
inprog = [t for t in render.order(TICKETS) if t['open'] and t.get('in_progress')]
def stage(t): return 'In review' if 'in-review' in t['labels'] else 'Building'
_gh = re.match(r'(https://github\.com/[^/\s]+/[^/\s]+)', BLOB)
PULL = _gh.group(1) + '/pull/' if _gh else ''
# each unreleased release's pull request, from its lines in releases.md; "merged" when git shows the merge
merged = {p['number'] for p in MERGES}
prs = ''.join(f'<p class="prline">{esc(name)}: ' + (f'<a href="{esc(PULL + str(i["pr"]))}">pull request {i["pr"]}</a>' if PULL else f'pull request {i["pr"]}')
              + ' ' + pill('prstat', esc('merged' if i['pr'] in merged else i['pr_status'])) + '</p>'
              for name, i in GROUPS_INFO.items() if i.get('pr') and name not in CANCELLED and (i.get('state') == 'open' or name not in shipped_rel))
asof = (f'<p class="ipnote">{"Stages and pull request status" if prs else "Stages"} as of this page\'s last build, {TODAY}.</p>' if prs or inprog else '')
ip = ('<h2 class="sh">In progress</h2>' + prs
      + ('<div class="lrows">' + ''.join(
          f'<a class="lr" href="#{t["anchor"]}"><span class="sd prog"></span><span class="lk">{esc(t["key"])}</span><span class="lt">{esc(t["title"])}</span><span class="stage">{stage(t)}</span>'
          + (f'<span class="lw">unblocks {esc(" ".join(t["blocks"]))}</span>' if t.get('blocks') else '') + '</a>' for t in inprog) + '</div>'
         if inprog else '<p class="none">Nothing is in progress right now.</p>') + asof)
# the path: maintenance (when the settings make it a step), each release, each undesigned item, the last being the goal
steps = []
if opt('maintenance.in_path') and counted(maint):
    d = len(maint_closed); n = len(counted(maint)); steps.append(('done' if d == n else 'now', opt('maintenance.path_title', 'Maintenance'), opt('maintenance.path_tag', 'upkeep outside any release'), f'{d} of {n}{cx(maint)}', d / n, '#maintenance', nprog(maint)))
# every shipped and current release, then the next few planned ones, then one step for the rest
later = [v for v in versions if v in planned and (cur_names or v != next_up)][opt('path.planned_shown', 5):]   # the next one is always named
for v in versions:
    if v in later: continue
    its = of(v); n = len(counted(its)); d = sum(1 for t in its if is_done(t))
    if v in hist_names: steps.append(('done', v, tagline(v), 'shipped', 1, '#' + vpage(v), (0, 0))); continue
    st = 'now' if v in current else 'done' if its and d == n else 'next'     # under review: all closed, not yet done
    steps.append((st, v, tagline(v),f'{d} of {n}{cx(its)}' if its else 'no tickets', d / n if n else 0, '#' + (vpage(v) or 'future'), nprog(its)))
if later:
    its = [t for v in later for t in of(v)]; n = len(counted(its)); d = sum(1 for t in its if is_done(t))
    steps.append(('next', f'{len(later)} more releases', f'{later[0]} to {later[-1]}, designed and waiting', f'{d} of {n}{cx(its)}', d / n if n else 0, '#planned', nprog(its)))
keep = opt('path.shipped_shown', 0); done_steps = [x for x in steps if x[0] == 'done']
if keep and len(done_steps) > keep:      # 0 lists every shipped release; a number folds the older ones into one step
    dropped = done_steps[:len(done_steps) - keep]; steps = [x for x in steps if x not in dropped]
    steps.insert(0, ('done', f'{len(dropped)} earlier releases', f'{dropped[0][1]} to {dropped[-1][1]}', 'shipped', 1, '#completed', (0, 0)))
last_is_goal = opt('path.last_item_is_goal', True)
for k, f in enumerate(undesigned):
    last = last_is_goal and k == len(undesigned) - 1
    steps.append(('goalstep' if last else 'later', und_names[k], 'not yet designed; the destination' if last else 'not yet designed', '', 0, '#future', (0, 0)))
def pbar(frac, pg):   # closed, then in progress, as two segments of one bar
    n, tot_ = pg; pp = round(100 * n / tot_) if tot_ else 0
    return f'<span class="bar"><span style="width:{round(100 * frac)}%"></span></span>'
path = ''.join(f'<li class="{st}"><a href="{href}" class="sx"><span class="sn">{plain(n)}</span><span class="stg">{plain(t)}</span>'
               + (f'{pbar(frac, pg)}<span class="sc">{c}</span>' + (f'<span class="sip">{pg[0]} in progress</span>' if pg[0] else '') if c else '') + '</a></li>' for st, n, t, c, frac, href, pg in steps)
docs_named = [f'<code>{esc(p.name)}</code>' for p in (ROADMAP, SPEC, RECORDS) if p]
src_named = f'the ticket files in <code>{esc(opt("source.dir", "").strip("/"))}/</code>' if KIND == 'files' else esc(SRC_NAME)
from_ = docs_named + [src_named]
goal_html = (f'<div class="goal"><p class="gl">The goal</p>' + (f'<p class="gone">{inline(one)}</p>' if one else '')
             + (clamp(f'<p>{inline(goal)}</p>', True) if goal else '')
             + f'<p class="asof">Built on {TODAY} from {", ".join(from_[:-1]) + " and " if len(from_) > 1 else ""}{from_[-1]}, which {"are" if KIND == "files" else "is"} the authority on every ticket; this page is a copy for reading.</p></div>')
eyebrow = f'<p class="eyebrow">{esc(opt("eyebrow"))}</p>' if opt('eyebrow') else ''      # only when the settings name one
home = (f'<section class="page" id="home" data-page="home">{topbar("home")}<main class="main">{searchbox(True, "Search every ticket by number, title or text", "Search every ticket")}<section class="card home">'
        f'{eyebrow}<h1>{esc(title)}</h1>{goal_html}'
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
pages_html = re.sub(r'@@G:([^@]+)@@', lambda m: tfile(BY[m[1]]), pages_html)       # each card names the file of its own page's tickets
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
byg = {}            # the tickets of each page that lists them: the list beside a ticket is its own page's, as the reader came to it
for t in TICKETS: byg.setdefault(tfile(t), []).append(t)
loaded = []         # (html, ids it holds): what each group's JSON puts on the page when a ticket is shown
for g, ts in byg.items():
    gj = {'list': render.group_list(ts), 'tickets': {t['anchor']: {
        'main': render.main(t, PANELS, render.render_body(RECORD[t['key']]) if t['key'] in RECORD else '', RECNAME),
        'rail': render.rail(t, PAGEOF.get(t['key'], ''), SRC_NAME)} for t in ts}}
    loaded.append(gj['list'] + ''.join(v['main'] + v['rail'] for v in gj['tickets'].values()))
    put(f'tickets/{g}.json', json.dumps(gj, ensure_ascii=False))
flat = lambda b: re.sub(r'\s+', ' ', re.sub(r'[#>*`|\[\]_\\-]+', ' ', b or '')).strip()[:1500]
entries = [json.dumps({'a': t['anchor'], 'k': t['key'], 't': t['title'], 's': render.state_of(t)[0], 'w': render.state_of(t)[1], 'g': grp(t), 'x': flat(t.get('body'))}, ensure_ascii=False) for t in TICKETS]
shards, cur, cur_bytes = [], [], 2          # a shard is a whole file: its brackets and separators count; an entry is never cut
for e in entries:
    n = len(e.encode('utf-8')) + 2
    if cur and cur_bytes + n > SHARD_BYTES: shards.append(cur); cur, cur_bytes = [], 2
    cur.append(e); cur_bytes += n
shards.append(cur)
if len(shards) == 1:
    put('tickets/search.json', '[' + ', '.join(shards[0]) + ']')
else:
    for i, s in enumerate(shards, 1): put(f'tickets/search.{i}.json', '[' + ', '.join(s) + ']')
    put('tickets/search.json', json.dumps({'shards': [f'search.{i}.json' for i in range(1, len(shards) + 1)]}))
old = OUT / 'tickets/built-files.json'
if old.exists():                    # a file an earlier build wrote and this one did not is stale: remove it
    for f in gate.read_record(old)['files']:        # the record is {"plugin", "commit", "files"}, or an older build's bare list
        if f not in written and f != 'tickets/built-files.json' and (OUT / f).is_file(): (OUT / f).unlink()
HEAD = gate.head_commit(ROOT)
put('tickets/built-files.json', json.dumps({'plugin': gate.plugin_version(), 'commit': HEAD,
                                            'sources': gate.sources_digest(ROOT, A.config, CFG, HEAD),
                                            'summary': {'closed': nclosed, 'total': tot, 'building': ', '.join(cur_names),
                                                        # open questions in the releases being built and the next one
                                                        'needs_you': sum(1 for v in current | ({next_up} - {None}) for t in of(v)
                                                                         if t['open'] and render.state_of(t)[0] == 'decide'),
                                                        **({'cancelled': ngone} if ngone else {})},
                                            'files': sorted(written + ['tickets/built-files.json'])}, indent=1))

# ---- the report, and the checks a page must pass before it is published
ids = re.findall(r' id="([^"]+)"', out); hrefs = set(re.findall(r'<a [^>]*href="#([^"]+)"', out))   # real links only: ticket text may quote one
dup = sorted({i for i in ids if ids.count(i) > 1})
for frag in loaded: hrefs |= set(re.findall(r'<a [^>]*href="#([^"]+)"', frag)); ids += re.findall(r' id="([^"]+)"', frag)   # ticket bodies are checked too
dangling = sorted(hrefs - set(ids))
drawn = re.findall(r'<a class="kc [a-z ]*" id="(issue-[^"]+)"', out)
missing = sorted(t['key'] for t in TICKETS if drawn.count(t['anchor']) != 1)
unknown = sorted({k for r in releases for f in r['feats'] for k in fkeys(f) if k not in BY})
print(f'wrote {OUT / "index.html"} ({len(out.encode()):,} bytes) and {len([w for w in written if w.startswith("tickets/")])} files in tickets/; {tot} tickets, {nclosed} closed' + (f', {ngone} cancelled' if ngone else ''))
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
