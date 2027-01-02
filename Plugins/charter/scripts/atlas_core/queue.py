"""The queue subcommands: next, init, new, priorities, apply-priorities. They work on a `files` queue only; with a github
or jira source the queue belongs to the tracker and they stop saying so.

Load this module by path (atlas.py does), not as `import queue`: that name is also the standard library's.
"""
import contextlib, datetime, hashlib, json, os, pathlib, re, signal, stat, sys, unicodedata

import backlog, gate

PRIORITIES_FILE = 'docs/product/priorities.md'
NOTHING_TO_ORDER = 'No open tickets to order.'


def queue_dir(args):
    """The queue folder the config names, or a stop with the reason."""
    cfg = gate.load_config(args.config)
    src = cfg.get('source') or {}
    kind = src.get('kind') or 'files'
    if kind != 'files':
        sys.exit(f'queue: the queue belongs to the tracker (source kind "{kind}"); this command reads and writes ticket files only')
    if not src.get('dir'):
        sys.exit('queue reads a queue of ticket files: the config needs "source": {"kind": "files", "dir": "<queue folder>"}')
    return os.path.join(str(pathlib.Path(args.root).resolve()), src['dir'])


def next_(args):
    qdir = queue_dir(args)
    T = backlog.drop_cancelled_releases(backlog.load(qdir), qdir)
    ready = sorted((t for t in T.values() if backlog.is_ready(t, T)), key=backlog.order_key)
    if not ready:
        print('nothing ready')
    for t in ready:
        print(f"#{t['number']} {t['priority']} {t['release']} {t['title']}")
    return 0


def init(args):
    qdir = queue_dir(args)
    if os.path.lexists(qdir) and not os.path.isdir(qdir):
        sys.exit(f'{qdir}: exists and is not a folder; nothing written')
    for name in ('releases.md', 'tickets'):
        if os.path.lexists(os.path.join(qdir, name)):
            sys.exit(f'{os.path.join(qdir, name)}: exists; a queue is already there, nothing written')
    os.makedirs(os.path.join(qdir, 'tickets'))
    with open(os.path.join(qdir, 'releases.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Releases\n')
    print(f'wrote an empty queue in {qdir}')
    return 0


def default_release(qdir):
    try:
        rows = backlog.read_releases(qdir)[0]
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f'releases.md: cannot be read: {e}')
    for r in rows:
        if r['state'] not in ('shipped', 'cancelled'):
            return r['title']
    sys.exit('no release to put the ticket in: add one to releases.md or pass --release')


def new(args):
    qdir = queue_dir(args)
    tdir = os.path.join(qdir, 'tickets')
    try:
        names = os.listdir(tdir)
    except OSError as e:
        sys.exit(f'tickets: cannot be read: {e}; run queue init first')
    top = max([int(f[:-3]) for f in names if re.fullmatch(r'[1-9][0-9]*\.md', f)] or [0])
    n = top + 1
    release = args.release or default_release(qdir)
    values = {'title': args.title, 'type': args.type, 'priority': args.priority, 'release': release}
    bad = []
    for k, v in values.items():
        try:
            backlog.PARSERS[k][0](json.dumps(v, ensure_ascii=False) if k == 'title' else v)
        except ValueError as e:
            bad.append(f'{k}: {e}')
    if bad:
        sys.exit('refused, nothing written: ' + '; '.join(bad))
    body = ''
    if args.body_file:
        try:
            body = pathlib.Path(args.body_file).read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as e:
            sys.exit(f'{args.body_file}: cannot be read: {e}')
        if body and not body.endswith('\n'): body += '\n'
    row = {'number': n, 'title': json.dumps(args.title, ensure_ascii=False), 'type': args.type, 'priority': args.priority,
           'release': release, 'state': 'open', 'flags': '[]', 'blocked_by': '[]', 'parent': '',
           'created': datetime.date.today().isoformat(), 'closed': ''}
    text = '---\n' + ''.join(f'{k}: {row[k]}\n' for k in backlog.FIELDS) + '---\n\n' + body
    before = set(backlog.scan(qdir)[1])
    path = os.path.join(tdir, f'{n}.md')
    try:
        with open(path, 'x', encoding='utf-8') as fh:
            fh.write(text)
    except OSError as e:
        sys.exit(f'{path}: cannot be written: {e}')
    new_problems = [p for p in backlog.scan(qdir)[1] if p not in before]
    if new_problems:
        os.remove(path)
        sys.exit('refused, nothing written: ' + '; '.join(new_problems))
    print(path)
    return 0


