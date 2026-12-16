"""Foundry is Counsel Review renamed: on first use it copies the old plugin's data folder into its own.

The old folder is left as it was, as the way back. It is copied once, under a lock, and both folders are marked.
While a review is still running in the old folder nothing is copied and the old folder is used, so there is
always exactly one folder being written."""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import time
from pathlib import Path

from . import project_key

NEW = 'foundry-foundry-local'
OLD = 'counsel-review-counsel-review-local'
FROM, TO = 'moved-from.json', 'moved-to.json'  # the marks: in the new folder, and in the old one
STALE = 30 * 60  # as counsel_core.runs: an active run untouched this long was abandoned
# temporary worktrees, and what belongs to the old plugin's server process
SKIP = {'worktrees', 'server.log', 'server.json', TO, FROM}


def data_dir(new: Path) -> Path:
    """The folder to use for `new`: itself, after the old data has been copied in; or the old folder while a
    review is still running there."""
    if new.name != NEW or (new / FROM).exists():
        return new
    old = new.parent / OLD
    if not old.is_dir():
        return new
    if _running(old):
        return old
    new.mkdir(parents=True, exist_ok=True)
    with open(new / '.moving.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # whoever comes second waits, then finds the mark
        if not (new / FROM).exists():
            _move(old, new)
    return new


def _running(old: Path, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    for f in (old / 'runs').glob('*/state.json'):
        try:
            state = json.loads(f.read_text())
            if state.get('phase') not in ('done', 'failed') and now - state.get('updated_at', 0) < STALE:
                return True
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return False


def _move(old: Path, new: Path) -> None:
    for item in old.iterdir():
        if item.name in SKIP or item.name.endswith('.lock'):
            continue
        target = new / item.name
        if item.is_dir():
            # an interrupted earlier try left a part copy: written over. A link to a run's gone work folder is left out.
            shutil.copytree(item, target, dirs_exist_ok=True, ignore_dangling_symlinks=True,
                            ignore=_no_locks)
        else:
            shutil.copy2(item, target)
    _rewrite(new, str(old), str(new))
    _rename_in_hub(new)
    mark = {'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    (old / TO).write_text(json.dumps(mark | {'to': str(new)}))
    (new / FROM).write_text(json.dumps(mark | {'from': str(old)}))  # last: without it the copy is made again


def _no_locks(folder: str, names: list) -> list:
    return [n for n in names if n.endswith('.lock')]


def _rewrite(new: Path, old_path: str, new_path: str) -> None:
    """Saved paths into the old folder (kept clones, run folders, attached files) now point into the new one."""
    files = [new / 'repos.json', new / 'inbox.json', *new.glob('runs/*/*.json'), *new.glob('auto/**/*.json')]
    for f in files:
        try:
            text = f.read_text()
            if old_path not in text:
                continue
            tmp = f.with_name(f.name + '.tmp')
            tmp.write_text(text.replace(old_path + '/', new_path + '/').replace(old_path + '"', new_path + '"'))
            shutil.copymode(f, tmp)
            os.replace(tmp, f)
        except (OSError, UnicodeDecodeError):
            continue


def _rename_in_hub(new: Path) -> None:
    """The hub's per-project entries are named after the plugin."""
    hub = project_key.hub_root(new)
    if hub is None:
        return
    for f in hub.glob('projects/*/counsel-review.json'):
        try:
            new_file = f.parent / 'foundry.json'
            if not new_file.exists():
                new_file.write_text(json.dumps(json.loads(f.read_text()) | {'plugin': 'foundry'}, indent=2) + '\n')
            f.unlink()
        except (OSError, ValueError, TypeError):
            continue
    try:
        (hub / 'counsel-review.json').unlink()  # the old server's address
    except OSError:
        pass
