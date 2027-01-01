#!/usr/bin/env python3
"""The Drafter gate: `drafter_gate.py pre-tool|user-prompt`, with Claude Code's hook JSON on stdin.

A Drafter is a session whose first prompt is marked `[orchestra: drafter]`. It may read files, and edit files in its
job's area, and nothing else: an allow list that fails closed. The gate never approves a call: for a permitted one, and
for every session that is not a Drafter, it prints nothing, and the app's own permission mode applies. No setting or
environment variable switches it off. It does not load Orchestra's settings.

A drafting agent (agent type orchestra:drafter) has its own rules, which fail closed: Read, Grep and Glob, and Edit and
Write only inside the area `nest place` bound to that agent (orchestra_core/agent_bind.py). A Workflow's drafting agent
cannot be placed first: the gate binds it at its first Edit or Write, from the pending record `nest draft --workflow`
left for this session, or refuses. No other agent, a playbook's stage agents apart, may edit or name in a command a
worktree so bound.

A header with `bench-cap` or `bench-run` makes a bench Drafter, which is also refused every tool once its run nears the
cap, and reads and searches outside its area.

Standard library only, Python 3.9 and later.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import time
import unicodedata

SCRIPTS = os.path.dirname(os.path.realpath(__file__))
PLUGIN_ROOT = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)
try:
    from orchestra_core import marker
except Exception:  # a Drafter is then refused everything
    marker = None

SENTINEL = "[orchestra: drafter]"
ALLOWED = frozenset({"Read", "Grep", "Glob", "Edit", "Write",
                     "mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up"})
HEAD_BYTES = 4 * 1024 * 1024
_SESSION = re.compile(r"[A-Za-z0-9_-]{1,100}")
_JOB = re.compile(r"[A-Za-z0-9_.-]{1,80}")
_ACTIVITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9_.-]+")
_FORBIDDEN_PARTS = (".git", ".claude", ".mcp.json")
_BENCH_KEYS = ("cap_usd", "bench_run")
_DECIMAL = re.compile(r"[0-9]+(\.[0-9]+)?")
_MOST_CAP = 5
_CAP_MARGIN = "0.25"
_CAP_REACHED = "this run's spending cap is reached (or its cost cannot be read): stop and report"
_READS_LIMITED = "reads are limited to the job's folder"


def _data_dir() -> str:
    value = os.environ.get("CLAUDE_PLUGIN_DATA")
    return os.path.abspath(os.path.expanduser(value)) if value else ""


def _mark_path(session: str) -> str:
    name = session
    if not _SESSION.fullmatch(session):
        name = hashlib.sha256(session.encode("utf-8", "surrogatepass")).hexdigest()
    return os.path.join(_data_dir(), "drafters", name + ".json")


def _note_refused_edit(session: str) -> None:
    """Add the mark's job to the session's record of refused edits, beside the mark, which `nest park` and
    `nest restore` read. A failure here leaves the refusal as it is."""
    try:
        if not _marked(session):
            return
        from orchestra_core import drafter
        job = drafter.read_mark(_mark_path(session)).get("job")
        with open(_mark_path(session)[:-len(".json")] + ".refused", "a", encoding="utf-8") as out:
            out.write(f"{job}\n")
    except Exception:
        pass


def _marked(session) -> bool:
    """Whether a mark file exists for the session, readable or not."""
    if not (isinstance(session, str) and session and _data_dir()):
        return False
    try:
        os.lstat(_mark_path(session))
    except (OSError, ValueError):
        return False
    return True


# ------------------------------------------------------------------ paths

def _control(text: str) -> bool:
    return any(ord(c) < 32 or 127 <= ord(c) < 160 for c in text)


def _parts(path: str) -> list:
    return [p for p in path.split("/") if p]


def _folded(path: str) -> list:
    return [unicodedata.normalize("NFC", p).casefold() for p in _parts(path)]


def _within(path: str, folder: str) -> bool:
    """Equal to or inside, by whole components, as written."""
    base = _parts(folder)
    return _parts(path)[:len(base)] == base


def _covers(folder: str, path: str) -> bool:
    """Whether `path` is `folder` or inside it, for refusals: ignoring case, and also by the folder's identity on disk,
    so that another spelling of a folder counts too."""
    base = _folded(folder)
    if _folded(path)[:len(base)] == base:
        return True
    while True:
        try:
            if os.path.samefile(path, folder):
                return True
        except (OSError, ValueError):
            pass
        up = os.path.dirname(path)
        if up == path:
            return False
        path = up


def _homes() -> list:
    homes = [os.path.expanduser("~")]
    try:
        import pwd
        homes.append(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, OSError):
        pass
    return [os.path.realpath(h) for h in homes if os.path.isabs(h)]


def _protected() -> list:
    folders = [PLUGIN_ROOT, _data_dir(), os.environ.get("CLAUDE_CONFIG_DIR") or ""]
    folders += [os.path.join(h, ".claude") for h in _homes()]
    return [os.path.realpath(os.path.expanduser(f)) for f in folders if f]


def _area(raw):
    """The real path of a file area, or None when it may not be one."""
    if not isinstance(raw, str) or _control(raw) or not os.path.isabs(raw) or ".." in raw.split("/"):
        return None
    try:
        real = os.path.realpath(raw)
    except (OSError, ValueError):
        return None
    if not _parts(real):
        return None
    if any(_covers(real, home) for home in _homes()):  # the home folder, or a folder that holds it
        return None
    if any(_covers(folder, real) or _covers(real, folder) for folder in _protected()):
        return None
    folded = _folded(real)
    if ".git" in folded or ".mcp.json" in folded:
        return None
    for i, part in enumerate(folded):
        if part == ".claude" and not (i + 2 < len(folded) and folded[i + 1] == "worktrees"):
            return None
    return real


def _outside_worktrees(path: str) -> list:
    """The components of a path as written, without each `.claude/worktrees/<name>`."""
    parts, out, i = _folded(path), [], 0
    while i < len(parts):
        if parts[i] == ".claude" and i + 2 < len(parts) and parts[i + 1] == "worktrees":
            i += 3
            continue
        out.append(parts[i])
        i += 1
    return out


def _path_problem(raw, areas: list):
    """Why an edit of `raw` is refused; None when it is inside the file area."""
    if not areas:
        return "this job has no file area, so no file may be edited"
    if not isinstance(raw, str) or not raw:
        return "the call names no file path"
    if raw != raw.strip() or _control(raw):
        return "the file path has leading or trailing spaces or control characters"
    if not os.path.isabs(raw):
        return "the file path must be absolute"
    if ".." in raw.split("/"):
        return "the file path may not hold '..'"
    real = os.path.realpath(raw)
    inside = [a for a in areas if _within(real, a)]
    if not inside:
        return "the file is outside the job's file area"
    below = _folded(real)[len(_parts(max(inside, key=len))):]
    if any(p in _FORBIDDEN_PARTS for p in below) or any(p in _FORBIDDEN_PARTS for p in _outside_worktrees(raw)):
        return "git, Claude and MCP configuration may not be edited"
    if any(_covers(folder, real) for folder in _protected()):
        return "the file is in a protected folder"
    try:
        info = os.stat(real)
    except FileNotFoundError:
        return None
    if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
        return "the file has more than one hard link"
    return None


# ------------------------------------------------------------------ what the prompt says

def _header(lines: list):
    """(job, areas, activity, refused lines) of the header: the lines up to the first blank one."""
    job, areas, activity, refused = None, [], None, []
    for line in lines:
        if not line.strip():
            break
        key, _, value = line.strip().partition(":")
        value = value.strip()
        if key == "job":
            if job is None and _JOB.fullmatch(value):
                job = value
            else:
                refused.append(line.strip())
        elif key == "area":
            real = _area(value)
            if real is None:
                refused.append(line.strip())
            elif real not in areas:
                areas.append(real)
        elif key == "activity":
            if activity is None and _ACTIVITY.fullmatch(value):
                activity = value
            else:
                refused.append(line.strip())
    return job, areas, activity, refused


def _bench(lines: list):
    """The bench limits the header asks for, None when it asks for none; a cap of 0 when they are unusable."""
    caps, runs = [], []
    for line in lines:
        if not line.strip():
            break
        key, _, value = line.strip().partition(":")
        if key == "bench-cap":
            caps.append(value.strip())
        elif key == "bench-run":
            runs.append(value.strip())
    if not caps and not runs:
        return None
    if (len(caps) == 1 and len(runs) == 1 and _DECIMAL.fullmatch(caps[0]) and 0 < float(caps[0]) <= _MOST_CAP
            and _JOB.fullmatch(runs[0])):
        return {"cap_usd": float(caps[0]), "bench_run": runs[0]}
    return {"cap_usd": 0, "bench_run": ""}


def _tools(activity) -> list:
    if not activity:
        return []
    try:
        from orchestra_core import drafter
        return drafter.activity_tools(activity)
    except Exception:
        return []


def _head_lines(path):
    """The lines of a transcript's first HEAD_BYTES; nothing when there is no transcript."""
    if not isinstance(path, str) or not path:
        return
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return
        handle = open(path, "rb")
    except (FileNotFoundError, NotADirectoryError):
        return
    with handle:
        left = HEAD_BYTES
        while left > 0:
            line = handle.readline(left)
            if not line:
                return
            left -= len(line)
            yield line


