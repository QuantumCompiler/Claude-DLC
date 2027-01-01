"""Autonomous Mode: one project's four stops and its release limit, laid over that project's gates.

A stop is one of STOPS. A ticked stop holds its gate at Ask at least (a gate at Block stays Block); an unticked stop
lowers Ask to Warn (Off and Block stay as saved). The saved gate settings are never written: `overlay` changes only the
values a caller has just loaded, and settings.load applies it for every caller that decides something.

The mode is kept in the record of yeses (approvals.py), in the user's data folder: each change is one entry holding the
whole resulting state, and the state in force is the latest one for the project. Where the record cannot be read or
trusted for a project that the mode was used on, every stop is held and none is lowered.

Turning the mode on, unticking a stop, raising the limit and turning it off where that lets more through need the
user's yes: from their own terminal, or recorded from their message or answer like any gate's yes, once. Turning it on,
unticking a stop and raising the limit then also ask for Touch ID or the Mac password (confirm.py).

While the mode is on, an agent decides a clear choice itself and records it (`choice_rule` says which). The choices are
entries of the same record, added to and never changed; `choices` reads them.

The limit is for one release's cost over all of its sessions (release_budget.py); starting a new release starts the
count again, so it takes the user's yes too.

`orchestra.py autonomous status | plan | on | off | tick <stop> | untick <stop> | limit <dollars>`,
`orchestra.py autonomous choice add --file <json> | choice list`,
`orchestra.py autonomous release [show] | release start --name <name>`,
`orchestra.py autonomous stop | resume | stopped` (Stop everything, every project at once: stop_all.py),
`orchestra.py autonomous aside add --file <json> | aside list | aside clear --name <ticket>`, `waiting`, `report`
(aside.py), and `choice read`.

Standard library only. No model calls.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

from . import approvals, notices, project_key, provenance
from . import stops as recognise

STOPS = ("spending", "irreversible", "outward", "merging")
STOP_NAMES = {"spending": "spending over a limit", "irreversible": "can't be undone",
              "outward": "leaves your control", "merging": "merging and releasing"}
STOP_GATES = {"spending": ("budget",), "irreversible": ("destructive",), "outward": ("outward",), "merging": ("mr",)}
_GATE_NAMES = {"budget": "Budget", "destructive": "Destructive", "outward": "Outward", "mr": "Merging"}
DEFAULT_LIMIT = 50  # whole dollars a release
SOURCE = "autonomous mode"
ACTIONS = ("status", "plan", "on", "off", "tick", "untick", "limit", "choice", "release", "stop", "resume", "stopped",
           "aside", "waiting", "report")
COMMAND = Path(__file__).resolve().parents[1] / "orchestra.py"
CHOICE_KEYS = ("t", "project", "ticket", "chosen", "others", "why", "session", "app_session")
NOT_CONFIRMED = ("not confirmed on this Mac (turning it on, unticking a stop and raising the limit ask for Touch ID "
                 "or your Mac password)")

# Keys `overlay` adds to the values in effect, for what a gate's mode alone cannot say. They are not settings.
MERGE_LIFTED = "autonomous.merge_lifted"  # merging unticked: who may merge is not asked; the merge checks still are
MERGE_WAITS = "autonomous.merge_waits"  # merging ticked: a session does not merge by itself
OUTWARD_LOWERED = "autonomous.outward_lowered"  # outward lowered to Warn: a `deny` category still blocks

_CATEGORIES = tuple(f"gates.outward.{name}" for name in ("publish", "post", "message", "other_repos"))
_PATTERNS = ("gates.destructive.patterns", "gates.destructive.script_patterns")


class Refused(Exception):
    """A change that is not made; the message says why."""


@dataclass(frozen=True)
class State:
    on: bool = False
    stops: tuple = ()  # the ticked ones, in the order of STOPS
    limit_usd: int = DEFAULT_LIMIT
    lower: bool = True  # whether unticked stops lower their gates
    trusted: bool = True
    seq: int = -1  # the number of the record's entry this comes from


_HELD = State(on=True, stops=STOPS, lower=False, trusted=False)


def _who(project) -> tuple[str, str]:
    """(project key, the repository's git folder). Worktrees of one repository share both."""
    info = project_key.identify(str(project))
    return info["key"], os.path.realpath(info.get("common_dir") or info.get("path") or str(project))


def _text(path: Path) -> str:
    try:
        return path.read_text()
    except FileNotFoundError:
        return ""


def _mentions(texts: list, key: str, common: str) -> bool:
    names = (json.dumps(key), json.dumps(common))
    return any('"autonomous"' in line and any(name in line for name in names)
               for text in texts for line in text.splitlines())


def _of(entry: dict) -> State:
    """The state an entry holds, or the held state when the entry is not as Orchestra writes it."""
    on, stops, limit = entry.get("on"), entry.get("stops"), entry.get("limit")
    if not (isinstance(on, bool) and isinstance(stops, list) and all(s in STOPS for s in stops)
            and type(limit) is int and limit >= 1 and type(entry.get("n")) is int):
        return _HELD
    return State(on=on, stops=tuple(s for s in STOPS if s in stops), limit_usd=limit, seq=entry["n"])


def state(data_dir, project) -> State:
    """The mode in force for the project holding `project`. Reads only; never raises."""
    try:
        folder = approvals.folder(data_dir)
        log = folder / "log.jsonl"
        asides = sorted(folder.glob("log.broken-*.jsonl"))
        if not asides and not log.exists():
            return State()
        texts = [_text(log), *[_text(path) for path in asides]]
        if not any('"autonomous"' in text for text in texts):
            return State()
        key, common = _who(project)
        entries, broken = approvals._read(log)
        if not broken:
            mine = [e for e in entries if e.get("kind") == "autonomous"
                    and (e.get("common") == common or e.get("key") == key)]
            here = [e for e in mine if e.get("common") == common]
            if here:
                return _of(here[-1])
            if mine:  # the same project key in another repository folder: stops are held, none is lowered
                return replace(_of(mine[-1]), lower=False)
        return _HELD if _mentions(texts, key, common) else State()
    except Exception:  # what cannot be read never lets more through
        return _HELD


def overlay(values: dict, mode: State) -> tuple[dict, list]:
    """(the settings values in effect under `mode`, the settings that differ). `values` is not changed."""
    if not mode.on:
        return values, []
    from . import settings as cfg  # late: settings reads this module

    out, changed = dict(values), []

    def put(key, value):
        if out.get(key) != value:
            out[key] = value
            changed.append(key)

    def hold(gate):
        key = f"gates.{gate}.mode"
        if cfg.MODES.index(out[key]) < cfg.MODES.index("ask"):
            put(key, "ask")

    def lower(gate):
        key = f"gates.{gate}.mode"
        if mode.lower and out[key] == "ask":
            put(key, "warn")
            return True
        return False

    ticked = set(mode.stops)
    for stop in ("spending", "irreversible"):
        for gate in STOP_GATES[stop]:
            hold(gate) if stop in ticked else lower(gate)
    if "irreversible" in ticked:
        put("gates.destructive.allow_in_worktree", False)
        defaults = cfg.load_defaults()
        for key in _PATTERNS:
            put(key, [*out[key], *[p for p in defaults[key] if p not in out[key]]])
    if "outward" in ticked:
        hold("outward")
        for key in _CATEGORIES:
            if out[key] == "allow":
                put(key, "ask")
    elif lower("outward"):
        out[OUTWARD_LOWERED] = True
    if "merging" in ticked:
        hold("mr")
        out[MERGE_WAITS] = True
    elif mode.lower and out["gates.mr.mode"] == "ask":
        out[MERGE_LIFTED] = True
    # what each gate needs to tell the stops apart (stops.py); not settings, so not listed as changed
    out[recognise.STOPS_KEY] = list(mode.stops)
    out[recognise.LOWER_KEY] = mode.lower
    out[recognise.OUTWARD_SAVED] = values["gates.outward.mode"]
    out[recognise.PUBLISH_SAVED] = values["gates.outward.publish"]
    return out, changed


def apply(data_dir, project, values: dict) -> tuple[dict, list]:
    """`overlay` with the mode in force for `project`."""
    return overlay(values, state(data_dir, project))


def _saved(data_dir, project) -> dict:
    from . import settings as cfg

    return cfg.load(Path(data_dir), Path(project), overlaid=False)


def _says(values: dict, gate: str) -> str:
    return {"off": "runs, not logged (Off)", "warn": "runs and is logged", "ask": "asks",
            "enforce": "is blocked (Block)"}[values[f"gates.{gate}.mode"]]


def summary(loaded: dict, mode: State) -> str:
    """In plain words: what runs without asking and what still asks under `mode`, over the saved settings."""
    from . import mr

    if not mode.on:
        return "Autonomous Mode is off: your saved gates decide."
    values = overlay(loaded["values"], mode)[0]
    ticked = [STOP_NAMES[s] for s in mode.stops]
    lines = [f"Autonomous Mode on. Stops ticked: {', '.join(ticked) or 'none'}.",
             f"Release limit ${mode.limit_usd}{' (the suggested amount)' if mode.limit_usd == DEFAULT_LIMIT else ''}, "
             "over all of a release's sessions: at the limit, or when the cost cannot be read, "
             + ("no new session, stage or ticket starts until you say; work already running finishes."
                if "spending" in mode.stops else "it is logged and work goes on (spending is unticked).")]
    if not ticked:
        lines.append("No stop is ticked: spending, actions that can't be undone, things that leave your control, "
                     "and merging and releasing are no longer stops. Only a gate you set to Block, a `deny` choice "
                     "and the merge checks still hold them.")
    runs, asks = [], []
    for stop in STOPS:
        for gate in STOP_GATES[stop]:
            what = f"{STOP_NAMES[stop]} ({_GATE_NAMES[gate]} gate): "
            if gate == "mr" and values.get(MERGE_LIFTED):
                runs.append(what + "a merge runs, and is logged, once its checks pass")
                runs.append(what + "a tag or a release runs and is logged")
                asks.append(what + "a merge whose checks are not met, or that needs a check only you can do")
                continue
            effective = values[f"gates.{gate}.mode"]
            said = what + _says(values, gate)
            if gate == "mr" and effective == "ask" and stop not in mode.stops and \
                    mr.effective_who(values, loaded["sources"]) == mr.SESSION:
                said = what + "follows the Merging gate's own rules"
            (runs if effective in ("off", "warn") else asks).append(said)
        if stop == "outward":
            held = [key.rsplit(".", 1)[1] for key in _CATEGORIES if values[key] == "deny"]
            if held:
                asks.append(f"{STOP_NAMES[stop]}: {', '.join(held)} stay blocked (your `deny`)")
    lines += ["Runs without asking:"] + [f"  - {line}" for line in runs or ["nothing in the four stops"]]
    lines += ["Still asks, or is blocked:"] + [f"  - {line}" for line in asks or ["nothing in the four stops"]]
    lines.append("Each gate recognises particular actions only. Gates no stop covers decide as saved. Orchestra's "
                 "protection of its own files and your record of yeses stay.")
    return "\n".join(lines)


def _stops(text: str) -> tuple:
    named = [] if text.strip().lower() == "none" else [w.strip() for w in text.split(",") if w.strip()]
    unknown = [w for w in named if w not in STOPS]
    if unknown:
        raise Refused(f"{', '.join(unknown)} is not a stop: {', '.join(STOPS)}, or none")
    return tuple(s for s in STOPS if s in named)


def _limit(text) -> int:
    raw = str(text or "").strip().lstrip("$")
    if not raw.isdigit() or int(raw) < 1:
        raise Refused(f"the limit is a whole number of dollars, 1 or more, not {text!r}")
    return int(raw)


def _target(action: str, current: State, value, stops, limit) -> State:
    """The state the command asks for."""
    if action in ("plan", "on"):
        had = current.on or current.seq >= 0  # the choice made before, else all four stops
        chosen = _stops(stops) if stops is not None else (current.stops if had else STOPS)
        return State(on=True, stops=chosen, limit_usd=_limit(limit) if limit is not None else current.limit_usd)
    if action == "off":
        return State(on=False, stops=current.stops, limit_usd=current.limit_usd)
    if not current.on:
        raise Refused("Autonomous Mode is off for this project: turn it on first")
    if action == "limit":
        return State(on=True, stops=current.stops, limit_usd=_limit(value))
    if value not in STOPS:
        raise Refused(f"name a stop: {', '.join(STOPS)}")
    ticked = set(current.stops) | {value} if action == "tick" else set(current.stops) - {value}
    return State(on=True, stops=tuple(s for s in STOPS if s in ticked), limit_usd=current.limit_usd)


def _needs_yes(current: State, target: State) -> bool:
    if not target.on:
        return current.on  # turning it off always takes the user's yes
    return (not current.on or not current.trusted  # a lost record says nothing about the choices made before
            or not current.lower  # recording it for this folder is what lets unticked stops lower their gates
            or bool(set(current.stops) - set(target.stops)) or target.limit_usd > current.limit_usd)


def _needs_confirm(action: str, current: State, target: State, values: dict) -> bool:
    """Whether the change also takes Touch ID or the Mac password, whoever asks for it: turning the mode on,
    unticking a stop, raising the limit, and recording anything that then lowers a gate."""
    if not target.on:
        return False
    if not current.on or (action == "on" and not current.trusted):
        return True
    if set(current.stops) - set(target.stops) or target.limit_usd > current.limit_usd:
        return True
    return not current.lower and any(values[f"gates.{gate}.mode"] == "ask"
                                     for stop in STOPS if stop not in target.stops for gate in STOP_GATES[stop])


def _confirm_message(project, current: State, target: State) -> str:
    from . import confirm  # late: it reads settings, which reads this module

    anew = not (current.on and current.trusted and current.lower)
    unticked = [STOP_NAMES[s] for s in STOPS if s not in target.stops and (anew or s in current.stops)]
    limit = f"${target.limit_usd}"
    if current.on and current.limit_usd != target.limit_usd:
        limit = f"${current.limit_usd} becomes {limit}"
    head = "loosen Autonomous Mode:" if current.on and current.trusted else "turn on Autonomous Mode:"
    # the change covers the repository and its worktrees, so it is named, by its main checkout's folder
    repository = Path(_who(project)[1])
    if repository.name == ".git":
        repository = repository.parent
    return confirm.message_for([("repository", confirm.name_words(repository)),
                                ("stops unticked", ", ".join(unticked) or "none"),
                                ("release limit", limit)], head)


def _change_ident(project, loaded: dict, current: State, target: State) -> str:
    """The gate call id a yes to this exact change is recorded against."""
    from . import gates

    key, common = _who(project)
    effective = overlay(loaded["values"], target)[0]
    subject = [key, common, current.seq, target.on, list(target.stops), target.limit_usd,
               [effective[f"gates.{g}.mode"] for gates_of in STOP_GATES.values() for g in gates_of]]
    return gates._ident("autonomous", json.dumps(subject))


def off_ident(data_dir, project) -> str:
    """The id of turning the mode off for this project, as it stands now."""
    current = state(data_dir, project)
    return _change_ident(project, _saved(data_dir, project), current, _target("off", current, None, None, None))


def _has_tty() -> bool:
    """Whether the command has a terminal to type in: its input and output are both a tty."""
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, OSError, ValueError):
        return False


