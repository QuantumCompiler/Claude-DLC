"""Where the Project Atlas gets its tickets: ticket files in the repository, GitHub Issues or Jira, turned into one plain model.

The tracker is the authority; this module only reads it. If the tracker cannot be reached the build
stops: it never falls back on a document or an old copy. The model (references/model.md):

  {"source":  {"kind", "name"},
   "tickets": [{"key", "anchor", "title", "url", "open", "cancelled", "in_progress", "needs_decision",
                "split_first", "kind", "priority", "order", "group", "labels", "body",
                "blocked_by", "blocks", "open_blockers", "closed_at", "created_at" (optional), "updated_at"}],
   "groups":  {name: {"description", "url"}},          # a release or a standing group, by its name
   "merges":  [{"name", "title", "number", "url", "merged_at", "commits", "tickets"}],
   "tags":    [git tag names],      # read only when releases.shipped_by is "tag"
   "on_main": {"closed", "tags"} or None}   # a files source: what says a release has been merged (see on_main)

Standard library only.
"""
import json, os, posixpath, re, subprocess, sys
import backlog
from render import anchor

def run(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f'{" ".join(cmd[:4])} failed: {r.stderr.strip()}\nThe tracker is the authority on the tickets: fix access to it, then build again.')
    return r.stdout

def finish(model):
    """Fill in what follows from the tickets themselves: anchors, what each one blocks, its open blockers. The tickets
    of a release that is cancelled (releases.md says `state: cancelled`) are cancelled, whatever their own files say."""
    by = {t['key']: t for t in model['tickets']}
    dropped = {n for n, g in (model.get('groups') or {}).items() if g.get('state') == 'cancelled'}
    for t in model['tickets']:
        if t.get('group') in dropped: t['open'] = False; t['cancelled'] = True
    for t in model['tickets']:
        t['anchor'] = anchor(t['key']); t['blocks'] = []
        t['blocked_by'] = sorted(set(t.get('blocked_by') or []), key=lambda k: by[k]['order'] if k in by else (9, k))
    for t in model['tickets']:
        for b in t['blocked_by']:
            if b in by: by[b]['blocks'].append(t['key'])
    for t in model['tickets']:
        t['open_blockers'] = [b for b in t['blocked_by'] if b in by and by[b]['open']]
    model.setdefault('groups', {}); model.setdefault('merges', []); model.setdefault('tags', [])
    return model

# ---------------------------------------------------------------- GitHub Issues

def github(cfg):
    """Every issue of one repository, with the `gh` command. A milestone is a group (a release, or a
    standing group such as maintenance); a "blocked by" link is a gate; labels carry the rest."""
    repo = cfg['repo']; lab = cfg.get('labels', {})
    prios = lab.get('priorities', ['p1', 'p2', 'p3']); tp = lab.get('type_prefix', 'type:')
    issues = json.loads(run('gh', 'issue', 'list', '-R', repo, '--state', 'all', '--limit', '2000', '--json',
                            'number,title,state,stateReason,labels,milestone,body,closedAt,createdAt,updatedAt,url'))
    tickets = []
    for i in sorted(issues, key=lambda i: i['number']):
        labels = [l['name'] for l in i['labels']]
        prio = next((l for l in labels if l in prios), '')
        blocked = json.loads(run('gh', 'api', f'repos/{repo}/issues/{i["number"]}/dependencies/blocked_by', '--jq', '[.[].number]'))
        tickets.append({
            'key': f'#{i["number"]}', 'title': i['title'], 'url': i['url'], 'open': i['state'] == 'OPEN',
            'cancelled': lab.get('cancelled', 'cancelled') in labels or i.get('stateReason') == 'NOT_PLANNED',
            'in_progress': lab.get('in_progress', 'in-progress') in labels,
            'needs_decision': lab.get('needs_decision', 'needs-decision') in labels,
            'split_first': lab.get('split_first', 'split-first') in labels,
            'kind': next((l[len(tp):] for l in labels if l.startswith(tp)), ''), 'priority': prio,
            'order': (prios.index(prio) if prio in prios else len(prios), i['number']),
            'group': (i.get('milestone') or {}).get('title') or '', 'labels': labels, 'body': i.get('body') or '',
            'blocked_by': [f'#{n}' for n in blocked], 'closed_at': i.get('closedAt') or '', 'created_at': i.get('createdAt') or '', 'updated_at': i.get('updatedAt') or ''})
    ms = json.loads(run('gh', 'api', '--paginate', '--slurp', f'repos/{repo}/milestones?state=all&per_page=100'))
    groups = {m['title']: {'description': m.get('description') or '', 'url': m.get('html_url', '')} for page in ms for m in page}
    return {'source': {'kind': 'github', 'name': cfg.get('name', 'GitHub')}, 'tickets': tickets, 'groups': groups}

