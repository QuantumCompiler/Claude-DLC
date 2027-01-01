"""`orchestra.py nest <action>`: what a Conductor and a Lead keep and check when sessions are nested (the
`nest.enabled` setting): the jobs and handover files, a Lead's brief, each Drafter from its first prompt, through
being placed in the worktree the app made for it, its
rounds of fixes to its accepted work, handing its session the Lead's next job, moving a job up to Sonnet, and the Leads
that have stalled. A Drafter's mark holds a file area only while its job is open. Attempts to start a session are in
starts.py. The steps are in skills/conduct/references/nest.md.

The files are in the data folder, never in a repository: leads/<project key>/<plugin>/handover.md and jobs.jsonl (one
JSON object per job). A file that cannot be read or parsed makes the command fail; it is never replaced.

With nest.drafting "agents" (the default) a Lead drafts with agents of its own: one agent, one record (`kind`
"agent"), one worktree. `draft` prints the Agent call, `place` checks the worktree the app made for the agent and binds
it for the Drafter gate (agent_bind.py). There is no session, mark, title or spare. With `draft --workflow` the record is
one part of a job that a Workflow drafts: the gate binds that agent at its first edit, and `place` records it afterwards.

A spare is a Drafter started before it has a job, so that a job added later needs no start. Spares are kept beside the
jobs, in spares.jsonl, until `hand-over` gives one its first job; until then it has no file area.

Standard library only, Python 3.9 and later. No model calls. The check command given to draft is run by `check`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
import warnings
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from . import (agent_bind, aside, compact, drafter, models, progress, project_key, queue_tickets, release_pr, starts,
               titles)
from .model_names import model_name

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
RULES_FILE = PLUGIN_ROOT / "skills" / "conduct" / "references" / "nest.md"
COMMAND = PLUGIN_ROOT / "scripts" / "orchestra.py"
CONDUCTOR_MARK = "[orchestra: conductor-started session]"

_PLUGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}")
_JOB = re.compile(r"[A-Za-z0-9_.-]{1,60}")
_STATES = ("todo", "running", "done", "stopped")
FEW_JOBS = 3  # the most session starts a Lead tries while no start has worked on a new app version
MOST_IGNORED = 20000  # the most files git ignores that a Drafter's area may hold at draft
OUTPUT_LINES = 100  # how many of a check's last lines of output are printed
CHECK_TIMEOUT = 1800  # seconds

SETTINGS = ("nest.enabled", "nest.conductor_family", "nest.lead_family", "nest.drafter_family", "nest.haiku_kinds",
            "nest.drafter_permission_mode", "nest.max_rounds", "nest.parallel_drafters", "nest.batch_max_jobs",
            "nest.lead_refresh_percent", "nest.keep_drafters", "nest.keep_drafters_strict", "nest.standing_drafters",
            "nest.drafting", "nest.workflows", "nest.agent_rules", *compact.KEYS.values())
INTERRUPTED_AFTER = 30 * 60  # seconds without a line in an agent's transcript
AGENT_HEADER = "[orchestra: drafter]"
AGENT_READY = (f"Write the file {agent_bind.MARKER} (one line: ready) in your current folder, reply \"ready\" and call "
               "no other tool. The work comes in a message.")
AGENTS_LINE = ("Drafting: draft each job with agents of your own (`draft`, `place`, as the rules file says): one, or a "
               "few when parts of a job are different folders. No Drafter sessions and no spares.")
NO_WORKFLOW_LINE = "Do not use a Workflow to draft."
WORKFLOW_LINE = ("The user turned nest.workflows on: for a large job that splits well you may start one Workflow of at "
                 f"most {agent_bind.MOST_WORKFLOW} drafting agents.")
OWN_LINE = ("A job you do yourself: run `own --job <job>` before you start it, so that it is not shown as waiting; close "
            "it with `done-elsewhere` once its work is merged, or `drop` it to give it back.")

# Each action's required options (as argparse names them), and what a refusal of it says to do.
_NO_DRAFTER, _NO_WORK, _ACCEPT_NOTHING = "Start no Drafter.", "Give this Drafter no work.", "Accept nothing."
_NOTHING = "Nothing was changed."
ACTIONS = {
    "status": ((), _NOTHING),
    "title": (("role",), _NOTHING),
    "lead-brief": (("plugin", "jobs_file"), "Start no Lead."),
    "add-jobs": (("plugin", "jobs_file"), _NOTHING),
    "next": (("plugin",), _NO_DRAFTER),
    "own": (("plugin", "job"), _NOTHING),
    "draft": (("plugin", "job", "area", "source"), _NO_DRAFTER),
    "spare": (("plugin", "source"), _NO_DRAFTER),
    "started": (("plugin", "job", "session_id", "nested_under", "lead"), _NO_WORK),
    "place": (("plugin", "job"), _NO_WORK),
    "confirm": (("plugin", "job"), _NO_WORK),
    "diff": (("plugin", "job"), _ACCEPT_NOTHING),
    "explain": (("plugin", "job", "files"), _NOTHING),
    "check": (("plugin", "job"), _ACCEPT_NOTHING),
    "qa": (("plugin", "job"), _ACCEPT_NOTHING),
    "accept": (("plugin", "job"), _ACCEPT_NOTHING),
    "resume": (("plugin", "job"), "The job stays paused."),
    "hand-over": (("plugin", "job", "session_id", "area", "source", "branch"),
                  "Nothing was handed over: put that right, or use draft for a new Drafter"),
    "drop": (("plugin", "job"), _NOTHING),
    "park": (("plugin", "job"), _NOTHING),
    "restore": (("plugin", "session_id"), _NOTHING),
    "done-elsewhere": (("plugin", "job", "text"), _NOTHING),
    "note": (("plugin", "text"), _NOTHING),
    "jobs": (("plugin",), _NOTHING),
    "progress": (("plugin",), _NOTHING),
    "retitle": (("plugin", "job", "current", "activity"), "Leave the title as it is."),
    "drafters": (("plugin",), _NOTHING),
    "round": (("plugin", "job"), "Send nothing."),
    "move-up": (("plugin", "job"), _NO_DRAFTER),
    "start-result": (("result", "text"), _NOTHING),
    "starts": ((), _NOTHING),
    "fallback": ((), _NOTHING),
    "stalled": (("working",), _NOTHING),
}
_OPTION = {"jobs_file": "--jobs", "source": "--from"}


class NestError(Exception):
    """Why an action is refused."""


def _flag(name: str) -> str:
    return _OPTION.get(name, "--" + name.replace("_", "-"))


def _write(path: Path, text: str) -> None:
    """Replace `path` atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _read(path: Path) -> str:
    """The file's text; "" when there is none."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as exc:
        raise NestError(f"{path} cannot be read ({exc})") from None


def load_jobs(path: Path) -> list:
    """The jobs of a jobs file, [] when there is none; NestError when it cannot be read or parsed."""
    jobs = []
    for number, line in enumerate(_read(path).split("\n"), 1):
        if not line.strip():
            continue
        try:
            job = json.loads(line)
            if not (isinstance(job["id"], str) and job["state"] in _STATES and isinstance(job["batch"], int)
                    and isinstance(job["drafters"], list) and all(isinstance(d, dict) for d in job["drafters"])):
                raise ValueError("not a job")
        except (ValueError, KeyError, TypeError) as exc:
            raise NestError(f"{path} cannot be parsed (line {number}: {exc})") from None
        jobs.append(job)
    return jobs


def load_spares(path: Path) -> list:
    """The spares of a spares file, [] when there is none; NestError when it cannot be read or parsed."""
    spares = []
    for number, line in enumerate(_read(path).split("\n"), 1):
        if not line.strip():
            continue
        try:
            one = json.loads(line)
            if not (isinstance(one["id"], str) and one["state"] in ("open", "used", "dropped")
                    and isinstance(one["batch"], int)):
                raise ValueError("not a spare")
        except (ValueError, KeyError, TypeError) as exc:
            raise NestError(f"{path} cannot be parsed (line {number}: {exc})") from None
        spares.append(one)
    return spares


def unused_spares(data_dir, path: Path) -> list:
    """The spares of one spares file that never got a job, waiting or dropped, each with the folder and Claude Code id
    its mark names. A spare that was given a job is that job's Drafter and is left out."""
    found = []
    for one in load_spares(path):
        if one["state"] == "used":
            continue
        marks = drafter.marks_for(data_dir, one["id"])
        if len(marks) == 1:
            one = {**one, "cli": marks[0]["session"]}
            if isinstance(marks[0].get("cwd"), str):
                one["root"] = marks[0]["cwd"]
        found.append(one)
    return found


def spare_entries(data_dir, path: Path) -> list:
    """The started spares with no job, each in the shape of a job, for the cost of their sessions only."""
    return [{"id": one["id"], "state": "todo", "batch": one["batch"], "task": "A spare Drafter with no job",
             "drafters": [one], **{key: one[key] for key in ("lead", "lead_cli") if key in one}}
            for one in unused_spares(data_dir, path) if one.get("session")]


def _now() -> str:
    """The time a start is recorded with."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _own_session() -> str | None:
    """Claude Code's id of the session running this command, when the environment names it."""
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or None


def _record_lead(job: dict) -> bool:
    """Note this session as the job's Lead; True when the record changed."""
    session = _own_session()
    if not session or job.get("lead_cli") == session:
        return False
    job["lead_cli"] = session
    return True


class Store:
    """One project and plugin's jobs and handover files."""

    def __init__(self, data_dir, project: Path, plugin: str):
        if not _PLUGIN.fullmatch(plugin or ""):
            raise NestError(f"{plugin!r} is not a plugin id")
        self.plugin = plugin
        folder = Path(data_dir) / "leads" / project_key.identify(project)["key"] / plugin
        self.jobs_file = folder / "jobs.jsonl"
        self.handover_file = folder / "handover.md"
        self.spares_file = folder / "spares.jsonl"

    def spares(self) -> list:
        return load_spares(self.spares_file)

    def save_spares(self, spares: list) -> None:
        _write(self.spares_file, "".join(json.dumps(one) + "\n" for one in spares))

    def load(self) -> list:
        return load_jobs(self.jobs_file)

    def save(self, jobs: list) -> None:
        _write(self.jobs_file, "".join(json.dumps(job) + "\n" for job in jobs))

    def note(self, text: str) -> None:
        before = _read(self.handover_file)
        if before and not before.endswith("\n"):
            before += "\n"
        _write(self.handover_file, f"{before}- {text}\n")

    def find(self, job_id: str) -> tuple:
        """(every job, the one called `job_id`)."""
        jobs = self.load()
        for job in jobs:
            if job["id"] == job_id:
                return jobs, job
        raise NestError(f"{job_id!r} is not a job of {self.plugin} here")


def _agent(one: dict) -> bool:
    """Whether a Drafter record is a drafting agent's; one with no `kind` is a session's."""
    return one.get("kind") == "agent"


def _lost(one: dict) -> bool:
    """Whether an open Drafter record names a session the app has deleted: nothing waits for it. False whenever that
    cannot be told."""
    return not _agent(one) and one.get("state") == "open" and _app_gone(one.get("session"))


def result_words(job: dict) -> str:
    """How a finished job ended, in plain words, with its pull request or branch when one is recorded; "" for a job that
    is not finished or records nothing of it."""
    if job["state"] != "done":
        return ""
    if job.get("elsewhere"):
        return f"done elsewhere: {job['elsewhere']}"
    agents = [_agent(one) for one in job["drafters"] if one.get("state") == "accepted"]
    if not agents:
        return ""
    if all(agents):
        said = f"drafted by {'an agent' if len(agents) == 1 else 'agents'} and accepted"
    else:
        said = "drafted and accepted" if any(agents) else "drafted in a Drafter session and accepted"
    if job.get("pr"):
        return f"{said}, pull request {job['pr']}"
    return f"{said}, branch {job['branch']}" if job.get("branch") else said


def _current(job: dict, record: str | None = None) -> dict:
    """The job's open record called `record`; else its current Drafter: the last one that is neither accepted nor
    dropped. Parts of a job drafted by agents are open together, and then one is chosen by name."""
    opened = [found for found in job["drafters"] if found["state"] == "open"]
    if record:
        for found in opened:
            if found["id"] == record:
                return found
        raise NestError(f"job {job['id']} has no open Drafter {record}")
    if not opened:
        raise NestError(f"job {job['id']} has no open Drafter")
    if len(opened) > 1 and any(_agent(one) for one in opened):
        raise NestError(f"job {job['id']} has more than one open record ({', '.join(one['id'] for one in opened)}): "
                        "choose one with --record")
    return opened[-1]


def _overlap(one: str, other: str) -> bool:
    """Whether two folders of a repository, from its root, share files."""
    a, b = one.casefold(), other.casefold()
    return "." in (a, b) or a == b or a.startswith(b + "/") or b.startswith(a + "/")


def _freed(one: dict) -> bool:
    """Whether a Drafter record leaves its session free for a job: accepted, parked or restored, and not closed. A
    parked or restored record's state is `dropped`, so that older versions never hand it one."""
    return bool(one["state"] == "accepted" or one.get("parked") or one.get("restored")) and not one.get("closed")


def _committed_files(one: dict) -> list:
    """The files that differ between the commit a Drafter started from and its branch's tip; NestError when the branch
    does not hold that commit or one of them is outside its area."""
    tip = _rev(one["main"], "refs/heads/" + one["branch"])
    if not _is_ancestor(one["main"], one["start"], tip):
        raise NestError(f"{one['branch']} no longer holds the commit {one['id']} started from ({one['start']})")
    listed = _git(one["main"], "diff", "--name-only", "--no-renames", "-z", one["start"], tip)
    found = sorted(os.fsdecode(raw) for raw in listed.split(b"\0") if raw)
    outside = [path for path in found if not _inside(one["area"], one["root"], path)]
    if outside:
        raise NestError(f"{one['branch']} has commits outside the area of {one['id']}: "
                        f"{_printable(', '.join(outside))}")
    return found


def _all_drafters(folder: Path) -> list:
    """Every Drafter record of one project's jobs files, of every plugin, and every spare that has no job; NestError
    when a file cannot be read."""
    held = [d for path in sorted(folder.glob("*/jobs.jsonl")) for job in load_jobs(path) for d in job["drafters"]]
    data_dir = folder.parent.parent  # <data>/leads/<project key>
    return held + [one for path in sorted(folder.glob("*/spares.jsonl")) for one in unused_spares(data_dir, path)]


def relatives(data_dir, project, own: set, bare) -> tuple:
    """(the parents of the session known by the ids `own`, every Lead, Drafter and spare), as the project's jobs and
    spares files name them. `bare` makes an id comparable. A Lead's parent is its Conductor, a Drafter's its Lead.
    NestError when a file cannot be read."""
    def ids(record: dict, *keys) -> set:
        return {bare(record.get(key)) for key in keys} - {""}

    folder = Path(data_dir) / "leads" / project_key.identify(project)["key"]
    parents: set = set()
    workers: set = set()
    held = [(job, job["drafters"]) for path in sorted(folder.glob("*/jobs.jsonl")) for job in load_jobs(path)]
    held += [(one, [one]) for path in sorted(folder.glob("*/spares.jsonl")) for one in unused_spares(data_dir, path)]
    for record, drafters in held:
        lead = ids(record, "lead", "lead_cli")
        below: set = set()
        for one in drafters:
            below |= ids(one, "session", "cli", "marked")
        workers |= lead | below
        if own & lead:
            parents |= ids(record, "conductor", "conductor_cli")
        if own & below:
            parents |= lead
    return parents, workers


def _app_state(app_id) -> str | None:
    """What the app shows of a session: "open" (it has a record), "archived" (every record of it says isArchived),
    "gone" (its `deleted_<id>` file is there and no folder holds its record). None whenever that cannot be told: every
    folder of the app's sessions must be listed, and every record of the session read."""
    from . import nest_tree  # it imports this module
    if not (isinstance(app_id, str) and nest_tree._APP_ID.fullmatch(app_id)):
        return None

    def folders(path) -> list:
        with os.scandir(path) as entries:
            return [entry.path for entry in entries if entry.is_dir()]

    records, marked = [], False
    try:
        for account in folders(Path(nest_tree.APP_SUPPORT) / "claude-code-sessions"):
            for folder in folders(account):
                names = set(os.listdir(folder))
                if f"{app_id}.json" in names:
                    records.append(Path(folder) / f"{app_id}.json")
                marked = marked or "deleted_" + app_id[len("local_"):] in names
        archived = [json.loads(record.read_text(encoding="utf-8")).get("isArchived") is True for record in records]
    except (OSError, ValueError, AttributeError):
        return None
    if records:
        return "archived" if all(archived) else "open"
    return "gone" if marked else None


def _app_gone(app_id) -> bool:
    """Whether the app has deleted the session. False whenever that cannot be told."""
    return _app_state(app_id) == "gone"