def _from_users_terminal(environ) -> bool:
    """The user's terminal: no session variables, not run from inside a Claude session, and a tty to type in."""
    return not (environ.get("CLAUDECODE") or environ.get("CLAUDE_CODE_SESSION_ID")) \
        and provenance.refusal("terminal") is None and _has_tty()


def _yes_given(ctx, ident: str) -> str | None:
    """How the user said yes to this exact change, the yes left in place; None without one."""
    from . import gates

    grant = gates.find_approval(ctx, ident)
    return grant.get("how") if grant else None


def _take_yes(ctx, ident: str) -> str | None:
    """How the user said yes to this exact change, using the yes up; None without one."""
    from . import gates

    how = _yes_given(ctx, ident)
    if how is None or not gates.take_approval(ctx, ident):
        return None
    with approvals.locked(ctx.data_dir) as (entries, add):  # one use: a wider yes is not kept
        for grant in approvals.open_grants(entries):
            if grant.get("id") == ident:
                add({"kind": "withdraw", "grant": grant["n"], "id": ident})
    return how


def _words(mode: State) -> str:
    if not mode.on:
        return "off"
    return f"on, stops: {', '.join(STOP_NAMES[s] for s in mode.stops) or 'none'}, limit ${mode.limit_usd} a release"


@contextlib.contextmanager
def _mac_yes(data_dir, project, current: State, target: State):
    from . import confirm  # late: it reads settings, which reads this module

    try:
        with confirm.confirmed(data_dir, _confirm_message(project, current, target), NOT_CONFIRMED):
            yield
    except confirm.Refused as exc:
        raise Refused(str(exc).rstrip(".")) from None


