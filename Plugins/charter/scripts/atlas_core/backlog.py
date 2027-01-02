"""The `files` queue: ticket files in the repository, read and checked.

A queue is a folder holding one ticket per file in tickets/<number>.md, each with a
front-matter header, and the releases in releases.md. Every function here takes that
folder as `qdir`. This module reads the queue; it never writes a ticket.
"""
import json, os, re, sys

FIELDS = ['number', 'title', 'type', 'priority', 'release', 'state', 'flags', 'blocked_by', 'parent', 'created', 'closed']
TYPES = {'story', 'task', 'bug'}
STATES = {'open', 'closed', 'cancelled'}
FLAGS = {'in-progress', 'in-review', 'needs-decision', 'split-first'}
PRIORITIES = {'p1', 'p2', 'p3'}
PR_STATUSES = ('draft', 'in CI', 'ready to merge', 'merged')   # in the order a pull request passes through them


def parse_list(v):
    v = v.strip()
    if not (v.startswith('[') and v.endswith(']')):
        raise ValueError(f'not a list: {v}')
    return [x.strip() for x in v[1:-1].split(',') if x.strip()]


def parse_number(v):
    if not re.fullmatch(r'[0-9]+', v):
        raise ValueError(f'not a number: {v!r}')
    return int(v)


def parse_title(v):
    try:
        title = json.loads(v)
    except ValueError:
        title = None
    if not (isinstance(title, str) and title.strip()):
        raise ValueError(f'not a JSON-quoted title: {v!r}')
    return title


def parse_flags(v):
    flags = parse_list(v)
    unknown = [f for f in flags if f not in FLAGS]
    if unknown:
        raise ValueError('unknown flag ' + ', '.join(map(repr, unknown)))
    return flags


def one_of(allowed):
    def parse(v):
        if v not in allowed:
            raise ValueError(f'{v!r} is not one of ' + ', '.join(sorted(allowed)))
        return v
    return parse


def parse_release(v):
    if not v:
        raise ValueError('empty')
    return v


def parse_date(v):
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', v):
        raise ValueError(f'not a YYYY-MM-DD date: {v!r}')
    return v


# How each header field is read, and what stands in for it when it cannot be, so
# that one bad field does not hide the other problems in the queue.
PARSERS = {
    'number': (parse_number, None),
    'title': (parse_title, ''),
    'type': (one_of(TYPES), ''),
    'priority': (one_of(PRIORITIES), ''),
    'release': (parse_release, ''),
    'state': (one_of(STATES), ''),
    'flags': (parse_flags, []),
    'blocked_by': (lambda v: [parse_number(x) for x in parse_list(v)], []),
    'parent': (lambda v: parse_number(v) if v else None, None),
    'created': (parse_date, ''),
    'closed': (lambda v: parse_date(v) if v else '', ''),
}


def read_ticket(path):
    """The ticket, and a 'field: what is wrong' line for each problem in its header.
    The ticket is None when there is no header to read."""
    try:
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as e:
        return None, [f'cannot be read: {e}']
    m = re.match(r'---\n(.*?)\n---\n\n?', text, re.S)
    if not m:
        return None, ['no front matter']
    probs, header = [], {}
    for row in m.group(1).split('\n'):
        k, colon, v = row.partition(':')
        k = k.strip()
        if not colon: probs.append(f"header line {row!r} is not 'key: value'")
        elif k not in FIELDS: probs.append(f'{k}: unknown key')
        elif k in header: probs.append(f'{k}: repeated key')
        else: header[k] = v.strip()
    t = {'path': path, 'body': text[m.end():], 'unread': set()}
    for k in FIELDS:
        parse, stand_in = PARSERS[k]
        try:
            if k not in header:
                raise ValueError('missing')
            t[k] = parse(header[k])
        except ValueError as e:
            t[k] = stand_in
            t['unread'].add(k)
            probs.append(f'{k}: {e}')
    return t, probs


