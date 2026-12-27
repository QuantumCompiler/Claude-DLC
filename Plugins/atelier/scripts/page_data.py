"""What Atelier's own page shows for one project, as JSON-able data (standard library only). Read only: it writes
nothing, runs nothing (no git, no Orchestra script) and reaches no network.

    listing(root, data=None, queue=None)               every view's rows
    item(root, kind, ident, data=None, queue=None)     one opened row; None when `ident` is not a listed one
                                                       kind: "design", "flow", "usability", "ui-review" or "drift"

`ident` is the "id" of a row of `listing`: it is only compared with the ids listed here, never used as a path. `data`
(Orchestra's data folder, else read from <hub>/engine.json) and `queue` (the queue's folder relative to root, else
read from the project's atlas config) are for the server, the preview and tests, never for a request.

listing() returns {"project", "problems": [str], "records": {"available", "complete", "note"}, "designs": [...],
"flows": [...], "usability": [...], "ui_reviews": {"note", "runs": [...]}, "drift": [...] (newest first)}.

A design row's "choice" is {"state", "label", "letter", "name", "why", "run_id"}. "state" is "waiting" (a flow asks for
it; "run_id" is that run), "chosen" (from the ticket's `**Chosen:**` and `Why:` lines only; kept in "letter" also while
a new flow waits), "no-screens", "not-chosen" or "unknown" (it cannot be told whether a flow is waiting, or the ticket
cannot be read). "recordable" is whether `mockup.py record` would take a letter: a ticket, two directions, each a file.

A review's "result" is {"state", "label", "counts", "findings", "started", "reason", "run_id"}. Only "reviewed" has
counts: "running", "unfinished" and "unknown" are never a pass. A drift report's "state" is "clean", "findings",
"partial", "nothing" or "unreadable"; only "clean" is clean.
"""
import datetime, json, os, pathlib, posixpath, re, sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import docs, mockup, safe_mockup  # noqa: E402  (only their pure readers are called: nothing that runs git or writes)

MAX_BYTES = 300_000            # one project file
MAX_RECORD_BYTES = 4_000_000   # one run record
MAX_FILES = 200                # files listed in one folder
MAX_TICKETS = 2000
MAX_RUNS = 2000                # run records looked at in each folder, the newest first
MAX_FINDINGS = 500
LEVELS = ('critical', 'medium', 'low')
FINDING_KEYS = ('level', 'title', 'file', 'blurb', 'fix')
DESIGN, FLOWS, REVIEWS, DRIFT = 'docs/design', 'docs/design/flows', 'docs/design/reviews', 'docs/design/drift'
ATLAS = '.claude/charter/atlas.json'
ASKS = 'Which direction should this screen take?'   # as mockup.show asks
GATE_NOTE = 'Reviews run as a gate inside a build may not be listed here.'
KINDS = ('design', 'flow', 'usability', 'ui-review', 'drift')


# ------------------------------------------------------------------ reading the project

def _locate(root, rel):
    """(the real path of the project path `rel`, None), or (None, why it is refused)."""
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
    except UnicodeDecodeError:
        return None, f'{rel}: cannot be read: not UTF-8 text'
    except OSError as e:
        return None, f'{rel}: cannot be read: {e.strerror}'


def _listed(root, rel):
    """(text or None, error or None) of a file that was listed, so it must be there."""
    text, err = _read(root, rel)
    if text is None and err is None: err = f'{rel}: cannot be read: it is not there'
    return text, err


def _names(root, folder, problems, keep, cap=MAX_FILES):
    """The names in `folder` that `keep(entry)` takes, sorted; [] when the folder is missing or refused."""
    real, why = _locate(root, folder)
    if why:
        problems.append(f'{folder}: {why}')
        return []
    try:
        if not real.exists(): return []
        with os.scandir(real) as entries:
            names = sorted((e.name for e in entries if not e.name.startswith('.') and keep(e)), key=_natural)
    except OSError as e:
        problems.append(f'{folder}: cannot be read: {e.strerror}')
        return []
    if len(names) > cap: problems.append(f'{folder}: {len(names) - cap} more are not shown')
    return names[:cap]