def _write(data_dir, project, target: State, how: str, session: str) -> None:
    key, common = _who(project)
    with approvals.locked(data_dir) as (_, add):
        entry = add({"kind": "autonomous", "key": key, "common": common, "project": str(Path(project).resolve()),
                     "on": target.on, "stops": list(target.stops), "limit": target.limit_usd, "how": how,
                     "session": session})
    notices.add(f"autonomous:{entry['n']}", f"Orchestra: Autonomous Mode is now {_words(target)}.")


def _on_for(data_dir, project) -> bool:
    mode = state(data_dir, project)
    return mode.on and mode.trusted


def choice_rule(data_dir, project) -> str:
    """What a Lead, a Conductor and a conducted session are told about choices while the mode is on; "" otherwise."""
    if not _on_for(data_dir, project):
        return ""
    command = f'python3 "{COMMAND}" --data "{data_dir}" --project "{project}" autonomous'
    return "\n".join([
        "Autonomous Mode is on for this project. Choices:",
        "- Decide one yourself only where you would have marked one option recommended and the others have no lasting "
        "cost: take that option, carry on and record it. This replaces asking about that choice.",
        "- A choice with no clear best answer, or one that changes people's saved data, goes to the user, the way your "
        "other questions do.",
        "- A gate that stops a call still asks. A choice is never a yes to a gate, and recording one records no yes.",
        f"- Record: `{command} choice add --file <a JSON file in your scratch folder>`, holding "
        '{"chosen": "...", "others": ["..."], "why": "...", "ticket": "<ticket or job id>"}. List: '
        f"`{command} choice list`.",
        "- The user reverses a choice by sending you the words. That is new work (a new pull request if the first was "
        "merged), not an undo.",
        f"- This holds only while `{command} status` says the mode is on.",
        "",
        "To avoid needless stops:",
        "- Run a push, a pull request, a merge, a branch delete and a worktree removal each as a call of its own, with "
        "literal full paths and names.",
        "- Fetch before deleting a merged branch. In your scratch folder, write new files rather than overwrite.",
        "",
        _run_rules(data_dir, project),
    ])