def github_merges(repo, key_pattern):
    """Merged pull requests, oldest first, each with its commits and the tickets its commit subjects
    name in brackets, e.g. '(#12)' or '(ACM-12)'. This ties finished work to the branch that shipped it."""
    prs = json.loads(run('gh', 'pr', 'list', '-R', repo, '--state', 'merged', '--limit', '500', '--json', 'number,title,headRefName,mergedAt,url'))
    out = []
    for p in sorted(prs, key=lambda p: p['mergedAt']):
        pages = json.loads(run('gh', 'api', '--paginate', '--slurp', f'repos/{repo}/pulls/{p["number"]}/commits?per_page=100'))
        commits = [c for page in pages for c in page]
        named = {k for c in commits for k in re.findall(r'\((' + key_pattern + r')\)', c['commit']['message'].split('\n')[0])}
        out.append({'name': p['headRefName'], 'title': p['title'], 'number': p['number'], 'url': p['url'], 'merged_at': p['mergedAt'],
                    'commits': [c['sha'] for c in commits], 'tickets': sorted(named)})
    return out

# ---------------------------------------------------------------- the ticket files

def files(cfg, root):
    """The queue of ticket files in the repository (`source: {"kind": "files", "dir": ...}`): tickets/<n>.md
    and releases.md in `dir`, which is from the repository root `root`. `cfg` is the whole configuration
    (a bare source dict also works, with no blob link). A release is a group. A queue with problems stops
    the build with the problems listed: a ticket read wrongly may be hidden or offered too early."""
    src = cfg.get('source', cfg); d = src['dir'].strip('/')
    qdir = os.path.join(str(root), d)
    T, probs = backlog.scan(qdir)
    if probs: sys.exit(f'The ticket files in {d} have problems; fix them, then build again:\n' + '\n'.join(probs))
    blob = ((cfg.get('links') or {}).get('blob_base') or '').rstrip('/')
    prios = ['p1', 'p2', 'p3']
    mprefix = (cfg.get('maintenance') or {}).get('prefix', 'Maintenance') if 'source' in cfg else 'Maintenance'
    tickets = []
    for n, t in sorted(T.items()):
        # a ticket whose release is "Maintenance: Engine" targets the product "engine"
        product = [f'product:{t["release"][len(mprefix) + 1:].strip().lower()}'] if t['release'].startswith(mprefix + ':') else []
        tickets.append({
            'key': f'#{n}', 'title': t['title'], 'url': f'{blob}/{d}/tickets/{n}.md' if blob else '',
            'open': t['state'] == 'open', 'cancelled': t['state'] == 'cancelled',
            'in_progress': 'in-progress' in t['flags'], 'needs_decision': 'needs-decision' in t['flags'],
            'split_first': 'split-first' in t['flags'], 'kind': t['type'], 'priority': t['priority'],
            'order': (prios.index(t['priority']) if t['priority'] in prios else len(prios), n),
            'group': t['release'], 'labels': list(t['flags']) + product, 'body': t['body'],
            'blocked_by': [f'#{b}' for b in t['blocked_by']], 'closed_at': t['closed'], 'created_at': t['created'], 'updated_at': t['created']})
    groups = {r['title']: {'description': r['description'], 'url': '', 'state': r['state'],
                           'pr': r['pr'], 'pr_status': r['pr_status'], **({'later': True} if r['later'] else {})}
              for r in backlog.releases(qdir)}
    return {'source': {'kind': 'files', 'name': src.get('name', 'the ticket files')}, 'tickets': tickets, 'groups': groups}

