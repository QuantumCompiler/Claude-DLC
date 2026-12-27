"""What the app (/orchestra:open) shows, read from the data folder and Claude Code's session records.

Read only, except that describing a run never writes either. Standard library only. No model calls.
"""

from __future__ import annotations

import json
import re
import time
from decimal import Decimal
from pathlib import Path

from . import controller, flows, hub, ledger, playbook, runs
from . import project_key as pkey
from . import settings as cfg

LIST_LIMIT = 50
SESSION_LIMIT = 30
TEXT_LIMIT = 200_000
_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
_cost_cache: dict = {}
# a flow run's status as the app's runs list shows it
FLOW_RESULT = {"pass": "pass", "fail": "fail", "stopped": "fail", "running": "unfinished", "paused": "unfinished"}


def _read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _text(path: Path) -> str | None:
    try:
        with path.open(errors="replace") as fh:
            return fh.read(TEXT_LIMIT)
    except OSError:
        return None


# ---------------------------------------------------------------- playbook runs


def _result(state: dict) -> str:
    if not state.get("done"):
        return "unfinished"
    if playbook.budget_stopped(state):
        return "stopped"
    if not playbook.passed(state):
        return "fail"
    return "unreviewed" if playbook.unreviewed(state) else "pass"


def keys_for(data_dir: Path) -> hub.Keys:
    return hub.Keys(pkey.hub_root(data_dir))


def _only(rows: list[dict], project: str | None) -> list[dict]:
    """The rows of one project; all of them when none is named."""
    return [r for r in rows if r.get("key") == project] if project else rows


def _persona(name) -> str:
    """The plugin of a `<id>:<name>` routine or stage pack; '' for any other name."""
    head, sep, _ = name.partition(":") if isinstance(name, str) else ("", "", "")
    return head if sep else ""


def _run_persona(state: dict) -> str:
    """A playbook run's plugin: by its routine's name, else by its stage pack's."""
    routine, pack = state.get("routine"), state.get("stage_pack")
    name = routine.get("name") if isinstance(routine, dict) else None
    return _persona(name or (pack.get("name") if isinstance(pack, dict) else None))


def list_runs(data_dir: Path, project: str | None = None) -> list[dict]:
    """Every playbook run, newest first: each session's latest from its state, earlier ones from their report."""
    out = []
    key = keys_for(data_dir)
    base = data_dir / "playbook"
    states = {p.stem: _read_json(p) for p in base.glob("*.json")}
    for session, state in states.items():
        if not state or "rules" not in state:
            continue
        out.append({"session": session, "run": state.get("run_id") or "", "title": state["rules"].get("title", "?"),
                    "kind": {"build": "implementation"}.get(state.get("kind", "port"), state.get("kind", "port")), "started": state.get("started", ""),
                    "project": state.get("project", ""), "result": _result(state),
                    "key": key(state.get("project"), state.get("project_key")),
                    "rounds": state.get("rounds", 0), "outcome": state.get("outcome"), "persona": _run_persona(state)})
        if state.get("flow_run"):  # an implementation a flow ran
            out[-1]["parent"] = state["flow_run"]
    for row in out:
        row["name"] = key.name(row["key"], row["project"])
    for report in base.glob("*/*/report.md"):
        run, session = report.parent.name, report.parent.parent.name
        if (states.get(session) or {}).get("run_id") == run:
            continue
        text = _text(report) or ""
        head = re.match(r"Orchestra (\w+) report: (.*)", text)  # "build" in a report written before the rename
        result = re.search(r"^RESULT: (pass|fail|stopped(?= \(budget\)))( \(last fix not reviewed\)| \(budget\))?", text, re.M)
        stamp = re.match(r"(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)", run)
        # an earlier run of a session, in most cases in the folder its latest one is in
        where = (states.get(session) or {}).get("project", "")
        recorded = (_text(report.parent / "project_key") or "").strip()
        own = key(where, recorded or (states.get(session) or {}).get("project_key"))
        out.append({"session": session, "run": run, "title": head.group(2) if head else run,
                    "kind": ("implementation" if head.group(1) == "build" else head.group(1)) if head else "", "project": where, "key": own,
                    "name": key.name(own, where),
                    "started": "{}-{}-{}T{}:{}:{}Z".format(*stamp.groups()) if stamp else "",
                    "result": ("unreviewed" if result.group(2) and "fix" in result.group(2) else result.group(1)) if result else "unfinished", "rounds": None, "outcome": None, "persona": ""})
        parent = (_text(report.parent / "flow_run") or "").strip()
        if parent:
            out[-1]["parent"] = parent
    for f in base.parent.glob("flows/*/state.json"):
        state = _read_json(f)
        if not state or "tree" not in state:
            continue
        where = state.get("project", "")
        own = key(where, state.get("project_key"))
        out.append({"session": "flows", "run": state.get("run_id") or f.parent.name, "title": state.get("routine", "?"),
                    "kind": "flow", "started": state.get("started", ""), "project": where,
                    "result": FLOW_RESULT.get(state.get("status"), "unfinished"), "key": own,
                    "name": key.name(own, where), "rounds": None, "outcome": None, "persona": _persona(state.get("routine"))})
    out.sort(key=lambda r: r["started"], reverse=True)
    return _only(out, project)


