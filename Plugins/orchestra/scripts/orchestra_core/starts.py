"""Every attempt to start a session while nesting is on, and what the attempts say: one JSON object per line in
<data>/nest/starts.jsonl. `hook.py post-start` records what it sees of `start_session`, also where nesting is off for
the folder if a jobs file names the session as a Lead or Conductor; a Lead or Conductor records an attempt with
`orchestra.py nest start-result` where the hook sees nothing.

Standard library only, Python 3.9 and later. No model calls, and no command is run.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

FIRST, USER, NOTE, PEER, TASK = ("first turn", "user message", "note from a started session", "message from a session",
                                 "background task")
UNKNOWN = "unknown"
TURNS = (FIRST, USER, NOTE, PEER, TASK, UNKNOWN)
MAX_TEXT = 2000
TAIL = 2 * 1024 * 1024  # how much of a transcript's end is read
SHOWN = 20

_SESSION = re.compile(r"local_[A-Za-z0-9]")


def file(data_dir) -> Path:
    return Path(data_dir) / "nest" / "starts.jsonl"


def app_version(environ=None) -> str:
    environ = os.environ if environ is None else environ
    return environ.get("CLAUDE_CODE_DESKTOP_APP_VERSION") or UNKNOWN


def record(data_dir, session: str, result: str, text: str, source: str, turn: str = UNKNOWN, code: str = UNKNOWN,
           remote_control: str = "not seen", initiation: str = "", title: str = "") -> None:
    """Add one attempt."""
    entry = {"time": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}", "session": session, "app": app_version(),
             "code": code, "turn": turn, "remote_control": remote_control, "initiation": initiation, "title": title,
             "result": result, "text": text.encode("utf-8", "replace").decode("utf-8")[:MAX_TEXT], "source": source}
    path = file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as out:
        out.write(json.dumps(entry) + "\n")


def load(data_dir) -> list:
    """The attempts, oldest first. A line that is not an attempt is passed over."""
    try:
        lines = file(data_dir).read_text(encoding="utf-8", errors="replace").split("\n")
    except FileNotFoundError:
        return []
    found = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and all(isinstance(entry.get(k), str) for k in ("app", "turn", "result")):
            found.append(entry)
    return found


# ------------------------------------------------------------------ the hook

def _answer(response) -> str:
    """A tool's answer as text: a string, a list of text blocks or an object."""
    if isinstance(response, str):
        return response
    if isinstance(response, list):
        return "\n".join(str(b.get("text", "")) for b in response if isinstance(b, dict))
    if isinstance(response, dict):
        for key in ("content", "result", "text"):
            if isinstance(response.get(key), (str, list)):
                return _answer(response[key])
        return json.dumps(response)
    return ""


def _transcript(path) -> tuple:
    """(the records in the transcript's last TAIL bytes, whether its start was left out)."""
    try:
        with open(path, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            cut = size > TAIL
            handle.seek(size - TAIL if cut else 0)
            lines = handle.read().split(b"\n")
    except (OSError, TypeError, ValueError):
        return [], False
    records = []
    for line in lines[1:] if cut else lines:
        try:
            entry = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(entry, dict):
            records.append(entry)
    return records, cut


def _content(entry: dict):
    message = entry.get("message")
    return message.get("content") if isinstance(message, dict) else None


def _begins_a_turn(entry: dict) -> bool:
    if entry.get("type") != "user" or (entry.get("isMeta") and not entry.get("origin")):
        return False
    content = _content(entry)
    return not (isinstance(content, list)
                and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content))


def _turn(records: list, cut: bool) -> str:
    """What began the turn."""
    begun = [entry for entry in records if _begins_a_turn(entry)]
    if not begun:
        return UNKNOWN
    if len(begun) == 1 and not cut:
        return FIRST
    last = begun[-1]
    origin = last.get("origin")
    kinds = (last.get("turnOrigin"), origin.get("kind") if isinstance(origin, dict) else None)
    if kinds[0] == "human":
        return USER
    if "<side-sessions-event" in _answer(_content(last)):
        return NOTE
    if "peer" in kinds:
        return PEER
    if "task_notification" in kinds:
        return TASK
    return UNKNOWN


