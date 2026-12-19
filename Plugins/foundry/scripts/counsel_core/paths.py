"""Where Foundry keeps Foundry's files."""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path

from . import move

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DATA = Path.home() / '.claude' / 'plugins' / 'data' / 'foundry-foundry-local'


def data_dir() -> Path:
    """The plugin's data folder (CLAUDE_PLUGIN_DATA when Claude Code sets it), created if missing."""
    d = move.data_dir(Path(os.environ.get('CLAUDE_PLUGIN_DATA') or DEFAULT_DATA))
    d.mkdir(parents=True, exist_ok=True)
    return d


def local_dir(name: str) -> Path:
    return data_dir() / name


_PROJECT = threading.local()  # per thread: the server answers several requests at once


def project_root(cwd: str | None = None) -> Path | None:
    """The project whose `.claude/foundry/` folder is read: the one set by `project()`, else the git repository
    that `cwd` (the current folder) is in."""
    mine = getattr(_PROJECT, 'root', None)
    if mine is not None:
        return mine or None
    return _toplevel(cwd or os.getcwd())


def _toplevel(folder) -> Path | None:
    here = Path(folder).resolve()
    for d in (here, *here.parents):
        if (d / '.git').exists():
            return d
    return None


@contextmanager
def project(root):
    """Read this project's `.claude/foundry/` while the block runs; None or '' for no project's."""
    old = getattr(_PROJECT, 'root', None)
    _PROJECT.root = (_toplevel(root) or '') if root else ''
    try:
        yield
    finally:
        _PROJECT.root = old


def project_dir(name: str | None = None) -> Path | None:
    """`<project>/.claude/foundry` (or its `routines` / `skills` folder, `name`), when it exists."""
    root = project_root()
    d = root / '.claude' / 'foundry' if root else None
    if d is None or not d.is_dir():
        return None
    return d / name if name else d


def worktrees_dir() -> Path:
    """Where a peer review's temporary worktree goes: the data folder, or COUNSEL_WORKTREE_DIR (a job pack run,
    whose agents may not read the data folder)."""
    d = os.environ.get('COUNSEL_WORKTREE_DIR')
    return Path(d) if d else local_dir('worktrees')


def work_dir() -> Path | None:
    """Where a Claude Code run of its own writes a review's files (COUNSEL_WORK_DIR), or None for the data folder.

    Claude Code refuses a headless run's writes under ~/.claude, allow rule or not (seen with 2.1.289), so a
    review run that way could not write its plan or findings into the data folder. Its run folder is made here
    instead, linked from the data folder, and moved back into the data folder when the review ends."""
    w = os.environ.get('COUNSEL_WORK_DIR')
    if not w:
        return None
    d = Path(w)
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_work_dir() -> Path:
    """The work folder headless runs are given: outside ~/.claude, in the system's per-user temporary folder."""
    import tempfile
    return (Path(tempfile.gettempdir()) / 'counsel-review-work').resolve()