def _first_prompt(path):
    """The text of the transcript's first user record that has any; None when there is none."""
    for line in _head_lines(path):
        try:
            record = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("type") != "user":
            continue
        if record.get("isMeta") or record.get("isSidechain"):
            continue
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = "\n".join(b["text"] for b in content
                                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
        if isinstance(content, str) and marker.spoken(content):
            return content
    return None


def _head_has_marker(path) -> bool:
    try:
        return any(SENTINEL.encode() in line for line in _head_lines(path))
    except Exception:
        return False


# ------------------------------------------------------------------ user-prompt

def _write_mark(session: str, mark: dict) -> bool:
    """Write the mark atomically; False when the session already has one, which is never rewritten."""
    path = _mark_path(session)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(mark, out)
        try:
            os.link(tmp, path)  # fails when the mark exists
        except FileExistsError:
            return False
    finally:
        os.unlink(tmp)
    return True


def _block() -> int:
    print(json.dumps({"decision": "block", "reason": "Orchestra Drafter gate: the gate could not record the mark, "
                                                     "so this prompt is not run."}))
    return 0


def user_prompt(raw: str) -> int:
    try:
        payload = json.loads(raw)
        prompt = payload.get("prompt")
        lines = marker.header(prompt, SENTINEL, broad=True)
        if lines is None:
            return 0
    except Exception:
        return _block() if marker is None and SENTINEL in raw else 0
    try:
        session = payload.get("session_id")
        if not (isinstance(session, str) and session and _data_dir()):
            return _block()
        if _marked(session):
            return 0
        # A session that already opened as a Drafter (resumed, or forked) keeps what its first prompt said.
        first = _first_prompt(payload.get("transcript_path"))
        earlier = marker.header(first, SENTINEL, broad=True) if first is not None else None
        header = earlier if earlier is not None else lines
        job, areas, activity, refused = _header(header)
        tools = _tools(activity)
        cwd = payload.get("cwd")  # the session's own folder, which `nest place` checks a worktree against
        folder = {"cwd": os.path.realpath(cwd)} if isinstance(cwd, str) and os.path.isabs(cwd) else {}
        if not _write_mark(session, {"session": session, "at": time.time(), "job": job, "areas": areas,
                                     "activity": activity, "tools": tools, "refusals_kept": True, **folder,
                                     **(_bench(header) or {})}):
            return 0
        said = ["Orchestra's Drafter gate is on for this session.",
                f"File area: {', '.join(areas)}." if areas else "There is no file area: no edits."
                if refused else "There is no file area yet: no edits unless your Lead's work message names one.",
                f"Extra tools: {', '.join(tools)}." if tools else "Extra tools: none."]
        if refused:
            said.append(f"Refused header lines: {'; '.join(line[:200] for line in refused)}.")
        said.append("You may read files and edit files in the file area. Every other tool is refused. If the job needs "
                    "more, say so in your end-of-turn note.")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                 "additionalContext": " ".join(said)}}))
        return 0
    except Exception:
        return _block()


