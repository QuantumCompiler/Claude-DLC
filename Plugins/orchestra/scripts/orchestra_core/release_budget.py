"""The cost of one release of a project, over all of its sessions, against Autonomous Mode's limit.

A release starts when the user starts one (`autonomous release start`, an entry of the record of yeses); before the
first, when the mode was first turned on for the project. A budget per release with the mode off (`capped`) counts
from the newest start, the Conductor's own included (`begin`); with none, from the first time a cap was set, a time
nothing moves later. Its cost is every model call made since then in a session of
the project: each transcript of the repository and its worktrees, and of the sessions its jobs files name, sub-agents
included. A call is counted once, by its message id. Prices are the ledger's.

What was counted is kept in <data>/gates/release-<id>.json and never taken back, so a session whose transcript is later
removed or cut still counts. A part that cannot be read or priced makes the total unknown, which counts as at the limit.

A session working in a folder outside the repository and its worktrees is not counted, unless a jobs file names it,
and `autonomous release` and the app say so.

`figures` gives the numbers, for the `autonomous release` command and the app.

Standard library only. No model calls.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from . import approvals, autonomous, ledger, project_key, timebox

SLACK = 60  # seconds a file's time may lag behind a call written to it
MOST_SECONDS = 45  # reading for longer ends the count as unfinished; what was read is kept, the next check goes on
_HEAD_LINES = 60  # how far into a transcript its folder is looked for


def _entries(data_dir, key: str, common: str) -> list:
    """Every line of the record, set-aside files included, that is as Orchestra wrote it and is this project's."""
    folder = approvals.folder(data_dir)
    found, seen = [], set()
    for path in [*sorted(folder.glob("log.broken-*.jsonl")), folder / "log.jsonl"]:
        try:
            lines = path.read_text().splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
                if entry["hash"] != approvals._hash(entry) or entry["hash"] in seen:
                    continue
                everyones = entry.get("kind") == "release_cap" and entry.get("scope") == "user"
                if not everyones and entry.get("common") != common and entry.get("key") != key:
                    continue
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            seen.add(entry["hash"])
            found.append(entry)
    return found


def _epoch(stamp) -> float | None:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError, TypeError):
        return None


def _started(entries: list) -> list:
    return [e for e in entries if e.get("kind") == "release" and _epoch(e.get("t")) is not None]


def _newest(started: list) -> tuple:
    newest = max(_epoch(e["t"]) for e in started)
    last = [e for e in started if _epoch(e["t"]) == newest][-1]  # of two in one second, the later line
    return str(last.get("name") or ""), last["t"]


def current(data_dir, project) -> tuple:
    """(the release's name or None before the first one, its start as recorded, "" when the record names none).
    Autonomous Mode's: the user's own starts only."""
    key, common = autonomous._who(project)
    entries = _entries(data_dir, key, common)
    started = [e for e in _started(entries) if e.get("how") != "conductor"]
    if started:
        return _newest(started)
    on = [e["t"] for e in entries if e.get("kind") == "autonomous" and e.get("on") is True
          and _epoch(e.get("t")) is not None]
    return None, min(on, key=_epoch) if on else ""


def capped(data_dir, project, mark: bool = False) -> tuple:
    """The same for a budget per release: the newest start that moves the count; with none, the first time a cap was
    set for this project or for all of them. With `mark` and neither on record (a cap set before 0.130.0, or in a file by hand), now is
    recorded as that time."""
    key, common = autonomous._who(project)

    def read():
        entries = _entries(data_dir, key, common)
        started = _started(entries)
        moving = [e for e in started if e.get("counts") is not False]
        if moving:
            return _newest(moving)
        marks = [e["t"] for e in entries if e.get("kind") == "release_cap" and _epoch(e.get("t")) is not None]
        return _newest(started)[0] if started else None, min(marks, key=_epoch) if marks else ""

    found = read()
    if found[1] or not mark:
        return found
    with approvals.locked(data_dir) as (_, add):
        if not read()[1]:
            add({"kind": "release_cap", "scope": "seen", "key": key, "common": common, "project": str(project)})
    return read()


def _one_line(name) -> str:
    return " ".join(str(name or "").split())


def begin(data_dir, project, name: str, listed: dict, session: str = "") -> str:
    """The Conductor begins the open release `name` (`listed`: what releases.md says). The line to say, "" when the
    release has a start already. The count moves when the release on record before it is finished: no longer open, or
    not listed. The project's first release on record only names the count (`counts`)."""
    name = _one_line(name)
    key, common = autonomous._who(project)
    entry = {"kind": "release", "key": key, "common": common, "project": str(project), "name": name,
             "how": "conductor", "session": session}
    with approvals.locked(data_dir) as (_, add):
        started = _started(_entries(data_dir, key, common))
        if any(_one_line(e.get("name")).casefold() == name.casefold() for e in started):
            return ""
        if not started:
            add({**entry, "counts": False})
            return f"release {name!r} is on record: its budget per release counts from when the cap was set"
        before = _newest(started)[0]
        if listed.get(_one_line(before).casefold()) == "open":
            return f"release {name!r} not started: {before!r} is still open, so the count goes on from the earlier one"
        add(entry)
    return f"release {name!r} started: its budget per release counts from now"


