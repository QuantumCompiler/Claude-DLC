"""Digest: request parsing, the on-disk answer cache, session state and re-read marks.

All local file work: nothing here calls a model.

Request format (what the main model puts in the Agent tool's prompt):
    FILE: <path>
    QUESTION: <one specific question>

Answer format (what the reader returns):
    ANSWER: <at most ~150 words>
    LINES: <line ranges, e.g. 120-145, 300-310>
    CONFIDENCE: sure | unsure
    READ_DIRECTLY: no | yes - <reason>
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

from . import project_key as pkey  # a copy: Shared/projects/sync.py writes it
from .model_names import model_with_id  # a copy: Shared/models/sync.py writes it

# The readers are Foundry's agents; the cache and the hooks stay here (decision 13).
READER = "foundry:digest"
DEEP_READER = "foundry:digest-deep"
READERS = {READER: "reader", DEEP_READER: "deep"}
READERS_BY_TIER = {"reader": READER, "deep": DEEP_READER}
# Reader costs in the records: the agents' names now, and as Orchestra's own before they moved.
AGENT_LABELS = ("foundry:digest", "orchestra:orchestra-digest")
NEEDS = "Digest's readers are Foundry's agents, and Foundry is not installed."


_FIELD = re.compile(r"^\s*(FILE|QUESTION)\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)

# Questions too general to answer from a few lines. Each is matched against the
# normalised question; a hit turns the request back before any model call.
GENERAL = [
    r"^what (does|is) (this|the|that) (file|module|code|class)( do| for| about)?\b",
    r"^what('s| is) in (this|the) file",
    r"^(summari[sz]e|summary|overview|describe|explain)\b(?!.*\b(how|why|where|which|when)\b)",
    r"^(tell me|give me) (about|an overview)",
    r"^how does (this|the) (file|module|code) work",
]
MIN_QUESTION_WORDS = 4


class DigestRequestError(Exception):
    """The request is malformed or too general; the message says how to fix it."""


def parse_request(prompt: str) -> tuple[str, str]:
    fields = {k.upper(): v for k, v in _FIELD.findall(prompt or "")}
    if "FILE" not in fields or "QUESTION" not in fields:
        raise DigestRequestError(
            "Digest needs a prompt of two lines: 'FILE: <path>' and 'QUESTION: <one specific question>'."
        )
    return fields["FILE"].strip().strip("`'\""), fields["QUESTION"].strip()


def normalise_question(question: str) -> str:
    q = re.sub(r"\s+", " ", question.strip().lower())
    return q.rstrip(" ?.!")


def check_specific(question: str) -> None:
    q = normalise_question(question)
    if len(q.split()) < MIN_QUESTION_WORDS or any(re.search(p, q) for p in GENERAL):
        raise DigestRequestError(
            f"'{question}' is too general for Digest. Ask one specific question whose answer sits in a few "
            "lines (e.g. 'Which function validates the --ctx-size value, and what does it do with 0?'), "
            "or read the file directly."
        )


# ------------------------------------------------------------------ keys


def file_fingerprint(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


ALIASES = {"haiku", "sonnet", "opus", "fable"}


def agent_file(tier: str) -> Path:
    """The reader's agent file in the Foundry that is beside Orchestra or installed."""
    from . import packs  # here: packs imports this module
    try:
        root = packs.find_plugin("foundry")["root"]
    except packs.PackError:
        raise DigestRequestError(NEEDS) from None
    path = root / "agents" / f"{READERS_BY_TIER[tier].partition(':')[2]}.md"
    if not path.is_file():
        raise DigestRequestError(NEEDS)
    return path


def installed() -> bool:
    """Whether Digest can be offered at all."""
    try:
        agent_file("reader")
    except DigestRequestError:
        return False
    return True


def agent_model(tier: str) -> str:
    m = re.search(r"^model:\s*(\S+)\s*$", agent_file(tier).read_text(), re.MULTILINE)
    return m.group(1) if m else "inherit"


def model_override(tier: str, setting: str) -> tuple[str | None, str]:
    """(value for the Agent tool's per-call `model`, or None; the model that will run).

    Claude Code's per-call model takes aliases only; a full id comes from the agent file.
    """
    if setting in ALIASES:
        return setting, setting
    fixed = agent_model(tier)
    if setting != fixed:
        raise DigestRequestError(
            f"Orchestra setting asks for reader model '{model_with_id(setting)}', but the agent file pins '{model_with_id(fixed)}' and "
            "Claude Code only accepts an alias per call. Use an alias, or change the agent file."
        )
    return None, fixed


