"""What each run created, so that only that is ever removed, and the removing.

A live run holds an exclusive lock on `<run>.lock` for its whole life; the system frees it when the process dies,
so an orphan is a record whose lock can be taken."""
from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from counsel_core import paths

from . import QaError, proc, sim

RUN_ID = re.compile(r'[0-9a-f]{16}')
CREATE_WAIT = 600  # a `simctl create` whose client died may still finish this long after it was asked for


def private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def qa_dir() -> Path:
    return private_dir(paths.data_dir() / 'qa')


def runs_dir() -> Path:
    qa_dir()
    return private_dir(paths.data_dir() / 'qa' / 'runs')


def work_root() -> Path:
    """Where work folders go: the system's temporary folder, outside any project."""
    return Path(tempfile.gettempdir()).resolve() / 'foundry-qa'


def sim_name(run: str) -> str:
    return f'foundry-qa-{run}'


def lock(run: str, wait: float = 0) -> int | None:
    """The run's lock (a file descriptor, closed to free it), or None while another process holds it."""
    fd = os.open(runs_dir() / f'{run}.lock', os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.monotonic() >= deadline:
                os.close(fd)
                return None
            time.sleep(0.2)


def write(rec: dict) -> None:
    f = runs_dir() / f'{rec["run"]}.json'
    tmp = f.with_name(f.name + '.tmp')
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as out:
        json.dump(rec, out)
    os.replace(tmp, f)


def read(run: str) -> dict | None:
    try:
        rec = json.loads((runs_dir() / f'{run}.json').read_text())
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and rec.get('run') == run else None


def new() -> tuple:
    """A new run's record and its lock. The lock comes first, so no sweep sees the record without it."""
    run = secrets.token_hex(8)
    fd = lock(run)
    rec = {'run': run, 'created': time.time(), 'work': str(work_root() / run), 'groups': [], 'sim': None}
    write(rec)
    return rec, fd


def _processes() -> list:
    """`(pid, group, command line)` of every process. -ww: the command line must not be cut short."""
    done = proc.run(['ps', '-axwwo', 'pid=,pgid=,command='], timeout=30)
    rows = []
    for line in done.stdout.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            rows.append((int(parts[0]), int(parts[1]), parts[2]))
    return rows


def _ours(rec: dict) -> bool:
    """Whether the recorded work folder is one a run makes. Anything else is never matched against or deleted."""
    work = Path(rec.get('work') or '')
    return work.is_absolute() and work.name == rec['run'] and work.parent.name == 'foundry-qa'


def _kill(rec: dict) -> None:
    """Kills what a build left running: known by the work folder in a command line, never by a number alone."""
    if not _ours(rec):
        return
    rows = _processes()
    marked = [(pid, group) for pid, group, command in rows if rec['work'] in command and pid != os.getpid()]
    for group in {g for _, g in marked} & set(rec.get('groups') or []):
        if group != os.getpgrp():
            try:
                os.killpg(group, signal.SIGKILL)
            except OSError:
                pass
    for pid, _ in marked:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def remove_simulator(rec: dict) -> list:
    """Deletes the run's simulator and checks it is gone. Returns the problems; none means it is gone."""
    s = rec.get('sim')
    if not s:
        return []
    try:
        listed = sim.devices()
        if s.get('udid'):
            targets = [s['udid']] if any(d['udid'] == s['udid'] for d in listed) else []
        else:
            # the id was never written: only the exact recorded name, and nothing that existed before
            targets = [d['udid'] for d in listed
                       if d['name'] == s['name'] == sim_name(rec['run']) and d['udid'] not in s['before']]
            if not targets and time.time() - s['planned'] < CREATE_WAIT:
                return [f'the simulator {s["name"]} may still be in the making']
        for udid in targets:
            sim.shutdown(udid)
            sim.delete(udid)
        if targets and {d['udid'] for d in sim.devices()} & set(targets):
            return [f'the simulator {s["name"]} is still there after deleting it']
    except (QaError, OSError, subprocess.SubprocessError, KeyError) as e:
        return [f'the simulator {s.get("name")} could not be removed: {e}']
    return []


def _remove_work(rec: dict) -> list:
    if not _ours(rec):
        return [f'not deleting {rec.get("work")!r}: it is not a run\'s work folder']
    work = Path(rec['work'])
    for attempt in range(3):
        try:
            if work.is_symlink():
                work.unlink()
            elif work.exists():
                shutil.rmtree(work)
            return []
        except OSError as e:
            error = e
            _unlock_folders(work)  # a build may leave folders nobody can write
            time.sleep(0.2 * attempt)
    return [f'the work folder {work} could not be deleted: {error}']


def _unlock_folders(work: Path) -> None:
    for folder, names, _ in os.walk(work):
        for name in names:
            path = os.path.join(folder, name)
            if not os.path.islink(path):
                try:
                    os.chmod(path, 0o700)
                except OSError:
                    pass


def remove(rec: dict) -> list:
    """Removes all a run made. The record is dropped only when the simulator and the folder are confirmed gone;
    else it stays for the next run and the problems are returned. The caller holds the run's lock."""
    try:
        _kill(rec)
    except (OSError, subprocess.SubprocessError) as e:
        print(f'foundry qa: processes could not be listed: {e}', file=sys.stderr)
    problems = remove_simulator(rec) + _remove_work(rec)
    if not problems:
        for suffix in ('.json', '.json.tmp', '.lock'):
            (runs_dir() / f'{rec["run"]}{suffix}').unlink(missing_ok=True)
    return problems


def sweep() -> list:
    """Removes what dead runs left. Returns `{run, problems}` for each; a live run is never touched."""
    done = []
    for f in sorted(runs_dir().glob('*.json')):
        run = f.stem
        if not RUN_ID.fullmatch(run):
            continue
        fd = lock(run)
        if fd is None:
            continue
        try:
            rec = read(run)
            if rec is not None:
                done.append({'run': run, 'problems': remove(rec)})
            elif not f.exists():
                (runs_dir() / f'{run}.lock').unlink(missing_ok=True)
        finally:
            os.close(fd)
    return done


def watch(run: str) -> None:
    """The watchdog: waits for its run to end or die (stdin closes), then removes what is left."""
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, signal.SIG_IGN)
    sys.stdin.buffer.read()
    if not RUN_ID.fullmatch(run) or read(run) is None:
        return
    fd = lock(run, wait=60)
    if fd is None:
        return
    try:
        deadline = time.monotonic() + 30
        while True:
            rec = read(run)
            if rec is None or not remove(rec):
                break
            waiting = rec.get('sim') and not rec['sim'].get('udid')  # its `create` may still finish
            if not waiting or time.monotonic() >= deadline:
                break
            time.sleep(1)
    finally:
        os.close(fd)
