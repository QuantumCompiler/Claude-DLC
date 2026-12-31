"""What the nest commands say about the tickets of a Charter queue kept in the repository: a reminder when a job starts
or finishes, and the jobs whose ticket disagrees with them. Words only: nothing here writes, refuses or asks.

A project has such a queue when .claude/charter/atlas.json names one (`source.kind` "files", its `dir`) and that
folder has a tickets/ folder. A job is linked to its ticket by the `ticket` number in the job's own record.

With one pull request per release (`conduct.pr_per` "release") a job has none of its own: it lands as a commit on the
release branch, so its ticket is closed and the atlas published then. A publish is what Charter's `atlas.py published`
records, in Charter's data folder, beside this plugin's.

Standard library only. No model calls.
"""

from __future__ import annotations

import calendar
import json
import re
import time
from pathlib import Path

from . import project_key, release_pr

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


def _publisher(project) -> str:
    """How this project publishes its atlas: a skill of its own named for it, else a release skill of its own that
    speaks of the atlas without naming /charter:run, else Charter's."""
    skills = Path(project) / ".claude" / "skills"
    own = sorted(path.parent.name for path in skills.glob("*/SKILL.md") if "atlas" in path.parent.name.lower())
    if own:
        return f"the project's own skill ({', '.join(own)})"
    other = None
    for name in release_pr.own_skills(project):
        try:
            text = (skills / name / "SKILL.md").read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        if "atlas" not in text:
            continue
        if "/charter:run" in text:
            return "/charter:run"
        other = other or name
    return f"the project's release skill ({other}), as it says to publish the atlas" if other else "/charter:run"


def _named(project) -> tuple:
    """(the queue's tickets folder, the built atlas's folder) as the project names them."""
    try:
        config = json.loads((Path(project) / ".claude" / "charter" / "atlas.json").read_text(encoding="utf-8"))
        out = str(config.get("out") or "").strip("/")
        return f"{config['source']['dir'].strip('/')}/tickets", f"{out}/" if out else ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "tickets", ""


def finished(project, job: dict, per: str = "job") -> str | None:
    """What to say when a job with a ticket is accepted or was merged elsewhere; None when the ticket is not open.
    `per` is conduct.pr_per."""
    ticket = _found(project, job)
    if not ticket or ticket["state"] != "open":
        return None
    number = ticket["number"]
    if per == "job":
        return (f"Tickets: when the pull request of job {job['id']} is merged, close ticket #{number}, or write on it "
                f"what is left, and {PUBLISH}.")
    folder, out = _named(project)
    return "\n".join([
        f"Tickets: job {job['id']} has no pull request of its own. As soon as its commit is on the release branch, do "
        "this yourself, in the same pass and before the next job goes to a Drafter (not at the merge, and without "
        "waiting for the Conductor):",
        f"  1. close ticket #{number} on the release branch: `state: closed`, and `in-progress` out of `flags`, in "
        f"{folder}/{number}.md (where work is left, write it on the ticket and leave it open);",
        f"  2. publish the atlas from the release branch with {_publisher(project)};",
        f"  3. commit the files the publish generates{f' ({out})' if out else ''} in the same command as the publish: "
        "a change left in the main checkout pauses open Drafters."])


def _last_publish(project, data_dir) -> float | None:
    """When the atlas of this project was last published, from Charter's records; None when there is none."""
    key = project_key.identify(project)["key"]
    latest = None
    for path in Path(data_dir).parent.glob("charter*/published/*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["project"] != key:
                continue
            at = calendar.timegm(time.strptime(record["time"], project_key.TIME_FORMAT))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        latest = at if latest is None else max(latest, at)
    return latest


def unpublished(project, data_dir, jobs: list) -> str | None:
    """The jobs of the latest batch that were accepted after the last publish on record, as a reminder to publish
    before the next job; None when there is none, no queue or no publish on record. For conduct.pr_per "release"."""
    folder = queue(project)
    if folder is None or not jobs:
        return None
    published = _last_publish(project, data_dir)
    if published is None:
        return None
    batch = max(job["batch"] for job in jobs)
    landed = []
    for job in jobs:
        if job["batch"] != batch or job["state"] != "done":
            continue
        at = max((d.get("accepted_at", 0) for d in job["drafters"] if d["state"] == "accepted"), default=0)
        ticket = _ticket(folder, job)
        if ticket and at >= published + 1:  # the record's time has whole seconds
            landed.append(f"job {job['id']} (ticket #{ticket['number']})")
    if not landed:
        return None
    if len(landed) > MOST_LINES:
        landed = landed[:MOST_LINES] + [f"and {len(landed) - MOST_LINES} more"]
    return (f"Tickets: publish the atlas first. Accepted after the last publish: {', '.join(landed)}. Once the commit "
            f"is on the release branch, close or update the ticket, publish from that branch with {_publisher(project)} "
            "and commit what it generates in the same command, before the next job goes to a Drafter.")


def disagreements(project, jobs: list, per: str = "job") -> list:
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
    when = "once its pull request says so" if per == "job" else "as soon as its commit is on the release branch"
    return [f"Tickets that disagree with their jobs (close or flag each {when}, then {PUBLISH}):",
            *(f"  {line}" for line in lines)]
