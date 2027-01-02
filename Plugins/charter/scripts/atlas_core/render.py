"""Rendering for the Project Atlas: ticket markdown to HTML, the ticket view, and the page's script.

Standard library only. Nothing here knows where tickets come from: sources.py turns a tracker's
answer into the plain ticket dictionaries this module draws (see references/model.md in the skill).
"""
import html, re

# Set by build.py before anything is rendered.
LINK = lambda u: u          # resolves a document's relative link to a URL ('' means: no link)
KNOWN = {}                  # ticket key -> anchor id, for every ticket on the page
TICKETS = {}                # ticket key -> ticket, for the linked rows of the ticket view
BROWSE = None               # compiled regex matching a tracker URL of one ticket; group 1 is its key
KEYREF = re.compile(r'(?<![\w&/#"=])#(\d+)\b')   # how a bare reference looks in ticket text

def safe_url(u):
    """The address if it may be a link, else '': a relative one, or http, https or mailto. A browser drops spaces
    and control characters and ignores case in a scheme, so it is read that way here."""
    u = str(u or '')
    seen = re.sub(r'[\x00-\x20\x7f-\x9f]+', '', u).lower()
    if re.match(r'[a-z][a-z0-9+.-]*:', seen) and not seen.startswith(('http:', 'https:', 'mailto:')): return ''
    return u

def anchor(key):
    """The in-page id of a ticket: '#12' -> issue-12, 'ACM-12' -> issue-acm-12."""
    return 'issue-' + re.sub(r'[^a-z0-9]+', '-', str(key).lower()).strip('-')

def ref(key, cls='ref'):
    """A reference to a ticket: a link to it when it is on the page, plain text when it is not."""
    if key in KNOWN: return f'<a class="{cls}" href="#{KNOWN[key]}">{html.escape(key)}</a>'
    return html.escape(key)

URL = re.compile(r'https?://[^\s<>\x00]+')
# What may follow a ticket's key and still be the same URL: a path, query, fragment or longer word. A full stop, an
# apostrophe, '**' or a dash '–' ends it.
GOES_ON = re.compile(r'[\w/&=%]|[-.?#]+[\w/&=%]')

def browse(url):
    """The match, group 1 the key, when `url` starts with a tracker URL of one ticket and that URL ends at the key."""
    m = re.match(BROWSE.pattern.removesuffix('$'), url) if BROWSE else None
    return m if m and not GOES_ON.match(url, m.end()) else None

def ticket_link(url, key):
    """A tracker URL of a ticket, shown as its key: to the ticket when it is on the page, else to the tracker."""
    if key in KNOWN: return ref(key)
    return f'<a href="{html.escape(url)}">{html.escape(key)}</a>'

def inline(t):
    """One line of markdown: code, bold, italic, links, bare URLs and ticket references."""
    kept = []
    def keep(s): kept.append(s); return f'\x00{len(kept)-1}\x00'
    t = re.sub(r'`([^`]+)`', lambda m: keep('<code>' + html.escape(m.group(1), quote=False) + '</code>'), t)
    def mdlink(m):
        k = browse(m.group(2)) if m.group(1) == m.group(2) else None      # a link whose text is its own ticket URL
        if k and k.end() == len(m.group(2)): return keep(ticket_link(k.group(0), k.group(1)))
        url = safe_url(LINK(m.group(2))); text = inline_plain(m.group(1))
        return keep(f'<a href="{html.escape(url)}">{text}</a>' if url else text)
    t = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', mdlink, t)
    def bare(m):
        k = browse(m.group(0))
        if k:   # what follows the key is read again: the second URL of a range is a link too
            return keep(ticket_link(k.group(0), k.group(1))) + URL.sub(bare, m.group(0)[k.end():])
        url = m.group(0).rstrip('.,;:)')
        tail = m.group(0)[len(url):]
        return keep(f'<a href="{html.escape(url)}">{html.escape(url)}</a>') + tail
    t = re.sub(r'<(https?://[^>\s]+)>', lambda m: bare(re.match(r'.*', m.group(1))), t)
    t = URL.sub(bare, t)
    t = html.escape(t, quote=False)
    t = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', t)
    t = re.sub(r'(?<![\w*])\*([^*\s][^*]*)\*(?!\w)', r'<em>\1</em>', t)
    t = KEYREF.sub(lambda m: ref(m.group(0) if m.group(0) in KNOWN else m.group(0)), t)
    while '\x00' in t: t = re.sub('\x00(\\d+)\x00', lambda m: kept[int(m.group(1))], t)   # a link's text may hold kept code
    return t