def clean(text):
    """Text from a file as one printable line of at most 200 characters: no control or format characters."""
    return ''.join(c for c in text if unicodedata.category(c)[0] != 'C' and unicodedata.category(c) not in ('Zl', 'Zp'))[:200]


def priorities_path(args, root):
    """The priorities file: --file, else docs.priorities of .claude/compass/compass.json, else the default. It must be
    inside the project root."""
    name = args.file
    if not name:
        try:
            name = json.loads((root / '.claude/compass/compass.json').read_text(encoding='utf-8'))['docs']['priorities']
        except (OSError, ValueError, KeyError, TypeError):
            name = None
        if not (isinstance(name, str) and name):
            name = PRIORITIES_FILE
    path = (root / name).resolve()
    if root not in path.parents:
        sys.exit(f'refused, nothing written: {clean(name)}: not inside the project root')
    return path


def table_cells(line):
    """The stripped cells of a `| a | b |` line, or None when it does not start and end with a `|`."""
    parts = re.split(r'(?<!\\)\|', line)
    if len(parts) < 3 or parts[0] or parts[-1]:
        return None
    return [c.strip() for c in parts[1:-1]]


def parse_priorities(text):
    """(status line, rows, problems) of a priorities file. A row is (line number, ticket number, priority, release,
    reason); priority and release are None for `-`. Only the shape is checked here, not the queue."""
    lines = [l.strip() for l in re.split(r'\r\n|\r|\n', text)]
    status = next((l for l in lines if l.startswith('Status:')), 'Status: none given')
    head = next((i for i, l in enumerate(lines) if (table_cells(l) or [])[:3] == ['Ticket', 'Priority', 'Release']), None)
    rows, probs, end = [], [], 0
    if head is None:
        if NOTHING_TO_ORDER not in lines:
            probs.append(f'no table with the columns Ticket, Priority, Release, and no "{NOTHING_TO_ORDER}" line')
    else:
        header = table_cells(lines[head])
        why = header.index('Reason') if 'Reason' in header else None
        end = head + 1
        if end < len(lines) and re.fullmatch(r'\|(?:\s*:?-+:?\s*\|)+', lines[end]):
            end += 1
        else:
            probs.append(f'line {end + 1}: no "| --- |" line under the table header')
        while end < len(lines) and lines[end].startswith('|'):
            where, cells = f'line {end + 1}', table_cells(lines[end])
            end += 1
            # a different count means a missing cell or a bare "|" inside one, which would shift the columns
            if cells is None or len(cells) != len(header):
                probs.append(f'{where}: a row has {len(header)} cells between "|"'); continue
            ticket, priority, release = cells[:3]
            m = re.fullmatch(r'#([0-9]+)', ticket)
            if not m:
                probs.append(f'{where}: the ticket is "#<number>", not {clean(ticket)!r}'); continue
            if priority != '-' and priority not in backlog.PRIORITIES:
                probs.append(f'{where}: priority {clean(priority)!r} is not p1, p2, p3 or -')
            if '|' in release:
                probs.append(f'{where}: a release title with "|" cannot be written in the table')
            reason = cells[why].replace('\\|', '|') if why is not None else ''
            rows.append((where, int(m.group(1)), None if priority == '-' else priority,
                         None if release == '-' else release, reason))
    # a row that is not part of the table would be left out without a word
    probs += [f'line {i + 1}: a table row outside the table' for i, l in enumerate(lines)
              if (head is None or not head <= i < end) and re.match(r'\||#[0-9]+\s*\|', l)]
    return status, rows, probs