def from_hook(data_dir, payload: dict) -> str:
    """Record the `start_session` call a PostToolUse or PostToolUseFailure hook was told of; its result."""
    failed = payload.get("hook_event_name") == "PostToolUseFailure"
    text = _answer(payload.get("tool_response"))
    if failed:
        text = _answer(payload.get("error")) or text
    if failed or text.lstrip().startswith(("Not started", "Refused")):
        result = "refused"
    else:
        result = "started" if _SESSION.search(text) else UNKNOWN
    records, cut = _transcript(payload.get("transcript_path"))
    code = next((e["version"] for e in reversed(records) if isinstance(e.get("version"), str)), UNKNOWN)
    given = payload.get("tool_input")
    given = given if isinstance(given, dict) else {}
    record(data_dir, str(payload.get("session_id") or UNKNOWN), result, text, "hook", turn=_turn(records, cut),
           code=code, remote_control="on" if any(e.get("type") == "bridge-session" for e in records) else "not seen",
           initiation=str(given.get("initiation") or ""), title=str(given.get("title") or ""))
    return result


# ------------------------------------------------------------------ what the attempts say

def changed_version(attempts: list, running: str) -> bool:
    """Whether the app's version changed and starting has not yet been seen to work on the new one: a start worked on
    another version, and none has yet on this one."""
    version = running if running != UNKNOWN or not attempts else attempts[-1]["app"]
    if version == UNKNOWN:
        return False
    here = [a for a in attempts if a["app"] == version]
    if any(a["result"] == "started" for a in here):
        return False
    return any(a["result"] == "started" and a["app"] not in (version, UNKNOWN) for a in attempts)


def used_to_work(attempts: list, running: str) -> list:
    """The kinds of turn that have started a session before and whose latest attempt was refused."""
    found = []
    for turn in TURNS[:-1]:
        of = [a for a in attempts if a["turn"] == turn]
        if (of and of[-1]["result"] == "refused" and running in (UNKNOWN, of[-1]["app"])
                and any(a["result"] == "started" for a in of)):
            found.append(turn)
    return found


def report(data_dir) -> list:
    """The lines `nest starts` prints."""
    attempts, running = load(data_dir), app_version()
    if not attempts:
        return ["No start is recorded."]
    lines = []
    for a in attempts[-SHOWN:]:
        said = " ".join(str(a.get("text", "")).split())[:100]
        lines.append(f"{a.get('time', '')}  {a['result']}  {a['turn']}  app {a['app']}  Remote Control "
                     f"{a.get('remote_control', 'not seen')}  by {a.get('session', UNKNOWN)} ({a.get('source', '')})  "
                     f"{a.get('title') or said}")
    if changed_version(attempts, running):
        lines.append("The app's version changed: start few sessions until one has worked.")
    lines += [f"Tell the user: a start that used to work was refused ({turn})" for turn in used_to_work(attempts, running)]
    return lines


def fallback(data_dir) -> str:
    """What to do about the refusals seen on the running app version."""
    running = app_version()
    refused = [a for a in load(data_dir) if a["app"] == running and a["result"] == "refused"]
    first = [a for a in refused if a["turn"] == FIRST]
    if any(a.get("remote_control") == "on" for a in first):
        return ("Fallback: stop and tell the user: a start on a first turn was refused with Remote Control on. The user "
                "decides. Start no plain session in its place.")
    if first:
        return ("Fallback: tell the user; then the Lead proposes each Drafter and the user clicks the card. Start no "
                "plain session in its place.")
    if any(a["turn"] == NOTE for a in refused):
        return ("Fallback: tell the user; then one Lead per job, its Drafter started on the Lead's first turn. Start "
                "no plain session in its place.")
    return "no fallback needed"
