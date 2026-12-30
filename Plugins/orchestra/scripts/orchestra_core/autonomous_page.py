"""What the app's Autonomous page and its marks show, over every project (page_server.py).

It reads the mode (autonomous.py), Stop everything (stop_all.py), the tickets set aside (aside.py) and the release's
cost (release_budget.py). It records no yes, turns no mode on and resumes nothing: for those it gives the words the
user sends, or the command they run. Its one write of its own is marking a choice read.

A project is one of the hub's registry, or one the record of yeses holds in the mode.

Standard library only. No model calls.
"""

from __future__ import annotations

from pathlib import Path

from . import approvals, aside, autonomous, hub, phone, release_budget, stop_all
from . import project_key as pkey
from . import settings as cfg

TURN_ON = "/orchestra:create autonomous mode on"
TURN_OFF = "/orchestra:create autonomous mode off"


def _folder(paths) -> str:
    """The first of these folders that is still there, "" when none is."""
    for path in paths:
        if path and Path(path).is_dir():
            return str(path)
    return ""


def _recorded(data_dir) -> dict:
    """{project key: folder} of every project the record of yeses names for the mode. {} when it cannot be read."""
    try:
        entries = approvals._read(approvals.folder(data_dir) / "log.jsonl")[0]
    except (OSError, ValueError):
        return {}
    found: dict = {}
    for entry in entries:
        if entry.get("kind") == "autonomous" and entry.get("key") and entry.get("project"):
            found[entry["key"]] = str(entry["project"])
    return found


def projects(data_dir) -> list:
    """[{key, name, path, paths, mode}]: the hub's projects (a hidden one only while it is in the mode), then the ones
    only the record holds in the mode. The ones in the mode come first."""
    rows, seen = [], set()
    for row in hub.projects(pkey.hub_root(data_dir), only=None):
        path = _folder(row["paths"])
        if not path:
            continue
        mode = autonomous.state(data_dir, path)
        if row["hidden"] and not mode.on:
            continue
        seen.add(row["key"])
        rows.append({"key": row["key"], "name": row["name"], "path": path, "paths": row["paths"], "mode": mode})
    for key, path in _recorded(data_dir).items():
        if key in seen or not Path(path).is_dir():
            continue
        mode = autonomous.state(data_dir, path)
        if mode.on:
            rows.append({"key": key, "name": Path(path).name, "path": path, "paths": [path], "mode": mode})
    return sorted(rows, key=lambda r: not r["mode"].on)


def marked(data_dir, rows: list) -> list:
    """The hub's project rows. One of a project in the mode also has "autonomous", its ticked stops, and "waiting",
    how many of its tickets are set aside. The others are unchanged."""
    out = []
    for row in rows:
        path = _folder(row["paths"])
        mode = autonomous.state(data_dir, path) if path else None
        if mode is not None and mode.on:
            row = {**row, "autonomous": list(mode.stops), "waiting": len(aside.listed(data_dir, path))}
        out.append(row)
    return out


def _command(data_dir, path: str, words: str) -> str:
    return f'python3 "{autonomous.COMMAND}" --data "{data_dir}" --project "{path}" autonomous {words}'


def _stopped(data_dir, remote: bool) -> dict:
    now = stop_all.state(data_dir)
    out = {key: now[key] for key in ("stopped", "since", "how", "readable")}
    if now["stopped"] and not remote:  # the phone only looks
        out["resume"] = {"send": f"approve {stop_all.ident(data_dir)}",
                         "command": f'python3 "{autonomous.COMMAND}" --data "{data_dir}" autonomous resume'}
    return out


def _release(data_dir, path: str) -> dict:
    found = release_budget.figures(data_dir, path)
    out = {key: found[key] for key in ("release", "since", "ticked", "limit_usd", "total_usd", "counted_usd",
                                       "at_limit", "problem")}
    return {**out, "not_counted": release_budget.NOT_COUNTED}


def _turn_on(data_dir, path: str, mode, remote: bool) -> dict:
    """The confirmation of turning the mode on, with the stops it would have, and what the user sends for it."""
    had = mode.on or mode.seq >= 0
    target = autonomous.State(on=True, stops=mode.stops if had else autonomous.STOPS, limit_usd=mode.limit_usd)
    try:
        out = {"summary": autonomous.summary(autonomous._saved(data_dir, path), target), "problem": ""}
    except (cfg.SettingsError, OSError) as exc:
        out = {"summary": "", "problem": str(exc)}
    out.update(stops=list(target.stops), limit_usd=target.limit_usd)
    if not remote:
        out.update(send=TURN_ON, command=_command(data_dir, path, "on"))
    return out


def _project(data_dir, row: dict, remote: bool) -> dict:
    mode, path = row["mode"], row["path"]
    out = {"key": row["key"], "name": row["name"], "path": path, "on": mode.on, "trusted": mode.trusted,
           "stops": list(mode.stops), "limit_usd": mode.limit_usd, "release": None, "turn_on": None, "off": None,
           "not_held": False}
    if mode.on:
        out["not_held"] = stop_all.plugin_off(path)
        out["release"] = _release(data_dir, path)
        if not remote:
            out["off"] = {"send": TURN_OFF, "command": _command(data_dir, path, "off")}
    else:
        out["turn_on"] = _turn_on(data_dir, path, mode, remote)
    return out


