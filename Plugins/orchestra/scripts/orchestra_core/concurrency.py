"""Orchestra Concurrency gate: how many sessions work at once, who is editing which file, and finished worktrees.

Two stores in the machine dir (the Resource gate's folder, shared by every session):
  sessions/<session>.json   session, project, first_seen, last_seen, pid; refreshed by every gate hook call
  edits/<path hash>.json    path and which sessions last edited it, with a time each

Every write is a tmp file then os.replace. Reading and counting never raise. A record older than `active_minutes`
does not count and is pruned.

Standard library only. No model calls.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import resource

from . import notices

MAX_LISTED = 5
GIT_TIMEOUT_S = 2


def _safe(name) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(name))[:100] or "unknown"


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, path)


def _read(path: Path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ------------------------------------------------------------------ sessions

def touch(mdir, session: str, project, pid: int | None = None, now: float | None = None) -> None:
    """Refresh this session's record. Never raises."""
    try:
        path = Path(mdir) / "sessions" / f"{_safe(session)}.json"
        stamp = time.time() if now is None else now
        old = _read(path)
        if old is None:
            first = stamp
        else:
            first = old.get("first_seen", 0)  # a record without it counts as the oldest
            if not isinstance(first, (int, float)):
                first = 0
        _write(path, {"session": str(session), "project": str(project), "first_seen": first, "last_seen": stamp,
                      "pid": os.getppid() if pid is None else pid})
    except Exception:
        pass


def over_limit(mdir, minutes: float, session: str, cap: int, now: float | None = None) -> bool:
    """Whether `session` is not among the `cap` active sessions with the earliest first_seen (ties by session id).
    A session with no record yet counts as the newest. One directory listing; never raises (False on any error)."""
    try:
        if cap <= 0:
            return False
        ranked = []
        for record in active(mdir, minutes, now):
            try:
                first = float(record.get("first_seen", 0))
            except (TypeError, ValueError):
                first = 0.0
            ranked.append((first, str(record.get("session", ""))))
        if not any(s == str(session) for _, s in ranked):
            ranked.append((float("inf"), str(session)))
        ranked.sort()
        return str(session) not in [s for _, s in ranked[:cap]]
    except Exception:
        return False


def _alive(pid) -> bool:
    """Whether the process a record names is still running. A record without a usable pid counts as alive: only a
    process known to be gone ends a session early."""
    try:
        pid = int(pid)
        if pid <= 0:
            return True
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, TypeError, ValueError, OverflowError, OSError):
        return True
    return True


def active(mdir, minutes: float, now: float | None = None) -> list:
    """The records of sessions seen within `minutes` whose process still runs; older ones, and those of ended
    sessions, are pruned (a finished session does not count for the rest of the window). Never raises."""
    now = time.time() if now is None else now
    live = []
    try:
        for path in sorted((Path(mdir) / "sessions").glob("*.json")):
            record = _read(path)
            try:
                fresh = record is not None and now - float(record["last_seen"]) <= minutes * 60 \
                    and _alive(record.get("pid"))
            except (KeyError, TypeError, ValueError):
                fresh = False
            if fresh:
                live.append(record)
            else:
                try:
                    path.unlink()
                except OSError:
                    pass
    except Exception:
        pass
    return live


def count(mdir, minutes: float, session: str = "", now: float | None = None) -> int:
    """How many sessions are active, counting `session` even when its record is not written yet."""
    live = active(mdir, minutes, now)
    n = len(live)
    if session and not any(r.get("session") == str(session) for r in live):
        n += 1
    return n


# ------------------------------------------------------------------ writers

def path_hash(path) -> str:
    return hashlib.sha1(str(path).encode()).hexdigest()[:16]


def other_writers(mdir, path, session: str, minutes: float, now: float | None = None) -> list:
    """Sessions other than `session` that edited `path` within `minutes`. Never raises."""
    now = time.time() if now is None else now
    try:
        record = _read(Path(mdir) / "edits" / f"{path_hash(path)}.json") or {}
        writers = record.get("writers") or {}
        return sorted(s for s, t in writers.items() if s != str(session) and now - float(t) <= minutes * 60)
    except Exception:
        return []


def note_edit(mdir, path, session: str, minutes: float, now: float | None = None) -> None:
    """Record that `session` just edited `path`. Never raises."""
    now = time.time() if now is None else now
    try:
        file = Path(mdir) / "edits" / f"{path_hash(path)}.json"
        writers = (_read(file) or {}).get("writers") or {}
        writers = {s: t for s, t in writers.items() if now - float(t) <= minutes * 60}
        writers[str(session)] = now
        _write(file, {"path": str(path), "writers": writers})
    except Exception as exc:
        notices.add("failed:note-edit", f"Orchestra could not record this edit ({type(exc).__name__}: {str(exc)[:200]}), "
                    "so another session editing the same file would not be caught.")


# ------------------------------------------------------------------ cleanup

def _branch_of(block: list):
    for line in block:
        if line.startswith("branch "):
            return line[7:].strip().removeprefix("refs/heads/")
    return None


def finished_worktrees(project, run=None) -> list:
    """Paths of other worktrees whose branch is already merged into origin/main. Best effort: any failure is []."""
    run = run or resource.shell
    try:
        root = str(Path(project).resolve())
        listing = run(["git", "-C", root, "worktree", "list", "--porcelain"], timeout=GIT_TIMEOUT_S)
        merged = run(["git", "-C", root, "branch", "--merged", "origin/main"], timeout=GIT_TIMEOUT_S)
        tip = run(["git", "-C", root, "rev-parse", "origin/main"], timeout=GIT_TIMEOUT_S)
        if not listing or not merged or not tip:
            return []
        names = {line.lstrip("*+ ").strip() for line in merged.splitlines()} - {"", "main", "master"}
        blocks = [b.splitlines() for b in listing.strip().split("\n\n")][1:]  # the first is the main checkout
        found = []
        for block in blocks:
            where = block[0][9:].strip() if block and block[0].startswith("worktree ") else ""
            head = next((line[5:].strip() for line in block if line.startswith("HEAD ")), "")
            if not where or _branch_of(block) not in names or head == tip.strip():
                continue  # a branch with no work of its own yet is not a finished one
            if Path(where).resolve() != Path(root):
                found.append(where)
        return found
    except Exception:
        return []


def cleanup_line(project, settings: dict, run=None) -> str:
    """One line for the session's context, or "" when there is nothing to report. It never removes anything."""
    if settings.get("gates.concurrency.cleanup", "report") != "report":
        return ""
    found = finished_worktrees(project, run)
    if not found:
        return ""
    shown = ", ".join(found[:MAX_LISTED]) + (f" and {len(found) - MAX_LISTED} more" if len(found) > MAX_LISTED else "")
    return (f"Orchestra: {len(found)} finished worktree(s) are already merged into origin/main and can be removed: "
            f"{shown}.")
