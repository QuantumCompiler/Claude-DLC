"""The cost of nested sessions as a tree, Conductor → Lead → job → Drafter, with dollars, tokens and time (the app's
Costs page, `/api/nest`), and the jobs being worked on now (`live`, Charter's page, `/api/nest/live`). For `live`,
only the times of the transcripts are read, never what is in them.

The jobs files are read and never written. Each session is priced from its transcript by the ledger, and the figure is
kept in <data>/nest/costs.json, so a deleted session still counts. A part that cannot be known is None, never 0.
A Drafter session that was handed several jobs is split between them at the hand-over times; the totals count it whole.

A drafting agent is a subagent of its Lead's session, so the Lead's figure already holds its cost: its row and its job
show it, and no total adds it again (unless no Lead's session here holds it).

Standard library only, Python 3.9 and later. No model calls.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from . import agent_bind, drafter, ledger, nest, titles
from . import settings as cfg

# Where the desktop app keeps a file per session.
APP_SUPPORT = Path.home() / "Library" / "Application Support" / "Claude"
_APP_ID = re.compile(r"local_[0-9a-f-]{36}")
_CLI_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
_FIGURES = ("usd", "tokens", "seconds")
_cache: dict = {}
ACTIVE_SECONDS = 180  # a transcript written this recently is a session at work
QUIET_SECONDS = 45 * 60  # quiet for longer, the job is no longer listed: more than a check's 30 minutes
NAME_MOST = 80


def cli_id(value):
    """`value` when it can be a Claude Code session id, else None."""
    return value if isinstance(value, str) and _CLI_ID.fullmatch(value) else None


# ------------------------------------------------------------------ which session a record means

def from_app(app_id, app_dir: Path | None = None):
    """Claude Code's id for the app's session id, from the app's session file; None when there is none."""
    if not (isinstance(app_id, str) and _APP_ID.fullmatch(app_id)):
        return None
    base = Path(app_dir or APP_SUPPORT) / "claude-code-sessions"
    for path in sorted(base.glob(f"*/*/{app_id}.json")):
        try:
            found = cli_id(json.loads(path.read_text(encoding="utf-8")).get("cliSessionId"))
        except (OSError, ValueError, AttributeError):
            continue
        if found:
            return found
    return None


def from_marks(data_dir, one: dict):
    """Claude Code's id of a Drafter record: its own, else the one its mark names."""
    found = cli_id(one.get("cli")) or cli_id(one.get("marked"))
    if found or not isinstance(one.get("id"), str):
        return found
    areas = [one["area"]] if one.get("area") else []  # none before it is placed in its worktree
    # A mark whose folder went to a later Drafter is known by the areas it had (`released`).
    sessions = {mark["session"] for mark in drafter.marks_for(data_dir, one["id"])
                if mark.get("released", mark["areas"]) == areas}
    return cli_id(sessions.pop()) if len(sessions) == 1 else None


def _earlier(job: dict) -> list:
    """The Leads and Conductors the job had before its latest brief."""
    found = job.get("earlier")
    return [e for e in found if isinstance(e, dict)] if isinstance(found, list) else []


# ------------------------------------------------------------------ pricing and the kept figures

