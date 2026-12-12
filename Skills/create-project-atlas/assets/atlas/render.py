"""Rendering for the Project Atlas: ticket markdown to HTML, the ticket card, and the page's script.

Standard library only. Nothing here knows where tickets come from: sources.py turns a tracker's
answer into the plain ticket dictionaries this module draws (see references/model.md in the skill).
"""
import html, re

# Set by build.py before anything is rendered.
LINK = lambda u: u          # resolves a document's relative link to a URL ('' means: no link)
KNOWN = {}                  # ticket key -> anchor id, for every ticket on the page
BROWSE = None               # compiled regex matching a tracker URL of one ticket; group 1 is its key
KEYREF = re.compile(r'(?<![\w&/#"=])#(\d+)\b')   # how a bare reference looks in ticket text

def anchor(key):
    """The in-page id of a ticket: '#12' -> issue-12, 'ACM-12' -> issue-acm-12."""
    return 'issue-' + re.sub(r'[^a-z0-9]+', '-', str(key).lower()).strip('-')

def ref(key, cls='ref'):
    """A reference to a ticket: a link to its card when it is on the page, plain text when it is not."""
    if key in KNOWN: return f'<a class="{cls}" href="#{KNOWN[key]}">{html.escape(key)}</a>'
    return html.escape(key)

def inline(t):
    """One line of markdown: code, bold, italic, links, bare URLs and ticket references."""
    kept = []
    def keep(s): kept.append(s); return f'\x00{len(kept)-1}\x00'
    t = re.sub(r'`([^`]+)`', lambda m: keep('<code>' + html.escape(m.group(1), quote=False) + '</code>'), t)
    def mdlink(m):
        url = LINK(m.group(2)); text = inline_plain(m.group(1))
        return keep(f'<a href="{html.escape(url)}">{text}</a>' if url else text)
    t = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', mdlink, t)
    def bare(m):
        url = m.group(0).rstrip('.,;:)')
        tail = m.group(0)[len(url):]
        k = BROWSE.match(url) if BROWSE else None
        if k and k.group(1) in KNOWN: return keep(ref(k.group(1))) + tail
        return keep(f'<a href="{html.escape(url)}">{html.escape(url)}</a>') + tail
    t = re.sub(r'<(https?://[^>\s]+)>', lambda m: bare(re.match(r'.*', m.group(1))), t)
    t = re.sub(r'https?://[^\s<>\x00]+', bare, t)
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

def render_body(md, panels=None):
    """A ticket body. `panels` maps a top-level heading ('Description') to a callout class, for
    trackers whose coloured panels come back as plain headings; each such section is drawn as a callout."""
    lines = (md or '').replace('\r\n', '\n').split('\n')
    if not panels: return blocks(lines)
    out = []; cur = None; buf = []
    def flush():
        if cur is None: out.append(blocks(buf))
        else: out.append(f'<div class="callout {cur[1]}"><h3>{inline(cur[0])}</h3>{blocks(buf)}</div>')
    for ln in lines:
        m = re.match(r'^##\s+(.+?)\s*$', ln)
        if m:
            flush(); buf = []
            cls = panels.get(m.group(1).strip().lower())
            if cls: cur = (m.group(1).strip(), cls)
            else: cur = None; buf.append(ln)
            continue
        buf.append(ln)
    flush()
    return ''.join(out)

STATE_WORDS = {'ready': 'Ready', 'blocked': 'Blocked', 'decide': 'Needs a decision', 'prog': 'In progress',
               'done': 'Closed', 'cancelled': 'Cancelled'}

def state_of(t):
    """(class, words). Order matters: a closed ticket is closed whatever its labels say; an open one is
    in progress, then waiting on a decision, then blocked, and ready only when none of those hold."""
    if not t['open']: return ('cancelled', 'Cancelled') if t.get('cancelled') else ('done', 'Closed')
    if t.get('in_progress'): return ('prog', 'In progress')
    if t.get('needs_decision'): return ('decide', 'Needs a decision')
    if t.get('split_first'): return ('decide', 'Split first')
    if t.get('open_blockers'): return ('blocked', 'Blocked')
    return ('ready', 'Ready')

def card(t, blurb='', record='', source_name='the tracker', panels=None):
    """One ticket, whole: a closed <details> whose summary is the row and whose body is the ticket."""
    st = state_of(t)
    chips = lambda keys: ''.join(ref(k, 'chip') if k in KNOWN else f'<span class="chip">{html.escape(k)}</span>' for k in keys)
    meta = ''.join(f'<span class="lab">{html.escape(x)}</span>' for x in (t.get('kind'), t.get('priority')) if x)
    gates = ((f'<span class="gate">Blocked by {chips(t["blocked_by"])}</span>' if t.get('blocked_by') else '')
             + (f'<span class="gate">Blocks {chips(t["blocks"])}</span>' if t.get('blocks') else ''))
    when = (f'closed {t["closed_at"][:10]}' if t.get('closed_at') else f'updated {t["updated_at"][:10]}' if t.get('updated_at') else '')
    return (f'<details class="ticket {st[0]}" id="{t["anchor"]}"><summary><span class="num">{html.escape(t["key"])}</span>'
            f'<span class="tt2">{html.escape(t["title"])}</span><span class="pill {st[0]}">{st[1]}</span>{meta}'
            f'{f"<span class=blurb>{blurb}</span>" if blurb else ""}</summary>'
            f'<div class="tmeta">{gates}<a class="chip" href="{html.escape(t["url"])}">On {html.escape(source_name)}</a><span class="upd">{when}</span></div>'
            f'<div class="tbody">{record}{render_body(t.get("body"), panels)}</div></details>')

