"""What ties a drafting agent (agents/drafter.md) to the one job record and worktree it may edit: a file for each
agent in <data>/drafting/, written by `nest place`, read by the Drafter gate and the hooks, and removed by `nest accept`
and `nest drop`. Also what the app keeps of an agent beside its session's transcript.

A Workflow's agent cannot be placed before it edits, so `nest draft --workflow` writes a pending file for the gate,
<data>/drafting/pending/<session>/<record>.json, and the gate binds the agent at its first Edit or Write. The claim
file beside it (<record>.claim) holds the one agent that took the record.

Standard library only, Python 3.9 and later. The Drafter gate imports this, so it loads no settings.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

AGENT_TYPE = "orchestra:drafter"
MARKER = ".orchestra-agent-ready"  # the file an agent writes first, so that its worktree is not removed
_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
_MOST = 4 * 1024 * 1024  # the most of a meta file or of a first prompt that is read
_TAIL = 256 * 1024  # the most of a transcript's end that is read
_CUT_OFF = "[Request interrupted by user"
MOST_WORKFLOW = 10  # the most open records of one job that a Workflow drafts; `draft` and the gate both hold to it
_RECORD = re.compile(r"[A-Za-z0-9_.-]{1,80}")
_HARNESS = "[Workflow harness \u2014 computed task]"  # how a workflow agent's prompt begins
_REQUEST = "[Workflow harness \u2014 user request]"  # a record the harness may put before it, with the user's words
_FOLLOWS = "The computed task text follows:\n"


def valid_id(value) -> bool:
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def folder(data_dir) -> Path:
    return Path(data_dir) / "drafting"


def read(data_dir, agent_id) -> dict | None:
    """The agent's binding, None when it has none. OSError or ValueError when it cannot be read."""
    if not valid_id(agent_id):
        raise ValueError("not an agent id")
    try:
        with open(folder(data_dir) / f"{agent_id}.json", encoding="utf-8") as handle:
            found = json.load(handle)
    except FileNotFoundError:
        return None
    keys = ("record", "agent_id", "session_id", "root", "area")
    if not (isinstance(found, dict) and all(isinstance(found.get(k), str) and found[k] for k in keys)
            and found["agent_id"] == agent_id):
        raise ValueError("not a binding")
    return found


def every(data_dir) -> list:
    """Every readable binding."""
    found = []
    for path in sorted(folder(data_dir).glob("*.json")):
        try:
            one = read(data_dir, path.stem)
        except (OSError, ValueError):
            continue
        if one:
            found.append(one)
    return found


def write(data_dir, binding: dict) -> None:
    """Replace the agent's binding atomically."""
    target = folder(data_dir)
    target.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=target, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(binding, out)
        os.replace(tmp, target / f"{binding['agent_id']}.json")
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def remove(data_dir, agent_id) -> None:
    if valid_id(agent_id):
        (folder(data_dir) / f"{agent_id}.json").unlink(missing_ok=True)


def finished(data_dir, agent_id, session_id) -> None:
    """Note that the agent ended its turn."""
    found = read(data_dir, agent_id)
    if found and found["session_id"] == session_id:
        write(data_dir, {**found, "finished": True})


def interrupted(data_dir, session_id) -> None:
    """Note that the session's agents that had not finished were cut off (the session started again)."""
    for one in every(data_dir):
        if one["session_id"] == session_id and not one.get("finished"):
            write(data_dir, {**one, "interrupted": True})


def active(data_dir, agent_id, session_id) -> None:
    """A tool call of the agent: it is at work again."""
    found = read(data_dir, agent_id)
    if found and found["session_id"] == session_id and (found.get("finished") or found.get("interrupted")):
        write(data_dir, {k: v for k, v in found.items() if k not in ("finished", "interrupted")})


def _pending_file(data_dir, session_id, record, suffix=".json") -> Path:
    if not (valid_id(session_id) and isinstance(record, str) and _RECORD.fullmatch(record) and record.strip(".")):
        raise ValueError("not a session or record id")
    return folder(data_dir) / "pending" / session_id / f"{record}{suffix}"