def git(root, *args):
    r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True)
    if r.returncode: sys.exit(f'git {" ".join(args[:2])} failed: {r.stderr.strip()}')
    return r.stdout

def git_tags(root):
    """The names of the repository's tags, annotated and light, as this clone has them; [] with no git repository."""
    try: r = subprocess.run(['git', '-C', str(root), 'tag', '--list'], capture_output=True, text=True)
    except OSError: return []
    return r.stdout.split() if r.returncode == 0 else []

def on_main(cfg, root):
    """What says a release of a files queue has been merged: {"closed": [titles of the sections of releases.md that
    are closed on the default branch], "tags": [git tag names]}. The default branch is releases.main when set, else
    origin/HEAD, main and master: every one of these this clone has is read, so a branch that is behind another does
    not hide a merge. Local refs only, never the network. None when it cannot be told (not a files queue, shipped_by
    "tag", no git, no such branch, or no releases.md on it)."""
    src = cfg.get('source') or {}; opts = cfg.get('releases') or {}
    if src.get('kind') != 'files' or opts.get('shipped_by') == 'tag': return None
    main = opts.get('main')
    refs = ([f'refs/remotes/origin/{main}', f'refs/heads/{main}'] if main else
            ['refs/remotes/origin/HEAD', 'refs/remotes/origin/main', 'refs/heads/main',
             'refs/remotes/origin/master', 'refs/heads/master'])
    path = posixpath.normpath(posixpath.join(src['dir'].strip('/'), 'releases.md'))
    if not path.startswith('../'): path = './' + path
    closed, found = set(), False
    for ref in refs:
        try: r = subprocess.run(['git', '-C', str(root), 'show', f'{ref}:{path}'], capture_output=True, encoding='utf-8', errors='replace')
        except OSError: return None
        if r.returncode: continue
        found = True
        # a section with no state line says nothing against the release
        closed |= {s['title'] for s in backlog.parse_releases(r.stdout)[0] if s['state'] in ('closed', 'shipped', '')}
    return {'closed': sorted(closed), 'tags': git_tags(root)} if found else None

def closed_in(root, rev, tickets_dir):
    """The numbers of the tickets whose files said closed as of that commit."""
    r = subprocess.run(['git', '-C', str(root), 'grep', '-l', '-e', '^state: closed$', rev, '--', tickets_dir], capture_output=True, text=True)
    if r.returncode > 1: sys.exit(f'git grep failed: {r.stderr.strip()}')   # 1 only means no file matched
    return {int(n) for n in re.findall(r'/(\d+)\.md$', r.stdout, flags=re.M)}