def instructions_version(tier: str) -> str:
    return hashlib.sha256(agent_file(tier).read_bytes()).hexdigest()[:12]


def cache_key(fingerprint: str, question: str, model: str, version: str) -> str:
    material = "\n".join([fingerprint, normalise_question(question), model, version])
    return hashlib.sha256(material.encode()).hexdigest()


def count_lines(path: Path) -> int:
    with path.open("rb") as fh:
        return sum(chunk.count(b"\n") for chunk in iter(lambda: fh.read(1 << 20), b""))


# ------------------------------------------------------------------ answers

_ANSWER_FIELDS = ("ANSWER", "LINES", "CONFIDENCE", "READ_DIRECTLY")


def parse_answer(text: str) -> dict | None:
    """The reader's answer as a dict, or None if it is not in the fixed shape."""
    found = {}
    current = None
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(ANSWER|LINES|CONFIDENCE|READ_DIRECTLY)\s*:\s*(.*)$", line)
        if m:
            current = m.group(1)
            found[current] = m.group(2).strip()
        elif current == "ANSWER" and line.strip():
            found["ANSWER"] += " " + line.strip()
    if not all(f in found for f in _ANSWER_FIELDS):
        return None
    confidence = found["CONFIDENCE"].lower()
    if confidence not in ("sure", "unsure"):
        return None
    return {
        "answer": found["ANSWER"],
        "lines": found["LINES"],
        "confidence": confidence,
        "read_directly": found["READ_DIRECTLY"],
    }


def format_answer(a: dict) -> str:
    return (
        f"ANSWER: {a['answer']}\nLINES: {a['lines']}\n"
        f"CONFIDENCE: {a['confidence']}\nREAD_DIRECTLY: {a['read_directly']}"
    )


# ------------------------------------------------------------------ cache


class Cache:
    """Answers on disk under <data>/digest-cache/<k[:2]>/<k>.json; oldest dropped past the size limit."""

    def __init__(self, data_dir: Path, max_mb: float):
        self.root = data_dir / "digest-cache"
        self.max_bytes = int(max_mb * 1024 * 1024)

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict | None:
        path = self._path(key)
        try:
            entry = json.loads(path.read_text())
            if entry.get("key") != key or not isinstance(entry.get("answer"), dict):
                raise ValueError("entry does not match its key")
            if parse_answer(format_answer(entry["answer"])) is None:
                raise ValueError("answer not in the fixed shape")
            return entry["answer"]
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            # damaged: never trusted; removed so the next answer replaces it
            path.unlink(missing_ok=True)
            return None

    def put(self, key: str, answer: dict, meta: dict) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"key": key, "answer": answer, "meta": meta, "stored": time.time()}))
        os.replace(tmp, path)
        self.trim()

    def entries(self) -> list[Path]:
        return [p for p in self.root.glob("*/*.json")] if self.root.is_dir() else []

    def trim(self) -> int:
        files = sorted(self.entries(), key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in files)
        dropped = 0
        while files and total > self.max_bytes:
            oldest = files.pop(0)
            total -= oldest.stat().st_size
            oldest.unlink(missing_ok=True)
            dropped += 1
        return dropped


# ------------------------------------------------------------------ state


