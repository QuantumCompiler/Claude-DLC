"""Is this Python new enough for Orchestra?

Imported before anything that needs 3.11, so this file must parse and run on 3.9: no tomllib, no newer syntax.
"""

import hashlib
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


def first_time(session: str, about: str = "old-python") -> bool:
    """True the first time a session is told `about` something, across hook processes. The marker goes in the data
    folder, else the temp folder; when neither takes it, true: say it again rather than not at all."""
    safe = "".join(c for c in session if c.isalnum() or c in "-_")[:60] or "unknown"
    name = safe + "-" + hashlib.sha256(about.encode("utf-8", "replace")).hexdigest()[:16]
    temp = os.path.join(tempfile.gettempdir(), "orchestra-%s" % getattr(os, "getuid", lambda: 0)())
    for base in (os.environ.get("CLAUDE_PLUGIN_DATA"), temp):
        if not base:
            continue
        try:
            folder = Path(base) / "told"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / name).touch(exist_ok=False)
            return True
        except FileExistsError:
            return False
        except OSError:
            continue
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
    if first_time(session):
        text = message()
        print(json.dumps({"systemMessage": text, "hookSpecificOutput": {
            "hookEventName": events[kind], "additionalContext": text + " Tell the user this in one line."}}))
    return 0
