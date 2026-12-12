"""Collecting the change under review: which files changed, and which new-side lines."""
import re
from pathlib import Path

from . import gitx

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
    for line in text.splitlines():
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
            elif line.startswith('--- a/'):
                f['old_path'] = line[6:]
            elif line.startswith('+++ b/'):
                f['path'] = line[6:]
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


def _untracked(repo) -> list:
    out = []
    for rel in gitx.run(['ls-files', '--others', '--exclude-standard', '-z'], repo).split('\0'):
        if not rel:
            continue
        data = (Path(repo) / rel).read_bytes()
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


def _public(f):
    return {k: f[k] for k in ('path', 'old_path', 'status', 'ranges')}
