"""`orchestra.py nest <action>`: what a Conductor and a Lead keep and check when sessions are nested (the
`nest.enabled` setting): the jobs and handover files, a Lead's brief, and each Drafter from its first prompt to its
accepted work. The steps are in skills/conduct/references/nest.md.

The files are in the data folder, never in a repository: leads/<project key>/<plugin>/handover.md and jobs.jsonl (one
JSON object per job). A file that cannot be read or parsed makes the command fail; it is never replaced.

Standard library only, Python 3.9 and later. No model calls, and no check command is run here.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import drafter, models, project_key, titles
from .model_names import model_name

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
RULES_FILE = PLUGIN_ROOT / "skills" / "conduct" / "references" / "nest.md"
COMMAND = PLUGIN_ROOT / "scripts" / "orchestra.py"
CONDUCTOR_MARK = "[orchestra: conductor-started session]"

_PLUGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}")
_JOB = re.compile(r"[A-Za-z0-9_.-]{1,60}")
_STATES = ("todo", "running", "done", "stopped")

SETTINGS = ("nest.enabled", "nest.conductor_family", "nest.lead_family", "nest.drafter_family", "nest.haiku_kinds",
            "nest.drafter_permission_mode", "nest.max_rounds", "nest.parallel_drafters", "nest.batch_max_jobs",
            "nest.lead_refresh_percent")

# Each action's required options (as argparse names them), and what a refusal of it says to do.
_NO_DRAFTER, _NO_WORK, _ACCEPT_NOTHING = "Start no Drafter.", "Give this Drafter no work.", "Accept nothing."
_NOTHING = "Nothing was changed."
ACTIONS = {
    "status": ((), _NOTHING),
    "title": (("role",), _NOTHING),
    "lead-brief": (("plugin", "jobs_file"), "Start no Lead."),
    "next": (("plugin",), _NO_DRAFTER),
    "draft": (("plugin", "job", "area"), _NO_DRAFTER),
    "started": (("plugin", "job", "session_id", "nested_under", "lead"), _NO_WORK),
    "confirm": (("plugin", "job"), _NO_WORK),
    "diff": (("plugin", "job"), _ACCEPT_NOTHING),
    "ready": (("plugin", "job"), "Run nothing."),
    "result": (("plugin", "job", "exit_code"), _ACCEPT_NOTHING),
    "accept": (("plugin", "job"), _ACCEPT_NOTHING),
    "drop": (("plugin", "job"), _NOTHING),
    "note": (("plugin", "text"), _NOTHING),
    "jobs": (("plugin",), _NOTHING),
    "retitle": (("plugin", "job", "current", "activity"), "Leave the title as it is."),
    "drafters": (("plugin",), _NOTHING),
}
_OPTION = {"jobs_file": "--jobs", "exit_code": "--exit"}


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


class Store:
    """One project and plugin's jobs and handover files."""

    def __init__(self, data_dir, project: Path, plugin: str):
        if not _PLUGIN.fullmatch(plugin or ""):
            raise NestError(f"{plugin!r} is not a plugin id")
        self.plugin = plugin
        folder = Path(data_dir) / "leads" / project_key.identify(project)["key"] / plugin
        self.jobs_file = folder / "jobs.jsonl"
        self.handover_file = folder / "handover.md"

    def load(self) -> list:
        jobs = []
        for number, line in enumerate(_read(self.jobs_file).split("\n"), 1):
            if not line.strip():
                continue
            try:
                job = json.loads(line)
                if not (isinstance(job["id"], str) and job["state"] in _STATES and isinstance(job["batch"], int)
                        and isinstance(job["drafters"], list) and all(isinstance(d, dict) for d in job["drafters"])):
                    raise ValueError("not a job")
            except (ValueError, KeyError, TypeError) as exc:
                raise NestError(f"{self.jobs_file} cannot be parsed (line {number}: {exc})") from None
            jobs.append(job)
        return jobs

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


def _current(job: dict) -> dict:
    """The job's current Drafter: the last one that is neither accepted nor dropped."""
    for found in reversed(job["drafters"]):
        if found["state"] == "open":
            return found
    raise NestError(f"job {job['id']} has no open Drafter")


def _batch(jobs: list) -> int:
    return max((job["batch"] for job in jobs), default=0)


def _taken(jobs: list) -> int:
    """How many jobs this Lead batch has started on."""
    return sum(1 for job in jobs if job.get("ran") == _batch(jobs))