def _git(project, *args) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    return done.stdout if done.returncode == 0 else None


def _listed(project) -> dict:
    """{release: its state} of releases.md on the default branch (the remote's; with no remote, main or master). One
    with no `state:` line under its heading is open."""
    refs = ["refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master"]
    if not (_git(project, "remote") or "").strip():
        refs += ["refs/heads/main", "refs/heads/master"]
    ref = next((r for r in refs if _git(project, "rev-parse", "--verify", "--quiet", r) is not None), None)
    for path in ("docs/queue/releases.md", "releases.md") if ref else ():
        text = _git(project, "show", f"{ref}:{path}")
        if text is not None:
            found = {}
            for section in re.split(r"(?m)^## +", text)[1:]:
                name, _, body = section.partition("\n")
                state = re.search(r"(?m)^state:[ \t]*(\S+)", body)
                found[_one_line(name).casefold()] = state.group(1).casefold() if state else "open"
            return found
    return {}


def _ticket_text(project, ticket: str) -> str:
    """The queue ticket of this number, "" when there is none to read."""
    if not re.fullmatch(r"\d+", ticket):
        return ""
    for name in (ticket, ticket.zfill(3)):
        for folder in (Path(project) / "docs" / "queue" / "tickets", Path(project) / "tickets"):
            try:
                return (folder / f"{name}.md").read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
    return ""


def conductor_release(data_dir, project, ticket: str, session: str = "") -> str:
    """For a job of this ticket: record its release the first time, and say what that does in one line; "" when there
    is nothing to say (no ticket file, or no `release:` in it: the release cannot be told). A release is one the
    default branch's releases.md lists as open."""
    text = _ticket_text(project, ticket)
    front = text[3:].split("\n---", 1)[0] if text.startswith("---") else ""
    found = re.search(r"(?m)^release:[ \t]*(\S.*)$", front)
    name = _one_line(found.group(1)).strip("\"'") if found else ""
    if not name:
        return ""
    listed = _listed(project)
    state = listed.get(name.casefold())
    if state is None:
        return f"release {name!r} is not in releases.md on the default branch: no start recorded"
    if state != "open":
        return f"release {name!r} is {state}, not open, on the default branch: no start recorded"
    return begin(data_dir, project, name, listed, session)


# ------------------------------------------------------------------ which transcripts are the project's

def _roots(project) -> tuple:
    """(the repository's git folder or None, the folders its sessions work in: the main checkout and every worktree)."""
    info = project_key.identify(Path(project))
    common = info.get("common_dir")
    roots = [info.get("path") or str(project), str(project)]
    if common:
        folder = Path(common)
        if folder.name == ".git":
            roots.append(str(folder.parent))
        for pointer in folder.glob("worktrees/*/gitdir"):
            try:
                roots.append(str(Path(pointer.read_text().strip()).parent))
            except (OSError, ValueError):
                continue
    roots = list(dict.fromkeys([*roots, *map(os.path.realpath, roots)]))  # a link may name a folder either way
    return (os.path.realpath(common) if common else None), roots


def _folder_name(path: str) -> str:
    """The name Claude Code gives the folder that keeps a working folder's transcripts."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)[:200]


def _named(data_dir, key: str) -> set:
    """The sessions the project's jobs files name."""
    from . import nest_tree  # it reads much; only a count needs it

    found: set = set()
    for path in (Path(data_dir) / "leads" / key).glob("*/*.jsonl"):
        if path.name not in ("jobs.jsonl", "spares.jsonl"):
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if not isinstance(one, dict):
                continue
            records = [one, *nest_tree._earlier(one)]
            for record in records:
                for field in ("lead_cli", "conductor_cli"):
                    found.add(nest_tree.cli_id(record.get(field)))
            for drafter in one.get("drafters") or [one]:
                if isinstance(drafter, dict):
                    found.update((nest_tree.cli_id(drafter.get("cli")), nest_tree.cli_id(drafter.get("marked"))))
    return found - {None}


def _cwd_of(path: Path) -> str:
    """The folder a transcript's session started in, "" when its first lines name none. OSError when it cannot be read."""
    with path.open(encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle):
            if number >= _HEAD_LINES:
                break
            if '"cwd"' not in line:
                continue
            try:
                cwd = json.loads(line).get("cwd")
            except (ValueError, AttributeError):
                continue
            if isinstance(cwd, str) and cwd:
                return cwd
    return ""