# ------------------------------------------------------------------ pre-tool

def _refuse(reason: str) -> int:
    text = (f"Orchestra Drafter gate: {reason}. This session is a Drafter: it may only read files and edit files in "
            "its job's area. Do not try another way; say it in your end-of-turn note.")
    try:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": text}}) + "\n")
        sys.stdout.flush()
        return 0
    except Exception:
        try:
            sys.stderr.write(text + "\n")
        except Exception:
            pass
        return 2


def _load_drafter(session: str, transcript):
    """(areas, extra tools, bench limits or None) when the session is a Drafter, None when it is not. Raises when its
    mark is unusable."""
    if marker is None:
        if _marked(session) or _head_has_marker(transcript):
            raise RuntimeError("the gate is incomplete")
        return None
    if _marked(session):
        from orchestra_core import drafter
        mark = drafter.read_mark(_mark_path(session))
        if mark["session"] != session:
            raise ValueError("the mark is another session's")
        areas = [a for a in mark["areas"] if _area(a) == a]
        bench = {k: mark.get(k) for k in _BENCH_KEYS} if any(k in mark for k in _BENCH_KEYS) else None
        return areas, [t for t in mark["tools"] if drafter.acceptable(t)], bench
    first = _first_prompt(transcript)
    lines = marker.header(first, SENTINEL, broad=True) if first is not None else None
    if lines is None:
        return None
    _, areas, activity, _ = _header(lines)
    return areas, _tools(activity), _bench(lines)


