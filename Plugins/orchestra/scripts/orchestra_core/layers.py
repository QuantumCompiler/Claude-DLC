"""The one rule for "global, then project": shared by settings (flat key/value) and Flavor (lists of entries).

    built-in default < global < project, the project overriding the global per field (per entry for lists),
    and every value remembers where it came from.

Standard library only. No model calls.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import project_key as _pk

_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def valid_key(key) -> bool:
    """A project key that is safe to use as a file name."""
    return isinstance(key, str) and bool(_KEY.match(key))


def project_key(folder: str | Path) -> str:
    """The project key of a folder (the same key the hub and Flavor use)."""
    return _pk.identify(str(folder))["key"]


def overlay_values(base: dict, layers: list, accept=None) -> tuple[dict, dict, list]:
    """Flat settings: apply each (label, scope, values, source_text) layer over `base`, later layers winning per key.

    `accept(scope, key, value, current)` may refuse a value (a project file loosening a gate); refused keys are
    returned in the third result. Returns (values, sources, refused); sources start as "default".
    """
    values = dict(base)
    sources = {key: "default" for key in values}
    refused: list = []
    for scope, items, source in layers:
        for key, value in items.items():
            if accept is not None and not accept(scope, key, value, values):
                refused.append(key)
                continue
            values[key] = value
            sources[key] = source
    return values, sources, refused


def overlay_entries(global_entries: list, project_entries: list) -> tuple[list, bool]:
    """Entry lists: the global entries, minus those a project entry `overrides` (by id) or switches off (empty
    text), plus the project's own non-empty entries. Returns (merged, applied)."""
    replaced = {e["overrides"] for e in project_entries if e.get("overrides")}
    kept = [e for e in global_entries if e.get("id") not in replaced]
    added = [e for e in project_entries if e.get("text")]
    return [*kept, *added], bool(replaced) or bool(added)
