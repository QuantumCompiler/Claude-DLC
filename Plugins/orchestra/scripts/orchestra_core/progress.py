"""The progress box of a Conductor and a Lead: the items of the app's task list (update_plan), made from the jobs files,
and one reminder when the list a session last sent no longer shows where its jobs stand. The reminder is hook context
only: nothing here blocks, denies or asks.

Standard library only. No model calls.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import project_key

MOST_LINES = 12
DAY = 24 * 60 * 60
TOOL = "mcp__ccd_turn__update_plan"
WRAP_UP = "mcp__ccd_turn__wrap_up"
# What a Lead's brief says; the Conductor's rules and the Lead's say it in full (nest.md, "The progress box").
BRIEF = ("Progress box: keep the app's task list (mcp__ccd_turn__update_plan) as the rules file says under \"The progress "
         "box\": one line per ticket or step, the Drafter's short name in `session`; `nest progress --plugin <plugin>` "
         "prints its items.\nEnd each turn with one status line per ticket in work: ticket, Drafter, stage.")
# The same for a Lead that drafts with agents: they are no sessions, so a line names none.
BRIEF_AGENTS = ("Progress box: keep the app's task list (mcp__ccd_turn__update_plan) as the rules file says under \"The "
                "progress box\": one line per ticket or step, with no `session`; `nest progress --plugin <plugin>` "
                "prints its items.\nEnd each turn with one status line per ticket in work: ticket, stage.")


def short(plugin: str, tail: str) -> str:
    """The short session name a start is given, which a list item names its session by."""
    return re.sub(r"[^a-z0-9]+", "-", f"{plugin}-{tail}".lower()).strip("-")


def stage(job: dict, one: dict | None) -> str:
    if job.get("paused"):
        return "paused"
    own = _own(job)
    if own:
        listed, since = own
        return f"being written by the Lead since {since}" if listed else f"quiet since {since} (the Lead's own)"
    if job["state"] != "running":
        return {"todo": "waiting"}.get(job["state"], job["state"])
    if one is None:
        return "waiting to be drafted"
    if not one.get("area"):
        return "agent starting" if one.get("kind") == "agent" else "Drafter starting"
    result = one.get("result")
    if result:
        return "checked, to be accepted" if result.get("exit") == 0 else "being fixed"
    return "being checked" if one.get("diff") else "being written"


def _own(job: dict) -> tuple | None:
    """For a job its Lead does itself: (whether it still counts as worked on, the time to show); else None."""
    from . import nest, nest_tree  # they import this module

    if not nest.owned(job):
        return None
    _, listed, at = nest_tree.own_activity(job, job.get("lead"), time.time())
    return listed, nest.when_words(at)


def _label(job: dict) -> str:
    return str(job.get("ticket") or job.get("name") or job["id"])


def _listed(labels: list) -> str:
    text = ", ".join(labels[:8])
    return text + (f" and {len(labels) - 8} more" if len(labels) > 8 else "")


def _batches(data_dir, project, plugin: str | None) -> list:
    """The jobs of each plugin's latest batch."""
    from . import nest  # it imports this module

    folder = Path(data_dir) / "leads" / project_key.identify(project)["key"]
    found = []
    for path in sorted(folder.glob(f"{plugin or '*'}/jobs.jsonl")):
        jobs = nest.load_jobs(path)
        latest = max((job["batch"] for job in jobs), default=0)
        found += [job for job in jobs if job["batch"] == latest]
    return found


def _open(job: dict) -> dict | None:
    """The job's open record; one whose session the app has deleted is none."""
    from . import nest  # it imports this module

    return next((d for d in reversed(job["drafters"]) if d["state"] == "open" and not nest._lost(d)), None)


def _finished_at(job: dict) -> float:
    """When a finished job was recorded as finished; 0 when no time was."""
    times = [job.get("done_at"), *(d.get("accepted_at") for d in job["drafters"])]
    return max((t for t in times if isinstance(t, (int, float))), default=0)


def _session(job: dict, one: dict | None, conductor: bool) -> str | None:
    """The short name the item's session goes by. With only its id on record, a placeholder for the caller to fill in."""
    record = job if conductor else (one or {})
    if not conductor and record.get("kind") == "agent":  # on the Lead's own line: an agent is no session
        return None
    name = record.get("lead_short" if conductor else "short")
    ident = (record.get("lead") or record.get("lead_cli")) if conductor else record.get("session")
    # a Conductor's `lead_short` is made before its Lead starts, so it stands without an id
    return name or (f"<short name of {ident}>" if ident else None)