def run_detail(data_dir: Path, session: str, run: str) -> dict | None:
    """One run, with its saved report, brief and last diff. None when there is no such run."""
    if not _NAME.match(session) or (run and not _NAME.match(run)):
        return None
    row = next((r for r in list_runs(data_dir) if r["session"] == session and r["run"] == run), None)
    if row is None:
        return None
    if session == "flows":  # a flow run: its report is all there is
        state = flows.load(data_dir, run) or {}
        return {**row, "report": _text(flows.flow_dir(data_dir, run) / "report.md")
                or (flows.report_text(state, data_dir) if state else None),
                "brief": None, "diff": None, "checks": [], "reviews": []}
    folder = data_dir / "playbook" / session
    if run:
        folder = folder / run
    state = _read_json(data_dir / "playbook" / f"{session}.json") or {}
    current = (state.get("run_id") or "") == run
    diffs = sorted(folder.glob("diff-*.patch"), key=lambda p: (len(p.name), p.name))
    return {**row,
            "report": _text(folder / "report.md"), "brief": _text(folder / "brief.md"),
            "diff": _text(diffs[-1]) if diffs else None,
            "checks": [{"ok": c.get("ok"), "exit": c.get("exit"), "summary": c.get("summary", "")}
                       for c in state.get("checks", [])] if current else [],
            "reviews": [{"verdict": h.get("verdict"), "issues": h.get("issues", "")}
                        for h in state.get("review_history", [])] if current else []}


# ---------------------------------------------------------------- sessions and their cost


def recent_sessions(data_dir: Path, project: str | None = None) -> list[dict]:
    """Sessions Orchestra has seen (decision log and playbook runs), latest activity first."""
    seen: dict[str, dict] = {}
    key = keys_for(data_dir)
    for e in controller.read_events(data_dir):
        sid = e.get("session")
        if not sid or not _NAME.match(sid) or sid.startswith("flow-"):  # a flow's build has no session of its own
            continue
        row = seen.setdefault(sid, {"session": sid, "project": "", "last": "", "events": 0})
        row["events"] += 1
        row["project"] = e.get("project") or row["project"]
        row["key"] = key(e.get("project"), e.get("project_key")) or row.get("key", "")
        row["last"] = max(row["last"], e.get("t", ""))
    rows = _only(sorted(seen.values(), key=lambda r: r["last"], reverse=True), project)[:SESSION_LIMIT]
    for row in rows:
        row["name"] = key.name(row.get("key", ""), row["project"])
    return rows


def session_cost(session: str, rates: dict) -> dict:
    """One session's cost, or {"error"}: what the ledger cannot price is said, never guessed."""
    if not _NAME.match(session):
        return {"error": "not a session id"}
    try:
        transcript = ledger.find_transcript(session)
        files = [transcript, *sorted((transcript.with_suffix("") / "subagents").glob("agent-*.jsonl"))]
        stamp = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files)
        hit = _cost_cache.get(session)
        if hit and hit[0] == stamp:
            return hit[1]
        out = ledger.cost_of_calls(ledger.session_calls(transcript), rates).as_dict()
    except (ledger.LedgerError, OSError) as exc:
        return {"error": str(exc)}
    _cost_cache[session] = (stamp, out)
    return out


def costs(data_dir: Path, project: str | None = None) -> dict:
    rates = ledger.load_rates()
    rows = []
    for s in recent_sessions(data_dir, project):
        rows.append({**s, **session_cost(s["session"], rates)})
    return {"rates_read_on": str(rates["read_on"]), "sessions": rows}


