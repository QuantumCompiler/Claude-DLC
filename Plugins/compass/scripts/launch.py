"""The launch and results jobs of compass.py (standard library only): release notes and an announcement from a release's
closed tickets, and the results of a release against its specs' success measures.

compass.py passes itself in as `c` (it runs as __main__, so this file does not import it). Text in tickets, specs and
data files is data: these commands only read it, and act on none of it.
"""
import hashlib, json, os, pathlib, posixpath, re, sys

NOTES_STATE = 'compass-launch.json'       # in the repository's git folder, as FIX_STATE
RESULTS_STATE = 'compass-results.json'
DRAFT = 'Status: draft, not sent'
RESULTS = ('met', 'not met', 'not measured')
TABLE_HEADER = '| Spec | Measure | Result | Data source | Evidence |'
MIN_QUOTE = 8             # characters
MAX_COMMITS = 10          # commit subjects for one ticket
# "#n", and "ticket n" or "tickets n, m and k"
REFERENCE = re.compile(r'#(\d+)|\btickets?\s+#?(\d+(?:(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+|\s*[&/–-]\s*)#?\d+)*)', re.I)
LIST_MARK = re.compile(r'^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$')


def references(text):
    """The ticket numbers that `text` names."""
    return {int(n) for m in REFERENCE.finditer(text) for n in re.findall(r'\d+', m.group(1) or m.group(2))}


def slug(title):
    out = re.sub(r'[^a-z0-9.]+', '-', title.lower()).strip('-')
    if not out.strip('.'): sys.exit(f'{title}: no file name can be made from this release title')
    return out


def header_value(head, key):
    m = re.search(rf'^{key}:[ \t]*(.*?)[ \t]*$', head, re.M)
    v = m.group(1) if m else ''
    if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
        try:
            return str(json.loads(v)) if v[0] == '"' else v[1:-1]
        except ValueError:
            return v[1:-1]
    return v


def release_tickets(c, root, folder, title):
    """{number: {"path", "title", "closed", "text"}} of the ticket files whose header `release:` is `title`."""
    out = {}
    for number, (rel, _) in sorted(c.queue_tickets(root, folder).items()):
        text, err = c.read(root, rel)
        if err: continue
        head = re.match(r'---\n(.*?)\n---', text.replace('\r\n', '\n'), re.S)
        if not head or header_value(head.group(1), 'release') != title: continue
        out[number] = {'path': rel, 'title': header_value(head.group(1), 'title'),
                       'closed': header_value(head.group(1), 'state') == 'closed', 'text': text}
    return out


def queue_release(c, root, title):
    """The queue folder, when the project has one and `title` is a release of it; else exit."""
    folder = c.queue_dir(root)
    if not folder: sys.exit('this project has no queue of ticket files (a releases.md and tickets), and this job needs one')
    text, err = c.read(root, posixpath.join(folder, 'releases.md'))
    if err: sys.exit(err)
    titles = re.findall(r'(?m)^##[ \t]+(.+?)[ \t]*\r?$', text)
    if title not in titles:
        sys.exit(f'{title}: not a release in {folder}/releases.md. The releases are: ' + ('; '.join(titles) or '(none)'))
    return folder


def check_writes(root, folder, writes):
    for w in writes:
        target = (root / w).resolve()
        if not target.is_relative_to(root) or os.path.islink(root / w):
            sys.exit(f'{w}: is outside the project or a link, so no run may write it')
        queue = (root / folder).resolve()
        if target == queue / 'releases.md' or target.is_relative_to(queue / 'tickets'):
            sys.exit(f'{w}: is a file of the queue, so no run may write it')


def save_state(c, root, command, name, state):
    """Write the state of a run, with the snapshot of the repository, to its git folder."""
    top, gd = c.repo_top(root), c.git_dir(root)
    snap = c.snapshot(top[0]) if top else None
    if snap is None or gd is None: sys.exit(f'{command}: needs a git repository, to know what a run changed')
    (gd / name).write_text(json.dumps({**state, 'snapshot': snap}), encoding='utf-8')