def _reverse(one: dict) -> list:
    """What the user sends to reverse a choice, one for each other option."""
    return [f"Reverse the choice on ticket {one['ticket']} ({one['chosen']}): use this instead: {other}"
            for other in one["others"]]


def _choices(data_dir, rows: list) -> list:
    """Every recorded choice, the newest first."""
    named = {row["key"]: row for row in rows}
    folders = dict(_recorded(data_dir))
    folders.update({row["key"]: row["path"] for row in rows})
    found, seen = [], set()
    for key, path in folders.items():
        if not Path(path).is_dir():
            continue
        for ident, unread, one in autonomous.tracked_choices(data_dir, path):
            if ident in seen:
                continue
            seen.add(ident)
            name = named[key]["name"] if key in named else Path(path).name
            found.append({**one, "id": ident, "key": key, "name": name, "unread": unread, "reverse": _reverse(one)})
    return sorted(found, key=lambda one: str(one["t"]), reverse=True)


def _waiting(data_dir, rows: list) -> list:
    by_path = {}
    for row in rows:
        for path in [row["path"], *row["paths"]]:
            by_path[str(Path(path).resolve())] = row
    out = []
    for one in aside.waiting(data_dir):
        folder = str(one.get("project") or "")
        row = by_path.get(folder)
        entry = {key: str(one.get(key) or "") for key in
                 ("t", "ticket", "reason", "needs", "branch", "pr", "session", "app_session")}
        entry.update(key=row["key"] if row else "", name=row["name"] if row else Path(folder).name,
                     reason_words=aside.REASONS.get(one.get("reason"), "waits for you"))
        out.append(entry)
    return out


def page(data_dir, remote: bool = False) -> dict:
    """{remote, phone_stop, stopped, waiting, choices, projects}. With `remote` (the phone), nothing to send or run is
    given, and `phone_stop` says whether it has its Stop everything button."""
    rows = projects(data_dir)
    return {"remote": remote, "phone_stop": remote and phone.stop_wanted(data_dir),
            "stopped": _stopped(data_dir, remote), "waiting": _waiting(data_dir, rows),
            "choices": _choices(data_dir, rows), "projects": [_project(data_dir, row, remote) for row in rows]}


def _note(gate: str, stop: str, ticked: bool, saved: str, now: str, lifted: bool) -> str:
    if gate == "question":
        return "Recommended options are taken and listed; the rest still reach you."
    if not stop:
        return "No stop covers it: your setting holds."
    name = autonomous.STOP_NAMES[stop]
    if ticked:
        if saved == "enforce":
            return f"Stop '{name}' is ticked. You saved Block, which is stricter and stays."
        return f"Stop '{name}': asks."
    if lifted:
        return f"Stop '{name}' is not ticked: a merge runs once its checks pass."
    if saved != now:
        return f"Stop '{name}' is not ticked: it runs and is logged."
    return f"Stop '{name}' is not ticked: your setting holds."


def gates(data_dir, path) -> dict:
    """What each gate does now for the project at `path`: {on: false}, or {on, name, stops, gates: [{gate, stop,
    ticked, saved, now, note}]}."""
    if path is None:
        return {"on": False}
    mode = autonomous.state(data_dir, path)
    if not mode.on:
        return {"on": False}
    saved = autonomous._saved(data_dir, path)["values"]
    values = autonomous.overlay(saved, mode)[0]
    covering = {gate: stop for stop, covered in autonomous.STOP_GATES.items() for gate in covered}
    out = []
    for key in saved:
        parts = key.split(".")
        if len(parts) != 3 or parts[0] != "gates" or parts[2] != "mode":
            continue
        gate = parts[1]
        stop = covering.get(gate, "")
        ticked = stop in mode.stops
        lifted = gate == "mr" and bool(values.get(autonomous.MERGE_LIFTED))
        out.append({"gate": gate, "stop": stop, "ticked": ticked, "saved": saved[key], "now": values[key],
                    "note": _note(gate, stop, ticked, saved[key], values[key], lifted)})
    identified = pkey.identify(path)
    return {"on": True, "name": identified.get("name") or Path(path).name, "stops": list(mode.stops), "gates": out}


def folder_of(data_dir, key: str) -> str:
    """The folder of the project with this key, "" when none is known."""
    return next((row["path"] for row in projects(data_dir) if row["key"] == key), "")


def mark_read(data_dir, key: str, choice: str) -> bool:
    """The user has read one choice. False when the project or the choice is not known."""
    path = folder_of(data_dir, key) or _recorded(data_dir).get(key, "")
    if not path or not Path(path).is_dir():
        return False
    if choice not in {ident for ident, _, _ in autonomous.tracked_choices(data_dir, path)}:
        return False
    autonomous.mark_choices_read(data_dir, path, "app", choice)
    return True