def _cap_reached(bench: dict, transcript) -> bool:
    """Whether a bench Drafter's run is within the margin of its cap; True also when its cost cannot be told."""
    try:
        cap, run = bench["cap_usd"], bench["bench_run"]
        if type(cap) not in (int, float) or not float(_CAP_MARGIN) < cap <= _MOST_CAP:
            return True
        if not (isinstance(run, str) and _JOB.fullmatch(run) and isinstance(transcript, str) and transcript):
            return True
        from decimal import Decimal
        from pathlib import Path
        from orchestra_core import ledger
        for left in (2, 1, 0):  # the transcript may be read while its last line is being written
            try:
                own = ledger.cost_of_calls(ledger.session_calls(Path(transcript)), ledger.load_rates()).total
                break
            except ledger.LedgerError:
                if not left:
                    raise
                time.sleep(0.2)
        with open(os.path.join(_data_dir(), "bench", "drafter", "caps", run + ".json"), encoding="utf-8") as handle:
            other = json.load(handle)["other_usd"]
        if type(other) not in (int, float) or not other >= 0:
            return True
        return own + Decimal(str(other)) >= Decimal(str(cap)) - Decimal(_CAP_MARGIN)
    except Exception:
        return True


def _read_problem(tool: str, tool_input, areas: list):
    """Why a bench Drafter may not make this read or search; None when it stays inside the file area."""
    if not isinstance(tool_input, dict):
        return _READS_LIMITED
    path = tool_input.get("file_path" if tool == "Read" else "path")
    if (not isinstance(path, str) or path != path.strip() or _control(path) or not os.path.isabs(path)
            or ".." in path.split("/")):
        return _READS_LIMITED
    real = os.path.realpath(path)
    if not any(_within(real, a) for a in areas):
        return _READS_LIMITED
    if tool == "Glob":
        pattern = tool_input.get("pattern")
        if not isinstance(pattern, str) or pattern.startswith(("/", "~")) or ".." in pattern:
            return _READS_LIMITED
    if tool == "Grep":
        glob = tool_input.get("glob")
        if glob is not None and (not isinstance(glob, str) or ".." in glob):
            return _READS_LIMITED
    return None


def _judge(tool, tool_input, areas: list, tools: list):
    """Why a Drafter's call is refused; None when it is on the allow list."""
    if tool == "ToolSearch" and tools:  # the app may load a mark's extra tools late
        query = tool_input.get("query") if isinstance(tool_input, dict) else None
        if isinstance(query, str) and query.startswith("select:"):
            if all(name.strip() in tools for name in query[len("select:"):].split(",")):
                return None
        return "ToolSearch may only select this job's extra tools"
    if not isinstance(tool, str) or not (tool in ALLOWED or tool in tools):
        return f"the tool {str(tool)[:100]!r} is not allowed"
    if tool in ("Edit", "Write"):
        if not isinstance(tool_input, dict):
            return "the call names no file path"
        return _path_problem(tool_input.get("file_path"), areas)
    return None


def _stop_reason(payload: dict):
    """Why Stop everything (orchestra_core/stop_all.py) refuses this call, of any session; None when it does not.
    This hook runs on every tool, so it is where the stop reaches them all. With no stop it looks for two files."""
    data = _data_dir()
    if not data or not any(os.path.lexists(os.path.join(data, *mark))
                           for mark in (("approvals", "stopped"), ("gates", "stopped"))):
        return None
    try:
        from orchestra_core import stop_all
        session = payload.get("session_id")
        return stop_all.refusal(payload.get("tool_name"), payload.get("tool_input"), data,
                                [os.environ.get("CLAUDE_PROJECT_DIR"), payload.get("cwd")],
                                session if isinstance(session, str) else "")
    except Exception:
        return "Orchestra: Stop everything is on and this call could not be checked, so it is refused"


# ------------------------------------------------------------------ drafting agents

