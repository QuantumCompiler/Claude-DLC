"""Which model id each family means, and which model an agent of these plugins runs on.

Agent files, packs and defaults name a family (haiku, sonnet, opus, fable). The approved id of each family is kept in
<data>/models.json, seeded once from config/models.json, so a plugin update that changes the shipped value moves
nobody. An exact id written by a user or a project is a pin and is never moved.

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

from . import project_key as pkey  # a copy: Shared/projects/sync.py writes it

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SHIPPED_FILE = PLUGIN_ROOT / "config" / "models.json"
FILE_NAME = "models.json"

FAMILIES = ("haiku", "sonnet", "opus", "fable")
PLUGINS = ("orchestra", "foundry", "charter", "atelier", "compass")
# The agents whose model a setting chooses, in place of their file's.
SETTING_OF = {"foundry:digest": "digest.reader_model", "foundry:digest-deep": "digest.step_up_model"}

_FAMILY = re.compile(r"(haiku|sonnet|opus|fable)(\[1m\])?")
_AGENT_NAME = re.compile(r"[A-Za-z0-9_-]+")


class ModelError(Exception):
    """An agent of these plugins whose file cannot be read, so the model it should run is not known."""


def shipped() -> dict:
    """{family: id} as this version of the plugin ships it."""
    return dict(json.loads(SHIPPED_FILE.read_text())["families"])


def _write_json(path: Path, value: dict) -> None:
    """Atomically; raises OSError."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps(value, indent=2) + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read(path: Path) -> tuple[dict | None, str | None]:
    """(the file's object, None), ({}, None) when there is no file, or (None, what is wrong)."""
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError) as exc:
        return None, f"cannot be read ({type(exc).__name__})"
    if not isinstance(data, dict):
        return None, "does not hold a JSON object"
    held = data.get("approved", {})
    if not isinstance(held, dict) or any(f in held and not (isinstance(held[f], str) and held[f]) for f in FAMILIES):
        return None, "has an 'approved' that is not {family: model id}"
    return data, None


def approved(data_dir: Path | str | None, problems: list | None = None) -> dict:
    """{family: approved id}, from <data>/models.json. A missing file or family is seeded from the shipped values and
    written, keeping the file's other keys. A broken file is left as it is: the shipped values are used, and what is
    wrong is added to `problems` (else printed to stderr). With no data folder: the shipped values, nothing written."""
    values = shipped()
    if not data_dir:
        return values
    path = Path(data_dir) / FILE_NAME
    data, wrong = _read(path)
    if data is None:
        text = f"{path} {wrong}: the models this version ships are used until it is fixed."
        if problems is None:
            print(f"orchestra: {text}", file=sys.stderr)
        else:
            problems.append(text)
    else:
        held = data.get("approved", {})
        values = {f: held.get(f) or values[f] for f in FAMILIES}
        if any(f not in held for f in FAMILIES):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                _write_json(path, {**data, "approved": {**held, **values}})
            except OSError:
                pass
    _copy_to_hub(data_dir, values)
    return values


def _copy_to_hub(data_dir, values: dict) -> None:
    """<hub>/models.json, for other plugins to read. Written only when it changed; never fails."""
    try:
        hub = pkey.hub_root(data_dir)
        if hub is None:
            return
        path, want = Path(hub) / FILE_NAME, {"approved": values}
        try:
            if json.loads(path.read_text()) == want:
                return
        except (OSError, ValueError):
            pass
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _write_json(path, want)
    except Exception:
        pass


def resolve(value, data_dir: Path | str | None, environ):
    """A family name (with an optional [1m], kept) as its approved id. Left as it is: anything else; the alias the
    person maps themselves (ANTHROPIC_DEFAULT_<FAMILY>_MODEL); and any value while CLAUDE_CODE_SUBAGENT_MODEL_FORCE
    is set."""
    m = _FAMILY.fullmatch(value) if isinstance(value, str) else None
    if not m or environ.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE") \
            or environ.get(f"ANTHROPIC_DEFAULT_{m[1].upper()}_MODEL"):
        return value
    return approved(data_dir)[m[1]] + (m[2] or "")


def _file_model(plugin: str, name: str) -> str | None:
    """The `model:` of <plugin>/agents/<name>.md, or None when it names none. Raises ModelError when the file cannot
    be found or read."""
    from . import packs  # here: packs imports this module

    try:
        root = PLUGIN_ROOT if plugin == "orchestra" else packs.find_plugin(plugin)["root"]
        text = (root / "agents" / f"{name}.md").read_text()
    except (packs.PackError, OSError) as exc:
        raise ModelError(f"cannot read the agent file of {plugin}:{name}: {exc}") from None
    front = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    found = re.search(r"^model:\s*(\S+)\s*$", front[1], re.MULTILINE) if front else None
    return found[1] if found else None


def _setting(key: str, data_dir, project_dir, environ) -> str:
    from . import settings as cfg

    if not data_dir:
        return cfg.load_defaults()[key]
    return cfg.load(Path(data_dir), Path(project_dir) if project_dir else None, environ)["values"][key]


def for_agent(agent_type: str, call_model: str | None, data_dir: Path | str | None,
              project_dir: Path | str | None, environ) -> dict:
    """{'model', 'wanted', 'pinned'} of an agent 'plugin:name' of these plugins. `wanted` is what was asked: the
    call's own model, else Digest's setting for its readers, else the agent file's. `model` is the id to run it on,
    None when nothing is to be changed (inherit, another plugin's agent, or the environment decides). `pinned` says
    that `wanted` is an exact id."""
    plugin, _, name = (agent_type or "").partition(":")
    if plugin not in PLUGINS or not _AGENT_NAME.fullmatch(name):
        return {"model": None, "wanted": None, "pinned": False}
    wanted = call_model
    if not wanted and agent_type in SETTING_OF:
        wanted = _setting(SETTING_OF[agent_type], data_dir, project_dir, environ)
    wanted = wanted or _file_model(plugin, name)
    if not wanted or wanted == "inherit":
        return {"model": None, "wanted": wanted, "pinned": False}
    model = resolve(wanted, data_dir, environ)
    if environ.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE") or _FAMILY.fullmatch(model):
        model = None
    return {"model": model, "wanted": wanted, "pinned": not _FAMILY.fullmatch(wanted)}


def _bare(value: str) -> str:
    """An id without a provider's prefix, a date, a version or a context suffix."""
    found = re.search(r"claude-[a-z0-9-]+", value)
    value = found[0] if found else value.partition("[")[0]
    return re.sub(r"(-v\d+|-\d{8}|-latest)+$", "", value)


def same(wanted: str, ran: str) -> bool:
    """Whether `ran` is the model `wanted`. A dated id of it counts; when only a family is known, families are
    compared."""
    w, r = _bare(wanted), _bare(ran)
    if w in FAMILIES or r in FAMILIES:
        return family_of(w) == family_of(r)
    return w == r


def family_of(value: str) -> str | None:
    found = re.search(r"haiku|sonnet|opus|fable", value or "")
    return found[0] if found else None