def token_of(parts):
    """sha256 over (name, bytes) pairs, each length-prefixed so that no two lists run together the same way."""
    h = hashlib.sha256()
    for name, data in parts:
        for piece in (name.encode('utf-8'), data):
            h.update(len(piece).to_bytes(8, 'big') + piece)
    return h.hexdigest()


def read_priorities(args):
    """Everything both priorities commands check, or a stop with one line per problem. Returns the queue folder, the
    status line, the rows with old and new values, the token, and the bytes of each file the token covers."""
    qdir = queue_dir(args)
    path = priorities_path(args, pathlib.Path(args.root).resolve())
    originals = {}

    def read(p):
        if not os.path.isfile(p):
            raise OSError('not a file')
        with open(p, 'rb') as fh:
            originals[str(p)] = fh.read()
        return originals[str(p)]

    try:
        data = read(path)
        text = data.decode('utf-8-sig')
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f'refused, nothing written: {path}: cannot be read: {e}')
    status, rows, probs = parse_priorities(text)
    parts = [('priorities', data)]
    releases_md = os.path.join(qdir, 'releases.md')
    try:
        parts.append(('releases.md', read(releases_md)))
    except OSError:
        pass   # the queue check below says so
    ticket_path = lambda n: os.path.join(qdir, 'tickets', f'{n}.md')
    for n in sorted({r[1] for r in rows}):
        try:
            parts.append((f'tickets/{n}.md', read(ticket_path(n))))
        except OSError:
            pass   # reported below as missing or unreadable
    T, queue_probs = backlog.scan(qdir)
    probs += [clean(p) for p in queue_probs]
    titles = {r['title'] for r in backlog.releases(qdir)}
    out, seen = [], set()
    for where, n, priority, release, reason in rows:
        if n in seen:
            probs.append(f'{where}: #{n} is listed twice'); continue
        seen.add(n)
        if release is not None and '|' not in release and release not in titles:
            probs.append(f'{where}: release {clean(release)!r} is not a "## <title>" of releases.md')
        t = T.get(n)
        if t is None:
            what = 'cannot be read' if os.path.lexists(ticket_path(n)) else 'does not exist'
            probs.append(f'{where}: ticket #{n} {what}'); continue
        if t['state'] != 'open':
            probs.append(f"{where}: ticket #{n} is not open (state: {clean(t['state'])})")
        if os.path.islink(ticket_path(n)):
            probs.append(f'{where}: tickets/{n}.md is a symbolic link')
        change = {k: v for k, v in (('priority', priority), ('release', release)) if v is not None and v != t[k]}
        out.append({'number': n, 'path': ticket_path(n), 'ticket': t, 'change': change, 'reason': reason})
    if probs:
        sys.exit('\n'.join(['refused, nothing written:'] + probs))
    return qdir, status, out, token_of(parts), originals


def priorities(args):
    """Show what apply-priorities would change. Writes nothing."""
    _, status, rows, token, _ = read_priorities(args)
    print(clean(status))
    for r in rows:
        t = r['ticket']
        fields = ', '.join(f"{k} {clean(t[k])} -> {clean(r['change'][k])}" if k in r['change'] else f'{k} unchanged'
                           for k in ('priority', 'release'))
        print(f"#{r['number']} {clean(t['title'])}: {fields}; reason: {clean(r['reason'])}")
    k = sum(1 for r in rows if r['change'])
    print(f'{k} of {len(rows)} tickets change.')
    if k:
        print(f'token: {token}')
    return 0


def with_values(data, change):
    """The bytes of a ticket file with new values on the named front-matter lines, every other byte as it was."""
    pieces = re.split(r'(\r\n|\r|\n)', data.decode('utf-8'))   # lines at even places, their ends at odd ones
    done = set()
    for i in range(2, len(pieces), 2):
        if pieces[i] == '---':
            break
        key, colon, value = pieces[i].partition(':')
        k = key.strip()
        if colon and k in change:
            pieces[i] = key + colon + value.replace(value.strip(), change[k], 1)
            done.add(k)
    if done != set(change):
        sys.exit('refused, nothing written: a header line to change was not found')
    return ''.join(pieces).encode('utf-8')