def _ours(cwd: str, common, roots: list) -> bool:
    if not cwd:  # nothing to say otherwise: the folder's name placed it here
        return True
    real = os.path.realpath(cwd)
    if any(real == root or real.startswith(root + os.sep) for root in roots):
        return True
    theirs = project_key.identify(Path(cwd)).get("common_dir")
    return bool(common and theirs and os.path.realpath(theirs) == common)


def _files(transcript: Path) -> list:
    return [transcript, *sorted((transcript.with_suffix("") / "subagents").rglob("agent-*.jsonl"))]


def _priced(call, rates: dict) -> Decimal:
    return sum(ledger.price_call(call, rates).values(), Decimal(0))


# ------------------------------------------------------------------ the count

@contextlib.contextmanager
def _kept(data_dir, common, key: str, since: str, keep: bool = True):
    """(what is kept of this release's count, or None when its file cannot be read; a function that writes it).
    Without `keep` it is only read: nothing is made and the function writes nothing."""
    folder = Path(data_dir) / "gates"
    if keep:
        folder.mkdir(parents=True, exist_ok=True)
    name = "release-" + hashlib.sha256(f"{common}\0{key}\0{since}".encode()).hexdigest()[:16]
    path = folder / f"{name}.json"
    with (open(folder / f"{name}.lock", "w") if keep else contextlib.nullcontext()) as lock:
        if keep:
            timebox.lock(lock)  # in a gate a count held too long is unread, which asks
        try:
            held = json.loads(path.read_text())
            if not (isinstance(held.get("sessions"), dict) and isinstance(held.get("calls"), dict)
                    and isinstance(held.get("places"), list)):
                held = None
        except FileNotFoundError:
            held = {"sessions": {}, "calls": {}, "places": []}
        except (OSError, ValueError, AttributeError):
            held = None

        def write():
            if not keep:
                return
            handle, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(held, out)
            os.replace(tmp, path)

        yield held, write


def _read_session(held: dict, session: str, files: list, since: float, rates: dict) -> None:
    """Add the calls of one session made since the release started."""
    calls = []
    for path in files:
        calls += ledger.read_calls(path, session, open_tail=True)
    for call in calls:
        when = _epoch(call.timestamp)
        if when is not None and when < since:
            continue
        ident = call.msg_id or f"{session}:{call.where}"
        usd = _priced(call, rates)
        before = held["calls"].get(ident)
        if before is None:
            held["calls"][ident] = [str(usd), session]
        elif usd > Decimal(before[0]):
            held["calls"][ident] = [str(usd), before[1]]


