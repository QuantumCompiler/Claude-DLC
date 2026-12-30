"""Stop everything: one stop that holds every project in Autonomous Mode, and Resume.

While it is on, no agent of such a project takes a new step: its tool calls are refused (all but telling the user and
ending the turn), the engine waits before its next stage, and no job is taken. A command already running finishes.
Nothing is deleted or undone. Projects that are not in the mode are unaffected.

Anyone may stop. Only the user resumes: from their own terminal, or by the yes the mode already uses.

A run of Orchestra's own that has no project (a job pack) is held too. A project whose Claude settings switch the
plugin off cannot be held, and is named as not held.

The sessions that were held, or ended their turn, while it was on are kept in <data>/gates/held.jsonl, and the next
stop keeps that list beside its own, so that they can be told to go on after Resume.

The stop is an entry of the record of yeses (approvals.py), and while it is on there is a marker file beside that
record and one in <data>/gates/, so the usual check is a look for two files. It is on when a marker is there or the
record says so, and a record that cannot be read counts as stopped.

For the app: `state(data_dir)` reads it and `stop(data_dir, how="app")` stops. Resume is the user's, so the app has no
writer for it.

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import os
import shlex
import time
from pathlib import Path
from types import SimpleNamespace

from . import approvals, autonomous, notices

MARKS = (("approvals", "stopped"), ("gates", "stopped"))  # drafter_gate.py looks for the same two
POLL_S = 2.0
# What an agent may still call: enough to tell the user, take their answer and end its turn.
ALLOWED = frozenset({"AskUserQuestion", "ToolSearch", "SubagentHandback",
                     "mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up"})
_SHELL = ";&|<>$`\n\r\\(){}"
_IN_RECORD = '"kind": "stop"'


def marked(data_dir) -> bool:
    return any(os.path.lexists(os.path.join(str(data_dir), *mark)) for mark in MARKS)


def _record(data_dir) -> tuple:
    """(the record's entries, the text of every record file, whether the current one is broken)."""
    folder = approvals.folder(data_dir)
    log = folder / "log.jsonl"
    texts = []
    for path in [*sorted(folder.glob("log.broken-*.jsonl")), log]:
        try:
            texts.append(path.read_text())
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            texts.append(_IN_RECORD)  # what cannot be read counts as stopped
    entries, broken = approvals._read(log)
    return entries, texts, broken


def state(data_dir) -> dict:
    """{stopped, since, how, readable, entry}: the stop as it is now. Reads only; never raises. `entry` is the number
    of the record's line that began this stop, -1 when none is known."""
    out = {"stopped": False, "since": "", "how": "", "readable": True, "entry": -1}
    try:
        entries, texts, broken = _record(data_dir)
        stops = [e for e in entries if e.get("kind") == "stop"]
        if stops and not broken:
            out["stopped"] = stops[-1].get("stopped") is not False
        elif any(_IN_RECORD in text for text in texts):
            out.update(stopped=True, readable=False)
        if out["stopped"]:
            for entry in reversed(stops):
                if entry.get("stopped") is False:
                    break
                out.update(since=entry.get("t", ""), how=entry.get("how", ""), entry=entry.get("n", -1))
        if marked(data_dir):
            out["stopped"] = True
    except Exception:
        out.update(stopped=True, readable=False)
    return out


def _marked_projects(data_dir):
    """The repositories in the mode when the stop was made; None when no marker can be read."""
    for mark in MARKS:
        try:
            return list(json.loads(Path(data_dir, *mark).read_text())["projects"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def _in_mode(entries: list) -> list:
    latest = {e.get("common"): e.get("on") for e in entries if e.get("kind") == "autonomous"}
    return sorted(common for common, on in latest.items() if common and on is True)


def holds(data_dir, *projects) -> bool:
    """Whether the stop holds a session working in any of these folders."""
    if not state(data_dir)["stopped"]:
        return False
    for project in dict.fromkeys(str(p) for p in projects if p):
        try:
            if autonomous.state(data_dir, project).on:
                return True
            # a record that no longer says anything about a project that was in the mode: still held
            key, common = autonomous._who(project)
            entries = approvals._read(approvals.folder(data_dir) / "log.jsonl")[0]
            if any(e.get("kind") == "autonomous" and (e.get("common") == common or e.get("key") == key)
                   for e in entries):
                continue
            listed = _marked_projects(data_dir)
            if common in (listed or []) or (listed is None and not entries and marked(data_dir)):
                return True
        except Exception:
            return True
    return False


def _command(data_dir) -> str:
    return f'python3 "{autonomous.COMMAND}" --data "{data_dir}" autonomous'


def ident(data_dir) -> str:
    """The gate call id a yes to resuming this stop is recorded against."""
    from . import gates

    now = state(data_dir)
    return gates._ident("autonomous", json.dumps(["resume", now["since"], now["entry"]]))


def words(data_dir) -> str:
    """What a session is told while the stop holds it."""
    since = state(data_dir)["since"]
    return (f"Orchestra: Stop everything is on{f' since {since}' if since else ''}. No agent in a project in "
            "Autonomous Mode takes a new step. Nothing was deleted or undone, and work stays in its branches. Only the "
            f"user resumes it: in their own terminal, `{_command(data_dir)} resume`, or by sending `approve "
            f"{ident(data_dir)}`.")


def _shows_state(command, data_dir) -> bool:
    """Whether a Bash command is exactly the one that shows the stop's state."""
    if not isinstance(command, str) or any(c in command for c in _SHELL):
        return False
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if len(argv) < 6 or argv[0] != "python3" or os.path.realpath(argv[1]) != os.path.realpath(autonomous.COMMAND):
        return False
    rest = argv[2:]
    if rest[0] != "--data" or os.path.realpath(rest[1]) != os.path.realpath(str(data_dir)):
        return False
    rest = rest[2:]
    if rest[:1] == ["--project"]:
        rest = rest[2:]
    return rest == ["autonomous", "stopped"]


def refusal(tool: str, tool_input, data_dir, projects: list, session: str = "") -> str | None:
    """Why the stop refuses this call, or None. A refused `session` is kept as held."""
    if not holds(data_dir, *projects):
        return None
    if tool in ALLOWED or (tool == "Bash" and isinstance(tool_input, dict)
                           and _shows_state(tool_input.get("command"), data_dir)):
        return None
    note_held(data_dir, session, next((str(p) for p in projects if p), ""), "held")
    return (f"{words(data_dir)} Take no other step: tell the user this in a line or two and end your turn "
            f"(`{_command(data_dir)} stopped` shows the stop)")


# ------------------------------------------------------------------ who was held

HELD = ("gates", "held.jsonl")
HELD_BEFORE = ("gates", "held-before.jsonl")  # the list of the stop before


def note_held(data_dir, session: str, project: str, how: str) -> None:
    """Keep that `session` was held ("held") or ended its turn ("ended") while stopped. A stage the engine runs itself
    is not kept: nobody wakes it. Never raises."""
    if not session or session == "unknown" or os.environ.get("ORCHESTRA_HEADLESS_STAGE") == "1":
        return
    try:
        if any(one["session"] == session and how in one["how"] for one in held_sessions(data_dir, (HELD,))):
            return
        path = Path(data_dir, *HELD)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"session": session, "app_session": os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", ""),
                           "project": project, "how": how}) + "\n"
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, line.encode())
        finally:
            os.close(fd)
    except Exception:  # keeping the list never changes what is held
        return