class Stopped(BaseException):
    """SIGTERM while files are being replaced; a BaseException so that no `except Exception` swallows it."""


def _stop(signum, frame):
    raise Stopped


@contextlib.contextmanager
def signals(handlers):
    """Set signal handlers for the block and put the old ones back. Outside the main thread there is nothing to set."""
    old = {}
    try:
        for s, h in handlers.items():
            with contextlib.suppress(ValueError):
                old[s] = signal.signal(s, h)
        yield
    finally:
        for s, h in old.items():
            signal.signal(s, h if h is not None else signal.SIG_DFL)


def temp_path(path):
    # not *.md, so the queue check never takes it for a ticket
    return os.path.join(os.path.dirname(path), f'.{os.path.basename(path)}.{os.getpid()}.tmp')


def write_temp(path, data):
    """Write data beside path, with path's permissions, ready to replace it."""
    tmp = temp_path(path)
    with open(tmp, 'wb') as fh:
        fh.write(data)
    os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
    return tmp


def restore(path, data):
    """Put data back into path; write in place when replacing it fails."""
    with open(path, 'rb') as fh:
        if fh.read() == data:
            return
    try:
        os.replace(write_temp(path, data), path)
    except OSError:
        with open(path, 'wb') as fh:
            fh.write(data)


def replace_all(qdir, new, originals):
    """Replace every file of `new` (path: bytes), then check the queue: all of them change, or none does. A file that
    cannot be put back is named in the stop."""
    attempted, probs = [], []
    with signals({signal.SIGTERM: _stop}):
        try:
            for path, data in new.items():
                write_temp(path, data)
            for path, data in originals.items():
                with open(path, 'rb') as fh:
                    if fh.read() != data:
                        sys.exit(f'refused, nothing written: {path}: changed while applying')
            for path in new:
                attempted.append(path)   # before the call: an interrupt can arrive after the file was replaced
                os.replace(temp_path(path), path)
            probs = backlog.scan(qdir)[1]   # the queue had no problem before, so each one is new
            if probs:
                raise ValueError('the queue check found new problems')
        except BaseException as e:
            failed = []
            with signals({signal.SIGINT: signal.SIG_IGN, signal.SIGTERM: signal.SIG_IGN}):
                for path in attempted:
                    try:
                        restore(path, originals[path])
                    except OSError as err:
                        failed.append(f'{path} ({err})')
            state = 'every file restored'
            if failed:
                state = 'NOT every file restored, check by hand: ' + ', '.join(failed)
            if probs:
                sys.exit('\n'.join([f'refused, {state}:'] + [clean(p) for p in probs]))
            if isinstance(e, Stopped):
                sys.exit(f'stopped by SIGTERM; {state}')
            if isinstance(e, Exception):
                sys.exit(f'failed, {state}: {e}')
            if failed:
                print(state, file=sys.stderr)
            raise
        finally:
            for path in new:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(temp_path(path))


def apply_priorities(args):
    """Write the priority and release values that `queue priorities` showed, if nothing changed since."""
    qdir, _, rows, token, originals = read_priorities(args)
    if args.token != token:
        sys.exit('refused, nothing written: the token does not match; the priorities file, releases.md or a ticket has '
                 'changed since the list was shown: run queue priorities again')
    changed = [r for r in rows if r['change']]
    replace_all(qdir, {r['path']: with_values(originals[r['path']], r['change']) for r in changed}, originals)
    print('changed: ' + (', '.join(f"#{r['number']}" for r in changed) or 'none'))
    print('0 problems')
    return 0


def run(args):
    return {'next': next_, 'init': init, 'new': new, 'priorities': priorities,
            'apply-priorities': apply_priorities}[args.action](args)