def _open_leads(jobs: list) -> list:
    """The app ids of the Leads these jobs record whose session the app still has and does not show as archived. A Lead
    is known by its app id (`lead`) or by Claude Code's id (`lead_cli`)."""
    from . import nest_tree  # it imports this module
    held = [job for one in jobs for job in (one, *nest_tree._earlier(one))]
    apps = {job["lead"] for job in held if isinstance(job.get("lead"), str)}
    clis = {job["lead_cli"] for job in held if isinstance(job.get("lead_cli"), str)}
    if not apps and not clis:
        return []
    found = set()
    for path in (Path(nest_tree.APP_SUPPORT) / "claude-code-sessions").glob("*/*/local_*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if (path.stem in apps or record.get("cliSessionId") in clis) and record.get("isArchived") is not True:
                found.add(path.stem)
        except (OSError, ValueError, AttributeError, TypeError):
            continue  # only a warning rests on this
    return sorted(found)


def _same_folder(one: str, other: str) -> bool:
    """Whether two paths are one folder, however each is spelled."""
    if os.path.realpath(one) == os.path.realpath(other):
        return True
    try:
        return os.path.samefile(one, other)
    except (OSError, ValueError):
        return False


def _require_free(held: list, path: str, branch: str, matched: bool) -> None:
    """Refuse a folder that Drafter records name, unless every one of them is finished, its session is deleted or
    archived and the folder is on another branch than it had; and then only for a session the app has on record, with
    nothing at all in `git status`."""
    for one in held:
        if one.get("state") not in ("accepted", "dropped"):
            why = "that Drafter is not finished"
        elif _app_state(one.get("session")) not in ("gone", "archived"):
            why = "its session is not seen deleted or archived in the app"
        elif not (isinstance(one.get("branch"), str) and one["branch"]):
            why = "the branch it had there is not recorded"
        elif one["branch"].casefold() == branch.casefold():
            why = "the folder is still on the branch it had there"
        else:
            continue
        raise NestError(f"{path} is already another Drafter's worktree ({one.get('id')}, session "
                        f"{one.get('session') or 'not recorded'}): {why}")
    if not matched:
        raise NestError(f"{path} was another Drafter's worktree, and the app's record of the new session is not found")
    # _changed leaves nested checkouts out: in a folder that was used before, one may be what was left there.
    if _git(path, "status", "--porcelain", "-z", "--untracked-files=all"):
        raise NestError(f"{path} already holds changes")


def _batch(jobs: list) -> int:
    return max((job["batch"] for job in jobs), default=0)


def in_jobs(data_dir, session) -> bool:
    """Whether a jobs file names `session` as a Lead, or as the Conductor of an open job of its latest batch."""
    if not isinstance(session, str) or session in ("", "unknown"):
        return False
    for path in Path(data_dir).glob("leads/*/*/jobs.jsonl"):
        try:
            jobs = load_jobs(path)
        except (NestError, RecursionError):
            continue
        latest = _batch(jobs)
        if any(job.get("lead_cli") == session
               or (job.get("conductor_cli") == session and job["batch"] == latest
                   and job["state"] in ("todo", "running")) for job in jobs):
            return True
    return False


_RULES_SAID = b"Conductor settings in force:"  # how the output of `orchestra.py conduct` begins


def _ran_conduct(path) -> bool:
    """Whether a session's transcript holds, as a tool's result, the conductor's rules `orchestra.py conduct` prints."""
    try:
        with open(path, "rb") as handle:
            for line in handle:
                if _RULES_SAID not in line:
                    continue
                try:
                    content = json.loads(line.decode("utf-8", "replace"))["message"]["content"]
                    results = [b.get("content") for b in content
                               if isinstance(b, dict) and b.get("type") == "tool_result"]
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                for said in results:
                    if isinstance(said, list):
                        said = "\n".join(str(b.get("text", "")) for b in said if isinstance(b, dict))
                    if isinstance(said, str) and "Conductor settings in force:\n  unit" in said:
                        return True
    except (OSError, TypeError, ValueError):
        return False
    return False


def _briefed_as_conductor(data_dir, session: str) -> bool:
    """Whether any jobs file names `session` as a Conductor."""
    for path in Path(data_dir).glob("leads/*/*/jobs.jsonl"):
        try:
            jobs = load_jobs(path)
        except (NestError, RecursionError):
            continue
        if any(job.get("conductor_cli") == session for job in jobs):
            return True
    return False


def conductor_note(data_dir, payload: dict) -> str | None:
    """What to tell a Conductor that started something other than a Lead or a Drafter while nesting is on; None for
    every other session and start. It only informs. A session is a Conductor when a jobs file names it as one or its
    transcript holds the rules `conduct` printed."""
    given, session = payload.get("tool_input"), payload.get("session_id")
    if not isinstance(given, dict) or not isinstance(session, str) or given.get("initiation") == "offer":
        return None
    prompt = str(given.get("prompt") or "")
    if prompt.startswith(drafter.SENTINEL) or (prompt.startswith(CONDUCTOR_MARK) and "follow its Lead part." in prompt):
        return None
    if not (_briefed_as_conductor(data_dir, session) or _ran_conduct(payload.get("transcript_path"))):
        return None
    return (f"Orchestra: nesting is on (nest.enabled), and what you just started is neither a Lead nor a Drafter. A "
            f"Conductor hands out every piece of work through Leads, one-off jobs too. Read {RULES_FILE} and use "
            "`nest lead-brief` for the work you hand out from now on. Tell the user what you started.")


def _taken(jobs: list) -> int:
    """How many jobs this Lead batch has started on."""
    return sum(1 for job in jobs if job.get("ran") == _batch(jobs))


def _full(jobs: list, job: dict, limit: int) -> bool:
    return job.get("ran") != _batch(jobs) and _taken(jobs) >= limit


def _subject(job: dict) -> str:
    return job.get("ticket") or job.get("name") or job["id"]


def _elsewhere(job: dict) -> bool:
    """Whether the job was marked as done outside this nest (`done-elsewhere`). Its state is `done`, so that older
    versions read it."""
    return job["state"] == "done" and bool(job.get("elsewhere"))


def _state_words(job: dict) -> str:
    if _elsewhere(job):
        return f"done elsewhere: {job['elsewhere']}"
    # A pause is a key and not a state, so that older versions read the jobs file.
    return "paused" if job.get("paused") else job["state"]


def owned(job: dict) -> dict | None:
    """The job's `own` record while its Lead still does it itself, else None. Its state stays `todo`, so that older
    versions read it; a job that has since moved on (done, drafted, paused) is no longer the Lead's own."""
    held = job.get("own")
    if not (isinstance(held, dict) and job["state"] == "todo" and not job.get("paused")):
        return None
    return None if any(one.get("state") == "open" for one in job["drafters"]) else held


def when_words(value) -> str:
    """A recorded time as it is shown."""
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return "an unknown time"
    return at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _require_unpaused(job: dict) -> None:
    if job.get("paused"):
        raise NestError(f"job {job['id']} is paused: the main checkout changed outside its area. It goes on only after "
                        f"the user's yes: run resume --job {job['id']}, which says how to ask")


# ------------------------------------------------------------------ the work trees

def _git(tree, *args) -> bytes:
    try:
        done = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(tree), *args],
                              capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise NestError(f"git could not be run ({exc})") from None
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", "replace").strip().split("\n")[0]
        raise NestError(f"git {args[0]} failed in {tree} ({said})")
    return done.stdout


def _trees(area: str) -> tuple:
    """(the work tree that holds `area`, the repository's main checkout), as real paths."""
    top = os.fsdecode(_git(area, "rev-parse", "--show-toplevel")).rstrip("\n")
    common = os.fsdecode(_git(area, "rev-parse", "--path-format=absolute", "--git-common-dir")).rstrip("\n")
    if not top:
        raise NestError(f"{area} is not inside a git work tree")
    return os.path.realpath(top), os.path.realpath(os.path.dirname(common))


def _changed(tree: str) -> dict:
    """{path from the tree's root: status letters} of every changed and untracked file."""
    fields = iter(_git(tree, "status", "--porcelain", "-z", "--untracked-files=all").split(b"\0"))
    found = {}
    for entry in fields:
        if not entry:
            continue
        letters, path = entry[:2].decode("ascii", "replace"), os.fsdecode(entry[3:])
        if "R" in letters or "C" in letters:
            found[os.fsdecode(next(fields))] = letters
        # A nested checkout is its own tree, not a change of this one.
        if not (path.endswith("/") and os.path.exists(os.path.join(tree, path, ".git"))):
            found[path] = letters
    return found


def _hash(path: str) -> str:
    try:
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode):
            return "link:" + os.readlink(path)
        if not stat.S_ISREG(info.st_mode):
            return "other"
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    except FileNotFoundError:
        return "gone"
    except OSError as exc:
        raise NestError(f"{path} cannot be read ({exc})") from None
    return ("x:" if info.st_mode & 0o111 else "") + digest.hexdigest()


def _snapshot(tree: str) -> dict:
    return {path: _hash(os.path.join(tree, path)) for path in _changed(tree)}


def _inside(area: str, tree: str, path: str) -> bool:
    full = os.path.join(tree, path).rstrip("/")
    real = os.path.join(os.path.realpath(os.path.dirname(full)), os.path.basename(full))
    return real == area or real.startswith(area.rstrip(os.sep) + os.sep)


def _outside(one: dict) -> tuple:
    """(the files of the Drafter's work tree, those of the main checkout) outside the area that are not as they were
    when the Drafter was prepared, each from its tree's root."""
    trees = [(one["root"], one["baseline"]["work"])]
    if one["main"] != one["root"]:
        trees.append((one["main"], one["baseline"]["main"]))
    found = [[], []]
    for number, (tree, before) in enumerate(trees):
        for path in sorted(set(_changed(tree)) | set(before)):
            if not _inside(one["area"], tree, path) and _hash(os.path.join(tree, path)) != before.get(path):
                found[number].append(path)
    return found[0], found[1]


def _area_changes(one: dict) -> tuple:
    """({path: status letters} of the area's changes in the work tree, a digest of their content)."""
    changed = {p: s for p, s in _changed(one["root"]).items() if _inside(one["area"], one["root"], p)}
    content = sorted((p, _hash(os.path.join(one["root"], p))) for p in changed)
    return changed, hashlib.sha256(json.dumps(content).encode()).hexdigest()


def _ignored_names(one: dict) -> list:
    """The files git ignores in the area, from the work tree's root."""
    listed = _git(one["root"], "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", one["area"])
    found = []
    for path in (os.fsdecode(raw) for raw in listed.split(b"\0") if raw):
        # git names an ignored nested checkout as one folder.
        found += _files_under(one["root"], path) if path.endswith("/") else [path]
    return found


def _files_under(tree: str, folder: str) -> list:
    """Every file and symbolic link in a folder, from the tree's root, git's own `.git` apart."""
    def fail(exc):
        raise NestError(f"{exc.filename} cannot be read ({exc})")

    found = []
    for here, folders, files in os.walk(os.path.join(tree, folder), onerror=fail):
        links = [name for name in folders if os.path.islink(os.path.join(here, name))]
        found += [os.path.relpath(os.path.join(here, name), tree) for name in files + links if name != ".git"]
        folders[:] = [name for name in folders if name != ".git"]
    return found


def _hashes(tree: str, paths: list) -> dict:
    found = {path: _hash(os.path.join(tree, path)) for path in paths}
    return {path: digest for path, digest in found.items() if digest != "gone"}


def _ignored(one: dict) -> dict:
    return _hashes(one["root"], _ignored_names(one))


def _unexplained(one: dict) -> list:
    """The ignored files that are new or not as recorded."""
    known = one.get("ignored", {})
    return sorted(path for path, digest in _ignored(one).items() if known.get(path) != digest)


def _ignored_digest(found: dict) -> str:
    """One digest of the ignored files' names and contents, as `_ignored` gives them."""
    return hashlib.sha256(json.dumps(sorted(found.items())).encode()).hexdigest()


_NOT_RUN_CODE = 75  # a check command's "could not run, try again later"
_NO_SLOT = re.compile(r"^(?:(?:error|refused|GateError): )*no resource slot\b", re.I)


def _never_ran(lines: list, code: int) -> bool:
    """Whether the check says it did not run at all: exit code 75, or a last line saying no resource slot was free."""
    last = next((line.strip() for line in reversed(lines) if line.strip()), "")
    return code == _NOT_RUN_CODE or (code != 0 and bool(_NO_SLOT.match(last)))


def _unseen(one: dict) -> bool:
    """Whether the area holds content that neither `_area_changes` nor `_ignored` reads: a submodule, a nested checkout
    git does not ignore, or a changed path that is neither a file nor a link. A change there cannot be told, so no
    check result is kept."""
    root, area = one["root"], one["area"]
    staged = _git(root, "ls-files", "--stage", "-z", "--", area).split(b"\0")
    others = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", area).split(b"\0")
    return (any(entry.startswith(b"160000 ") for entry in staged)
            or any(path.endswith(b"/") for path in others)
            or any(_hash(os.path.join(root, path)) == "other" for path in _area_changes(one)[0]))


def _still_holds(one: dict, digest: str) -> bool:
    """Whether the recorded check result is for exactly what is in the area now: the changes `digest` names, and the
    ignored files as they were right after the check ran."""
    last = one.get("result")
    return bool(last and last.get("digest") == digest and last.get("ignored") == _ignored_digest(_ignored(one))
                and not _unseen(one))


def _rev(tree: str, name: str) -> str:
    """The commit `name` means in `tree`."""
    return _git(tree, "rev-parse", "--verify", "--end-of-options", name + "^{commit}").decode().strip()


def _branch_of(tree: str) -> str:
    return os.fsdecode(_git(tree, "rev-parse", "--abbrev-ref", "HEAD")).strip()


def _worktrees(main: str) -> list:
    """The real paths of the repository's work trees, as git lists them."""
    listed = _git(main, "worktree", "list", "--porcelain", "-z").split(b"\0")
    return [os.path.realpath(os.fsdecode(f[len(b"worktree "):])) for f in listed if f.startswith(b"worktree ")]


def _is_ancestor(tree: str, commit: str, of: str) -> bool:
    try:
        _git(tree, "merge-base", "--is-ancestor", commit, of)
    except NestError:
        return False
    return True


def _merged(one: dict) -> bool:
    """Whether deleting an accepted Drafter's session loses nothing: its worktree holds no uncommitted change and its
    branch is gone, or holds commits of its own that the main branch already has. False whenever that cannot be seen."""
    try:
        main, root, branch = one["main"], one["root"], one["branch"]
        if os.path.isdir(root) and _changed(root):
            return False
        try:
            tip = _rev(main, "refs/heads/" + branch)
        except NestError:
            return not os.path.isdir(root)
        if tip == one["start"]:
            return False
        for name in ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/heads/main", "refs/heads/master"):
            try:
                target = _rev(main, name)
            except NestError:
                continue
            return _is_ancestor(main, tip, target)
        return False
    except (NestError, KeyError, OSError):
        return False


def _printable(text: str) -> str:
    return text.encode("utf-8", "replace").decode("utf-8")


def _require_explained(one: dict) -> None:
    found = _unexplained(one)
    if found:
        raise NestError(f"files git ignores are new or changed: {_printable(', '.join(found))}: read them, then "
                        "explain --files, or drop the Drafter")


def _run(command: str, folder: str, timeout: int) -> tuple:
    """(the last lines of the command's output, its exit code, or None when it ran out of time)."""
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(command, shell=True, cwd=folder, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True)
        code = None
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            pass
        finally:
            if code is None:  # out of time, or interrupted: end the whole process group
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                proc.wait()
        out.seek(0)
        lines = [line.decode("utf-8", "replace").rstrip("\r\n") for line in deque(out, maxlen=OUTPUT_LINES)]
    return lines, code


