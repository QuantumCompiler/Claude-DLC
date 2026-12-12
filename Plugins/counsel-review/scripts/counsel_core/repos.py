"""Which repository a review runs on: the ones counsel-review knows, one folder in detail (its branches),
a folder browser for picking another, and a PR/MR link read into its repository with local copies of it."""
import json
import os
from pathlib import Path

from . import forge, gitx, paths, runs

KEEP = 30  # folders remembered from New Review


def _remembered_file() -> Path:
    return paths.data_dir() / 'repos.json'


def _remembered() -> list:
    try:
        data = json.loads(_remembered_file().read_text())
        return [p for p in data if isinstance(p, str)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def remember(root) -> None:
    """Puts a repository a review ran on at the top of the list New Review offers."""
    root = str(root)
    if _is_clone(root):
        return
    kept = [root] + [p for p in _remembered() if p != root]
    tmp = _remembered_file().with_suffix('.tmp')
    tmp.write_text(json.dumps(kept[:KEEP], indent=1))
    os.replace(tmp, _remembered_file())


def _is_clone(root) -> bool:
    return Path(root).is_relative_to(paths.local_dir('clones'))


def _brief(root: str, current: str | None) -> dict:
    url = gitx.remote_url(root)
    try:
        branch = gitx.current_branch(root)
    except gitx.GitError:
        branch = None
    return {'root': root, 'name': Path(root).name, 'branch': branch, 'remote': forge.slug_of(url),
            'host': forge.host_of(url), 'current': root == current}


def known(cwd=None) -> dict:
    """The conversation's own repository first, then those picked or reviewed before, newest first."""
    current = None
    if cwd:
        try:
            current = str(gitx.root(cwd))
        except gitx.GitError:
            pass
    order = ([current] if current else []) + _remembered()
    seen_runs = []
    for d in sorted(runs.runs_dir().iterdir(), reverse=True):
        try:
            seen_runs.append(json.loads((d / 'state.json').read_text()).get('repo_root'))
        except (OSError, ValueError):
            continue
    out, seen = [], set()
    for root in order + seen_runs:
        if not root or root in seen or _is_clone(root) or not (Path(root) / '.git').exists():
            continue
        seen.add(root)
        out.append(_brief(root, current))
    return {'current': current, 'repos': out}


def describe(path: str) -> dict:
    """One folder as a repository: where its root is, what is checked out, and the branches to compare with."""
    if not path or not path.strip():
        raise ValueError('give the folder of a git repository')
    p = Path(path.strip()).expanduser()
    if not p.is_dir():
        raise ValueError(f'{p} is not a folder')
    root = str(gitx.root(p))
    local = gitx.run(['for-each-ref', '--format=%(refname:short)', 'refs/heads'], root).split()
    remote = [r for r in gitx.run(['for-each-ref', '--format=%(refname:short)', 'refs/remotes'], root).split()
              if not r.endswith('/HEAD') and '/' in r]
    try:
        base = gitx.base_ref(root)
    except gitx.GitError:
        base = None
    status = gitx.run(['status', '--porcelain'], root).strip()
    out = _brief(root, None) | {'base': base, 'branches': local + [r for r in remote if r not in local],
                                'uncommitted': bool(status)}
    try:
        out['ahead'] = int(gitx.run(['rev-list', '--count', f'{gitx.merge_base(root, base)}..HEAD'], root)) if base else None
    except (gitx.GitError, ValueError):
        out['ahead'] = None
    return out


def folders(path: str | None, files: bool = False) -> dict:
    """The folders inside one folder, for picking a repository: hidden ones left out, git repositories marked.
    files: the files too, for attaching context to a review."""
    p = Path(path).expanduser() if path else Path.home()
    p = p.resolve()
    if not p.is_dir():
        raise ValueError(f'{p} is not a folder')
    items = []
    try:
        entries = sorted(p.iterdir(), key=lambda x: x.name.lower())
    except PermissionError:
        raise ValueError(f"can't read {p}")
    found = []
    for c in entries:
        if c.name.startswith('.'):
            continue
        if c.is_dir():
            items.append({'name': c.name, 'path': str(c), 'repo': (c / '.git').exists()})
        elif files and c.is_file():
            try:
                size = c.stat().st_size
            except OSError:
                continue
            found.append({'name': c.name, 'path': str(c), 'size': size})
    out = {'path': str(p), 'parent': str(p.parent) if p.parent != p else None,
           'repo': (p / '.git').exists(), 'folders': items[:500]}
    if files:
        out['files'] = found[:500]
    return out


def pr_link(text: str, cwd=None) -> dict:
    """A PR/MR link or number, read: which repository and number, and the local copies of that repository."""
    info = forge.parse_target(text)
    out = dict(info)
    if not info['repo']:
        out['copies'] = []
        return out
    out['copies'] = [r for r in known(cwd)['repos']
                     if forge.same_repo(gitx.remote_url(r['root']), info['host'], info['repo'])]
    return out