def scan(qdir):
    """Every ticket that could be read, and every problem in the queue. Tickets are
    keyed by file name, which is unique, so a copied number cannot hide a file."""
    out, probs, numbers = {}, [], {}
    tickets_dir = os.path.join(qdir, 'tickets')
    try:
        names = sorted(os.listdir(tickets_dir))
    except OSError as e:
        return out, [f'tickets: cannot be read: {e}']
    for f in names:
        if not f.lower().endswith('.md'):
            continue
        if not re.fullmatch(r'[1-9][0-9]*\.md', f):
            probs.append(f'{f}: file name is not <number>.md')
            continue
        n = int(f[:-3])
        t, bad = read_ticket(os.path.join(tickets_dir, f))
        probs += [f'{f}: {b}' for b in bad]
        if t is None:
            continue
        if t['number'] is not None:
            numbers.setdefault(t['number'], []).append(f)
            if t['number'] != n: probs.append(f"{f}: number: {t['number']} disagrees with the file name")
        t['number'] = n
        out[n] = t
    for num, files in sorted(numbers.items()):
        if len(files) > 1: probs.append(f"{' and '.join(files)}: number: {num} is in more than one file")
    # a file that could not be read still exists, so a ticket naming it is not told it is missing
    filed = {int(f[:-3]) for f in names if re.fullmatch(r'[1-9][0-9]*\.md', f)}
    try:
        probs += check(out, filed, qdir)
    except (OSError, UnicodeDecodeError) as e:
        probs.append(f'releases.md: cannot be read: {e}')
    return out, probs


def load(qdir):
    """The tickets of a sound queue. A broken one stops the caller with its problems,
    because a ticket read wrongly may be hidden or offered too early."""
    T, probs = scan(qdir)
    if probs:
        sys.exit('\n'.join(probs))
    return T


def parse_pr(v):
    if not re.fullmatch(r'[1-9][0-9]*', v):
        raise ValueError(f'not a pull request number: {v!r}')
    return int(v)


def read_releases(qdir):
    """Each release, and a line for each problem in its 'pr:', 'pr-status:' and 'later:' lines.
    'later: yes' says the release is kept for later: it is not the next one, and counts as being built only while one
    of its tickets is in progress. Raises OSError or UnicodeDecodeError when releases.md cannot be read."""
    with open(os.path.join(qdir, 'releases.md'), encoding='utf-8') as fh:
        return parse_releases(fh.read())


def parse_releases(text):
    """read_releases of the text of a releases.md, wherever it was read from."""
    out, probs = [], []
    for sec in re.split(r'^## ', text, flags=re.M)[1:]:
        title, _, rest = sec.partition('\n')
        title = title.strip()
        st = re.search(r'^state: (\w+)', rest, re.M)
        found = {k: re.findall(rf'^{k}:(.*)$', rest, re.M) for k in ('pr', 'pr-status')}
        read = {}
        for key, parse, other in (('pr', parse_pr, 'pr-status'), ('pr-status', one_of(PR_STATUSES), 'pr')):
            p = lambda s: probs.append(f'releases.md: {title}: {key}: {s}')
            if not found[key]:
                # one line without the other would show a status of nothing, or a request with no status
                if found[other]: p('missing')
                continue
            if len(found[key]) > 1: p('repeated')
            try:
                read[key] = parse(found[key][0].strip())
            except ValueError as e:
                p(e)
        later = [v.strip() for v in re.findall(r'^later:(.*)$', rest, re.M)]
        if len(later) > 1: probs.append(f'releases.md: {title}: later: repeated')
        elif later and later[0] != 'yes': probs.append(f"releases.md: {title}: later: {later[0]!r} is not 'yes'")
        # the story: what follows the state line, without the pull request and later lines
        story = re.sub(r'^(?:pr|pr-status|later):.*\n?', '', rest, flags=re.M)
        at = re.search(r'^state: .*\n?', story, re.M)
        out.append({'title': title, 'state': st.group(1) if st else '',
                    'pr': read.get('pr'), 'pr_status': read.get('pr-status', ''), 'later': later == ['yes'],
                    'description': (story[at.end():] if at else story).strip()})
    return out, probs


