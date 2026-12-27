"""What Compass's own page shows for one project, as JSON-able data (standard library only). Read only: it writes
nothing, runs nothing (no git, no Orchestra script) and reaches no network.

    listing(root, data=None, queue=None)               every view's rows
    item(root, kind, ident, data=None, queue=None)     one opened row; None when `ident` is not a listed one
                                                       kind: "spec", "research", "feedback" or "release"

`root` is the project folder. `ident` is the "id" of a row of `listing`: it is only compared with the ids listed here,
and never used as a path. `data` and `queue` are for the server, the preview and tests, never for a request: `data` is
Orchestra's data folder (else it is read from <hub>/engine.json), and `queue` is the queue's folder relative to root
(else compass.py finds it in the project's atlas config; the sample has none, so its preview passes "docs/queue").

listing() returns {"project", "problems": [str], "paths": {...}, "reviews": {"available", "note"},
"specs": [...], "research": [...], "feedback": [...] (newest first), "strategy": {"strategy", "priorities",
"roadmap"}, "launch": {"queue": bool, "releases": [...]}}.

Every file row has "path", "error" (None, or why it was not read) and, where Compass has a format for it, "parsed": the
structured content, or None when the file does not follow the format. `item` adds "text", the whole file, so a page
shows "text" as plain text whenever "parsed" is None.

A spec's "review" is the same object in the listing and in the item: {"state", "label", "counts", "findings",
"started", "finished", "reason", "run_id"}. `state` is "not-reviewed", "reviewed", "running" or "unfinished". Only
"reviewed" (the newest run for that file passed with a findings list) has counts; the others are never a pass.
"""
import datetime, json, os, pathlib, posixpath, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import compass, launch  # noqa: E402

MAX_BYTES = 300_000          # one project file
MAX_RECORD_BYTES = 1_000_000 # one run record
MAX_FILES = 200              # files listed in one folder
MAX_RUNS = 2000              # run records looked at, the newest first
MAX_FINDINGS = 100
PACK = 'compass:challenge'
FINDING_KEYS = ('level', 'kind', 'title', 'section', 'quote', 'blurb', 'fix')
DIGEST_SECTIONS = ['Files', 'Themes', 'By file', 'Text that read as an instruction (not followed)', 'Not known']
DECIDED = re.compile(r'Status: decided by the user, \d{4}-\d{2}-\d{2}')
KINDS = {'spec': 'specs', 'research': 'research', 'feedback': 'feedback', 'release': 'launch'}


# ------------------------------------------------------------------ reading the project

def _locate(root, rel):
    """(the real path of the project path `rel`, None), or (None, why it is refused)."""
    if not rel or os.path.isabs(rel) or rel.startswith(('~', '\\')) or re.match(r'^[A-Za-z]:', rel):
        return None, 'leads out of the project'
    try:
        real = (root / rel).resolve()
    except (OSError, RuntimeError, ValueError):
        return None, 'cannot be read'
    return (real, None) if real.is_relative_to(root) else (None, 'leads out of the project')


def _read(root, rel):
    """(text, None); (None, None) when there is no such file; (None, why) when it is refused or cannot be read."""
    real, why = _locate(root, rel)
    if why: return None, f'{rel}: {why}'
    try:
        if not real.exists(): return None, None
        if not real.is_file(): return None, f'{rel}: is not a file'
        with open(real, 'rb') as f: raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES: return None, f'{rel}: cannot be read here: larger than {MAX_BYTES} bytes'
        return raw.decode('utf-8-sig').replace('\r\n', '\n'), None
    except (OSError, UnicodeDecodeError) as e:
        return None, f'{rel}: cannot be read: {"not UTF-8 text" if isinstance(e, UnicodeDecodeError) else e.strerror}'


def _names(root, folder, problems):
    """The names of the Markdown files directly in `folder`, sorted; [] when the folder is missing or refused."""
    real, why = _locate(root, folder)
    if why:
        problems.append(f'{folder}: {why}')
        return []
    try:
        if not real.exists(): return []
        with os.scandir(real) as entries:
            names = sorted(e.name for e in entries
                           if e.name.endswith('.md') and not e.name.startswith('.') and not e.is_dir())
    except OSError as e:
        problems.append(f'{folder}: cannot be read: {e.strerror}')
        return []
    if len(names) > MAX_FILES: problems.append(f'{folder}: {len(names) - MAX_FILES} more files are not shown')
    return names[:MAX_FILES]