def _deny(text: str) -> int:
    try:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": text}}) + "\n")
        sys.stdout.flush()
        return 0
    except Exception:
        try:
            sys.stderr.write(text + "\n")
        except Exception:
            pass
        return 2


_BIND_SECONDS = 6  # for all of git while binding: a hook that runs out of time (10 seconds) refuses nothing


def _git_says(root: str, deadline: float, *args) -> str:
    """One git command's output in `root`; raises when it fails or the time is up."""
    import subprocess

    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    done = subprocess.run(["git", "--no-optional-locks", "-C", root, *args], capture_output=True, env=env,
                          stdin=subprocess.DEVNULL, timeout=max(0.1, deadline - time.monotonic()), check=True)
    return done.stdout.decode("utf-8", "surrogateescape")


def _bind_workflow(data: str, agent: str, session: str, root: str, meta):
    """(the binding made for a Workflow's agent at its first edit, None), or (None, why there is none). Its prompt
    names a record `nest draft --workflow` left pending for this session; its worktree is new and clean; and one record
    binds one agent."""
    from orchestra_core import agent_bind

    prompt = agent_bind.workflow_prompt(meta)
    if prompt is None:
        return None, "its first prompt cannot be read as a Workflow agent's"
    lines = prompt.split("\n")
    if not (len(lines) > 1 and lines[0] == SENTINEL and lines[1].startswith("job: ")
            and (len(lines) == 2 or not lines[2])):
        return None, "its prompt does not start with the header `nest draft --workflow` printed"
    record = lines[1][len("job: "):]
    entry = agent_bind.pending(data, session, record)
    if entry is None:
        return None, "no record of this session is pending under the name its prompt gives"
    if not all(rule in prompt for rule in entry["rules"]):
        return None, "its prompt lacks a paragraph of nest.agent_rules"
    main = entry["main"]
    if (os.path.realpath(main) != main or root == main
            or os.path.dirname(root) != os.path.join(main, ".claude", "worktrees")):
        return None, "its worktree is not one of the repository's under .claude/worktrees"
    deadline = time.monotonic() + _BIND_SECONDS
    top, common, head = _git_says(root, deadline, "rev-parse", "--path-format=absolute", "--show-toplevel",
                                  "--git-common-dir", "HEAD").split("\n")[:3]
    if os.path.realpath(top) != root or os.path.realpath(os.path.dirname(common)) != main:
        return None, "its worktree is not one of the repository's under .claude/worktrees"
    if head != entry["start"]:
        return None, "its worktree is not at the commit its record starts from"
    if _git_says(root, deadline, "status", "--porcelain", "-z", "--untracked-files=all", "--ignore-submodules=none"):
        return None, "its worktree already holds changes"
    area = os.path.realpath(os.path.join(root, entry["folder"]))
    if not (os.path.isdir(area) and _within(area, root) and _area(area) == area):
        return None, "its record's folder cannot be a file area"
    if any(one["root"] == root for one in agent_bind.every(data)):
        return None, "its worktree is another drafting agent's"
    if agent_bind.claims(data, session, entry["job"]) >= agent_bind.MOST_WORKFLOW:
        return None, f"{agent_bind.MOST_WORKFLOW} agents of this job already have a file area"
    if not agent_bind.claim(data, session, record, entry["job"], agent):
        return None, "another agent has already taken its record"
    binding = {"record": record, "agent_id": agent, "session_id": session, "root": root, "area": area,
               "rules": entry["rules"], "workflow": True}
    agent_bind.write(data, binding)
    if agent_bind.pending(data, session, record) is None:  # dropped while it was being bound
        agent_bind.remove(data, agent)
        return None, "its record was dropped"
    return binding, None


