"""Thin wrappers over the git CLI."""
import subprocess
from pathlib import Path


class GitError(Exception):
    pass


def run(args, cwd) -> str:
    try:
        p = subprocess.run(['git', '-c', 'core.quotePath=false', *args], cwd=cwd, capture_output=True, text=True)
    except FileNotFoundError:
        raise GitError('git is not installed or not on PATH')
    if p.returncode != 0:
        raise GitError(p.stderr.strip() or f"git {' '.join(args)} failed")
    return p.stdout


def ok(args, cwd) -> bool:
    try:
        run(args, cwd)
        return True
    except GitError:
        return False


def root(cwd) -> Path:
    try:
        return Path(run(['rev-parse', '--show-toplevel'], cwd).strip())
    except GitError:
        raise GitError(f'{cwd} is not inside a git repository')


def current_branch(cwd) -> str:
    name = run(['rev-parse', '--abbrev-ref', 'HEAD'], cwd).strip()
    return name if name != 'HEAD' else run(['rev-parse', '--short', 'HEAD'], cwd).strip()


def base_ref(cwd, override=None) -> str:
    """The branch to compare against: --base, else origin's default branch, else main, else master."""
    if override:
        if not ok(['rev-parse', '--verify', '--quiet', override + '^{commit}'], cwd):
            raise GitError(f'--base {override!r} is not a branch or commit in this repository')
        return override
    try:
        ref = run(['symbolic-ref', '--quiet', 'refs/remotes/origin/HEAD'], cwd).strip()
        return ref.removeprefix('refs/remotes/')
    except GitError:
        pass
    for name in ('main', 'master'):
        if ok(['rev-parse', '--verify', '--quiet', f'refs/heads/{name}'], cwd):
            return name
    raise GitError('no base branch found (no origin/HEAD, main or master); pass --base <ref>')


def merge_base(cwd, a, b='HEAD') -> str:
    return run(['merge-base', a, b], cwd).strip()


def sha(cwd, ref='HEAD') -> str:
    return run(['rev-parse', ref], cwd).strip()


def remote_url(cwd, name='origin') -> str:
    try:
        return run(['remote', 'get-url', name], cwd).strip()
    except GitError:
        return ''