def _natural(name):
    return [(0, int(p), '') if p.isdecimal() else (1, 0, p) for p in re.split(r'(\d+)', name) if p]


def _markdown(e): return e.name.endswith('.md') and not e.is_dir()


def _folder(e): return e.is_dir() or e.is_symlink()


def _queue(root, queue, problems):
    """The folders that may hold the ticket files, the first that exists used."""
    if queue is None:
        text, err = _read(root, ATLAS)
        if err: problems.append(err)
        try:
            source = json.loads(text)['source'] if text else {}
            if source.get('kind') in (None, '', 'files'): queue = source.get('dir')
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            if text: queue = None
    if isinstance(queue, str) and queue.strip('/'):
        return posixpath.join(posixpath.normpath(queue.strip('/')), 'tickets')
    for rel in ('docs/queue/tickets', 'tickets'):
        real, why = _locate(root, rel)
        if why is None and real.is_dir(): return rel
    return 'docs/queue/tickets'


# ------------------------------------------------------------------ Orchestra's run records

def _data_folder(data):
    if data is not None: return pathlib.Path(data)
    hub = os.environ.get('CLAUDE_HUB_DIR') or os.path.join(
        os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'), 'hub')
    folder = (_record(pathlib.Path(hub) / 'engine.json') or {}).get('data')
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


def _absent(path):
    """Whether there is nothing at `path`. A link, or a file that cannot be looked at, is something."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


def _run_folders(folder):
    """(the real folder, [(mtime, name)] newest first), or (None, None) when it cannot be read. Missing is empty."""
    try:
        base = folder.resolve()
        if not base.exists(): return base, []
        runs = []
        with os.scandir(base) as entries:
            for e in entries:
                if e.is_dir(): runs.append((e.stat().st_mtime, e.name))
    except (OSError, RuntimeError):
        return None, None
    return base, sorted(runs, reverse=True)[:MAX_RUNS]


def _str(value): return value if isinstance(value, str) else ''


def _dict(value): return value if isinstance(value, dict) else {}


def _same(root, path):
    try:
        return bool(path) and os.path.isabs(path) and pathlib.Path(path).resolve() == root
    except (OSError, RuntimeError, ValueError, TypeError):
        return False


def _waiting(root, folder):
    """({ticket number or name: the newest flow run asking for its choice}, whether every record could be read)."""
    base, runs = _run_folders(folder / 'flows')
    if base is None: return {}, False
    found, complete = {}, True
    for _, name in runs:
        if _absent(base / name / 'state.json'): continue   # no flow record here
        state = _record(base / name / 'state.json', base)
        if state is None or not _str(state.get('status')):
            complete = False
            continue
        if state['status'] != 'paused' or not _same(root, _str(state.get('project'))): continue
        question = _dict(state.get('question'))
        text = _str(question.get('text'))
        if not text:
            complete = False
            continue
        ticket = re.match(r'Ticket ([^\s:]+): ', text)
        if not ticket or ASKS not in text: continue
        key = (_str(state.get('started')), name)
        if ticket.group(1) not in found or key > found[ticket.group(1)]: found[ticket.group(1)] = key
    return {ticket: run for ticket, (_, run) in found.items()}, complete


def _result(state='unknown', label='Cannot be told', **more):
    return {'state': state, 'label': label, 'counts': None, 'findings': [], 'started': '', 'reason': '', 'run_id': '',
            **more}


def _finding(f):
    line = f.get('start_line')
    end = f.get('end_line')
    return {**{k: _str(f.get(k)) for k in FINDING_KEYS}, 'start_line': line if type(line) is int else None,
            'end_line': end if type(end) is int else None}


def _reviewed(findings, **more):
    findings = sorted(findings, key=lambda f: LEVELS.index(f['level']))
    counts = {lv: sum(f['level'] == lv for f in findings) for lv in LEVELS}
    label = ', '.join(f'{n} {lv}' for lv, n in counts.items() if n) or 'No findings'
    return _result('reviewed', label, counts=counts, findings=findings, **more)


def _run_result(run_id, state):
    """What a review run's record gives. Only a pass with a sound findings list is a finished review."""
    when = {'started': _str(state.get('started')), 'run_id': run_id}
    status, found = state.get('status'), _dict(state.get('result')).get('findings')
    if status == 'running': return _result('running', 'Did not finish (running)', **when)
    if status == 'pass' and isinstance(found, list):
        if len(found) <= MAX_FINDINGS and all(isinstance(f, dict) and f.get('level') in LEVELS for f in found):
            return _reviewed([_finding(f) for f in found], **when)
        return _result('unfinished', 'Did not finish', reason='its findings cannot be read', **when)
    reason = _str(state.get('error'))[:500] or 'the run has no findings list'
    return _result('unfinished', 'Did not finish', reason=reason, **when)


def _newer(a, b):
    """Whether result `a` counts over `b`: the newer one; of two of the same second, the one that did not finish."""
    return (a['started'], a['state'] != 'reviewed') > (b['started'], b['state'] != 'reviewed')


def _reviews(root, folder):
    """({usability name: its newest run}, [design review runs], whether every record could be attributed)."""
    base, runs = _run_folders(folder / 'runs')
    if base is None: return {}, [], False
    named, ui, complete = {}, [], True
    for mtime, run_id in runs:
        # other things live under runs/ too: a folder with neither file is no run's record
        if _absent(base / run_id / 'state.json') and _absent(base / run_id / 'input.json'): continue
        state = _record(base / run_id / 'state.json', base)
        inp = _record(base / run_id / 'input.json', base)
        pack = _str((state or {}).get('pack'))
        if state is not None and pack not in ('atelier:usability-review', 'atelier:ui-review'): continue
        inp_or = inp or {}
        where = [_str(p) for p in (inp_or.get('repo'), inp_or.get('root'), (state or {}).get('project'))]
        where = [p for p in where if p]
        if where and not any(_same(root, p) for p in where): continue
        if not where or (state is None and inp is None):
            complete = False
            continue
        if state is None:
            if inp_or.get('name') and inp_or.get('files') and inp_or.get('root'): pack = 'atelier:usability-review'
            elif inp_or.get('repo') and inp_or.get('base'): pack = 'atelier:ui-review'
            else: continue
            started = datetime.datetime.fromtimestamp(mtime, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            result = _result('unfinished', 'Did not finish', reason="the run's record cannot be read",
                             started=started, run_id=run_id)
        else:
            result = _run_result(run_id, state)
        if pack == 'atelier:usability-review':
            name = _str(inp_or.get('name'))
            if not docs.NAME.fullmatch(name): complete = False
            elif name not in named or _newer(result, named[name]): named[name] = result
        else:
            number = re.search(r'(?:^|/)tickets/(\d+)\.md$', _str(inp_or.get('ticket')))
            ui.append({'id': run_id, 'ticket': number.group(1) if number else '', 'base': _str(inp_or.get('base')),
                       'result': result})
    ui.sort(key=lambda r: (r['result']['started'], r['id']), reverse=True)
    return named, ui, complete


def _records(root, data):
    """{"waiting", "named", "ui", "flows_ok", "runs_ok", "info"}."""
    folder = _data_folder(data)
    try:
        there = folder is not None and folder.is_dir()
    except OSError:
        there = False
    if not there:
        return {'waiting': {}, 'named': {}, 'ui': [], 'flows_ok': False, 'runs_ok': False,
                'info': {'available': False, 'complete': False, 'note': "Orchestra's run records were not found"}}
    waiting, flows_ok = _waiting(root, folder)
    named, ui, runs_ok = _reviews(root, folder)
    note = None if flows_ok and runs_ok else 'Some run records cannot be read'
    return {'waiting': waiting, 'named': named, 'ui': ui, 'flows_ok': flows_ok, 'runs_ok': runs_ok,
            'info': {'available': True, 'complete': flows_ok and runs_ok, 'note': note}}


# ------------------------------------------------------------------ designs

def _design_section(text):
    """(the text under the one `## Design` heading or None, how many such headings there are)."""
    lines = text.split('\n')
    found = mockup.design_headings(lines)
    if len(found) != 1: return None, len(found)
    a, b = found[0]
    quote = lines[a][:len(lines[a]) - len(lines[a].lstrip('> '))].rstrip()
    body = [l.removeprefix(quote).removeprefix(' ') if quote else l for l in lines[a + 1:b]]
    return '\n'.join(body).strip('\n'), 1


def _chosen(section):
    """(None without a `**Chosen:**` line, else {"letter", "name", "why"}; "letter" is '' when it cannot be read)."""
    lines = [l.lstrip('> ').rstrip() for l in (section or '').split('\n')]
    at = [i for i, l in enumerate(lines) if l.startswith('**Chosen:**')]
    if not at: return None
    i = at[-1]
    m = re.fullmatch(r'\*\*Chosen:\*\*\s*([ABC]),\s*(.*?)(?:\s+\(`[^`]*`\))?', lines[i])
    why = lines[i + 1][5:].strip() if i + 1 < len(lines) and lines[i + 1].startswith('Why: ') else ''
    return {'letter': m.group(1), 'name': m.group(2), 'why': why} if m else {'letter': '', 'name': '', 'why': why}


def _choice(state, label, **more):
    return {'state': state, 'label': label, 'letter': '', 'name': '', 'why': '', 'run_id': '', **more}


def _choice_of(chosen, run_id, no_screens, broken, told):
    if broken: return _choice('unknown', 'Cannot be told: the ticket cannot be read as written')
    kept = chosen if chosen and chosen['letter'] else {}
    if run_id: return _choice('waiting', 'Waiting in a flow', run_id=run_id, **kept)
    if chosen:
        if not kept: return _choice('unknown', 'Cannot be told: the Chosen line cannot be read')
        return _choice('chosen', f'Chosen: {chosen["letter"]}', **kept)
    if no_screens: return _choice('no-screens', 'No screen')
    if not told: return _choice('unknown', 'Cannot tell whether a flow is waiting')
    return _choice('not-chosen', 'Not chosen')


def _directions(root, folder, named):
    """The README's directions and any direction file it does not name."""
    out = []
    for letter in 'ABC':
        rel = f'{folder}/direction-{letter.lower()}.html'
        real, why = _locate(root, rel)
        exists = why is None and real.is_file()
        if letter not in named and not exists and not why: continue
        s = named.get(letter, {})
        out.append({'letter': letter, 'named': letter in named, 'name': s.get('name', ''), 'for': s.get('For', ''),
                    'differs': s.get('Differs', ''), 'path': rel, 'exists': exists,
                    'error': f'{rel}: {why}' if why else None})
    return out


def _design_row(root, records, ident, ticket, folder):
    """(row, what `item` adds)."""
    number = ident if ticket else None
    row = {'id': ident, 'number': number, 'title': ident, 'ticket': ticket, 'folder': folder, 'error': None,
           'directions': [], 'recordable': False, 'flow': ''}
    extra = {'section': None, 'readme': None}
    errors, chosen, no_screens, broken = [], None, False, False
    if ticket:
        text, err = _listed(root, ticket)
        if err:
            errors.append(err)
            broken = True
        else:
            row['title'] = mockup.title_of(_locate(root, ticket)[0])
            extra['section'], count = _design_section(text)
            if count > 1:
                errors.append(f'{ticket}: more than one `## Design` section')
                broken, extra['section'] = True, text
            chosen = _chosen(extra['section'])
            no_screens = count == 1 and mockup.ticket_has_no_screens(_locate(root, ticket)[0])
    if folder:
        readme, err = _read(root, f'{folder}/README.md')
        extra['readme'] = readme
        if err: errors.append(err)
        elif readme is None: errors.append(f'{folder}/README.md: there is none')
        silent = mockup.says_no_screens(readme or '')
        no_screens = no_screens or (silent and not ticket)
        named = mockup.sections(readme or '')
        row['directions'] = _directions(root, folder, named)
        if readme is not None and not named and not silent:
            errors.append(f'{folder}/README.md: does not follow the format')
        if not ticket:
            title = re.search(r'(?m)^# (.+?)\s*$', readme or '')
            row['title'] = title.group(1) if title else ident
        listed = [d for d in row['directions'] if d['named']]
        # record writes into the ticket's one `## Design` section
        designed = extra['section'] is not None and not broken
        row['recordable'] = designed and len(listed) >= 2 and all(d['exists'] for d in listed)
    flow = f'{FLOWS}/ticket-{ident}.md'
    real, why = _locate(root, flow)
    if ticket and why is None and real.is_file(): row['flow'] = f'ticket-{ident}'
    row['choice'] = _choice_of(chosen, records['waiting'].get(ident), no_screens, broken, records['flows_ok'])
    row['error'] = '; '.join(errors) or None
    return row, extra


def _designs(root, queue, records, problems, only=None):
    tickets = _queue(root, queue, problems)
    files = {n[:-3]: f'{tickets}/{n}' for n in _names(root, tickets, problems, _markdown, MAX_TICKETS)
             if re.fullmatch(r'\d+\.md', n)}
    folders = {}
    for name in _names(root, DESIGN, problems, _folder, MAX_TICKETS):
        rel = f'{DESIGN}/{name}'
        real, why = _locate(root, rel)
        if why:
            problems.append(f'{rel}: {why}')
            continue
        readme = _locate(root, f'{rel}/README.md')[0]
        # a README that is refused (None) still lists its folder, so that the row can say so
        if readme is None or readme.is_file() or any(real.glob('direction-*.html')):
            folders[name] = rel
    rows, extras = [], {}
    for ident in sorted({*files, *folders}, key=_natural):
        if only is not None and ident != only: continue
        ticket, folder = files.get(ident), folders.get(ident)
        if not folder:
            text, err = _listed(root, ticket)
            if not err and not mockup.design_headings(text.split('\n')): continue
        row, extras[ident] = _design_row(root, records, ident, ticket, folder)
        rows.append(row)
    return rows, extras


# ------------------------------------------------------------------ flows, reviews, drift

def _flow(name, text):
    """{"sections": [{"heading", "text"}]} of a flows document, or None when it does not follow the format."""
    lines = list(enumerate(text.split('\n'), 1))
    if [l.rstrip() for _, l in lines if l.strip()][:1] != [f'# Flows: {name}']: return None
    found = docs.split(lines, '## ')
    headings = [h for h, _, _ in found]
    sections = [{'heading': h, 'text': '\n'.join(l for _, l in body).strip('\n')} for h, _, body in found]
    silent = any(s['heading'] == 'Screen map' and s['text'].startswith('No screens:') for s in sections)
    needed = [h for h in docs.FLOW_SECTIONS if not (silent and h in ('Journeys', 'States'))]
    if len(set(headings)) != len(headings) or any(h not in headings for h in needed): return None
    return {'sections': sections}


def _usability_file(name, text):
    """{"files", "findings", "rejected"} of a summary as usability.py writes it, or None."""
    head, sep, body = text.partition('\n## Findings\n')
    title, sep2, listed = head.partition('\n## Files reviewed\n')
    if not sep or not sep2 or title.strip() != f'# Usability review: {name}': return None
    files = re.findall(r'(?m)^- `(.+)`$', listed)
    blocks = re.split(r'(?m)^### ', body)
    intro = [l for l in blocks[0].split('\n') if l.strip()]
    counts = re.fullmatch(r'(\d+) critical, (\d+) medium, (\d+) low\.', intro[0]) if intro else None
    if not files or not counts: return None
    rejected, none = 0, False
    for line in intro[1:]:
        m = re.fullmatch(r'Left out as not a finding of a reviewed file and line: (\d+)\.', line)
        if m: rejected = int(m.group(1))
        elif line == 'No findings.': none = True
        else: return None
    findings = []
    for block in blocks[1:]:
        m = re.fullmatch(r'(Critical|Medium|Low): (.+)\n\n`(.+):(\d+)(?:-(\d+))?`\n\n(.+)\n\nFix: (.+)',
                         block.strip('\n'))
        if not m: return None
        level, what, path, start, end, blurb, fix = m.groups()
        findings.append({'level': level.lower(), 'title': what, 'file': path, 'start_line': int(start),
                         'end_line': int(end or start), 'blurb': blurb, 'fix': fix})
    if [sum(f['level'] == lv for f in findings) for lv in LEVELS] != [int(c) for c in counts.groups()]: return None
    if none == bool(findings): return None
    return {'files': files, 'findings': findings, 'rejected': rejected}


def _usability(root, records, problems):
    """(rows, texts): every summary file and every name a run was about."""
    files = {n[:-3] for n in _names(root, REVIEWS, problems, _markdown)}
    rows, texts = [], {}
    for name in sorted(files | set(records['named']), key=_natural):
        path, parsed, text, err = f'{REVIEWS}/{name}.md', None, None, None
        if name in files:
            text, err = _listed(root, path)
            parsed = None if text is None else _usability_file(name, text)
        else:
            path = ''
        run = records['named'].get(name)
        if run and run['state'] != 'reviewed':
            result = run
        elif not records['runs_ok']:
            result = _result(reason='run records cannot be read')
        elif parsed is not None:
            when = {'started': run['started'], 'run_id': run['run_id']} if run else {}
            result = _reviewed(parsed['findings'], **when)
        elif path:
            result = _result(reason='the file cannot be read' if err else 'the file does not follow its format')
        else:
            result = run
        rows.append({'id': name, 'path': path, 'error': err, 'parsed': parsed, 'result': result})
        texts[name] = text
    return rows, texts


def _flows(root, problems):
    rows, texts = [], {}
    for file in _names(root, FLOWS, problems, _markdown):
        name = file[:-3]
        text, err = _listed(root, f'{FLOWS}/{file}')
        rows.append({'id': name, 'path': f'{FLOWS}/{file}', 'error': err,
                     'parsed': None if text is None else _flow(name, text)})
        texts[name] = text
    return rows, texts


def _drift_report(date, text):
    """{"state", "label", "scanned", "counts", "findings", "not_scanned"} of a report as reports.py writes it."""
    bad = {'state': 'unreadable', 'label': 'Cannot be told', 'scanned': None, 'counts': None, 'findings': [],
           'not_scanned': []}
    head, *parts = re.split(r'(?m)^## ', text)
    lines = [l.rstrip() for l in head.split('\n') if l.strip()]
    if len(lines) < 2 or lines[0] != f'# Ink drift: {date}': return bad
    sections = {p.split('\n', 1)[0].strip(): [l for l in p.split('\n')[1:] if l.strip()] for p in parts}
    if set(sections) - {'Findings', 'Not scanned'} or len(sections) != len(parts): return bad
    findings, skipped = [], []
    for line in sections.get('Findings', []):
        m = re.fullmatch(r'- `(.+):(\d+)` (critical|medium|low): (.+?)\. (.+)', line)
        if not m: return bad
        findings.append({'file': m.group(1), 'line': int(m.group(2)), 'level': m.group(3), 'title': m.group(4),
                         'fix': m.group(5)})
    for line in sections.get('Not scanned', []):
        m = re.fullmatch(r'- `(.+?)`: (.+)', line)
        if not m: return bad
        skipped.append({'file': m.group(1), 'why': m.group(2)})
    out = {'findings': findings, 'not_scanned': skipped}
    if lines[1].startswith(('Nothing to scan:', 'Nothing was scanned,')):
        if len(lines) != 2 or findings: return bad
        return {**out, 'state': 'nothing', 'label': 'Nothing was scanned', 'scanned': 0, 'counts': None}
    m = re.fullmatch(r'Files scanned: (\d+)\. Findings: (\d+) critical, (\d+) medium, (\d+) low\.', lines[1])
    if not m: return bad
    counts = dict(zip(LEVELS, map(int, m.groups()[1:])))
    if [sum(f['level'] == lv for f in findings) for lv in LEVELS] != list(counts.values()): return bad
    said = re.fullmatch(r'Files not scanned: (\d+)\. This report does not cover them\.', lines[2]) \
        if len(lines) == 3 else None
    if len(lines) > 2 and not said or (int(said.group(1)) if said else 0) != len(skipped): return bad
    found = ', '.join(f'{n} {lv}' for lv, n in counts.items() if n)
    if skipped:
        state, label = 'partial', f'Partial, {len(skipped)} not scanned: {found or "no findings in the rest"}'
    else:
        state, label = ('findings', found) if findings else ('clean', 'No findings')
    return {**out, 'state': state, 'label': label, 'scanned': int(m.group(1)), 'counts': counts}


def _drift(root, problems):
    rows, texts = [], {}
    names = [n[:-3] for n in _names(root, DRIFT, problems, _markdown, MAX_TICKETS)]
    dated = sorted((n for n in names if re.fullmatch(r'\d{4}-\d{2}-\d{2}', n)), reverse=True)
    for name in [*dated, *(n for n in names if n not in dated)][:MAX_FILES]:
        text, err = _listed(root, f'{DRIFT}/{name}.md')
        report = _drift_report(name, text or '')
        rows.append({'id': name, 'date': name if name in dated else '', 'path': f'{DRIFT}/{name}.md', 'error': err,
                     **report})
        texts[name] = text
    return rows, texts


# ------------------------------------------------------------------ the views

def _project(root):
    try:
        root = pathlib.Path(root).resolve()
        return root, None if root.is_dir() else f'{root}: not a folder'
    except (OSError, RuntimeError, ValueError) as e:
        return pathlib.Path(root), str(e)


def listing(root, data=None, queue=None):
    """Every view's rows (see the module's docstring)."""
    root, why = _project(root)
    out = {'project': str(root), 'problems': [why] if why else [],
           'records': {'available': False, 'complete': False, 'note': None}, 'designs': [], 'flows': [],
           'usability': [], 'ui_reviews': {'note': GATE_NOTE, 'runs': []}, 'drift': []}
    if why: return out
    records, problems = _records(root, data), out['problems']
    out['records'] = records['info']
    out['designs'] = _designs(root, queue, records, problems)[0]
    out['flows'] = _flows(root, problems)[0]
    out['usability'] = _usability(root, records, problems)[0]
    out['ui_reviews']['runs'] = _ui_rows(records)
    out['drift'] = _drift(root, problems)[0]
    out['problems'] = list(dict.fromkeys(problems))
    return out


def _ui_rows(records):
    """A pass is shown as one only when every record could be read."""
    if records['runs_ok']: return records['ui']
    return [{**r, 'result': _result(reason='run records cannot be read', run_id=r['id'])}
            if r['result']['state'] == 'reviewed' else r for r in records['ui']]


def _html(root, direction, sheets):
    """The direction's file as one self-contained text, for a frame with an empty sandbox: its styles put into it,
    then written anew by safe_mockup so that it runs, loads and opens nothing."""
    if not direction['exists']:
        return {**direction, 'html': None}
    text, err = _listed(root, direction['path'])
    shown = None
    if text is not None:
        try:
            shown = safe_mockup.safe(mockup.standalone(text, sheets))
        except ValueError as e:
            err = f"{direction['path']}: {e}"
    return {**direction, 'html': shown, 'error': err}


def item(root, kind, ident, data=None, queue=None):
    """One opened row, with "text" (a design: "section", "readme" and each direction's "html"). None when not listed."""
    root, why = _project(root)
    if why or kind not in KINDS: return None
    records, problems = _records(root, data), []
    if kind == 'ui-review':
        return next((r for r in _ui_rows(records) if r['id'] == ident), None)
    if kind == 'design':
        rows, extras = _designs(root, queue, records, problems, only=ident)
    elif kind == 'flow':
        rows, extras = _flows(root, problems)
    elif kind == 'usability':
        rows, extras = _usability(root, records, problems)
    else:
        rows, extras = _drift(root, problems)
    row = next((r for r in rows if r['id'] == ident), None)
    if row is None: return None
    if kind != 'design': return {**row, 'text': extras[ident]}
    try:
        sheets = mockup.vendor_files() if row['directions'] else {}
        directions = [_html(root, d, sheets) for d in row['directions']]
    except (OSError, UnicodeError, mockup.Refused) as e:
        directions = [{**d, 'html': None, 'error': f"the plugin's styles cannot be read: {e}"} for d in row['directions']]
    return {**row, **extras[ident], 'directions': directions}
