"""Is this Python new enough for Orchestra?

Imported before anything that needs 3.11, so this file must parse and run on 3.9: no tomllib, no newer syntax.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

NEEDED = (3, 11)


def found() -> str:
    return "%d.%d.%d" % tuple(sys.version_info[:3])


def too_old() -> bool:
    return tuple(sys.version_info[:2]) < NEEDED


def message() -> str:
    return ("Orchestra needs Python %d.%d or later; `python3` here is %s (%s). Orchestra's gates are OFF and its "
            "other hooks do nothing until a newer python3 is first on PATH." % (NEEDED + (found(), sys.executable)))


def _first_time(session: str) -> bool:
    """True once per session, across hook processes. When no marker can be written, true: say it again."""
    safe = "".join(c for c in session if c.isalnum() or c in "-_")[:80] or "unknown"
    base = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(tempfile.gettempdir(), "orchestra")
    try:
        folder = Path(base) / "old-python"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / safe).touch(exist_ok=False)
    except FileExistsError:
        return False
    except OSError:
        return True
    return True


def hook(kind: str, stdin=None) -> int:
    """What a hook does on an old Python: nothing, except to tell the user once. It never blocks a tool call."""
    events = {"session-start": "SessionStart", "user-prompt": "UserPromptSubmit"}
    if kind not in events:
        return 0
    try:
        session = str(json.load(stdin or sys.stdin).get("session_id") or "")
    except Exception:
        session = ""
    if _first_time(session):
        text = message()
        print(json.dumps({"systemMessage": text, "hookSpecificOutput": {
            "hookEventName": events[kind], "additionalContext": text + " Tell the user this in one line."}}))
    return 0
