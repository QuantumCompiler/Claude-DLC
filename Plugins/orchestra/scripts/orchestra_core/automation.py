"""Orchestra Automation gate: when an automated agent may run.

`automation_check(settings, now, tz)` is a pure function of the settings and a clock. It returns None when running is
allowed, else a sentence naming the window or the quiet hours and when it next opens.

Settings read (all under gates.automation.):
  windows         list of text like `Mon-Fri 08:00-22:00`; empty means always allowed
  quiet_hours     list of text like `22:00-07:00`; empty means none; quiet hours win over windows
  weekdays_only   true keeps Saturday and Sunday closed
  applies_to      `engine` (an Orchestra run starts) and/or `agent` (a Foundry, Charter or Orchestra stage agent)

A bad entry is a settings problem, reported once, and counts as no restriction for that entry.

Standard library only. No model calls.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
AGENT_PREFIXES = ("foundry:", "charter:", "orchestra:")
DEFAULT_APPLIES_TO = ["engine", "agent"]
_TIME = re.compile(r"^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$")
_REPORTED: set = set()


class EntryError(ValueError):
    """A window or quiet-hours entry that cannot be read."""


def _day(text: str) -> int:
    for i, name in enumerate(DAYS):
        if text.lower() == name.lower() or text.lower() == DAY_NAMES[i].lower():
            return i
    raise EntryError(f"{text!r} is not a day (use Mon, Tue, Wed, Thu, Fri, Sat or Sun)")


def parse_days(text: str) -> set:
    """`Mon-Fri`, `Sat,Sun`, `Mon` (and a mix such as `Mon-Wed,Sat`) -> weekday numbers, Monday = 0."""
    out: set = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            raise EntryError("an empty day in the list")
        if "-" in part:
            first, _, last = part.partition("-")
            a, b = _day(first.strip()), _day(last.strip())
            out.update((a + i) % 7 for i in range(((b - a) % 7) + 1))  # Fri-Mon wraps over the weekend
        else:
            out.add(_day(part))
    return out


def parse_range(text: str) -> tuple:
    """`HH:MM-HH:MM` -> (start minute, end minute) of the day. A start after the end crosses midnight."""
    found = _TIME.match(text.strip())
    if not found:
        raise EntryError(f"{text!r} is not a time range like 08:00-22:00")
    h1, m1, h2, m2 = (int(g) for g in found.groups())
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
        raise EntryError(f"{text!r} has a time that does not exist")
    start, end = h1 * 60 + m1, h2 * 60 + m2
    if start == end:
        raise EntryError(f"{text!r} starts and ends at the same minute")
    return start, end


def parse_entry(text) -> tuple:
    """One entry -> (days, start, end). `Mon-Fri 08:00-22:00`, `08:00-22:00` (every day) or `Sat,Sun` (all day)."""
    if not isinstance(text, str) or not text.strip():
        raise EntryError("an empty entry")
    parts = text.split()
    days, rng = set(range(7)), (0, 1440)
    if len(parts) > 2:
        raise EntryError(f"{text!r} has too many parts")
    for part in parts:
        if ":" in part:
            rng = parse_range(part)
        else:
            days = parse_days(part)
    return days, rng[0], rng[1]


def _covers(entry: tuple, moment: datetime) -> bool:
    days, start, end = entry
    minute = moment.hour * 60 + moment.minute
    today, yesterday = moment.weekday() in days, (moment.weekday() - 1) % 7 in days
    if start < end:
        return today and start <= minute < end
    if start == 0 and end == 1440:
        return today
    return (today and minute >= start) or (yesterday and minute < end)  # crosses midnight


def _parse_all(entries, problems: list, label: str) -> list:
    out = []
    for text in entries or []:
        try:
            out.append((text, parse_entry(text)))
        except EntryError as exc:
            problems.append(f"gates.automation.{label}: {exc}; that entry is ignored")
    return out


def _closed(moment: datetime, windows: list, quiet: list, weekdays_only: bool):
    """Why the moment is closed (text), or None when it is open."""
    for text, entry in quiet:
        if _covers(entry, moment):
            return f"quiet hours {text}"
    if weekdays_only and moment.weekday() >= 5:
        return "weekdays_only is on and it is the weekend"
    if windows and not any(_covers(entry, moment) for _, entry in windows):
        return "outside the allowed windows (" + ", ".join(text for text, _ in windows) + ")"
    return None


def _when(moment: datetime) -> str:
    return f"{DAYS[moment.weekday()]} {moment:%H:%M}"


def automation_check(settings: dict, now: datetime | None = None, tz=None, problems: list | None = None):
    """None when an automated agent may run at `now`, else why not and when it next opens.

    `now` is a datetime (default: the current time); `tz` is a tzinfo the clock is read in (default: the machine's
    local zone). Bad entries are appended to `problems` and ignored."""
    problems = problems if problems is not None else []
    moment = now if now is not None else datetime.now().astimezone()
    if moment.tzinfo is not None:
        moment = moment.astimezone(tz)  # tz None means the machine's local zone; a naive `now` is read as given
    windows = _parse_all(settings.get("gates.automation.windows"), problems, "windows")
    quiet = _parse_all(settings.get("gates.automation.quiet_hours"), problems, "quiet_hours")
    weekdays = bool(settings.get("gates.automation.weekdays_only", False))
    why = _closed(moment, windows, quiet, weekdays)
    if why is None:
        return None
    probe = moment.replace(second=0, microsecond=0)
    for _ in range(8 * 1440):
        probe += timedelta(minutes=1)
        if _closed(probe, windows, quiet, weekdays) is None:
            return f"{why}; it next opens {_when(probe)}"
    return f"{why}; it does not open in the next week"


def new_problems(problems: list) -> list:
    """The problems not yet reported by this process (a settings error is reported once)."""
    fresh = [p for p in problems if p not in _REPORTED]
    _REPORTED.update(fresh)
    return fresh


def applies(settings: dict, what: str) -> bool:
    """Whether the gate covers `engine` or `agent` calls."""
    listed = settings.get("gates.automation.applies_to", DEFAULT_APPLIES_TO)
    return what in (listed if isinstance(listed, list) else DEFAULT_APPLIES_TO)


def is_stage_agent(subagent_type) -> bool:
    """A Foundry, Charter or Orchestra agent; an interactive helper agent is not automation."""
    return str(subagent_type or "").startswith(AGENT_PREFIXES)
