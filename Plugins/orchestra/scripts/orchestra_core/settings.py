"""Orchestra settings: defaults, overrides and the A/B switch.

Resolution order, later wins:
  1. config/settings.default.json in the plugin (every setting, with its default)
  2. <data folder>/settings.json              (user-wide overrides)
  3. <project>/.claude/orchestra.json         (per-project overrides)
  4. ORCHESTRA=on|off in the environment      ('enabled' only, one session)

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
DEFAULTS_FILE = PLUGIN_ROOT / "config" / "settings.default.json"
MANIFEST_FILE = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"

USER_SETTINGS_NAME = "settings.json"
PROJECT_SETTINGS_REL = Path(".claude") / "orchestra.json"

_ON = {"1", "on", "true", "yes"}
_OFF = {"0", "off", "false", "no"}

# Settings shown but not saved from /orchestra:settings: they only describe what an agent file pins.
READONLY = {"playbook.inventory_model", "playbook.draft_model"}


class SettingsError(Exception):
    """A settings file is damaged or names a setting that does not exist."""


def plugin_version() -> str:
    return json.loads(MANIFEST_FILE.read_text())["version"]


def load_defaults() -> dict:
    data = json.loads(DEFAULTS_FILE.read_text())
    return {key: spec["default"] for key, spec in data["settings"].items()}


# Whole-number settings where 0 would make no sense (a flow could never start or never run a step).
AT_LEAST_ONE = {"flows.max_depth", "flows.max_steps", "flows.budget_usd"}


# Text settings that take one of a few words.
CHOICES = {
    "display.unit": ("api", "usage"),
    "display.period": ("year", "month", "day", "hour", "run"),
}


def kind(default) -> str:
    """bool, int, list (of text) or str: a setting's type, read from its default."""
    if isinstance(default, bool):
        return "bool"
    if isinstance(default, int):
        return "int"
    if isinstance(default, list):
        return "list"
    return "str"


def _check_type(key: str, value, default, where: str) -> None:
    want = kind(default)
    ok = {
        "bool": isinstance(value, bool),
        "int": isinstance(value, int) and not isinstance(value, bool) and value >= 0,
        "list": isinstance(value, list) and all(isinstance(v, str) for v in value),
        "str": isinstance(value, str) and value.strip() != "",
    }[want]
    least = 1 if key in AT_LEAST_ONE else 0
    if ok and want == "int" and value < least:
        ok = False
    if ok and key in CHOICES and value not in CHOICES[key]:
        raise SettingsError(f"{where}: {key} must be {' or '.join(CHOICES[key])}, not {json.dumps(value)}")
    if not ok:
        wanted = {"bool": "true or false", "int": f"a whole number, {least} or more",
                  "list": "a list of text", "str": "non-empty text"}[want]
        raise SettingsError(f"{where}: {key} must be {wanted}, not {json.dumps(value)}")


def parse_value(key: str, text: str):
    """A value typed into /orchestra:settings, as the setting's own type. Raises SettingsError."""
    defaults = load_defaults()
    if key not in defaults:
        raise SettingsError(f"{key} is not an Orchestra setting")
    want = kind(defaults[key])
    raw = text.strip()
    if want == "bool":
        if raw.lower() not in _ON | _OFF:
            raise SettingsError(f"{key} must be on or off, not {text!r}")
        return raw.lower() in _ON
    if want == "int":
        least = 1 if key in AT_LEAST_ONE else 0
        if not raw.isdigit() or int(raw) < least:
            raise SettingsError(f"{key} must be a whole number, {least} or more, not {text!r}")
        return int(raw)
    if want == "list":
        return [part.strip() for part in raw.split(",") if part.strip()]
    if not raw:
        raise SettingsError(f"{key} cannot be empty")
    if key in CHOICES and raw not in CHOICES[key]:
        raise SettingsError(f"{key} must be {' or '.join(CHOICES[key])}, not {text!r}")
    return raw


