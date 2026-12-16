"""The queue subcommands: next, init, new. They work on a `files` queue only; with a github or
jira source the queue belongs to the tracker and they stop saying so.

Load this module by path (atlas.py does), not as `import queue`: that name is also the standard library's.
"""
import datetime, json, os, pathlib, re, sys

import backlog, gate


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
    T = backlog.load(queue_dir(args))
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
        if r['state'] != 'shipped':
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


def run(args):
    return {'next': next_, 'init': init, 'new': new}[args.action](args)
