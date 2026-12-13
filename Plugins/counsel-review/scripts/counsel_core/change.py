"""Collecting the change under review: which files changed, and which new-side lines."""
import json
import re
from pathlib import Path

from . import forge, gitx

HUNK = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def _merge(ranges):
    out = []
    for s, e in sorted(ranges):
        if out and s <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def _new_file():
    return {'path': None, 'old_path': None, 'status': 'modified', 'ranges': [], 'added': 0, 'removed': 0}


def parse_diff(text: str) -> list:
    """Parse `git diff --unified=0` output into files with new-side changed line ranges."""
    files, f, in_hunk = [], None, False
    for line in text.split('\n'):
        if line.startswith('diff --git '):
            f = _new_file()
            files.append(f)
            in_hunk = False
            rest = line[len('diff --git '):]
            i = rest.rfind(' b/')
            if i != -1:
                f['old_path'] = rest[2:i] if rest.startswith('a/') else rest[:i]
                f['path'] = rest[i + 3:]
            continue
        if f is None:
            continue
        if not in_hunk:
            if line.startswith('new file mode'):
                f['status'] = 'added'
            elif line.startswith('deleted file mode'):
                f['status'] = 'deleted'
            elif line.startswith('rename from '):
                f['old_path'] = line[len('rename from '):]
                f['status'] = 'renamed'
            elif line.startswith('rename to '):
                f['path'] = line[len('rename to '):]
            elif line.startswith('Binary files ') or line.startswith('GIT binary patch'):
                f['status'] = 'binary'
            elif line.startswith('--- ') or line.startswith('+++ '):
                side = _header_path(line[4:])
                if side is not None:
                    f['old_path' if line[0] == '-' else 'path'] = side
        m = HUNK.match(line)
        if m:
            in_hunk = True
            start, count = int(m.group(3)), int(m.group(4) if m.group(4) is not None else 1)
            if count > 0:
                f['ranges'].append([start, start + count - 1])
            continue
        if in_hunk:
            if line.startswith('+'):
                f['added'] += 1
            elif line.startswith('-'):
                f['removed'] += 1
    for f in files:
        f['ranges'] = _merge(f['ranges']) if f['status'] not in ('deleted', 'binary') else []
        if f['status'] == 'deleted':
            f['path'] = f['old_path']
        if f['status'] != 'renamed':
            f['old_path'] = None if f['status'] != 'deleted' else f['old_path']
    return files


_ESCAPES = {'a': 7, 'b': 8, 't': 9, 'n': 10, 'v': 11, 'f': 12, 'r': 13, '"': 34, '\\': 92}


def _unquote(text: str) -> str:
    """Undoes git's C-style quoting of a path (\"a/caf\\303\\251.py\")."""
    if not (len(text) >= 2 and text.startswith('"') and text.endswith('"')):
        return text
    out, i, body = bytearray(), 0, text[1:-1]
    while i < len(body):
        c = body[i]
        if c == '\\' and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt in '0123' and all(d in '01234567' for d in body[i + 1:i + 4]) and len(body[i + 1:i + 4]) == 3:
                out.append(int(body[i + 1:i + 4], 8))
                i += 4
                continue
            out.append(_ESCAPES.get(nxt, ord(nxt)))
            i += 2
            continue
        out.extend(c.encode())
        i += 1
    return out.decode('utf-8', 'replace')


def _header_path(text: str):
    """The path of a ---/+++ line: git ends one holding a space with a tab, and quotes odd names."""
    text = _unquote(text[:-1] if text.endswith('\t') else text)
    if text == '/dev/null':
        return None
    return text[2:] if text[:2] in ('a/', 'b/') else text


def _untracked(repo) -> list:
    out = []
    for rel in gitx.run(['ls-files', '--others', '--exclude-standard', '-z'], repo).split('\0'):
        p = Path(repo) / rel
        # Only regular files: a broken symlink or a nested repository ("nested/") has nothing to review.
        if not rel or p.is_symlink() or not p.is_file():
            continue
        try:
            data = p.read_bytes()
        except OSError:
            continue
        f = _new_file()
        f['path'], f['status'] = rel, 'added'
        if b'\0' in data[:8000]:
            f['status'] = 'binary'
        else:
            n = data.count(b'\n') + (0 if data.endswith(b'\n') or not data else 1)
            f['added'] = n
            f['ranges'] = [[1, n]] if n else []
        out.append(f)
    return out