def _when(call) -> float | None:
    """The call's time, None when it has no readable one."""
    try:
        return datetime.fromisoformat(call.timestamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def _seconds(calls: list) -> float:
    """From the first call to the last."""
    times = [when for when in map(_when, calls) if when is not None]
    return max(times) - min(times) if times else 0


def _there(session: str) -> bool:
    """Whether the session's transcript is still on disk, readable or not."""
    try:
        return ledger.find_transcript(session).is_file()
    except (ledger.LedgerError, OSError):
        return False


def _priced(calls: list, rates: dict | None) -> tuple:
    """(the calls' dollars as text, None when the ledger cannot price them; whether that is an estimate)."""
    if rates is not None:
        try:
            priced = ledger.cost_of_calls(calls, rates)
            return str(priced.total), bool(priced.estimated_calls)
        except ledger.LedgerError:
            pass
    return None, False


def _tokens(calls: list) -> dict:
    return {kind: sum(call.tokens[kind] for call in calls) for kind in ledger.KINDS}


def _parts(calls: list, rates: dict | None, bounds: dict) -> dict:
    """{handed number: figure} of the calls cut at the hand-over times in `bounds`; {} when a call has no readable time,
    for then no part is known. Tokens, dollars (Decimal) and seconds of the parts add up exactly to the whole: the times
    are floats close together, whose differences and their sums are exact."""
    times = [_when(call) for call in calls]
    if None in times:
        return {}
    first, last = min(times, default=0), max(times, default=0)
    out = {}
    for number, (start, end) in bounds.items():
        mine = [call for call, when in zip(calls, times)
                if (start is None or when >= start) and (end is None or when < end)]
        low = first if start is None else min(max(start, first), last)
        high = last if end is None else min(max(end, first), last)
        usd, estimated = _priced(mine, rates)
        out[str(number)] = {"from": start, "to": end, "usd": usd, "tokens": _tokens(mine), "seconds": high - low,
                            "estimated": estimated}
    return out


def price(session: str, rates: dict | None, bounds: dict | None = None):
    """{usd, tokens, seconds, estimated} of a session's transcript, subagents included; `usd` is None when the ledger
    cannot price it. None when there is no transcript that can be read. With `bounds` (see `_bounds`), `parts` too."""
    try:
        transcript = ledger.find_transcript(session)
        files = [transcript, *sorted((transcript.with_suffix("") / "subagents").glob("agent-*.jsonl"))]
        stamp = (str(rates), tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files),
                 tuple(sorted((bounds or {}).items())))
        hit = _cache.get(session)
        if hit and hit[0] == stamp:
            return hit[1]
        calls = ledger.session_calls(transcript)
    except (ledger.LedgerError, OSError, ValueError):
        return None
    usd, estimated = _priced(calls, rates)
    out = {"usd": usd, "tokens": _tokens(calls), "seconds": _seconds(calls), "estimated": estimated}
    if bounds:
        out["parts"] = _parts(calls, rates, bounds)
    _cache[session] = (stamp, out)
    return out


def price_agent(lead: str, agent_id: str, rates: dict | None):
    """As `price`, of one agent's own transcript under its Lead's session; None when there is none that can be read."""
    metas = agent_bind.metas(lead, agent_id)
    if len(metas) != 1:
        return None
    try:
        calls = ledger.read_calls(agent_bind.log_of(metas[0]), agent_id, open_tail=True)
    except (ledger.LedgerError, OSError, ValueError):
        return None
    usd, estimated = _priced(calls, rates)
    return {"usd": usd, "tokens": _tokens(calls), "seconds": _seconds(calls), "estimated": estimated}


# ------------------------------------------------------------------ one session, several jobs (`nest hand-over`)

def _number(one: dict) -> int:
    """How many hand-overs came before the record's job in its session."""
    value = one.get("handed")
    return value if isinstance(value, int) and value > 0 else 0


def _moment(value) -> float | None:
    """A recorded time, None when it cannot be used."""
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return at.timestamp() if at.tzinfo else None


def _handed(jobs: list) -> dict:
    """{session: {handed number: when that job's share begins, or None}} of the sessions that were handed another job.
    A handed record and those before it name their session themselves, so no mark is read."""
    found: dict = {}
    for job in jobs:
        for one in job["drafters"]:
            session = cli_id(one.get("cli")) or cli_id(one.get("marked"))
            if session:
                numbers = found.setdefault(session, {})
                numbers[_number(one)] = numbers.get(_number(one)) or _moment(one.get("since"))
    return {session: numbers for session, numbers in found.items() if max(numbers) > 0}


def _bounds(numbers: dict) -> dict:
    """{handed number: (start, end)} of the shares whose two ends are known; None is the session's own start or end."""
    order = sorted(numbers)
    cuts = [numbers[n] for n in order if n and numbers[n] is not None]
    if cuts != sorted(cuts):
        return {}
    out = {}
    for number in order:
        start = numbers[number] if number else None
        end = None if number == order[-1] else numbers.get(number + 1)
        if (number and start is None) or (number != order[-1] and end is None):
            continue
        out[number] = (start, end)
    return out


def _of(figure: dict) -> dict:
    """What a split was cut from: it holds only while the session's figure is this."""
    return {key: figure[key] for key in _FIGURES}


def _share(figure, number: int, bounds: dict):
    """The figure of one job's part of a session, None when it is not known."""
    try:
        split = figure["split"]
        part = split["parts"][str(number)]
        if split["of"] != _of(figure) or [part["from"], part["to"]] != list(bounds[number]):
            return None
        return part if _entry({**part, "at": ""}) else None
    except (KeyError, TypeError):
        return None