def inline_plain(t):
    """Link text: bold and code only, so a link never nests a link."""
    t = html.escape(t, quote=False)
    t = re.sub(r'`([^`]+)`', r'<code>\1</code>', t)
    return re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', t)

CALLOUT = {'NOTE': 'note', 'TIP': 'tip', 'WARNING': 'warn', 'IMPORTANT': 'imp', 'CAUTION': 'warn'}
LI = re.compile(r'^(\s*)([-*]|\d+\.)\s+(.*)$')

def blocks(lines):
    out = []; i = 0; n = len(lines); buf = []
    def para():
        if buf: out.append('<p>' + inline(' '.join(s.strip() for s in buf)) + '</p>'); buf.clear()
    while i < n:
        ln = lines[i]
        if ln.startswith('```'):
            para(); j = i + 1
            while j < n and not lines[j].startswith('```'): j += 1
            out.append('<pre><code>' + html.escape('\n'.join(lines[i+1:j]), quote=False) + '</code></pre>'); i = j + 1; continue
        if ln.startswith('>'):
            para(); j = i; q = []
            while j < n and lines[j].startswith('>'): q.append(re.sub(r'^> ?', '', lines[j])); j += 1
            m = re.match(r'^\[!(\w+)\]\s*$', q[0]) if q else None
            if m: out.append(f'<div class="callout {CALLOUT.get(m.group(1), "note")}">' + blocks(q[1:]) + '</div>')
            else: out.append('<blockquote>' + blocks(q) + '</blockquote>')
            i = j; continue
        if ln.startswith('#'):
            para(); lvl = len(ln) - len(ln.lstrip('#')); h = min(lvl + 2, 6)
            out.append(f'<h{h}>{inline(ln[lvl:].strip())}</h{h}>'); i += 1; continue
        if ln.lstrip().startswith('|') and i + 1 < n and re.match(r'^\s*\|[\s:|-]+\|\s*$', lines[i+1]):
            para(); j = i; rows = []
            while j < n and lines[j].lstrip().startswith('|'): rows.append(lines[j]); j += 1
            cells = lambda r: [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', r.strip().strip('|'))]
            head = ''.join(f'<th>{inline(c)}</th>' for c in cells(rows[0]))
            body = ''.join('<tr>' + ''.join(f'<td>{inline(c)}</td>' for c in cells(r)) + '</tr>' for r in rows[2:])
            out.append(f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'); i = j; continue
        if LI.match(ln):
            para(); j = i; items = []
            while j < n and (LI.match(lines[j]) or (lines[j].startswith('  ') and lines[j].strip())
                             or (not lines[j].strip() and j + 1 < n and LI.match(lines[j+1]) and lines[j+1].startswith(' '))):
                m = LI.match(lines[j])
                if m: items.append([len(m.group(1)), m.group(2)[-1] == '.', m.group(3)])
                elif lines[j].strip(): items[-1][2] += ' ' + lines[j].strip()
                j += 1
            out.append(listhtml(items)); i = j; continue
        if not ln.strip(): para(); i += 1; continue
        buf.append(ln); i += 1
    para()
    return ''.join(out)

def listhtml(items):
    def build(k, indent):
        tag = 'ol' if items[k][1] else 'ul'; s = f'<{tag}>'
        while k < len(items) and items[k][0] >= indent:
            if items[k][0] > indent:
                sub, k = build(k, items[k][0]); s = s[:-5] + sub + '</li>'; continue
            text = re.sub(r'^\[( |x)\]\s+', lambda m: '<span class="box ' + ('done' if m.group(1) == 'x' else 'open') + '" aria-hidden="true"></span> ', items[k][2])
            s += '<li>' + inline(text) + '</li>'; k += 1
        return s + f'</{tag}>', k
    return build(0, items[0][0])[0]

def render_body(md):
    """A markdown text as HTML."""
    return blocks((md or '').replace('\r\n', '\n').split('\n'))

def state_of(t):
    """(class, words). Order matters: a closed ticket is closed whatever its labels say; an open one is
    in progress, then waiting on a decision, then to be split or blocked, and ready only when none of those hold.
    'Split first' is no question to the user, so it is not a decision: it sits with what cannot be built yet."""
    if not t['open']: return ('cancelled', 'Cancelled') if t.get('cancelled') else ('done', 'Closed')
    if t.get('in_progress'): return ('prog', 'In progress')
    if t.get('needs_decision'): return ('decide', 'Needs a decision')
    if t.get('split_first'): return ('blocked', 'Split first')
    if t.get('open_blockers'): return ('blocked', 'Blocked')
    return ('ready', 'Ready')

def number_of(t):
    """The digit runs of a ticket's key, in order (#652 -> [652], ACM-12 -> [12]); [0] when it has none."""
    return [int(x) for x in re.findall(r'\d+', t['key'])] or [0]

def order(ts):
    """Build order: open tickets in the tracker's own order (priority then number, or rank), as sources.py
    recorded it; closed tickets, after them, by the number in their key, as the reference lists finished work."""
    op = sorted((t for t in ts if t['open']), key=lambda t: t['order'])
    return op + sorted((t for t in ts if not t['open']), key=number_of)

# The board's five columns, and the state class each holds.
COLS = (('decide', 'Needs you'), ('prog', 'In progress'), ('ready', 'Ready'), ('blocked', 'Blocked'), ('done', 'Closed'))
def col_of(t):
    c = state_of(t)[0]
    return 'done' if c == 'cancelled' else c

# ---- the ticket view: the group's list | the ticket in six sections | the Details rail
esc = html.escape
CHIPS = (('desc', 'Description'), ('ac', 'Acceptance Criteria'), ('oq', 'Open Questions'),
         ('notes', 'Notes'), ('ctx', 'Model Context'), ('test', 'Testing'))
HEADS = {'desc': ('description', 'user story', 'background', 'summary'),
         'ac': ('acceptance criteria', 'done when', 'constraints'),
         'oq': ('open questions',),
         'notes': ('notes', 'decision log', 'comments'),
         'test': ('testing', 'test plan', 'verification')}
def chip_of(heading):
    """Which of the six sections a body heading belongs to; anything unnamed is Model Context."""
    k = re.sub(r'[\s:]+$', '', heading.strip().lower())
    return next((c for c, names in HEADS.items() if k in names), 'ctx')

def split_body(md):
    """(text before the first heading, [[heading, lines]]); headings of level 1 to 3 open a section."""
    pre = []; secs = []; cur = None; fence = False
    for ln in (md or '').replace('\r\n', '\n').split('\n'):
        if ln.startswith('```'): fence = not fence
        m = None if fence or ln.startswith('```') else re.match(r'^#{1,3}\s+(.+?)\s*#*\s*$', ln)
        if m: cur = [m.group(1), []]; secs.append(cur); continue
        (cur[1] if cur else pre).append(ln)
    return pre, secs

def pairs(lines):
    """Given/Then lines (on one line or on two) as [(given, then)], and the lines they did not use."""
    out = []; g = None; used = set()
    for i, ln in enumerate(lines):
        s = re.sub(r'\*\*', '', re.sub(r'^\s*(?:[-*]|\d+\.)\s+', '', ln)).strip()
        m = re.match(r'^given\b[\s:,]*(.*)$', s, re.I)
        if m:
            mm = re.match(r'^(.*?)[,;]?\s+then\b[\s:,]*(.*)$', m.group(1), re.I)
            if mm: out.append((mm.group(1), mm.group(2))); used.add(i); g = None
            else: g = (m.group(1), i)
            continue
        m = re.match(r'^then\b[\s:,]*(.*)$', s, re.I)
        if m and g: out.append((g[0], m.group(1))); used.update((g[1], i)); g = None
    return out, [ln for i, ln in enumerate(lines) if i not in used and ln.strip()]

def panel(name, body, count=None, extra=''):
    """A collapsible panel, open by default: a header with a chevron, the name and a count, the body below a rule."""
    return (f'<details class="pn" open><summary><span class="pnn">{name}</span>{extra}'
            + (f'<span class="pnc">{count}</span>' if count else '') + f'</summary><div class="pnb">{body}</div></details>')

CALLOUT_LINE = re.compile(r'^>\s*\[!\w+\]\s*$', re.M)

def template_sections(md):
    """A callout-format ticket's '## ' sections as {name: text}, callout markers and '> ' dropped; None when the
    body has no callout, or lacks '## Description' or '## Acceptance criteria' (it is then split by its headings)."""
    md = (md or '').replace('\r\n', '\n')
    if not CALLOUT_LINE.search(md): return None
    lines = [re.sub(r'^> ?', '', l) for l in md.split('\n')]
    out = {}; cur = None
    for l in lines:
        if re.match(r'^\[!\w+\]\s*$', l): continue
        m = re.match(r'^## (.+?)\s*$', l)
        if m: cur = m.group(1); out[cur] = []; continue
        if cur: out[cur].append(l)
    if 'Description' not in out or 'Acceptance criteria' not in out: return None
    return {k: '\n'.join(v).strip() for k, v in out.items()}

def bullets(text):
    """The top-level list items of a section, each joined into one line."""
    items = []
    for l in text.split('\n'):
        m = re.match(r'^(?:[-*]|\d+\.)\s+(.*)$', l)
        if m: items.append(m.group(1))
        elif items and l.startswith('  ') and l.strip(): items[-1] += ' ' + l.strip()
    return items

def lead_split(par):
    """The first two sentences of a paragraph, and the rest ('' when it is short or would cut a span in two)."""
    ss = re.split(r'(?<=[.!?])\s+(?=[A-Z#`*(])', par)
    if len(ss) <= 3: return par, ''
    lead = ' '.join(ss[:2])
    if lead.count('`') % 2 == 0 and lead.count('**') % 2 == 0: return lead, ' '.join(ss[2:])
    return par, ''

def comments_html(text):
    """A '## Comments' section: each '### <date> · <who>' heading and its words; (html, number of entries)."""
    parts = re.split(r'^### (.+?)\s*$', text, flags=re.M)
    if len(parts) < 3: return render_body(text), 0
    return ('<div class="comments">' + ''.join(
        f'<div class="cmt"><p class="cmh">{inline(parts[k])}</p>{render_body(parts[k+1].strip())}</div>'
        for k in range(1, len(parts), 2)) + '</div>', len(parts) // 2)

def template_panels(S, record, record_name):
    """The chips and panels of a callout-format ticket, as the reference atlas splits them."""
    out = {c: [] for c, _ in CHIPS}
    parts = re.split(r'^### (.+?)\s*$', S['Description'], flags=re.M)
    desc = parts[0].strip(); dsub = {parts[k]: parts[k+1].strip() for k in range(1, len(parts), 2)}
    first, _, more = desc.partition('\n\n'); lead, rest = lead_split(first.replace('\n', ' '))
    rest = (rest + '\n\n' + more).strip()
    if lead.strip() or rest:
        out['desc'].append(panel('Description', (f'<p class="lead">{inline(lead)}</p>' if lead.strip() else '')
                                 + (render_body(rest) if rest else '')))
    if S.get('Design'): out['desc'].append(panel('Design', render_body(S['Design'])))   # the Design section, after the description
    for k in ('User story', 'Background'):
        if dsub.get(k): out['desc'].append(panel(k, render_body(dsub[k])))
    for k, v in dsub.items():
        if k not in ('User story', 'Background') and v: out['desc'].append(panel(inline(k), render_body(v)))
    crit = bullets(S['Acceptance criteria'])
    pr = [(g, z) for c in crit for g, z in re.findall(
        r'\*\*Given\*\*\s*(.*?)\s*\*\*then\*\*\s*(.*?)(?=\s*\*\*Given\*\*|$)', c, flags=re.I | re.S)]
    if pr:
        out['ac'].append(panel('What done looks like', '<div class="tw"><table class="gt"><thead><tr><th>Given</th><th>Then</th></tr></thead><tbody>'
                               + ''.join(f'<tr><td>{inline(g)}</td><td>{inline(z)}</td></tr>' for g, z in pr) + '</tbody></table></div>', len(pr)))
    if crit and len(crit) > len(pr):
        out['ac'].append(panel('Criteria' if not pr else 'All criteria', '<ol class="crit">' + ''.join(
            f'<li><span class="cn">{k+1:02d}</span><span>{inline(c)}</span></li>' for k, c in enumerate(crit)) + '</ol>', len(crit)))
    if S.get('Constraints'): out['ac'].append(panel('Constraints', render_body(S['Constraints']), len(bullets(S['Constraints'])) or None))
    names = {'Technical approach': 'Approach', 'Decision log': 'Decisions'}
    place = {'Testing': 'test', 'Notes': 'notes', 'Open questions': 'oq', 'Decision log': 'notes'}
    comments = ''
    for k, v in S.items():
        if k in ('Description', 'Acceptance criteria', 'Constraints', 'Design') or not v: continue
        if k == 'Comments': comments = v; continue
        nb = len(bullets(v)); g = place.get(k, 'ctx')
        if g == 'test': n = None
        elif g == 'oq': n = nb or None
        else: n = nb if nb and k not in ('Technical approach', 'Notes') else None
        out[g].append(panel(esc(names.get(k, k)), render_body(v), n))
    if comments:
        body, n = comments_html(comments); out['notes'].append(panel('Comments', body, n or None))
    if record:
        out['desc'].append(panel('What shipped', record, None, f'<span class="src">from {esc(record_name)}</span>'))
    return out

def sections(t, panels=None, record='', record_name=''):
    """The ticket's body as {chip: [panel html]}."""
    S = template_sections(t.get('body'))
    if S is not None: return template_panels(S, record, record_name)
    panels = panels or {}; out = {c: [] for c, _ in CHIPS}
    pre, secs = split_body(t.get('body'))
    def wrap(name, lines):
        body = blocks(lines); cls = panels.get(name.strip().lower())
        return f'<div class="callout {cls}">{body}</div>' if cls else body
    def count(body): n = body.count('<li>'); return n if n > 1 else None
    if any(l.strip() for l in pre):
        named = any(chip_of(h) == 'desc' and h.strip().lower() == 'description' for h, _ in secs)
        b = wrap('Description', pre); out['desc'].append(panel('Overview' if named else 'Description', b, count(b)))
    design = None; after_desc = len(out['desc'])   # where the Design panel goes: after the description
    for h, lines in secs:
        if not any(l.strip() for l in lines): continue
        if h.strip().lower() == 'design' and design is None:   # shown in the Description chip, after the description
            b = wrap(h, lines); design = panel('Design', b, count(b)); continue
        c = chip_of(h); b = wrap(h, lines)
        if c == 'ac' and h.strip().lower() != 'constraints':
            pr, rest = pairs(lines)
            if pr:
                tbl = ('<div class="tw"><table class="gt"><thead><tr><th>Given</th><th>Then</th></tr></thead><tbody>'
                       + ''.join(f'<tr><td>{inline(a)}</td><td>{inline(z)}</td></tr>' for a, z in pr) + '</tbody></table></div>')
                out[c].append(panel('What done looks like', tbl, len(pr)))
                if rest: out[c].append(panel('All criteria', b, count(b)))
                continue
        out[c].append(panel(esc(h.strip()), b, count(b)))
        if h.strip().lower() == 'description': after_desc = len(out['desc'])
    if design: out['desc'].insert(after_desc, design)
    if record:
        out['desc'].append(panel('What shipped', record, None, f'<span class="src">from {esc(record_name)}</span>'))
    return out

def lrow(t):
    """A linked ticket: a state dot, the key and the title."""
    return f'<a class="lr" href="#{t["anchor"]}"><span class="sd {state_of(t)[0]}"></span><span class="lk">{esc(t["key"])}</span><span class="lt">{esc(t["title"])}</span></a>'

def srow(t):
    """A ticket in the list beside the ticket view: its key and one line of title (backticks dropped, the line is cut by CSS)."""
    return f'<a class="lr srow" href="#{t["anchor"]}"><span class="lk">{esc(t["key"])}</span><span class="lt">{esc(t["title"].replace("`", ""))}</span></a>'

def dep(key):
    """A ticket the open one waits on or unblocks: a dot in its state's colour, its key, its title on one line."""
    j = TICKETS.get(key)
    if not j: return f'<span class="dep idea"><span class="d" aria-hidden="true"></span><span class="n">{esc(key)}</span><span class="t">not on this page</span></span>'
    return (f'<a class="dep {state_of(j)[0]}" href="#{j["anchor"]}"><span class="d" aria-hidden="true"></span>'
            f'<span class="n">{esc(j["key"])}</span><span class="t">{esc(j["title"].replace("`", ""))}</span></a>')

def gate(t):
    """'Waits on' (open ones first, then closed) and 'Unblocks', each only when the ticket has any."""
    wait = t.get('blocked_by') or []; ob = t.get('open_blockers') or []
    opn = [b for b in wait if b in ob]; shut = [b for b in wait if b not in ob]
    off = [b for b in shut if b in TICKETS and state_of(TICKETS[b])[0] == 'cancelled']
    closed = len(shut) - len(off)
    out = ''
    if wait:
        out += (f'<div class="rgate"><span class="rh">Waits on {len(opn)} open' + (f' · {closed} closed' if closed else '')
                + (f' · {len(off)} cancelled' if off else '') + '</span>' + ''.join(dep(b) for b in opn + shut) + '</div>')
    if t.get('blocks'):
        out += f'<div class="rgate"><span class="rh">Unblocks {len(t["blocks"])}</span>' + ''.join(dep(b) for b in t['blocks']) + '</div>'
    return out

def counts(t):
    """The line under the Details: '10 criteria · 9 constraints · 1 open question', each only when there are any."""
    S = template_sections(t.get('body'))
    if S is None:
        S = {}
        for h, lines in split_body(t.get('body'))[1]: S.setdefault(h.strip().lower(), '\n'.join(lines))
    else: S = {k.lower(): v for k, v in S.items()}
    crit = len(bullets(S.get('acceptance criteria') or S.get('done when') or '')); cons = len(bullets(S.get('constraints', '')))
    nq = len(bullets(S.get('open questions', '')))
    return ' · '.join(x for x in (f'{crit} criteria' if crit else '', f'{cons} constraints' if cons else '',
                                  f'{nq} open question{"" if nq == 1 else "s"}' if nq else '') if x)

def main(t, panels=None, record='', record_name=''):
    """The middle of the ticket view: its line, title, the six section chips, and the shown section."""
    st = state_of(t); sec = sections(t, panels, record, record_name)
    present = [(c, n) for c, n in CHIPS if c == 'oq' or sec[c]]
    m = re.match(r'^(.{3,}?)(?::\s+|\s+[—–-]\s+)(.+)$', t['title'])
    head, sub = (m.group(1), m.group(2)) if m else (t['title'], '')
    radios = ''.join(f'<input type="radio" name="sec" id="sec-{c}" class="cr"{" checked" if k == 0 else ""}>' for k, (c, _) in enumerate(present))
    labels = ''.join(f'<label for="sec-{c}" class="chipl c-{c}"><span class="cd"></span>{n}</label>' for c, n in present)
    tps = ''.join(f'<div class="tp tp-{c}">' + (''.join(sec[c]) or '<p class="none">No open questions: every call on this ticket is settled.</p>') + '</div>' for c, _ in present)
    return (f'<div class="tmain"><p class="tline"><span class="sd {st[0]}"></span>{esc(t["key"])} · {st[1]}</p><h1 class="tt">{inline_plain(head)}</h1>'
            + (f'<p class="tsub">{inline_plain(sub)}</p>' if sub else '') + f'{radios}<nav class="chiprow sx" aria-label="Sections">{labels}</nav>{tps}</div>')

def rail(t, group_href='', source_name='the tracker'):
    """The Details panel as the reference lays it out (Type capitalised, Priority as P2, the release as plain text,
    the file as '<n>.md ↗' for a ticket file), then Waits on and Unblocks when there are any, then the counts line.
    `group_href` is no longer used: the release is plain text."""
    st = state_of(t)
    opened = t.get('created_at') or t.get('updated_at')       # a model with no created date gives the date it has
    when = ('Closed', t['closed_at'][:10]) if t.get('closed_at') else ('Opened', opened[:10]) if opened else None
    rows = [('Status', f'<span class="pill {st[0]}">{st[1]}</span>')]
    if t.get('kind'): rows.append(('Type', esc(t['kind'][:1].upper() + t['kind'][1:])))
    if t.get('priority'): rows.append(('Priority', esc(t['priority'].upper() if re.match(r'^p\d+$', t['priority'], re.I) else t['priority'])))
    rows.append(('Release', esc(t.get('group') or 'No release')))
    if when: rows.append(when)
    if t.get('url') and safe_url(t['url']):
        m = re.search(r'/([^/?#]+\.md)$', t['url'])
        rows.append(('File', f'<a class="gh" href="{esc(t["url"])}" target="_blank" rel="noopener">' + (f'{esc(m.group(1))} ↗' if m else f'On {esc(source_name)} ↗') + '</a>'))
    dl = ''.join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in rows)
    c = counts(t)
    return f'<section class="rp"><h2>Details</h2><dl class="fields">{dl}</dl></section>' + gate(t) + (f'<p class="rcount">{c}</p>' if c else '')

def group_list(ts, name=''):
    """The left of the ticket view: the tickets of the page the reader came from, under their state headings
    (Needs you, In progress, Ready, Blocked, Closed), one line each. `name` is no longer shown."""
    cols = {}
    for t in order(ts): cols.setdefault(col_of(t), []).append(t)
    parts = []
    for c, label in COLS:
        here = cols.get(c, [])
        off = [t for t in here if state_of(t)[0] == 'cancelled']          # closed and cancelled are headed apart
        parts += [(c, label, [t for t in here if t not in off]), ('cancelled', 'Cancelled', off)]
    return ''.join(f'<h3 class="lg"><span class="sd {c}"></span>{label} · {len(v)}</h3>' + ''.join(srow(t) for t in v) for c, label, v in parts if v)

# The page's script. One .page shows at a time. The page follows its own #links rather than waiting for
# hashchange: viewers such as VS Code's preview panels catch a #link click themselves. The router keeps a
# stack of the views the reader came through, so the ← Back pill returns to the previous view (a ticket
# view replaces the history entry, so history.back() alone would skip it). A ticket's body is fetched from
# tickets/<group>.json when it is shown; the home search reads tickets/search.json
# (a list, or {"shards": [...]}: every shard is fetched and joined in order).
JS = '''<script>
document.documentElement.classList.add('js');
(function(){
var $=function(s,r){return (r||document).querySelector(s);},$$=function(s,r){return [].slice.call((r||document).querySelectorAll(s));};
var pages=$$('.page'),views=[],curId='home',cache={},tk=$('#ticket'),idx=null;
function fade(el){if(!el.clientWidth)return;el.classList.toggle('fl',el.scrollLeft>2);el.classList.toggle('fr',el.scrollLeft+el.clientWidth<el.scrollWidth-2);}
function fades(){$$('.sx').forEach(fade);}
function clamps(){$$('.clamp').forEach(function(c){var b=c.nextElementSibling;if(!b||!b.classList.contains('more')||!c.offsetParent)return;b.hidden=!(c.classList.contains('open')||c.scrollHeight>c.clientHeight+1);});}
function card(id){var e=/^issue-/.test(id)?document.getElementById(id):null;return e&&e.classList.contains('kc')?e:null;}
function viewOf(id){if(card(id))return id;var e=document.getElementById(id),p=e&&e.closest('.page');return p?p.id:'home';}
function fill(d,id){var t=d.tickets[id];if(!t)return;
 $('#tl').innerHTML=d.list;$$('#tl a').forEach(function(a){a.classList.toggle('on',a.getAttribute('href')==='#'+id);});
 $('#tm').innerHTML=t.main;$('#tr').innerHTML=t.rail;fades();clamps();}
function load(c){var g=c.dataset.g,id=c.id,pg=c.closest('.page');$('#ticket .back').setAttribute('href','#'+(pg?pg.id:'home'));
 var os=pg&&$('.subnav [aria-current]',pg),ot=$('#ticket .subnav');if(ot)$$('a',ot).forEach(function(a){if(os&&a.getAttribute('href')===os.getAttribute('href'))a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
 if(cache[g])return fill(cache[g],id);
 fetch('tickets/'+g+'.json').then(function(r){return r.json();}).then(function(d){cache[g]=d;if(curId===id)fill(d,id);})
  .catch(function(){$('#tm').textContent='This ticket could not be loaded. Serve the folder over http (python3 -m http.server) and reload.';});}
function show(id){var c=card(id),e=document.getElementById(id)||document.getElementById('home'),pg=c?tk:(e.closest('.page')||document.getElementById('home'));
 pages.forEach(function(p){p.hidden=p!==pg;});
 for(var p=e;p&&p!==pg;p=p.parentElement){if(p.tagName==='DETAILS')p.open=true;}
 curId=c?id:pg.id;if(c)load(c);
 if(e===pg||c)scrollTo(0,0);else e.scrollIntoView();
 fades();clamps();}
function route(){show(decodeURIComponent(location.hash.slice(1))||'home');}
addEventListener('hashchange',route);addEventListener('popstate',route);route();
addEventListener('click',function(ev){
 var a=ev.target.closest&&ev.target.closest('a[href^="#"]');
 if(!a||ev.defaultPrevented||ev.button!==0||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey)return;
 var id=decodeURIComponent(a.getAttribute('href').slice(1))||'home';
 ev.preventDefault();ev.stopPropagation();
 if(a.classList.contains('back'))id=views.pop()||id;
 else if(a.closest('.crumbs'))views.length=0;
 else if(viewOf(id)!==curId)views.push(curId);
 try{history[card(id)?'replaceState':'pushState'](null,'','#'+encodeURIComponent(id));}catch(x){}
 show(id);},true);
addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('.more');if(!b)return;
 var c=b.previousElementSibling;c.classList.toggle('open');b.textContent=c.classList.contains('open')?'Less':'More';clamps();});
addEventListener('scroll',function(ev){if(ev.target.classList&&ev.target.classList.contains('sx'))fade(ev.target);},true);
addEventListener('resize',function(){fades();clamps();});
function find(s,res){
 function go(){var n=0;idx.forEach(function(e){if(n>=60||(e.k+' '+e.t+' '+e.g+' '+e.x).toLowerCase().indexOf(s)<0)return;n++;
  var li=document.createElement('li'),a=document.createElement('a');a.className='lr';a.href='#'+e.a;
  [['sd '+e.s,''],['lk',e.k],['lt',e.t],['pill '+e.s,e.w],['cnt',e.g]].forEach(function(x){var sp=document.createElement('span');sp.className=x[0];sp.textContent=x[1];a.appendChild(sp);});
  li.appendChild(a);res.appendChild(li);});
  if(!n){var li=document.createElement('li');li.className='none';li.textContent='Nothing matches.';res.appendChild(li);}}
 if(idx)return go();
 fetch('tickets/search.json').then(function(r){return r.json();}).then(function(d){
  if(Array.isArray(d))return d;
  return Promise.all(d.shards.map(function(f){return fetch('tickets/'+f).then(function(r){return r.json();});})).then(function(a){return [].concat.apply([],a);});})
  .then(function(d){idx=d;res.textContent='';go();})
  .catch(function(){res.textContent='';var li=document.createElement('li');li.className='none';li.textContent='The search needs the folder served over http.';res.appendChild(li);});}
$$('.psearch').forEach(function(box){var q=$('input',box),pg=box.closest('.page'),res=$('.sres',pg);
 function run(){var s=q.value.trim().toLowerCase();box.classList.toggle('has',!!s);
  $$('.row,.kc,.fc',pg).forEach(function(el){el.hidden=!!s&&el.textContent.toLowerCase().indexOf(s)<0;});
  if(res){res.textContent='';if(s.length>=2)find(s,res);}}
 q.addEventListener('input',run);
 $('.qx',box).addEventListener('click',function(){q.value='';run();q.focus();});});
})();
</script>'''