def _file(root, rel):
    """(row fields, text or None) of a file that was listed."""
    text, err = _read(root, rel)
    if text is None and err is None: err = f'{rel}: cannot be read: it is not there'
    return {'path': rel, 'error': err}, text


def _title(text, fallback):
    m = re.search(r'(?m)^#[ \t]+(.+?)[ \t]*$', text or '')
    return m.group(1) if m else fallback


def _split(text, level='## '):
    """(the lines before the first heading of `level`, [(heading, [lines])])."""
    head, secs = [], []
    for line in text.split('\n'):
        if line.startswith(level): secs.append((line[len(level):].strip(), []))
        elif secs: secs[-1][1].append(line)
        else: head.append(line)
    return head, secs


def _list(lines):
    """The "- " items of `lines`, indented lines joined to theirs; [] for "None."; None when there is anything else."""
    items, body = [], [l for l in lines if l.strip()]
    if [l.strip() for l in body] == ['None.']: return []
    for line in body:
        if re.match(r'- \S', line): items.append(line[2:].strip())
        elif items and line[0] in ' \t': items[-1] += ' ' + line.strip()
        else: return None
    return items


# ------------------------------------------------------------------ the formats

def _research(text):
    head, secs = _split(text)
    names = [n for n, _ in secs]
    if sorted(names) != sorted(compass.RESEARCH_HEADINGS): return None
    body = [l for l in head if l.strip() and l.rstrip() != 'Needs: web access and a model'
            and not re.fullmatch(r'Date: \d{4}-\d{2}-\d{2}\s*', l)]
    if len(body) > 1 or (body and not re.match(r'# \S', body[0])): return None
    secs = dict(secs)
    items, problems = compass.research_findings('', list(enumerate(secs['Findings'], 1)))
    not_known = _list(secs['Not known'])
    if problems or not_known is None: return None
    claims = []
    for it in items:
        sources, confidence = [], []
        for _, sub in it['subs']:
            m = re.match(r'(Source|Confidence):\s*(.*)$', sub)
            if not m: return None
            (sources if m.group(1) == 'Source' else confidence).append(m.group(2).strip())
        if not sources or len(confidence) != 1 or confidence[0] not in compass.CONFIDENCE: return None
        claims.append({'claim': ' '.join(it['claim']), 'sources': sources, 'confidence': confidence[0]})
    return {'question': '\n'.join(secs['Question']).strip(), 'claims': claims,
            'users': '\n'.join(secs['Users']).strip(), 'not_known': not_known}


def _sources_log(root, rel):
    """The sources log of a research topic, or None when there is none."""
    text, err = _read(root, rel)
    if text is None and err is None: return None
    out = {'path': rel, 'error': err, 'parsed': None, 'text': text}
    if err: return out
    allowed = re.compile(r'\s*$|#\s|##\s+https?://|\s*[-*]\s+(Read|Passage|Quote):')
    if all(allowed.match(l) for l in text.split('\n')):
        entries, problems = compass.sources_log(root, rel)
        if entries and not problems: out['parsed'] = [{'url': u, **e} for u, e in entries.items()]
    return out


def _digest(text):
    head, secs = _split(text)
    if [n for n, _ in secs] != DIGEST_SECTIONS: return None
    head = [l for l in head if l.strip()]
    day = re.fullmatch(r'# Feedback digest, (\d{4}-\d{2}-\d{2})', head[0]) if head else None
    if not day: return None
    secs = dict(secs)
    files = []
    for entry in _list(secs['Files']) or []:
        m = re.fullmatch(r'(F\d+): (.+)', entry)
        if not m: return None
        files.append({'id': m.group(1), 'path': m.group(2)})
    if not files: return None
    themes = []
    if [l.strip() for l in secs['Themes'] if l.strip()] != ['None.']:
        for line in secs['Themes']:
            m = re.fullmatch(r'### (.+) \(\d+ of \d+ files?\)', line)
            if m: themes.append({'title': m.group(1), 'files': None, 'summary': []})
            elif not line.strip(): continue
            elif not themes or line.startswith('### '): return None
            elif themes[-1]['files'] is None:
                if not line.startswith('files: '): return None
                themes[-1]['files'] = [f.strip() for f in line[7:].split(',')]
            else: themes[-1]['summary'].append(line)
        if any(t['files'] is None for t in themes): return None
        for t in themes: t['summary'] = '\n'.join(t['summary'])
    items = []
    for line in secs['By file']:
        m = re.fullmatch(r'### (F\d+)', line)
        quote = re.fullmatch(r'> "(.*)"', line)
        if m: items.append({'file': m.group(1), 'points': [], 'quote': None})
        elif not line.strip(): continue
        elif not items: return None
        elif quote: items[-1]['quote'] = quote.group(1)
        elif re.match(r'- \S', line): items[-1]['points'].append(line[2:].strip())
        elif items[-1]['points'] and line[0] in ' \t': items[-1]['points'][-1] += ' ' + line.strip()
        else: return None
    ignored = _list(secs[DIGEST_SECTIONS[3]])
    not_known = _list(secs['Not known'])
    if ignored is None or not_known is None: return None
    out = []
    for entry in ignored:
        m = re.fullmatch(r'(F\d+): (.+)', entry)
        if not m: return None
        out.append({'file': m.group(1), 'what': m.group(2)})
    return {'date': day.group(1), 'note': ' '.join(head[1:]), 'files': files, 'themes': themes, 'items': items,
            'ignored': out, 'not_known': not_known}