def _syntax_errors(one: dict) -> list:
    """One line for each changed or new .py file of the area that does not compile: the file, the line and its text.
    compile() writes nothing."""
    found = []
    for path in sorted(_area_changes(one)[0]):
        full = os.path.join(one["root"], path)
        if not path.endswith(".py") or os.path.islink(full) or not os.path.isfile(full):
            continue
        try:
            source = Path(full).read_bytes()
        except OSError as exc:
            raise NestError(f"{full} cannot be read ({exc})") from None
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                compile(source, full, "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as exc:
            number = getattr(exc, "lineno", None)
            lines = source.decode("utf-8", "replace").split("\n")
            text = lines[number - 1].strip() if number and 0 < number <= len(lines) else ""
            said = getattr(exc, "msg", None) or str(exc)
            found.append(f"{path}, line {number or 'unknown'}: {text} ({said})")
    return found


def _committed_as(tree: str, commit: str, path: str) -> set:
    """What `path` holds in `commit`, in the form `_hash` gives: as git stores it, and as git would check it out."""
    entry = _git(tree, "ls-tree", "-z", commit, "--", path).split(b"\0")[0]
    if not entry:
        return {"gone"}
    mode, kind, ident = entry.split(b"\t")[0].split()
    if kind != b"blob":
        return {"other"}
    stored = _git(tree, "cat-file", "blob", ident.decode())
    if mode == b"120000":
        return {"link:" + os.fsdecode(stored)}
    prefix = "x:" if mode == b"100755" else ""
    checked_out = _git(tree, "cat-file", "--filters", f"{commit}:{path}")
    return {prefix + hashlib.sha256(content).hexdigest() for content in (stored, checked_out)}


def _was_committed(tree: str, start: str, tip: str, path: str, content) -> bool:
    """Whether a commit after `start` in the history of `tip` changed `path` and holds `content` there; with no content
    on record, whether such a commit changed `path` at all. A later commit may have moved or removed the file."""
    listed = _git(tree, "log", "--full-history", "--format=%H", f"{start}..{tip}", "--", path)
    commits = listed.decode().split()
    if content is None:
        return bool(commits)
    return any(content in _committed_as(tree, commit, path) for commit in commits)


def _change(tree: str, before: str, after: str, path: str):
    """(the file's mode in `after`, the lines added and removed from `before` to `after`), or None when that change has
    no lines to compare (none at all, a mode alone, or a binary file)."""
    diff = _git(tree, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--diff-algorithm=myers",
                "-U0", before, after, "--", path)
    lines, inside = [], False
    for line in diff.split(b"\n"):
        if line.startswith(b"@@"):
            inside = True
        elif inside and line.startswith((b"+", b"-")):
            lines.append(line)
    if not lines:
        return None
    return _git(tree, "ls-tree", "-z", after, "--", path).split(b" ")[0], lines


def _was_rewritten(tree: str, start: str, tip: str, path: str, content: str):
    """For work no commit of `tip`'s history holds as accepted, say after a rebase onto a change to the same file.
    "same": a commit holding `content` is still reachable or in a reflog, and one commit of `start..tip` adds and
    removes the same lines as that one does from `start`. "changed": such a commit is found but no such change.
    "never": no commit found holds the content."""
    every = _git(tree, "log", "--all", "--reflog", "--full-history", "--format=%H", f"^{start}", "--", path)
    held = [commit for commit in every.decode().split() if content in _committed_as(tree, commit, path)]
    if not held:
        return "never"
    wanted = [found for found in (_change(tree, start, commit, path) for commit in held) if found]
    listed = _git(tree, "log", "--full-history", "--format=%H", f"{start}..{tip}", "--", path)
    for commit in listed.decode().split():
        if _change(tree, commit + "^", commit, path) in wanted:
            return "same"
    return "changed"


def _diff_text(one: dict, changed: dict) -> str:
    root = one["root"]
    out = []
    tracked = sorted(p for p, letters in changed.items() if letters != "??")
    if tracked:
        out.append(_git(root, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "HEAD", "--",
                        *tracked).decode("utf-8", "replace").rstrip("\n"))
    for path in sorted(p for p, letters in changed.items() if letters == "??"):
        full = os.path.join(root, path)
        out.append(f"new file: {path}")
        if os.path.islink(full):
            out.append(f"(a symbolic link to {os.readlink(full)})")
        elif os.path.isfile(full):
            content = Path(full).read_bytes()
            out.append(f"(binary, {len(content)} bytes)" if b"\0" in content
                       else content.decode("utf-8", "replace").rstrip("\n"))
    text = "\n".join(out) or f"No changes in {one['area']}."
    return text.encode("utf-8", "replace").decode("utf-8")


# ------------------------------------------------------------------ actions

class Nest:
    def __init__(self, args, data_dir, values: dict, project: Path):
        self.args, self.data_dir, self.values, self.project = args, Path(data_dir).absolute(), values, project

    def store(self) -> Store:
        return Store(self.data_dir, self.project, self.args.plugin)

    def _aside_note(self, reason: str) -> str:
        """What Autonomous Mode wants where an action refuses to go on; "" while it is off."""
        return aside.note(self.data_dir, self.project, reason)

    def take_figures(self, jobs: list) -> None:
        """Keep the cost of these jobs' sessions. It never makes the command fail."""
        try:
            from . import nest_tree  # it imports this module
            nest_tree.take(self.data_dir, jobs)
        except Exception as exc:
            print(f"Cost figures were not kept: {type(exc).__name__}", file=sys.stderr)

    def gate_reason(self):
        return drafter.off_reason(self.values["enabled"])

    def require_gate(self) -> None:
        reason = self.gate_reason()
        if reason is not None:
            raise NestError(f"the Drafter gate is off ({reason})")

    def release_stop(self) -> str:
        """Why no new ticket is taken (Stop everything, or Autonomous Mode's release limit), or "" to go on."""
        from . import gates, stop_all  # late: only taking a ticket needs them

        if stop_all.holds(self.data_dir, self.project):
            return stop_all.words(self.data_dir)
        return gates.release_stop(self.data_dir, self.project, self.values, "a new ticket", _own_session() or "")

    def _chosen(self, job: dict) -> dict:
        return _current(job, getattr(self.args, "record", None))

    def _confirmed_agent(self, one: dict) -> dict:
        """The record of a placed agent, whose binding for the gate is as recorded."""
        if not one.get("area"):
            raise NestError(f"Not confirmed: {one['id']} has no worktree yet: run place first")
        reason = self.gate_reason()
        if reason is not None:
            raise NestError(f"Not confirmed: the Drafter gate is off ({reason})")
        try:
            binding = agent_bind.read(self.data_dir, one.get("agent_id"))
        except (OSError, ValueError):
            binding = None
        wanted = {"record": one["id"], "agent_id": one.get("agent_id"), "session_id": one.get("lead_cli"),
                  "root": one["root"], "area": one["area"]}
        if not binding or any(binding.get(key) != value for key, value in wanted.items()):
            raise NestError("Not confirmed: the gate's binding of this agent is missing or not as recorded: drop it")
        return one

    def confirmed(self, store: Store, jobs: list, job: dict) -> tuple:
        """(the current Drafter, its mark; None for an agent, which has none). Once confirmed, anything but that one
        mark closes a session Drafter to more work."""
        one = self._chosen(job)
        if _agent(one):
            return self._confirmed_agent(one), None
        if not one.get("area"):  # nothing is closed: it has had no work
            raise NestError(f"Not confirmed: {one['id']} has no worktree yet: run place first")
        reason, marks = self.gate_reason(), []
        if one.get("closed"):
            why = "this Drafter is closed to more work"
        elif reason is not None:
            why = f"the Drafter gate is off ({reason})"
        else:
            marks = drafter.marks_for(self.data_dir, one["id"])
            if len(marks) != 1:
                why = f"{len(marks) or 'no'} sessions are marked for {one['id']}"
            elif one.get("marked") and marks[0]["session"] != one["marked"]:
                why = f"the session marked for {one['id']} is not the one confirmed before"
            elif marks[0]["areas"] != [one["area"]]:
                why = "the mark's area is not the one given to draft"
            else:
                if not one.get("marked") or not one.get("cli"):
                    one["marked"], one["areas"] = marks[0]["session"], marks[0]["areas"]
                    one["cli"] = marks[0]["session"]
                    store.save(jobs)
                return one, marks[0]
        # A Drafter not yet confirmed whose mark is not there yet may be asked about again: it has had no work.
        if one.get("marked") or len(marks) > 0:
            one["closed"] = True
            store.save(jobs)
        raise NestError(f"Not confirmed: {why}")

    def checked(self, store: Store, jobs: list, job: dict) -> dict:
        """The current Drafter, confirmed, with nothing changed outside its area."""
        if job["state"] == "stopped":
            raise NestError(f"job {job['id']} is stopped: a file outside its area changed")
        one, _ = self.confirmed(store, jobs, job)
        if one.get("start") and _rev(one["root"], "HEAD") != one["start"]:
            raise NestError(f"the worktree {one['root']} is no longer at the commit the Drafter started from "
                            f"({one['start']}): nothing is committed there before accept")
        self.stop_if_outside(store, jobs, job, one)
        return one

    def stop_if_outside(self, store: Store, jobs: list, job: dict, one: dict) -> None:
        """Stop the job for a change outside the area in the Drafter's work tree. Pause it, or keep it paused, when the
        outside changes are all in the main checkout."""
        work, main = _outside(one)
        if work:
            job["state"] = "stopped"
            job.pop("paused", None)
            store.save(jobs)
            for part in job["drafters"]:  # no Workflow agent of a stopped job is given an area any more
                if part["state"] == "open" and part.get("workflow") and not part.get("area"):
                    agent_bind.withdraw(self.data_dir, part["lead_cli"], part["id"])
            outside = [os.path.join(one["root"], p) for p in work] + [os.path.join(one["main"], p) for p in main]
            said = self._aside_note("over-scope")
            raise NestError(f"job {job['id']} is stopped; changed outside its area: {', '.join(outside)}"
                            + (f". {said}" if said else ""))
        if main or job.get("paused"):
            paused = job.setdefault("paused", {"drafter": one["id"], "files": []})
            paused["files"] = sorted(set(paused["files"]) | set(main))
            self._ask_to_go_on(store, jobs, job, one)

    def _pause_call(self, job: dict, one: dict) -> tuple:
        """(the call id a yes is given to, {file of the main checkout: its content's hash now}). The id is made from the
        job, its Drafter, the files' names and their present content, so a later change asks again."""
        now = {path: _hash(os.path.join(one["main"], path)) for path in job["paused"]["files"]}
        from . import gates  # late: only a pause needs it
        subject = [project_key.identify(self.project)["key"], self.args.plugin, job["id"], one["id"], sorted(now.items())]
        return gates._ident("nest", json.dumps(subject)), now

    def _gate_context(self):
        return SimpleNamespace(data_dir=self.data_dir, project=self.project, session=_own_session() or "unknown")

    def _ask_to_go_on(self, store: Store, jobs: list, job: dict, one: dict) -> None:
        """Save the pause and refuse, naming the files and how the user says yes."""
        from . import gates  # late

        ident, _ = self._pause_call(job, one)
        names = _printable(", ".join(os.path.join(one["main"], p) for p in job["paused"]["files"]))
        if job["paused"].get("call") != ident:  # logged once: the yes is scoped to who asked
            reason = f"job {job['id']}: the main checkout changed outside the area: {names}"
            gates.record(gates.Decision("ask", reason, "conductor", ["go on", "do not go on"], "nest", ident),
                         {"tool": "nest", "input": {}}, self._gate_context())
            job["paused"]["call"] = ident
        store.save(jobs)
        raise NestError(f"job {job['id']} is paused; the main checkout changed outside its area: {names}. It goes on "
                        f"only after the user's yes: ask them, through the Conductor, with the question tool, naming "
                        f"these files, the question beginning `gate call {ident}`, options `Approve once` and `Do not "
                        f"go on`; then run resume --job {job['id']}")

    def resume(self) -> int:
        """Lift a pause on the user's recorded yes, and take the files as they are now as the new starting point."""
        store = self.store()
        jobs, job = store.find(self.args.job)
        if job["state"] == "stopped":
            raise NestError(f"job {job['id']} is stopped")
        if not job.get("paused"):
            raise NestError(f"job {job['id']} is not paused")
        one = next((d for d in job["drafters"] if d["id"] == job["paused"]["drafter"]), None)
        if one is None:
            raise NestError(f"the Drafter of the pause, {job['paused']['drafter']}, is not on record")
        if one["state"] == "open":
            work, main = _outside(one)
            if work:
                self.stop_if_outside(store, jobs, job, one)
            job["paused"]["files"] = sorted(set(job["paused"]["files"]) | set(main))
        from . import gates  # late

        ident, now = self._pause_call(job, one)
        if not gates.take_approval(self._gate_context(), ident):
            self._ask_to_go_on(store, jobs, job, one)
        one["baseline"]["main"].update(now)
        del job["paused"]
        store.save(jobs)
        print(_printable(f"Resumed: job {job['id']} goes on. Taken as they are now: {', '.join(now)}."))
        return 0

    def job_limit(self) -> tuple:
        """(the most Drafters a brief has a new Lead open, why). The jobs a Lead takes are held by nest.batch_max_jobs
        alone."""
        most = self.values["nest.batch_max_jobs"]
        if most > FEW_JOBS and starts.changed_version(starts.load(self.data_dir), starts.app_version()):
            return FEW_JOBS, "a new app version: take few jobs"
        return most, "nest.batch_max_jobs"

    def _require_starts_left(self) -> None:
        """While no start has worked on a new app version, a Lead tries at most FEW_JOBS of them there. A Drafter it
        already has takes a job with hand-over, which starts nothing and is not held by this."""
        attempts, running = starts.load(self.data_dir), starts.app_version()
        if not starts.changed_version(attempts, running):
            return
        version = running if running != starts.UNKNOWN or not attempts else attempts[-1].get("app")
        own = _own_session()  # unknown: every start on this version counts
        tried = sum(1 for a in attempts if a.get("app") == version and (not own or a.get("session") == own))
        if tried >= FEW_JOBS:
            free = "an unused spare" if self._strict() else "a free Drafter"
            raise NestError(f"a new app version: this Lead has tried {tried} session starts on it and none has worked "
                            f"there yet. A session start that works on this version lifts this; {free} still takes a "
                            "job with hand-over")

    def status(self) -> int:
        values = self.values
        on = values["enabled"] and values["nest.enabled"]
        why = "" if on else " (Orchestra is disabled)" if not values["enabled"] else " (nest.enabled)"
        print(f"Nesting: {'on' if on else 'off'}{why}")
        reason = self.gate_reason()
        print("Drafter gate: on" if reason is None else f"Drafter gate: off ({reason}). {_NO_DRAFTER}")
        print("Settings in force:")
        approved = models.approved(self.data_dir) if on else {}
        for key in SETTINGS:
            value = values[key]
            if key == "nest.agent_rules":
                shown = f"{len(value)} paragraph(s)" if value else "none"
            elif isinstance(value, bool):
                shown = "on" if value else "off"
            elif isinstance(value, list):
                shown = ", ".join(value) or "none"
            else:
                shown = str(value)
            if key.endswith("_family") and value in approved:
                shown += f" ({model_name(approved[value])})"
            print(f"  {key}: {shown}")
        jobs = []
        folder = Path(self.data_dir) / "leads" / project_key.identify(self.project)["key"]
        for path in sorted(folder.glob("*/jobs.jsonl")):
            try:
                jobs += load_jobs(path)
            except NestError as exc:
                print(exc)
        for line in queue_tickets.disagreements(self.project, jobs, self.values["conduct.pr_per"]):
            print(line)
        return 0

    def title(self) -> int:
        args = self.args
        if args.role == "conductor":
            print(titles.conductor())
            return 0
        if not args.plugin or not _PLUGIN.fullmatch(args.plugin):
            raise NestError("--plugin is needed")
        if args.role == "lead":
            print(titles.lead(args.plugin))
            return 0
        print(titles.drafter(args.plugin, args.ticket or args.name, args.activity or "", args.number, args.attempt,
                             args.moved_up))
        return 0

    def _given(self, plugin: str) -> tuple:
        """(the jobs, the user's words, the permissions) of the --jobs file."""
        try:
            given = json.loads(Path(self.args.jobs_file).read_text(encoding="utf-8"))
            entries, words = given["jobs"], given["user_words"]
            permissions = given.get("permissions") or []
            if entries == []:
                raise ValueError("no job is listed: a Lead is briefed with at least one, so that its first turn opens "
                                 "a Drafter")
            if not (isinstance(entries, list) and isinstance(words, str)
                    and isinstance(permissions, list) and all(isinstance(p, str) for p in permissions)):
                raise ValueError("jobs, user_words or permissions has the wrong shape")
            new = [self._entry(plugin, entry) for entry in entries]
        except (OSError, KeyError, TypeError, AttributeError) as exc:
            raise NestError(f"the jobs file {self.args.jobs_file} cannot be read ({type(exc).__name__}: {exc})") from None
        except titles.TitleError:
            raise
        except ValueError as exc:
            raise NestError(f"the jobs file {self.args.jobs_file} cannot be read ({exc})") from None
        if len({entry["id"] for entry in new}) != len(new):
            raise NestError("a job id is listed twice")
        return new, words, permissions

    def lead_brief(self) -> int:
        store = self.store()
        plugin = store.plugin
        new, words, permissions = self._given(plugin)
        jobs = store.load()
        _read(store.handover_file)
        batch = _batch(jobs) + 1
        still_open = _open_leads(jobs)  # read before the new batch takes the jobs from their Leads
        if still_open:  # nothing is written: a new batch would take that Lead's jobs from it, and add-jobs adds to it
            print(json.dumps({"note": (
                f"A {titles.lead(plugin)} is already there ({', '.join(still_open)}): give it the new jobs with "
                "add-jobs and start no other. Nothing was recorded. To replace it, archive that session and run "
                "lead-brief again.")}, indent=2))
            return 0
        by_id = {job["id"]: job for job in jobs}
        listed = []
        for entry in new:
            job = by_id.get(entry["id"])
            if job is None:
                job = {"id": entry["id"], "state": "todo", "drafters": []}
                jobs.append(job)
            # A new Lead: not known until it records itself. Who had the job before is kept for its cost.
            job.pop("own", None)  # the new Lead has not taken it up
            before = {key: job.pop(key) for key in ("lead", "lead_cli", "conductor", "conductor_cli") if key in job}
            if "lead" in before or "lead_cli" in before:
                job.setdefault("earlier", []).append({**before, "batch": job["batch"]})
            job.update(entry, batch=batch, lead_short=progress.short(plugin, "lead"))
            for key, name in (("conductor_cli", "CLAUDE_CODE_SESSION_ID"), ("conductor", "CLAUDE_CODE_HOST_SESSION_ID")):
                if os.environ.get(name):
                    job[key] = os.environ[name]
            listed.append(job)
        model = models.approved(self.data_dir)[self.values["nest.lead_family"]]
        prompt = self._brief(store, listed, words, permissions)
        store.save(jobs)
        made = {"title": titles.lead(plugin), "name": progress.short(plugin, "lead"), "model": model, "prompt": prompt}
        note = " ".join([*(f"{line}." for line in self._new_releases(listed)), self._unnamed_note(listed)]).strip()
        if note:  # said, not refused; a key, so that the output stays one JSON object
            made["note"] = note
        print(json.dumps(made, indent=2))
        return 0

    def add_jobs(self) -> int:
        """Add jobs to the batch of the Lead at work. The batch is not raised and no job's Lead is touched."""
        store = self.store()
        jobs = store.load()
        batch = _batch(jobs)
        if not batch:
            raise NestError(f"no Lead of {store.plugin} has been briefed here: use lead-brief")
        latest = [job for job in jobs if job["batch"] == batch]
        self._require_conductor(store, latest)
        new, words, _ = self._given(store.plugin)  # a message grants nothing: the file's permissions are not sent
        known = {job["id"] for job in jobs}
        taken = [entry["id"] for entry in new if entry["id"] in known]
        if taken:
            raise NestError(f"already in the jobs file: {', '.join(taken)}: a job there is never moved to this Lead, "
                            "so give a new job a new id")
        # who the batch's Conductor and Lead are, as far as its jobs record it
        known_by = {key: job[key] for job in latest for key in ("conductor_cli", "conductor", "lead_cli", "lead",
                                                           "lead_short") if job.get(key)}
        lead = known_by.get("lead")
        added = [{"id": entry["id"], "state": "todo", "drafters": [], **entry, **known_by, "batch": batch}
                 for entry in new]
        for line in self._new_releases(added):  # first: a job is held to the budget of the release it belongs to
            print(f"{line}.")
        stopped = self.release_stop()
        if stopped:
            raise NestError(f"no job was added: {stopped}")
        store.save(jobs + added)
        note = self._unnamed_note(added)
        if note:
            print(f"Note: {note}")
        print(f"Added to the Lead's batch: {', '.join(job['id'] for job in added)}.")
        print(f"Send the message below to the running Lead{f' ({lead})' if lead else ''} with SendMessage, as it "
              "stands.")
        print()
        how = ("The Conductor added these jobs to your batch. Run `jobs`: each is listed there. Take them with `next`, "
               "like the jobs of your brief, and draft each with an agent (`draft`): no session is started."
               if self._agents() else
               "The Conductor added these jobs to your batch. Run `jobs`: each is listed there, and so is a spare "
               "Drafter. Take them with `next`, like the jobs of your brief, and give each to a free Drafter, a spare or "
               "an accepted one, with `hand-over`, on a new branch from the current base: no start is needed.")
        print("\n".join([
            how, "",
            "Jobs:", *self._job_lines(added), "", *self._words_lines(words), "",
            "Permissions: those of your brief; this message allows nothing new. Before merging a job they do not "
            "cover, ask the Conductor.", *release_pr.brief_lines(self.values, self.project, added=True),
            *self._choice_lines()]))
        return 0

    def _new_releases(self, jobs: list) -> list:
        """One line for what each release of these jobs does to the budget's count (release_budget.py)."""
        lines = []
        for job in jobs:
            try:
                from . import release_budget  # late: only adding jobs needs it

                line = release_budget.conductor_release(self.data_dir, self.project, str(job.get("ticket") or ""),
                                                        _own_session() or "")
            except Exception as exc:  # the job is added all the same
                line = f"a release start could not be recorded ({type(exc).__name__})"
            if line and line not in lines:
                lines.append(line)
        return lines

    @staticmethod
    def _require_conductor(store: Store, latest: list) -> None:
        """Refuse a caller that is not the batch's Conductor. Where none was recorded, refuse a Lead or a Drafter."""
        own, app = _own_session(), os.environ.get("CLAUDE_CODE_HOST_SESSION_ID") or None
        clis = {job["conductor_cli"] for job in latest if job.get("conductor_cli")}
        apps = {job["conductor"] for job in latest if job.get("conductor")}
        if clis or apps:
            if own not in clis and app not in apps:
                raise NestError("only the Conductor of this batch adds jobs to it")
            return
        others = {job.get("lead_cli") for job in latest}
        others |= {one.get("cli") for one in _all_drafters(store.jobs_file.parent.parent)}
        if own and own in others:
            raise NestError("a Lead or a Drafter does not add jobs: the Conductor does")

    @staticmethod
    def _unnamed_note(jobs: list) -> str:
        unnamed = [job["id"] for job in jobs if job.get("name") == job["id"]]
        if not unnamed:
            return ""
        return (f"The name of {', '.join(unnamed)} is its id: give each job a name in plain words, which is what the "
                "app shows.")

    @staticmethod
    def _job_lines(jobs: list) -> list:
        lines = []
        for job in jobs:
            label = f"ticket {job['ticket']}, " if job.get("ticket") else f"{job['name']}, " if job.get("name") else ""
            state = "" if _state_words(job) == "todo" else f" [{_state_words(job)}]"
            lines += [f"- {job['id']} ({label}{job['activity']}){state}: {job['task']}", f"  Done when: {job['done']}"]
        return lines

    @staticmethod
    def _words_lines(words: str) -> list:
        return ["The user's words, quoted exactly:", "<user_words>", words, "</user_words>"]

    @staticmethod
    def _entry(plugin: str, entry: dict) -> dict:
        job_id = entry["id"]
        if not (isinstance(job_id, str) and _JOB.fullmatch(job_id) and job_id.strip(".")):
            raise ValueError(f"{job_id!r} is not a job id: up to 60 letters, digits, '_', '.' and '-'")
        done = entry["done"]
        if isinstance(done, list):
            done = "; ".join(str(item) for item in done)
        if not all(isinstance(v, str) and v.strip() for v in (entry["task"], entry["activity"], done)):
            raise ValueError(f"job {job_id} needs a task, an activity and what done is")
        titles.activity_word(plugin, entry["activity"])
        out = {"id": job_id, "task": entry["task"], "activity": entry["activity"], "done": done}
        for key in ("ticket", "name"):
            if entry.get(key) not in (None, ""):
                out[key] = str(entry[key])
        return out

    def _agents(self) -> bool:
        return self.values["nest.drafting"] == "agents"

    def _brief(self, store: Store, jobs: list, words: str, permissions: list) -> str:
        title = titles.lead(store.plugin)
        does = ("draft with agents of your own and check their work" if self._agents()
                else "direct Drafter sessions and check their work")
        lines = [
            CONDUCTOR_MARK,
            f"You are the {title}. A conductor session started you; you {does}.",
            f"First read {RULES_FILE} and follow its Lead part.",
            "",
            "Jobs:",
        ]
        lines += [*self._job_lines(jobs), "", *self._words_lines(words), "", "Permissions:"]
        lines += [f"- {p}" for p in permissions] or ["None: merge nothing."]
        lines += [*release_pr.brief_lines(self.values, self.project), "", self._drafters_line(jobs), OWN_LINE, "",
                  progress.BRIEF_AGENTS if self._agents() else progress.BRIEF, *self._choice_lines()]
        command = f'python3 "{COMMAND}" --data "{self.data_dir}" --project "{self.project}" nest'
        lines += ["", f"Handover file: {store.handover_file}", f"Jobs file: {store.jobs_file}",
                  f"Command prefix: {command}"]
        return "\n".join(lines)

    def _choice_lines(self) -> list:
        """What a Lead is told about choices: nothing unless Autonomous Mode is on for the project."""
        from . import autonomous  # late: only a brief and added jobs need it

        rule = autonomous.choice_rule(self.data_dir, self.project)
        return ["", rule] if rule else []

    def _drafters_line(self, jobs: list) -> str:
        """The Drafters a briefed Lead opens on its first turn; NestError when that would be none. With
        nest.keep_drafters_strict no accepted Drafter takes a later job, so the spares are opened besides the jobs'
        own. A Lead that drafts with agents opens none."""
        if self._agents():
            return f"{AGENTS_LINE} {WORKFLOW_LINE if self.values['nest.workflows'] == 'on' else NO_WORKFLOW_LINE}"
        waiting = [job for job in jobs if job["state"] in ("todo", "running")]
        own = min(len(waiting), self.values["nest.parallel_drafters"], self.job_limit()[0])
        standing = self.values["nest.standing_drafters"]
        spares = standing if self._strict() else max(0, standing - own)
        if not own + spares:
            raise NestError("this brief would start a Lead without a Drafter: none of its jobs is waiting, and "
                            "nest.standing_drafters is 0")
        parts = [f"one for each of {own} of the jobs above (`draft`)"] if own else []
        if spares:
            parts.append(f"{spares} spare with no job yet (`spare --from <base branch>`)")
        return (f"Drafters: open these on your first turn, as the rules file says: {' and '.join(parts)}. On any later "
                "turn where the app lets you start a session, open enough for all the jobs you have, up to "
                f"{self.values['nest.parallel_drafters']} (nest.parallel_drafters).")

    def _context_percent(self, role: str):
        """--context-percent against what the role compacts at, or None when it was not given. At the default limit
        of 100 the figure is taken as given: no context figure stops a session there."""
        percent = self.args.context_percent
        if percent is None or self.values["nest.lead_refresh_percent"] >= 100:
            return percent
        return compact.counted_percent(percent, self.args.context_window, compact.tokens(self.values, role))

    def _unpublished(self, jobs: list) -> str | None:
        """What to say before the next job when an earlier one landed after the last publish of the atlas; only with
        one pull request per release."""
        if self.values["conduct.pr_per"] == "job":
            return None
        return queue_tickets.unpublished(self.project, self.data_dir, jobs)

    def _interrupted(self, jobs: list) -> str:
        """This Lead's agents that were stopped, cut off or have written nothing for 30 minutes, "" when there are
        none."""
        own, found = _own_session(), []
        for job in jobs:
            for one in job["drafters"]:
                if not (own and _agent(one) and one["state"] == "open" and one.get("lead_cli") == own):
                    continue
                agent, binding = one.get("agent_id"), {}
                if not agent and one.get("workflow"):  # bound by the gate and not yet placed
                    try:
                        agent = agent_bind.claimed(self.data_dir, own, one["id"])
                    except (OSError, ValueError):
                        pass
                if agent:
                    try:
                        binding = agent_bind.read(self.data_dir, agent) or {}
                    except (OSError, ValueError):
                        binding = {}
                    written = []  # (when, transcript)
                    for meta in agent_bind.metas(own, agent):
                        log = agent_bind.log_of(meta)
                        try:
                            written.append((log.stat().st_mtime, log))
                        except OSError:
                            pass
                    at, log = max(written) if written else (None, None)
                    # a stop shows at once, whatever the hooks marked before it
                    if not (log and agent_bind.stopped(log)):
                        if binding.get("finished"):
                            continue
                        if not binding.get("interrupted") and log and time.time() - at < INTERRUPTED_AFTER:
                            continue
                elif time.time() - one.get("drafted_at", 0) < INTERRUPTED_AFTER:
                    continue
                root = one.get("root") or binding.get("root")
                try:
                    count = len(_changed(root)) if root else 0
                except NestError:
                    count = "unknown"
                found.append(f"{job['id']}: interrupted, {count} changed files in {root or 'no worktree yet'}")
        return "; ".join(found)

    def _tidy(self, jobs: list) -> None:
        """Remove the worktree and branch of an accepted or dropped agent whose work holds nothing that origin/main
        lacks: a clean worktree, without --force, and `git branch -d`. Whatever cannot be read is left."""
        held = {os.path.realpath(one["root"]) for job in jobs for one in job["drafters"]
                if one["state"] == "open" and one.get("root")}
        for one in (one for job in jobs for one in job["drafters"]):
            if not (_agent(one) and one["state"] in ("accepted", "dropped") and one.get("root") and one.get("branch")):
                continue
            try:
                root, main, branch = one["root"], one["main"], one["branch"]
                if (not os.path.isdir(root) or os.path.realpath(root) in held
                        or os.path.dirname(root) != os.path.join(main, ".claude", "worktrees")
                        or _branch_of(root) != branch
                        or _git(root, "status", "--porcelain", "-z", "--untracked-files=all")):
                    continue
                tip = _rev(main, "refs/heads/" + branch)
                if not _is_ancestor(main, tip, _rev(main, "refs/remotes/origin/main")):
                    continue
                _git(main, "worktree", "remove", root)
                _git(main, "branch", "-d", branch)
            except (NestError, OSError, KeyError):
                continue

    def next(self) -> int:
        store = self.store()
        jobs = store.load()
        self._tidy(jobs)
        past = "; ".join(self._retire(store, jobs, jobs))
        stuck = self._interrupted(jobs)

        batch = _batch(jobs)
        mine = "; ".join(f"{job['id']} (since {when_words(owned(job).get('since'))})"
                         for job in jobs if job["batch"] == batch and owned(job))

        def say_stuck() -> None:
            if mine:
                print(f"Your own, not handed out again: {mine}. Close each with done-elsewhere once its work is merged, "
                      "or drop it to give it back.")
            if past:
                print(f"Past sessions: {past}")
            if stuck:
                print(f"Interrupted: {stuck}")

        unpublished = self._unpublished(jobs)
        todo = [job for job in jobs if job["state"] == "todo" and job["batch"] == batch and not job.get("paused")
                and not owned(job)]
        paused = [job["id"] for job in jobs if job.get("paused") and job["batch"] == batch]
        mode = aside.on(self.data_dir, self.project)
        held = {}
        if mode:  # set aside, or depending on a set-aside ticket: the others go on
            held = {job["id"]: why for job in todo
                    if (why := aside.held(self.data_dir, self.project, job.get("ticket") or job["id"]))}
            todo = [job for job in todo if job["id"] not in held]
        left = ", ".join(job["id"] for job in todo) or "none"
        if paused:
            left += f" (paused until the user's yes: {', '.join(paused)})"
        percent, limit = self._context_percent("lead"), self.values["nest.lead_refresh_percent"]
        # a job that is given out says it in its JSON object
        over = percent is not None and percent >= limit
        if unpublished and (over or not todo or _full(jobs, todo[0], self.values["nest.batch_max_jobs"])):
            print(unpublished)
            unpublished = None
        if over:
            say_stuck()
            print(f"No next job: the context is at {percent:g} percent (nest.lead_refresh_percent {limit}). Report "
                  f"what is left: {left}.")
            return 1
        if not todo:
            say_stuck()
            print("No next job: none is waiting." +
                  (f" Paused until the user's yes: {', '.join(paused)}." if paused else ""))
            for job_id, why in held.items():
                print(f"Not taken: {job_id}, {why}.")
            if mode:
                print("Autonomous Mode: when no Drafter is at work either, give the one report (`autonomous report`) "
                      "and stop until the user starts another release.")
            return 1
        todo.sort(key=lambda j: bool(j.get("parked")))  # a job set aside for another comes after the rest
        job = next((j for j in todo if j.get("ran") == batch and not j.get("parked")), todo[0])
        if _full(jobs, job, self.values["nest.batch_max_jobs"]):
            if unpublished:
                print(unpublished)
            say_stuck()
            print(f"No next job: this Lead has taken {_taken(jobs)} jobs (nest.batch_max_jobs). Report what is left: "
                  f"{left}.")
            return 1
        stopped = self.release_stop()
        if stopped:
            if unpublished:
                print(unpublished)
            say_stuck()
            print(f"No next job: {stopped}. Waiting: {left}.")
            return 1
        if _record_lead(job):
            store.save(jobs)
        given = {key: job[key] for key in ("id", "task", "ticket", "name", "activity", "done") if key in job}
        print(json.dumps({**({"unpublished": unpublished} if unpublished else {}),
                          **({"past_sessions": past} if past else {}),
                          **({"interrupted": stuck} if stuck else {}), **({"own": mine} if mine else {}), **given,
                          "yourself": f"if you do this job yourself, first run own --job {job['id']}"}))
        return 0

    def own(self) -> int:
        """Record that the Lead does a waiting job itself, and since when. It adds no Drafter, gives no permission and
        counts toward no limit."""
        store = self.store()
        jobs, job = store.find(self.args.job)
        self._retire(store, jobs, [job])
        _require_unpaused(job)
        if job["state"] != "todo":
            raise NestError(f"only a todo job can be taken, and job {job['id']} is {_state_words(job)}")
        if job.get("parked"):
            raise NestError(f"job {job['id']} is parked")
        opened = [one["id"] for one in job["drafters"] if one["state"] == "open"]
        if opened:
            raise NestError(f"job {job['id']} has an open Drafter record ({', '.join(opened)}): accept or drop it first")
        stopped = self.release_stop()  # last, so a yes is used up only by a job that is taken
        if stopped:
            raise NestError(stopped)
        before = owned(job) or {}
        session = _own_session()
        job["own"] = {"since": before.get("since") or _now(), **({"lead_cli": session} if session else {})}
        if os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"):
            job["lead"] = os.environ["CLAUDE_CODE_HOST_SESSION_ID"]
        _record_lead(job)
        store.save(jobs)
        if not before:
            store.note(f"{datetime.now(timezone.utc):%Y-%m-%d} {job['id']}: the Lead does it itself")
        print(f"Yours: job {job['id']}, since {when_words(job['own']['since'])}. Close it with done-elsewhere once its "
              "work is merged, or drop it to give it back.")
        reminder = queue_tickets.started(self.project, job)
        if reminder:
            print(reminder)
        return 0

    def _give_back(self, store: Store, jobs: list, job: dict) -> int:
        """The Lead no longer does the job itself: it waits again."""
        del job["own"]
        store.save(jobs)
        store.note(f"{datetime.now(timezone.utc):%Y-%m-%d} {job['id']}: the Lead gave it back")
        print(f"Given back: job {job['id']} is no longer your own. It waits again.")
        return 0

    def _retire(self, store: Store, jobs: list, members: list) -> list:
        """Close the open records of `members` whose session the app has deleted, so that nothing waits for one: the
        record stays, with its cost and branch, and its job waits again. A paused or stopped job is left. One line for
        each."""
        said = []
        for job in members:
            if job.get("paused") or job["state"] == "stopped":
                continue
            for one in job["drafters"]:
                if not _lost(one):
                    continue
                self._close_mark(one)
                one.update(uncounted=True, dropped_for="its session was deleted in the app")  # not a failed try
                self._drop(job, one)
                branch = f" (its branch {one['branch']} may hold work)" if one.get("branch") else ""
                said.append(f"{job['id']}: {one['id']} is a past session, deleted in the app{branch}")
        if said:
            store.save(jobs)
            for line in said:
                store.note(f"{datetime.now(timezone.utc):%Y-%m-%d} {line}")
        return said

    def _planned(self, store: Store, jobs: list, job: dict) -> dict:
        """What the job's next Drafter record is made from, once the job may have one. Nothing is written."""
        args = self.args
        activity = args.activity or job["activity"]
        family = ("haiku" if f"{store.plugin}:{activity}" in self.values["nest.haiku_kinds"]
                  else self.values["nest.drafter_family"])
        if job["state"] in ("done", "stopped"):
            raise NestError(f"job {job['id']} is {_state_words(job)}")
        _require_unpaused(job)
        if _full(jobs, job, self.values["nest.batch_max_jobs"]):
            raise NestError(f"this Lead has taken {_taken(jobs)} jobs (nest.batch_max_jobs)")
        opened = [d["id"] for j in jobs for d in j["drafters"] if d["state"] == "open" and not _lost(d)]
        if getattr(args, "workflow", False):  # a Workflow's parts have their own limit, for each job
            parts = [d["id"] for d in job["drafters"] if d["state"] == "open" and d.get("workflow")]
            if len(parts) >= agent_bind.MOST_WORKFLOW:
                raise NestError(f"job {job['id']} has {len(parts)} open Workflow records, the most there may be "
                                f"({agent_bind.MOST_WORKFLOW})")
        elif len(opened) >= self.values["nest.parallel_drafters"]:
            raise NestError(f"{', '.join(opened)} is still open (nest.parallel_drafters "
                            f"{self.values['nest.parallel_drafters']}): accept or drop it first")
        folder = args.area.strip("/") if not os.path.isabs(args.area) else args.area
        if (os.path.isabs(folder) or folder != folder.strip() or ".." in folder.split("/")
                or any(ord(c) < 32 for c in folder)):
            raise NestError("--area is a folder inside the repository, from its root ('.' for all of it)")
        folder = os.path.normpath(folder or ".")
        _, main = _trees(str(self.project))
        try:
            start = _rev(main, "refs/heads/" + args.source)
        except NestError:
            raise NestError(f"{args.source!r} is not a local branch of {main}") from None
        kept = job.get("kept") or {}  # what a parked Drafter committed, and what it had used of its rounds
        if kept and not _is_ancestor(main, kept["commit"], start):
            raise NestError(f"job {job['id']} was parked with its work on {kept['branch']}, which {args.source} does "
                            f"not hold: use --from {kept['branch']}")
        if kept.get("moved_up"):
            family = "sonnet"
        spec = f"{start}^{{tree}}" if folder == "." else f"{start}:{folder}"
        try:
            kind = _git(main, "cat-file", "-t", spec).decode().strip()
        except NestError:
            kind = ""
        if kind != "tree":
            raise NestError(f"{folder} is not a folder in {args.source}")
        titles.activity_word(store.plugin, activity)
        # once a job was drafted with a routine that lists QA, a later try cannot leave it out
        routine = args.routine or job.get("qa_routine")
        qa = self._qa_of(routine, job, main) if routine else None
        number = len(job["drafters"]) + 1
        while drafter.marks_for(self.data_dir, f"{job['id']}-d{number}"):
            number += 1
        same = [d for d in job["drafters"] if d["activity"] == activity]
        gone = [d for d in same if d["state"] == "dropped"]
        tries = sum(1 for d in gone if not d.get("uncounted"))  # an older move-up's two records are one try
        one = {"id": f"{job['id']}-d{number}", "state": "open", "activity": activity, "area": None, "root": None,
               "folder": folder, "start": start, "from": args.source, "main": main, "check": args.check or "",
               "number": len(same) - len(gone) + 1, "attempt": tries + 1, "family": family, "rounds": 0,
               "findings": [], "ignored": {}, "baseline": {"work": {}, "main": _snapshot(main)}}
        if kept:
            one.update(rounds=kept["rounds"], findings=list(kept["findings"]))
            if kept.get("moved_up"):
                one["moved_up"] = True
        one["title"] = titles.drafter(store.plugin, _subject(job), activity, one["number"], one["attempt"],
                                      one.get("moved_up", False))
        if qa:
            one["qa"] = qa
        return {"record": one, "routine": routine if qa else None,
                "model": models.approved(self.data_dir)[family]}

    @staticmethod
    def _add_record(jobs: list, job: dict, planned: dict) -> None:
        if planned["routine"]:
            job["qa_routine"] = planned["routine"]
        job["drafters"].append(planned["record"])
        job["state"], job["ran"] = "running", _batch(jobs)
        job.pop("parked", None)
        job.pop("own", None)

    def draft(self) -> int:
        """Add a Drafter to the job and print how to start it. It has no file area until `place`."""
        args = self.args
        self.require_gate()
        if getattr(args, "workflow", False) and (not self._agents() or getattr(args, "replace", None)):
            raise NestError("--workflow is for nest.drafting \"agents\", and not with --replace: a single agent takes "
                            "a record over")
        if getattr(args, "workflow", False) and self.values["nest.workflows"] != "on":
            raise NestError("nest.workflows is off, as it is unless the user turns it on: draft with single agents")
        if self._agents() or getattr(args, "replace", None):
            return self._draft_agent()
        store = self.store()
        jobs, job = store.find(args.job)
        self._retire(store, jobs, [job])
        planned = self._planned(store, jobs, job)
        self._require_starts_left()
        one, model = planned["record"], planned["model"]
        activity = one["activity"]
        prompt = "\n".join([
            drafter.SENTINEL, f"job: {one['id']}", f"activity: {store.plugin}:{activity}", "",
            "Your file area is set after you start, and the work message names it.",
            'There is no work yet: call no tool. Reply "ready" and end your turn; the work comes in a message.'])
        one["short"] = progress.short(store.plugin, one["id"])
        self._add_record(jobs, job, planned)
        store.save(jobs)
        slug =one["short"]
        made = {"title": one["title"], "name": slug, "model": model,
                "permission_mode": self.values["nest.drafter_permission_mode"], "use_worktree": True,
                "source_branch": args.source, "branch_name": slug, "prompt": prompt}
        reminder = queue_tickets.started(self.project, job)
        if reminder:  # a key, so that the output stays one JSON object
            made["tickets"] = reminder
        unpublished = self._unpublished(jobs)
        if unpublished:
            made = {"unpublished": unpublished, **made}
        print(json.dumps(made, indent=2))
        return 0

    def _held(self, store: Store, jobs: list, job: dict, old: dict) -> str:
        """The commit a replaced agent's work stands at. Refused while its worktree holds anything uncommitted, or
        what was committed there leaves its area."""
        root, main = old.get("root"), old["main"]
        if not root:
            return old["start"]
        if os.path.isdir(root):
            self.stop_if_outside(store, jobs, job, old)
            if _git(root, "status", "--porcelain", "-z", "--untracked-files=all"):
                raise NestError(f"{root} holds uncommitted work: commit it with git -C \"{root}\" first")
            head = _rev(root, "HEAD")
        else:  # the app removes a worktree nothing changed in
            try:
                head = _rev(main, "refs/heads/" + old["branch"])
            except NestError:
                return old["start"]
        if not _is_ancestor(main, old["start"], head):
            raise NestError(f"the work of {old['id']} no longer holds the commit it started from ({old['start']})")
        listed = _git(main, "diff", "--name-only", "--no-renames", "-z", old["start"], head)
        outside = [path for path in (os.fsdecode(raw) for raw in listed.split(b"\0") if raw)
                   if not _inside(old["area"], old["root"], path)]
        if outside:
            raise NestError(f"commits of {old['id']} leave its area: {_printable(', '.join(outside))}")
        return head

    def _draft_agent(self) -> int:
        """Add an agent's record to the job and print the Agent call that starts it. It has no file area until
        `place`."""
        args = self.args
        own = _own_session()
        if not own:
            raise NestError("CLAUDE_CODE_SESSION_ID is not set, so an agent cannot be tied to this Lead")
        store = self.store()
        jobs, job = store.find(args.job)
        self._retire(store, jobs, [job])
        old = head = None
        if getattr(args, "replace", None):
            old = next((d for d in job["drafters"]
                        if d["id"] == args.replace and d["state"] == "open" and _agent(d)), None)
            if old is None:
                raise NestError(f"job {job['id']} has no open agent record {args.replace}")
        activity = f"{store.plugin}:{old['activity'] if old else args.activity or job['activity']}"
        tools = drafter.activity_tools(activity)
        if tools:  # before anything is dropped or recorded
            raise NestError(f"{activity} has extra tools ({', '.join(tools)}), which a drafting agent cannot be given: "
                            "do that part yourself, or draft the job with nest.drafting \"sessions\"")
        if old is not None:
            if os.path.normpath(args.area.strip("/") or ".") != old["folder"]:
                raise NestError(f"--replace keeps the folder of {old['id']}: use --area {old['folder']}")
            if old.get("workflow") and not old.get("root") and self._claimed(old):
                raise NestError(f"an agent has edited for {old['id']}: run place --record {old['id']} first, so that "
                                "its work is not left behind")
            head =self._held(store, jobs, job, old)
            old["uncounted"] = True  # not a failed try
            self._drop(job, old)
            args.activity, args.source = old["activity"], old["from"]
        planned = self._planned(store, jobs, job)
        one = planned["record"]
        if old is None:
            try:
                origin = _rev(one["main"], "refs/remotes/origin/main")
            except NestError:
                origin = None
            if origin and not _is_ancestor(one["main"], origin, one["start"]):
                raise NestError(f"{args.source} does not hold origin/main: merge or rebase it first, so that the agent "
                                "starts from the current origin/main")
        for path in sorted(store.jobs_file.parent.parent.glob("*/jobs.jsonl")):
            for other in (jobs if path == store.jobs_file else load_jobs(path)):
                for found in other["drafters"]:
                    if (_agent(found) and found["state"] == "open" and found["main"] == one["main"]
                            and _overlap(found["folder"], one["folder"])):
                        raise NestError(f"the folder {one['folder']} overlaps {found['folder']} of the open agent "
                                        f"record {found['id']} ({path.parent.name}): accept or drop that first")
        rules = list(self.values["nest.agent_rules"])
        one.update(kind="agent", lead_cli=own, rules=rules, drafted_at=time.time(),
                   short=progress.short(store.plugin, one["id"]))
        workflow = bool(getattr(args, "workflow", False))
        if workflow:
            if _rev(one["main"], "HEAD") != one["start"]:
                raise NestError(f"a Workflow's worktrees start from the HEAD of {one['main']}, which is not at "
                                f"{args.source}: draft with single agents instead, and do not move the main checkout")
            try:
                taken = agent_bind.pending(self.data_dir, own, one["id"]) is not None
            except ValueError:
                taken = True
            if taken:
                raise NestError(f"a Workflow record {one['id']} of this session is already pending")
            one["workflow"] = True
        if old is not None:
            one["start"] = head
            if not args.check:
                one["check"] = old["check"]
            carried = old.get("carried") or (old["start"] if head != old["start"] else None)
            if carried:
                one["carried"] = carried  # committed and not accepted: `diff` still shows it
            for key in ("rounds", "findings", "family", "moved_up", "earlier_rounds", "earlier_findings", "qa", "ask",
                        "move_up"):
                if key in old:
                    one[key] = old[key]
        if os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"):
            job["lead"] = os.environ["CLAUDE_CODE_HOST_SESSION_ID"]
        _record_lead(job)
        self._add_record(jobs, job, planned)
        if old is not None:
            self._close_mark(old)
        store.save(jobs)
        prompt = f"{AGENT_HEADER}\njob: {one['id']}\n\n" + "".join(f"{rule}\n\n" for rule in rules)
        if workflow:
            # after the save: the gate binds nothing that no record names
            agent_bind.write_pending(self.data_dir, {"record": one["id"], "job": job["id"], "session_id": own,
                                                     "folder": one["folder"], "main": one["main"],
                                                     "start": one["start"], "rules": rules})
            call = (f"agent(prompt, {{agentType: '{agent_bind.AGENT_TYPE}', isolation: 'worktree', "
                    f"model: '{one['family']}', label: '{one['short']}'}})")
            made = {"record": one["id"], "folder": one["folder"], "prompt": prompt, "call": call,
                    "next": ("draft every part first; then one Workflow that makes this call for each, with prompt "
                             "being this prompt as it stands and the part's task after it (no schema: the agent has no "
                             f"tool for one); when it has ended, place --job {job['id']} --record {one['id']} (no "
                             "--agent-id); then diff, check, accept, and commit with git -C")}
        else:
            made = {"agent": {"subagent_type": agent_bind.AGENT_TYPE, "model": one["family"], "isolation": "worktree",
                              "description": one["short"], "prompt": prompt + AGENT_READY},
                    "next": (f"call Agent with exactly this; then place --job {job['id']} --record {one['id']} "
                             "--agent-id <id>; then send it the task with SendMessage; then diff, check, accept, and "
                             "commit with git -C")}
        reminder = queue_tickets.started(self.project, job)
        if reminder:
            made["tickets"] = reminder
        unpublished = self._unpublished(jobs)
        if unpublished:
            made = {"unpublished": unpublished, **made}
        print(json.dumps(made, indent=2))
        return 0

    def _place_agent(self, store: Store, jobs: list, job: dict, one: dict) -> int:
        """Check the worktree the app made for the agent, bring it to the record's start and bind it for the gate.
        Anything that cannot be read is refused."""
        agent = self.args.agent_id
        if not _agent(one):
            raise NestError(f"{one['id']} is a session Drafter: place it with --path and --branch")
        if one.get("area"):
            raise NestError(f"{one['id']} already has its area ({one['area']})")
        if one.get("workflow"):
            if agent:
                raise NestError(f"{one['id']} is a Workflow record: place it with --record and no --agent-id")
            return self._place_workflow(store, jobs, one)
        if not agent_bind.valid_id(agent):
            raise NestError("place needs --agent-id, the id the Agent call gave")
        if _own_session() != one["lead_cli"]:
            raise NestError(f"only the Lead that drafted {one['id']} places it")
        records = _all_drafters(store.jobs_file.parent.parent)
        if (agent_bind.folder(self.data_dir) / f"{agent}.json").exists() or any(
                d.get("agent_id") == agent for d in records):
            raise NestError(f"the agent {agent} already has a record")
        metas = agent_bind.metas(one["lead_cli"], agent)
        if len(metas) != 1:
            raise NestError(f"{len(metas) or 'no'} meta files of agent {agent} are found under this session")
        tree, prompt = agent_bind.tree_of(metas[0]), agent_bind.first_prompt(metas[0])
        if tree is None or prompt is None:
            raise NestError(f"the meta file or the first prompt of agent {agent} cannot be read")
        lines = prompt.split("\n")
        header = lines[:lines.index("") if "" in lines else len(lines)]
        if header[:1] != [AGENT_HEADER] or f"job: {one['id']}" not in header:
            raise NestError(f"agent {agent} was not started for {one['id']}: use the prompt draft printed")
        if not all(rule in prompt for rule in one["rules"]):
            raise NestError(f"the prompt of agent {agent} lacks a paragraph of nest.agent_rules: use the prompt draft "
                            "printed, in a new agent")
        path = os.path.realpath(tree)
        if not os.path.isdir(path):
            raise NestError(f"the agent's worktree {path} is not there")
        top, main = _trees(path)
        if (top != path or main != one["main"] or path == main or path not in _worktrees(main)
                or os.path.dirname(path) != os.path.join(main, ".claude", "worktrees")):
            raise NestError(f"{path} is not a worktree of {one['main']} under its .claude/worktrees")
        if any(d["state"] == "open" and d.get("root") and _same_folder(d["root"], path) for d in records):
            raise NestError(f"{path} is already another Drafter's worktree")
        ready = b"?? " + agent_bind.MARKER.encode()
        listed = _git(path, "status", "--porcelain", "-z", "--untracked-files=all").split(b"\0")
        if any(entry and entry != ready for entry in listed):
            raise NestError(f"{path} already holds changes")
        if _rev(path, "HEAD") != one["start"]:
            _git(path, "reset", "--keep", one["start"])  # a fresh, clean worktree holds no work
            if _rev(path, "HEAD") != one["start"]:
                raise NestError(f"{path} could not be brought to {one['start']}")
        branch = _branch_of(path)
        if branch == "HEAD":
            raise NestError(f"{path} is on no branch")
        area = os.path.realpath(os.path.join(path, one["folder"]))
        import drafter_gate  # scripts/ is on the path
        if not (os.path.isdir(area) and drafter_gate._within(area, path) and drafter_gate._area(area) == area):
            raise NestError(f"{area} cannot be a file area")
        names = _ignored_names({"root": path, "area": area})
        names = [name for name in names if name != agent_bind.MARKER]
        if len(names) > MOST_IGNORED:
            raise NestError(f"{area} holds more than {MOST_IGNORED} files git ignores: choose a smaller area")
        marker = os.path.join(path, agent_bind.MARKER)
        if os.path.lexists(marker):
            os.remove(marker)
        if _changed(path):
            raise NestError(f"{path} already holds changes")
        one.update(area=area, root=path, branch=branch, agent_id=agent, ignored=_hashes(path, names))
        one["baseline"]["work"] = _snapshot(path)
        store.save(jobs)  # before the binding: the gate lets nothing be edited that no record names
        agent_bind.write(self.data_dir, {"record": one["id"], "agent_id": agent, "session_id": one["lead_cli"],
                                         "root": path, "area": area, "rules": one["rules"]})
        print(f"Placed: {one['id']} may edit {area} (branch {branch}). Now send the agent its task with SendMessage.")
        return 0

    def _claimed(self, one: dict) -> str | None:
        """The agent that took a Workflow record, None when none has; NestError when that cannot be read."""
        try:
            return agent_bind.claimed(self.data_dir, one["lead_cli"], one["id"])
        except (OSError, ValueError) as exc:
            raise NestError(f"the claim of {one['id']} cannot be read ({exc}): drop it") from None

    def _place_workflow(self, store: Store, jobs: list, one: dict) -> int:
        """Record the worktree of the Workflow agent the gate bound to this record. The gate saw it clean and at the
        start before its first edit, so nothing there is taken as a starting point: every change, and every file git
        ignores, is the agent's to be read."""
        if _own_session() != one["lead_cli"]:
            raise NestError(f"only the Lead that drafted {one['id']} places it")
        agent = self._claimed(one)
        if agent is None:
            raise NestError(f"no agent has taken {one['id']}: none edited for it. Drop it, or draft --replace it")
        try:
            binding = agent_bind.read(self.data_dir, agent)
        except (OSError, ValueError):
            binding = None
        if not binding or binding["record"] != one["id"] or binding["session_id"] != one["lead_cli"]:
            raise NestError(f"the gate's binding of agent {agent} is missing or not for {one['id']}: drop it")
        records = _all_drafters(store.jobs_file.parent.parent)
        if any(d.get("agent_id") == agent for d in records):
            raise NestError(f"the agent {agent} already has a record")
        metas = agent_bind.metas(one["lead_cli"], agent)
        if len(metas) != 1 or not agent_bind.of_workflow(metas[0]):
            raise NestError(f"the meta file of Workflow agent {agent} is not found under this session")
        tree = agent_bind.tree_of(metas[0])
        prompt = agent_bind.workflow_prompt(metas[0])
        if tree is None or prompt is None:
            raise NestError(f"the meta file or the first prompt of agent {agent} cannot be read")
        if prompt.split("\n")[:2] != [AGENT_HEADER, f"job: {one['id']}"] or not all(
                rule in prompt for rule in one["rules"]):
            raise NestError(f"the prompt of agent {agent} is not the one draft printed for {one['id']}: drop it")
        path = os.path.realpath(tree)
        if path != binding["root"] or not os.path.isdir(path):
            raise NestError(f"the agent's worktree {path} is not there, or is not the one the gate bound")
        top, main = _trees(path)
        if (top != path or main != one["main"] or path == main or path not in _worktrees(main)
                or os.path.dirname(path) != os.path.join(main, ".claude", "worktrees")):
            raise NestError(f"{path} is not a worktree of {one['main']} under its .claude/worktrees")
        if any(d["state"] == "open" and d.get("root") and _same_folder(d["root"], path) for d in records):
            raise NestError(f"{path} is already another Drafter's worktree")
        if _rev(path, "HEAD") != one["start"]:
            raise NestError(f"{path} is no longer at the commit the agent started from ({one['start']})")
        area = os.path.realpath(os.path.join(path, one["folder"]))
        import drafter_gate  # scripts/ is on the path
        if not (area == binding["area"] and os.path.isdir(area) and drafter_gate._within(area, path)
                and drafter_gate._area(area) == area):
            raise NestError(f"{area} cannot be a file area, or is not the one the gate bound")
        if len(_ignored_names({"root": path, "area": area})) > MOST_IGNORED:
            raise NestError(f"{area} holds more than {MOST_IGNORED} files git ignores: choose a smaller area")
        branch = _branch_of(path)
        if branch == "HEAD":  # a branch at the same commit, so that its work can be committed and found again
            branch = f"drafting-{agent}"
            _git(path, "switch", "-q", "-c", branch)
        one.update(area=area, root=path, branch=branch, agent_id=agent, ignored={})
        one["baseline"]["work"] = {}
        store.save(jobs)
        print(f"Placed: {one['id']} is agent {agent}, which may edit {area} (branch {branch}). Now diff and check it.")
        return 0

    def spare(self) -> int:
        """Add a Drafter that has no job and print how to start it. It has no file area until `hand-over`."""
        if self._agents():
            raise NestError("nest.drafting is \"agents\": there are no spares; draft the job with an agent")
        self.require_gate()
        store = self.store()
        jobs = store.load()
        batch = _batch(jobs)
        if not batch:
            raise NestError(f"no Lead of {store.plugin} has been briefed here")
        spares = store.spares()
        waiting = [one["id"] for one in spares
                   if one["state"] == "open" and one["batch"] == batch and not _app_gone(one.get("session"))]
        most = self.values["nest.standing_drafters"]
        if len(waiting) >= most:
            raise NestError(f"{', '.join(waiting) or 'no spare'} is waiting (nest.standing_drafters {most})")
        self._require_starts_left()
        _, main = _trees(str(self.project))
        source = self.args.source
        try:
            _rev(main, "refs/heads/" + source)
        except NestError:
            raise NestError(f"{source!r} is not a local branch of {main}") from None
        number = len(spares) + 1
        while drafter.marks_for(self.data_dir, f"spare-{store.plugin}-{number}"):
            number += 1
        one = {"id": f"spare-{store.plugin}-{number}", "state": "open", "batch": batch, "from": source, "main": main,
               "title": titles.spare(store.plugin, number)}
        _record_lead(one)
        model = models.approved(self.data_dir)[self.values["nest.drafter_family"]]
        prompt = "\n".join([
            drafter.SENTINEL, f"job: {one['id']}", "",
            "Your file area is set after you start, and the work message names it.",
            'There is no work yet: call no tool. Reply "ready" and end your turn; the work comes in a message.'])
        slug = one["short"] = progress.short(store.plugin, one["id"])
        store.save_spares([*spares, one])
        print(json.dumps({"title": one["title"], "name": slug, "model": model,
                          "permission_mode": self.values["nest.drafter_permission_mode"], "use_worktree": True,
                          "source_branch": source, "branch_name": slug, "prompt": prompt}, indent=2))
        return 0

    def _spare_named(self, store: Store, jobs: list) -> tuple:
        """(every spare, the one --job names) when it names no job; (None, None) otherwise."""
        if any(job["id"] == self.args.job for job in jobs):
            return None, None
        spares = store.spares()
        one = next((s for s in spares if s["id"] == self.args.job and s["state"] != "used"), None)
        return (spares, one) if one else (None, None)

    def _qa_of(self, name: str, job: dict, main: str) -> dict | None:
        """The QA a routine asks of a job's Drafters; None when its review gate does not list it."""
        from . import playbook, qagate, routines  # late: most actions need none of them

        routine = routines.load(name, Path(main), self.data_dir, kind="build")
        if not playbook.wants_qa(routine.get("review_gate", "")):
            return None
        if not job.get("ticket"):
            raise NestError(f"routine {name} lists QA, which tests a ticket, and job {job['id']} has none")
        ticket, file = qagate.ticket_file(Path(main), job["ticket"], Path(main))
        return {"routine": name, "ticket": ticket, "file": str(file), "sha256": qagate.digest(file), "passed": None,
                "runs": []}

    def qa(self) -> int:
        """Run Foundry's QA on the Drafter's worktree, after its check passed. The app's project is the main checkout,
        where the user's yes and qa.toml are; the commit under test is the worktree's."""
        from . import playbook, qagate  # late

        store = self.store()
        jobs, job = store.find(self.args.job)
        one = self.checked(store, jobs, job)
        ran = one["id"]
        if not one.get("qa"):
            raise NestError("this Drafter was drafted with no routine that lists QA")
        digest = one.get("diff")
        if digest != _area_changes(one)[1]:
            raise NestError("the area's content is not what diff last printed: run diff and read it")
        _require_explained(one)
        last = one.get("result")
        if not last or last["exit"] != 0 or last["digest"] != digest:
            raise NestError("the last recorded check is not a pass: run check")
        cap = playbook.default_cap(None, self.values)  # your own spending limit, when you set one
        one["qa"]["passed"] = None
        store.save(jobs)
        result = qagate.check(one["root"], one["main"], one["qa"], Decimal(cap) if cap else None)
        jobs, job = store.find(self.args.job)  # other commands may have written the jobs file meanwhile
        one = _current(job, ran if _agent(one) else None)
        if one["id"] != ran or _area_changes(one)[1] != digest:
            raise NestError(f"{ran} or its diff changed while QA ran: the result is not recorded")
        self.stop_if_outside(store, jobs, job, one)
        one["qa"]["passed"] = digest if result["verdict"] == "pass" else None
        one["qa"]["runs"].append({k: result[k] for k in ("verdict", "commit", "report", "cost")})
        store.save(jobs)
        report = f"Report: {result['report']}" if result["report"] else "No report."
        if result.get("saved"):
            report = f"{result['saved']}\n{report}"
        if result["verdict"] == "pass":
            print("Recorded: QA passed.")
        elif result["verdict"] == "fix":
            keys = ",".join(f["key"] for f in result["failures"])
            print(_printable(f"Recorded: QA failed. Send this to {one['id']}:\n{qagate.issues(result['failures'])}\n"
                             f"Then: round --job {job['id']} --findings {keys}"))
        else:
            print(_printable(f"Stop: ask the Conductor (QA could not check: {result['reason']})"))
            if self._aside_note("waits"):
                print(self._aside_note("waits"))
        print(report)
        return 0

    def place(self) -> int:
        """Record the worktree the app made for the current Drafter, and only then give its mark a file area. Every
        check comes before anything is written; an area, once set, is never changed."""
        args = self.args
        self.require_gate()
        store = self.store()
        jobs, job = store.find(args.job)
        if job["state"] == "stopped":
            raise NestError(f"job {job['id']} is stopped")
        _require_unpaused(job)
        one = self._chosen(job)
        if _agent(one) or getattr(args, "agent_id", None):
            return self._place_agent(store, jobs, job, one)
        missing = [_flag(name) for name in ("path", "branch") if getattr(args, name) in (None, "")]
        if missing:
            raise NestError(f"place needs {', '.join(missing)}")
        if one.get("area"):
            raise NestError(f"{one['id']} already has its area ({one['area']})")
        if not one.get("session"):
            raise NestError(f"no session is recorded for {one['id']}: run started first")
        marks = drafter.marks_for(self.data_dir, one["id"])
        if len(marks) != 1:
            raise NestError(f"{len(marks) or 'no'} sessions are marked for {one['id']}")
        mark = marks[0]
        if mark["areas"] or mark.get("bench_run") is not None or mark.get("cap_usd") is not None:
            raise NestError(f"the mark of {one['id']} already has a file area or is not a nested Drafter's")
        given = args.path
        if not os.path.isabs(given) or any(ord(c) < 32 for c in given) or not os.path.isdir(given):
            raise NestError("--path is the worktree's absolute path, as the app names it")
        path = os.path.realpath(given)
        if not isinstance(mark.get("cwd"), str) or os.path.realpath(mark["cwd"]) != path:
            raise NestError(f"the Drafter's session started in {mark.get('cwd') or 'an unrecorded folder'}, not in "
                            f"{path}")
        matched = self._match_app(one["session"], mark["session"], path)
        top, main = _trees(path)
        if top != path or main != one["main"] or path == main or path not in _worktrees(main):
            raise NestError(f"{path} is not a worktree of {one['main']} apart from its main checkout")
        others = _all_drafters(store.jobs_file.parent.parent)
        held = [d for d in others if isinstance(d.get("root"), str) and d["root"] and _same_folder(d["root"], path)]
        if held:
            _require_free(held, path, _branch_of(path), matched)
        head, branch = _rev(path, "HEAD"), _branch_of(path)
        if head != one["start"]:
            raise NestError(f"{path} is at {head}, not at {one['start']} of {one['from']}")
        if branch != args.branch or branch == "HEAD":
            raise NestError(f"{path} is on the branch {branch}, not {args.branch}")
        if _changed(path):
            raise NestError(f"{path} already holds changes")
        area = os.path.realpath(os.path.join(path, one["folder"]))
        import drafter_gate  # scripts/ is on the path
        if not (os.path.isdir(area) and drafter_gate._within(area, path) and drafter_gate._area(area) == area):
            raise NestError(f"{area} cannot be a file area")
        names = _ignored_names({"root": path, "area": area})
        if len(names) > MOST_IGNORED:
            raise NestError(f"{area} holds more than {MOST_IGNORED} files git ignores: choose a smaller area")
        one.update(area=area, root=path, branch=branch, ignored=_hashes(path, names))
        one["baseline"]["work"] = _snapshot(path)
        self._release(path, mark["session"])  # before the folder is recorded as this Drafter's
        store.save(jobs)
        self._write_mark({**mark, "areas": [area], "project": str(self.project)})
        print(f"Placed: {one['id']} may edit {area} (branch {branch}).")
        return 0

    def _mark_file(self, session: str) -> Path:
        import drafter_gate  # scripts/ is on the path
        return drafter.mark_folder(self.data_dir) / os.path.basename(drafter_gate._mark_path(session))

    def _write_mark(self, mark: dict) -> None:
        _write(self._mark_file(mark["session"]), json.dumps(mark))

    def _close_mark(self, one: dict) -> None:
        """A Drafter whose job is over has no file area and no extra tool, so it can edit nothing until it is handed
        another. The area it had is kept as `released`, by which the session's cost is still found. An agent's binding
        is removed."""
        if _agent(one):
            if one.get("workflow"):
                agent_bind.unbind(self.data_dir, one["lead_cli"], one["id"])
            agent_bind.remove(self.data_dir, one.get("agent_id"))
            return
        for mark in drafter.marks_for(self.data_dir, one["id"]):
            if mark["areas"] or mark["tools"]:
                had = {"released": mark["areas"]} if mark["areas"] else {}
                self._write_mark({**mark, "areas": [], "tools": [], **had})

    def hand_over(self) -> int:
        """Give a free Drafter's session the Lead's next job, in the folder it has, on the new branch the Lead made
        there: an accepted Drafter, or a spare, which is checked as `place` checks one. Every check comes before
        anything is written."""
        args = self.args
        if self._agents():
            raise NestError("nest.drafting is \"agents\": no session is handed a job; draft it with an agent")
        self.require_gate()
        store = self.store()
        jobs, job = store.find(args.job)
        session = args.session_id
        spares = store.spares()
        spare = next((s for s in spares if s.get("session") == session and s["state"] != "used"), None)
        mine = [(j, d) for j in jobs for d in j["drafters"] if d.get("session") == session]
        # a parked or restored Drafter taking back the job it had is given no second job
        latest = max(mine, key=lambda found: found[1].get("handed", 0), default=None)
        again = bool(latest and latest[0] is job and latest[1]["state"] == "dropped" and _freed(latest[1]))
        if spare is None and self._strict() and not again:
            raise NestError("nest.keep_drafters is on: a new job gets a new Drafter, or a spare that has had none")
        planned = self._planned(store, jobs, job)
        one = planned["record"]

        if not (mine or spare):
            raise NestError(f"{session} is not a Drafter of {store.plugin} here")
        known = sum(1 for d in _all_drafters(store.jobs_file.parent.parent) if d.get("session") == session)
        if known != len(mine) + (1 if spare else 0):
            raise NestError(f"{session} is also another plugin's Drafter")
        if spare:
            if spare["state"] != "open":
                raise NestError(f"{spare['id']} is {spare['state']}")
            before, last = spare, spare
        else:
            unfit = [d for _, d in mine if not _freed(d)]
            if unfit:
                raise NestError(f"only an accepted Drafter takes another job, and {unfit[0]['id']} is "
                                f"{'closed to more work' if unfit[0].get('closed') else unfit[0]['state']}")
            before, last = max(mine, key=lambda found: found[1].get("handed", 0))
        own = _own_session()
        if before["batch"] != _batch(jobs) or job["batch"] != _batch(jobs) or (
                own and before.get("lead_cli") and before["lead_cli"] != own):
            raise NestError(f"{last['id']} and job {job['id']} are not both this Lead's")
        if not (spare or again) and self.values["nest.keep_drafters"]:  # an unused spare is taken first
            free = self._free_spare(store, spares, _batch(jobs), own)
            if free:
                raise NestError(f"{free['id']} is a spare that has had no job: hand job {job['id']} to its session "
                                f"{free['session']} first, or drop the spare if it cannot take one")

        percent, limit = self._context_percent("drafter"), self.values["nest.lead_refresh_percent"]
        if percent is not None and percent >= limit:
            raise NestError(f"the Drafter's context is at {percent:g} percent (nest.lead_refresh_percent {limit}): "
                            "start a new Drafter")
        # at 100 no context figure stops a Drafter, so an unknown one does not either
        if percent is None and limit < 100 and len(mine) >= FEW_JOBS:
            raise NestError(f"the Drafter has had {len(mine)} jobs and its context was not given: start a new Drafter")

        if spare:  # it has no record of its folder: its one mark names it, as in place
            marks = drafter.marks_for(self.data_dir, spare["id"])
            if len(marks) != 1:
                raise NestError(f"{len(marks) or 'no'} sessions are marked for {spare['id']}")
            mark = marks[0]
            if mark["areas"]:
                raise NestError(f"the mark of {spare['id']} already has a file area")
            cwd = mark.get("cwd")
            if not (isinstance(cwd, str) and os.path.isabs(cwd) and os.path.isdir(cwd)):
                raise NestError(f"the worktree of {spare['id']} is not there")
            path, cli = os.path.realpath(cwd), mark["session"]
        else:
            path, cli = last.get("root"), last.get("cli")
            if not (isinstance(path, str) and os.path.isdir(path) and isinstance(cli, str) and cli):
                raise NestError(f"the worktree or the session of {last['id']} is not there")
        if _app_gone(session) or not self._match_app(session, cli, path):
            raise NestError(f"the app is not seen to still have the session {session}")
        if not spare:
            try:
                mark = drafter.read_mark(self._mark_file(cli))
            except (OSError, ValueError):
                raise NestError(f"the mark of {last['id']}'s session cannot be read") from None
        if mark["session"] != cli or mark.get("bench_run") is not None or mark.get("cap_usd") is not None:
            raise NestError(f"the mark of {last['id']}'s session is not a nested Drafter's")

        top, main = _trees(path)
        if top != path or main != one["main"] or path == main or path not in _worktrees(main):
            raise NestError(f"{path} is not a worktree of {one['main']} apart from its main checkout")
        if not spare:  # a spare has changed nothing
            self._require_committed(main, last)
        branch = _branch_of(path)
        if branch != args.branch or branch == "HEAD":
            raise NestError(f"{path} is on the branch {branch}, not {args.branch}")
        if any(str(d.get("branch")).casefold() == branch.casefold() for _, d in mine):
            raise NestError(f"{branch} is a branch an earlier job had: make a new one from {one['from']}")
        head = _rev(path, "HEAD")
        if head != one["start"]:
            raise NestError(f"{path} is at {head}, not at {one['start']} of {one['from']}")
        others = [d for d in _all_drafters(store.jobs_file.parent.parent)
                  if d.get("session") != session and isinstance(d.get("root"), str) and d["root"]
                  and _same_folder(d["root"], path)]
        if others:
            _require_free(others, path, branch, True)
        # as place: nothing at all in git status, nested checkouts included
        if _git(path, "status", "--porcelain", "-z", "--untracked-files=all"):
            raise NestError(f"{path} already holds changes")
        area = os.path.realpath(os.path.join(path, one["folder"]))
        import drafter_gate  # scripts/ is on the path
        if not (os.path.isdir(area) and drafter_gate._within(area, path) and drafter_gate._area(area) == area):
            raise NestError(f"{area} cannot be a file area")
        names = _ignored_names({"root": path, "area": area})
        if len(names) > MOST_IGNORED:
            raise NestError(f"{area} holds more than {MOST_IGNORED} files git ignores: choose a smaller area")

        stopped = self.release_stop()  # last, so a yes is used up only by a hand-over that is made
        if stopped:
            raise NestError(stopped)
        named = (spare or last).get("short")  # the session keeps the name it was started with
        if named:
            one["short"] = named
        # a spare's first job counts its session from the start
        one.update(session=session, area=area, root=path, branch=branch, ignored=_hashes(path, names), cli=cli,
                   marked=cli, areas=[area], handed=0 if spare else last.get("handed", 0) + 1,
                   since=(spare.get("since") if spare else None) or _now())
        one["baseline"]["work"] = _snapshot(path)
        if before.get("lead"):
            job["lead"] = before["lead"]
        _record_lead(job)
        if not job.get("kept"):  # a parked job's failed checks still count
            job["failed_checks"] = 0
        self._add_record(jobs, job, planned)
        self._release(path, cli)
        if spare:  # first, so that a failure between the two leaves a spare that takes no job
            spare.update(state="used", job=one["id"])
            store.save_spares(spares)
        store.save(jobs)
        kept = {key: value for key, value in mark.items() if key != "released"}
        activity = f"{store.plugin}:{one['activity']}"
        self._write_mark({**kept, "job": one["id"], "areas": [area], "activity": activity,
                          "tools": drafter.activity_tools(activity), "project": str(self.project)})
        reminder = queue_tickets.started(self.project, job)
        unpublished = self._unpublished(jobs)
        print(json.dumps({
            **({"unpublished": unpublished} if unpublished else {}),
            **({"tickets": reminder} if reminder else {}),
            "drafter": one["id"], "session_id": session, "model": planned["model"], "title": one["title"],
            "branch": branch, "area": area,
            "next": [f"set_session_model {session} to the model above",
                     f"set_session_title {session} to the title above",
                     f"run confirm --job {job['id']}",
                     "send one message with SendMessage that asks for one small edit inside the area and no more, then "
                     "check it with diff; send the rest only when it worked"]}, indent=2))
        return 0

    def _strict(self) -> bool:
        """Whether a Drafter that has had a job takes no other."""
        return self._keeps() and bool(self.values["nest.keep_drafters_strict"])

    def _keeps(self) -> bool:
        """nest.keep_drafters, which says nothing to a Lead that drafts with agents."""
        return not self._agents() and bool(self.values["nest.keep_drafters"])

    def _free_spare(self, store: Store, spares: list, batch: int, own: str | None) -> dict | None:
        """The first spare of this Lead that can be handed a job now, or None. One that is not started, or whose mark,
        folder or session is not there, does not count."""
        for one in spares:
            session = one.get("session")
            if one["state"] != "open" or not session or one["batch"] != batch:
                continue
            if own and one.get("lead_cli") and one["lead_cli"] != own:
                continue
            marks = drafter.marks_for(self.data_dir, one["id"])
            if len(marks) != 1 or marks[0]["areas"]:
                continue
            cwd = marks[0].get("cwd")
            if isinstance(cwd, str) and os.path.isdir(cwd) and _app_state(session) not in ("archived", "gone"):
                return one
        return None

    def _require_committed(self, main: str, last: dict) -> None:
        """Refuse unless every file the accepted Drafter changed is committed in the history of the branch it had, with
        the content it was accepted with (`contents`, which `accept` records; a record without it is checked by path),
        or with the same added and removed lines, as a rebase or a squash leaves it (`_was_rewritten`)."""
        changed = last.get("changed")
        if not (isinstance(changed, list) and last.get("branch") and last.get("start")):
            raise NestError(f"what {last['id']} changed is not recorded, so its commit cannot be checked")
        tip = _rev(main, "refs/heads/" + last["branch"])
        contents = last.get("contents") if isinstance(last.get("contents"), dict) else {}
        missing = [path for path in changed
                   if not _was_committed(main, last["start"], tip, path, contents.get(path))]
        why = {path: _was_rewritten(main, last["start"], tip, path, contents[path]) if contents.get(path) else "never"
               for path in missing}
        said = []
        for kind, words in (("never", "no commit holds it as it was accepted: commit it on that branch, then hand over "
                                      "again"),
                            ("changed", "it was committed, but no commit of that branch adds and removes the same "
                                        "lines (a rebase dropped or changed them, or they are split over commits): "
                                        "commit the accepted lines on that branch in one commit, or start a new "
                                        "Drafter")):
            paths = [path for path in missing if why[path] == kind]
            if paths:
                said.append(f"{_printable(', '.join(paths))}: {words}")
        if said:
            raise NestError(f"the work of {last['id']} is not committed on {last['branch']}. {'; '.join(said)}")

    def _release(self, path: str, session: str) -> None:
        """Take from every other session's mark the file areas inside `path`, which this session's Drafter now has.
        What they were is kept as `released`, by which the session's cost is still found."""
        import drafter_gate  # scripts/ is on the path
        for file in sorted(drafter.mark_folder(self.data_dir).glob("*.json")):
            try:
                mark = drafter.read_mark(file)
            except (OSError, ValueError):
                continue  # the gate refuses a session whose mark cannot be read
            kept = [area for area in mark["areas"] if not drafter_gate._covers(path, area)]
            if mark["session"] != session and kept != mark["areas"]:
                _write(file, json.dumps({**mark, "areas": kept, "released": mark["areas"]}))

    def _match_app(self, app_id: str, session: str, path: str) -> bool:
        """Where the app keeps a file for the session `started` recorded, it must name this mark's session and this
        folder. Whether there was such a file."""
        from . import nest_tree  # it imports this module
        if not nest_tree._APP_ID.fullmatch(app_id):
            return False
        matched = False
        base = Path(nest_tree.APP_SUPPORT) / "claude-code-sessions"
        for found in sorted(base.glob(f"*/*/{app_id}.json")):
            try:
                held = json.loads(found.read_text(encoding="utf-8"))
                cli, cwd = held["cliSessionId"], held["cwd"]
                same = cli == session and os.path.realpath(cwd) == path
            except (OSError, ValueError, KeyError, TypeError):
                raise NestError(f"the app's record of {app_id} cannot be read") from None
            if not same:
                raise NestError(f"the app has {app_id} as another session or folder")
            matched = True
        return matched

    def round(self) -> int:
        args = self.args
        found = list(dict.fromkeys(k.strip() for k in (args.findings or "").split(",") if k.strip()))
        if not (found or args.false_claim or args.outside_area or args.cannot):
            raise NestError("a round needs a finding (--findings) or a flag")
        store = self.store()
        jobs, job = store.find(args.job)
        one = self.checked(store, jobs, job)
        if one.get("diff") != _area_changes(one)[1]:
            raise NestError("the area's content is not what diff last printed: run diff and read it")
        if one.get("move_up") or one.get("ask"):
            raise NestError(f"{one['id']} gets no further round: " +
                            ("run move-up" if one.get("move_up") else "ask the Conductor"))
        seen, sent, most = one.get("findings", []), one.get("rounds", 0), self.values["nest.max_rounds"]
        again = [key for key in found if key in seen]
        reason = ("the Drafter says it cannot" if args.cannot
                  else "a false claim" if args.false_claim
                  else "an edit outside the area was tried" if args.outside_area
                  else f"the same finding twice: {', '.join(again)}" if again
                  else "two failed checks in a row" if job.get("failed_checks", 0) >= 2
                  else f"the limit of {most} rounds is reached" if sent >= most
                  else None)
        one["findings"] = list(dict.fromkeys(seen + found))
        if reason is None:
            one["rounds"] = sent + 1
            said = (f"Round {sent + 1} of {most}: send the findings to the same agent ({one.get('agent_id')}) with "
                    "SendMessage" if _agent(one) else f"Round {sent + 1} of {most}: send it by message")
            if one.get("workflow"):
                said = (f"Round {sent + 1} of {most}: a Workflow agent cannot be continued: commit what its worktree "
                        f"holds with git -C, run draft --replace {one['id']}, and send the findings to that new agent")
        elif one.get("family") == "haiku":
            one["move_up"] = reason
            said = f"Move up: {reason}. Run move-up."
        else:
            one["ask"] = reason
            said = f"Stop: ask the Conductor ({reason})"
            note = self._aside_note("check-failing" if job.get("failed_checks", 0) >= 2
                                    else "no-rounds" if sent >= most or again else "waits")
            if note:
                said += f"\n{note}"
        store.save(jobs)
        print(said)
        return 0

    def move_up(self) -> int:
        """The job's Drafter goes on in its own session and worktree, on the Lead's model."""
        store = self.store()
        jobs, job = store.find(self.args.job)
        self.require_gate()
        one = self._chosen(job)
        if not one.get("move_up"):
            raise NestError(f"no move-up was called for {one['id']}")
        if not (_agent(one) or one.get("session")):
            raise NestError(f"no session is recorded for {one['id']}")
        self.stop_if_outside(store, jobs, job, one)
        model = models.approved(self.data_dir)[self.values["nest.lead_family"]]
        title = titles.drafter(store.plugin, _subject(job), one["activity"], one["number"], one["attempt"], True)
        sent = one.get("findings", [])
        one.pop("move_up")
        one.update(earlier_rounds=one.get("rounds", 0), earlier_findings=sent)
        one.update(family="sonnet", moved_up=True, rounds=0, findings=[], title=title)
        job["failed_checks"] = 0
        store.save(jobs)
        if _agent(one):
            print(json.dumps({"record": one["id"], "model": "sonnet", "findings": sent, "next": (
                "an agent keeps its model: commit what its worktree holds with git -C, run draft --replace "
                f"{one['id']}, call Agent, place it, then send it these findings")}, indent=2))
            return 0
        print(json.dumps({"session_id": one["session"], "model": model, "title": title, "findings": sent}, indent=2))
        return 0

    def _drop(self, job: dict, one: dict) -> None:
        one["state"] = "dropped"
        if job["state"] == "running" and not any(d["state"] == "open" for d in job["drafters"]):
            job["state"] = "todo"

    def _started_spare(self, store: Store, jobs: list, spares: list, one: dict) -> int:
        """Record a spare's session. Jobs of the batch with no Lead on record learn who the Lead is."""
        args = self.args
        if one["state"] != "open":
            raise NestError(f"{one['id']} is {one['state']}")
        if one.get("session") and one["session"] != args.session_id:
            raise NestError(f"{one['id']} already has the session {one['session']}")
        if not one.get("session") and any(d.get("session") == args.session_id
                                          for d in _all_drafters(store.jobs_file.parent.parent)):
            raise NestError(f"{args.session_id} is another Drafter's session")
        one["session"], one["lead"] = args.session_id, args.lead
        one.setdefault("since", _now())
        _record_lead(one)
        if args.nested_under != args.lead:
            one.update(state="dropped", dropped_for="nested under another session")
            store.save_spares(spares)
            raise NestError(f"the session is nested under {args.nested_under}, not under this Lead: {one['id']} is "
                            "dropped")
        store.save_spares(spares)
        for job in jobs:
            if job["batch"] == one["batch"] and not job.get("lead"):
                job["lead"] = args.lead
                if not job.get("lead_cli"):
                    _record_lead(job)
        store.save(jobs)
        print(f"Recorded: {one['id']} is session {args.session_id}, a spare with no job yet.")
        return 0

    def started(self) -> int:
        args = self.args
        store = self.store()
        spares, spare = self._spare_named(store, store.load())
        if spare:
            return self._started_spare(store, store.load(), spares, spare)
        jobs, job = store.find(args.job)
        one = _current(job)
        if _agent(one):
            raise NestError(f"{one['id']} is an agent record, with no session: use place --agent-id")
        if one.get("session") and one["session"] != args.session_id:
            raise NestError(f"{one['id']} already has the session {one['session']}")
        if not one.get("session") and any(d.get("session") == args.session_id
                                          for d in _all_drafters(store.jobs_file.parent.parent)):
            raise NestError(f"{args.session_id} is another Drafter's session")
        one["session"], job["lead"] = args.session_id, args.lead
        one.setdefault("since", _now())
        _record_lead(job)
        if args.nested_under != args.lead:
            one["dropped_for"] = "nested under another session"
            self._drop(job, one)
            store.save(jobs)
            raise NestError(f"the session is nested under {args.nested_under}, not under this Lead: {one['id']} is "
                            "dropped")
        store.save(jobs)
        unpublished = self._unpublished(jobs)
        if unpublished:
            print(unpublished)
        print(f"Recorded: {one['id']} is session {args.session_id}.")
        return 0

    def confirm(self) -> int:
        store = self.store()
        jobs, job = store.find(self.args.job)
        _require_unpaused(job)
        one, mark = self.confirmed(store, jobs, job)
        if mark is None:
            print(f"Confirmed: {one['id']} is a drafting agent.\nagent:   {one['agent_id']}\narea:    {one['area']}")
            return 0
        print(f"Confirmed: {one['id']} is a Drafter.")
        print(f"session: {mark['session']}")
        print(f"area:    {one['area']}")
        print(f"tools:   {', '.join(mark['tools']) or 'no extra tools'}")
        return 0

    def diff(self) -> int:
        store = self.store()
        jobs, job = store.find(self.args.job)
        one = self.checked(store, jobs, job)
        changed, digest = _area_changes(one)
        text = _diff_text(one, changed)
        if one.get("carried"):  # committed by a replaced agent's Lead, and never accepted
            before = _git(one["root"], "diff", "--no-color", "--no-ext-diff", "--no-textconv", one["carried"],
                          one["start"]).decode("utf-8", "replace").rstrip("\n")
            if before:
                text = f"Committed before this agent, not yet accepted:\n{before}\n\nSince then:\n{text}"
        unexplained = _unexplained(one)
        one["diff"] = digest
        if not _still_holds(one, digest):
            one.pop("result", None)  # the check comes after the last change
        store.save(jobs)
        print(text)
        if unexplained:
            print("\nFiles git ignores, new or changed (read each, then explain --files, or drop the Drafter):")
            print(_printable("\n".join(unexplained)))
        return 0

    def explain(self) -> int:
        """Record the present content of the named ignored files: the Lead has read them."""
        store = self.store()
        jobs, job = store.find(self.args.job)
        one = self.checked(store, jobs, job)
        names = list(dict.fromkeys(n.strip() for n in self.args.files.split(",") if n.strip()))
        if not names:
            raise NestError("no file is named")
        unexplained = set(_unexplained(one))
        other = [name for name in names if name not in unexplained]
        if other:
            raise NestError(f"not an unexplained file: {_printable(', '.join(other))}")
        one.setdefault("ignored", {}).update(_hashes(one["root"], names))
        store.save(jobs)
        print(_printable(f"Explained: {', '.join(names)}"))
        return 0

    def check(self) -> int:
        """Run the command given to draft and record pass or fail for the content diff last printed."""
        store = self.store()
        jobs, job = store.find(self.args.job)
        one = self.checked(store, jobs, job)
        digest = one.get("diff")
        if digest != _area_changes(one)[1]:
            raise NestError("the area's content is not what diff last printed: run diff and read it")
        _require_explained(one)
        one.pop("result", None)
        store.save(jobs)
        broken = _syntax_errors(one)
        if broken:
            print(_printable("Syntax error, so the check was not run:\n" + "\n".join(broken)))
            print(f"Send {one['id']} that line. Nothing is recorded: this counts neither as a pass nor as a failed "
                  "check.")
            return 1
        code, after = 0, None
        if not one["check"]:
            print("No check command was given: nothing is run, and a pass is recorded.")
            after = _ignored(one)
        else:
            before = _ignored(one)
            lines, code = _run(one["check"], one["root"], self.args.timeout)
            if lines:
                print(_printable("\n".join(lines)))
            if code is None:
                print(f"Timed out after {self.args.timeout} seconds.")
                code = 124
            print(f"Exit code: {code}")
            after = _ignored(one)
            made = {path: found for path, found in after.items() if before.get(path) != found}
            # Other commands may have written the jobs file while the check ran.
            jobs, job = store.find(self.args.job)
            ran = one["id"]
            one = _current(job, ran if _agent(one) else None)
            if one["id"] != ran or one.get("diff") != digest:
                raise NestError(f"{ran} or its diff changed while the check ran: the result is not recorded")
            one.setdefault("ignored", {}).update(made)
            store.save(jobs)
            self.stop_if_outside(store, jobs, job, one)
            if _area_changes(one)[1] != digest:
                raise NestError("the check changed the area's content: the result is not recorded: run diff")
            if _never_ran(lines, code):  # after the area's checks: what it wrote is still looked at
                print(f"Not recorded: the check did not run (exit code {code}), so it counts neither as a pass nor as a "
                      "failed check. Run check again when it can run.")
                return 1
        passed = code == 0
        one["result"] = {"digest": digest, "exit": code, "ignored": _ignored_digest(after)}
        job["failed_checks"] = 0 if passed else job.get("failed_checks", 0) + 1
        store.save(jobs)
        print("Recorded: pass." if passed else f"Recorded: fail ({job['failed_checks']} failed in a row).")
        if job["failed_checks"] >= 2 and self._aside_note("check-failing"):
            print(self._aside_note("check-failing"))
        return 0

    def accept(self) -> int:
        args = self.args
        store = self.store()
        jobs, job = store.find(args.job)
        if owned(job):
            raise NestError(f"job {job['id']} is your own, with no Drafter to accept: close it with done-elsewhere once "
                            "its work is merged")
        one = self.checked(store, jobs, job)
        _require_explained(one)
        last = one.get("result")
        if not last or last["exit"] != 0:
            raise NestError("the last recorded check is not a pass: run check")
        if not (last["digest"] == one.get("diff") == _area_changes(one)[1]):
            raise NestError("the area's content changed since diff: run diff and check again")
        if one.get("qa") and one["qa"].get("passed") != last["digest"]:
            raise NestError("QA has not passed on this diff: run qa")
        _read(store.handover_file)
        one["changed"] = sorted(_area_changes(one)[0])  # what hand-over looks for in the commit
        one["contents"] = {path: _hash(os.path.join(one["root"], path)) for path in one["changed"]}
        self._close_mark(one)  # before the record says accepted: from then on it edits nothing
        one["state"] = "accepted"
        one["accepted_at"] = time.time()  # `drafters` keeps the latest one for the next job
        job.pop("kept", None)
        if not any(d["state"] == "open" for d in job["drafters"]):
            job["state"] = "done"
        for key in ("branch", "pr"):
            if getattr(args, key):
                job[key] = getattr(args, key)
        mode = aside.on(self.data_dir, self.project)
        if mode and job["state"] == "done":
            job["done_at"] = time.time()  # the release report lists it
        store.save(jobs)
        if mode and "merging" in autonomous_stops(self.data_dir, self.project):
            print("Autonomous Mode, merging stop: open the pull request and get it ready, then set the ticket aside "
                  "(reason merge-waits) and go on with the others.")
        line = f"{datetime.now(timezone.utc):%Y-%m-%d} {job['id']}: accepted {one['id']} ({one['activity']})"
        line += (f", branch {args.branch}" if args.branch else "") + (f", PR {args.pr}" if args.pr else "")
        store.note(line)
        self.take_figures([job])
        print(f"Accepted: {one['id']}. Job {job['id']} is {job['state']}.")
        reminder = (queue_tickets.finished(self.project, job, self.values["conduct.pr_per"])
                    if job["state"] == "done" else None)
        if reminder:
            print(reminder)
        if _agent(one):
            print(_printable(f"Commit its work with git -C \"{one['root']}\" (branch {one['branch']})."))
        elif self._strict():
            print("Its session is left open (nest.keep_drafters): do not archive or hand it over. A new job gets a new "
                  "Drafter, or a spare that has had none.")
        elif self._keeps():
            print("Its session is left open (nest.keep_drafters): do not archive it. It takes a later job (hand-over) "
                  "when no unused spare is left.")
        return 0

    def drop(self) -> int:
        store = self.store()
        spares, spare = self._spare_named(store, store.load())
        if spare:
            if spare["state"] != "open":
                raise NestError(f"{spare['id']} is {spare['state']}")
            spare["state"] = "dropped"
            store.save_spares(spares)
            self.take_figures(spare_entries(self.data_dir, store.spares_file))
            print(f"Dropped: {spare['id']}, a spare with no job.")
            return 0
        jobs, job = store.find(self.args.job)
        if owned(job):
            return self._give_back(store, jobs, job)
        one = self._chosen(job)
        self._close_mark(one)
        self._drop(job, one)
        store.save(jobs)
        self.take_figures([job])
        print(f"Dropped: {one['id']}. Job {job['id']} is {job['state']}.")
        return 0

    def _refused_edit(self, session: str, record: str) -> bool:
        """Whether the Drafter gate recorded a refused edit of `session` while its job was `record`."""
        file = self._mark_file(session).with_suffix(".refused")
        return record in _read(file).split("\n")

    def park(self) -> int:
        """Set the current Drafter's job aside for another: the job waits, its commits stay on the branch, and the
        session is free, with no file area until it is handed one."""
        store = self.store()
        jobs, job = store.find(self.args.job)
        if job["state"] == "stopped":
            raise NestError(f"job {job['id']} is stopped")
        _require_unpaused(job)
        if owned(job):
            return self._give_back(store, jobs, job)
        one = self._chosen(job)
        if _agent(one):
            raise NestError(f"{one['id']} is an agent record, with no session to free: commit its work, then drop it "
                            "or draft --replace it")
        if not one.get("area"):
            raise NestError(f"{one['id']} has had no work: there is nothing to park")
        if one.get("closed"):
            raise NestError(f"{one['id']} is closed to more work")
        if one.get("ask") or one.get("move_up"):
            raise NestError(f"{one['id']} gets no further round: " +
                            ("run move-up" if one.get("move_up") else "ask the Conductor"))
        if one.get("cli") and self._refused_edit(one["cli"], one["id"]):
            raise NestError(f"the gate refused an edit of {one['id']}: drop it")
        self.stop_if_outside(store, jobs, job, one)
        root = one["root"]
        if _branch_of(root) != one["branch"]:
            raise NestError(f"{root} is on the branch {_branch_of(root)}, not {one['branch']}")
        if _git(root, "status", "--porcelain", "-z", "--untracked-files=all"):
            raise NestError(f"{root} holds uncommitted work: commit it on {one['branch']} first (git -C \"{root}\" "
                            f"add -A -- \"{one['area']}\", then commit)")
        _require_explained(one)
        one["changed"] = _committed_files(one)  # what hand-over looks for on the branch
        commit = _rev(root, "HEAD")
        job["kept"] = {"branch": one["branch"], "commit": commit, "rounds": one.get("rounds", 0),
                       "findings": one.get("findings", []), "moved_up": bool(one.get("moved_up"))}
        job["parked"] = True
        self._close_mark(one)  # before the record says free: from then on it edits nothing
        one.update(parked=True, uncounted=True)  # not a failed try
        self._drop(job, one)
        store.save(jobs)
        store.note(f"{datetime.now(timezone.utc):%Y-%m-%d} {job['id']}: parked {one['id']}, its work on "
                   f"{one['branch']} at {commit[:12]}")
        self.take_figures([job])
        then = (" Draft it with an agent." if self._agents() else
                f" Session {one.get('session')} takes "
                f"{'that job only (nest.keep_drafters)' if self._strict() else 'any next job'} (hand-over).")
        print(_printable(f"Parked: {one['id']}. Job {job['id']} is {job['state']}; its work is on {one['branch']}: "
                         f"give it out again with --from {one['branch']}.{then}"))
        return 0

    def restore(self) -> int:
        """Make a dropped Drafter's session free again, when nothing says it failed: no failed round, no refused edit
        as far as the gate's record can tell, and a clean folder."""
        session, store = self.args.session_id, self.store()
        jobs, spares = store.load(), store.spares()
        spare = next((s for s in spares if s.get("session") == session and s["state"] == "dropped"), None)
        mine = [(j, d) for j in jobs for d in j["drafters"] if d.get("session") == session]
        gone = [(j, d) for j, d in mine if d["state"] == "dropped" and not _freed(d)]
        if not (gone or spare):
            raise NestError(f"{session} has no dropped Drafter of {store.plugin} here")
        for _, other in mine:
            if other["state"] != "dropped" and not _freed(other):
                raise NestError(f"{other['id']} of that session is {other['state']}, or closed to more work")
        if spare:
            marks = drafter.marks_for(self.data_dir, spare["id"])
            if len(marks) != 1:
                raise NestError(f"{len(marks) or 'no'} sessions are marked for {spare['id']}")
            self._require_restorable(spare, marks[0]["session"], marks[0].get("cwd"))
            spare["state"] = "open"
            store.save_spares(spares)
            print(f"Restored: {spare['id']}, a spare with no job.")
            return 0
        for job, one in gone:
            if job["state"] == "stopped" or job.get("paused"):
                raise NestError(f"job {job['id']} is {_state_words(job)}")
            if any(one.get(key) for key in ("rounds", "earlier_rounds", "findings", "earlier_findings", "ask",
                                             "move_up")):
                raise NestError(f"{one['id']} was dropped after failed rounds")
            if one.get("closed"):
                raise NestError(f"{one['id']} is closed to more work")
            if not all(one.get(key) for key in ("area", "root", "branch", "cli")):
                raise NestError(f"{one['id']} never had a worktree and a file area, so it cannot be checked")
            self._require_restorable(one, one["cli"], one["root"])
            _require_explained(one)
            one["changed"] = _committed_files(one)
        for _, one in gone:
            self._close_mark(one)
            one.update(restored=True, uncounted=True)
        store.save(jobs)
        then = ("Draft its job with an agent." if self._agents() else
                f"Session {session} is free: it takes "
                f"{'the job it had only (nest.keep_drafters)' if self._strict() else 'a next job'} (hand-over).")
        print(f"Restored: {', '.join(one['id'] for _, one in gone)}. {then}")
        return 0

    def _require_restorable(self, one: dict, cli: str, folder) -> None:
        """What a dropped record or spare must show, its rounds apart."""
        if one.get("dropped_for"):
            raise NestError(f"{one['id']} was dropped: {one['dropped_for']}")
        try:
            mark = drafter.read_mark(self._mark_file(cli))
        except (OSError, ValueError):
            raise NestError(f"the mark of {one['id']}'s session cannot be read") from None
        if mark.get("refusals_kept") is not True:
            raise NestError(f"whether the gate refused an edit of {one['id']} cannot be told: its session was marked "
                            "by a version that kept no record")
        if self._refused_edit(cli, one["id"]):
            raise NestError(f"the gate refused an edit of {one['id']}")
        if not (isinstance(folder, str) and os.path.isdir(folder)):
            raise NestError(f"the worktree of {one['id']} is not there")
        if _git(folder, "status", "--porcelain", "-z", "--untracked-files=all"):
            raise NestError(f"{folder} holds uncommitted changes: the folder must be clean")

    def done_elsewhere(self) -> int:
        """Mark a waiting job whose work was merged outside this nest. It adds no Drafter and records no check."""
        text = _printable(" ".join(self.args.text.split()))
        if not text:
            raise NestError("the reason is empty")
        store = self.store()
        jobs, job = store.find(self.args.job)
        _require_unpaused(job)
        if job["state"] != "todo":
            raise NestError(f"only a todo job can be marked, and job {job['id']} is {_state_words(job)}")
        _read(store.handover_file)
        job.update(state="done", elsewhere=text)
        job.pop("kept", None)
        job.pop("parked", None)
        job.pop("own", None)
        if aside.on(self.data_dir, self.project):
            job["done_at"] = time.time()
        store.save(jobs)
        store.note(f"{datetime.now(timezone.utc):%Y-%m-%d} {job['id']}: done elsewhere: {text}")
        print(_printable(f"Marked: job {job['id']} is done elsewhere: {text}"))
        reminder = queue_tickets.finished(self.project, job, self.values["conduct.pr_per"])
        if reminder:
            print(reminder)
        return 0

    def note(self) -> int:
        text = " ".join(self.args.text.split())
        if not text:
            raise NestError("the note is empty")
        store = self.store()
        store.note(text)
        try:
            jobs = store.load()
        except NestError:
            jobs = []  # the note is kept; there are no figures to take from a jobs file that cannot be read
        self.take_figures([job for job in jobs if job["batch"] == _batch(jobs)])
        print("Noted.")
        return 0

    def jobs(self) -> int:
        store = self.store()
        jobs = store.load()
        if not jobs:
            print("No jobs.")
        for job in jobs:
            made = ", ".join(f"{d['id']} {'past (its session was deleted)' if _lost(d) else d['state']}"
                             + (f" {d['session']}" if d.get("session") else "")
                             + (f" agent (branch {d.get('branch', 'not placed')})" if _agent(d) else "")
                             for d in job["drafters"])
            state = _state_words(job)
            if job.get("parked"):
                state += f" (parked, its work on {job['kept']['branch']})"
            if owned(job):
                from . import nest_tree  # it imports this module
                _, listed, at = nest_tree.own_activity(job, job.get("lead"), time.time())
                state += (f" (the Lead's own since {when_words(owned(job).get('since'))}"
                          + ("" if listed else f", quiet since {when_words(at)}") + ")")
            result = "" if job.get("elsewhere") else result_words(job)  # the state says that one
            print(f"{job['id']}  {state}  {job.get('activity', '')}  Drafters: {made or 'none'}"
                  + (_printable(f"  Result: {result}") if result else ""))
        for one in [] if self._agents() else unused_spares(self.data_dir, store.spares_file):
            if one["state"] == "open" and one["batch"] == _batch(jobs) and not _app_gone(one.get("session")):
                where = f" in {one['root']}" if one.get("root") else ""
                print(f"Spare: {one['id']} {one.get('session') or 'not started'}{where}: no job yet")
        return 0

    def progress(self) -> int:
        """The items of the caller's progress box, to pass on as update_plan's `items`."""
        store = self.store()
        _, found = progress.for_session(self.data_dir, self.project, store.plugin, _own_session())
        print(json.dumps(found, ensure_ascii=False))
        per = self.values["conduct.pr_per"]
        for line in queue_tickets.disagreements(self.project, store.load(), per):  # after the items, which are line one
            print(line)
        return 0

    def retitle(self) -> int:
        args = self.args
        store = self.store()
        jobs, job = store.find(args.job)
        made = [d for d in job["drafters"] if d["state"] == "open"] or job["drafters"]
        if not made:
            raise NestError(f"job {job['id']} has no Drafter")
        one = made[-1]
        if _agent(one):
            raise NestError(f"{one['id']} is an agent record: it has no session title")
        if args.current != one["title"]:
            raise NestError(f"the title is not the one Orchestra last set ({one['title']!r})")
        one["title"] = titles.drafter(store.plugin, _subject(job), args.activity, one["number"], one["attempt"],
                                      one.get("moved_up", False))
        store.save(jobs)
        print(one["title"])
        return 0

    def drafters(self) -> int:
        """The sessions that may be archived, then the ones to keep: archiving a Drafter's session may give up its
        worktree and branch. A session the app shows as archived or deleted is in neither: its folder may be another's
        now. The sessions that can take the next job are kept, as many as may work at once. With nest.keep_drafters
        none is offered. A spare with no job is kept while its batch is the latest, and offered once it is dropped or a
        later Lead was briefed. With nest.drafting "agents" no session is handed a job, so none is kept for a next job,
        a spare included, and nest.keep_drafters keeps none."""
        store = self.store()
        jobs = store.load()
        batch = _batch(jobs)
        ran = [job for job in jobs if job.get("ran") == batch]
        # before the Lead archives them
        self.take_figures(ran + spare_entries(self.data_dir, store.spares_file))
        # One session may hold several jobs: it is archived only when every one of them is safe, and listed once.
        sessions = dict.fromkeys(d["session"] for job in ran for d in job["drafters"] if d.get("session"))
        archive, keep, free = [], [], []
        for session in sessions:
            if _app_state(session) in ("archived", "gone"):
                continue
            aside_now = {one["ticket"] for one in aside.listed(self.data_dir, self.project)}
            of_aside = [one for job in jobs if aside._name(job.get("ticket") or job["id"]) in aside_now
                        for one in job["drafters"] if one.get("session") == session]
            if of_aside:
                keep.append((of_aside[-1], "its ticket is set aside: its worktree holds the work"))
                continue
            unsafe = [one for job in jobs for one in job["drafters"] if one.get("session") == session and not (
                job["state"] != "stopped" and (  # a parked record's commits are work, like an accepted one's
                    (one["state"] == "dropped" and not one.get("parked"))
                    or ((one["state"] == "accepted" or one.get("parked")) and _merged(one))))]
            if unsafe:
                keep.append((max(unsafe, key=lambda d: (d["state"] == "open", d.get("handed", 0))),
                             "its work is not seen merged into the main branch, or it is not finished"))
            else:
                mine = [one for job in jobs for one in job["drafters"] if one.get("session") == session]
                last = max(mine, key=lambda d: d.get("handed", 0))
                if self._keeps():
                    keep.append((last,"nest.keep_drafters is on: Drafter sessions are left open"))
                    continue
                archive.append(session)
                root = last.get("root")  # as hand-over asks: all accepted, none closed, the worktree there
                if not self._agents() and all(_freed(d) for d in mine) and root and os.path.isdir(root):
                    free.append((max(d.get("accepted_at", 0) for d in mine), last))
        free.sort(key=lambda found: found[0], reverse=True)
        for _, last in free[:max(1, self.values["nest.parallel_drafters"])]:
            archive.remove(last["session"])
            keep.append((last, "it takes the next job (hand-over)"))
        for one in unused_spares(self.data_dir, store.spares_file):
            session = one.get("session")
            if not session or _app_state(session) in ("archived", "gone"):
                continue
            if self._keeps() and (one["state"] == "dropped" or one["batch"] != batch):
                keep.append((one, "nest.keep_drafters is on: Drafter sessions are left open"))
            elif not self._agents() and one["state"] == "open" and one["batch"] == batch:
                keep.append((one, "a spare with no job yet: it takes a later one (hand-over)"))
            else:
                archive.append(session)
        print(json.dumps(archive))
        for one, why in keep:
            print(f"Keep: {one['id']} {one['session']} (branch {one.get('branch', 'unknown')}): {why}")
        for job in ran:
            for one in job["drafters"]:
                if _agent(one) and one["state"] != "dropped":
                    print(f"Agent: {one['id']} (job {job['id']}, branch {one.get('branch', 'not placed')}): no session "
                          "to keep or archive")
        return 0

    def start_result(self) -> int:
        args = self.args
        starts.record(self.data_dir, args.session_id or os.environ.get("CLAUDE_CODE_SESSION_ID") or starts.UNKNOWN,
                      args.result, args.text, "session", turn=args.turn or starts.UNKNOWN,
                      remote_control="on" if args.remote_control else "not seen")
        print("Recorded.")
        return 0

    def starts(self) -> int:
        print("\n".join(starts.report(self.data_dir)))
        return 0

    def fallback(self) -> int:
        if aside.on(self.data_dir, self.project):
            print("Autonomous Mode: do not switch to another way of working. Ask the user for that one session start, "
                  "once, and go on with the work that does not need it.")
            return 0
        print(starts.fallback(self.data_dir))
        return 0

    def stalled(self) -> int:
        """The unfinished jobs, of every plugin here, with neither their Lead nor a Drafter working."""
        working = {i.strip() for i in self.args.working.split(",") if i.strip() not in ("", "none")}
        folder = self.data_dir / "leads" / project_key.identify(self.project)["key"]
        lines = []
        for plugin in sorted(p.name for p in folder.glob("*") if p.is_dir() and _PLUGIN.fullmatch(p.name)):
            jobs = Store(self.data_dir, self.project, plugin).load()
            latest = [job for job in jobs if job["batch"] == _batch(jobs)]
            batch_lead = next((job["lead"] for job in latest if job.get("lead")), None)
            for job in latest:
                if job["state"] not in ("todo", "running"):
                    continue
                lead = job.get("lead") or batch_lead
                if not working & {lead, *(d.get("session") for d in job["drafters"])}:
                    agents = "".join(f"  Agent: {d['id']} on branch {d.get('branch', 'not placed')}"
                                     for d in job["drafters"] if _agent(d) and d["state"] == "open")
                    lines.append(f"{plugin}  {job['id']}  {_state_words(job)}  Lead: {lead or 'not recorded'}{agents}")
        print("\n".join(lines) or "No stalled Lead.")
        return 0


def autonomous_stops(data_dir, project) -> tuple:
    from . import autonomous  # late

    return autonomous.state(data_dir, project).stops


def _qa_errors() -> tuple:
    """What reading a routine or its ticket may raise."""
    from . import playbook, qagate, routines  # late

    return (playbook.PlaybookError, qagate.QaGateError, routines.RoutineError)


def run(args, data_dir, values: dict, project: Path) -> int:
    """One `nest` action. A refusal is one line, exit 1."""
    action = args.action
    needed, then = ACTIONS[action]
    try:
        if action not in ("status", "title"):
            if not values["enabled"]:
                raise NestError("Orchestra is off")
            if not values["nest.enabled"]:
                raise NestError("nesting is off (the nest.enabled setting)")
        missing = [_flag(name) for name in needed if getattr(args, name) in (None, "")]
        if missing:
            raise NestError(f"{action} needs {', '.join(missing)}")
        nest = Nest(args, data_dir, values, Path(project).resolve())
        return getattr(nest, action.replace("-", "_"))()
    except (NestError, titles.TitleError, OSError, *_qa_errors()) as exc:
        said = " ".join(str(exc).split())
        print(f"Refused: {said}. {then}")
        return 1
