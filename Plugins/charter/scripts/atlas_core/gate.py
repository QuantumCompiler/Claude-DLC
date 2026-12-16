"""The publish gate, and what the commands around publishing share: the config, git, the plugin's version and
the record of a build (tickets/built-files.json). Standard library only; nothing here uses the network but
`git fetch`.

gate refuses, with one "refuse:" line and exit 1, at the first of: HEAD detached, no upstream, the upstream cannot
be fetched, the checkout behind it, a change under the config's gate.clean paths, the installed plugin older than
the config's "requires", (with --live) the plugin older than the one that built the live page or the live page's
commit not an ancestor of HEAD (--diverged overrides these two), the build failing or printing CHECKS FAILED.
A live commit that is not an ancestor (or not in this clone) still passes, with a note, when HEAD or a commit within
500 back from it has the same "sources digest" as the live record: a sha256 over the git object ids of the atlas's
inputs (the config, the documents, a files source's queue folder), so a rebase or squash merge does not refuse.
"""
import hashlib, json, os, pathlib, re, subprocess, sys

PLUGIN_DIR = pathlib.Path(__file__).resolve().parent.parent.parent
BUILD = pathlib.Path(__file__).resolve().parent / 'build.py'


def plugin_version():
    """The installed plugin's version, from .claude-plugin/plugin.json."""
    try:
        return json.loads((PLUGIN_DIR / '.claude-plugin/plugin.json').read_text(encoding='utf-8'))['version']
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f'cannot read the plugin version from .claude-plugin/plugin.json: {e}')


def version_tuple(v):
    return tuple(int(n) for n in re.findall(r'\d+', str(v)))


def older(a, b):
    """True when version a is older than version b ("1.0" equals "1.0.0")."""
    ta, tb = version_tuple(a), version_tuple(b)
    n = max(len(ta), len(tb))
    return ta + (0,) * (n - len(ta)) < tb + (0,) * (n - len(tb))


def load_config(path):
    try:
        cfg = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        sys.exit(f'{path}: cannot be read: {e}')
    if not isinstance(cfg, dict):
        sys.exit(f'{path}: cannot be read: not a JSON object')
    return cfg


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True)


def head_commit(root):
    """The full sha of HEAD in root, or "" when root is not in a git repository (or has no commit)."""
    try:
        r = git(root, 'rev-parse', 'HEAD')
    except OSError:
        return ''
    return r.stdout.strip() if r.returncode == 0 else ''


def read_record(path):
    """A built-files.json: the new record {"plugin", "commit", "sources", "files"}, or the old bare list of files.
    Returns {"plugin", "commit", "sources", "files"}; plugin, commit and sources are None when the record holds none."""
    d = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    if isinstance(d, list):
        return {'plugin': None, 'commit': None, 'sources': None, 'files': d}
    if isinstance(d, dict) and isinstance(d.get('files'), list):
        return {'plugin': d.get('plugin') or None, 'commit': d.get('commit') or None,
                'sources': d.get('sources') or None, 'files': d['files']}
    raise ValueError('not a list of files, nor an object with a "files" list')


def source_paths(root, config, cfg):
    """The atlas's inputs, as paths relative to root: the config file, the documents it reads and, for a files
    source, the queue folder. Never the out folder."""
    def opt(*keys):
        cur = cfg
        for k in keys:
            if not isinstance(cur, dict) or k not in cur: return None
            cur = cur[k]
        return cur
    paths = [os.path.relpath(pathlib.Path(config).resolve(), pathlib.Path(root).resolve()).replace(os.sep, '/')]
    docdir = opt('docs', 'dir') or ''
    for name, default in (('roadmap', 'ROADMAP.md'), ('spec', 'SPEC.md'), ('milestones', 'MILESTONES.md')):
        f = opt('docs', name)
        f = default if f is None else f
        if f: paths.append(os.path.normpath(os.path.join(docdir, f)).replace(os.sep, '/'))
    if (opt('source', 'kind')) == 'files':
        paths.append(os.path.normpath(opt('source', 'dir') or 'backlog').replace(os.sep, '/'))
    return paths


def sources_digest(root, config, cfg, commit):
    """A sha256 over the git object ids of the atlas's inputs at `commit` (a missing path counts as absent), so
    two commits with the same inputs have the same digest whatever their history. "" when there is no commit."""
    if not commit: return ''
    h = hashlib.sha256()
    for p in source_paths(root, config, cfg):
        spec = f'{commit}:' + (p if p.startswith('../') else './' + p)
        r = git(root, 'rev-parse', '--verify', '--quiet', spec)
        h.update(f'{p}\t{r.stdout.strip() if r.returncode == 0 else "absent"}\n'.encode())
    return h.hexdigest()


def same_content(root, config, cfg, live):
    """True when HEAD, or a commit within 500 back from it, has the live record's sources digest."""
    want = live['sources']
    if not want and live['commit'] and git(root, 'cat-file', '-e', f'{live["commit"]}^{{commit}}').returncode == 0:
        want = sources_digest(root, config, cfg, live['commit'])
    if not want: return False
    r = git(root, 'rev-list', '--max-count=500', 'HEAD')
    return any(sources_digest(root, config, cfg, c) == want for c in r.stdout.split())