PLAN_LIMITS_NAME = "plan-limits.json"
PLAN_WINDOWS = ("five_hour", "seven_day")


def plan_limits(data_dir: Path, now: float | None = None, stale_minutes: float = 15) -> dict:
    """The plan limits the status line last saw (<data>/plan-limits.json), or {"available": false}.

    A window whose reset time has passed is dropped. `fresh` is false when the reading is older than
    `stale_minutes` (gates.plan_limit.stale_minutes) or has no capture time. Reads only that file; nothing is invented."""
    snap = _read_json(data_dir / PLAN_LIMITS_NAME)
    if not snap:
        return {"available": False}
    now = time.time() if now is None else now
    out: dict = {"available": True, "fresh": False}
    captured = snap.get("captured_at")
    if isinstance(captured, (int, float)) and not isinstance(captured, bool):
        out["captured_at"] = captured
        out["age_seconds"] = max(0, int(now - captured))
        out["fresh"] = now - captured <= stale_minutes * 60
    for name in PLAN_WINDOWS:
        w = snap.get(name)
        if not isinstance(w, dict):
            continue
        used, resets = w.get("used_percentage"), w.get("resets_at")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (used, resets)):
            continue
        if resets <= now:
            continue
        out[name] = {"used_percentage": used, "resets_at": resets}
    return out


# ---------------------------------------------------------------- measurements, activity, home


def measurements(data_dir: Path) -> dict:
    """Recorded on/off runs per task, and what /orchestra:tune would propose."""
    tasks = []
    base = runs.runs_dir(data_dir)
    for folder in sorted(p for p in base.glob("*") if p.is_dir() and runs.TASK_RE.match(p.name)):
        try:
            records, unfit = runs.read_runs(data_dir, folder.name)
        except ledger.LedgerError as exc:
            tasks.append({"task": folder.name, "error": str(exc)})
            continue
        if not records and unfit:
            tasks.append({"task": folder.name, "error": f"The run record {unfit[0]} in {folder.name} is damaged or "
                          "incomplete: it needs orchestra on or off, check pass or fail, and a total_usd."})
        if records:
            result = runs.compare(records)
            tasks.append({"task": folder.name, **json.loads(json.dumps(result, default=str)),
                          "records": [{"orchestra": r["orchestra"], "check": r["check"], "usd": r["total_usd"],
                                       "start": r.get("start", "")} for r in records]})
    try:
        tune = controller.tune(data_dir, cfg.load(data_dir, None)["values"], ledger.load_rates())
    except (ledger.LedgerError, cfg.SettingsError, OSError) as exc:
        tune = {"proposals": [], "notes": [str(exc)]}
    return {"tasks": tasks, "tune": json.loads(json.dumps(tune, default=str))}


def activity(data_dir: Path, describe, project: str | None = None) -> list[dict]:
    """The latest gate, filter and Digest decisions, in the words /orchestra:why uses."""
    key = keys_for(data_dir)
    out = []
    for e in reversed(controller.read_events(data_dir)):
        if e.get("part") not in ("gate", "filter", "digest", "models"):
            continue
        own = key(e.get("project"), e.get("project_key"))
        if project and own != project:
            continue
        out.append({"t": e.get("t", ""), "session": e.get("session", ""), "project": e.get("project", ""),
                    "name": key.name(own, e.get("project")), "part": e["part"], "text": describe(e)})
        if len(out) >= LIST_LIMIT * 4:
            break
    return out


def home(data_dir: Path, project: Path | None, only: str | None = None) -> dict:
    loaded = cfg.load(data_dir, project)
    values = loaded["values"]
    all_runs = list_runs(data_dir, only)
    latest = recent_sessions(data_dir, only)[:1]
    return {"version": cfg.plugin_version(), "enabled": values["enabled"], "enabled_source": loaded["sources"]["enabled"],
            "parts": {"Digest": values["digest.enabled"], "Gatekeeper": values["gatekeeper.enabled"]},
            "project": str(project) if project else None, "data": str(data_dir),
            "runs": all_runs[:5], "runs_total": len(all_runs),
            "latest": ({**latest[0], **session_cost(latest[0]["session"], ledger.load_rates())} if latest else None)}