def held_sessions(data_dir, files=(HELD_BEFORE, HELD)) -> list:
    """[{session, app_session, project, how: ["held", "ended"]}] of the latest stop and the one before it, in the
    order first seen."""
    found: dict = {}
    lines = []
    for parts in files:
        try:
            lines += Path(data_dir, *parts).read_text().splitlines()
        except (OSError, ValueError):
            continue
    for line in lines:
        try:
            one = json.loads(line)
            kept = found.setdefault(one["session"], {"session": one["session"], "app_session": "", "project": "",
                                                     "how": []})
            kept["app_session"] = one.get("app_session") or kept["app_session"]
            kept["project"] = one.get("project") or kept["project"]
            if one["how"] not in kept["how"]:
                kept["how"].append(one["how"])
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return list(found.values())


def held_listing(data_dir) -> str:
    """The sessions to wake, "" when none is kept."""
    lines = []
    for one in held_sessions(data_dir):
        app = f" (app session {one['app_session']})" if one["app_session"] else ""
        what = " and ".join({"held": "was held", "ended": "ended its turn"}.get(how, how) for how in one["how"])
        lines.append(f"- {one['session']}{app}: {what}, in {one['project'] or 'an unknown folder'}")
    if not lines:
        return ""
    return "\n".join(["Held, or ended their turn, during the last two stops (after Resume, tell each one to go on):",
                      *lines])


# ------------------------------------------------------------------ what the stop cannot hold

def plugin_off(project) -> bool:
    """Whether this folder's Claude settings switch the Orchestra plugin off, or switch hooks off. Reads settings
    only; a file that cannot be read says nothing."""
    from . import ledger

    found, hooks_off = {}, None
    for path in (ledger.config_dir() / "settings.json", Path(project) / ".claude" / "settings.json",
                 Path(project) / ".claude" / "settings.local.json"):  # the later file wins
        try:
            settings = json.loads(path.read_text())
            enabled = settings.get("enabledPlugins") or {}
            found.update({name: value for name, value in enabled.items() if name.split("@")[0] == "orchestra"})
            hooks_off = settings.get("disableAllHooks", hooks_off)
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return hooks_off is True or bool(found) and not any(value is not False for value in found.values())


def not_held(data_dir) -> list:
    """[(name, folder)] of the projects in the mode that the stop cannot hold."""
    from . import autonomous_page  # it imports this module

    try:
        return [(row["name"], row["path"]) for row in autonomous_page.projects(data_dir)
                if row["mode"].on and plugin_off(row["path"])]
    except Exception:
        return []


