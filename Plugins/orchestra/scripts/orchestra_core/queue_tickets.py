"""What the nest commands say about the tickets of a Charter queue kept in the repository: a reminder when a job starts
or finishes, and the jobs whose ticket disagrees with them. Words only: nothing here writes, refuses or asks.

A project has such a queue when .claude/charter/atlas.json names one (`source.kind` "files", its `dir`) and that
folder has a tickets/ folder. A job is linked to its ticket by the `ticket` number in the job's own record.

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

MOST_LINES = 10
_NUMBER = re.compile(r"\s*(?:ticket\s+)?#?(\d{1,9})\s*", re.I)
PUBLISH = "publish the atlas (/charter:run) in the same pass"


def queue(project) -> Path | None:
    """The project's folder of ticket files, or None."""
    try:
        root = Path(project).resolve()
        source = json.loads((root / ".claude" / "charter" / "atlas.json").read_text(encoding="utf-8"))["source"]
        if source["kind"] != "files":
            return None
        folder = (root / source["dir"] / "tickets").resolve()
        return folder if folder.is_relative_to(root) and folder.is_dir() else None
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return None


def _ticket(folder: Path, job: dict) -> dict | None:
    """{number, state, flagged} of the job's ticket file; None when the job has no ticket or there is no such file."""
    found = _NUMBER.fullmatch(str(job.get("ticket") or ""))
    if not found:
        return None
    number = found.group(1)
    for name in dict.fromkeys((number, number.zfill(3))):
        try:
            text = (folder / f"{name}.md").read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        front = text[3:].split("\n---", 1)[0] if text.startswith("---") else ""
        state = re.search(r"(?m)^state:[ \t]*[\"']?([a-z-]+)", front)
        flags = re.search(r"(?m)^flags:[ \t]*\[([^\]]*)\]", front)
        if not state:
            return None
        words = [word.strip().strip("\"'") for word in flags.group(1).split(",")] if flags else []
        return {"number": number, "state": state.group(1), "flagged": "in-progress" in words}
    return None


def _found(project, job: dict) -> dict | None:
    folder = queue(project)
    return None if folder is None else _ticket(folder, job)


def started(project, job: dict) -> str | None:
    """What to say when a job with a ticket gets a Drafter; None when nothing is to be done."""
    ticket = _found(project, job)
    if not ticket or (ticket["state"] == "open" and ticket["flagged"]):
        return None
    if ticket["state"] != "open":
        return (f"Tickets: ticket #{ticket['number']} is {ticket['state']} and job {job['id']} is starting. Update the "
                f"ticket and {PUBLISH}.")
    return f"Tickets: flag ticket #{ticket['number']} in-progress and {PUBLISH}."


def finished(project, job: dict) -> str | None:
    """What to say when a job with a ticket is accepted or was merged elsewhere; None when the ticket is not open."""
    ticket = _found(project, job)
    if not ticket or ticket["state"] != "open":
        return None
    return (f"Tickets: when the pull request of job {job['id']} is merged, close ticket #{ticket['number']}, or write "
            f"on it what is left, and {PUBLISH}.")


def disagreements(project, jobs: list) -> list:
    """One line for each job whose ticket does not show where the job stands."""
    folder = queue(project)
    if folder is None:
        return []
    tickets = [(job, _ticket(folder, job)) for job in jobs]
    # a ticket with a job still to finish is not expected to be closed yet
    unfinished = {ticket["number"] for job, ticket in tickets if ticket and job["state"] in ("todo", "running")}
    lines = []
    for job, ticket in tickets:
        if not ticket:
            continue
        number, state = ticket["number"], ticket["state"]
        if job["state"] == "running" and not job.get("paused") and state == "open" and not ticket["flagged"]:
            lines.append(f"job {job['id']} is at work and ticket #{number} is not flagged in-progress")
        elif job["state"] in ("todo", "running") and state != "open":
            lines.append(f"job {job['id']} is not finished and ticket #{number} is {state}")
        elif job["state"] == "done" and state == "open" and number not in unfinished:
            lines.append(f"job {job['id']} is done and ticket #{number} is still open")
    lines = list(dict.fromkeys(lines))
    if len(lines) > MOST_LINES:
        lines = lines[:MOST_LINES] + [f"and {len(lines) - MOST_LINES} more"]
    if not lines:
        return []
    return ["Tickets that disagree with their jobs (close or flag each once its pull request says so, then "
            f"{PUBLISH}):", *(f"  {line}" for line in lines)]
