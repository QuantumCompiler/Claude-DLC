"""The person's answer to a proposed model: approve it, say "not now", or go back one step.

The state stays in <data>/models.json (`approved`, `previous`, `dismissed`), written only through models.update, and
every other key is kept. Nothing here is called without the person's yes: the app's buttons, the command in their own
terminal, or a tool call the gates let through after their yes (gates.py).

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import discovery, models, routines, runner
from . import settings as cfg
from .model_names import model_name  # a copy: Shared/models/sync.py writes it

VERSION_TIMEOUT_S = 10
FORCE = "CLAUDE_CODE_SUBAGENT_MODEL_FORCE"
_VERSION = re.compile(r"\d+\.\d+\.\d+")
_ALIASES = {f"ANTHROPIC_DEFAULT_{f.upper()}_MODEL": f for f in models.FAMILIES}


class Refused(Exception):
    """Nothing was changed. The message is one plain line saying why."""


# ---------------------------------------------------------------- the installed Claude Code


def installed_version(environ, run=None) -> str | None:
    """The oldest version among the Claude Code running the app (CLAUDE_CODE_EXECPATH) and the one headless stages
    start, or None when neither can be read."""
    run = run or subprocess.run
    read = []
    for path in dict.fromkeys(p for p in (environ.get("CLAUDE_CODE_EXECPATH"), runner.claude_bin()) if p):
        if not os.path.isfile(path):
            continue
        try:
            done = run([path, "--version"], capture_output=True, text=True, timeout=VERSION_TIMEOUT_S,
                       stdin=subprocess.DEVNULL)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        found = _VERSION.search(done.stdout or "") if done.returncode == 0 else None
        if found:
            read.append(found[0])
    return min(read, key=_numbers, default=None)


def _numbers(version: str) -> tuple:
    return tuple(int(n) for n in version.split("."))


def compare(needed: str | None, installed: str | None) -> dict:
    """{needed, installed, ok}. needed None: the pages name no minimum. ok None: it could not be checked."""
    if needed is None:
        ok = True
    elif installed is None or not _VERSION.fullmatch(needed):
        ok = None
    else:
        ok = _numbers(installed) >= _numbers(needed)
    return {"needed": needed, "installed": installed, "ok": ok}


# ---------------------------------------------------------------- what approving does not move


def _object(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _full_id(value) -> bool:
    return isinstance(value, str) and models.version_of(value) is not None


def pins(data_dir, project_dir, environ) -> list:
    """[{where, model, name}] of the exact models written somewhere: approving a model moves none of them. A file that
    cannot be read is skipped."""
    out = []

    def add(where: str, model: str) -> None:
        out.append({"where": where, "model": model, "name": model_name(model)})

    files = [("your settings", Path(data_dir) / cfg.USER_SETTINGS_NAME)]
    if project_dir:
        files.append(("this project's settings", Path(project_dir) / cfg.PROJECT_SETTINGS_REL))
    for whose, path in files:
        for key, value in _object(path).items():
            if key.endswith("_model") and _full_id(value):
                add(f"{key} in {whose}", value)
    try:
        found = routines.routine_files(Path(project_dir) if project_dir else None, Path(data_dir))
    except Exception:  # a list of pins never stops the models from being shown
        found = {}
    for name, (path, _source) in sorted(found.items()):
        try:
            routine = routines.parse_routine(path.read_text(), path)
        except Exception:
            continue
        if routine["kind"] == "conduct" and _full_id(routine.get("conductor_model")):
            add(f"conductor_model in the routine {name}", routine["conductor_model"])
    for variable in (*_ALIASES, FORCE):
        if environ.get(variable):
            add(variable, environ[variable])
    return out


def pins_for(found: list, family: str) -> list:
    """The pins that belong beside a proposal of this family; a model forced on every subagent belongs beside all."""
    return [p for p in found
            if p["where"] == FORCE or (_ALIASES.get(p["where"]) or models.family_of(p["model"])) == family]


# ---------------------------------------------------------------- the answers


def _readable(data_dir) -> None:
    data, wrong = models.read(data_dir)
    if data is None:
        raise Refused(f"models.json {wrong}: nothing was changed.")


def _proposal(data_dir, family: str, model_id: str) -> dict:
    """The current proposal of the family, which must be of exactly this model."""
    if family not in models.FAMILIES:
        raise Refused(f"There is no model family {family!r}: use {', '.join(models.FAMILIES)}.")
    _readable(data_dir)
    found = next((p for p in discovery.proposals(data_dir) if p["family"] == family), None)
    if found is None:
        raise Refused(f"No newer {family} model is proposed now: nothing was changed.")
    if found["proposed"] != model_id:
        raise Refused(f"{model_id!r} is not the {family} model proposed now ({found['proposed']}): nothing was changed.")
    return found


def _write(data_dir, change, refusal: str) -> None:
    try:
        written = models.update(data_dir, change)
    except OSError as exc:
        raise Refused(f"models.json could not be written ({type(exc).__name__}): nothing was changed.") from None
    if not written:
        raise Refused(refusal)
    models.approved(data_dir)  # the hub copy the other plugins read follows


def approve(data_dir, project_dir, family: str, model_id: str, environ, run=None) -> dict:
    """Makes the proposed model the approved one of its family, and keeps a way back. Returns the proposal. Raises
    Refused. project_dir is where the person said it from; the approval is theirs, for every project."""
    proposal = _proposal(data_dir, family, model_id)
    version = compare(proposal["min_claude"], installed_version(environ, run))
    if version["ok"] is False:
        raise Refused(f"Claude Code {version['installed']} is too old for this model: update to {version['needed']} or "
                      "later first. Nothing was changed.")

    def change(data: dict) -> dict | None:
        held = data.get("approved", {})
        if held.get(family) != proposal["current"]:
            return None
        previous = {**models.records(data, "previous"), family: {"model": held[family], "at": time.time()}}
        dismissed = {f: r for f, r in models.records(data, "dismissed").items() if f != family}
        return {**data, "approved": {**held, family: model_id}, "previous": previous, "dismissed": dismissed}

    _write(data_dir, change, f"The {family} model changed in the meantime: nothing was changed.")
    return proposal


def dismiss(data_dir, family: str, model_id: str) -> dict:
    """"Not now": the proposal is not offered again until its model, a price or its minimum version changes. Returns
    the proposal. Raises Refused."""
    proposal = _proposal(data_dir, family, model_id)

    def change(data: dict) -> dict:
        record = {"model": model_id, "signature": proposal["signature"]}
        return {**data, "dismissed": {**models.records(data, "dismissed"), family: record}}

    _write(data_dir, change, "models.json could not be read: nothing was changed.")
    return proposal


def undo(data_dir, family: str) -> str:
    """Puts back the family's model from before the last approval, one step. Returns its id. Raises Refused."""
    if family not in models.FAMILIES:
        raise Refused(f"There is no model family {family!r}: use {', '.join(models.FAMILIES)}.")
    _readable(data_dir)
    back = []

    def change(data: dict) -> dict | None:
        previous = models.records(data, "previous")
        model = previous.pop(family, {}).get("model")
        if not isinstance(model, str) or not model:
            return None
        back.append(model)
        return {**data, "approved": {**data.get("approved", {}), family: model}, "previous": previous}

    _write(data_dir, change, f"There is nothing to undo for {family}.")
    return back[0]
