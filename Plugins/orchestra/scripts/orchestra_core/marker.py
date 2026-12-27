"""Reading the marker line that opens a started session's first prompt.

The desktop app delivers that prompt either as it was written, or under a `Background (from the session that started
this one):` section with the written prompt after a `Task:` line. This module is the one reading of both shapes, shared
by the conductor mark (gates.py) and the Drafter gate (drafter_gate.py).

Standard library only, Python 3.9 and later.
"""

from __future__ import annotations

import re

_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
_RELAYED = ("<cross-session-message", "<side-sessions-event")
_BACKGROUND = "Background (from the session"


def spoken(text: str) -> str:
    """`text` without the app's reminder blocks: empty when it holds nothing else."""
    return _REMINDER.sub("", text).lstrip("\ufeff").strip()


def header(prompt: str, sentinel: str, broad: bool) -> list[str] | None:
    """The lines that follow the sentinel line of `prompt`, or None when the prompt is not marked with it.

    The sentinel must be a line of its own: the first non-empty line, or the first one after a `Task:` line of a
    prompt with a Background section. A message relayed from another session never matches. `broad` also takes it
    first after any `Task:` line, and as any line of a prompt with a Background section; use it only where being
    marked takes abilities away and gives none."""
    if not isinstance(prompt, str):
        return None
    text = _REMINDER.sub("", prompt).lstrip("\ufeff").lstrip()
    if text.startswith(_RELAYED):
        return None
    lines = text.splitlines()
    if not lines:
        return None
    if lines[0].strip() == sentinel:
        return lines[1:]
    background = lines[0].strip().startswith(_BACKGROUND)
    if background or broad:
        for i, line in enumerate(lines):
            if line != "Task:":
                continue
            j = next((n for n in range(i + 1, len(lines)) if lines[n].strip()), None)
            if j is not None and lines[j].strip() == sentinel:
                return lines[j + 1:]
    if broad and background:
        for i, line in enumerate(lines):
            if line.strip() == sentinel:
                return lines[i + 1:]
    return None