def _strategy_items(lines):
    """[{"title", "detail", "why", "sources", "evidence"}] of Goals, Next or Dropped; None on a stray line."""
    body = [l for l in lines if l.strip()]
    if [l.strip() for l in body] == ['None.']: return []
    items = []
    for line in body:
        if re.match(r'- \S', line):
            items.append({'title': line[2:].strip(), 'detail': [], 'why': '', 'sources': [], 'evidence': []})
        elif items and line[0] in ' \t':
            m = re.match(r'\s+(?:[-*+]\s+)?(Source|Evidence|Why):\s*(.*?)\s*$', line)
            if not m: items[-1]['detail'].append(line.strip())
            elif m.group(1) == 'Why': items[-1]['why'] = f'{items[-1]["why"]} {m.group(2)}'.strip()
            else: items[-1]['sources' if m.group(1) == 'Source' else 'evidence'].append(m.group(2))
        else: return None
    return items


def _strategy(text):
    secs, problems = compass.strategy_sections('', text)
    if problems or any(h not in secs for h in compass.STRATEGY_HEADINGS): return None
    out = {key: _strategy_items(secs[h]) for key, h in (('goals', 'Goals'), ('next', 'Next'), ('dropped', 'Dropped'))}
    if any(v is None for v in out.values()): return None
    unknown = _list(secs['Not known'])
    out['not_known'] = unknown if unknown is not None else [l.strip() for l in secs['Not known'] if l.strip()]
    return out