def files_merges(cfg, root):
    """Merged pull requests, oldest first, read from the merge commits on the main branch with git alone:
    each with its branch, title, merge date, commits, and the tickets it shipped. A commit's body names its
    ticket as '#n'; older commits marked it '(#n)' in the subject. No git repository gives no merges."""
    def ok(*args):
        try: return subprocess.run(['git', '-C', str(root), *args], capture_output=True).returncode == 0
        except OSError: return False
    if not ok('rev-parse', '--git-dir'): return []
    main = (cfg.get('releases') or {}).get('main') or 'main'
    ref = next((r for r in (f'origin/{main}', main) if ok('rev-parse', '-q', '--verify', r)), None)
    if not ref: return []
    blob = ((cfg.get('links') or {}).get('blob_base') or '')
    gh = re.match(r'https://github\.com/([^/\s]+)/([^/\s]+)', blob)
    pull = f'https://github.com/{gh.group(1)}/{gh.group(2)}/pull/' if gh else ''
    tdir = cfg['source']['dir'].strip('/') + '/tickets'
    prs = []
    for rec in git(root, 'log', '--merges', '--first-parent', '--reverse', '--format=%H%x1f%P%x1f%cI%x1f%B%x1e', ref).split('\x1e'):
        if not rec.strip(): continue
        h, parents, when, msg = rec.strip('\n').split('\x1f', 3)
        m = re.match(r'Merge pull request #(\d+) from [^/\s]+/(\S+)', msg)
        ps = parents.split()
        if not m or len(ps) < 2: continue
        lines = [l for l in msg.split('\n')[1:] if l.strip()]
        log = git(root, 'log', '--format=%H%x1f%B%x1e', f'{ps[0]}..{ps[1]}').split('\x1e')
        commits = [c.strip('\n').split('\x1f', 1) for c in log if c.strip()]
        parts = [text.partition('\n\n') for _, text in commits]
        marked = {int(n) for sub, _, _ in parts for n in re.findall(r'\(#(\d+)\)', sub)}
        named = {int(n) for _, _, text in parts for n in re.findall(r'(?<![\w/&])(?<!PR )(?<!pull request )#(\d+)\b', text, flags=re.I)}
        # a body also mentions tickets it only files or cites, so it counts only for one this merge closes
        if named: named &= closed_in(root, h, tdir) - closed_in(root, ps[0], tdir)
        prs.append({'name': m.group(2), 'title': lines[0] if lines else m.group(2), 'number': int(m.group(1)),
                    'url': pull + m.group(1) if pull else '', 'merged_at': when, 'commits': [c for c, _ in commits],
                    'tickets': [f'#{n}' for n in sorted(marked | named)]})
    return prs

# ---------------------------------------------------------------- Jira

def jira(cfg, files):
    """Jira issues from saved search results (the Atlassian connector's answers, or Jira's own REST
    search answers): one or more JSON files, each holding a page of issues with their fields.

    An epic is a group: a release when its summary is a version, a standing group otherwise. A ticket's
    group is the epic above it (a subtask takes its parent's). A "Blocks" link is a gate. In progress
    is the status category; everything else that GitHub carries in labels, Jira carries in labels too."""
    lab = cfg.get('labels', {}); raw = {}
    for f in files:
        data = json.load(open(f))
        inner = data.get('data') if isinstance(data, dict) else None      # a connector result wrapped in "data"
        if isinstance(inner, dict) and 'issues' in inner and 'issues' not in data: data = inner
        if isinstance(data, dict) and 'issues' in data: data = data['issues']
        nodes = data.get('nodes') if isinstance(data, dict) else data
        if nodes is None: sys.exit(f'{f}: no issues found. Expected a Jira search result ("issues": {{"nodes": [...]}} or "issues": [...]).')
        for n in nodes:
            old = raw.get(n['key'])
            raw[n['key']] = n if not old else {**old, **n, 'fields': {**old['fields'], **n['fields']}}
    need = ('summary', 'status', 'issuetype', 'description')
    for k, n in raw.items():
        miss = [x for x in need if x not in n['fields']]
        if miss: sys.exit(f'{k} has no {", ".join(miss)}: search with the fields the skill lists (references/sources.md).')
    site = cfg.get('site') or re.match(r'https?://[^/]+', next(iter(raw.values())).get('webUrl', 'https://jira.invalid')).group(0)
    site = site if site.startswith('http') else 'https://' + site
    is_epic = lambda n: n['fields']['issuetype']['name'].lower() == 'epic'
    done = lambda f: f['status']['statusCategory']['key'] == 'done'
    def epic_of(n, seen=0):
        p = n['fields'].get('parent')
        if not p or seen > 5: return None
        full = raw.get(p['key'], p)
        if full['fields']['issuetype']['name'].lower() == 'epic': return full
        return epic_of(full, seen + 1) if p['key'] in raw else None
    groups = {}; tickets = []; rank = 0
    for k, n in raw.items():
        f = n['fields']
        if is_epic(n):
            groups[f['summary']] = {'description': html_to_markdown(f.get('description') or ''), 'url': f'{site}/browse/{k}', 'key': k,
                                    'open': not done(f), 'cancelled': lab.get('cancelled', 'cancelled') in (f.get('labels') or [])}
            continue
        rank += 1; labels = f.get('labels') or []; e = epic_of(n)
        blocked = [l['inwardIssue']['key'] for l in f.get('issuelinks') or [] if l['type']['name'] == cfg.get('blocks_link', 'Blocks') and 'inwardIssue' in l]
        prio = (f.get('priority') or {}).get('name', '')
        tickets.append({
            'key': k, 'title': f['summary'], 'url': f'{site}/browse/{k}', 'open': not done(f),
            'cancelled': lab.get('cancelled', 'cancelled') in labels,
            'in_progress': f['status']['statusCategory']['key'] == 'indeterminate' or lab.get('in_progress', 'in-progress') in labels,
            'needs_decision': lab.get('needs_decision', 'needs-decision') in labels,
            'split_first': lab.get('split_first', 'split-first') in labels,
            'kind': f['issuetype']['name'].lower(), 'priority': '' if prio in cfg.get('quiet_priorities', ['Medium']) else prio,
            'order': (rank, k), 'group': e['fields']['summary'] if e else '', 'labels': labels,
            'body': html_to_markdown(f.get('description') or ''), 'blocked_by': blocked,
            'closed_at': f.get('resolutiondate') or (f.get('updated') or '' if done(f) else ''),
            'created_at': f.get('created') or '', 'updated_at': f.get('updated') or ''})
    return {'source': {'kind': 'jira', 'name': cfg.get('name', 'Jira'), 'site': site}, 'tickets': tickets, 'groups': groups}