def items(jobs: list, conductor: bool, now: float | None = None) -> list:
    """The list's items: a Conductor's name each job's Lead in `session`, a Lead's its Drafter. Jobs finished within the
    last day are one line, or their count. At most MOST_LINES, with one `in_progress` while a job is unfinished."""
    since = (time.time() if now is None else now) - DAY
    finished, running, waiting = [], [], []
    for job in jobs:
        label = _label(job)
        if job["state"] == "done":
            if _finished_at(job) > since:
                finished.append(label)
            continue
        one = _open(job)
        item = {"content": f"{label}: {stage(job, one)}", "status": "pending"}
        name = _session(job, one, conductor)
        if name:
            item["session"] = name
        moving = job["state"] == "running" and not job.get("paused") or (_own(job) or (False,))[0]
        (running if moving else waiting).append((label, item))
    open_ones = running + waiting
    if open_ones:
        open_ones[0][1]["status"] = "in_progress"
    done = []
    if finished:
        said = f"{finished[0]}: done" if len(finished) == 1 else f"Done: {len(finished)} jobs"
        done = [("", {"content": said, "status": "completed"})]
    if len(done) + len(open_ones) > MOST_LINES:
        keep = MOST_LINES - len(done) - 1
        later = [label for label, _ in open_ones[keep:]]
        open_ones = open_ones[:keep] + [("", {"content": f"Then: {_listed(later)}", "status": "pending"})]
    return [item for _, item in done + open_ones]


def _view(data_dir, project, plugin: str | None, session: str | None) -> tuple:
    jobs = _batches(data_dir, project, plugin)
    led = [job for job in jobs if session and job.get("lead_cli") == session]
    conducted = [job for job in jobs if session and job.get("conductor_cli") == session]
    if led:
        return "Lead", led
    if conducted:
        return "Conductor", conducted
    return None, jobs


def for_session(data_dir, project, plugin: str | None, session: str | None) -> tuple:
    """(the role of `session`: "Conductor", "Lead" or None, its items). A session no job names gets the Lead's view of
    `plugin`'s jobs, and no role."""
    role, jobs = _view(data_dir, project, plugin, session)
    return role, items(jobs, role == "Conductor")


def _record(data_dir, session: str) -> Path:
    return Path(data_dir) / "nest" / "plans" / f"{hashlib.sha256(session.encode()).hexdigest()}.json"


def _stages(jobs: list) -> str:
    """One digest of where each unfinished job stands: it changes only when a stage does."""
    found = [(job["id"], stage(job, _open(job))) for job in jobs if job["state"] != "done"]
    return hashlib.sha256(json.dumps(sorted(found)).encode()).hexdigest()


def _kept(path: Path) -> dict | None:
    """The session's record; None when there is none or it cannot be read."""
    try:
        kept = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return kept if isinstance(kept, dict) else None


def _keep(path: Path, kept: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(kept))


def loaded(data_dir, session) -> None:
    """Note that `session` runs with the hook that records its lists: only such a session is ever reminded."""
    if isinstance(session, str) and session:
        path = _record(data_dir, session)
        _keep(path, _kept(path) or {})


def sent(data_dir, project, payload: dict) -> None:
    """After the list tool: keep what the jobs stood at when a whole list was sent; forget it when wrap_up ticked the
    list off. `advance` and `done` change no line's words, so they keep nothing. Either call shows the hook is loaded."""
    session, tool = payload.get("session_id"), payload.get("tool_name")
    if not isinstance(session, str) or not session:
        return
    path = _record(data_dir, session)
    kept = _kept(path) or {}
    if tool == WRAP_UP:
        kept.pop("digest", None)
    elif tool == TOOL and isinstance(payload.get("tool_input"), dict) and payload["tool_input"].get("items"):
        role, jobs = _view(data_dir, project, None, session)
        if role:
            kept = {**kept, "digest": _stages(jobs)}
    _keep(path, kept)


def reminder(data_dir, project, payload: dict, environ=None) -> str | None:
    """One reminder for a Conductor or Lead with unfinished jobs whose list is not up to date, not repeated until a
    stage changes; None otherwise, outside the desktop app, in a session not known to record its lists, and when anything
    cannot be read."""
    try:
        environ = os.environ if environ is None else environ
        session = payload.get("session_id")
        if not str(environ.get("CLAUDE_CODE_ENTRYPOINT", "")).startswith("claude-desktop") or not session:
            return None
        path = _record(data_dir, session)
        kept = _kept(path)
        if kept is None:
            return None
        role, jobs = _view(data_dir, project, None, session)
        found = items(jobs, role == "Conductor")
        if not role or all(item["status"] == "completed" for item in found):
            return None
        now = _stages(jobs)
        if now in (kept.get("digest"), kept.get("reminded")):
            return None
        _keep(path, {**kept, "reminded": now})
        return (f"Orchestra: your progress box is not up to date. Send it with {TOOL}, together with another call of "
                f"this turn, with these items: {json.dumps(found, ensure_ascii=False)}")
    except Exception:  # a reminder is never worth a failed turn
        return None
