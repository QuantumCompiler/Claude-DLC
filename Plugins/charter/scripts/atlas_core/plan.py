"""What to publish, and what was published: plan, published and status. Standard library only; no network.

plan       compares the built folder's files with the artifact's file list and prints what to send, in batches
           that each fit one publish call, and what to remove.
published  records what went out, in the plugin's data folder.
status     compares the sources with that record: current, stale, or never published.
"""
import datetime, hashlib, json, os, pathlib, re, sys

import gate, library, project_key, sources

MAX_FILES = 256                 # one publish call: files
MAX_BYTES = 64 * 1024 * 1024    # one publish call: bytes in all
MAX_FILE = 32 * 1024 * 1024     # one file


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''): h.update(chunk)
    return h.hexdigest()


def live_entries(path):
    """The artifact's file list as saved from the session: an array, or an object with a "files" array."""
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{path}: cannot be read: {e}')
    if isinstance(d, dict): d = d.get('files')
    if not isinstance(d, list) or not all(isinstance(e, dict) and 'path' in e for e in d):
        sys.exit(f'{path}: not a list of files ({{"path", "sha256", "size"}}), nor an object with a "files" list')
    return {e['path']: e for e in d}


def make_plan(out, files, live):
    """out: the built folder; files: the paths in it the build wrote (relative, forward slashes); live: {path: entry}
    from the artifact, or None for a first publish."""
    first = not live
    live = live or {}
    send, unchanged = [], 0
    for rel in sorted(files):
        p = out / rel
        if not p.is_file(): sys.exit(f'{p}: named by built-files.json but not there; build again')
        e = live.get(rel)
        if e and str(e.get('sha256', '')).lower() == sha256_file(p): unchanged += 1; continue
        size = p.stat().st_size
        if size > MAX_FILE: sys.exit(f'{p}: {size:,} bytes is over the {MAX_FILE // (1 << 20)} MiB one file may be')
        send.append((rel, p, size))
    index = [s for s in send if s[0] == 'index.html']
    rest = [s for s in send if s[0] != 'index.html']    # sorted: tickets/search.<n>.json comes before tickets/search.json ('1'..'9' < 'j'), so the shards go live first
    seq = index + rest if first else rest + index       # a new artifact needs index.html first; a page never points at tickets not yet sent
    batches, cur, cur_bytes = [], [], 0
    for rel, p, size in seq:
        if cur and (len(cur) >= MAX_FILES or cur_bytes + size > MAX_BYTES):
            batches.append(cur); cur, cur_bytes = [], 0
        cur.append({'as': rel, 'path': str(p)}); cur_bytes += size
    if cur: batches.append(cur)
    remove = sorted(r for r, e in live.items() if r.startswith('tickets/') and r not in files and not e.get('of_type'))
    return {'batches': batches, 'remove': remove, 'unchanged': unchanged, 'bytes': sum(s[2] for s in send)}


def plan(args):
    root = pathlib.Path(args.root).resolve()
    cfg = gate.load_config(args.config)
    if not cfg.get('out'): sys.exit('the config has no "out" folder')
    out = root / cfg['out']
    try:
        files = gate.read_record(out / 'tickets/built-files.json')['files']
    except (OSError, ValueError) as e:
        sys.exit(f'{out / "tickets/built-files.json"}: cannot be read: {e}; build first')
    live = live_entries(args.live_files) if args.live_files else None
    print(json.dumps(make_plan(out, set(files), live)))
    return 0


# ---- published, status

def tree_hash(base):
    """One hash for every file under base: their relative paths and contents."""
    h = hashlib.sha256()
    for p in sorted(base.rglob('*')):
        if p.is_file() and p.name != '.DS_Store' and '__pycache__' not in p.parts:
            h.update(p.relative_to(base).as_posix().encode() + b'\0' + sha256_file(p).encode() + b'\0')
    return h.hexdigest()


def source_parts(cfg, root, config_path):
    """What the page is built from, as {label: hash}: the config, the documents the builder reads, the queue folder
    (a files source) and the git tags. A github or jira tracker is not here: it cannot be compared without fetching."""
    parts = {'config': sha256_file(config_path)}
    docs = cfg.get('docs') or {}
    for key, default in (('roadmap', 'ROADMAP.md'), ('spec', 'SPEC.md'), ('milestones', 'MILESTONES.md')):
        name = docs.get(key, default)
        p = root / docs.get('dir', '') / name if name else None
        if p and p.is_file(): parts[(pathlib.PurePosixPath(docs.get('dir', '')) / name).as_posix()] = sha256_file(p)
    src = cfg.get('source') or {}
    if src.get('kind') == 'files' and src.get('dir'):
        q = root / src['dir']
        parts['queue'] = tree_hash(q) if q.is_dir() else ''
        main = sources.on_main(cfg, root)    # a merge changes what has shipped even when this checkout does not move
        if main is not None: parts['releases on the default branch'] = hashlib.sha256(json.dumps(main['closed']).encode()).hexdigest()
    t = gate.git(root, 'for-each-ref', '--format=%(refname) %(objectname)', 'refs/tags')
    parts['git tags'] = hashlib.sha256(t.stdout.encode()).hexdigest() if t.returncode == 0 else ''
    return parts


def record_path(data, root, config):
    key = hashlib.sha256(f'{root}\0{config}'.encode()).hexdigest()[:12]
    name = re.sub(r'[^A-Za-z0-9._-]+', '-', root.name).strip('-') or 'repo'
    return pathlib.Path(data) / 'published' / f'{name}-{key}.json'


def data_dir(args):
    d = args.data or os.environ.get('CLAUDE_PLUGIN_DATA')
    if not d: sys.exit('no folder for the publish record: pass --data <dir> or set CLAUDE_PLUGIN_DATA')
    return d


def published(args):
    data = data_dir(args)
    root = pathlib.Path(args.root).resolve(); config = pathlib.Path(args.config).resolve()
    cfg = gate.load_config(config)
    parts = source_parts(cfg, root, config)
    rec = {'version': args.version, 'commit': gate.head_commit(root), 'plugin': gate.plugin_version(),
           'time': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'sources': hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest(), 'parts': parts}
    rec['project'] = project_key.identify(root)['key']
    p = record_path(data, root, config)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=1), encoding='utf-8')
    why = library.register_atlas(cfg, root, data)
    print(f'recorded version {args.version} in {p}')
    if why: print(f'note: not recorded in the hub: {why}')
    return 0


def status(args):
    data = data_dir(args)
    root = pathlib.Path(args.root).resolve(); config = pathlib.Path(args.config).resolve()
    cfg = gate.load_config(config)
    p = record_path(data, root, config)
    if not p.is_file():
        print('never published'); return 0
    try:
        old = json.loads(p.read_text(encoding='utf-8'))['parts']
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f'{p}: cannot be read: {e}')
    new = source_parts(cfg, root, config)
    changed = [k for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)]
    tracker = (cfg.get('source') or {}).get('kind') in ('github', 'jira')
    note = '; the tracker was not checked' if tracker else ''
    print(f'stale: {", ".join(changed)} changed{note}' if changed else f'current{note}')
    return 0
