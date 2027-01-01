"""What ties a drafting agent (agents/drafter.md) to the one job record and worktree it may edit: a file for each
agent in <data>/drafting/, written by `nest place`, read by the Drafter gate and the hooks, and removed by `nest accept`
and `nest drop`. Also what the app keeps of an agent beside its session's transcript.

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


def meta_tree(transcript_path, agent_id) -> str | None:
    """The worktree the app's meta file names for an agent of the session whose transcript this is; None when it cannot
    be told."""
    if not (isinstance(transcript_path, str) and transcript_path.endswith(".jsonl") and valid_id(agent_id)):
        return None
    return tree_of(Path(transcript_path[:-len(".jsonl")]) / "subagents" / f"agent-{agent_id}.meta.json")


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
    return sorted(Path(base).glob(f"projects/*/{session_id}/subagents/agent-{agent_id}.meta.json"))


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