def write_pending(data_dir, entry: dict) -> None:
    """Write a record's pending file, whole or not at all; FileExistsError when it has one."""
    target = _pending_file(data_dir, entry["session_id"], entry["record"])
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(entry, out)
        os.link(tmp, target)
    finally:
        os.unlink(tmp)


def pending(data_dir, session_id, record) -> dict | None:
    """The record's pending file, None when it has none. OSError or ValueError when it cannot be read."""
    try:
        with open(_pending_file(data_dir, session_id, record), encoding="utf-8") as handle:
            found = json.loads(handle.read(_MOST))
    except FileNotFoundError:
        return None
    keys = ("record", "job", "session_id", "folder", "main", "start")
    if not (isinstance(found, dict) and all(isinstance(found.get(k), str) and found[k] for k in keys)
            and found["record"] == record and found["session_id"] == session_id
            and isinstance(found.get("rules"), list) and all(isinstance(r, str) for r in found["rules"])):
        raise ValueError("not a pending record")
    return found


def claim(data_dir, session_id, record, job: str, agent_id) -> bool:
    """Take the record for one agent; False when an agent has it already."""
    target = _pending_file(data_dir, session_id, record, ".claim")
    try:
        handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump({"agent_id": agent_id, "job": job}, out)
    return True


def claimed(data_dir, session_id, record) -> str | None:
    """The agent that took the record, None when none has. OSError or ValueError when it cannot be read."""
    try:
        with open(_pending_file(data_dir, session_id, record, ".claim"), encoding="utf-8") as handle:
            found = json.loads(handle.read(_MOST))
    except FileNotFoundError:
        return None
    agent = found.get("agent_id") if isinstance(found, dict) else None
    if not valid_id(agent):
        raise ValueError("not a claim")
    return agent


def claims(data_dir, session_id, job: str) -> int:
    """How many records of the job agents have taken; a claim that cannot be read counts."""
    if not valid_id(session_id):
        raise ValueError("not a session id")
    count = 0
    for path in (folder(data_dir) / "pending" / session_id).glob("*.claim"):
        try:
            count += json.loads(path.read_text(encoding="utf-8"))["job"] == job
        except (OSError, ValueError, KeyError, TypeError):
            count += 1
    return count


def withdraw(data_dir, session_id, record) -> None:
    """Remove a record's pending file, so that no agent takes it any more."""
    _pending_file(data_dir, session_id, record).unlink(missing_ok=True)


def unbind(data_dir, session_id, record) -> None:
    """Remove all the gate holds of a workflow record: its pending file first, then its claim and binding."""
    withdraw(data_dir, session_id, record)
    _pending_file(data_dir, session_id, record, ".claim").unlink(missing_ok=True)
    for one in every(data_dir):
        if one["session_id"] == session_id and one["record"] == record:
            remove(data_dir, one["agent_id"])


