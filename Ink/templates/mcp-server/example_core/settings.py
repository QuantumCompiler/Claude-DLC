"""Settings: built-in default < global < project, the later layer winning per key, every value remembering its source.

The same rule as Orchestra's `orchestra_core/layers.py`. Files: `config/settings.default.json` (shipped),
`$EXAMPLE_HOME/settings.json` (global, default `~/.example/settings.json`), `<project>/.example/settings.json`.
A key the default does not name is ignored, so a typo cannot silently do nothing.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_FILE = Path(__file__).resolve().parent.parent / 'config' / 'settings.default.json'


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def global_file() -> Path:
    return Path(os.environ.get('EXAMPLE_HOME') or Path.home() / '.example') / 'settings.json'


def load(project: str | Path | None = None, default_file: Path = DEFAULT_FILE) -> tuple[dict, dict]:
    """(values, sources): sources maps each key to 'default', 'global' or 'project'."""
    values = _read(default_file)
    sources = {key: 'default' for key in values}
    layers = [('global', global_file())]
    if project is not None:
        layers.append(('project', Path(project) / '.example' / 'settings.json'))
    for label, path in layers:
        for key, value in _read(path).items():
            if key in values:
                values[key] = value
                sources[key] = label
    return values, sources
