"""Tickets set aside in Autonomous Mode, the rules of a run to the end of a release, and its closing report.

A ticket that waits for the user, or is stuck, is set aside with its reason so the others go on. The record is one file
a project in the user's data folder, leads/<project key>/aside.jsonl, one JSON line each; the latest line of a ticket is
the one in force. Setting a ticket aside, or taking it up again, is never a yes to anything.

For the app: `waiting(data_dir)` lists what waits for the user over every project; `listed(data_dir, project)` one
project's.

Standard library only. No model calls.
"""

from __future__ import annotations

import fcntl
import json
import re
import time
from pathlib import Path

from . import autonomous, project_key, release_budget

REASONS = {"waits": "waits for you", "check-failing": "a check is still failing",
           "no-rounds": "no fix rounds left", "over-scope": "over its scope", "merge-waits": "ready, the merge waits"}
FILE = "aside.jsonl"
TICKET_FOLDERS = ("docs/queue/tickets", "tickets")
_BLOCKED = re.compile(r"^blocked_by:[ \t]*\[([^\]]*)\]", re.M)


def on(data_dir, project) -> bool:
    return autonomous._on_for(data_dir, project)


def _name(ticket) -> str:
    return str(ticket or "").strip().lstrip("#")


def _file(data_dir, project) -> Path:
    return Path(data_dir) / "leads" / project_key.identify(str(project))["key"] / FILE


def _open(path: Path) -> list:
    """The tickets set aside in one record, the oldest first. A damaged line is left out."""
    latest: dict = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return []
    for line in lines:
        try:
            one = json.loads(line)
            ticket = one["ticket"]
            latest.pop(ticket, None)
            if not one.get("cleared"):
                latest[ticket] = one
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return list(latest.values())


def listed(data_dir, project) -> list:
    return _open(_file(data_dir, project))


def waiting(data_dir) -> list:
    """What waits for the user over every project and session, the oldest first: {t, project, ticket, reason, needs,
    branch, pr, session, app_session}. Reads only."""
    found = [one for path in sorted(Path(data_dir).glob(f"leads/*/{FILE}")) for one in _open(path)]
    return sorted(found, key=lambda one: str(one.get("t")))


def _append(data_dir, project, entry: dict) -> dict:
    path = _file(data_dir, project)
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "project": str(Path(project).resolve()), **entry}
    with open(path, "a", encoding="utf-8") as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        out.write(json.dumps(entry) + "\n")
    return entry


