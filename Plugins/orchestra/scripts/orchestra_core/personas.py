"""Persona plugins: finding them and reading their routines and implementation skills (docs/routines-design.md).

A persona is a plugin with a `persona.json`. Its own routines are `<plugin>/routines/<name>.toml` and the implementation skills
they name are `<plugin>/implementation-skills/<name>.md` (`build-skills/` is still read); Orchestra runs them as `<id>:<name>` for the personas switched on in
the setting `personas.enabled`. A persona is found as `packs.find_plugin` finds a plugin: beside Orchestra, else its
newest installed copy, never at a path a caller gives.

Standard library only. No model calls. Nothing here raises for a persona that is missing or unreadable: it is skipped.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import ledger, settings

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
NAME_RE = re.compile(r"[A-Za-z0-9_.-]+")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z-]{0,19}")  # an activity word
SETTING = "personas.enabled"


def persona_of(name: str) -> str | None:
    """The persona id of a routine name `<id>:<routine>`; None for a name without one."""
    pid, sep, rest = (name or "").partition(":")
    return pid if sep and ID_RE.fullmatch(pid) and NAME_RE.fullmatch(rest) else None


def _installed() -> dict:
    try:
        installed = json.loads((ledger.config_dir() / "plugins" / "installed_plugins.json").read_text())
    except (OSError, ValueError):
        return {}
    plugins = installed.get("plugins", installed) if isinstance(installed, dict) else {}
    return plugins if isinstance(plugins, dict) else {}


def _installed_roots(plugin: str | None = None) -> list[tuple[str, Path]]:
    """(plugin name, folder) of every installed copy that has a persona.json, newest first."""
    found = []
    for key, entries in _installed().items():
        name = str(key).partition("@")[0]
        if (plugin is not None and name != plugin) or not isinstance(entries, list):
            continue
        for e in entries:
            if isinstance(e, dict) and e.get("installPath"):
                root = Path(str(e["installPath"]))
                if (root / "persona.json").is_file():
                    found.append((str(e.get("lastUpdated", "")), name, root))
    return [(name, root) for _, name, root in sorted(found, key=lambda t: t[0], reverse=True)]


def find(pid: str) -> Path | None:
    """The folder of persona `pid`: the plugin beside Orchestra, else its newest installed copy; None if neither."""
    if not ID_RE.fullmatch(pid or ""):
        return None
    root = PLUGIN_ROOT.parent / pid
    if (root / "persona.json").is_file():
        return root.resolve()
    for _, root in _installed_roots(pid):
        return root.resolve()
    return None


def installed() -> list[str]:
    """The ids of every persona beside Orchestra or installed, sorted."""
    ids = {name for name, _ in _installed_roots()}
    try:
        for d in PLUGIN_ROOT.parent.iterdir():
            if (d / "persona.json").is_file():
                ids.add(d.name)
    except OSError:
        pass
    return sorted(i for i in ids if ID_RE.fullmatch(i) and find(i) is not None)


def enabled(project: Path | None, data_dir: Path) -> list[str]:
    """The personas switched on: the effective setting (yours, then the project's). A settings file with an error
    gives the default, so that a listing never breaks."""
    try:
        value = settings.load(data_dir, project)["values"][SETTING]
    except (settings.SettingsError, OSError, ValueError, KeyError):
        value = settings.load_defaults().get(SETTING, [])
    return list(dict.fromkeys(v for v in value if isinstance(v, str)))


def status(project: Path | None, data_dir: Path) -> list[tuple[str, bool]]:
    """(id, switched on) of every installed persona."""
    on = enabled(project, data_dir)
    return [(i, i in on) for i in installed()]


def files(pid: str, folder: str, suffix: str) -> dict[str, Path]:
    """The files `<persona>/<folder>/*<suffix>` by file stem; {} when the persona or its folder cannot be read.
    A stem with a ':' or other odd character is left out."""
    root = find(pid)
    if root is None:
        return {}
    try:
        return {f.stem: f for f in sorted((root / folder).glob(f"*{suffix}"))
                if f.is_file() and NAME_RE.fullmatch(f.stem)}
    except OSError:
        return {}


def title(pid: str) -> str:
    """A persona's title: `persona.json`'s `title` when it is a non-empty string, else its id with a capital first letter."""
    root = find(pid)
    if root is not None:
        try:
            given = json.loads((root / "persona.json").read_text()).get("title")
        except (OSError, ValueError, AttributeError):
            given = None
        if isinstance(given, str) and given.strip():
            return given.strip()
    return pid[:1].upper() + pid[1:]


def _meta(pid: str) -> dict:
    """A persona's `persona.json`; {} when there is none or it cannot be read."""
    root = find(pid)
    if root is None:
        return {}
    try:
        given = json.loads((root / "persona.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return given if isinstance(given, dict) else {}


def does_without(pid: str | None, other: str | None, project: Path | None, data_dir: Path) -> bool:
    """Whether `routines check` keeps quiet about what persona `pid` needs from `other`: `pid`'s `persona.json` lists
    `other` in `optional_personas`, and `other` is not installed or is switched off. For reporting only, never for
    what runs. A value that is not a list, or an item that is not `other`, names nothing."""
    if not (pid and other):
        return False
    named = _meta(pid).get("optional_personas")
    if not isinstance(named, list) or other not in named:
        return False
    return find(other) is None or other not in enabled(project, data_dir)


def words(pid: str) -> dict[str, str]:
    """The activity words a persona declares (`"activities": {"<name>": {"word": "..."}}`), by activity. An entry
    without a usable word is left out."""
    given = _meta(pid).get("activities")
    if not isinstance(given, dict):
        return {}
    return {name: entry["word"] for name, entry in given.items()
            if isinstance(entry, dict) and isinstance(entry.get("word"), str) and WORD_RE.fullmatch(entry["word"])}


def activity_names(pid: str) -> list[str]:
    """Every job and routine of a persona, each of which needs an activity word."""
    meta = _meta(pid)
    names = set(routine_files(pid))
    for key in ("jobs", "routines"):
        if isinstance(meta.get(key), dict):
            names.update(meta[key])
    return sorted(names)


def routine_files(pid: str) -> dict[str, Path]:
    return files(pid, "routines", ".toml")


def skill_files(pid: str) -> dict[str, Path]:
    return {**files(pid, "build-skills", ".md"), **files(pid, "implementation-skills", ".md")}  # build-skills: the old name


def aliases() -> tuple[dict[str, tuple[str, str]], list[str]]:
    """The routine aliases every installed persona declares in its `persona.json` (`"aliases": {"old": "new"}`, both
    `<persona>:<routine>`): old name -> (new name, the persona that declares it), and the problems found. An alias with
    a bad name, one that points at itself, or an old name two personas claim is a problem and is not in the table.
    A target that is itself an old name (a chain, or a loop) is a problem too, but the alias is still followed, once."""
    table: dict[str, tuple[str, str]] = {}
    claims: dict[str, list[str]] = {}
    problems: list[str] = []
    for pid in installed():
        root = find(pid)
        try:
            given = json.loads((root / "persona.json").read_text()).get("aliases") if root else None
        except (OSError, ValueError, AttributeError):
            given = None
        if given is None:
            continue
        if not isinstance(given, dict):
            problems.append(f"Persona {pid!r}: 'aliases' in its persona.json must be a table of old name to new name.")
            continue
        for old, new in given.items():
            if not (persona_of(old) and isinstance(new, str) and persona_of(new)):
                problems.append(f"Persona {pid!r}: alias {old!r} to {new!r} must be <persona>:<routine> to "
                                "<persona>:<routine>.")
            elif old == new:
                problems.append(f"Persona {pid!r}: alias {old!r} points at itself.")
            else:
                claims.setdefault(old, []).append(pid)
                table[old] = (new, pid)
    for old, who in claims.items():
        if len(who) > 1:
            problems.append(f"Alias {old!r} is claimed by more than one persona ({', '.join(sorted(who))}); "
                            "only one may rename it.")
            del table[old]
    for old, (new, pid) in sorted(table.items()):
        if new in table:
            kind = "a loop" if table[new][0] == old else "a chain"
            problems.append(f"Alias {old!r} to {new!r} (persona {pid!r}) is {kind}: {new!r} is itself renamed to "
                            f"{table[new][0]!r}. Point {old!r} at the final name.")
    return table, problems