# Markdown's own code: a fenced block, or a span in backticks. A tag written there is a mention, not HTML.
MD_CODE = re.compile(r'^[ \t]*(```|~~~).*?(?:^[ \t]*\1[^\n]*|\Z)|(?<!`)(`+)(?!`)(?:(?!\n[ \t\r]*\n).)+?(?<!`)\2(?!`)', re.M | re.S)

def link_to_markdown(m):
    """An HTML link (href, words) as markdown; a link whose words are its own address is the address."""
    words = re.sub(r'<[^>]+>', '', m.group(2))
    return m.group(1) if words.strip() == m.group(1) else f'[{words}]({m.group(1)})'

def inline_html_to_markdown(text):
    """A description with no paragraph, list or table: its paired a, strong/b, em/i and code tags, outside the
    markdown's own code, become markdown. With none of them the text comes back as it was."""
    import html as H
    kept = []
    def keep(s): kept.append(s); return f'\x00{len(kept)-1}\x00'
    def pair(tag, attrs=r'[^<>]*'):     # one opening tag and its closing tag, within a paragraph
        return re.compile(rf'<{tag}\b{attrs}>((?:(?!<(?:{tag})\b|\n[ \t\r]*\n).)*?)</(?:{tag})>', re.S)
    t = MD_CODE.sub(lambda m: keep(m.group(0)), text)
    t, found = pair('code').subn(lambda m: keep('`' + H.unescape(m.group(1)) + '`'), t)
    for tag, mark in (('strong', '**'), ('b', '**'), ('em', '*'), ('i', '*')):
        t, n = pair(tag).subn(lambda m: mark + m.group(1) + mark, t); found += n
    t, n = re.subn(r'<a\b[^<>]*href="([^"]+)"[^<>]*>((?:(?!<a\b|\n[ \t\r]*\n).)*?)</a>', link_to_markdown, t, flags=re.S); found += n
    if not found: return text
    t = H.unescape(re.sub(r'<br\s*/?>', '\n', t))
    while '\x00' in t: t = re.sub('\x00(\\d+)\x00', lambda m: kept[int(m.group(1))], t)
    return t