def not_held_listing(data_dir) -> str:
    return "\n".join(f"Not held: {name} ({path}). Its Claude settings switch the Orchestra plugin or its hooks off."
                     for name, path in not_held(data_dir))


def _write_marks(data_dir, content: str) -> None:
    for mark in MARKS:
        path = Path(data_dir, *mark)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def stop(data_dir, how: str = "app", session: str = "") -> dict:
    """Stop everything; anyone may. Needs no session. Returns `state`. `how`: "app", "phone", "terminal", "session"."""
    data_dir = Path(data_dir)
    entries = approvals._read(approvals.folder(data_dir) / "log.jsonl")[0]
    content = json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "projects": _in_mode(entries)})
    if not state(data_dir)["stopped"]:  # a new stop starts a new list of who was held and keeps the last one
        try:
            os.replace(Path(data_dir, *HELD), Path(data_dir, *HELD_BEFORE))
        except OSError:  # no list to keep
            pass
    _write_marks(data_dir, content)  # first: it holds even if the record cannot be written
    with approvals.locked(data_dir) as (entries, add):
        _write_marks(data_dir, content)
        stops = [e for e in entries if e.get("kind") == "stop"]
        if not (stops and stops[-1].get("stopped") is True):
            add({"kind": "stop", "stopped": True, "how": how, "session": session})
    notices.add(f"stop:{content}", "Orchestra: Stop everything is on. Nothing was deleted or undone.")
    return state(data_dir)


def _resume(data_dir, how: str, session: str) -> None:
    """Only after the user's own yes, or from their terminal."""
    with approvals.locked(data_dir) as (_, add):
        entry = add({"kind": "stop", "stopped": False, "how": how, "session": session})
        for mark in MARKS:
            Path(data_dir, *mark).unlink(missing_ok=True)
    notices.add(f"resume:{entry['n']}", "Orchestra: resumed. Tell a waiting session to go on.")


def resume_by_yes(data_dir, given: str, project, session: str) -> bool:
    """Resume when `given` is the id of the yes just recorded for the stop in force."""
    if not state(data_dir)["stopped"] or given != ident(data_dir):
        return False
    how = autonomous._take_yes(SimpleNamespace(settings={}, data_dir=Path(data_dir), project=Path(project),
                                               session=session, nested=False), given)
    if how is None:
        return False
    _resume(data_dir, how, session)
    return True


def request_resume(data_dir, project, environ) -> tuple[int, str]:
    """`autonomous resume`: from the user's terminal it resumes; from a session it needs their recorded yes."""
    from . import gates

    if not state(data_dir)["stopped"]:
        return 0, "Nothing is stopped."
    session = environ.get("CLAUDE_CODE_SESSION_ID", "")
    if autonomous._from_users_terminal(environ):
        _resume(data_dir, "terminal", session)
    elif not resume_by_yes(data_dir, ident(data_dir), project, session):
        given = ident(data_dir)
        gates.record(gates.Decision("ask", "it resumes all autonomous work", "conductor",
                                    ["Approve once", "Leave it stopped"], "autonomous", given),
                     {"tool": "Bash", "input": {"command": "autonomous resume"}},
                     SimpleNamespace(data_dir=Path(data_dir), project=Path(project), session=session, nested=False))
        return 1, (f"Nothing was changed: only the user resumes. Ask them with 'gate call {given}' in the question "
                   f"(options: Approve once, Leave it stopped), or they send: approve {given}")
    said = "Resumed. Work that was waiting goes on; tell a session that ended its turn to go on."
    return 0, "\n".join(filter(None, [said, held_listing(data_dir)]))


def count(data_dir) -> int:
    """How many times the stop has been made, to tell whether one came while something ran."""
    try:
        return sum(text.count(_IN_RECORD + ', "stopped": true') for text in _record(data_dir)[1])
    except Exception:
        return -1


def holds_run(data_dir, project) -> bool:
    """Whether the stop holds a run of Orchestra's own. One with no project is held by any stop."""
    return holds(data_dir, project) if project else state(data_dir)["stopped"]


def cut_short(data_dir, project, before: int) -> bool:
    """Whether a stop held `project`'s work since `count` returned `before`: what an agent gave back then is not a
    result."""
    if holds_run(data_dir, project):
        return True
    return count(data_dir) != before and (not project or autonomous.state(data_dir, project).on)


def wait(data_dir, project, check=None, poll: float = POLL_S) -> float:
    """For the engine: return when the stop no longer holds `project`; the seconds waited. `check` is called while
    waiting, so a run can still be ended."""
    if not holds_run(data_dir, project):
        return 0.0
    began = time.monotonic()
    while holds_run(data_dir, project):
        if check:
            check()
        time.sleep(poll)
    return max(time.monotonic() - began, 0.001)