def _count(data_dir, project, held: dict, since: float) -> None:
    rest = timebox.left()  # in a gate, the call's one limit holds too
    deadline = time.monotonic() + (MOST_SECONDS if rest is None else min(MOST_SECONDS, rest))
    common, roots = _roots(project)
    key = autonomous._who(project)[0]
    names = list(dict.fromkeys(_folder_name(root) for root in roots))
    named = _named(data_dir, key)
    here = str(ledger.config_dir() / "projects")
    if here not in held["places"]:
        held["places"].append(here)
    rates = ledger.load_rates()
    found: dict = {}  # session id -> (its transcripts, whether the jobs files name it)
    for place in held["places"]:
        try:
            folders = list(os.scandir(place))
        except FileNotFoundError:
            continue
        for folder in folders:
            if not folder.is_dir():
                continue
            matches = any(folder.name.startswith(name) for name in names)
            if matches:
                transcripts = [Path(e.path) for e in os.scandir(folder.path) if e.name.endswith(".jsonl")]
            else:
                transcripts = [Path(folder.path) / f"{s}.jsonl" for s in named]
                transcripts = [path for path in transcripts if path.is_file()]
            for path in transcripts:
                found.setdefault(path.stem, ([], path.stem in named))[0].append(path)

    for session, (transcripts, jobbed) in found.items():
        record = held["sessions"].get(session) or {}
        files = [f for transcript in transcripts for f in _files(transcript)]
        try:
            stats = [f.stat() for f in files]
            if not record and max(s.st_mtime for s in stats) < since - SLACK:
                continue
            stamp = [[str(f), s.st_mtime_ns, s.st_size] for f, s in zip(files, stats)]
            if record.get("stamp") == stamp and not (record.get("other") and jobbed):
                continue
            if "cwd" not in record:
                record["cwd"] = next(filter(None, map(_cwd_of, transcripts)), "")
            if not (jobbed or _ours(record["cwd"], common, roots)):
                held["sessions"][session] = {"cwd": record["cwd"], "stamp": stamp, "other": True}
                continue
            if time.monotonic() > deadline:
                held["sessions"][session] = {**record, "stamp": None, "unread": "not read yet"}
                continue
            _read_session(held, session, files, since, rates)
            record.update(stamp=stamp, unread="")
        except (ledger.LedgerError, OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
            record.update(stamp=None, unread=f"{type(exc).__name__}: {str(exc)[:200]}")
        record.pop("other", None)
        held["sessions"][session] = record


def figures(data_dir, project, limit=None, keep: bool = True, every: bool = False) -> dict:
    """The current release's cost against its limit (`limit` in dollars, a budget per release, 0 for none; else
    Autonomous Mode's), as plain values: release (its name, None before the first), since, on, ticked, limit_usd, total_usd (None when unknown),
    counted_usd (what could be counted), at_limit, unread ([{session, why}]), problem ("" or why nothing was counted),
    sessions ([{session, usd, folder}], the dearest first). Without `keep` nothing is recorded or written. With `every`,
    a budget per release with no start on record counts all there is."""
    data_dir, project = Path(data_dir), Path(project)
    mode = autonomous.state(data_dir, project)
    out = {"release": None, "since": "", "on": mode.on, "ticked": "spending" in mode.stops, "limit_usd": mode.limit_usd if limit is None else limit,
           "total_usd": None, "counted_usd": "0", "at_limit": True, "unread": [], "problem": "", "sessions": []}
    try:
        if limit is None:
            out["release"], out["since"] = current(data_dir, project)
        else:
            out["release"], out["since"] = capped(data_dir, project, mark=keep and limit > 0)
            if not out["since"] and not every:  # no cap yet and no start: a cap set now counts from now
                out["at_limit"] = False
                return out
        key, common = autonomous._who(project)
        with _kept(data_dir, common, key, out["since"], keep) as (held, write):
            if held is None:
                out["problem"] = "the kept count cannot be read; a new release starts a new one"
                return out
            since = _epoch(out["since"]) or 0
            try:
                _count(data_dir, project, held, since)
            finally:
                write()
    except Exception as exc:  # what cannot be read counts as at the limit
        out["problem"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        return out
    each: dict = {}
    for usd, session in held["calls"].values():
        each[session] = each.get(session, Decimal(0)) + Decimal(usd)
    total = sum(each.values(), Decimal(0))
    out["unread"] = [{"session": s, "why": r["unread"]} for s, r in held["sessions"].items() if r.get("unread")]
    out["sessions"] = [{"session": s, "usd": str(usd), "folder": held["sessions"].get(s, {}).get("cwd", "")}
                       for s, usd in sorted(each.items(), key=lambda kv: -kv[1])]
    out["counted_usd"] = str(total)
    out["total_usd"] = None if out["unread"] else str(total)
    out["at_limit"] = bool(out["unread"]) or total >= out["limit_usd"]
    return out


def shown(data_dir, project, cap: int) -> dict:
    """The Gates page's Budget row: what the current release has cost and since when, with a cap or before one."""
    found = figures(data_dir, project, cap)
    return {**{key: found[key] for key in ("release", "since", "total_usd", "counted_usd", "problem")},
            "unread": len(found["unread"]), "not_counted": NOT_COUNTED}


def words(found: dict) -> str:
    """The count in one line."""
    release = f"release {found['release']!r}" if found["release"] else "the release"
    if found["problem"]:
        return f"the cost of {release} cannot be read ({found['problem']}), which counts as at the limit"
    counted = ledger.usd(Decimal(found["counted_usd"]))
    if found["unread"]:
        first = found["unread"][0]
        return (f"the cost of {release} cannot be read in full ({len(found['unread'])} session(s), such as "
                f"{first['session']}: {first['why']}), which counts as at the limit of ${found['limit_usd']}; "
                f"{counted} could be counted")
    return f"{release} has cost {counted} of its ${found['limit_usd']} limit"


NOT_COUNTED = ("Not counted: sessions working in folders outside the repository and its worktrees, unless a jobs file "
               "names them.")


def listing(found: dict) -> str:
    """What `autonomous release` prints."""
    since = f"since {found['since']}" if found["since"] else "with no start on record"
    lines = [f"{words(found)[0].upper()}{words(found)[1:]}, {since}."]
    if not found["on"]:
        lines.append("Autonomous Mode is off: the limit holds nothing back.")
    lines.append(f"Sessions counted: {len(found['sessions'])}. {NOT_COUNTED}")
    lines += [f"  - {one['session']}  {ledger.usd(Decimal(one['usd']))}  {one['folder']}" for one in found["sessions"]]
    lines += [f"  - {one['session']}  cannot be read: {one['why']}" for one in found["unread"]]
    return "\n".join(lines)