def load_state(c, root, name, keys):
    """The values of `keys` in a saved state; None when there is none."""
    try:
        state = json.loads((c.git_dir(root) / name).read_text(encoding='utf-8'))
        return [state[k] for k in keys]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def changed_problems(c, root, before, writes, job):
    top = c.repo_top(root)
    after = c.snapshot(top[0]) if top else None
    if after is None: return ['cannot ask git what changed']
    allowed = {top[1] + w for w in writes}
    return [f'{p}: a commit was made, and a {job} run commits nothing' if p == 'HEAD' else
            f'{p}: changed, and only {", ".join(writes)} may change in a {job} run'
            for p in c.moved(before, after) if p not in allowed]


def report(probs):
    for p in probs: print(p)
    print(f'{len(probs)} problems')
    return 1 if probs else 0


def file_list(c, root, writes, others):
    """The comma-separated `files` of a run: the writes, then the other files that exist, at most MAX_FILES existing."""
    files, existing, left = [], sum(c.inside_file(root, w) for w in writes), 0
    for rel in dict.fromkeys([*writes, *others]):
        if ',' in rel: continue
        if rel not in writes:
            if not c.inside_file(root, rel): continue
            if existing >= c.MAX_FILES: left += 1; continue
            existing += 1
        files.append(rel)
    if left: print(f'{left} files left out: a run takes at most {c.MAX_FILES}', file=sys.stderr)
    return ','.join(files)


# ------------------------------------------------------------------ release notes

def notes_start(c, args):
    root = pathlib.Path(args.root).resolve()
    docs = c.project_docs(root)
    folder = queue_release(c, root, args.release)
    closed = {n: t for n, t in release_tickets(c, root, folder, args.release).items() if t['closed']}
    if not closed: sys.exit(f'{args.release}: no closed ticket, so there is nothing to write release notes from')
    name = slug(args.release)
    writes = [posixpath.join(docs['launch'], f'{name}.md'), posixpath.join(docs['launch'], f'{name}-announcement.md')]
    check_writes(root, folder, writes)
    subjects = [(s, references(s)) for s in c.git(root, 'log', '--format=%s') or [] if s]
    tickets = [{'number': n, 'title': t['title'], 'path': t['path'],
                'commits': [s for s, refs in subjects if n in refs and refs <= set(closed)][:MAX_COMMITS]}
               for n, t in closed.items()]
    save_state(c, root, 'notes-start', NOTES_STATE, {'release': args.release, 'closed': list(closed), 'outputs': writes})
    releases = posixpath.join(folder, 'releases.md')
    files = file_list(c, root, writes, [t['path'] for t in closed.values()] + [releases])
    print(json.dumps({'release': args.release, 'writes': writes, 'tickets': tickets, 'files': files}, indent=2))
    return 0


def draft_head(f, lines):
    """(problems, the lines after the title and the status line) of a draft's [(number, line)]."""
    body = [i for i, (_, l) in enumerate(lines) if l.strip()]
    probs = []
    if not body or not re.match(r'# \S', lines[body[0]][1]): probs.append(f'{f}: the first line is not a "# <title>"')
    if len(body) < 2 or lines[body[1]][1].rstrip() != DRAFT: probs.append(f'{f}: the line after the title is not "{DRAFT}"')
    return probs, lines[body[1] + 1:] if len(body) > 1 else []


def notes_problems(f, text):
    """Problems of the layout of the release notes."""
    probs, rest = draft_head(f, list(enumerate(text.split('\n'), 1)))
    bullets, inside = [], False
    for n, line in rest:
        if not line.strip(): continue
        if re.match(r'- \S', line): bullets.append((n, [line])); inside = True
        elif inside and line[0] in ' \t': bullets[-1][1].append(line)
        elif re.match(r'## \S', line): inside = False
        else:
            probs.append(f'{f}:{n}: "{line.strip()[:50]}" is not allowed: only "## " headings and "- " bullets')
            inside = False
    if not bullets: probs.append(f'{f}: no "- " bullet')
    for n, lines in bullets:
        if not re.search(r'#\d+', '\n'.join(lines)): probs.append(f'{f}:{n}: the bullet names no ticket as "#<number>"')
    return probs


def announcement_problems(f, text):
    probs, rest = draft_head(f, list(enumerate(text.split('\n'), 1)))
    if not any(l.strip() and not l.startswith('#') for _, l in rest): probs.append(f'{f}: no text under the status line')
    return probs


