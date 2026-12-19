"""Flavor: a structured memory of how the user likes their work done (UI, architecture, code style, process).

Kept once in <data folder>/flavor/ and handed to every session as a short digest. Standard library only; nothing
here calls a model. Entries hold preferences, never code or file contents.

    flavor/global.json              accepted entries that apply everywhere
    flavor/projects/<key>.json      accepted entries for one project (its project_key)
    flavor/suggestions.json         pending and dismissed suggestions, global or project-scoped
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

GLOBAL = "global"
STRENGTHS = ("rule", "lean")
MAX_TEXT = 400
MAX_EVIDENCE = 200
CATEGORY_ORDER = ("ui", "architecture", "code-style", "process")
LABELS = {"ui": "UI", "architecture": "Architecture", "code-style": "Code style", "process": "Process"}
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class FlavorError(Exception):
    """A flavor request that cannot be done: bad text, unknown id, unusable scope."""


# ------------------------------------------------------------------ Store

def _dir(data_dir: Path) -> Path:
    return Path(data_dir) / "flavor"


def _entries_path(data_dir: Path, scope: str) -> Path:
    if scope == GLOBAL:
        return _dir(data_dir) / "global.json"
    if not _KEY.match(scope or ""):
        raise FlavorError(f"'{scope}' is not a project key")
    return _dir(data_dir) / "projects" / f"{scope}.json"


def _suggestions_path(data_dir: Path) -> Path:
    return _dir(data_dir) / "suggestions.json"


def _read(path: Path, field: str) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    items = data.get(field) if isinstance(data, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _write(path: Path, field: str, items: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({field: items}, indent=2) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


@contextmanager
def _locked(data_dir: Path):
    folder = _dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_id(prefix: str, taken: set) -> str:
    while True:
        found = f"{prefix}-{secrets.token_hex(2)}"
        if found not in taken:
            return found


def _all_ids(data_dir: Path) -> set:
    ids = {s.get("id") for s in _read(_suggestions_path(data_dir), "suggestions")}
    folder = _dir(data_dir)
    for path in [folder / "global.json", *sorted((folder / "projects").glob("*.json"))]:
        ids |= {e.get("id") for e in _read(path, "entries")}
    return ids


# ------------------------------------------------------------------ Checks

def _category(value: str) -> str:
    found = re.sub(r"\s+", "-", (value or "").strip().lower())
    if not found:
        raise FlavorError("a category is needed (ui, architecture, code-style, process or your own)")
    return found


def _text(value: str, allow_empty: bool = False) -> str:
    found = " ".join((value or "").split())
    if not found and not allow_empty:
        raise FlavorError("the text is empty")
    if len(found) > MAX_TEXT:
        raise FlavorError(f"the text is {len(found)} characters; {MAX_TEXT} is the most (one to three sentences)")
    return found


def _strength(value: str) -> str:
    if value not in STRENGTHS:
        raise FlavorError(f"strength must be 'rule' or 'lean', not '{value}'")
    return value


def _evidence(value: str) -> str:
    return " ".join((value or "").split())[:MAX_EVIDENCE]


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


# ------------------------------------------------------------------ Entries

def entries(data_dir: Path, scope: str = GLOBAL) -> list:
    return _read(_entries_path(data_dir, scope), "entries")


def add(data_dir: Path, scope: str, category: str, text: str, strength: str = "lean", overrides: str | None = None,
        source: str = "manual", evidence: str = "") -> dict:
    """Add an entry to the global or a project file. A project entry with `overrides` and empty text switches the
    global entry off in that project."""
    if overrides and scope == GLOBAL:
        raise FlavorError("only a project entry can override a global one")
    entry = {"category": _category(category), "text": _text(text, allow_empty=bool(overrides)),
             "strength": _strength(strength), "overrides": overrides or None}
    path = _entries_path(data_dir, scope)
    with _locked(data_dir):
        if overrides and not any(e.get("id") == overrides for e in entries(data_dir, GLOBAL)):
            raise FlavorError(f"there is no global entry {overrides} to override")
        stamp = _now()
        entry = {"id": _new_id("f", _all_ids(data_dir)), **entry, "created": stamp, "updated": stamp,
                 "source": source, "evidence": _evidence(evidence)}
        _write(path, "entries", [*_read(path, "entries"), entry])
    return entry


def edit(data_dir: Path, scope: str, entry_id: str, text: str | None = None, category: str | None = None,
         strength: str | None = None) -> dict:
    path = _entries_path(data_dir, scope)
    with _locked(data_dir):
        items = _read(path, "entries")
        entry = next((e for e in items if e.get("id") == entry_id), None)
        if entry is None:
            raise FlavorError(f"there is no entry {entry_id} in {_scope_name(scope)}")
        if text is not None:
            entry["text"] = _text(text, allow_empty=bool(entry.get("overrides")))
        if category is not None:
            entry["category"] = _category(category)
        if strength is not None:
            entry["strength"] = _strength(strength)
        entry["updated"] = _now()
        _write(path, "entries", items)
    return entry


def remove(data_dir: Path, scope: str, entry_id: str) -> dict:
    path = _entries_path(data_dir, scope)
    with _locked(data_dir):
        items = _read(path, "entries")
        gone = next((e for e in items if e.get("id") == entry_id), None)
        if gone is None:
            raise FlavorError(f"there is no entry {entry_id} in {_scope_name(scope)}")
        _write(path, "entries", [e for e in items if e is not gone])
    return gone


def _scope_name(scope: str) -> str:
    return "the global flavor" if scope == GLOBAL else f"project {scope}"


# ------------------------------------------------------------------ Suggestions

def suggestions(data_dir: Path, scope: str | None = None, status: str | None = None) -> list:
    found = _read(_suggestions_path(data_dir), "suggestions")
    return [s for s in found if (scope is None or s.get("scope") == scope)
            and (status is None or s.get("status") == status)]


def suggest(data_dir: Path, scope: str, category: str, text: str, strength: str = "lean",
            source: str = "suggestion", evidence: str = "") -> tuple[dict, str]:
    """Queue a suggestion. Returns (suggestion, outcome): outcome is 'added', 'counted' (the same text was already
    pending: its count went up), 'dismissed' (the user dismissed it before: not suggested again) or 'known' (already
    an accepted entry)."""
    _entries_path(data_dir, scope)  # checks the scope
    clean = _text(text)
    category = _category(category)
    strength = _strength(strength)
    path = _suggestions_path(data_dir)
    with _locked(data_dir):
        items = _read(path, "suggestions")
        for item in items:
            if item.get("scope") == scope and _same(item.get("text", ""), clean):
                if item.get("status") == "dismissed":
                    return item, "dismissed"
                item["count"] = int(item.get("count", 1)) + 1
                item["updated"] = _now()
                _write(path, "suggestions", items)
                return item, "counted"
        for known in entries(data_dir, scope):
            if _same(known.get("text", ""), clean):
                return known, "known"
        stamp = _now()
        item = {"id": _new_id("s", _all_ids(data_dir)), "category": category, "text": clean, "strength": strength,
                "overrides": None, "created": stamp, "updated": stamp, "source": source,
                "evidence": _evidence(evidence), "scope": scope, "status": "pending", "count": 1}
        _write(path, "suggestions", [*items, item])
    return item, "added"


def accept(data_dir: Path, suggestion_id: str, text: str | None = None, category: str | None = None,
           strength: str | None = None, scope: str | None = None) -> dict:
    """Move a pending suggestion into the entries file of its scope, with optional edits. Returns the entry."""
    path = _suggestions_path(data_dir)
    with _locked(data_dir):
        items = _read(path, "suggestions")
        item = next((s for s in items if s.get("id") == suggestion_id and s.get("status") == "pending"), None)
        if item is None:
            raise FlavorError(f"there is no pending suggestion {suggestion_id}")
        target = scope or item.get("scope") or GLOBAL
        target_path = _entries_path(data_dir, target)
        stamp = _now()
        entry = {"id": item["id"].replace("s-", "f-", 1), "category": _category(category or item["category"]),
                 "text": _text(text if text is not None else item["text"]),
                 "strength": _strength(strength or item.get("strength", "lean")), "overrides": None,
                 "created": stamp, "updated": stamp, "source": item.get("source", "suggestion"),
                 "evidence": item.get("evidence", "")}
        taken = _all_ids(data_dir)
        if entry["id"] in taken:
            entry["id"] = _new_id("f", taken)
        _write(target_path, "entries", [*_read(target_path, "entries"), entry])
        _write(path, "suggestions", [s for s in items if s is not item])
    return entry


def dismiss(data_dir: Path, suggestion_id: str) -> dict:
    """Keep the suggestion as dismissed, so the same text is not suggested again."""
    path = _suggestions_path(data_dir)
    with _locked(data_dir):
        items = _read(path, "suggestions")
        item = next((s for s in items if s.get("id") == suggestion_id and s.get("status") == "pending"), None)
        if item is None:
            raise FlavorError(f"there is no pending suggestion {suggestion_id}")
        item["status"] = "dismissed"
        item["updated"] = _now()
        _write(path, "suggestions", items)
    return item


# ------------------------------------------------------------------ Memory import

_GUESSES = (
    ("ui", re.compile(r"\b(ui|design|style)", re.I)),
    ("architecture", re.compile(r"\b(architecture|layer)", re.I)),
    ("code-style", re.compile(r"\b(test|naming|comment|code)", re.I)),
)


def _front(raw: str) -> tuple[dict, str]:
    """(frontmatter values, body) of a memory file. Nested keys come back as 'parent.key'; a file without a
    frontmatter block has no values."""
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, raw
    values: dict = {}
    parent = ""
    for number in range(1, len(lines)):
        line = lines[number]
        if line.strip() == "---":
            return values, "\n".join(lines[number + 1:])
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        name, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if line[0] in " \t" and parent:
            values[f"{parent}.{name.strip()}"] = value
        else:
            parent = name.strip() if not value else ""
            values[name.strip()] = value
    return {}, raw  # never closed: not frontmatter


def _guess_category(*parts: str) -> str:
    haystack = " ".join(parts)
    for category, pattern in _GUESSES:
        if pattern.search(haystack):
            return category
    return "process"


def import_memory(data_dir: Path, root: Path | None = None) -> tuple[int, int]:
    """Queue a pending suggestion for each feedback or user note under <root>/projects/*/memory/*.md (root default
    ~/.claude). The memory files are only read. Returns (queued, skipped): skipped are notes whose text is already
    an entry or a pending or dismissed suggestion."""
    base = Path(root).expanduser() if root else Path.home() / ".claude"
    found = []
    for path in sorted(base.glob("projects/*/memory/*.md")):
        if path.name == "MEMORY.md" or not path.is_file():
            continue
        try:
            values, body = _front(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        kind = values.get("metadata.type") or values.get("type") or ""
        description = " ".join(values.get("description", "").split())
        if kind.strip().lower() not in ("feedback", "user") or not description:
            continue
        category = _guess_category(values.get("name", ""), description, body)
        found.append((path.name, category, description[:MAX_TEXT].strip()))
    queued = skipped = 0
    spath = _suggestions_path(data_dir)
    with _locked(data_dir):
        items = _read(spath, "suggestions")
        known = [i.get("text", "") for i in items] + [e.get("text", "") for e in entries(data_dir, GLOBAL)]
        for name, category, text in found:
            if any(_same(text, other) for other in known):
                skipped += 1
                continue
            stamp = _now()
            taken = _all_ids(data_dir) | {i.get("id") for i in items}
            items.append({"id": _new_id("s", taken), "category": category, "text": text, "strength": "lean",
                          "overrides": None, "created": stamp, "updated": stamp, "source": "memory-import",
                          "evidence": _evidence(name), "scope": GLOBAL, "status": "pending", "count": 1})
            known.append(text)
            queued += 1
        if queued:
            _write(spath, "suggestions", items)
    return queued, skipped


# ------------------------------------------------------------------ Resolve and digest

def _order(category: str) -> int:
    return CATEGORY_ORDER.index(category) if category in CATEGORY_ORDER else len(CATEGORY_ORDER)


def _resolve(data_dir: Path, project_key: str | None) -> tuple[list, bool]:
    base = entries(data_dir, GLOBAL)
    own = entries(data_dir, project_key) if project_key and _KEY.match(project_key) else []
    replaced = {e["overrides"] for e in own if e.get("overrides")}
    kept = [e for e in base if e.get("id") not in replaced]
    added = [e for e in own if e.get("text")]
    merged = [*kept, *added]
    merged.sort(key=lambda e: (_order(e.get("category", "")), e.get("category", ""), e.get("strength") != "rule"))
    applied = bool(replaced) or bool(added)
    return merged, applied


def resolve(data_dir: Path, project_key: str | None = None) -> list:
    """Global entries, minus those a project overrides or switches off, plus the project's own, in category order
    (ui, architecture, code-style, process, then others; rules before leans inside a category)."""
    return _resolve(data_dir, project_key)[0]


def label(category: str) -> str:
    return LABELS.get(category) or category.replace("-", " ").capitalize()


def digest(data_dir: Path, project_key: str | None, max_chars: int = 1500, suggest_from_session: bool = True) -> str:
    """The text a session starts with. Rules first, then the newest leans, within `max_chars`; says how many were
    left out. Empty string when there is nothing to say."""
    merged, applied = _resolve(data_dir, project_key)
    if not merged or max_chars <= 0:
        return ""
    ranked = sorted(merged, key=lambda e: e.get("created", ""), reverse=True)
    ranked.sort(key=lambda e: e.get("strength") != "rule")

    def render(count: int) -> str:
        chosen = ranked[:count]
        lines = ["Your user's flavor (how they like work done). Follow it unless they say otherwise this session."]
        for cat in dict.fromkeys(e.get("category", "") for e in merged):
            parts = [f"[{e.get('strength', 'lean')}] {e['text']}" for e in merged if e in chosen and e.get("category") == cat]
            if parts:
                lines.append(f"{label(cat)}: " + " · ".join(parts))
        tail = []
        if count < len(ranked):
            tail.append(f"({len(ranked) - count} more left out; run orchestra.py flavor list for all.)")
        if applied:
            tail.append("(Project overrides applied.)")
        if suggest_from_session:
            tail.append("If the user corrects you or states a lasting preference, record it: orchestra.py flavor "
                        "suggest --category <c> --text \"<one sentence>\" [--project]")
        if tail:
            lines.append(" ".join(tail))
        return "\n".join(lines)

    for count in range(len(ranked), -1, -1):
        text = render(count)
        if len(text) <= max_chars:
            return text
    return render(0)[:max_chars]
