"""What the Drafter gate (scripts/drafter_gate.py) shares with the command line: the extra tools a persona's activity
may add, reading a session's mark, and `orchestra.py drafter status` and `confirm`.

Standard library only, Python 3.9 and later. personas is imported when it is needed, never at import time.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SENTINEL = "[orchestra: drafter]"
ACTIVITY_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]*):([A-Za-z0-9_.-]+)")
_TOOL_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_MAX_MARK = 1024 * 1024

# Names that run commands, start or message sessions or agents, drive the machine, or edit files without the gate's
# path rules: no persona can add them.
NEVER_TOOLS = frozenset({
    "Bash", "PowerShell", "Agent", "Task", "Workflow", "Monitor", "Skill", "SendMessage", "RemoteTrigger",
    "CronCreate", "ScheduleWakeup", "NotebookEdit", "MultiEdit",
})
NEVER_PREFIXES = (
    "mcp__ccd_", "mcp__terminal__", "mcp__computer-use__", "mcp__Claude_Browser__", "mcp__claude-in-chrome__",
    "mcp__Claude_Code_",
)

SCRIPTS = Path(__file__).resolve().parents[1]
GATE = SCRIPTS / "drafter_gate.py"
HOOKS = SCRIPTS.parent / "hooks" / "hooks.json"


def acceptable(name) -> bool:
    """Whether a tool name may be an extra tool: one exact name (no wildcard) that is not of a refused kind."""
    return (isinstance(name, str) and bool(_TOOL_NAME.fullmatch(name)) and name not in NEVER_TOOLS
            and not name.startswith(NEVER_PREFIXES))


def activity_tools(activity: str) -> list[str]:
    """The extra tools of `<persona>:<name>`, from `activities` in the installed persona's persona.json; [] when there
    are none or they cannot be read. No project file is read, so none can add a tool."""
    match = ACTIVITY_RE.fullmatch(activity or "")
    if not match:
        return []
    try:
        from . import personas
        root = personas.find(match.group(1))
        if root is None:
            return []
        given = json.loads((root / "persona.json").read_text(encoding="utf-8"))
        tools = given["activities"][match.group(2)]["tools"]
        if not isinstance(tools, list):
            return []
        return list(dict.fromkeys(t for t in tools if acceptable(t)))
    except Exception:
        return []


def mark_folder(data_dir) -> Path:
    return Path(data_dir) / "drafters"


def read_mark(path) -> dict:
    """A session's mark; raises (OSError or ValueError) when the file cannot be read or is not a mark."""
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_MARK:
        raise ValueError("the mark is not a plain file")
    with open(path, encoding="utf-8") as handle:
        mark = json.loads(handle.read(_MAX_MARK))
    if not isinstance(mark, dict) or not isinstance(mark.get("session"), str):
        raise ValueError("the mark names no session")
    for key in ("areas", "tools"):
        if not isinstance(mark.get(key), list) or not all(isinstance(v, str) for v in mark[key]):
            raise ValueError(f"the mark's {key} are not a list")
    return mark


def placed_project(data_dir, session) -> Path | None:
    """The project folder of a placed nested Drafter, else None. Its own folder is a worktree, which has none of the
    project's untracked settings, so its hooks read them from here. Never raises."""
    try:
        if not (isinstance(session, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", session)):
            return None
        mark = read_mark(mark_folder(data_dir) / f"{session}.json")
        folder = mark.get("project")
        return Path(folder) if mark["session"] == session and isinstance(folder, str) and os.path.isdir(folder) else None
    except (OSError, ValueError):
        return None


def marks_for(data_dir, job: str) -> list[dict]:
    """Every readable mark of `job`."""
    found = []
    for path in sorted(mark_folder(data_dir).glob("*.json")):
        try:
            mark = read_mark(path)
        except (OSError, ValueError):
            continue
        if mark.get("job") == job:
            found.append(mark)
    return found


def _registered() -> bool:
    hooks = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]

    def has(event: str, kind: str, every_tool: bool) -> bool:
        return any(str(h.get("args", [""])[0]).endswith("/scripts/drafter_gate.py") and h["args"][1:] == [kind]
                   for group in hooks.get(event, []) if not every_tool or group.get("matcher") == "*"
                   for h in group.get("hooks", []))

    return has("PreToolUse", "pre-tool", True) and has("UserPromptSubmit", "user-prompt", False)


def _self_test() -> str | None:
    """Mark a made-up session in a throwaway data folder and see that Bash is denied; the reason when it is not."""
    python = shutil.which("python3")  # the one the hooks are run with
    if not python:
        return "python3 is not on PATH"
    session = "drafter-self-test"
    with tempfile.TemporaryDirectory() as data:
        env = {**os.environ, "CLAUDE_PLUGIN_DATA": data}

        def run(kind: str, payload: dict):
            return subprocess.run([python, str(GATE), kind], input=json.dumps(payload), env=env, cwd=data,
                                  capture_output=True, text=True, timeout=30)

        marked = run("user-prompt", {"session_id": session, "prompt": SENTINEL})
        if marked.returncode != 0 or not (mark_folder(data) / f"{session}.json").is_file():
            return "the self-test could not mark a session"
        ran = run("pre-tool", {"session_id": session, "tool_name": "Bash", "tool_input": {"command": "true"}})
        try:
            decision = json.loads(ran.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (ValueError, KeyError, TypeError):
            decision = None
        if ran.returncode != 0 or decision != "deny":
            return "the self-test did not see Bash denied"
    return None


def off_reason(enabled: bool, environ=None) -> str | None:
    """Why no Drafter should be started now; None when the gate is on."""
    environ = os.environ if environ is None else environ
    if not enabled:
        return "Orchestra is disabled"
    if environ.get("ORCHESTRA_GATES", "").strip().lower() == "off":
        return "ORCHESTRA_GATES=off"
    try:
        if not _registered():
            return "hooks.json does not register the Drafter gate for both events"
        return _self_test()
    except Exception as exc:
        print(f"Drafter self-test: {exc}", file=sys.stderr)
        return "the self-test could not run"
