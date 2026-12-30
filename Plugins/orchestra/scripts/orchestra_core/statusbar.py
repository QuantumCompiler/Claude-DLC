"""What the status line needs: the role names, and whether Orchestra is off, broken, or just let something through.

The mod in hooks/register.tsx asks for this every few seconds and works out which role is running from
the agent calls it sees. Local files only: no model call.
"""

from __future__ import annotations
from . import compact, drafter, phone

import json
import time
from calendar import timegm
from pathlib import Path

from . import settings as cfg
from .events import session_events

# Each Orchestra agent, and the setting that names it on the status line.
ROLE_SETTINGS = {
    "main": "roles.main",
    "orchestra-digest": "roles.reader",
    "orchestra-digest-deep": "roles.deep_reader",
    "orchestra-inventory": "roles.inventory",
    "orchestra-draft": "roles.draft",
    "orchestra-draft-strong": "roles.strong_draft",
    "orchestra-review": "roles.review",
    "orchestra-implement": "roles.draft",
    "orchestra-implement-strong": "roles.strong_draft",
    "orchestra-implement-review": "roles.review",
    "orchestra-build": "roles.draft",  # the old names, for a status line already running
    "orchestra-build-strong": "roles.strong_draft",
    "orchestra-build-review": "roles.review",
}

# Decisions where Orchestra deliberately let through something it would otherwise handle. Routine
# non-events (short output, small or non-text files, a ranged read) are left out: they happen constantly.
SKIPS = {
    ("gate", "declined"): {"second_attempt", "quiet_start", "read_directly", "edited"},
    ("digest", "declined"): {"read_directly", "model_setting", "request"},
    ("filter", "declined"): {"not_plain_output", "command_failed"},
    ("filter", "long_unlisted"): None,  # None: every one counts
}


def epoch(stamp: str) -> float:
    """An events.jsonl time (UTC, ...Z) as seconds since the epoch."""
    return float(timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")))


def _is_skip(e: dict) -> bool:
    key = (e.get("part"), e.get("action"))
    if key not in SKIPS:
        return False
    reasons = SKIPS[key]
    return reasons is None or e.get("reason") in reasons


def _last_skip(data_dir: Path, session: str) -> float | None:
    times = [epoch(e["t"]) for e in session_events(data_dir, session) if _is_skip(e) and e.get("t")]
    return max(times) if times else None


def _hook_error_since(data_dir: Path, since: float) -> str | None:
    """The newest hook failure logged since `since`: hook.py writes a local time and the hook's kind."""
    log = data_dir / "hook-errors.log"
    if not log.is_file():
        return None
    found = None
    for line in log.read_text(errors="replace").splitlines():
        head = line.split(" ", 1)
        try:
            at = time.mktime(time.strptime(head[0], "%Y-%m-%dT%H:%M:%S"))
        except (ValueError, IndexError):
            continue
        if at >= since:
            found = f"a {head[1] if len(head) > 1 else 'hook'} hook failed at {head[0]}; see {log}"
    return found


def _compact(data_dir: Path, project: Path | None, session: str, environ) -> dict | None:
    """{role, tokens} of a Conductor, Lead or Drafter session, read from the settings of the project it works for (a
    Drafter's own folder is a worktree, without them). None for any other session, or when it cannot be told."""
    try:
        project = drafter.placed_project(data_dir, session) or project
        role = compact.role_of(data_dir, project, session)
        if role is None:
            return None
        return {"role": role, "tokens": compact.tokens(cfg.load(data_dir, project, environ)["values"], role)}
    except Exception:  # never in the status line's way
        return None


def state(data_dir: Path, project: Path | None, session: str, since: float = 0.0, environ=None) -> dict:
    """{disabled, error, roles, skipped_at}: what the status line shows, before the running role is known. A
    Conductor, Lead or Drafter session also gets `compact`, its auto-compact number."""
    out = {"disabled": False, "error": None, "roles": {}, "skipped_at": None}
    try:
        values = cfg.load(data_dir, project, environ)["values"]
    except cfg.SettingsError as exc:
        out["error"] = str(exc)
        return out
    problems = cfg.load(data_dir, project, environ)["problems"]
    for agent, key in ROLE_SETTINGS.items():
        name = values.get(key)
        if not isinstance(name, str) or not name.strip():
            out["error"] = f"{key} must be a short name, not {json.dumps(name)}"
            return out
        out["roles"][agent] = name.strip()
    out["disabled"] = not values["enabled"]
    if phone.wanted(data_dir)[0]:
        out["phone"] = True  # the mod keeps the app running
    out["error"] = cfg.warning(problems[0]) if problems else _hook_error_since(data_dir, since)
    if not out["disabled"]:
        out["skipped_at"] = _last_skip(data_dir, session)
        found = _compact(data_dir, project, session, environ)
        if found:
            out["compact"] = found
    return out
