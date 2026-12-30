"""Auto-compact per role: the `nest.compact_tokens.*` settings, which role a session has, and how full a context is
against its role's number.

Nothing here writes a file. The mod (hooks/register.tsx) puts a session's number in that session's own
CLAUDE_CODE_AUTO_COMPACT_WINDOW, so no settings file of Claude Code is touched and two sessions never share one.

Standard library only, Python 3.9 and later. No model calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import drafter, project_key

ROLES = ("conductor", "lead", "drafter")
KEYS = {role: f"nest.compact_tokens.{role}" for role in ROLES}
OWN = 0  # "Claude's own": the role is left alone
LEAST = 100_000  # Claude Code's own limit
_SESSION = re.compile(r"[A-Za-z0-9_-]{1,100}")


def allowed(value: int) -> bool:
    return value == OWN or value >= LEAST


def _records(path: Path) -> list:
    """The JSON objects of a jobs or spares file; a line that cannot be read is skipped, since nothing is written."""
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except (OSError, ValueError):
        return []
    found = []
    for line in lines:
        try:
            one = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(one, dict):
            found.append(one)
    return found


def note_conductor(data_dir, session) -> None:
    """Record that `session` read the conductor's rules, so conducts before it has briefed a Lead. Never raises."""
    if not (isinstance(session, str) and _SESSION.fullmatch(session)):
        return
    try:
        folder = Path(data_dir) / "conductors"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / session).touch()
    except OSError:
        pass


def session_refusal(values: dict, sets: dict, resets: list) -> str | None:
    """Why a session's own `settings --set` or `--reset` is refused: it may lower a role's number, not raise it or
    drop it. None when fine."""
    for key in KEYS.values():
        text = str(sets.get(key, "")).strip()
        lower = text.isdigit() and LEAST <= int(text) and (values[key] == OWN or int(text) <= values[key])
        if key in resets or (key in sets and not lower):
            return (f"{key}: a session does not raise its own auto-compact number. Change it on the Settings page, "
                    "or in your own terminal.")
    return None


def role_of(data_dir, project, session) -> str | None:
    """"drafter" for a session with a nested Drafter's mark; "lead" or "conductor" for one the project's jobs files
    name so; "conductor" for one that read the conductor's rules; else None."""
    if not (isinstance(session, str) and _SESSION.fullmatch(session)):
        return None
    try:
        mark = drafter.read_mark(drafter.mark_folder(data_dir) / f"{session}.json")
        if mark["session"] == session and mark.get("bench_run") is None and mark.get("cap_usd") is None:
            return "drafter"
    except (OSError, ValueError):
        pass
    if project is None:
        return None
    folder = Path(data_dir) / "leads" / project_key.identify(project)["key"]
    held = [one for name in ("jobs.jsonl", "spares.jsonl") for path in sorted(folder.glob(f"*/{name}"))
            for one in _records(path)]
    for role, key in (("lead", "lead_cli"), ("conductor", "conductor_cli")):
        if any(one.get(key) == session for one in held):
            return role
    return "conductor" if (Path(data_dir) / "conductors" / session).is_file() else None


def tokens(values: dict, role: str) -> int:
    """The role's number; OWN when it is left alone."""
    return values[KEYS[role]]


def counted_percent(percent: float, window: int | None, number: int) -> float:
    """`percent` of the model's whole `window` as a percent of what the session compacts at: `number`, or the window
    when the number is larger. Unchanged when the window is not known or the role is left alone."""
    if not window or window <= 0 or number == OWN:
        return percent
    return percent * window / min(number, window)
