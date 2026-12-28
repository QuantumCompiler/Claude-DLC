"""The cost of nested sessions as a tree, Conductor → Lead → job → Drafter, with dollars, tokens and time (the app's
Costs page, `/api/nest`), and the jobs being worked on now (`live`, Charter's page, `/api/nest/live`). For `live`,
only the times of the transcripts are read, never what is in them.

The jobs files are read and never written. Each session is priced from its transcript by the ledger, and the figure is
kept in <data>/nest/costs.json, so a deleted session still counts. A part that cannot be known is None, never 0.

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

from . import drafter, ledger, nest, titles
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

def _seconds(calls: list) -> float:
    """From the first call to the last."""
    times = []
    for call in calls:
        try:
            times.append(datetime.fromisoformat(call.timestamp.replace("Z", "+00:00")).timestamp())
        except (AttributeError, ValueError):
            continue
    return max(times) - min(times) if times else 0


def _there(session: str) -> bool:
    """Whether the session's transcript is still on disk, readable or not."""
    try:
        return ledger.find_transcript(session).is_file()
    except (ledger.LedgerError, OSError):
        return False


def price(session: str, rates: dict | None):
    """{usd, tokens, seconds, estimated} of a session's transcript, subagents included; `usd` is None when the ledger
    cannot price it. None when there is no transcript that can be read."""
    try:
        transcript = ledger.find_transcript(session)
        files = [transcript, *sorted((transcript.with_suffix("") / "subagents").glob("agent-*.jsonl"))]
        stamp = (str(rates), tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files))
        hit = _cache.get(session)
        if hit and hit[0] == stamp:
            return hit[1]
        calls = ledger.session_calls(transcript)
    except (ledger.LedgerError, OSError, ValueError):
        return None
    usd, estimated = None, False
    if rates is not None:
        try:
            priced = ledger.cost_of_calls(calls, rates)
            usd, estimated = str(priced.total), bool(priced.estimated_calls)
        except ledger.LedgerError:
            pass
    out = {"usd": usd, "tokens": {kind: sum(call.tokens[kind] for call in calls) for kind in ledger.KINDS},
           "seconds": _seconds(calls), "estimated": estimated}
    _cache[session] = (stamp, out)
    return out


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

    def of(self, session: str) -> tuple:
        """(the figure or None, the date it was kept from when the session is gone, else None)."""
        found = price(session, self.rates)
        held = _entry((self.kept or {}).get(session))
        if found is None:
            if not held:
                return None, None
            # A transcript that cannot be read just now is not a session that is gone.
            return held, None if _there(session) else held["at"][:10]
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        entry = {**found, "at": now}
        if not held or held["at"][:10] != now[:10] or any(held.get(key) != found[key] for key in found):
            self.new[session] = entry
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
    figures = Figures(data_dir)
    for session in dict.fromkeys(filter(None, sessions)):
        figures.of(session)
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


def _has_lead(record: dict) -> bool:
    return bool(record.get("lead") or record.get("lead_cli"))


class _Tree:
    def __init__(self, data_dir: Path, app_dir):
        self.data_dir, self.app_dir = data_dir, app_dir
        self.figures = Figures(data_dir)
        self.conductors: dict = {}
        self.leads: dict = {}
        self.claimed: set = set()  # sessions that already have their place in the totals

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

    def drafter(self, one: dict):
        """(the Drafter's node, its sum), or None when its session already has its place."""
        session = from_marks(self.data_dir, one)
        if session in self.claimed or (session is None and one.get("unused")):
            return None
        started = bool(session or one.get("session"))
        figure, kept = None, None
        if session:
            self.claimed.add(session)
            figure, kept = self.figures.of(session)
        total = _own(figure) if started else _nothing()
        node = {"id": str(one.get("id", "")), "title": _text(one.get("title")) or _text(one.get("activity")) or "",
                "model": (_text(one.get("family")) or "").capitalize(), "state": str(one.get("state", "")),
                "moved_up": bool(one.get("moved_up")), "started": started, "kept_from": kept, **_shown(total)}
        return node, total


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
    name = _words(job.get("name")) or (f"ticket {ticket}" if ticket else _words(re.sub(r"[-_.]+", " ", job["id"])))
    return {"plugin": plugin, "name": name[:NAME_MOST], "ticket": ticket, "doing": doing, "since": since}


def _live_rows(data_dir, plugin: str, jobs: list, file_age: float, now: float) -> list:
    """The rows of one plugin's jobs file: its latest batch's running jobs, and for a Lead at work with none of them
    (it is testing or merging), the job it last worked on."""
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
        if _has_lead(job) and not nest._elsewhere(job):  # never listed as the job a Lead is checking
            leads.setdefault(who, (lead, []))[1].append(job)
        if job["state"] != "running":
            continue
        busy.add(who)
        one = next((d for d in reversed(job["drafters"]) if d.get("state") == "open"), None)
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
        if last["state"] != "stopped":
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
    for key, plugin, jobs in _read_jobs(data_dir, only, unread):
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
                drafters = [d for d in (made.drafter(one) for one in job["drafters"]) if d]
                total = _add(*(s for _, s in drafters))
                levels["drafter"] += [s for _, s in drafters]
                sums.append(total)
                jobs.append({"id": job["id"], "state": job["state"], "title": _text(job.get("task")) or job["id"],
                             "drafters": [node for node, _ in drafters], **_shown(total)})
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