def _user_text(line: bytes) -> str | None:
    """The text of a transcript line that is a user record; None otherwise."""
    try:
        record = json.loads(line.decode("utf-8"))
        if record["type"] != "user":
            return None
        content = record["message"]["content"]
        if isinstance(content, list):
            content = "\n".join(b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text")
    except (ValueError, KeyError, TypeError):
        return None
    return content if isinstance(content, str) else None


def workflow_prompt(meta: Path) -> str | None:
    """The prompt a Workflow gave its agent. The agent's transcript opens with it, or with the harness's record of the
    user's request and then with it; no other record is looked at, and nothing is taken from the request. None when the
    transcript has neither shape or cannot be read."""
    try:
        with open(log_of(meta), "rb") as handle:
            content = _user_text(handle.readline(_MOST))
            if content is not None and content.startswith(_REQUEST):
                content = _user_text(handle.readline(_MOST))
    except OSError:
        return None
    return computed_prompt(content)


def computed_prompt(content) -> str | None:
    """The prompt in a computed-task record: the harness's words and the two spaces it indents each line with are taken
    off. None when the record is not one."""
    if not (isinstance(content, str) and content.startswith(_HARNESS)):
        return None
    _, found, body = content.partition(_FOLLOWS)
    if not found:
        return None
    lines = []
    for line in body.split("\n"):
        if line.startswith("  "):
            lines.append(line[2:])
        elif not line:
            lines.append("")
        else:
            break
    return "\n".join(lines)


def meta_of(transcript_path, agent_id) -> Path | None:
    """The one meta file of an agent of the session whose transcript this is, a Workflow's agents included; None when
    there is none, or more than one."""
    if not (isinstance(transcript_path, str) and transcript_path.endswith(".jsonl") and valid_id(agent_id)):
        return None
    beside = Path(transcript_path[:-len(".jsonl")]) / "subagents"
    name = f"agent-{agent_id}.meta.json"
    found = [beside / name] if (beside / name).exists() else []
    found += beside.glob(f"workflows/*/{name}")
    return found[0] if len(found) == 1 else None


def of_workflow(meta: Path) -> bool:
    """Whether the meta file is a Workflow agent's: subagents/workflows/<run>/."""
    return meta.parent.parent.name == "workflows" and meta.parent.parent.parent.name == "subagents"


def meta_tree(transcript_path, agent_id) -> str | None:
    """The worktree the app's meta file names for an agent of the session whose transcript this is; None when it cannot
    be told."""
    meta = meta_of(transcript_path, agent_id)
    return tree_of(meta) if meta else None


def tree_of(meta: Path) -> str | None:
    try:
        with open(meta, encoding="utf-8") as handle:
            tree = json.loads(handle.read(_MOST))["worktreePath"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return tree if isinstance(tree, str) and os.path.isabs(tree) else None


def metas(session_id, agent_id) -> list:
    """The meta files of an agent of a session, under Claude Code's own folder."""
    if not (valid_id(session_id) and valid_id(agent_id)):
        return []
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    name = f"agent-{agent_id}.meta.json"
    return sorted(path for where in ("subagents", "subagents/workflows/*")
                  for path in Path(base).glob(f"projects/*/{session_id}/{where}/{name}"))


def log_of(meta: Path) -> Path:
    """The agent's own transcript, beside its meta file."""
    return meta.with_name(meta.name[:-len(".meta.json")] + ".jsonl")


def first_prompt(meta: Path) -> str | None:
    """The prompt the agent was started with: its transcript's first line; None when it cannot be read."""
    try:
        with open(log_of(meta), "rb") as handle:
            content = json.loads(handle.readline(_MOST).decode("utf-8"))["message"]["content"]
        if isinstance(content, list):
            content = "\n".join(b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text")
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return content if isinstance(content, str) else None


def stopped(log: Path) -> bool:
    """Whether the agent's transcript ends cut off: its last "user" or "assistant" record is the app's "Request
    interrupted by user". A stopped agent leaves no hook mark, so this is the only sign. Only the file's tail is read;
    False when it cannot be read."""
    try:
        with open(log, "rb") as handle:
            start = max(0, handle.seek(0, os.SEEK_END) - _TAIL)
            handle.seek(start)
            lines = handle.read().split(b"\n")
    except OSError:
        return False
    for line in reversed(lines[1:] if start else lines):  # a tail that starts mid-file opens with half a line
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("type") not in ("user", "assistant"):
            continue
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        # the app's words go on when a tool call was cut off: "... by user for tool use]"
        return record["type"] == "user" and isinstance(content, list) and any(
            isinstance(part, dict) and str(part.get("text", "")).startswith(_CUT_OFF) for part in content)
    return False


def linked_worktree(root: str) -> bool:
    """Whether `root` is a folder directly under a `.claude/worktrees/` whose `.git` is a file, so not a main
    checkout."""
    parent = os.path.dirname(root)
    return (os.path.basename(parent) == "worktrees" and os.path.basename(os.path.dirname(parent)) == ".claude"
            and os.path.isfile(os.path.join(root, ".git")))
