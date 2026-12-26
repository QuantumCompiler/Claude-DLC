"""Where a yes came from. A yes counts when it reaches Orchestra from the user's own Claude Code session (through its
hooks) or from the user's terminal. When that cannot be told, the answer is no and the gate asks again.

This makes a false yes harder and easier to see. It is not a wall: a session runs as the same user as Orchestra."""

from __future__ import annotations

import os
import subprocess

_NOT_CLAUDE = ("sh", "bash", "zsh", "dash", "ksh", "fish", "python", "ruby", "perl")


def chain() -> list[tuple[int, str]]:
    """(pid, program name) of each process above this one, nearest first. Empty when it cannot be read."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    table = {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            table[int(parts[0])] = (int(parts[1]), os.path.basename(parts[2].strip()))
    found, pid = [], os.getppid()
    while pid > 1 and pid in table and len(found) < 40:
        found.append((pid, table[pid][1]))
        pid = table[pid][0]
    return found


def from_hook(above: list, environ) -> str | None:
    """Why a yes arriving in this hook may not count, or None."""
    if not above:
        return "Orchestra could not see which program started the hook"
    pid, name = above[0]
    stated = str(pid) == environ.get("CLAUDE_PID", "") and not name.lower().startswith(_NOT_CLAUDE)
    if name != "claude" and not stated:
        return "the hook was not started by Claude Code"
    if len(above) < 2:
        return "the session has no parent program"
    if any(n == "claude" for _, n in above[1:]):
        return "the session was started by another session's command"
    if environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0" or environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
        return "nobody is attending this session"
    return None


def from_terminal(above: list) -> str | None:
    """Why a yes typed as a command may not count, or None: it has to be the user's own terminal."""
    if not above:
        return "Orchestra could not see which program ran this"
    if any(n == "claude" for _, n in above):
        return "it was run from inside a Claude session"
    return None


def app_refusal() -> str | None:
    """Why the app's buttons may not stand for the user, or None. Asked once, when the app's server starts: the
    app is started by Claude Code itself (the mod) or from the user's terminal, never by a command in a session."""
    above = chain()
    if from_terminal(above) is None or from_hook(above, os.environ) is None:
        return None
    return "this app was started by a command in a Claude session"


def refusal(how: str) -> str | None:
    """Why a yes that arrived `how` ("message", "question" or "terminal") may not be recorded, or None."""
    above = chain()
    return from_terminal(above) if how == "terminal" else from_hook(above, os.environ)