@contextmanager
def locked_json(path: Path, default):
    """Read-modify-write a small JSON file under an exclusive lock (hooks can run in parallel)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(path.suffix + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.loads(path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            data = default
        box = {"data": data}
        yield box
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(box["data"], indent=1))
        os.replace(tmp, path)


def session_file(data_dir: Path, session_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", session_id or "unknown")
    return data_dir / "sessions" / f"{safe}.json"


def new_session_state() -> dict:
    return {"pending": {}, "digested": {}, "edited": [], "reads": 0, "gated": []}


def marks_file(data_dir: Path) -> Path:
    return data_dir / "read-directly.json"


def project_key(project: Path) -> str:
    return str(Path(project).resolve())


def rel(path: Path, project: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(Path(project).resolve()))
    except ValueError:
        return str(Path(path).resolve())


def auto_marked(data_dir: Path, project: Path) -> list[str]:
    try:
        marks = json.loads(marks_file(data_dir).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return sorted(marks.get(project_key(project), {}).get("marked", []))


def is_read_directly(data_dir: Path, project: Path, settings: dict, path: Path) -> bool:
    r = rel(path, project)
    return r in settings.get("read_directly", []) or r in auto_marked(data_dir, project)


def record_full_read_after_digest(data_dir: Path, project: Path, path: Path, limit: int) -> tuple[int, bool]:
    """Count a digested-then-read-in-full file; mark it 'read directly' at the limit. Returns (count, newly_marked)."""
    r = rel(path, project)
    with locked_json(marks_file(data_dir), {}) as box:
        proj = box["data"].setdefault(project_key(project), {"rereads": {}, "marked": []})
        proj["rereads"][r] = proj["rereads"].get(r, 0) + 1
        count = proj["rereads"][r]
        newly = count >= limit and r not in proj["marked"]
        if newly:
            proj["marked"].append(r)
    return count, newly


# ---------------------------------------------------------------------------------------------------------------
# Project identity (project_key.py is a copy of Shared/projects/project_key.py) and the shared registry.
# Nothing here may fail a hook or a run: an error only skips the key or the registry.
# ---------------------------------------------------------------------------------------------------------------

REGISTRY_PLUGIN = "orchestra"
REGISTRY_ROUTE = "runs"
FIRST_EVENT_MIN_AGE = 600
_identities: dict[str, dict | None] = {}


def identity_of(project) -> dict | None:
    """The identify() result for a project folder, or None when it is empty or cannot be worked out."""
    if not project:
        return None
    folder = str(project)
    if folder not in _identities:
        try:
            _identities[folder] = pkey.identify(folder)
        except Exception:
            _identities[folder] = None
    return _identities[folder]


def key_of(project) -> str | None:
    info = identity_of(project)
    return info["key"] if info else None


def _count_records(folder: Path, pattern: str, key: str) -> int:
    n = 0
    for p in folder.glob(pattern):
        try:
            rec = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("project_key") == key:
            n += 1
    return n


def _count_runs(data_dir: Path, key: str) -> int:
    """Implementation runs of the project: the run folders that name its key."""
    n = 0
    for p in (data_dir / "playbook").glob("*/*/project_key"):
        try:
            n += p.read_text().strip() == key
        except OSError:
            continue
    return n


def registry_summary(data_dir: Path, key: str) -> list[dict]:
    """Counts only: the implementation runs and measured runs in this data folder that carry the key."""
    return [{"label": "runs", "value": _count_runs(data_dir, key)},
            {"label": "measured runs", "value": _count_records(data_dir / "runs", "*/*.json", key)}]


def touch_registry(data_dir: Path, project, counts: bool = False, min_age: float = 0) -> None:
    """Write this project's registry file, if a hub is set. `counts` adds the summary (events pass none)."""
    try:
        info = identity_of(project)
        hub = pkey.hub_root(data_dir)
        if info is None or hub is None:
            return
        summary = registry_summary(data_dir, info["key"]) if counts else None
        pkey.register(hub, REGISTRY_PLUGIN, info, summary=summary, route=REGISTRY_ROUTE, min_age=min_age)
    except Exception:
        pass


def log_event(data_dir: Path, event: dict) -> None:
    """Append one decision to <data>/events.jsonl. Sizes and paths only, never contents.
    An event with a project path also carries the project's key, and keeps the registry file fresh."""
    event = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
    project = event.get("project")
    if project and isinstance(project, str) and "project_key" not in event:
        key = key_of(project)
        if key:
            event["project_key"] = key
    with open(data_dir / "events.jsonl", "a") as fh:
        fh.write(json.dumps(event) + "\n")
    if event.get("part") == "playbook" and event.get("action") == "finished":
        # a run ended: its counts changed (the event may not carry the project; the run's state does)
        touch_registry(data_dir, project or _state_project(data_dir, event.get("session")), counts=True)
    elif project and isinstance(project, str):
        touch_registry(data_dir, project, min_age=FIRST_EVENT_MIN_AGE)


def _state_project(data_dir: Path, session) -> str | None:
    try:
        safe = re.sub(r"[^A-Za-z0-9_-]", "-", str(session or "unknown"))
        state = json.loads((data_dir / "playbook" / f"{safe}.json").read_text())
        return state.get("project") if isinstance(state, dict) else None
    except Exception:
        return None
