"""The record of the user's yeses: <data>/approvals/log.jsonl, one JSON line per grant, use, withdrawal or gate
setting change, each line holding a hash of the one before. What is open is worked out from the lines; there is no
other copy. When a line does not fit the chain the file is set aside and every open yes lapses, so the gates ask
again. A program with the user's rights could rewrite the whole file; the chain makes a careless or partial change
show."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from pathlib import Path

from . import notices

FOLDER = "approvals"


def folder(data_dir) -> Path:
    return Path(data_dir) / FOLDER


def _hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _read(path: Path) -> tuple[list, bool]:
    """(entries, whether the chain is broken)."""
    try:
        text = path.read_text()
    except FileNotFoundError:
        return [], False
    except (OSError, ValueError):
        return [], True
    entries, prev = [], ""
    for line in text.splitlines():
        try:
            entry = json.loads(line)
            if entry["prev"] != prev or entry["hash"] != _hash(entry):
                return entries, True
        except (ValueError, KeyError, TypeError):
            return entries, True
        prev = entry["hash"]
        entries.append(entry)
    return entries, False


def _write(path: Path, entries: list, entry: dict) -> dict:
    entry = {**entry, "n": len(entries), "prev": entries[-1]["hash"] if entries else "",
             "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    entry["hash"] = _hash(entry)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (json.dumps(entry) + "\n").encode())
    finally:
        os.close(fd)
    entries.append(entry)
    return entry


@contextlib.contextmanager
def locked(data_dir):
    """(entries, add). A broken log is set aside first, and said. In a gate the wait for the lock is limited."""
    from . import timebox  # late: most hooks take no lock

    where = folder(data_dir)
    where.mkdir(parents=True, exist_ok=True)
    path = where / "log.jsonl"
    with open(where / "lock", "w") as lock:
        timebox.lock(lock)
        entries, broken = _read(path)
        if broken:
            aside = where / f"log.broken-{int(time.time() * 1000)}.jsonl"
            path.replace(aside)
            entries = []
            _write(path, entries, {"kind": "break", "file": aside.name})
            notices.add(f"approvals-broken:{aside.name}", "Orchestra: the record of your yeses was changed outside "
                        f"Orchestra, so every open yes has lapsed (the old record is {aside.name}).")
        yield entries, lambda entry: _write(path, entries, entry)


def read(data_dir) -> list:
    with locked(data_dir) as (entries, _):
        return list(entries)


def open_grants(entries: list) -> list:
    """Grants still usable: not withdrawn and, for a single-use yes, not used (nor any other of its group)."""
    gone = {e["grant"] for e in entries if e.get("kind") == "withdraw"}
    spent = {e["group"] for e in entries if e.get("kind") == "use" and e.get("scope") == "once"}
    return [e for e in entries if e.get("kind") == "grant" and e["n"] not in gone
            and not (e.get("scope") == "once" and e.get("group") in spent)]


def clock(entry: dict) -> str:
    """The entry's time of day here, for a one-line notice."""
    try:
        import calendar

        stamp = calendar.timegm(time.strptime(entry["t"], "%Y-%m-%dT%H:%M:%SZ"))
        return time.strftime("%H:%M", time.localtime(stamp))
    except (KeyError, ValueError):
        return "?"


HOW = {"message": "your message", "question": "your answer to a question", "terminal": "your terminal"}


def untold_settings(data_dir) -> list[str]:
    """One line for each gate setting changed through Orchestra that the user has not been told about."""
    where = folder(data_dir)
    if not (where / "log.jsonl").is_file():
        return []
    try:
        seen = int((where / "told").read_text())
    except (OSError, ValueError):
        seen = -1
    fresh = [e for e in read(data_dir) if e.get("kind") == "setting" and e["n"] > seen]
    if fresh:
        (where / "told").write_text(str(fresh[-1]["n"]))
    return [f"Orchestra: {'the' if e['key'].startswith('model ') else 'the gate setting'} {e['key']} was set to {e['value']} ({e['scope']}) at {clock(e)}."
            for e in fresh]


def listing(data_dir, limit: int = 100) -> dict:
    """For the app: each yes with how it arrived and when it was used, the newest first, and the other events."""
    entries = read(data_dir)
    still = {e["n"] for e in open_grants(entries)}
    out, events = {}, []
    for e in entries:
        if e.get("kind") == "grant":
            out[e["n"]] = {"n": e["n"], "call": e["id"], "scope": e["scope"], "session": e.get("asked_in", ""),
                           "how": HOW.get(e.get("how"), str(e.get("how"))), "t": e["t"], "open": e["n"] in still,
                           "used": [], "withdrawn": ""}
        elif e.get("kind") == "use" and e.get("grant") in out:
            out[e["grant"]]["used"].append({"t": e["t"], "session": e.get("session", "")})
        elif e.get("kind") == "withdraw" and e.get("grant") in out:
            out[e["grant"]]["withdrawn"] = e["t"]
        elif e.get("kind") == "setting":
            events.append({"t": e["t"], "text": f"{e['key']} set to {e['value']} ({e['scope']})"})
        elif e.get("kind") == "autonomous":
            said = (f"on, stops: {', '.join(map(str, e.get('stops') or [])) or 'none'}, limit ${e.get('limit')}"
                    if e.get("on") else "off")
            events.append({"t": e["t"], "text": f"Autonomous Mode {said} ({e.get('project')}), by "
                                                f"{HOW.get(e.get('how'), 'a session')}"})
        elif e.get("kind") == "stop":
            what = "Stop everything" if e.get("stopped") else "Resume"
            by = {**HOW, "app": "the app", "phone": "the phone"}.get(e.get("how"), "a session")
            events.append({"t": e["t"], "text": f"{what}, by {by}"})
        elif e.get("kind") == "release":
            events.append({"t": e["t"], "text": f"Release {e.get('name')!r} started ({e.get('project')}), by "
                                                f"{HOW.get(e.get('how'), 'a session')}"})
        elif e.get("kind") == "break":
            events.append({"t": e["t"], "text": "The record was changed outside Orchestra; every open yes lapsed."})
    return {"approvals": list(out.values())[::-1][:limit], "events": events[::-1][:limit]}


def withdraw(data_dir, number: int) -> bool:
    """Take back an open yes. Always safe, so anyone may ask for it."""
    with locked(data_dir) as (entries, add):
        for grant in open_grants(entries):
            if grant["n"] == number:
                group = grant.get("group")
                for other in [g for g in open_grants(entries) if g.get("group") == group]:
                    add({"kind": "withdraw", "grant": other["n"], "id": other["id"]})
                return True
    return False