def _full(jobs: list, job: dict, values: dict) -> bool:
    return job.get("ran") != _batch(jobs) and _taken(jobs) >= values["nest.batch_max_jobs"]


def _subject(job: dict) -> str:
    return job.get("ticket") or job.get("name") or job["id"]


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


def _outside(one: dict) -> list:
    """Files outside the area that are not as they were when the Drafter was prepared."""
    trees = [(one["root"], one["baseline"]["work"])]
    if one["main"] != one["root"]:
        trees.append((one["main"], one["baseline"]["main"]))
    found = []
    for tree, before in trees:
        for path in sorted(set(_changed(tree)) | set(before)):
            if not _inside(one["area"], tree, path) and _hash(os.path.join(tree, path)) != before.get(path):
                found.append(os.path.join(tree, path))
    return found


def _area_changes(one: dict) -> tuple:
    """({path: status letters} of the area's changes in the work tree, a digest of their content)."""
    changed = {p: s for p, s in _changed(one["root"]).items() if _inside(one["area"], one["root"], p)}
    content = sorted((p, _hash(os.path.join(one["root"], p))) for p in changed)
    return changed, hashlib.sha256(json.dumps(content).encode()).hexdigest()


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

    def gate_reason(self):
        return drafter.off_reason(self.values["enabled"])

    def require_gate(self) -> None:
        reason = self.gate_reason()
        if reason is not None:
            raise NestError(f"the Drafter gate is off ({reason})")

    def confirmed(self, store: Store, jobs: list, job: dict) -> tuple:
        """(the current Drafter, its mark). Once confirmed, anything but that one mark closes it to more work."""
        one = _current(job)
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
                if not one.get("marked"):
                    one["marked"], one["areas"] = marks[0]["session"], marks[0]["areas"]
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
        outside = _outside(one)
        if outside:
            job["state"] = "stopped"
            store.save(jobs)
            raise NestError(f"job {job['id']} is stopped; changed outside its area: {', '.join(outside)}")
        return one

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
            if isinstance(value, bool):
                shown = "on" if value else "off"
            elif isinstance(value, list):
                shown = ", ".join(value) or "none"
            else:
                shown = str(value)
            if key.endswith("_family") and value in approved:
                shown += f" ({model_name(approved[value])})"
            print(f"  {key}: {shown}")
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

    def lead_brief(self) -> int:
        store = self.store()
        plugin = store.plugin
        try:
            given = json.loads(Path(self.args.jobs_file).read_text(encoding="utf-8"))
            entries, words = given["jobs"], given["user_words"]
            permissions = given.get("permissions") or []
            if not (isinstance(entries, list) and entries and isinstance(words, str)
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
        jobs = store.load()
        _read(store.handover_file)
        batch = _batch(jobs) + 1
        by_id = {job["id"]: job for job in jobs}
        listed = []
        for entry in new:
            job = by_id.get(entry["id"])
            if job is None:
                job = {"id": entry["id"], "state": "todo", "drafters": []}
                jobs.append(job)
            job.update(entry, batch=batch)
            listed.append(job)
        model = models.approved(self.data_dir)[self.values["nest.lead_family"]]
        prompt = self._brief(store, listed, words, permissions)
        store.save(jobs)
        print(json.dumps({"title": titles.lead(plugin), "model": model, "prompt": prompt}, indent=2))
        return 0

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

    def _brief(self, store: Store, jobs: list, words: str, permissions: list) -> str:
        title = titles.lead(store.plugin)
        lines = [
            CONDUCTOR_MARK,
            f"You are the {title}. A conductor session started you; you direct Drafter sessions and check their work.",
            f"First read {RULES_FILE} and follow its Lead part.",
            "",
            "Jobs:",
        ]
        for job in jobs:
            label = f"ticket {job['ticket']}, " if job.get("ticket") else f"{job['name']}, " if job.get("name") else ""
            state = "" if job["state"] == "todo" else f" [{job['state']}]"
            lines += [f"- {job['id']} ({label}{job['activity']}){state}: {job['task']}", f"  Done when: {job['done']}"]
        lines += ["", "The user's words, quoted exactly:", "<user_words>", words, "</user_words>", "", "Permissions:"]
        lines += [f"- {p}" for p in permissions] or ["None: merge nothing."]
        command = f'python3 "{COMMAND}" --data "{self.data_dir}" --project "{self.project}" nest'
        lines += ["", f"Handover file: {store.handover_file}", f"Jobs file: {store.jobs_file}",
                  f"Command prefix: {command}"]
        return "\n".join(lines)

    def next(self) -> int:
        jobs = self.store().load()
        batch = _batch(jobs)
        todo = [job for job in jobs if job["state"] == "todo" and job["batch"] == batch]
        left = ", ".join(job["id"] for job in todo) or "none"
        percent, limit = self.args.context_percent, self.values["nest.lead_refresh_percent"]
        if percent is not None and percent >= limit:
            print(f"No next job: the context is at {percent:g} percent (nest.lead_refresh_percent {limit}). Report "
                  f"what is left: {left}.")
            return 1
        if not todo:
            print("No next job: none is waiting.")
            return 1
        job = next((j for j in todo if j.get("ran") == batch), todo[0])
        if _full(jobs, job, self.values):
            print(f"No next job: this Lead has taken {_taken(jobs)} jobs (nest.batch_max_jobs). Report what is left: "
                  f"{left}.")
            return 1
        print(json.dumps({key: job[key] for key in ("id", "task", "ticket", "name", "activity", "done") if key in job}))
        return 0

    def draft(self) -> int:
        args = self.args
        self.require_gate()
        store = self.store()
        jobs, job = store.find(args.job)
        if job["state"] in ("done", "stopped"):
            raise NestError(f"job {job['id']} is {job['state']}")
        if _full(jobs, job, self.values):
            raise NestError(f"this Lead has taken {_taken(jobs)} jobs (nest.batch_max_jobs)")
        opened = [d["id"] for j in jobs for d in j["drafters"] if d["state"] == "open"]
        if len(opened) >= self.values["nest.parallel_drafters"]:
            raise NestError(f"{', '.join(opened)} is still open (nest.parallel_drafters "
                            f"{self.values['nest.parallel_drafters']}): accept or drop it first")
        if not os.path.isdir(args.area):
            raise NestError(f"{args.area} is not an existing folder")
        area = os.path.realpath(args.area)
        if area != area.strip() or any(ord(c) < 32 for c in area):
            raise NestError("the area's path has leading or trailing spaces or control characters")
        root, main = _trees(area)
        activity = args.activity or job["activity"]
        titles.activity_word(store.plugin, activity)
        number = len(job["drafters"]) + 1
        while drafter.marks_for(self.data_dir, f"{job['id']}-d{number}"):
            number += 1
        same = [d for d in job["drafters"] if d["activity"] == activity]
        dropped = sum(1 for d in same if d["state"] == "dropped")
        one = {"id": f"{job['id']}-d{number}", "state": "open", "activity": activity, "area": area, "root": root,
               "main": main, "check": args.check or "", "number": len(same) - dropped + 1, "attempt": dropped + 1,
               "baseline": {"work": _snapshot(root), "main": _snapshot(main) if main != root else {}}}
        one["title"] = titles.drafter(store.plugin, _subject(job), activity, one["number"], one["attempt"])
        kind = f"{store.plugin}:{activity}"
        family = "haiku" if kind in self.values["nest.haiku_kinds"] else self.values["nest.drafter_family"]
        model = models.approved(self.data_dir)[family]
        prompt = "\n".join([
            drafter.SENTINEL, f"job: {one['id']}", f"area: {area}", f"activity: {kind}", "",
            'There is no work yet: call no tool. Reply "ready" and end your turn; the work comes in a message.'])
        job["drafters"].append(one)
        job["state"], job["ran"] = "running", _batch(jobs)
        store.save(jobs)
        print(json.dumps({"title": one["title"], "model": model,
                          "permission_mode": self.values["nest.drafter_permission_mode"], "prompt": prompt}, indent=2))
        return 0

    def _drop(self, job: dict, one: dict) -> None:
        one["state"] = "dropped"
        if job["state"] == "running" and not any(d["state"] == "open" for d in job["drafters"]):
            job["state"] = "todo"

    def started(self) -> int:
        args = self.args
        store = self.store()
        jobs, job = store.find(args.job)
        one = _current(job)
        if one.get("session") and one["session"] != args.session_id:
            raise NestError(f"{one['id']} already has the session {one['session']}")
        one["session"] = args.session_id
        if args.nested_under != args.lead:
            self._drop(job, one)
            store.save(jobs)
            raise NestError(f"the session is nested under {args.nested_under}, not under this Lead: {one['id']} is "
                            "dropped")
        store.save(jobs)
        print(f"Recorded: {one['id']} is session {args.session_id}.")
        return 0

    def confirm(self) -> int:
        store = self.store()
        jobs, job = store.find(self.args.job)
        one, mark = self.confirmed(store, jobs, job)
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
        one["diff"] = digest
        store.save(jobs)
        print(text)
        return 0

    def ready(self) -> int:
        store = self.store()
        jobs, job = store.find(self.args.job)
        one = self.checked(store, jobs, job)
        if one.get("diff") != _area_changes(one)[1]:
            raise NestError("the area's content is not what diff last printed: run diff and read it")
        one["ready"] = one["diff"]
        store.save(jobs)
        if one["check"]:
            print(f"Run this check with your own shell tool, in {one['root']}:")
            print(one["check"])
        else:
            print(f"No check command was given: check the work yourself, in {one['root']}.")
        print("Then record its exit code with: result --exit <code>")
        return 0

    def result(self) -> int:
        store = self.store()
        jobs, job = store.find(self.args.job)
        one = _current(job)
        if not one.get("ready") or one["ready"] != one.get("diff"):
            raise NestError("there is no ready for this content: run diff, then ready, then the check")
        passed = self.args.exit_code == 0
        one["result"] = {"digest": one.pop("ready"), "exit": self.args.exit_code}
        job["failed_checks"] = 0 if passed else job.get("failed_checks", 0) + 1
        store.save(jobs)
        print("Recorded: pass." if passed else f"Recorded: fail ({job['failed_checks']} failed in a row).")
        return 0

    def accept(self) -> int:
        args = self.args
        store = self.store()
        jobs, job = store.find(args.job)
        one = _current(job)
        last = one.get("result")
        if not last or last["exit"] != 0:
            raise NestError("the last recorded check is not a pass")
        one = self.checked(store, jobs, job)
        if not (last["digest"] == one.get("diff") == _area_changes(one)[1]):
            raise NestError("the area's content changed since diff: run diff, ready and the check again")
        _read(store.handover_file)
        one["state"] = "accepted"
        if not any(d["state"] == "open" for d in job["drafters"]):
            job["state"] = "done"
        for key in ("branch", "pr"):
            if getattr(args, key):
                job[key] = getattr(args, key)
        store.save(jobs)
        line = f"{datetime.now(timezone.utc):%Y-%m-%d} {job['id']}: accepted {one['id']} ({one['activity']})"
        line += (f", branch {args.branch}" if args.branch else "") + (f", PR {args.pr}" if args.pr else "")
        store.note(line)
        print(f"Accepted: {one['id']}. Job {job['id']} is {job['state']}.")
        return 0

    def drop(self) -> int:
        store = self.store()
        jobs, job = store.find(self.args.job)
        one = _current(job)
        self._drop(job, one)
        store.save(jobs)
        print(f"Dropped: {one['id']}. Job {job['id']} is {job['state']}.")
        return 0

    def note(self) -> int:
        text = " ".join(self.args.text.split())
        if not text:
            raise NestError("the note is empty")
        self.store().note(text)
        print("Noted.")
        return 0

    def jobs(self) -> int:
        jobs = self.store().load()
        if not jobs:
            print("No jobs.")
        for job in jobs:
            made = ", ".join(f"{d['id']} {d['state']}" + (f" {d['session']}" if d.get("session") else "")
                             for d in job["drafters"])
            print(f"{job['id']}  {job['state']}  {job.get('activity', '')}  Drafters: {made or 'none'}")
        return 0

    def retitle(self) -> int:
        args = self.args
        store = self.store()
        jobs, job = store.find(args.job)
        made = [d for d in job["drafters"] if d["state"] == "open"] or job["drafters"]
        if not made:
            raise NestError(f"job {job['id']} has no Drafter")
        one = made[-1]
        if args.current != one["title"]:
            raise NestError(f"the title is not the one Orchestra last set ({one['title']!r})")
        one["title"] = titles.drafter(store.plugin, _subject(job), args.activity, one["number"], one["attempt"])
        store.save(jobs)
        print(one["title"])
        return 0

    def drafters(self) -> int:
        jobs = self.store().load()
        batch = _batch(jobs)
        print(json.dumps([d["session"] for job in jobs if job.get("ran") == batch for d in job["drafters"]
                          if d.get("session")]))
        return 0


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
    except (NestError, titles.TitleError, OSError) as exc:
        said = " ".join(str(exc).split())
        print(f"Refused: {said}. {then}")
        return 1