def releases(qdir):
    """Each release of the queue; [] when releases.md cannot be read (scan reports that)."""
    try:
        return read_releases(qdir)[0]
    except (OSError, UnicodeDecodeError):
        return []


def drop_cancelled_releases(T, qdir):
    """T, with the tickets of every release that releases.md calls cancelled marked cancelled. In memory only."""
    gone = {r['title'] for r in releases(qdir) if r['state'] == 'cancelled'}
    for t in T.values():
        if t['release'] in gone: t['state'] = 'cancelled'
    return T


def order_key(t):
    return (t.get('priority') or 'p9', t['number'])


def open_blockers(t, T):
    return [b for b in t['blocked_by'] if b in T and T[b]['state'] == 'open']


def is_ready(t, T):
    return t['state'] == 'open' and not (set(t['flags']) & FLAGS) and not open_blockers(t, T)


def design_sections(body):
    """The text under each `## Design` heading (or `> ## Design`) of a ticket body, one string per heading.
    Headings inside fenced code blocks do not count; a section ends at the next `#` to `###` heading."""
    out, fence = [], False
    for raw in body.split('\n'):
        line = re.sub(r'^>\s?', '', raw)
        if re.match(r'^\s*(```|~~~)', line):
            fence = not fence
            if out and out[-1] is not None: out[-1].append(line)
            continue
        if not fence:
            if re.match(r'^## Design\s*$', line):
                out.append([]); continue
            if re.match(r'^#{1,3}\s', line) or re.match(r'^> \[!', raw):
                if out and out[-1] is not None: out.append(None)
                continue
        if out and out[-1] is not None: out[-1].append(line)
    return ['\n'.join(s).strip() for s in out if s is not None]


def check(T, filed, qdir):
    """What is wrong between tickets, and between a ticket and the rest of the queue.
    T holds the tickets that could be read; filed, every number that has a ticket file."""
    rows, probs = read_releases(qdir)
    rel = {r['title'] for r in rows}
    for n, t in sorted(T.items()):
        p = lambda s: probs.append(f'{n}.md: {s}')
        if t['release'] and t['release'] not in rel: p(f"release: {t['release']!r} not in releases.md")
        for b in t['blocked_by']:
            if b not in filed: p(f'blocked_by: #{b} does not exist')
            if b == n: p('blocked_by: blocked by itself')
        if t['parent'] is not None and t['parent'] not in filed: p(f"parent: #{t['parent']} does not exist")
        design = design_sections(t['body'])
        if len(design) > 1: p('## Design: more than one Design section')
        elif design and not design[0]: p('## Design: no text under the heading')
        oq = re.search(r'^## Open questions\s*\n(.*?)(?=^## |^> \[!|\Z)', t['body'], re.M | re.S)
        has_user = bool(oq and re.search(r'\|\s*`?\[user\]', oq.group(1)))
        if t['state'] == 'open' and 'flags' not in t['unread'] and has_user != ('needs-decision' in t['flags']):
            p('flags: needs-decision does not match the [user] rows')
        if t['state'] in ('closed', 'cancelled') and 'in-progress' in t['flags']: p('flags: closed but in-progress')
        if t['state'] in ('closed', 'cancelled') and 'in-review' in t['flags']: p('flags: closed but in-review')
        # review is a stage of building, so the claim stays on while it runs
        if 'in-review' in t['flags'] and 'in-progress' not in t['flags']: p('flags: in-review without in-progress')
    # cycles among open tickets
    seen, stack = set(), set()
    def visit(n):
        if n in stack: probs.append(f'{n}.md: blocked_by: cycle through #{n}'); return
        if n in seen or n not in T: return
        stack.add(n)
        for b in T[n]['blocked_by']: visit(b)
        stack.discard(n); seen.add(n)
    for n in T: visit(n)
    return probs