def _load_overrides(path: Path, known: dict) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise SettingsError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SettingsError(f"{path} must hold a JSON object of setting: value pairs")
    unknown = sorted(k for k in data if k not in known)
    if unknown:
        raise SettingsError(f"{path} names unknown settings: {', '.join(unknown)}")
    for key, value in data.items():
        _check_type(key, value, known[key], str(path))
    return data


def resolve_data_dir(explicit: str | None = None) -> Path:
    """The plugin's data folder, as Claude Code provides it (CLAUDE_PLUGIN_DATA)."""
    value = explicit or os.environ.get("CLAUDE_PLUGIN_DATA")
    if not value:
        raise SettingsError(
            "No data folder: Claude Code did not provide CLAUDE_PLUGIN_DATA and no --data was given."
        )
    path = Path(value).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(data_dir: Path, project_dir: Path | None = None, environ=None) -> dict:
    """Return the effective settings plus where 'enabled' came from."""
    environ = os.environ if environ is None else environ
    settings = load_defaults()
    sources = {key: "default" for key in settings}

    layers = [("user", data_dir / USER_SETTINGS_NAME)]
    if project_dir is not None:
        layers.append(("project", project_dir / PROJECT_SETTINGS_REL))
    for label, path in layers:
        for key, value in _load_overrides(path, settings).items():
            settings[key] = value
            sources[key] = f"{label} ({path})"

    switch = environ.get("ORCHESTRA", "").strip().lower()
    if switch in _ON | _OFF:
        settings["enabled"] = switch in _ON
        sources["enabled"] = f"environment (ORCHESTRA={switch})"
    elif switch:
        raise SettingsError(f"ORCHESTRA={switch!r} is not understood; use on or off")

    return {"values": settings, "sources": sources}


def _scope_path(data_dir: Path, project_dir: Path | None, scope: str) -> Path:
    if scope == "user":
        return data_dir / USER_SETTINGS_NAME
    if scope == "project":
        if project_dir is None:
            raise SettingsError("no project folder to save project settings in")
        return project_dir / PROJECT_SETTINGS_REL
    raise SettingsError(f"scope must be user or project, not {scope!r}")


def describe(data_dir: Path, project_dir: Path | None = None, environ=None) -> dict:
    """Every setting with its value in force, default, source, each scope's override and its comment."""
    environ = os.environ if environ is None else environ
    loaded = load(data_dir, project_dir, environ)
    spec = json.loads(DEFAULTS_FILE.read_text())["settings"]
    defaults = load_defaults()
    user = _load_overrides(data_dir / USER_SETTINGS_NAME, defaults)
    project = _load_overrides(project_dir / PROJECT_SETTINGS_REL, defaults) if project_dir else {}
    switch = environ.get("ORCHESTRA", "").strip().lower()
    rows = [{
        "key": key,
        "kind": kind(entry["default"]),
        "value": loaded["values"][key],
        "default": entry["default"],
        "source": loaded["sources"][key],
        "user": user.get(key),
        "project": project.get(key),
        "readonly": key in READONLY,
        "comment": entry["comment"],
        **({"choices": list(CHOICES[key])} if key in CHOICES else {}),
    } for key, entry in spec.items()]
    return {
        "scopes": {"user": str(data_dir / USER_SETTINGS_NAME),
                   "project": str(project_dir / PROJECT_SETTINGS_REL) if project_dir else None},
        "environment": f"ORCHESTRA={switch}" if switch else None,
        "settings": rows,
    }


def save(data_dir: Path, project_dir: Path | None, scope: str, values: dict, resets: list) -> Path:
    """Write typed values into one scope's file and drop the reset keys, all or nothing."""
    path = _scope_path(data_dir, project_dir, scope)
    defaults = load_defaults()
    current = _load_overrides(path, defaults)
    for key in [*values, *resets]:
        if key not in defaults:
            raise SettingsError(f"{key} is not an Orchestra setting")
        if key in READONLY:
            raise SettingsError(f"{key} is informational: change the model in the agent's file instead")
    parsed = {key: parse_value(key, text) for key, text in values.items()}
    for key in resets:
        current.pop(key, None)
    current.update(parsed)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(current, indent=2) + "\n")
    tmp.replace(path)
    return path
