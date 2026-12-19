"""The Scope gate: an implementation run that grows past its declared files or a size limit.

The engine calls `after_stage` after each draft or fix stage (playbook.complete_agent). It counts the files the run
changed that lie outside the declared area, and the lines changed, and compares them with `gates.scope.*`. It never
raises: an error only goes to hook-errors.log, and the run goes on.

Git is injected (`git(root, *args) -> text`, raising on failure), so tests need no repository.

Standard library only. No model calls.
"""

from __future__ import annotations

import subprocess
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

STAGE_MODES = ("draft", "fix", "step_up")  # the stages that change files
MODE_ACTION = {"warn": "warn", "ask": "ask", "enforce": "deny"}
OPTIONS = ["raise the limit", "accept the extra files", "stop here"]


def default_git(root, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def _file_lines(path: Path) -> int:
    """Lines in a new file; 0 for a binary one or one that cannot be read."""
    try:
        data = path.read_bytes()
    except OSError:
        return 0
    if b"\0" in data[:8000]:
        return 0
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def changed_lines(root, files: list[str], git=None) -> int:
    """Added plus deleted lines of these files against HEAD; a new untracked file counts all its lines."""
    if not files:
        return 0
    git = git or default_git
    total = 0
    for row in git(root, "diff", "--numstat", "HEAD", "--", *files).splitlines():
        added, deleted = (row.split("\t") + ["-", "-"])[:2]
        total += (int(added) if added.isdigit() else 0) + (int(deleted) if deleted.isdigit() else 0)
    new = set(git(root, "ls-files", "-z", "--others", "--exclude-standard", "--", *files).split("\0")) - {""}
    return total + sum(_file_lines(Path(root) / f) for f in sorted(new))


def measure(state: dict, files: list[str], settings: dict, git=None) -> dict:
    """What this run changed against its limits: extra files, lines, whether it is over, and the report line."""
    declared = set(state.get("area") or []) | set(state.get("area_new") or [])
    extra = [f for f in files if f not in declared]
    lines = changed_lines(state["project"], files, git)
    max_files = settings.get("gates.scope.max_extra_files", 3)
    max_lines = settings.get("gates.scope.max_changed_lines", 0)
    over = []
    if len(extra) > max_files:
        over.append(f"more than {max_files} files outside the declared area")
    if max_lines > 0 and lines > max_lines:
        over.append(f"more than {max_lines} lines changed")
    message = (f"Scope: {len(extra)} files outside the declared area: {', '.join(extra) or 'none'}; "
               f"{lines} lines changed")
    return {"extra": extra, "lines": lines, "over": bool(over), "limits": over, "message": message}


def report_line(state: dict) -> str | None:
    """The run report's Scope line, when the last check found the run over a limit."""
    found = state.get("scope")
    if isinstance(found, dict) and found.get("over"):
        return found.get("message")
    return None


def _log_error(data_dir) -> None:
    try:
        with open(Path(data_dir) / "hook-errors.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} scope\n{traceback.format_exc()}\n")
    except OSError:
        pass


def after_stage(state: dict, settings: dict, data_dir, changed, git=None) -> str | None:
    """Check scope after a draft or fix stage. `changed` is a function returning the run's changed files.
    Returns the outcome to finish the run with, or None to go on. Never raises."""
    try:
        return _after_stage(state, settings, data_dir, changed, git)
    except Exception:
        _log_error(data_dir)
        return None


def _after_stage(state, settings, data_dir, changed, git) -> str | None:
    mode = settings.get("gates.scope.mode", "off")
    if mode not in MODE_ACTION or "area" not in state:  # a port has no declared area
        return None
    found = measure(state, changed(), settings, git)
    state["scope"] = found
    if not found["over"]:
        return None
    at_limit = settings.get("gates.scope.at_limit", "ask")
    stops = mode != "warn"
    ask = stops and at_limit == "ask"
    from . import gates
    ident = gates._ident("scope", f"{state.get('run_id', '')}\0{len(state.get('checks', []))}\0{state.get('rounds', 0)}")
    detail = f"{found['message'][len('Scope: '):]} (over: {'; '.join(found['limits'])})"
    action = "ask" if ask else "deny" if stops else "warn"
    decision = gates.Decision(action, detail, settings.get("gates.scope.notify", "conductor"),
                              OPTIONS if ask else [], "scope", ident)
    ctx = SimpleNamespace(settings=settings, data_dir=Path(data_dir), session=state["session"],
                          project=state["project"], nested=False)
    try:
        gates.record(decision, {"tool": "playbook", "input": {"command": "scope check after a draft or fix stage"}},
                     ctx, {"run": state.get("run_id", ""), "extra_files": len(found["extra"]),
                           "lines": found["lines"]})
    except Exception:  # the log is not the gate: the run still stops
        _log_error(data_dir)
    if not stops:
        return None
    if ask:
        return (f"scope: {detail}. Ask the user whether to raise gates.scope.max_extra_files or max_changed_lines, "
                f"or accept the extra files (gate call {ident}). A yes does not resume this run: it is finished. "
                "On a yes, raise the limit in the Orchestra settings (or declare the files in '## Files'), then "
                "start the run again")
    return f"scope: {detail}"