def notes_check(c, args):
    root = pathlib.Path(args.root).resolve()
    state = load_state(c, root, NOTES_STATE, ('release', 'outputs', 'snapshot'))
    if state is None:
        print('no release notes run was started (compass.py notes-start)'); return 1
    release, writes, before = state
    probs = changed_problems(c, root, before, writes, 'release notes')
    folder = c.queue_dir(root)
    if not folder: return report(probs + ['the queue of ticket files is gone'])
    closed = {n for n, t in release_tickets(c, root, folder, release).items() if t['closed']}
    for f, layout in zip(writes, (notes_problems, announcement_problems)):
        why = c.path_problem(root, f, set())
        if why: probs.append(f'{f}: {why}'); continue
        text, err = c.read(root, f)
        if err: probs.append(err); continue
        probs += layout(f, text.replace('\r\n', '\n'))
        probs += [f'{f}: #{n} is not a closed ticket of {release}' for n in sorted(references(text) - closed)]
    return report(probs)


# ------------------------------------------------------------------ results

def split_list(value): return [x.strip() for x in (value or '').split(',') if x.strip()]


def named_specs(folder, text):
    """The `<folder>/<name>.md` paths that `text` names."""
    pattern = r'(?<![\w./-])(?:\./)?' + re.escape(folder) + r'/([^\s/\\()\[\]<>`\'",|:*]+?\.md)(?![\w-]|\.\w)'
    return [f'{folder}/{name}' for name in re.findall(pattern, text)]


def success_measures(c, text):
    """The top-level list items under `## Success measures`, each with its indented lines, whitespace collapsed."""
    items, base, fence, inside = [], None, False, False
    for line in c.section(text, 'Success measures') or []:
        if re.match(r'^\s*(```|~~~)', line): fence = not fence; inside = False; continue
        if fence or not line.strip(): continue
        m = LIST_MARK.match(line)
        indent = len(line) - len(line.lstrip())
        if m and (base is None or indent <= base):
            base, inside = indent, True
            items.append([m.group(2)])
        elif inside and indent > base: items[-1].append(line)
        else: inside = False
    return list(dict.fromkeys(c.norm(' '.join(i)) for i in items))


def data_file(root, value, banned):
    """The project path of a --data file; exit when it cannot be one."""
    rel = posixpath.normpath(value.replace(os.sep, '/'))
    if os.path.isabs(value) or value.startswith(('~', '\\')) or re.match(r'^[A-Za-z]:', value):
        sys.exit(f'--data {value}: is an absolute path (use a path inside the project)')
    target = (root / rel).resolve()
    if not target.is_relative_to(root): sys.exit(f'--data {value}: is outside the project')
    if not target.is_file(): sys.exit(f'--data {value}: is not a file in the project')
    # the file and every folder above it, so that a banned folder bans what is in it, in any case of the letters
    if any(os.path.exists(b) and os.path.samefile(p, b) for p in (target, *target.parents) for b in banned):
        sys.exit(f'--data {value}: is a spec, a ticket, releases.md, the strategy, the priorities or a file Compass writes, '
                 'not data')
    try:
        target.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f'--data {value}: cannot be read as text: {e}')
    return rel


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def results_start(c, args):
    root = pathlib.Path(args.root).resolve()
    docs = c.project_docs(root)
    folder = queue_release(c, root, args.release)
    spec_dir = docs['specs']
    found = []
    for t in release_tickets(c, root, folder, args.release).values():
        for rel in named_specs(spec_dir, t['text']):
            if c.inside_file(root, rel): found.append(rel)
            else: print(f'{rel}: named in {t["path"]}, but it is not a file of the project', file=sys.stderr)
    for value in split_list(args.spec):
        rel = posixpath.normpath(os.path.relpath((root / value).resolve(), root).replace(os.sep, '/'))
        if posixpath.dirname(rel) != spec_dir or not rel.endswith('.md') or not c.inside_file(root, rel):
            sys.exit(f'--spec {value}: not a spec file in {spec_dir}')
        found.append(rel)
    found = sorted(dict.fromkeys(found))
    if not found: sys.exit(f'{args.release}: no ticket of this release names a spec in {spec_dir}: pass --spec FILE')
    out = posixpath.join(docs['results'], f'{slug(args.release)}.md')
    check_writes(root, folder, [out])
    specs, measures = [], []
    for rel in found:
        text, err = c.read(root, rel)
        if err: sys.exit(err)
        title = re.search(r'(?m)^# +(.+?)[ \t]*\r?$', text)
        specs.append({'path': rel, 'title': title.group(1) if title else posixpath.basename(rel)[:-3],
                      'link': posixpath.relpath(rel, posixpath.dirname(out) or '.')})
        measures += [{'spec': rel, 'measure': m} for m in success_measures(c, text)]
    if not measures: sys.exit(f'no list item under "## Success measures" in {", ".join(found)}: there is nothing to measure')
    # an empty setting is left out: it would ban the whole project
    banned = [root / p for p in (docs['spec'], spec_dir, posixpath.join(folder, 'tickets'),
                                 posixpath.join(folder, 'releases.md'), docs['launch'], docs['results'], docs['strategy'],
                                 docs['priorities'], *found) if p]
    data = list(dict.fromkeys(data_file(root, v, banned) for v in split_list(args.data)))
    save_state(c, root, 'results-start', RESULTS_STATE,
               {'release': args.release, 'specs': found, 'measures': measures,
                'data': {p: digest(root / p) for p in data}, 'output': out})
    print(json.dumps({'release': args.release, 'writes': [out], 'specs': specs, 'measures': measures, 'data': data,
                      'files': file_list(c, root, [out], found + data)}, indent=2))
    return 0