def build_problem(returncode, stdout, stderr):
    """Why a build must not be published, or None."""
    if 'CHECKS FAILED' in stdout:
        return next(l.strip() for l in stdout.splitlines() if 'CHECKS FAILED' in l)
    if returncode != 0:
        lines = [l for l in (stderr or stdout).splitlines() if l.strip()]
        return lines[-1].strip() if lines else f'exit status {returncode}'
    return None


def dirty_paths(root, paths):
    """Paths under `paths` that differ from HEAD: staged, unstaged or untracked. __pycache__ is ignored."""
    r = git(root, 'status', '--porcelain', '--untracked-files=all', '--', *paths)
    if r.returncode != 0:
        sys.exit(f'git status failed: {r.stderr.strip()}')
    found = []
    for line in r.stdout.splitlines():
        p = line[3:].split(' -> ')[-1].strip().strip('"')
        if '__pycache__' not in p.split('/'): found.append(p)
    return found


def refuse(msg):
    print('refuse: ' + msg)
    return 1


def gate(args):
    root = pathlib.Path(args.root).resolve()
    cfg = load_config(args.config)
    b = git(root, 'symbolic-ref', '-q', '--short', 'HEAD')
    if b.returncode != 0:
        return refuse('HEAD is detached; check out a branch')
    branch = b.stdout.strip()
    u = git(root, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}')
    if u.returncode != 0:
        return refuse(f'branch {branch} has no upstream; set one with `git branch --set-upstream-to=<remote>/<branch>`')
    upstream = u.stdout.strip()
    remote = git(root, 'config', f'branch.{branch}.remote').stdout.strip() or upstream.split('/')[0]
    f = git(root, 'fetch', '--quiet', remote)
    if f.returncode != 0:
        return refuse(f'cannot fetch {upstream}: {(f.stderr.strip().splitlines() or ["git fetch failed"])[-1]}')
    c = git(root, 'rev-list', '--left-right', '--count', 'HEAD...@{u}')
    if c.returncode != 0:
        return refuse(f'cannot compare {branch} with {upstream}: {c.stderr.strip()}')
    behind = int(c.stdout.split()[1])
    if behind:
        return refuse(f'{branch} is {behind} commit{"" if behind == 1 else "s"} behind {upstream}; run `git pull --ff-only`')
    clean = (cfg.get('gate') or {}).get('clean') or []
    dirty = dirty_paths(root, clean) if clean else []
    if dirty:
        return refuse('uncommitted changes under gate.clean: ' + ', '.join(dirty))
    mine = plugin_version()
    req = cfg.get('requires')
    if req and older(mine, req):
        return refuse(f'the installed plugin is {mine}; this atlas requires {req} or newer')
    head = head_commit(root)
    if args.live:
        try:
            live = read_record(args.live)
        except (OSError, ValueError) as e:
            return refuse(f'{args.live}: cannot be read as a built-files record: {e}')
        if live['plugin'] is None and live['commit'] is None:
            print('note: the live record is the old bare list of files: it has no plugin version or commit to compare')
        else:
            if live['plugin'] and older(mine, live['plugin']):
                if args.diverged: print(f'note: --diverged: the installed plugin is {mine}, older than {live["plugin"]} that built the live page')
                else: return refuse(f'the installed plugin is {mine}, older than {live["plugin"]} that built the live page; update the plugin (or pass --diverged if the user says so)')
            lc = live['commit']
            if lc:
                if git(root, 'cat-file', '-e', f'{lc}^{{commit}}').returncode != 0:
                    if same_content(root, args.config, cfg, live):
                        print(f'note: the live page was built from {lc}, which this clone does not have; its sources are the same as in this branch')
                    elif args.diverged: print(f'note: --diverged: the live page was built from {lc}, which this clone does not have')
                    else: return refuse(f'the live page was built from {lc}, which this clone does not have; fetch it, or pass --diverged if the user says so')
                else:
                    a = git(root, 'merge-base', '--is-ancestor', lc, 'HEAD')
                    if a.returncode == 1:
                        if same_content(root, args.config, cfg, live):
                            print(f'note: the live page was built from {lc}, which is not an ancestor of HEAD; its sources are the same as in this branch')
                        elif args.diverged: print(f'note: --diverged: the live page was built from {lc}, which is not an ancestor of HEAD')
                        else: return refuse(f'the live page was built from {lc}, which is not an ancestor of HEAD; this branch lacks work the live page has (pass --diverged if the user says so)')
                    elif a.returncode != 0:
                        return refuse(f'cannot compare {lc} with HEAD: {a.stderr.strip()}')
            elif live['plugin']:
                print('note: the live record names no commit: ancestry not checked')
    if not cfg.get('out'):
        return refuse('the config has no "out" folder')
    out = root / cfg['out']
    cmd = [sys.executable, str(BUILD), '--config', str(args.config), '--root', str(root), '--out', str(out)]
    if args.tickets: cmd += ['--tickets', *args.tickets]
    data = getattr(args, 'data', None) or os.environ.get('CLAUDE_PLUGIN_DATA')
    if data: cmd += ['--data', data]
    r = subprocess.run(cmd, capture_output=True, text=True)
    why = build_problem(r.returncode, r.stdout, r.stderr)
    if why:
        return refuse(f'the build failed: {why}')
    print(f'ok: {cfg["out"]} built from {head or "(no commit)"} on {branch}')
    return 0