def order(ts):
    """Build order: the tracker's own order (priority then number, or rank), as sources.py recorded it."""
    return sorted(ts, key=lambda t: t['order'])

# One .page is shown at a time, chosen by the address's hash. A hash that names something inside a
# page (a release, a ticket) shows that page, opens every <details> around the target and scrolls to it.
# The page follows its own #links rather than waiting for hashchange: viewers such as VS Code's preview
# panels catch a #link click themselves and only scroll, so the hash never changes there. Links still
# go into the history where the viewer allows it, so Back works in a browser.
JS = '''<script>
var pages=[].slice.call(document.querySelectorAll('.page'));
function route(to){var id=typeof to==='string'?to:decodeURIComponent(location.hash.slice(1))||'home',e=document.getElementById(id)||document.getElementById('home');
 var pg=e.closest('.page');pages.forEach(function(p){p.hidden=p!==pg;});
 for(var p=e;p&&p!==pg;p=p.parentElement){if(p.tagName==='DETAILS')p.open=true;}
 if(e===pg)scrollTo(0,0);else e.scrollIntoView();}
addEventListener('hashchange',route);addEventListener('popstate',route);route();
addEventListener('click',function(ev){
 var a=ev.target.closest&&ev.target.closest('a[href^="#"]');
 if(!a||ev.defaultPrevented||ev.button!==0||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey)return;
 var id=decodeURIComponent(a.getAttribute('href').slice(1))||'home';
 ev.preventDefault();ev.stopPropagation();
 try{history.pushState(null,'','#'+encodeURIComponent(id));}catch(x){}
 route(id);},true);
document.querySelectorAll('.tctl').forEach(function(ctl){
 var pg=ctl.closest('.page'),q=ctl.querySelector('input'),f=ctl.querySelector('select'),out=ctl.querySelector('.tcount');
 function filt(){var s=q.value.trim().toLowerCase(),st=f.value,on=!!(s||st);
  pg.querySelectorAll('details.ticket').forEach(function(d){
   var ok=(!s||d.textContent.toLowerCase().indexOf(s)>=0)&&(!st||d.classList.contains(st)||(st==='openall'&&!d.classList.contains('done')&&!d.classList.contains('cancelled')));d.hidden=!ok;});
  pg.querySelectorAll('details.sub,details.feat-done,article.feat').forEach(function(c){
   var any=c.querySelector('details.ticket:not([hidden])');c.hidden=on&&!any;if(on&&any&&c.tagName==='DETAILS')c.open=true;});
  out.textContent=on?pg.querySelectorAll('details.ticket:not([hidden])').length+' match':'';}
 q.addEventListener('input',filt);f.addEventListener('change',filt);});
var gq=document.getElementById('gq'),gres=document.getElementById('gres');
gq.addEventListener('input',function(){var s=gq.value.trim().toLowerCase();gres.textContent='';if(s.length<2)return;var n=0;
 document.querySelectorAll('details.ticket[id^=issue-]').forEach(function(d){
  var num=d.querySelector('.num').textContent,title=d.querySelector('.tt2').textContent;
  if((num+' '+d.textContent).toLowerCase().indexOf(s)<0)return;n++;
  var li=document.createElement('li'),a=document.createElement('a');a.href='#'+d.id;
  var b=document.createElement('span');b.className='num';b.textContent=num;var c=document.createElement('span');c.textContent=title;
  var p=d.querySelector('.pill').cloneNode(true),w=document.createElement('span');w.className='cnt';w.textContent=d.closest('.page').querySelector('.phead h1').textContent;
  a.appendChild(b);a.appendChild(c);a.appendChild(p);a.appendChild(w);li.appendChild(a);gres.appendChild(li);});
 if(!n){var li=document.createElement('li');li.className='none';li.textContent='Nothing matches.';gres.appendChild(li);}});
</script>'''

CONTROLS = '''<div class="tctl"><input type="search" placeholder="Filter the tickets on this page" aria-label="Filter the tickets on this page"><select aria-label="Show"><option value="">All tickets</option><option value="openall">Open</option><option value="ready">Ready</option><option value="blocked">Blocked</option><option value="decide">Needs a decision</option><option value="prog">In progress</option><option value="done">Closed</option></select><span class="tcount" role="status"></span></div>'''