def add(data_dir, project, given: dict, environ) -> dict:
    """Set one ticket aside. ValueError says what is missing. Only while the mode is on."""
    if not on(data_dir, project):
        raise ValueError("Autonomous Mode is not on for this project: ask the user as usual")
    if not isinstance(given, dict):
        raise ValueError("give a JSON object with ticket, reason, needs, and branch or pr")
    text = {key: " ".join(str(given.get(key) or "").split()) for key in ("ticket", "reason", "needs", "branch", "pr")}
    text["ticket"] = _name(text["ticket"])
    if not text["ticket"] or not text["needs"]:
        raise ValueError("a set-aside ticket needs 'ticket' and 'needs' (what it needs from the user)")
    if text["reason"] not in REASONS:
        raise ValueError(f"'reason' is one of {', '.join(REASONS)}")
    return _append(data_dir, project, {**text, "session": environ.get("CLAUDE_CODE_SESSION_ID", ""),
                                       "app_session": environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")})


def clear(data_dir, project, ticket) -> bool:
    """Take a ticket up again. False when it was not set aside."""
    ticket = _name(ticket)
    if ticket not in {one["ticket"] for one in listed(data_dir, project)}:
        return False
    _append(data_dir, project, {"ticket": ticket, "cleared": True})
    return True


def _blocked_by(project, ticket: str) -> list:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", ticket) or ticket.startswith("."):
        return []
    for folder in TICKET_FOLDERS:
        try:
            text = (Path(project) / folder / f"{ticket}.md").read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        found = _BLOCKED.search(text)
        return [_name(word) for word in found.group(1).split(",") if word.strip()] if found else []
    return []


def held(data_dir, project, ticket) -> str:
    """Why a run does not take this ticket now, or "": it is set aside, or a ticket it depends on is."""
    ticket = _name(ticket)
    if not ticket:
        return ""
    aside = {one["ticket"]: one for one in listed(data_dir, project)}
    if not aside:
        return ""
    if ticket in aside:
        return f"set aside: {REASONS.get(aside[ticket].get('reason'), 'waits for you')}"
    seen, left = {ticket}, _blocked_by(project, ticket)
    while left:
        other = left.pop()
        if other in seen:
            continue
        if other in aside:
            return f"waits for ticket {other}, which is set aside"
        seen.add(other)
        left += _blocked_by(project, other)
    return ""


def listing(entries: list, projects: bool = False) -> str:
    lines = []
    for one in entries:
        where = ", ".join(filter(None, [f"branch {one['branch']}" if one.get("branch") else "",
                                        f"PR {one['pr']}" if one.get("pr") else ""]))
        lines.append(f"- {one.get('t')} ticket {one['ticket']}{' (' + one['project'] + ')' if projects else ''}: "
                     f"{REASONS.get(one.get('reason'), one.get('reason'))}. Needs: {one.get('needs')}"
                     + (f" ({where})" if where else ""))
    return "\n".join(lines) or "Nothing is set aside."


def _command(data_dir, project) -> str:
    return f'python3 "{autonomous.COMMAND}" --data "{data_dir}" --project "{project}" autonomous'


def rules(data_dir, project) -> str:
    """What a Lead, a Conductor and a conducted session are told about a run; "" while the mode is off."""
    if not on(data_dir, project):
        return ""
    command = _command(data_dir, project)
    return "\n".join([
        "Autonomous Mode is on: the run goes to the end of the release the user started.",
        "- Take the next ready ticket without asking; this replaces asking before the next one. Merging and releasing "
        "still follow their stop.",
        "- A ticket that waits for the user, or is stuck (a check still failing, no fix rounds left, over its scope), "
        "is set aside, not stopped on; go on with the others. A ticket that depends on a set-aside one waits. Every "
        "limit stays as it is, and setting aside is never a yes to anything.",
        f"- Set aside: `{command} aside add --file <a JSON file in your scratch folder>`, holding "
        f'{{"ticket": "...", "reason": "{"|".join(REASONS)}", "needs": "what the user must do", "branch": "...", '
        f'"pr": "..."}}. List: `{command} aside list`. Once the user has answered: `{command} aside clear --name '
        "<ticket>`. Keep a set-aside ticket's branch and worktree.",
        "- With the merging stop ticked, get the pull request ready first, then set the ticket aside as merge-waits.",
        "- If the app refuses to start a session, ask the user for that one start, once, and go on with the work that "
        "does not need it. Do not switch to another way of working by yourself.",
        "- At a usage limit the Plan limit gate decides. A run that stopped for it does not resume until the user says "
        "go.",
        f"- When no ready ticket is left, give one report (`{command} report`), then stop. The mode stays on; start "
        "nothing more until the user starts another release.",
    ])


def note(data_dir, project, reason: str) -> str:
    """The line added where a command refuses to go on; "" while the mode is off."""
    if not on(data_dir, project):
        return ""
    return (f"Autonomous Mode is on: set the ticket aside (`{_command(data_dir, project)} aside add`, reason {reason}) "
            "and go on with the others. The limit stays as it is.")


# Added to a gate's question in a project in the mode (gates.deny_reason).
GATE_NOTE = ("In Autonomous Mode: if the user does not answer, or this waits on them, set the ticket aside "
             "(`autonomous aside add`) and go on with the others. For a merge, get the pull request ready first.")


def _done(data_dir, project, since: float) -> list:
    """The jobs finished since the release started, of every plugin here."""
    from . import nest  # it imports this module

    folder = _file(data_dir, project).parent
    lines = []
    for path in sorted(folder.glob("*/jobs.jsonl")):
        try:
            jobs = nest.load_jobs(path)
        except nest.NestError:
            lines.append(f"- {path.parent.name}: its jobs file cannot be read")
            continue
        for job in jobs:
            when = job.get("done_at")
            if job["state"] == "done" and isinstance(when, (int, float)) and when >= since:
                pr = f", PR {job['pr']}" if job.get("pr") else ""
                lines.append(f"- {job.get('ticket') or job['id']} ({path.parent.name}{pr})")
    return lines


def report(data_dir, project) -> str:
    """The one report of a release: done, set aside, cost and the choices not yet read."""
    found = release_budget.figures(data_dir, project)
    since = release_budget._epoch(found["since"]) or 0
    cost = release_budget.words(found)
    choices = [f"- ticket {one['ticket']}: {one['chosen']}. Why: {one['why']}"
               for one in autonomous.unread_choices(data_dir, project)]
    return "\n".join([
        "Release report",
        "Done:", *(_done(data_dir, project, since) or ["- none"]),
        "Set aside:", listing(listed(data_dir, project)),
        f"Cost: {cost}.",
        "Choices not yet read:", *(choices or ["- none"]),
    ])