def _priorities(text):
    lines = [l.strip() for l in text.split('\n')]
    if compass.PRIORITY_HEADER not in lines: return None
    head = lines.index(compass.PRIORITY_HEADER)
    if head + 1 >= len(lines) or not re.fullmatch(r'\|(?:\s*:?-+:?\s*\|){5}', lines[head + 1]): return None
    end = head + 2
    while end < len(lines) and lines[end].startswith('|'): end += 1
    if any(l and l != compass.NO_ROWS and not l.startswith(('# ', 'Status:')) for l in lines[:head] + lines[end:]):
        return None
    rows = []
    for line in lines[head + 2:end]:
        cells = [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', line)]
        if len(cells) != 7 or cells[0] or cells[-1]: return None
        rows.append(dict(zip(('ticket', 'priority', 'release', 'reason', 'source'), cells[1:-1])))
    return rows


def _status(text):
    """(the status line without "Status:", "proposal" | "decided" | None)."""
    line = next((l.rstrip() for l in (text or '').split('\n') if l.startswith('Status:')), '')
    kind = 'proposal' if line == compass.PROPOSAL else 'decided' if DECIDED.fullmatch(line) else None
    return line[len('Status:'):].strip(), kind


def _draft(text):
    """{"title", "body"} of release notes or an announcement that has its title and its "draft, not sent" line."""
    problems, rest = launch.draft_head('', list(enumerate(text.split('\n'), 1)))
    if problems: return None
    return {'title': _title(text, ''), 'body': '\n'.join(l for _, l in rest).strip('\n')}


def _results(text):
    title, links, table, problems = launch.results_parts('', text)
    rows, bad = launch.table_rows('', table)
    if problems or bad or not (title or '').startswith('# Results: '): return None
    specs = [re.fullmatch(r'- \[([^\]]*)\]\((<[^<>]+>|[^()\s]+)\)', l) for _, l in links]
    if not all(specs) or any(cells[2] not in launch.RESULTS for _, cells in rows): return None
    keys = ('spec', 'measure', 'result', 'data_source', 'evidence')
    return {'specs': [{'title': m.group(1), 'link': m.group(2).strip('<>')} for m in specs],
            'rows': [dict(zip(keys, (c.replace('\\|', '|') for c in cells))) for _, cells in rows]}


# ------------------------------------------------------------------ spec reviews, from Orchestra's run records

def _data_folder(data):
    if data is not None: return pathlib.Path(data)
    hub = os.environ.get('CLAUDE_HUB_DIR') or os.path.join(
        os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'), 'hub')
    found = _record(pathlib.Path(hub) / 'engine.json')
    folder = (found or {}).get('data')
    return pathlib.Path(folder) if isinstance(folder, str) and os.path.isabs(folder) else None


def _record(path, base=None):
    """The JSON object in a file of Orchestra's, or None. With `base`, a link that leads out of it is refused."""
    try:
        real = path.resolve()
        if base is not None and not real.is_relative_to(base): return None
        if not real.is_file(): return None
        with open(real, 'rb') as f: raw = f.read(MAX_RECORD_BYTES + 1)
        if len(raw) > MAX_RECORD_BYTES: return None
        value = json.loads(raw.decode('utf-8'))
    except (OSError, RuntimeError, ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _str(value): return value if isinstance(value, str) else ''


def _reviewed_file(state, inp):
    """The real path of the spec a run was about, or ''."""
    result = state.get('result') if isinstance(state.get('result'), dict) else {}
    spec, root = _str(inp.get('spec')) or _str(result.get('spec')), _str(inp.get('root')) or _str(state.get('project'))
    if spec and not os.path.isabs(spec):
        spec = os.path.join(root, spec) if os.path.isabs(root) else _str(result.get('spec'))
    if not os.path.isabs(spec): return ''
    try:
        return str(pathlib.Path(spec).resolve())
    except (OSError, RuntimeError, ValueError):
        return ''


def _review(state='not-reviewed', label='Not reviewed', **more):
    return {'state': state, 'label': label, 'counts': None, 'findings': [], 'started': '', 'finished': '', 'reason': '',
            'run_id': '', **more}


def _review_of(run_id, state):
    """The review a challenge run's record gives. Only a pass with a sound findings list is a finished one."""
    when = {'started': _str(state.get('started')), 'finished': _str(state.get('finished')), 'run_id': run_id}
    status, result = state.get('status'), state.get('result')
    found = result.get('findings') if isinstance(result, dict) else None
    if status == 'running': return _review('running', 'Did not finish (running)', **when)
    if status == 'pass' and isinstance(found, list):
        if len(found) <= MAX_FINDINGS and all(isinstance(f, dict) and f.get('level') in compass.LEVELS for f in found):
            findings = [{**{k: _str(f.get(k)) for k in FINDING_KEYS},
                         'line': f['line'] if type(f.get('line')) is int else None,
                         'needs_decision': f.get('needs_decision') is True} for f in found]
            findings.sort(key=lambda f: compass.LEVELS.index(f['level']))
            counts = {lv: sum(f['level'] == lv for f in findings) for lv in compass.LEVELS}
            label = ', '.join(f'{n} {lv}' for lv, n in counts.items() if n) or 'No findings'
            return _review('reviewed', label, counts=counts, findings=findings, **when)
        return _review('unfinished', 'Did not finish', reason='its findings cannot be read', **when)
    reason = _str(state.get('error'))[:500] or 'the run has no findings list'
    return _review('unfinished', 'Did not finish', reason=reason, **when)


def _reviews(data):
    """({real spec path: its last review}, {"available", "note"})."""
    missing = lambda note: ({}, {'available': False, 'note': note})
    folder = _data_folder(data)
    if folder is None: return missing("Orchestra's data folder was not found, so no review can be shown")
    try:
        base = (folder / 'runs').resolve()
        if not base.is_dir(): return missing('Orchestra has no run records yet')
        runs = []
        with os.scandir(base) as entries:
            for e in entries:
                try:
                    if e.is_dir(): runs.append((e.stat().st_mtime, e.name))
                except OSError:
                    continue
    except (OSError, RuntimeError):
        return missing("Orchestra's run records cannot be read")
    latest, unreadable = {}, 0
    for mtime, name in sorted(runs, reverse=True)[:MAX_RUNS]:
        state, inp = _record(base / name / 'state.json', base), _record(base / name / 'input.json', base) or {}
        if state is None:
            unreadable += 1
            spec = _reviewed_file({}, inp)
            if not spec: continue
            started = datetime.datetime.fromtimestamp(mtime, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            review = _review('unfinished', 'Did not finish', reason="the run's record cannot be read",
                             started=started, run_id=name)
        elif state.get('pack') != PACK: continue
        else:
            spec, review = _reviewed_file(state, inp), _review_of(name, state)
            if not spec: continue
        # the newest run counts; of two started in the same second, the one that did not finish
        key = (review['started'], review['state'] != 'reviewed')
        if spec not in latest or key > latest[spec][0]: latest[spec] = (key, review)
    note = f'{unreadable} run records cannot be read' if unreadable else None
    return {spec: review for spec, (_, review) in latest.items()}, {'available': True, 'note': note}


# ------------------------------------------------------------------ the views

def _project(root, queue):
    """(real root, docs paths or None, queue folder or '', problems)."""
    problems = []
    try:
        root = pathlib.Path(root).resolve()
        if not root.is_dir(): return root, None, '', [f'{root}: not a folder']
        for rel in (compass.COMPASS_CONFIG, compass.ATLAS_CONFIG):
            real, why = _locate(root, rel)
            if why is None and real.is_file() and real.stat().st_size > MAX_BYTES: why = 'is too large'
            if why: return root, None, '', [f'{rel}: {why}']
        docs = compass.resolve(root)
        if queue is None: queue = compass.queue_dir(root)
    except (OSError, RuntimeError, ValueError, RecursionError) as e:
        return root, None, '', [str(e)]
    if queue:
        queue = posixpath.normpath(queue)
        _, why = _locate(root, posixpath.join(queue, 'releases.md'))
        if why: problems.append(f'{queue}: {why}'); queue = ''
    # as compass.roadmap_write, for a queue that was passed in
    if queue and docs['roadmap_write'] and not (root / docs['roadmap']).is_file(): docs['roadmap_write'] = ''
    return root, docs, queue, problems


def _specs(root, docs, reviews, problems):
    rows, texts = [], {}
    for name in _names(root, docs['specs'], problems):
        ident = name[:-3]
        row, text = _file(root, posixpath.join(docs['specs'], name))
        review = reviews.get(str(_locate(root, row['path'])[0]), _review())   # a refused path has no real one
        rows.append({'id': ident, 'title': _title(text, ident), **row, 'review': review})
        texts[ident] = text
    return rows, texts


def _research_rows(root, docs, problems):
    rows, texts = [], {}
    for name in _names(root, docs['research'], problems):
        if name.endswith('.sources.md') or name.startswith('feedback-'): continue
        ident = name[:-3]
        row, text = _file(root, posixpath.join(docs['research'], name))
        parsed = None if text is None else _research(text)
        date = re.search(r'(?m)^Date: (\d{4}-\d{2}-\d{2})', text or '')
        rows.append({'id': ident, 'title': _title(text, ident), 'date': date.group(1) if date else '',
                     'claims': None if parsed is None else len(parsed['claims']), **row, 'parsed': parsed})
        texts[ident] = text
    return rows, texts


def _digest_order(name):
    m = re.fullmatch(r'feedback-(\d{4}-\d{2}-\d{2})(?:-(\d+))?\.md', name)
    return (m.group(1), int(m.group(2) or 1), name) if m else ('', 0, name)


def _digest_rows(root, docs, problems):
    rows, texts = [], {}
    names = [n for n in _names(root, docs['research'], problems)
             if n.startswith('feedback-') and not n.endswith('.sources.md')]
    for name in sorted(names, key=_digest_order, reverse=True):
        ident = name[:-3]
        row, text = _file(root, posixpath.join(docs['research'], name))
        parsed = None if text is None else _digest(text)
        rows.append({'id': ident, 'title': _title(text, ident), 'date': _digest_order(name)[0], **row, 'parsed': parsed})
        texts[ident] = text
    return rows, texts


def _single(root, rel, parse):
    """A strategy, priorities or roadmap file: it may not be there."""
    text, err = _read(root, rel) if rel else (None, None)
    return {'path': rel, 'exists': text is not None or err is not None, 'error': err,
            'parsed': None if text is None or parse is None else parse(text), 'text': text}


def _strategy_view(root, docs, queue):
    out = {}
    for key, parse in (('strategy', _strategy), ('priorities', _priorities)):
        out[key] = _single(root, docs[key], parse)
        out[key]['status'], out[key]['status_kind'] = _status(out[key]['text'])
    roadmap = _single(root, docs['roadmap'], None)
    releases = posixpath.basename(docs['roadmap']).lower() == 'releases.md'
    from_queue = not docs['roadmap_write'] and (releases or (bool(queue) and not roadmap['exists']))
    roadmap['written_by_compass'] = bool(docs['roadmap_write'])
    roadmap['from_queue'] = from_queue
    roadmap['note'] = "The queue's releases.md is the roadmap, so Compass writes none." if from_queue else None
    out['roadmap'] = roadmap
    return out


def _slug(title):
    """launch.slug, giving '' instead of ending the program."""
    out = re.sub(r'[^a-z0-9.]+', '-', title.lower()).strip('-')
    return out if out.strip('.') else ''


def _release_rows(root, docs, queue, problems):
    notes = set(_names(root, docs['launch'], problems))
    results = set(_names(root, docs['results'], problems))
    titles = {}
    if queue:
        text, err = _read(root, posixpath.join(queue, 'releases.md'))
        if err: problems.append(err)
        for title in re.findall(r'(?m)^##[ \t]+(.+?)[ \t]*$', text or ''):
            if _slug(title): titles.setdefault(_slug(title), title)
    loose = {n[:-3].removesuffix('-announcement') for n in notes} | {n[:-3] for n in results}
    rows, files = [], {}
    for ident in [*titles, *sorted(loose - set(titles))]:
        wanted = {'notes': (docs['launch'], f'{ident}.md', notes, _draft),
                  'announcement': (docs['launch'], f'{ident}-announcement.md', notes, _draft),
                  'results': (docs['results'], f'{ident}.md', results, _results)}
        found = {}
        for key, (folder, name, there, parse) in wanted.items():
            if name not in there: continue
            row, text = _file(root, posixpath.join(folder, name))
            found[key] = {**row, 'parsed': None if text is None else parse(text), 'text': text}
            if key != 'results':
                status = _status(text)[0]
                found[key].update(status=status, draft=status == launch.DRAFT[len('Status:'):].strip())
        if not found: continue
        head = re.match(r'# Results: (.+)', (found.get('results') or {}).get('text') or '')
        title = titles.get(ident) or (head.group(1).strip() if head else ident)
        parsed = (found.get('results') or {}).get('parsed')
        counts = {r: sum(row['result'] == r for row in parsed['rows']) for r in launch.RESULTS} if parsed else None
        rows.append({'id': ident, 'title': title, 'in_queue': ident in titles,
                     'missing': [k for k in wanted if k not in found], 'counts': counts,
                     'errors': [f['error'] for f in found.values() if f['error']]})
        files[ident] = {k: found.get(k) for k in wanted}
    return rows, files


def listing(root, data=None, queue=None):
    """Every view's rows (see the module's docstring)."""
    root, docs, queue, problems = _project(root, queue)
    out = {'project': str(root), 'problems': problems, 'paths': docs or {}, 'reviews': {'available': False, 'note': None},
           'specs': [], 'research': [], 'feedback': [], 'strategy': None, 'launch': {'queue': bool(queue), 'releases': []}}
    if docs is None: return out
    reviews, out['reviews'] = _reviews(data)
    out['specs'] = _specs(root, docs, reviews, problems)[0]
    out['research'] = _research_rows(root, docs, problems)[0]
    out['feedback'] = _digest_rows(root, docs, problems)[0]
    out['strategy'] = _strategy_view(root, docs, queue)
    out['launch']['releases'] = _release_rows(root, docs, queue, problems)[0]
    out['problems'] = list(dict.fromkeys(problems))   # research and feedback share a folder
    return out


def item(root, kind, ident, data=None, queue=None):
    """One opened row: the row, with "text" (and for a release its three files). None when it is not listed."""
    if kind not in KINDS: return None
    root, docs, queue, problems = _project(root, queue)
    if docs is None: return None
    if kind == 'spec':
        rows, texts = _specs(root, docs, _reviews(data)[0], problems)
    elif kind == 'research':
        rows, texts = _research_rows(root, docs, problems)
    elif kind == 'feedback':
        rows, texts = _digest_rows(root, docs, problems)
    else:
        rows, texts = _release_rows(root, docs, queue, problems)
    row = next((r for r in rows if r['id'] == ident), None)
    if row is None: return None
    if kind == 'release': return {**row, **texts[ident]}
    out = {**row, 'text': texts[ident]}
    if kind == 'research':
        out['sources_log'] = _sources_log(root, posixpath.join(docs['research'], f'{ident}.sources.md'))
    return out
