"""Implementation routines and implementation skills (docs/routines-design.md).

An implementation skill is a Markdown file: front matter (name, applies, when) and the sections it adds to an implementation's rules
(## Rules, ## Files, ## Inventory, ## Review). A routine is a TOML file naming its skills and how the implementation runs;
a routine of kind "conduct" describes a conductor instead, and one of kind "flow" lists ordered steps that a detached
process runs one after another (flows.py). A project's own files, in <project>/.claude/orchestra/, win over yours, in
the data folder, of the same name.

Standard library only. No model calls: a skill's `when` globs decide whether it joins an implementation.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import tomllib
from pathlib import Path

from . import drafter, personas

PROJECT_DIR = Path(".claude") / "orchestra"
SKILL_SECTIONS = {"rules": "draft", "files": "files", "inventory": "inventory", "review": "review"}
NAME_RE = re.compile(r"[A-Za-z0-9_.-]+")

BUILD_KEYS = {"name": str, "kind": str, "description": str, "skills": list, "check": list, "check_timeout": int,
              "max_rounds": int, "review_gate": str, "notes": str, "files": list, "inventory": str, "review": str,
              "job_drop_sections": list, "pack": str, "owns": str, "gate_fix_levels": list, "review_required": bool}
CONDUCT_KEYS = {"name": str, "kind": str, "description": str, "unit": str, "persona": str, "title_pattern": str,
                "unit_skill": str,
                "build_routine": str, "implementation_routine": str, "keep_finished": bool, "conductor_does_no_work": bool,
                "merge_without_asking": bool, "start_next_without_asking": bool, "conductor_model": str,
                "verify": list, "verify_no_checks": str, "units": list, "standing": list,
                "branch_rule": str}
# The keys of one table in a conduct routine's [[units]] and [[standing]] lists, and which of them are required.
UNIT_KEYS = {"name": True, "folder": False, "title": False, "persona": False, "build_routine": False, "implementation_routine": False}
STANDING_KEYS = {"name": True, "covers": True}
# A flow routine: its own keys, and the keys of one [[step]] table.
FLOW_KEYS = ("name", "kind", "description", "budget_usd", "owns", "gate_fix_levels", "review_required", "step")
STEP_KEYS = ("id", "run", "else_run", "agent", "check", "ask", "options", "options_from", "needs", "for_each", "input",
             "tier", "on_fail", "check_timeout", "pack", "unless", "optional", "items")
STEP_DOES = ("run", "agent", "check", "ask", "pack")
STEP_ID_RE = re.compile(r"[A-Za-z0-9_-]+")
FOR_EACH_RE = re.compile(r"([A-Za-z0-9_-]+)\.outputs")


class RoutineError(Exception):
    pass


# ------------------------------------------------------------------ where they live


def superprojects(project: Path) -> list[Path]:
    """The git superprojects of a submodule, the nearest first (several for nested submodules); none when it is not one."""
    out: list[Path] = []
    here = project
    for _ in range(8):  # nested submodules; the bound only guards against a loop
        try:
            r = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-superproject-working-tree"],
                               capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            break
        top = r.stdout.strip() if r.returncode == 0 else ""
        if not top or Path(top) in out:
            break
        here = Path(top)
        out.append(here)
    return out


def dirs(kind: str, project: Path | None, data_dir: Path) -> list[tuple[Path, str]]:
    """Folders holding routines or skills, the winning one first: the project's, its superprojects', then yours."""
    out = []
    if project is not None:
        out.append((project / PROJECT_DIR / kind, "project"))
        out += [(s / PROJECT_DIR / kind, "superproject") for s in superprojects(project)]
    out.append((data_dir / kind, "yours"))
    return out


def _files(kind: str, suffix: str, project: Path | None, data_dir: Path) -> dict[str, tuple[Path, str]]:
    found: dict[str, tuple[Path, str]] = {}
    for d, source in reversed(dirs(kind, project, data_dir)):  # the project's last, so it wins
        if d.is_dir():
            for f in sorted(d.glob(f"*{suffix}")):
                if ":" not in f.stem:  # a name with ':' is a persona's alone (<id>:<routine>)
                    found[f.stem] = (f, source)
    return found


# ------------------------------------------------------------------ skills


def parse_skill(text: str, path: Path | None = None) -> dict:
    where = f" ({path})" if path else ""
    m = re.match(r"---\n(.*?)\n---\n?(.*)\Z", text, re.S)
    if not m:
        raise RoutineError(f"An implementation skill starts with front matter between '---' lines{where}.")
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if line.strip() and ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    name = meta.get("name") or (path.stem if path else "")
    if not NAME_RE.fullmatch(name or ""):
        raise RoutineError(f"An implementation skill needs a name of letters, digits, '-', '_' or '.'{where}.")
    skill = {"name": name, "applies": meta.get("applies", ""), "when": _when(meta.get("when", ""), where),
             "title": "", "path": str(path) if path else None}
    sections: dict[str, list[str]] = {}
    current = None
    for line in m.group(2).splitlines():
        if line.startswith("# ") and not skill["title"]:
            skill["title"] = line[2:].strip()
            continue
        if line.startswith("## "):
            head = line[3:].strip().lower()
            if head == "check":
                raise RoutineError(f"Implementation skill {name!r} has a '## Check': the check is the routine's alone{where}.")
            current = SKILL_SECTIONS.get(head)
            if current is None:
                raise RoutineError(f"Unknown section '## {line[3:].strip()}' in implementation skill {name!r}{where}. "
                                   "Known: ## Rules, ## Files, ## Inventory, ## Review.")
            sections[current] = []
            continue
        if current:
            sections[current].append(line)
    for k in SKILL_SECTIONS.values():
        skill[k] = "\n".join(sections.get(k, [])).strip()
    if not any(skill[k] for k in SKILL_SECTIONS.values()):
        raise RoutineError(f"Implementation skill {name!r} adds nothing: give it ## Rules, ## Files, ## Inventory or ## Review{where}.")
    return skill


def _when(raw: str, where: str) -> list[str]:
    if not raw:
        return []
    if raw.startswith("["):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            raise RoutineError(f"'when' must be a list such as [\"lib/**\"]{where}.") from None
    else:
        value = [p.strip() for p in raw.split(",")]
    if not isinstance(value, list) or not all(isinstance(p, str) and p.strip() for p in value):
        raise RoutineError(f"'when' must be a list of path globs{where}.")
    for p in value:
        if p.startswith("/") or ".." in p.split("/"):
            raise RoutineError(f"'when' glob {p!r} must be relative to the repository{where}.")
    return [p.strip() for p in value]


def skills(project: Path | None, data_dir: Path, persona: str | None = None) -> dict[str, dict]:
    """The implementation skills a routine can name. With `persona` (the id in a routine's `<id>:<name>`), that persona's
    `implementation-skills/` (or `build-skills/`) come last in the order: the project's, its superprojects', yours, then the persona's."""
    out = {}
    for f in (personas.skill_files(persona).values() if persona else []):
        s = parse_skill(_text(f), f)
        s["source"] = persona
        out[s["name"]] = s
    for name, (f, source) in _files("skills", ".md", project, data_dir).items():
        s = parse_skill(_text(f), f)
        s["source"] = source
        out[s["name"]] = s
    return out


def glob_regex(pattern: str) -> re.Pattern:
    """A path glob: '**' any folders, '*' and '?' within one name. A plain folder matches what is under it."""
    p = pattern.strip().rstrip("/")
    out, i = "", 0
    while i < len(p):
        if p.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif p.startswith("**", i):
            out, i = out + ".*", i + 2
        elif p[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif p[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(p[i]), i + 1
    return re.compile(out + "(?:/.*)?")


def applies(skill: dict, files: list[str]) -> bool:
    if not skill["when"]:
        return True
    pats = [glob_regex(p) for p in skill["when"]]
    return any(r.fullmatch(f) for r in pats for f in files)


# ------------------------------------------------------------------ routines


def _old_names(data: dict) -> None:
    """`implementation_routine` is the key now; `build_routine` is still read, in a routine and in its units."""
    for table in (data, *(u for u in data.get("units", []) if isinstance(u, dict))):
        if "implementation_routine" in table:
            table["build_routine"] = table.pop("implementation_routine")


def parse_routine(text: str, path: Path | None = None) -> dict:
    where = f" ({path})" if path else ""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RoutineError(f"The routine is not valid TOML{where}: {exc}") from None
    data.setdefault("name", path.stem if path else "")
    data.setdefault("kind", "implementation")
    if data["kind"] == "implementation":
        data["kind"] = "build"  # the engine's own word for it; "build" is still read in a routine file
    if data["kind"] not in ("build", "conduct", "flow"):
        raise RoutineError(f"A routine's kind is 'implementation', 'conduct' or 'flow', not {data['kind']!r}{where}.")
    if data["kind"] == "flow":
        _parse_flow(data, where)
        data["path"] = str(path) if path else None
        return data
    keys = BUILD_KEYS if data["kind"] == "build" else CONDUCT_KEYS
    _old_names(data)
    for k, v in data.items():
        if k not in keys:
            raise RoutineError(f"Unknown key {k!r} in {data['kind']} routine {data['name']!r}{where}. "
                               f"Known: {', '.join(keys)}.")
        if not isinstance(v, keys[k]) or (keys[k] is int and isinstance(v, bool)):
            raise RoutineError(f"{k!r} in routine {data['name']!r} must be a {keys[k].__name__}{where}.")
        if keys[k] is list and k not in ("units", "standing") and not all(isinstance(x, str) and x.strip() for x in v):
            raise RoutineError(f"{k!r} in routine {data['name']!r} must list non-empty strings{where}.")
    if not NAME_RE.fullmatch(data["name"]):
        raise RoutineError(f"A routine needs a name of letters, digits, '-', '_' or '.'{where}.")
    if data["kind"] == "build":
        data.setdefault("skills", [])
        if not data.get("check"):
            raise RoutineError(f"Implementation routine {data['name']!r} needs a check: check = [\"<command>\"]{where}.")
        if data.get("inventory", "run") not in ("run", "skip"):
            raise RoutineError(f"'inventory' in routine {data['name']!r} is 'run' or 'skip'{where}.")
        if data.get("review", "run") not in ("run", "skip"):
            raise RoutineError(f"'review' in routine {data['name']!r} is 'run' or 'skip'{where}.")
        _owns_key(data, where)
        _gate_fix_levels_key(data, where)
        _review_required_key(data, where)
        if "max_rounds" in data and not 1 <= data["max_rounds"] <= 6:
            raise RoutineError(f"'max_rounds' in routine {data['name']!r} must be between 1 and 6{where}.")
        if "check_timeout" in data and not 30 <= data["check_timeout"] <= 4 * 3600:
            raise RoutineError(f"'check_timeout' in routine {data['name']!r} must be between 30 and 14400{where}.")
    else:
        for need in ("unit",):
            if not data.get(need, "").strip():
                raise RoutineError(f"Conduct routine {data['name']!r} needs {need!r}{where}.")
        if data.get("verify_no_checks", "fail") not in ("fail", "pass"):
            raise RoutineError(f"'verify_no_checks' in routine {data['name']!r} is 'fail' or 'pass'{where}.")
        if "branch_rule" in data:
            rule = data["branch_rule"].strip()
            if not rule or "\n" in rule or "\r" in rule:
                raise RoutineError(f"'branch_rule' in routine {data['name']!r} must be a non-empty one-line string{where}.")
            data["branch_rule"] = rule
        if "persona" in data and not (data["persona"].strip() and personas.ID_RE.fullmatch(data["persona"])):
            raise RoutineError(f"'persona' in routine {data['name']!r} must be a persona id (letters, digits, '-' or "
                               f"'_', starting with a letter or digit){where}.")
        seen: set[str] = set()
        for key, allowed in (("units", UNIT_KEYS), ("standing", STANDING_KEYS)):
            for i, entry in enumerate(data.get(key, []), 1):
                _table(entry, key, i, allowed, seen, data["name"], where)
    data["path"] = str(path) if path else None
    return data


def _owns_key(data: dict, where: str) -> None:
    """A routine can require the owns check (orchestra_core/owns.py), never lower it."""
    if "owns" in data and data["owns"] != "enforce":
        raise RoutineError(f"'owns' in routine {data['name']!r} can only be \"enforce\"{where}.")


def _gate_fix_levels_key(data: dict, where: str) -> None:
    """A routine can add levels to those that send a change back from the Foundry gate (playbook.gate_fix_levels)."""
    if "gate_fix_levels" not in data:
        return
    from . import playbook  # late: playbook imports this module

    value = data["gate_fix_levels"]
    if not isinstance(value, list) or not all(x in playbook.LEVELS for x in value):
        raise RoutineError(f"'gate_fix_levels' in routine {data['name']!r} must be a list of "
                           f"{', '.join(playbook.LEVELS)}{where}.")


def _review_required_key(data: dict, where: str) -> None:
    """A routine can require Foundry's review (playbook.review_missing), never lower it."""
    if "review_required" in data and data["review_required"] is not True:
        raise RoutineError(f"'review_required' in routine {data['name']!r} can only be true{where}.")


def _parse_flow(data: dict, where: str) -> None:
    """A flow routine's keys and its [[step]] tables; fills in each step's defaults."""
    name = data["name"]
    for k in data:
        if k not in FLOW_KEYS:
            raise RoutineError(f"Unknown key {k!r} in flow routine {name!r}{where}. Known: {', '.join(FLOW_KEYS)}.")
    for k in ("name", "kind", "description"):
        if k in data and not isinstance(data[k], str):
            raise RoutineError(f"{k!r} in routine {name!r} must be a str{where}.")
    if not NAME_RE.fullmatch(name):
        raise RoutineError(f"A routine needs a name of letters, digits, '-', '_' or '.'{where}.")
    _owns_key(data, where)
    _gate_fix_levels_key(data, where)
    _review_required_key(data, where)
    if "budget_usd" in data:
        b = data["budget_usd"]
        if isinstance(b, bool) or not isinstance(b, (int, float)) or not b > 0:
            raise RoutineError(f"'budget_usd' in flow routine {name!r} must be a number above zero{where}.")
    steps = data.get("step")
    if not isinstance(steps, list) or not steps or not all(isinstance(s, dict) for s in steps):
        raise RoutineError(f"Flow routine {name!r} needs one or more steps, each a [[step]] table{where}.")
    seen: list[str] = []
    for i, s in enumerate(steps, 1):
        _step(s, i, seen, name, where)
        if "options_from" in s:
            source = steps[seen.index(s["options_from"])]
            if "check" not in source or "for_each" in source:
                raise RoutineError(f"'options_from' of step {s['id']!r} in flow routine {name!r}{where} must name a "
                                   "check step without for_each.")
        if "for_each" in s:
            source = steps[seen.index(FOR_EACH_RE.fullmatch(s["for_each"]).group(1))]
            if "ask" in source or ("check" in source and "items" not in source):
                raise RoutineError(f"'for_each' of step {s['id']!r} in flow routine {name!r}{where} names step "
                                   f"{source['id']!r}, which never lists outputs: an ask step has none, and a check "
                                   "step has them only with items = true.")
        seen.append(s["id"])


def _step(s: dict, i: int, earlier: list[str], flow: str, where: str) -> None:
    """One [[step]] table of a flow routine."""
    label = f"step {i}" + (f" ({s['id']!r})" if isinstance(s.get("id"), str) else "")
    here = f"{label} of flow routine {flow!r}{where}"
    for k in s:
        if k not in STEP_KEYS:
            raise RoutineError(f"Unknown key {k!r} in {here}. Known: {', '.join(STEP_KEYS)}.")
    if not isinstance(s.get("id"), str) or not STEP_ID_RE.fullmatch(s["id"]):
        raise RoutineError(f"The {here} needs an 'id' of letters, digits, '-' or '_'.")
    if s["id"] in earlier:
        raise RoutineError(f"The id {s['id']!r} is used twice in flow routine {flow!r}{where}.")
    does = [k for k in STEP_DOES if k in s]
    if len(does) != 1:
        raise RoutineError(f"The {here} must have exactly one of run, agent, check, ask or pack.")
    for k in ("run", "else_run", "agent", "ask", "pack", "unless", "for_each", "tier", "on_fail"):
        if k in s and (not isinstance(s[k], str) or not s[k].strip()):
            raise RoutineError(f"{k!r} in {here} must be a non-empty string.")
    if "pack" in s:
        pid, _, job = s["pack"].partition(":")
        if not (personas.ID_RE.fullmatch(pid) and NAME_RE.fullmatch(job)):
            raise RoutineError(f"'pack' in {here} is \"<persona>:<job>\".")
    if "unless" in s and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", s["unless"]):
        raise RoutineError(f"'unless' in {here} is the name of a flow input.")
    if "optional" in s:
        if not isinstance(s["optional"], bool):
            raise RoutineError(f"'optional' in {here} is true or false.")
        if not ("run" in s or "pack" in s):
            raise RoutineError(f"'optional' in {here} goes only with run or pack.")
    if "check" in s and (not isinstance(s["check"], list) or not s["check"]
                         or not all(isinstance(x, str) and x.strip() for x in s["check"])):
        raise RoutineError(f"'check' in {here} must be a non-empty list of command strings.")
    if "items" in s:
        if "check" not in s:
            raise RoutineError(f"'items' in {here} goes only with check.")
        if s["items"] is not True:
            raise RoutineError(f"'items' in {here} can only be true.")
    if "else_run" in s and "run" not in s:
        raise RoutineError(f"'else_run' in {here} goes only with run.")
    if "options" in s:
        o = s["options"]
        if "ask" not in s:
            raise RoutineError(f"'options' in {here} goes only with ask.")
        if (not isinstance(o, list) or len(o) < 2 or not all(isinstance(x, str) and x.strip() for x in o)
                or len({x.strip().lower() for x in o}) != len(o)):
            raise RoutineError(f"'options' in {here} must be a list of two or more different, non-empty strings.")
        s["options"] = [x.strip() for x in o]
    needs = s.get("needs", [])
    if not isinstance(needs, list) or not all(isinstance(x, str) for x in needs):
        raise RoutineError(f"'needs' in {here} must be a list of step ids.")
    for n in needs:
        if n not in earlier:
            raise RoutineError(f"'needs' in {here} names {n!r}, which is not an earlier step.")
    if "options_from" in s:
        if "ask" not in s:
            raise RoutineError(f"'options_from' in {here} goes only with ask.")
        if "options" in s:
            raise RoutineError(f"The {here} has 'options' or 'options_from', never both.")
        if s["options_from"] not in earlier:
            raise RoutineError(f"'options_from' in {here} must be the id of an earlier check step.")
        if s["options_from"] not in needs:
            needs = [*needs, s["options_from"]]
    if "for_each" in s:
        m = FOR_EACH_RE.fullmatch(s["for_each"])
        if not m or m.group(1) not in earlier:
            raise RoutineError(f"'for_each' in {here} must be \"<earlier step id>.outputs\".")
        if "ask" in s:
            raise RoutineError(f"An ask step cannot have 'for_each' ({here}).")
        if m.group(1) not in needs:
            needs = [*needs, m.group(1)]
    s["needs"] = needs
    if "input" in s:
        if not any(k in s for k in ("run", "agent", "pack")):
            raise RoutineError(f"'input' in {here} goes only with run or agent, or with pack.")
        if not isinstance(s["input"], dict) or not all(isinstance(v, str) for v in s["input"].values()):
            raise RoutineError(f"'input' in {here} must be a table of string values.")
    if "tier" in s:
        if "agent" not in s:
            raise RoutineError(f"'tier' in {here} goes only with agent.")
        if s["tier"] not in ("cheap", "strong"):
            raise RoutineError(f"'tier' in {here} is 'cheap' or 'strong'.")
    elif "agent" in s:
        s["tier"] = "cheap"
    if s.setdefault("on_fail", "stop") not in ("stop", "continue"):
        raise RoutineError(f"'on_fail' in {here} is 'stop' or 'continue'.")
    if "check_timeout" in s:
        t = s["check_timeout"]
        if "check" not in s:
            raise RoutineError(f"'check_timeout' in {here} goes only with check.")
        if isinstance(t, bool) or not isinstance(t, int) or not 30 <= t <= 4 * 3600:
            raise RoutineError(f"'check_timeout' in {here} must be a whole number between 30 and 14400.")
    elif "check" in s:
        s["check_timeout"] = 600


def _table(entry, key: str, i: int, allowed: dict[str, bool], seen: set[str], routine: str, where: str) -> None:
    """One [[units]] or [[standing]] table: only its keys, non-empty strings, the required ones given, a name not yet seen."""
    label = f"{key} entry {i}" + (f" ({entry['name']!r})" if isinstance(entry, dict) and isinstance(entry.get("name"), str) else "")
    if not isinstance(entry, dict):
        raise RoutineError(f"'{key}' in routine {routine!r} must be a list of tables, [[{key}]]{where}.")
    for k, v in entry.items():
        if k not in allowed:
            raise RoutineError(f"Unknown key {k!r} in {label} of routine {routine!r}{where}. Known: {', '.join(allowed)}.")
        if not isinstance(v, str) or not v.strip():
            raise RoutineError(f"{k!r} in {label} of routine {routine!r} must be a non-empty string{where}.")
        if k == "persona" and not personas.ID_RE.fullmatch(v):
            raise RoutineError(f"'persona' in {label} of routine {routine!r} must be a persona id (letters, digits, "
                               f"'-' or '_', starting with a letter or digit){where}.")
    for k, required in allowed.items():
        if required and k not in entry:
            raise RoutineError(f"The {label} of routine {routine!r} needs {k!r}{where}.")
    if entry["name"] in seen:
        raise RoutineError(f"The name {entry['name']!r} of {label} in routine {routine!r} is used twice "
                           f"(units and standing sessions share their names){where}.")
    seen.add(entry["name"])


persona_of = personas.persona_of


def _text(f: Path) -> str:
    try:
        return f.read_text()
    except (OSError, UnicodeDecodeError) as exc:
        raise RoutineError(f"Routine file {f} cannot be read: {exc}") from exc


def routine_files(project: Path | None, data_dir: Path) -> dict[str, tuple[Path, str]]:
    """Every routine by name: the project's, its superprojects' and yours, and `<id>:<name>` for each routine of each
    persona switched on in `personas.enabled` (the persona's id is its source)."""
    found = _files("routines", ".toml", project, data_dir)
    for pid in personas.enabled(project, data_dir):
        for name, f in personas.routine_files(pid).items():
            found[f"{pid}:{name}"] = (f, pid)
    return found


def _persona_missing(name: str, pid: str, rest: str, project: Path | None, data_dir: Path) -> RoutineError:
    root = personas.find(pid)
    if root is None:
        return RoutineError(f"Routine {name!r} is a persona's, and no plugin {pid} with a persona.json is beside "
                            "Orchestra or installed.")
    if pid not in personas.enabled(project, data_dir):
        return RoutineError(f"Routine {name!r} is a persona's, and {pid} is switched off: add {pid!r} to the "
                            f"setting {personas.SETTING}.")
    return RoutineError(f"No routine {name!r} (looked for {rest}.toml in {root / 'routines'}).")


def _conduct_persona_problems(r: dict, project: Path | None, data_dir: Path, owner: str | None = None) -> list[str]:
    """What is wrong with the personas a conduct routine and its units name: not installed, or switched off. `owner`
    is the persona whose routine it is, given only by `check`: what it names optional is not reported."""
    named = [(f"Conduct routine {r['name']!r}", r["persona"])] if r.get("persona") else []
    named += [(f"Conduct routine {r['name']!r}: unit {u['name']!r}", u["persona"])
              for u in r.get("units", []) if u.get("persona")]
    out = []
    for who, pid in named:
        if personas.does_without(owner, pid, project, data_dir):
            continue
        if personas.find(pid) is None:
            out.append(f"{who} names persona {pid!r}, and no plugin {pid} with a persona.json is beside Orchestra "
                       "or installed.")
        elif pid not in personas.enabled(project, data_dir):
            out.append(f"{who} names persona {pid!r}, and {pid} is switched off: add {pid!r} to the setting "
                       f"{personas.SETTING}.")
    return out


def load(name: str, project: Path | None, data_dir: Path, kind: str | None = None, _alias: bool = True) -> dict:
    """A routine by name. A name no routine has is looked up in the personas' aliases (`persona.json` `aliases`),
    once: a routine that still exists under its old name wins. The result of an alias has `alias`
    (`{"from", "to"}`) and a `notice` that says which name replaces the old one."""
    pid = persona_of(name)
    if not (NAME_RE.fullmatch(name or "") or pid):
        raise RoutineError(f"{name!r} is not a routine name.")
    found = routine_files(project, data_dir)
    if name not in found and _alias and pid:
        entry = personas.aliases()[0].get(name)
        if entry:
            new = entry[0]
            if new not in found:
                try:
                    raise _persona_missing(new, persona_of(new), new.partition(":")[2], project, data_dir)
                except RoutineError as exc:
                    raise RoutineError(f"{name!r} is now called {new!r}. {exc}") from None
            r = load(new, project, data_dir, kind, _alias=False)
            r["alias"] = {"from": name, "to": new}
            r["notice"] = f"{name} is now called {new}: running {new}. Use {new} from now on."
            return r
    if name not in found:
        if pid:
            raise _persona_missing(name, pid, name.partition(":")[2], project, data_dir)
        where = " or ".join(str(d) for d, _ in dirs("routines", project, data_dir))
        raise RoutineError(f"No routine {name!r} (looked for {name}.toml in {where}).")
    f, source = found[name]
    r = parse_routine(_text(f), f)
    r["source"] = source
    if pid:
        r["name"] = name
        root = personas.find(pid)
        if root is not None:  # `{persona}` in a check command is the persona's folder, shell-quoted
            quoted = shlex.quote(str(root))
            if r["kind"] == "flow":  # the same in the check steps of a flow
                for s in r["step"]:
                    if "check" in s:
                        s["check"] = [c.replace("{persona}", quoted) for c in s["check"]]
            else:
                r["check"] = [c.replace("{persona}", quoted) for c in r.get("check", [])]
    if kind and r["kind"] != kind:
        raise RoutineError(f"Routine {name!r} is a {r['kind']} routine, not {'an implementation' if kind == 'build' else 'a ' + kind} routine.")
    if r["kind"] == "conduct":
        problems = _conduct_persona_problems(r, project, data_dir)
        if problems:
            raise RoutineError(problems[0])
    return r


def pick_skills(routine: dict, known: dict, files: list[str]) -> tuple[list[dict], list[str]]:
    """The routine's skills that apply to these files, and the names `when` left out."""
    missing = [n for n in routine["skills"] if n not in known]
    if missing:
        raise RoutineError(f"Routine {routine['name']!r} names implementation skills that do not exist: {', '.join(missing)}.")
    used, left = [], []
    for n in routine["skills"]:
        if applies(known[n], files):
            used.append(known[n])
        else:
            left.append(n)
    return used, left


# ------------------------------------------------------------------ a job file


def read_job(text: str, drop: list[str]) -> tuple[str, str]:
    """A job file, raw: (its first '# ' title, its text without the headings named in `drop` and what is under them)."""
    lines = text.splitlines()
    meta: dict[str, str] = {}
    if lines and lines[0].strip() == "---":  # front matter (a ticket's header) is not the job
        end = next((i for i, ln in enumerate(lines[1:], 1) if ln.strip() == "---"), None)
        if end is not None:
            for ln in lines[1:end]:
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    meta[k.strip().lower()] = v.strip().strip("'\"")
            lines = lines[end + 1:]
    title = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "") or meta.get("title", "")
    if title and meta.get("number") and f"#{meta['number']}" not in title:
        title += f" (#{meta['number']})"
    dropped = {d.strip().lower() for d in drop}
    out, cut_level = [], None
    for ln in lines:
        m = re.match(r"(#{1,6})\s+(.*)", ln)
        if m:
            level = len(m.group(1))
            if cut_level is not None and level <= cut_level:
                cut_level = None
            if cut_level is None and m.group(2).strip().lower() in dropped:
                cut_level = level
        if cut_level is None:
            out.append(ln)
    return title, "\n".join(out).strip()


# ------------------------------------------------------------------ into an implementation's rules


def _join(*parts: str) -> str:
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def build_rules(routine: dict, used: list[dict], job: str, job_title: str, files: list[str],
                rules_file: dict | None) -> dict:
    """The rules an implementation runs by: the routine's, its skills' sections added, then a rules file's on top."""
    rf = rules_file or {}
    tagged = lambda key: _join(*(f"From implementation skill {s['name']}:\n{s[key]}" for s in used if s[key]))
    rules = {
        "title": rf.get("title") if rf.get("title") and rf.get("title") != "Playbook job" else (job_title or routine["name"]),
        "job": _join(routine.get("notes", ""), rf.get("job", ""), job),
        "draft": _join(tagged("draft"), rf.get("draft", "")),
        "inventory": _join(tagged("inventory"), rf.get("inventory", "")),
        "review": _join(tagged("review"), rf.get("review", "")),
        "open_questions": rf.get("open_questions", ""),
        "files": "",
        "review_gate": "",
    }
    if not (job.strip() or rf.get("job", "").strip()):
        raise RoutineError("The implementation has no job: give --job <file>, or a rules file with a '## Job'.")
    entries: list[str] = []
    for e in list(routine.get("files", [])) + files + list(rf.get("file_entries", [])):
        if e not in entries:
            entries.append(e)
    from . import playbook  # late: playbook imports this module
    for s in used:
        for e in playbook.file_entries(s["files"]):
            if e not in entries:
                entries.append(e)
    if not entries:
        raise RoutineError("The implementation names no files: give --files a,b, or list them in the routine or a rules file.")
    rules["file_entries"] = entries
    rules["files"] = "\n".join(f"- `{e}`" for e in entries)
    rules["check_commands"] = list(rf.get("check_commands") or routine["check"])
    gate, extra = rf.get("counsel_routine"), list(rf.get("persona_gates") or [])
    qa = bool(rf.get("qa"))
    if not (gate or extra or qa) and routine.get("review_gate"):
        gate, extra = playbook.parse_review_gates(routine["review_gate"])
        qa = playbook.wants_qa(routine["review_gate"])
    rules["counsel_routine"], rules["persona_gates"], rules["qa"] = gate, extra, qa
    return rules


# ------------------------------------------------------------------ listing and checking


def check(project: Path | None, data_dir: Path, name: str | None = None) -> list[str]:
    """Problems in the routines and skills (all, or one routine and its skills); empty when all is well."""
    problems: list[str] = []

    def skill_set(files: dict) -> dict:
        got: dict = {}
        for f in files.values():
            try:
                s = parse_skill(_text(f), f)
                if s["name"] != f.stem:
                    problems.append(f"{f}: its name is {s['name']!r}; name the file {s['name']}.md")
                for p in s["when"]:
                    glob_regex(p)
                got[s["name"]] = s
            except RoutineError as exc:
                problems.append(str(exc))
        return got

    known = skill_set({n: f for n, (f, _) in _files("skills", ".md", project, data_dir).items()})
    found = routine_files(project, data_dir)
    names = [name] if name else sorted(found)
    if name and name not in found and name in personas.aliases()[0]:
        try:
            load(name, project, data_dir)
        except RoutineError as exc:
            return [str(exc)]
        return alias_problems(project, data_dir, name)
    if name and name not in found:
        if persona_of(name):
            try:
                load(name, project, data_dir)
            except RoutineError as exc:
                return [str(exc)]
        return [f"No routine {name!r}."]
    from . import owns  # late: owns imports this module
    if not name:
        problems += alias_problems(project, data_dir)
        for pid in personas.enabled(project, data_dir):
            problems += _word_problems(pid, personas.activity_names(pid))
            problems += owns.problems(pid)
    elif persona_of(name):
        problems += _word_problems(persona_of(name), [name.partition(":")[2]])
        problems += owns.problems(persona_of(name))
    persona_known: dict[str, dict] = {}  # a persona's skills, read once, when one of its routines is checked
    for n in names:
        f, _ = found[n]
        try:
            r = parse_routine(_text(f), f)
        except RoutineError as exc:
            problems.append(str(exc))
            continue
        if r["kind"] == "build":
            pid = persona_of(n)
            if pid and pid not in persona_known:
                persona_known[pid] = skill_set(personas.skill_files(pid))
            have = {**persona_known[pid], **known} if pid else known
            for s in r["skills"]:
                if s not in have:
                    problems.append(f"Routine {n!r} names implementation skill {s!r}, which does not exist (or did not parse).")
            if r.get("review_gate"):
                from . import playbook
                try:
                    playbook.check_persona_gates(playbook.parse_review_gates(r["review_gate"])[1])
                except playbook.PlaybookError as exc:
                    problems.append(f"Routine {n!r}: {exc}")
        elif r["kind"] == "flow":
            problems += _flow_problems(n, project, data_dir)
        else:
            owner = persona_of(n)
            problems += _conduct_persona_problems({**r, "name": n}, project, data_dir, owner)
            quiet = lambda other: personas.does_without(owner, persona_of(other), project, data_dir)
            b = r.get("build_routine")
            if b and not _is_build(b, found) and not quiet(b):
                problems.append(f"Conduct routine {n!r} names implementation routine {b!r}, which does not exist.")
            for u in r.get("units", []):
                ub = u.get("build_routine")
                if ub and not _is_build(ub, found) and not quiet(ub):
                    problems.append(f"Conduct routine {n!r}: unit {u['name']!r} names implementation routine {ub!r}, "
                                    "which does not exist (or is not an implementation routine).")
    return problems


def _word_problems(pid: str, names: list[str]) -> list[str]:
    """The jobs and routines among `names` for which persona `pid` declares no usable activity word."""
    words = personas.words(pid)
    return [f"Persona {pid!r}: {n!r} has no activity word. Add it to 'activities' in its persona.json as "
            "{\"word\": \"...\"}: one to 20 letters, hyphens allowed." for n in names if n not in words]


def alias_problems(project: Path | None, data_dir: Path, only: str | None = None) -> list[str]:
    """What is wrong with the personas' aliases (all, or the one for old name `only`): a bad name, a loop, a chain, an
    old name two personas claim, a target persona that is not installed or switched on, or a target that has no
    routine. The target's persona is only checked for an alias that an enabled persona declares. In the list of all, a
    target the declaring persona names in `optional_personas`, not installed or off, is not reported."""
    table, problems = personas.aliases()
    if only:
        problems = [p for p in problems if f"{only!r}" in p]
    found = routine_files(project, data_dir)
    on = personas.enabled(project, data_dir)
    for old, (new, pid) in sorted(table.items()):
        if (only and old != only) or pid not in on or new in found:
            continue
        if not only and personas.does_without(pid, persona_of(new), project, data_dir):
            continue
        try:
            raise _persona_missing(new, persona_of(new), new.partition(":")[2], project, data_dir)
        except RoutineError as exc:
            problems.append(f"Alias {old!r} to {new!r} (persona {pid!r}): {exc}")
    return problems


def _flow_problems(name: str, project: Path | None, data_dir: Path) -> list[str]:
    """The call-graph problems of one flow routine (flows.graph)."""
    from . import flows  # late: flows imports this module
    from . import settings as cfg

    try:
        values = cfg.load(data_dir, project)["values"]
    except cfg.SettingsError:
        values = cfg.load_defaults()
    try:
        flows.graph(name, project, data_dir, values, checking=True)
    except flows.FlowError as exc:
        return [str(exc)]
    return []


def _is_build(name: str, found: dict[str, tuple[Path, str]]) -> bool:
    """Whether `name` is a routine that parses and is an implementation routine."""
    if name not in found:
        return False
    try:
        return parse_routine(_text(found[name][0]), found[name][0])["kind"] == "build"
    except RoutineError:
        return False


def listing(project: Path | None, data_dir: Path) -> str:
    lines = ["Orchestra routines" + (f" for {project}" if project else "") + ":"]
    found = routine_files(project, data_dir)
    if not found:
        lines.append("  (none)")
    for n, (f, source) in sorted(found.items()):
        try:
            r = parse_routine(_text(f), f)
            what = r.get("description") or (f"{len(r['skills'])} skill(s)" if r["kind"] == "build"
                                            else f"{len(r['step'])} step(s)" if r["kind"] == "flow"
                                            else f"one session per {r['unit']}")
            lines.append(f"  {n:24} {r['kind']:8} {source:8} {what}")
        except RoutineError as exc:
            lines.append(f"  {n:24} {'?':8} {source:8} BROKEN: {exc}")
    lines += ["", "Implementation skills:"]
    sk = _files("skills", ".md", project, data_dir)
    if not sk:
        lines.append("  (none)")
    for n, (f, source) in sorted(sk.items()):
        try:
            s = parse_skill(_text(f), f)
            when = f" [when {', '.join(s['when'])}]" if s["when"] else ""
            lines.append(f"  {n:24} {source:8} {s['applies'] or s['title']}{when}")
        except RoutineError as exc:
            lines.append(f"  {n:24} {source:8} BROKEN: {exc}")
    state = personas.status(project, data_dir)
    lines += ["", "Personas: " + (", ".join(f"{i} ({'on' if on else 'off'})" for i, on in state) if state
                                  else "none installed")
              + f". A persona's routines are named <id>:<routine>; the setting {personas.SETTING} switches them on."]
    lines += ["", "Where: " + "; ".join(f"{s} {d}" for d, s in dirs("routines", project, data_dir))
              + " (skills in the sibling skills/ folders). A project's file wins over its superproject's, and that over yours, "
              "of the same name. A persona's routines are in its plugin's routines/ folder, its skills in build-skills/."]
    return "\n".join(lines)


def _show_fix_levels(r: dict) -> list[str]:
    levels = r.get("gate_fix_levels")
    return [f"  gate adds      {', '.join(levels)} (to playbook.counsel_fix_levels)"] if levels else []


def _show_review_required(r: dict) -> list[str]:
    return ["  Foundry review required (a run fails if it does not happen)"] if r.get("review_required") else []


def show(name: str, project: Path | None, data_dir: Path, files: list[str] | None = None) -> str:
    # The extra tools a Drafter gets for the persona activity of the same name.
    pid = persona_of(name)
    tools = drafter.activity_tools(name) if pid and pid in personas.enabled(project, data_dir) else []
    extra = [f"  drafter tools  {', '.join(tools)}"] if tools else []
    if extra and name not in routine_files(project, data_dir):  # an activity of the live session, with no routine file
        return "\n".join([f"Routine {name} (persona {pid}, no routine file: run in the live session)"] + extra)
    r = load(name, project, data_dir)
    lines = [f"Routine {name} ({r['kind']}, {r['source']}: {r['path']})"]
    if r.get("description"):
        lines.append(r["description"])
    lines += extra
    if r["kind"] == "conduct":
        for k in CONDUCT_KEYS:
            if k in r and k not in ("name", "kind", "description", "units", "standing"):
                lines.append(f"  {k:26} {r[k]}")
        if r.get("units"):
            lines += ["", "Units:"]
            for u in r["units"]:
                bits = [f"{label} {u[key]}" for key, label in (("folder", "folder"), ("title", "title"),
                                                               ("persona", "persona")) if u.get(key)]
                bits.append(f"implementation routine {u.get('build_routine') or r.get('build_routine') or 'none'}")
                lines.append(f"  {u['name']}: " + "; ".join(bits))
        if r.get("standing"):
            lines += ["", "Standing sessions:"]
            lines += [f"  {s['name']}: covers {s['covers']}" for s in r["standing"]]
        return "\n".join(lines)
    if r["kind"] == "flow":
        lines.append(f"  budget         {('$' + str(r['budget_usd'])) if 'budget_usd' in r else '(flows.budget_usd)'}")
        lines += _show_fix_levels(r)
        lines += _show_review_required(r)
        lines += ["", "Steps:"]
        for s in r["step"]:
            if "run" in s:
                what = f"run {s['run']}"
            elif "agent" in s:
                what = f"agent {s['agent']} ({s['tier']})"
            elif "check" in s:
                what = f"check {' && '.join(s['check'])} (each stopped after {s['check_timeout']} s)"
            elif "pack" in s:
                what = f"pack {s['pack']}"
            else:
                what = f"ask {s['ask']}"
            lines.append(f"  {s['id']}: {what}")
            if s.get("items"):
                lines.append("      items     true")
            if s.get("options"):
                lines.append(f"      options   {', '.join(s['options'])}")
            if s.get("options_from"):
                lines.append(f"      options   the lines of step {s['options_from']}")
            if s.get("else_run"):
                lines.append(f"      else_run  {s['else_run']}")
            if s.get("optional"):
                lines.append("      optional  true")
            if s.get("unless"):
                lines.append(f"      unless    {s['unless']}")
            if s["needs"]:
                lines.append(f"      needs     {', '.join(s['needs'])}")
            if s.get("for_each"):
                lines.append(f"      for_each  {s['for_each']}")
            for k, v in s.get("input", {}).items():
                lines.append(f"      input     {k} = {v}")
            lines.append(f"      on_fail   {s['on_fail']}")
        return "\n".join(lines)
    known = skills(project, data_dir, persona_of(name))
    lines += [f"  check          {' && '.join(r['check'])}"
              + (f"   (each stopped after {r['check_timeout']} s)" if "check_timeout" in r else ""),
              f"  fix rounds     {r.get('max_rounds', '(settings)')}",
              f"  inventory      {r.get('inventory', 'run')}",
              f"  review gate    {r.get('review_gate') or '(none: Orchestra reviews)'}"]
    lines += _show_fix_levels(r)
    lines += _show_review_required(r)
    if r.get("files"):
        lines.append(f"  files          {', '.join(r['files'])}")
    if r.get("job_drop_sections"):
        lines.append(f"  job drops      {', '.join(r['job_drop_sections'])}")
    if files is not None:
        used, left = pick_skills(r, known, files)
        lines.append(f"  for {', '.join(files)}: uses {', '.join(s['name'] for s in used) or 'none'}"
                     + (f"; leaves out {', '.join(left)}" if left else ""))
    else:
        used = [known[n] for n in r["skills"] if n in known]
    for s in used:
        lines += ["", f"--- {s['name']} ({s['source']})" + (f", when {', '.join(s['when'])}" if s["when"] else "")]
        for key, head in (("draft", "Rules"), ("files", "Files"), ("inventory", "Inventory"), ("review", "Review")):
            if s[key]:
                lines += [f"## {head}", s[key]]
    return "\n".join(lines)


# ------------------------------------------------------------------ a conductor's checks


PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
SAFE_VALUE = re.compile(r"[A-Za-z0-9_./:#@+=-]+")


def verify(routine: dict, values: dict, project: Path, timeout: int = 120) -> str:
    """Run a conduct routine's `verify` commands with their placeholders filled; a short verdict per command."""
    cmds = routine.get("verify") or []
    if not cmds:
        return f"VERIFY: nothing to run (routine {routine['name']} has no verify commands)."
    needed = sorted({m for c in cmds for m in PLACEHOLDER.findall(c)})
    missing = [k for k in needed if k not in values]
    if missing:
        return ("VERIFY: not run. Give " + " ".join(f"--set {k}=<value>" for k in missing)
                + f" (the commands use {', '.join('{' + k + '}' for k in needed)}).")
    bad = [k for k in needed if not SAFE_VALUE.fullmatch(values[k])]
    if bad:
        return f"VERIFY: not run. Values may hold only letters, digits and ./:#@+=-_ ({', '.join(bad)})."
    lines, failed = [], 0
    for c in cmds:
        cmd = PLACEHOLDER.sub(lambda m: values[m.group(1)], c)
        try:
            r = subprocess.run(cmd, shell=True, cwd=project, capture_output=True, text=True, timeout=timeout)
            code, out = r.returncode, (r.stdout + r.stderr).strip()
        except subprocess.TimeoutExpired:
            code, out = None, f"stopped after {timeout} s"
        ok = code == 0
        no_checks = (not ok and code is not None and routine.get("verify_no_checks") == "pass"
                     and "no checks reported" in out)
        failed += not (ok or no_checks)
        tail = out.splitlines()[-15:]
        if no_checks:
            lines.append(f"ok (no checks on this branch): {cmd}")
        else:
            lines.append(f"{'ok' if ok else 'FAILED'} ({'exit ' + str(code) if code is not None else 'timeout'}): {cmd}")
        lines += [f"    {t}" for t in tail]
    head = f"VERIFY: {'all ' + str(len(cmds)) + ' passed' if not failed else f'{failed} of {len(cmds)} failed'}"
    return "\n".join([head] + lines)


# ------------------------------------------------------------------ measured, by routine


def stats(data_dir: Path) -> dict[str, dict]:
    """Each routine's finished implementations, read from their saved reports: runs, passes, fix rounds, cost."""
    out: dict[str, dict] = {}
    for report in (data_dir / "playbook").glob("*/*/report.md"):
        try:
            text = report.read_text()
        except OSError:
            continue
        m = re.search(r"^Routine: (\S+)", text, re.M)
        if not m:
            continue
        row = out.setdefault(m.group(1), {"runs": 0, "passed": 0, "rounds": [], "costs": []})
        row["runs"] += 1
        row["passed"] += bool(re.search(r"^RESULT: pass\b", text, re.M))  # "stopped (budget)" is a run, not a pass
        r = re.search(r"^Rounds: (\d+) of", text, re.M)
        if r:
            row["rounds"].append(int(r.group(1)))
        c = re.search(r"^Cost of this run: \$([0-9.,]+)", text, re.M)
        if c:
            row["costs"].append(float(c.group(1).replace(",", "")))
    return out


def stats_lines(data_dir: Path) -> list[str]:
    rows = stats(data_dir)
    if not rows:
        return ["Implementation routines: no implementation by routine on record yet."]
    lines = ["Implementation routines (finished implementations, from their reports):"]
    for name, r in sorted(rows.items()):
        mid = lambda xs: sorted(xs)[len(xs) // 2] if xs else None
        cost = f", median cost ${mid(r['costs']):.2f}, total ${sum(r['costs']):.2f}" if r["costs"] else ""
        rounds = f", median fix rounds {mid(r['rounds'])}, most {max(r['rounds'])}" if r["rounds"] else ""
        lines.append(f"  {name}: {r['runs']} run(s), {r['passed']} passed{rounds}{cost}")
    return lines
