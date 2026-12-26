"""Stage packs: what the playbook's stages are told, and by which agents (docs/job-packs-design.md; step B1).

The playbook (playbook.py) decides which stage runs and fills the slots; the persona that owns the job supplies
the agent of each role, the prompt templates and the words used when a rules file gives none. A stage pack is
`<plugin>/packs/<job>.json`, named by the plugin's persona.json, like a job pack with steps."""
from __future__ import annotations

import json
import string
from pathlib import Path

from . import packs, personas

ROLES = ("inventory", "draft", "step_up", "review")
DEFAULT = {"build": "foundry:implement", "port": "foundry:port"}
NEEDS = ("Implementations and ports need the Foundry plugin, which holds their agents and prompts: install it "
         "(`claude plugin install foundry@foundry-local`, or scripts/install.sh --plugins).")


class StageError(Exception):
    pass


def load(pack: str) -> dict:
    """{'name', 'agents': {role: 'plugin:agent'}, 'prompts': folder, 'defaults', 'max_usd'} of `<plugin>:<job>`.
    `max_usd` is the pack's own dollar cap for a run, as text, or None."""
    plugin, _, job = pack.partition(":")
    if not packs.NAME.match(plugin) or not packs.NAME.match(job):
        raise StageError(f"{pack!r} is not a pack name: it is <plugin>:<job>.")
    try:
        root = packs.find_plugin(plugin)["root"]
    except packs.PackError:
        raise StageError(NEEDS if plugin == "foundry" else f"The plugin {plugin} is not installed.") from None
    try:
        path = (root / json.loads((root / "persona.json").read_text())["jobs"][job]).resolve()
        raw = json.loads(path.read_text())
        agents = {role: f"{plugin}:{raw['agents'][role]}" for role in ROLES}
        prompts = (root / raw["prompts"]).resolve()
        cap = raw.get("max_usd")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise StageError(f"{pack} cannot be read as a stage pack ({type(exc).__name__}: {exc}).") from None
    if not (path.is_relative_to(root) and prompts.is_relative_to(root) and prompts.is_dir()):
        raise StageError(f"{pack}'s files must be inside the plugin's folder.")
    if cap is not None and (isinstance(cap, bool) or not isinstance(cap, (int, float)) or not 0 < cap < float("inf")):
        raise StageError(f"{pack}: max_usd must be a number above zero.")
    return {"name": pack, "agents": agents, "prompts": str(prompts), "defaults": dict(raw.get("defaults") or {}),
            "max_usd": None if cap is None else str(cap)}


def installed() -> list[dict]:
    """The packs that can be loaded: the default ones and every stage pack of every installed persona (each entry of
    its persona.json's `jobs` whose file loads as a stage pack; a job pack with `steps` is not one). This is what the
    hooks guard. A persona that cannot be read is skipped."""
    names = list(DEFAULT.values())
    for pid in personas.installed():
        root = personas.find(pid)
        try:
            jobs = json.loads((root / "persona.json").read_text())["jobs"]
            names += [f"{pid}:{job}" for job in jobs]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    out, seen = [], set()
    for pack in names:
        if pack in seen:
            continue
        seen.add(pack)
        try:
            out.append(load(pack))
        except StageError:
            continue
    return out


def fill(stage: dict, template: str, **slots) -> str:
    try:
        text = (Path(stage["prompts"]) / f"{template}.md").read_text()
    except OSError as exc:
        raise StageError(f"The prompt template {template} of {stage['name']} cannot be read: {exc}") from None
    try:
        return string.Template(text.removesuffix("\n")).substitute(slots)
    except (KeyError, ValueError) as exc:
        raise StageError(f"The prompt template {template} of {stage['name']} has an unknown slot: {exc}") from None
