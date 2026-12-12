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


class SettingsError(Exception):
    """A settings file is damaged or names a setting that does not exist."""


def plugin_version() -> str:
    return json.loads(MANIFEST_FILE.read_text())["version"]


def load_defaults() -> dict:
    data = json.loads(DEFAULTS_FILE.read_text())
    return {key: spec["default"] for key, spec in data["settings"].items()}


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