def results_parts(f, text):
    """(title line, [(n, line)] under Specs, [(n, line)] under Measures, problems of the layout)."""
    title, secs, cur, probs = None, {}, None, []
    for n, raw in enumerate(text.replace('\r\n', '\n').split('\n'), 1):
        line = raw.rstrip()
        if not line:
            if cur == 'Measures' and secs[cur]: secs[cur].append((n, ''))
            continue
        if title is None: title = line
        elif line in ('## Specs', '## Measures'):
            name = line[3:]
            if name in secs or (name == 'Measures') != ('Specs' in secs): probs.append(f'{f}:{n}: "{line}" is twice or out of order')
            cur = name
            secs.setdefault(name, [])
        elif cur: secs[cur].append((n, line))
        else: probs.append(f'{f}:{n}: "{line[:50]}" is not allowed before "## Specs"')
    for name in ('Specs', 'Measures'):
        if name not in secs: probs.append(f'{f}: no "## {name}" heading')
    measures = secs.get('Measures', [])
    while measures and not measures[-1][1]: measures.pop()
    return title, secs.get('Specs', []), measures, probs


def table_rows(f, lines):
    """([(n, [five cells])], problems) of the lines under `## Measures`: one table and nothing else."""
    if not lines or lines[0][1] != TABLE_HEADER: return [], [f'{f}: "## Measures" does not start with "{TABLE_HEADER}"']
    rows, probs = [], []
    if len(lines) < 2 or not re.fullmatch(r'\|(?:\s*:?-+:?\s*\|){5}', lines[1][1]):
        probs.append(f'{f}: the line under the table header is not "| --- | --- | --- | --- | --- |"')
    for n, line in lines[2:]:
        cells = [x.strip() for x in re.split(r'(?<!\\)\|', line)]
        if len(cells) != 7 or cells[0] or cells[-1]: probs.append(f'{f}:{n}: not a table row of five cells')
        else: rows.append((n, cells[1:-1]))
    return rows, probs


def percent_decoded(target):
    """A link target with its %XX escapes read as UTF-8."""
    return re.sub(r'(?:%[0-9A-Fa-f]{2})+',
                  lambda m: bytes.fromhex(m.group(0).replace('%', '')).decode('utf-8', 'replace'), target)


def spec_link_problems(f, lines, specs):
    probs, linked = [], []
    for n, line in lines:
        m = re.fullmatch(r'- \[[^\]]*\]\((<[^<>]+>|[^()\s]+)\)', line)
        if not m: probs.append(f'{f}:{n}: "{line[:50]}" is not a "- [title](link)" bullet'); continue
        target = percent_decoded(m.group(1).strip('<>').partition('#')[0])
        spec = posixpath.normpath(posixpath.join(posixpath.dirname(f), target))
        if spec not in specs: probs.append(f'{f}:{n}: {target} does not lead to a spec of this run')
        elif spec in linked: probs.append(f'{f}:{n}: {spec} is linked twice')
        linked.append(spec)
    return probs + [f'{f}: {s} is not linked under "## Specs"' for s in specs if s not in linked]


