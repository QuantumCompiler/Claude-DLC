"""What the hub's drawn page shows for a plugin with no app of its own (docs/hub-design.md).

Read only: the installed plugin's own files, the Claude Code settings files and Orchestra's run records. Nothing here
raises for a file of a plugin that is missing or broken: that part is empty. Standard library only. No model calls.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from . import flavor, hub, ledger, packs, personas, views
from . import project_key as pkey  # a copy: Shared/projects/sync.py writes it
from .model_names import model_name  # a copy: Shared/models/sync.py writes it

RUNS_MAX = 200
# a model id carries a version, which keeps names such as "claude-code" out
MODEL_ID = re.compile(r"\bclaude-(?=[a-z-]*\d)[a-z0-9]+(?:-[a-z0-9]+)*(?:\[[a-z0-9]+\]|@\d{8}|-v\d+(?::\d+)?)?")


def _said(text) -> str:
    """Text for people: each model id in it by the model's name; '' for anything that is not text."""
    return MODEL_ID.sub(lambda m: model_name(m[0]), text) if isinstance(text, str) else ""


def _json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _files(root: Path, pattern: str) -> list[Path]:
    """The plugin's files of that pattern, never one a link leads out of its folder."""
    try:
        return [f for f in sorted(root.glob(pattern)) if f.is_file() and f.resolve().is_relative_to(root)]
    except OSError:
        return []


def _commands(pid: str, root: Path) -> list[dict]:
    """The commands a person can type: the plugin's skills and command files. A skill wins over a command file."""
    found: dict[str, str] = {}
    named = [(f.parent.name, f) for f in _files(root, "skills/*/SKILL.md")]
    named += [(f.stem, f) for f in _files(root, "commands/*.md")]
    seen = set()
    for name, file in named:
        if name in seen or not personas.NAME_RE.fullmatch(name):
            continue
        seen.add(name)
        try:
            front = flavor._front(file.read_text())[0]
        except (OSError, ValueError):
            continue
        if str(front.get("user-invocable", "")).lower() != "false":
            found[name] = _said(front.get("argument-hint"))
    return [{"name": f"/{pid}:{name}", "hint": hint} for name, hint in sorted(found.items())]


def _routines(pid: str, root: Path, persona: dict) -> list[dict]:
    """The routines persona.json names, then the plugin's routine files it does not name."""
    declared = persona.get("routines")
    found = {name: _said(text) for name, text in declared.items()} if isinstance(declared, dict) else {}
    for file in _files(root, "routines/*.toml"):
        if file.stem in found or not personas.NAME_RE.fullmatch(file.stem):
            continue
        try:
            found[file.stem] = _said(tomllib.loads(file.read_text()).get("description"))
        except (OSError, ValueError):  # TOMLDecodeError is a ValueError
            found[file.stem] = ""
    return [{"name": f"{pid}:{name}", "description": text} for name, text in found.items()]


def _plugin_on(keys: list[str], folder: Path | None) -> bool:
    """False when the settings switch every installed copy off: the user's, then the project's (later wins)."""
    files = [ledger.config_dir() / "settings.json"]
    if folder is not None:
        files += [folder / ".claude" / "settings.json", folder / ".claude" / "settings.local.json"]
    enabled: dict = {}
    for file in files:
        value = _json(file).get("enabledPlugins")
        if isinstance(value, dict):
            enabled.update(value)
    return any(enabled.get(key) is not False for key in keys)


def _folder(data_dir: Path, project: str | None) -> tuple[Path | None, str]:
    """The picked project's folder (None for an unknown key or no existing one) and its name ('' when unknown)."""
    if not project:
        return None, ""
    row = next((p for p in hub.projects(pkey.hub_root(data_dir)) if p["key"] == project), None)
    if row is None:
        return None, ""
    return next((Path(p) for p in row["paths"] if Path(p).is_dir()), None), str(row["name"])


def describe(data_dir: Path, pid: str, project: str | None = None) -> dict | None:
    """The page of the drawn plugin `pid`, for one project when its key is given; None when it has no drawn page."""
    app = next((a for a in hub.apps() if a["id"] == pid and a.get("page")), None)
    if app is None:
        return None
    root = app["root"]
    persona = _json(root / "persona.json")
    keys = sorted(k for k in packs._installed() if k.partition("@")[0] == pid)
    newest = packs._installed_entries(pid)
    marketplace = newest[0][0] if newest else keys[0].partition("@")[2]
    folder, _ = _folder(data_dir, project)
    commands = _commands(pid, root)
    names = [c["name"] for c in commands]
    verb = f"/{pid}:{persona.get('verb')}"
    version = _json(root / ".claude-plugin" / "plugin.json").get("version")
    return {
        "id": pid,
        "title": app["title"],
        "version": version if isinstance(version, str) else "",
        "plugin_on": _plugin_on(keys, folder),
        "routines_on": pid in personas.enabled(folder, data_dir),
        "enable": f"claude plugin enable {pid}@{marketplace}",
        "commands": commands,
        "start": verb if verb in names else (names[0] if names else ""),
        "routines": _routines(pid, root, persona),
        "runs": [r for r in views.list_runs(data_dir, project) if r["persona"] == pid][:RUNS_MAX],
    }