def _summarise(files):
    return {
        'files': len(files),
        'added': sum(f['added'] for f in files),
        'removed': sum(f['removed'] for f in files),
    }


def _diff_against(review_root, base_sha):
    text = gitx.run(['diff', '--no-color', '--no-ext-diff', '--find-renames', '--unified=0', base_sha], review_root)
    return parse_diff(text)


def collect_self(repo, base=None) -> dict:
    """The current branch against its base, uncommitted and untracked changes included."""
    root = gitx.root(repo)
    base = gitx.base_ref(root, base)
    base_sha = gitx.merge_base(root, base)
    files = _diff_against(root, base_sha) + _untracked(root)
    status = gitx.run(['status', '--porcelain'], root).strip()
    return {
        'mode': 'self',
        'forge': None,
        'repo_root': str(root),
        'review_root': str(root),
        'base': base,
        'base_sha': base_sha,
        'head': gitx.current_branch(root),
        'head_sha': gitx.sha(root),
        'uncommitted': bool(status),
        'files': [_public(f) for f in files],
        'stats': _summarise(files),
        'pr': None,
    }


def _resolve_kind(root, target_info, kind):
    from . import settings
    hosts = settings.load()['gitlab_hosts']
    if kind:
        return kind
    if target_info['kind']:
        return target_info['kind']
    found = forge.detect(gitx.remote_url(root), hosts)
    if found:
        return found
    raise forge.ForgeError(
        "can't tell whether this repository is on GitHub or GitLab from its origin remote; "
        'write the PR as #N (GitHub) or !N (GitLab), or add the host to gitlab_hosts in settings.toml')


def diff_lines(text: str) -> dict:
    """The new side of a diff with context: for each file, the lines the diff shows ({line: text}) and
    which of them changed. A diff-only review knows the code only through these."""
    parsed = parse_diff(text)
    files = {f['path']: {'lines': {}, 'changed': []} for f in parsed
             if f['path'] and f['status'] not in ('deleted', 'binary')}
    names, cur, n = iter(parsed), None, 0
    for line in text.split('\n'):
        if line.startswith('diff --git '):
            cur = files.get(next(names)['path'])
            n = 0
            continue
        m = HUNK.match(line)
        if m:
            n = int(m.group(3))
            continue
        if cur is None or n == 0 or not line or line[0] not in ' +':
            continue
        cur['lines'][n] = line[1:]
        if line[0] == '+':
            cur['changed'].append(n)
        n += 1
    return files


def collect_diff(target, run_dir, runner=None) -> dict:
    """A PR/MR with no local copy at all: only its diff (with context) and its details, fetched from the
    forge. Nothing is cloned; reviewers read the diff, and findings must point at lines it shows."""
    runner = runner or forge.run_cli
    info = forge.parse_target(target)
    if not info['repo']:
        raise ValueError('reviewing the diff only needs the PR/MR link, not just its number')
    kind, slug = info['kind'], info['repo']
    on = forge.repo_flag(kind, info['host'], slug)
    pr = forge.fetch_pr(kind, info['number'], str(run_dir), runner=runner, repo=slug, host=info['host'])
    sub = ['gh', 'pr', 'diff'] if kind == 'github' else ['glab', 'mr', 'diff']
    text = runner([*sub, str(info['number']), '-R', on], cwd=str(run_dir))
    (Path(run_dir) / 'pr.diff').write_text(text)
    shown = diff_lines(text)
    (Path(run_dir) / 'diff_lines.json').write_text(json.dumps(shown))
    files = parse_diff(text)
    for f in files:
        f['ranges'] = _merge([[x, x] for x in shown.get(f['path'], {}).get('changed', [])])
    return {
        'mode': 'peer',
        'forge': kind,
        'diff_only': True,
        'remote': {'host': info['host'], 'repo': slug},
        'repo_root': f"{info['host']}/{slug}",
        'review_root': None,
        'diff_file': str(Path(run_dir) / 'pr.diff'),
        'base': pr['base'],
        'base_sha': None,
        'head': pr['head_ref'],
        'head_sha': pr['head_sha'],
        'uncommitted': False,
        'files': [_public(f) for f in files],
        'stats': _summarise(files),
        'pr': pr,
    }