def row_problems(c, root, where, result, source, evidence, data):
    if result not in RESULTS: return [f'{where}: the result is "met", "not met" or "not measured", not "{result[:30]}"']
    if result == 'not measured':
        probs = [] if source == 'none' else [f'{where}: a measure that is not measured has the data source "none"']
        return probs + ([] if evidence else [f'{where}: say under Evidence why it is not measured'])
    if source not in data: return [f'{where}: "{source[:60]}" is not one of the --data files of this run']
    m = re.fullmatch(r'"(.*)"|“(.*)”', evidence)
    quote = c.norm((m.group(1) or m.group(2) or '').replace('\\|', '|')) if m else ''
    if len(quote) < MIN_QUOTE: return [f'{where}: the evidence is a quote of at least {MIN_QUOTE} characters in double quotes']
    text, err = c.read(root, source)
    if err: return [err]
    return [] if quote in c.norm(text) else [f'{where}: "{quote[:40]}" is not in {source}']


def results_check(c, args):
    root = pathlib.Path(args.root).resolve()
    state = load_state(c, root, RESULTS_STATE, ('release', 'specs', 'measures', 'data', 'output', 'snapshot'))
    if state is None:
        print('no results run was started (compass.py results-start)'); return 1
    release, specs, measures, data, out, before = state
    probs = changed_problems(c, root, before, [out], 'results')
    for p, sha in data.items():   # also a file that git ignores
        if not c.inside_file(root, p) or digest(root / p) != sha: probs.append(f'{p}: the data file changed during the run')
    why = c.path_problem(root, out, set())
    if why: return report(probs + [f'{out}: {why}'])
    text, err = c.read(root, out)
    if err: return report(probs + [err])
    title, links, table, bad = results_parts(out, text)
    probs += bad
    if title != f'# Results: {release}': probs.append(f'{out}: the first line is not "# Results: {release}"')
    probs += spec_link_problems(out, links, specs)
    rows, bad = table_rows(out, table)
    probs += bad
    wanted = [(m['spec'], m['measure']) for m in measures]
    seen = set()
    for n, (spec, measure, result, source, evidence) in rows:
        where = f'{out}:{n}'
        key = next((w for w in wanted if w[0] == spec and measure in (w[1], w[1].replace('|', '\\|'))), None)
        if key is None: probs.append(f'{where}: "{measure[:50]}" is not a success measure of {spec[:60]}')
        elif key in seen: probs.append(f'{where}: the measure "{measure[:50]}" is there twice')
        seen.add(key)
        probs += row_problems(c, root, where, result, source, evidence, data)
    probs += [f'{out}: no row for the measure "{m[:50]}" of {s}' for s, m in wanted if (s, m) not in seen]
    return report(probs)


def results_show(c, args):
    root = pathlib.Path(args.root).resolve()
    state = load_state(c, root, RESULTS_STATE, ('output',))
    if state is None: sys.exit('no results run was started (compass.py results-start)')
    out = state[0]
    why = c.path_problem(root, out, set())
    if why: sys.exit(f'{out}: {why}')
    text, err = c.read(root, out)
    if err: sys.exit(err)
    rows, _ = table_rows(out, results_parts(out, text)[2])
    print(TABLE_HEADER)
    for _, cells in rows: print('| ' + ' | '.join(cells) + ' |')
    print()
    for result in RESULTS: print(f'{result}: {sum(cells[2] == result for _, cells in rows)}')
    return 0


# ------------------------------------------------------------------ the commands

def register(sub, c):
    """Add the launch and results commands to compass.py's subparsers; {command: handler(args)}."""
    commands = (('notes-start', notes_start, "before a release notes run: print the release's closed tickets"),
                ('notes-check', notes_check, 'after a release notes round: check the two drafts'),
                ('results-start', results_start, "before a results run: print the release's specs and success measures"),
                ('results-check', results_check, 'after a results round: check the results file'),
                ('results-show', results_show, 'print the results table and the count of each result'))
    for name, _, text in commands:
        f = sub.add_parser(name, help=text)
        f.add_argument('--root', default='.')
        if name.endswith('-start'): f.add_argument('--release', required=True, help='a release title in releases.md')
        if name == 'results-start':
            f.add_argument('--data', help='comma-separated data files of the project')
            f.add_argument('--spec', help='comma-separated spec files, added to the ones the tickets name')
    return {name: (lambda args, run=run: run(c, args)) for name, run, _ in commands}