def html_to_markdown(text):
    """Jira answers in markdown unless a body holds something markdown cannot carry; then it answers
    in HTML. This turns the common HTML back into the markdown the renderer reads. Markdown passes through."""
    if not re.search(r'<(p|div|h[1-6]|ul|ol|table)\b', MD_CODE.sub('', text)): return inline_html_to_markdown(text)
    import html as H
    t = re.sub(r'\r\n?', '\n', text)
    t = re.sub(r'<br\s*/?>', '\n', t)
    t = re.sub(r'<(strong|b)\b[^>]*>(.*?)</\1>', r'**\2**', t, flags=re.S)
    t = re.sub(r'<(em|i)\b[^>]*>(.*?)</\1>', r'*\2*', t, flags=re.S)
    t = re.sub(r'<pre\b[^>]*>(.*?)</pre>', lambda m: '\n```\n' + re.sub(r'<[^>]+>', '', m.group(1)) + '\n```\n', t, flags=re.S)
    t = re.sub(r'<code\b[^>]*>(.*?)</code>', r'`\1`', t, flags=re.S)
    t = re.sub(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', link_to_markdown, t, flags=re.S)
    t = re.sub(r'<h([1-6])\b[^>]*>(.*?)</h\1>', lambda m: '\n' + '#' * int(m.group(1)) + ' ' + m.group(2).strip() + '\n', t, flags=re.S)
    def table(m):
        rows = re.findall(r'<tr\b[^>]*>(.*?)</tr>', m.group(1), flags=re.S); out = []
        for k, r in enumerate(rows):
            cells = [re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', c)).strip().replace('|', '\\|') for c in re.findall(r'<t[hd]\b[^>]*>(.*?)</t[hd]>', r, flags=re.S)]
            out.append('| ' + ' | '.join(cells) + ' |')
            if k == 0: out.append('|' + '---|' * len(cells))
        return '\n' + '\n'.join(out) + '\n'
    t = re.sub(r'<table\b[^>]*>(.*?)</table>', table, t, flags=re.S)
    depth = [0]
    def li(m):
        return '\n' + '    ' * max(depth[0] - 1, 0) + '* '
    parts = re.split(r'(</?(?:ul|ol)\b[^>]*>)', t); out = []
    for p in parts:
        if re.match(r'<(ul|ol)\b', p): depth[0] += 1; continue
        if re.match(r'</(ul|ol)', p): depth[0] -= 1; out.append('\n'); continue
        out.append(re.sub(r'<li\b[^>]*>', li, p) if depth[0] else p)
    t = ''.join(out)
    t = re.sub(r'</(p|div|li|section)>', '\n\n', t)
    t = re.sub(r'<[^>]+>', '', t)
    return re.sub(r'\n{3,}', '\n\n', H.unescape(t)).strip() + '\n'

# ---------------------------------------------------------------- entry

def load(cfg, tickets=None, root='.'):
    """The model for one configuration. `tickets` are saved Jira search results (Jira only); `root` is
    the repository root, which a files source reads its queue and its merges from."""
    src = cfg['source']; kind = src['kind']
    if kind == 'github': model = github(src)
    elif kind == 'files': model = files(cfg, root)
    elif kind == 'jira':
        if not tickets: sys.exit('A Jira source needs its saved search results: pass them with --tickets (references/sources.md says how to save them).')
        model = jira(src, tickets)
    else: sys.exit(f'Unknown source kind {kind!r}: use "files", "github" or "jira".')
    model = finish(model)
    if (cfg.get('releases') or {}).get('shipped_by') == 'tag': model['tags'] = git_tags(root)    # a version has shipped when a tag names it
    m = cfg.get('merges')
    if kind == 'files':
        model['on_main'] = on_main(cfg, root)
        if m: model['merges'] = files_merges(cfg, root)
    elif isinstance(m, dict) and m.get('repo'): model['merges'] = github_merges(m['repo'], cfg['_key_pattern'])
    return model