def clone_for(target, runner=None) -> Path:
    """A clone of the repository a PR/MR link points at, for reviewing it with no local copy. Kept under
    <data>/clones/<host>/<repo> and fetched again on reuse; blobless, so it costs little until files are read."""
    from . import paths
    runner = runner or forge.run_cli
    info = forge.parse_target(target)
    if not info['repo']:
        raise ValueError('reviewing without a local copy needs the PR/MR link, not just its number')
    d = paths.local_dir('clones') / info['host'] / info['repo']
    if (d / '.git').exists():
        if info['kind'] == 'github':
            # gh's own credential helper, so a token saved in Settings (GH_TOKEN) reaches a private repository.
            runner(['git', '-c', 'credential.helper=', '-c', 'credential.helper=!gh auth git-credential',
                    'fetch', '--quiet', '--prune', 'origin'], cwd=str(d))
        else:
            gitx.run(['fetch', '--quiet', '--prune', 'origin'], d)
        return d
    d.parent.mkdir(parents=True, exist_ok=True)
    slug = info['repo'] if info['host'] in ('github.com', 'gitlab.com') else f"{info['host']}/{info['repo']}"
    runner([forge.CLI[info['kind']], 'repo', 'clone', slug, str(d), '--', '--filter=blob:none', '--quiet'],
           cwd=str(d.parent))
    return d


def collect_peer(repo, target, run_id, kind=None, runner=None) -> dict:
    """Someone else's PR/MR, checked out into a temporary worktree; the user's checkout is never touched."""
    from . import paths
    runner = runner or forge.run_cli
    root = gitx.root(repo)
    info = forge.parse_target(target)
    if info['repo'] and not forge.same_repo(gitx.remote_url(root), info['host'], info['repo']):
        theirs = forge.slug_of(gitx.remote_url(root)) or 'no origin remote'
        raise ValueError(f"{root} is a copy of {theirs}, but the PR/MR is in {info['repo']}: "
                         'pick its own local copy, or review it without one')
    kind = _resolve_kind(root, info, kind)
    pr = forge.fetch_pr(kind, info['number'], root, runner=runner, repo=info['repo'], host=info['host'])
    head_sha = pr['head_sha']
    if not gitx.ok(['cat-file', '-e', head_sha + '^{commit}'], root):
        gitx.run(['fetch', '--quiet', 'origin', forge.fetch_ref(kind, info['number'])], root)
    # Fetch the base even when it has never been seen here (a single-branch clone, a new release branch).
    remote_base = f"refs/remotes/origin/{pr['base']}"
    fetched = gitx.ok(['fetch', '--quiet', 'origin', f"+refs/heads/{pr['base']}:{remote_base}"], root)
    base_ref = remote_base if fetched or gitx.ok(['rev-parse', '--verify', '--quiet', remote_base], root) else pr['base']
    base_sha = gitx.merge_base(root, base_ref, head_sha)
    wt = paths.local_dir('worktrees') / run_id
    wt.parent.mkdir(parents=True, exist_ok=True)
    gitx.run(['worktree', 'add', '--detach', '--quiet', str(wt), head_sha], root)
    try:
        files = _diff_against(wt, base_sha)
    except Exception:
        gitx.ok(['worktree', 'remove', '--force', str(wt)], root)
        raise
    return {
        'mode': 'peer',
        'forge': kind,
        'repo_root': str(root),
        'review_root': str(wt),
        'base': pr['base'],
        'base_sha': base_sha,
        'head': pr['head_ref'],
        'head_sha': head_sha,
        'uncommitted': False,
        'files': [_public(f) for f in files],
        'stats': _summarise(files),
        'pr': pr,
    }


def cleanup(c: dict) -> bool:
    """Removes a peer review's worktree; nothing to do for self mode."""
    if c.get('mode') != 'peer' or c.get('diff_only') or c['review_root'] == c['repo_root']:
        return False
    if Path(c['review_root']).exists():
        gitx.run(['worktree', 'remove', '--force', c['review_root']], c['repo_root'])
    gitx.ok(['worktree', 'prune'], c['repo_root'])
    return True


def _public(f):
    return {k: f[k] for k in ('path', 'old_path', 'status', 'ranges')}