def _run_rules(data_dir, project) -> str:
    from . import aside  # late: it reads this module

    return aside.rules(data_dir, project)


def _text_of(given: dict, key: str) -> str:
    value = given.get(key)
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not value.strip():
        raise Refused(f"a choice needs {key!r}, as text")
    return value.strip()


def add_choice(data_dir, project, given: dict, environ) -> dict:
    """Add one choice to the record. Only while the mode is on; it is never a yes to anything."""
    if not _on_for(data_dir, project):
        raise Refused("Autonomous Mode is not on for this project, so no choice is decided for the user: ask them")
    if not isinstance(given, dict):
        raise Refused("a choice is a JSON object with chosen, others, why and ticket")
    others = given.get("others")
    if not (isinstance(others, list) and others and all(isinstance(o, str) and o.strip() for o in others)):
        raise Refused("a choice needs 'others', the other options, as a list of text")
    chosen, why, ticket = (_text_of(given, key) for key in ("chosen", "why", "ticket"))
    key, common = _who(project)
    with approvals.locked(data_dir) as (_, add):
        return add({"kind": "choice", "key": key, "common": common, "project": str(Path(project).resolve()),
                    "ticket": ticket, "chosen": chosen, "others": [o.strip() for o in others], "why": why,
                    "session": environ.get("CLAUDE_CODE_SESSION_ID", ""),
                    "app_session": environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")})


def choices(data_dir, project=None) -> list[dict]:
    """The recorded choices, oldest first, of one project or of all (`project` None), each a plain dict with the keys of
    CHOICE_KEYS. Reads only, the records set aside included; a line that is not as Orchestra wrote it is left out."""
    folder = approvals.folder(data_dir)
    key, common = _who(project) if project is not None else (None, None)
    found, seen = [], set()
    for path in [*sorted(folder.glob("log.broken-*.jsonl")), folder / "log.jsonl"]:
        try:
            lines = _text(path).splitlines()
        except (OSError, ValueError):
            continue
        for line in lines:
            try:
                entry = json.loads(line)
                if entry.get("kind") != "choice" or entry["hash"] != approvals._hash(entry) or entry["hash"] in seen:
                    continue
                if project is not None and entry.get("common") != common and entry.get("key") != key:
                    continue
                one = {name: entry[name] for name in CHOICE_KEYS}
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            seen.add(entry["hash"])
            found.append(one)
    return found


def tracked_choices(data_dir, project) -> list[tuple]:
    """[(id, unread, choice)] of the project's choices, oldest first."""
    from . import release_budget  # its reader takes every record file, in order

    key, common = _who(project)
    found: dict = {}
    for entry in release_budget._entries(data_dir, key, common):
        if entry.get("kind") == "choices-read":
            for one in found.values():
                one[0] = False
        elif entry.get("kind") == "choice-read" and entry.get("choice") in found:
            found[entry["choice"]][0] = False
        elif entry.get("kind") == "choice" and all(name in entry for name in CHOICE_KEYS):
            found[entry["hash"]] = [True, {name: entry[name] for name in CHOICE_KEYS}]
    return [(ident, unread, one) for ident, (unread, one) in found.items()]


def unread_choices(data_dir, project) -> list[dict]:
    """The project's choices the user has not marked read, oldest first."""
    return [one for _, unread, one in tracked_choices(data_dir, project) if unread]


def mark_choices_read(data_dir, project, how: str = "app", choice: str | None = None) -> None:
    """The user has read the choices so far, or the one with the id `choice`. For the user's terminal and the app, not
    for a session."""
    key, common = _who(project)
    entry = {"kind": "choices-read", "key": key, "common": common, "how": how}
    if choice is not None:
        entry.update(kind="choice-read", choice=choice)
    with approvals.locked(data_dir) as (_, add):
        add(entry)


def _aside(data_dir, project, value, file, name, environ) -> tuple[int, str]:
    from . import aside

    if value in (None, "list"):
        return 0, aside.listing(aside.listed(data_dir, project))
    if value == "clear":
        if not name:
            raise Refused("aside clear takes --name, the ticket")
        if not aside.clear(data_dir, project, name):
            raise Refused(f"ticket {name} is not set aside")
        return 0, f"Ticket {name} is taken up again."
    if value != "add":
        raise Refused("use aside add --file <json>, aside list, or aside clear --name <ticket>")
    if not file:
        raise Refused("aside add takes --file, a JSON file with ticket, reason, needs, and branch or pr")
    try:
        entry = aside.add(data_dir, project, json.loads(Path(file).read_text(encoding="utf-8")), environ)
    except (OSError, ValueError) as exc:
        raise Refused(str(exc)) from None
    return 0, f"Set aside: ticket {entry['ticket']}, {aside.REASONS[entry['reason']]}."


def _choice(data_dir, project, value, file, environ) -> tuple[int, str]:
    if value == "list":
        lines = []
        for one in choices(data_dir, project):
            lines.append(f"- {one['t']} ticket {one['ticket']}: {one['chosen']} (other options: "
                         f"{'; '.join(one['others'])}). Why: {one['why']}")
        return 0, "\n".join(lines) or "No choices are recorded for this project."
    if value == "read":
        if not _from_users_terminal(environ):
            raise Refused("only you mark your choices read, from your own terminal")
        mark_choices_read(data_dir, project, "terminal")
        return 0, "Marked: the choices recorded so far are read."
    if value != "add":
        raise Refused("use choice add --file <json>, choice list, or choice read")
    if not file:
        raise Refused("choice add takes --file, a JSON file with chosen, others, why and ticket")
    try:
        given = json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"{file} cannot be read ({exc})") from None
    entry = add_choice(data_dir, project, given, environ)
    return 0, f"Recorded the choice: {entry['chosen']} (ticket {entry['ticket']})."


def _release(data_dir, project, value, name, environ) -> tuple[int, str]:
    """`release`: the current release's cost, or `release start`, which starts the count again and takes a yes."""
    from . import gates, release_budget

    if value in (None, "show"):
        return 0, release_budget.listing(release_budget.figures(data_dir, project))
    if value != "start":
        raise Refused("use release, or release start --name <name>")
    name = " ".join(str(name or "").split())
    if not name:
        raise Refused("release start takes --name, what the release is called")
    current = state(data_dir, project)
    if not current.on:
        raise Refused("Autonomous Mode is off for this project: turn it on first")
    key, common = _who(project)
    session = environ.get("CLAUDE_CODE_SESSION_ID", "")
    how = "terminal" if _from_users_terminal(environ) else "session"
    if how == "session":
        before = release_budget.current(data_dir, project)
        ident = gates._ident("autonomous", json.dumps([key, common, "release", name, list(before)]))
        ctx = SimpleNamespace(settings=_saved(data_dir, project)["values"], data_dir=data_dir, project=project,
                              session=session, nested=False)
        how = _take_yes(ctx, ident)
        if how is None:
            decision = gates.Decision("ask", f"it starts a new release, {name!r}, and the count again", "conductor",
                                      ["Approve once", "Leave it as it is"], "autonomous", ident)
            gates.record(decision, {"tool": "Bash", "input": {"command": "autonomous release start"}}, ctx)
            shown = release_budget.words(release_budget.figures(data_dir, project))
            return 1, (f"Starting release {name!r} starts the count again from zero, with the ${current.limit_usd} "
                       f"limit. Now {shown}.\n\nNothing was changed: this needs the user's yes. Show them the words "
                       f"above and ask with 'gate call {ident}' in the question (options: Approve once, Leave it as it "
                       f"is), or they send: approve {ident}. Then run this command again.")
    with approvals.locked(data_dir) as (_, add):
        entry = add({"kind": "release", "key": key, "common": common, "project": str(Path(project).resolve()),
                     "name": name, "how": how, "session": session})
    notices.add(f"release:{entry['n']}", f"Orchestra: release {name!r} started; its cost is counted from now.")
    return 0, f"Release {name!r} started: its cost is counted from now, with a limit of ${current.limit_usd}."


def _stop_command(data_dir, project, action: str, environ) -> tuple[int, str]:
    """`stop` (anyone's), `resume` (the user's) and `stopped`, which shows the stop."""
    from . import stop_all

    if action == "resume":
        return stop_all.request_resume(data_dir, project, environ)
    if action == "stop":
        how = "terminal" if _from_users_terminal(environ) else "session"
        stop_all.stop(data_dir, how, environ.get("CLAUDE_CODE_SESSION_ID", ""))
        said = ("Stopped everything: no agent in a project in Autonomous Mode takes a new step; a command already "
                f"running finishes. {stop_all.words(data_dir)}")
        return 0, "\n".join(filter(None, [said, stop_all.not_held_listing(data_dir)]))
    now = stop_all.state(data_dir)["stopped"]
    said = stop_all.words(data_dir) if now else "Nothing is stopped."
    return 0, "\n".join(filter(None, [said, stop_all.not_held_listing(data_dir) if now else "",
                                      stop_all.held_listing(data_dir)]))


def run(data_dir, project, action: str, value=None, stops=None, limit=None, environ=None,
        file=None, name=None) -> tuple[int, str]:
    """One `autonomous` command: (exit code, what to print)."""
    from . import gates

    environ = os.environ if environ is None else environ
    data_dir, project = Path(data_dir), Path(project)
    try:
        if action in ("stop", "resume", "stopped"):
            return _stop_command(data_dir, project, action, environ)
        if action == "aside":
            return _aside(data_dir, project, value, file, name, environ)
        if action in ("waiting", "report"):
            from . import aside

            if action == "waiting":
                return 0, aside.listing(aside.waiting(data_dir), projects=True)
            return 0, aside.report(data_dir, project)
        if action == "choice":
            return _choice(data_dir, project, value, file, environ)
        if action == "release":
            return _release(data_dir, project, value, name, environ)
        loaded = _saved(data_dir, project)
        current = state(data_dir, project)
        if action == "status":
            lost = "" if current.trusted else (
                "The record of your yeses cannot be trusted for this project, so every stop is held. Turn the mode on "
                "or off again to record it anew.\n")
            rule = choice_rule(data_dir, project)
            from . import stop_all

            if stop_all.holds(data_dir, project):
                lost = stop_all.words(data_dir) + "\n" + lost
            return 0, lost + summary(loaded, current) + (f"\n\n{rule}" if rule else "")
        target = _target(action, current, value, stops, limit)
        if action == "plan":
            return 0, "If turned on:\n" + summary(loaded, target) + "\nNothing was changed."
        if current.trusted and (current.on, target.on) == (False, False):
            return 0, "Autonomous Mode is already off for this project."
        if current.trusted and current.on and target.on and \
                (current.stops, current.limit_usd) == (target.stops, target.limit_usd):
            return 0, "Nothing to change.\n" + summary(loaded, current)
        session = environ.get("CLAUDE_CODE_SESSION_ID", "")
        how = "terminal" if _from_users_terminal(environ) else "session"
        asks = how == "session" and _needs_yes(current, target)
        confirms = _needs_confirm(action, current, target, loaded["values"])
        ident = ctx = None
        if asks:
            shown = summary(loaded, target) if target.on else (
                "Autonomous Mode off: your saved gates decide again from the next action. Nothing new starts by "
                "itself.")
            ident = _change_ident(project, loaded, current, target)
            ctx = SimpleNamespace(settings=loaded["values"], data_dir=data_dir, project=project, session=session,
                                  nested=False)
            if _yes_given(ctx, ident) is None:
                decision = gates.Decision("ask", f"it changes Autonomous Mode to {_words(target)}", "conductor",
                                          ["Approve once", "Leave it as it is"], "autonomous", ident)
                gates.record(decision, {"tool": "Bash", "input": {"command": f"autonomous {action}"}}, ctx)
                then = " The Mac then asks for Touch ID or the password." if confirms else ""
                return 1, (f"{shown}\n\nNothing was changed: this needs the user's yes. Show them the words above and "
                           f"ask with 'gate call {ident}' in the question (options: Approve once, Leave it as it is), "
                           f"or they send: approve {ident}. Then run this command again.{then}")
        # the yes is there; the Mac is asked next, and only then is the yes used up
        with _mac_yes(data_dir, project, current, target) if confirms else contextlib.nullcontext():
            if confirms:
                now = state(data_dir, project)
                if now != current or _change_ident(project, _saved(data_dir, project), now, target) != \
                        _change_ident(project, loaded, current, target):
                    raise Refused("what it changes moved while waiting for the confirmation; try again")
            if asks:
                how = _take_yes(ctx, ident)
                if how is None:
                    raise Refused("the user's yes is no longer there")
            _write(data_dir, project, target, how, session)
        done = summary(loaded, target) if target.on else (
            "Autonomous Mode is off: your saved gates decide again from the next action. Nothing new starts by "
            "itself.")
        rule = choice_rule(data_dir, project)
        return 0, done + (f"\n\n{rule}" if rule else "")
    except Refused as exc:
        return 1, f"Autonomous Mode: {exc}. Nothing was changed."