def costs_file(data_dir) -> Path:
    return Path(data_dir) / "nest" / "costs.json"


def _kept(data_dir):
    """The kept figures, {} when none are kept yet; None when the file cannot be read."""
    try:
        held = json.loads(costs_file(data_dir).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return held if isinstance(held, dict) else None


def _entry(held):
    """A kept entry when it has the right shape, else None."""
    try:
        if held["usd"] is not None:
            Decimal(held["usd"])
        sum(held["tokens"][kind] for kind in ledger.KINDS)
        float(held["seconds"])
        return held if isinstance(held["at"], str) else None
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None


class Figures:
    """Each session's figure: from its transcript, else as it was kept."""

    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.kept = _kept(data_dir)
        self.new: dict = {}
        try:
            self.rates = ledger.load_rates()
        except ledger.LedgerError:
            self.rates = None

    def of(self, session: str, bounds: dict | None = None) -> tuple:
        """(the figure or None, the date it was kept from when the session is gone, else None). Its `split`, kept with
        it, holds the parts `bounds` asks for; a kept split is never dropped for having none."""
        found = price(session, self.rates, bounds)
        held = _entry((self.kept or {}).get(session))
        if found is None:
            if not held:
                return None, None
            # A transcript that cannot be read just now is not a session that is gone.
            return held, None if _there(session) else held["at"][:10]
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        found = dict(found)
        parts = found.pop("parts", None)
        entry = {**found, "at": now}
        before = held.get("split") if held else None
        if parts:
            of = _of(found)
            if isinstance(before, dict) and before.get("of") == of and isinstance(before.get("parts"), dict):
                parts = {**before["parts"], **parts}
            entry["split"] = {"of": of, "parts": parts}
        elif before is not None:
            entry["split"] = before
        if (not held or held["at"][:10] != now[:10] or any(held.get(key) != found[key] for key in found)
                or entry.get("split") != before):
            self.new[session] = entry
        return entry, None

    def of_agent(self, lead, agent_id) -> tuple:
        """As `of`, for a drafting agent, kept under its own id."""
        if not (cli_id(lead) and agent_bind.valid_id(agent_id)):
            return None, None
        key = f"agent-{agent_id}"
        found = price_agent(lead, agent_id, self.rates)
        held = _entry((self.kept or {}).get(key))
        if found is None:
            return (held, held["at"][:10]) if held else (None, None)
        entry = {**found, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if not held or any(held.get(name) != found[name] for name in found):
            self.new[key] = entry
        return entry, None

    def save(self) -> None:
        """Keep what was priced. A file that cannot be read is left as it is."""
        if not self.new:
            return
        held = _kept(self.data_dir)
        if held is None:
            return
        try:
            nest._write(costs_file(self.data_dir), json.dumps({**held, **self.new}) + "\n")
        except OSError:
            return
        self.new = {}


def take(data_dir, jobs: list, app_dir: Path | None = None) -> None:
    """Keep the figures of these jobs' sessions while their transcripts are there."""
    sessions = []
    for job in jobs:
        for record in (job, *_earlier(job)):
            sessions += [cli_id(record.get("lead_cli")) or from_app(record.get("lead"), app_dir),
                         cli_id(record.get("conductor_cli")) or from_app(record.get("conductor"), app_dir)]
        sessions += [from_marks(data_dir, one) for one in job["drafters"]]
    # the cuts come from every job on file, not only the ones passed
    handed = _handed([*jobs, *(job for _, _, held in _read_jobs(Path(data_dir), None, []) for job in held)])
    figures = Figures(data_dir)
    for session in dict.fromkeys(filter(None, sessions)):
        figures.of(session, _bounds(handed[session]) if session in handed else None)
    for one in (one for job in jobs for one in job["drafters"] if nest._agent(one)):
        figures.of_agent(one.get("lead_cli"), one.get("agent_id"))
    figures.save()


# ------------------------------------------------------------------ sums

def _nothing() -> dict:
    """The sum of no parts."""
    return {"usd": Decimal(0), "tokens": 0, "seconds": 0, "partial": dict.fromkeys(_FIGURES, False),
            "known": dict.fromkeys(_FIGURES, False), "parts": 0, "estimated": False}


def _own(figure) -> dict:
    """One session's figure as a sum of one part; None is a session whose figures are unknown."""
    out = _nothing()
    out["parts"] = 1
    values = {} if figure is None else {
        "usd": None if figure["usd"] is None else Decimal(figure["usd"]),
        "tokens": sum(figure["tokens"][kind] for kind in ledger.KINDS), "seconds": figure["seconds"]}
    for key in _FIGURES:
        if values.get(key) is None:
            out["partial"][key] = True
        else:
            out[key] += values[key]
            out["known"][key] = True
    out["estimated"] = bool(figure and figure.get("estimated"))
    return out


def _add(*sums) -> dict:
    out = _nothing()
    for one in sums:
        for key in _FIGURES:
            out[key] += one[key]
            out["partial"][key] |= one["partial"][key]
            out["known"][key] |= one["known"][key]
        out["parts"] += one["parts"]
        out["estimated"] |= one["estimated"]
    return out


def _shown(total: dict) -> dict:
    """{usd, tokens, seconds, partial, unknown, estimated}: a figure with no known part is None; `partial` says that
    a part of some figure is unknown, and `unknown` names those figures."""
    unknown = [key for key in _FIGURES if total["partial"][key]]
    out = {key: total[key] if total["known"][key] or not total["parts"] else None for key in _FIGURES}
    if out["usd"] is not None:
        out["usd"] = str(out["usd"])
    return {**out, "partial": bool(unknown), "unknown": unknown, "estimated": total["estimated"]}


# ------------------------------------------------------------------ the tree

def _text(value):
    return value if isinstance(value, str) and value else None


def _read_jobs(data_dir: Path, only, unread: list) -> list:
    """[(project key, plugin, jobs)] of every jobs file that can be read; the others are named in `unread`."""
    found = []
    for path in sorted((data_dir / "leads").glob("*/*/jobs.jsonl")):
        key, plugin = path.parent.parent.name, path.parent.name
        if (only and key != only) or not nest._PLUGIN.fullmatch(plugin):
            continue
        try:
            found.append((key, plugin, nest.load_jobs(path)))
        except (nest.NestError, OSError):
            unread.append(str(path))
    return found


def _spares(data_dir: Path, key: str, plugin: str, unread: list) -> list:
    """The spares with no job beside one jobs file, as job entries; a file that cannot be read is named in `unread`."""
    path = data_dir / "leads" / key / plugin / "spares.jsonl"
    try:
        return [{**entry, "spare": True} for entry in nest.spare_entries(data_dir, path)]
    except (nest.NestError, OSError):
        unread.append(str(path))
        return []


def _has_lead(record: dict) -> bool:
    return bool(record.get("lead") or record.get("lead_cli"))


class _Tree:
    def __init__(self, data_dir: Path, app_dir):
        self.data_dir, self.app_dir = data_dir, app_dir
        self.figures = Figures(data_dir)
        self.conductors: dict = {}
        self.leads: dict = {}
        self.claimed: set = set()  # sessions that already have their place in the totals
        self.handed: dict = {}  # see _handed
        self.drafted: dict = {}  # a handed session's numbers that already have their row

    def identity(self, records: list, cli_key: str, app_key: str) -> tuple:
        """(Claude Code's id or None, the app's id or None) of the session these job records name."""
        cli = next(filter(None, (cli_id(r.get(cli_key)) for r in records)), None)
        app = next(filter(None, (_text(r.get(app_key)) for r in records)), None)
        return cli or from_app(app, self.app_dir), app

    def conductor(self, records: list) -> dict:
        cli, app = self.identity(records, "conductor_cli", "conductor")
        return self.conductors.setdefault(cli or app or "unrecorded", {"cli": cli, "leads": []})

    def lead(self, project: str, plugin: str, batch, records: list, above: list) -> dict:
        cli, app = self.identity(records, "lead_cli", "lead")
        key = cli or app or (project, plugin, batch)
        conductor = self.conductor(above)
        found = self.leads.get(key)
        if found is None:
            found = self.leads[key] = {"cli": cli, "plugin": plugin, "jobs": []}
            conductor["leads"].append(found)
        return found

    def add(self, project: str, plugin: str, jobs: list) -> None:
        batches: dict = {}
        for job in jobs:
            batches.setdefault(job["batch"], []).append(job)
            for before in _earlier(job):
                if _has_lead(before):
                    self.lead(project, plugin, before.get("batch"), [before], [before])
        for batch, members in sorted(batches.items()):
            if not any(_has_lead(job) or job["drafters"] for job in members):
                continue  # no Lead has run it
            for job in members:
                self.lead(project, plugin, batch, [job] if _has_lead(job) else members, members)["jobs"].append(job)

    def session(self, session) -> tuple:
        """(the sum, the date it was kept from or None) of a Conductor's or a Lead's own session."""
        if session is None:
            return _own(None), None
        if session in self.claimed:
            return _nothing(), None
        self.claimed.add(session)
        figure, kept = self.figures.of(session)
        return _own(figure), kept

    def drafter(self, one: dict, plugin: str):
        """(the Drafter's node, the sum its job shows, the sum the totals count), or None when its session already has
        its place. A session handed several jobs has a row for each, with that job's share; the totals count the whole
        session once, where its first row is."""
        if nest._agent(one):
            return self.agent(one, plugin)
        session = from_marks(self.data_dir, one)
        numbers, number = self.handed.get(session), _number(one)
        if numbers is None:
            if session in self.claimed or (session is None and one.get("unused")):
                return None
        elif number in self.drafted.get(session, ()) or (session in self.claimed and session not in self.drafted):
            return None
        started = bool(session or one.get("session"))
        bounds = None if numbers is None else _bounds(numbers)
        figure, kept = None, None
        if session:
            figure, kept = self.figures.of(session, bounds)
        counted = _nothing()
        if started and session not in self.claimed:
            counted = _own(figure)
        if session:
            self.claimed.add(session)
        total = counted
        if numbers is not None:
            self.drafted.setdefault(session, set()).add(number)
            total = _own(_share(figure, number, bounds))
        past = one.get("state") != "open" or nest._lost(one)
        return self.node(one, "session", past, started, kept, total), total, counted

    def agent(self, one: dict, plugin: str) -> tuple:
        """As `drafter`, for a drafting agent: the totals count nothing of it where its Lead's session has its place."""
        lead, agent_id = cli_id(one.get("lead_cli")), one.get("agent_id")
        total, counted, kept = _nothing(), _nothing(), None
        if agent_id:
            figure, kept = self.figures.of_agent(lead, agent_id)
            total = _own(figure)
            if lead not in self.claimed:
                counted = total
        node = self.node(one, "agent", one.get("state") != "open", bool(agent_id), kept, total)
        # under its job, an agent's row needs only what it does: its record's title repeats the job's name
        activity = str(one.get("activity") or "")
        number, attempt = (one.get(key) if isinstance(one.get(key), int) else 1 for key in ("number", "attempt"))
        node["title"] = (titles.words(plugin).get(activity, activity) + (f" {number}" if number > 1 else "")
                         + (f" (try {attempt})" if attempt > 1 else ""))
        return node, total, counted

    @staticmethod
    def node(one: dict, kind: str, past: bool, started: bool, kept, total: dict) -> dict:
        return {"id": str(one.get("id", "")), "title": _text(one.get("title")) or _text(one.get("activity")) or "",
                "model": (_text(one.get("family")) or "").capitalize(), "state": str(one.get("state", "")),
                "kind": kind, "past": past, "moved_up": bool(one.get("moved_up")), "started": started,
                "kept_from": kept, **_shown(total)}


def _quiet(session, now: float):
    """Seconds since the session's transcript, its sub-agents' included, was last written: file times only. None when
    there is no transcript to be found."""
    if session is None:
        return None
    try:
        transcript = ledger.find_transcript(session)
        newest = transcript.stat().st_mtime
    except (ledger.LedgerError, OSError):
        return None
    for path in (transcript.with_suffix("") / "subagents").glob("agent-*.jsonl"):
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue
    return max(0.0, now - newest)


def _doing(lead, drafter_session, has_drafter: bool, file_age: float, now: float):
    """What a running job's sessions are doing: "writing", "checking", "waiting" or "unknown"; None once the job no
    longer counts as running: every transcript there is has been quiet too long, or there is none and the jobs file
    (`file_age` seconds old) has been too."""
    by_lead, by_drafter = _quiet(lead, now), _quiet(drafter_session, now)
    if by_drafter is not None and by_drafter <= ACTIVE_SECONDS:
        return "writing"
    if by_lead is not None and by_lead <= ACTIVE_SECONDS:
        return "checking"
    known = [quiet for quiet in (by_lead, by_drafter) if quiet is not None]
    if min(known, default=file_age) > QUIET_SECONDS:
        return None
    if by_lead is None or (has_drafter and by_drafter is None):
        return "unknown"
    return "waiting"


def own_activity(job: dict, app, now: float) -> tuple:
    """(what a Lead does with a job of its own: "writing", "waiting" or "unknown"; whether the job still counts as
    worked on; the time to show: since when it is the Lead's while that may be so, else when the Lead last wrote).
    `app` is the Lead's app id. The Lead is judged as a running job's sessions are (`_doing`)."""
    held = nest.owned(job)
    lead = cli_id(held.get("lead_cli")) or cli_id(job.get("lead_cli")) or from_app(app)
    quiet, since = _quiet(lead, now), _since(held)
    started = _moment(since)
    age = quiet if quiet is not None else now - started if started is not None else QUIET_SECONDS + 1
    listed = age <= QUIET_SECONDS and not nest._app_gone(app)
    if listed and quiet is None:
        return "unknown", True, since
    if listed and quiet <= ACTIVE_SECONDS:
        return "writing", True, since
    last = since if quiet is None else datetime.fromtimestamp(now - quiet, timezone.utc).isoformat(timespec="seconds")
    return "waiting", listed, last


def _since(one: dict):
    """When `nest` recorded the Drafter's start, else None."""
    value = one.get("since")
    try:
        datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return value


def _latest_since(job: dict):
    return max(filter(None, map(_since, job["drafters"])), default=None)


def _words(value) -> str:
    return " ".join(str(value or "").split())


def _row(plugin: str, job: dict, doing: str, since) -> dict:
    """One job as the page shows it: never its task, a title, a path or a session."""
    ticket = _words(job.get("ticket")).lstrip("#")[:NAME_MOST] or None
    given = _words(job.get("name"))
    if given == job["id"]:  # an id is not a name in plain words
        given = ""
    name = given or (f"ticket {ticket}" if ticket else _words(re.sub(r"[-_.]+", " ", job["id"])))
    return {"plugin": plugin, "name": name[:NAME_MOST], "ticket": ticket, "doing": doing, "since": since}


def _live_rows(data_dir, plugin: str, jobs: list, file_age: float, now: float) -> list:
    """The rows of one plugin's jobs file: its latest batch's running jobs and those a Lead does itself (`by` "lead"),
    and for a Lead at work with none of them, the job it last worked on, unless that one is done."""
    batch = nest._batch(jobs)
    latest = [job for job in jobs if job["batch"] == batch]
    of_batch = next((job for job in latest if _has_lead(job)), {})  # a job drafted before its Lead was recorded
    rows, busy, leads = [], set(), {}
    for job in latest:
        record = job if _has_lead(job) else of_batch
        app = _text(record.get("lead"))
        if nest._app_gone(app):
            continue
        lead = cli_id(record.get("lead_cli")) or from_app(app)
        who = lead or app
        if nest.owned(job):
            doing, listed, at = own_activity(job, app, now)
            if listed:
                busy.add(who)
                rows.append({**_row(plugin, job, doing, at), "by": "lead"})
            continue
        if _has_lead(job) and not nest._elsewhere(job):  # never listed as the job a Lead is checking
            leads.setdefault(who, (lead, []))[1].append(job)
        if job["state"] != "running":
            continue
        busy.add(who)
        one = next((d for d in reversed(job["drafters"]) if d.get("state") == "open" and not nest._lost(d)), None)
        session = (from_marks(data_dir, one) or from_app(one.get("session"))) if one else None
        doing = _doing(lead, session, bool(one and (one.get("session") or one.get("cli"))), file_age, now)
        if doing:
            rows.append(_row(plugin, job, doing, _since(one) if one else _latest_since(job)))
    for who, (lead, members) in leads.items():
        if who in busy:
            continue
        quiet = _quiet(lead, now)
        if quiet is None or quiet > ACTIVE_SECONDS:
            continue
        worked = [job for job in members if job["drafters"]] or members
        # the latest start recorded; among jobs with none, the last in the file
        last = max(enumerate(worked), key=lambda found: (_latest_since(found[1]) or "", found[0]))[1]
        if last["state"] not in ("done", "stopped"):  # accepted or merged work is not being worked on
            rows.append(_row(plugin, last, "checking", _latest_since(last)))
    return rows


def live(data_dir, project_key: str, now: float | None = None) -> dict:
    """The jobs of one project being worked on now, over leads/<key>/*/jobs.jsonl: {"state", "leads", "jobs"}. A jobs
    file that cannot be read or parsed makes the state "unreadable", so no empty list reads as nobody working."""
    now = time.time() if now is None else now
    out = {"state": "ok", "leads": False, "jobs": []}
    folder = Path(data_dir) / "leads" / project_key
    try:
        with os.scandir(folder) as entries:
            plugins = sorted(e.name for e in entries if e.is_dir() and nest._PLUGIN.fullmatch(e.name))
    except FileNotFoundError:
        return out
    except OSError:
        return {**out, "state": "unreadable"}
    for plugin in plugins:
        path = folder / plugin / "jobs.jsonl"
        try:
            jobs = nest.load_jobs(path)
            if not jobs:  # none, or no jobs file
                continue
            file_age = now - path.stat().st_mtime
        except (nest.NestError, OSError, RecursionError):
            out["state"] = "unreadable"
            continue
        out["leads"] = out["leads"] or any(_has_lead(job) or bool(job["drafters"]) for job in jobs)
        out["jobs"] += _live_rows(data_dir, plugin, jobs, file_age, now)
    return out


def tree(data_dir, only: str | None = None, app_dir: Path | None = None, project: Path | None = None) -> dict:
    """The tree of one project's nested sessions (every project's when none is named) with its totals. `project` is
    the folder whose settings say whether nesting is on."""
    data_dir = Path(data_dir)
    unread: list = []
    made = _Tree(data_dir, app_dir)
    read = [(key, plugin, jobs + _spares(data_dir, key, plugin, unread))
            for key, plugin, jobs in _read_jobs(data_dir, only, unread)]
    made.handed = _handed([job for _, _, jobs in read for job in jobs])
    for key, plugin, jobs in read:
        made.add(key, plugin, jobs)
    if made.figures.kept is None:
        unread.append(str(costs_file(data_dir)))
    # A session is counted once, at its highest level: Conductors take theirs first, then Leads, then Drafters.
    placed = [(c, *made.session(c["cli"])) for c in made.conductors.values()]
    own_leads = {id(lead): made.session(lead["cli"]) for c, _, _ in placed for lead in c["leads"]}
    conductors, levels = [], {"conductor": [], "lead": [], "drafter": []}
    for conductor, own, kept in placed:
        leads, under = [], []
        for lead in conductor["leads"]:
            lead_own, lead_kept = own_leads[id(lead)]
            jobs, sums = [], []
            for job in lead["jobs"]:
                drafters = [d for d in (made.drafter(one, lead["plugin"]) for one in job["drafters"]) if d]
                total = _add(*(share for _, share, _ in drafters))
                levels["drafter"] += [counted for _, _, counted in drafters]
                sums.append(_add(*(counted for _, _, counted in drafters)))  # not the rows: a share may be unknown
                # the job's name as the status page has it, never its task; a spare stands for no job and says so
                state = job["state"]
                if nest.owned(job):  # the page shows the state's words
                    doing, _, at = own_activity(job, job.get("lead"), time.time())
                    state = (f"quiet since {nest.when_words(at)} (the Lead's own)" if doing == "waiting" else
                             f"being written by the Lead since {nest.when_words(at)}")
                jobs.append({"id": job["id"], "state": state,
                             "title": job["task"] if job.get("spare") else _row(lead["plugin"], job, "", None)["name"],
                             "result": nest.result_words(job), "drafters": [node for node, _, _ in drafters],
                             **_shown(total)})
            total = _add(lead_own, *sums)
            levels["lead"].append(lead_own)
            under.append(total)
            leads.append({"title": titles.lead(lead["plugin"]), "jobs": jobs, "kept_from": lead_kept,
                          "own": _shown(lead_own), **_shown(total)})
        levels["conductor"].append(own)
        conductors.append({"title": titles.conductor(), "leads": leads, "kept_from": kept, "own": _shown(own),
                           **_shown(_add(own, *under))})
    made.figures.save()
    try:
        values = cfg.load(data_dir, project)["values"]
        enabled = bool(values["enabled"] and values["nest.enabled"])
    except (cfg.SettingsError, OSError):
        enabled = False
    sums = {level: _add(*parts) for level, parts in levels.items()}
    return {"enabled": enabled, "unread": unread, "conductors": conductors,
            "levels": {level: _shown(total) for level, total in sums.items()},
            "total": _shown(_add(*sums.values()))}