def _agent_problem(payload: dict):
    """Why a call of a drafting agent is refused; None when it may be made. Anything missing or unreadable: no edit."""
    from orchestra_core import agent_bind

    data, agent, session = _data_dir(), payload.get("agent_id"), payload.get("session_id")
    if data:
        try:  # it is at work again
            agent_bind.active(data, agent, session)
        except Exception:
            pass
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if tool not in ("Read", "Grep", "Glob", "Edit", "Write"):
        return f"the tool {str(tool)[:100]!r} is not allowed"
    if tool not in ("Edit", "Write"):
        return None
    if not (data and isinstance(tool_input, dict) and agent_bind.valid_id(agent) and isinstance(session, str)
            and session):
        return "the call cannot be checked"
    cwd = payload.get("cwd")
    tree = agent_bind.meta_tree(payload.get("transcript_path"), agent)
    if not (isinstance(cwd, str) and os.path.isabs(cwd) and tree and os.path.realpath(cwd) == os.path.realpath(tree)):
        return "the agent's worktree cannot be told"
    root = os.path.realpath(cwd)
    if not agent_bind.linked_worktree(root):
        return "the agent is not in a worktree of its own"
    path = tool_input.get("file_path")
    binding = agent_bind.read(data, agent)
    if binding is None:
        meta = agent_bind.meta_of(payload.get("transcript_path"), agent)
        if meta is not None and agent_bind.of_workflow(meta):  # it cannot be placed first: bound at this call
            binding, why = _bind_workflow(data, agent, session, root, meta)
            if why:
                return why
        elif tool == "Write" and path == os.path.join(cwd, agent_bind.MARKER) and not os.path.islink(path):
            return None
        else:
            return "this job has no file area yet, so no file may be edited"
    area = binding["area"]
    if binding["session_id"] != session or binding["root"] != root or _area(area) != area or not _within(area, root):
        return "the agent's file area is not for this session and worktree"
    return _path_problem(path, [area])


def _agent_call(payload: dict) -> int:
    try:
        reason = _agent_problem(payload)
    except BaseException:
        reason = "it could not check this call"
    if reason is None:
        return 0
    return _deny(f"Orchestra Drafter gate: {reason}. You are a drafting agent: you may only read files and edit files "
                 "in your job's area. Do not try another way; say it in your final note.")


def _bound_problem(payload: dict):
    """Why another agent's call is refused: an edit in, or a command naming, a worktree bound to a drafting agent. A
    playbook's stage agents are not held."""
    tool, data = payload.get("tool_name"), _data_dir()
    if tool not in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash") or not data:
        return None
    if not os.path.isdir(os.path.join(data, "drafting")):
        return None
    from orchestra_core import agent_bind

    tool_input = payload.get("tool_input")
    roots = [one["root"] for one in agent_bind.every(data)]
    if not (roots and isinstance(tool_input, dict)):
        return None
    if tool == "Bash":
        command = str(tool_input.get("command") or "")
        hit = any(root in command for root in roots)
    else:
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not isinstance(path, str) or not path:
            return None
        real = os.path.realpath(os.path.join(str(payload.get("cwd") or ""), path))
        hit = any(_covers(root, real) for root in roots)
    if not hit:
        return None
    from orchestra_core import playbook  # late: only a call that would be refused needs it

    if payload.get("agent_type") in playbook.stage_agents():
        return None
    return "that worktree belongs to a drafting agent"


def pre_tool(raw: str) -> int:
    session, transcript, known, payload = None, None, False, None
    try:
        payload = json.loads(raw)
        stopped = _stop_reason(payload)
        if stopped:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": stopped}}))
            return 0
        if payload.get("agent_type") == "orchestra:drafter":  # a drafting agent: its own rules, and no session's
            return _agent_call(payload)
        if payload.get("agent_id"):
            try:
                held = _bound_problem(payload)
            except BaseException:
                held = "whether that is a drafting agent's worktree could not be checked"
            if held:
                return _deny(f"Orchestra Drafter gate: {held}. Leave it; say so in your final note.")
        session, transcript = payload.get("session_id"), payload.get("transcript_path")
        if not (isinstance(session, str) and session):
            raise ValueError("the call names no session")
        found = _load_drafter(session, transcript)
        if found is None:
            return 0
        known = True
        areas, tools, bench = found
        tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
        if bench is not None and _cap_reached(bench, transcript):
            return _refuse(_CAP_REACHED)
        reason = _judge(tool, tool_input, areas, tools)
        if reason is None and bench is not None and tool in ("Read", "Grep", "Glob"):
            reason = _read_problem(tool, tool_input, areas)
        if reason is not None and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            _note_refused_edit(session)
        return 0 if reason is None else _refuse(reason)
    except BaseException:
        if payload is None and '"orchestra:drafter"' in raw:  # a drafting agent's call that cannot be parsed
            return _refuse("it could not check this call, so it is refused")
        if (known or _marked(session) or _marked(os.environ.get("CLAUDE_CODE_SESSION_ID"))
                or _head_has_marker(transcript)):
            return _refuse("it could not check this call, so it is refused")
        return 0


def main(argv: list) -> int:
    kind = argv[0] if argv else ""
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    except Exception:
        raw = ""
    if kind == "user-prompt":
        return user_prompt(raw)
    if kind == "pre-tool":
        return pre_tool(raw)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
