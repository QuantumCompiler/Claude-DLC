"""What a persona's app reads and writes of the engine: its implementation and port runs, and the implementation routines, build
skills and rules files a run can use. `orchestra.py app-data <what>` prints one JSON object, so another plugin's
server never reads the engine's data folder or repeats its formats.

Standard library only. No model calls."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import flows, personas, playbook, routines, stages, views

RUNNING_S = 30 * 60  # an unfinished run that wrote its state this recently is taken to be running
LIMIT = 200
TEXT_LIMIT = 60_000
KINDS = {"implementation-routine": ("routines", ".toml"), "implementation-skill": ("skills", ".md"), "rules": ("rules", ".md"),
         "build-routine": ("routines", ".toml"), "build-skill": ("skills", ".md")}  # the last two: the old names
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _running(data_dir: Path, row: dict, now: float) -> bool:
    if row["result"] != "unfinished":
        return False
    if row["session"] == "flows":  # a flow run: running while its process is alive; a paused one is waiting
        state = flows.load(data_dir, row["run"]) or {}
        return state.get("status") == "running" and flows.is_live(data_dir, row["run"])
    state_file = data_dir / "playbook" / f"{row['session']}.json"
    state = views._read_json(state_file) or {}
    if (state.get("run_id") or "") != row["run"]:
        return False  # an earlier run of the session: a later one took its place
    try:
        return now - state_file.stat().st_mtime < RUNNING_S
    except OSError:
        return False


def runs(data_dir: Path, project: str | None = None, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    rows = views.list_runs(data_dir, project)[:LIMIT]
    return {"runs": [{**r, "running": _running(data_dir, r, now)} for r in rows]}


def run(data_dir: Path, session: str, run_id: str) -> dict:
    got = views.run_detail(data_dir, session, run_id)
    if got is None:
        return {"error": "There is no such run."}
    return {"run": {**got, "running": _running(data_dir, got, time.time())}}


def _text(path: Path) -> str:
    try:
        with path.open(errors="replace") as fh:
            return fh.read(TEXT_LIMIT)
    except OSError:
        return ""


def _rules_files(project: Path | None, data_dir: Path) -> list[dict]:
    out = []
    for name, (path, source) in sorted(routines._files("rules", ".md", project, data_dir).items()):
        text = _text(path)
        item = {"name": name, "source": source, "path": str(path), "text": text, "title": name, "problem": ""}
        try:
            rules = playbook.parse_rules(text, "build", require=False)
            item["title"] = rules["title"]
        except playbook.PlaybookError as exc:
            item["problem"] = str(exc)
        out.append(item)
    return out


def library(data_dir: Path, project: Path | None) -> dict:
    """Every implementation routine, implementation skill and rules file a run in `project` can use; a broken one says why."""
    found_routines = []
    for name, (path, source) in sorted(routines.routine_files(project, data_dir).items()):
        item = {"name": name, "source": source, "path": str(path), "text": _text(path), "description": "",
                "kind": "build", "problem": ""}
        try:
            r = routines.parse_routine(item["text"], path)
            # a persona's routine with a pack of its own (Charter writing specs) is not an implementation an app can start
            if routines.persona_of(name) and r.get("pack") not in (None, stages.DEFAULT["build"]):
                continue
            if r["kind"] == "flow":  # an app's library is what an implementation can use
                continue
            item.update(kind=r["kind"], description=r.get("description", ""))
        except routines.RoutineError as exc:
            item["problem"] = str(exc)
        found_routines.append(item)
    found_skills = []
    # a persona's implementation skills come after yours: only its own routines can use them
    persona_skills = [(name, (path, pid)) for pid in sorted({r["source"] for r in found_routines if routines.persona_of(r["name"])})
                      for name, path in personas.skill_files(pid).items()]
    for name, (path, source) in sorted(routines._files("skills", ".md", project, data_dir).items()) + persona_skills:
        item = {"name": name, "source": source, "path": str(path), "text": _text(path), "description": "", "problem": ""}
        try:
            s = routines.parse_skill(item["text"], path)
            item["description"] = s["applies"] or s["title"]
        except routines.RoutineError as exc:
            item["problem"] = str(exc)
        found_skills.append(item)
    return {"routines": found_routines, "skills": found_skills, "rules": _rules_files(project, data_dir),
            "default": default_routine(data_dir, project),
            "default_from": "project" if project_default(project, data_dir) else "yours"}


def _is_flow(name: str, project: Path | None, data_dir: Path | None) -> bool:
    """Whether `name` is a flow routine: a flow is never the default implementation routine."""
    if data_dir is None:
        return False
    try:
        return routines.load(name, project, data_dir)["kind"] == "flow"
    except routines.RoutineError:
        return False


def project_default(project: Path | None, data_dir: Path | None = None) -> str:
    """The default the project keeps with its files (.claude/orchestra/defaults.json), or ''. With `data_dir`, a
    flow routine named there does not count."""
    if project is None:
        return ""
    try:
        name = json.loads((project / ".claude" / "orchestra" / "defaults.json").read_text())
        name = name.get("implementation_routine") or name.get("build_routine", "")
    except (OSError, ValueError, AttributeError):
        return ""
    return name if isinstance(name, str) and not _is_flow(name, project, data_dir) else ""


def default_routine(data_dir: Path, project: Path | None = None) -> str:
    """The implementation routine an implementation with none named starts on, or '': the project's, else yours."""
    if project_default(project, data_dir):
        return project_default(project, data_dir)
    path = data_dir / "app-defaults.json"
    try:
        held = json.loads(path.read_text())
        name = held.get("implementation_routine") or held.get("build_routine", "")
        if "build_routine" in held:  # first read after the rename: the key moves, and the value with it
            held["implementation_routine"] = name
            del held["build_routine"]
            try:
                path.write_text(json.dumps(held) + "\n")
            except OSError:
                pass  # read-only here: it is read as it is
    except (OSError, ValueError, AttributeError):
        return ""
    return name if isinstance(name, str) and not _is_flow(name, project, data_dir) else ""


def set_default(data_dir: Path, project: Path | None, name: str) -> dict:
    """Makes an implementation routine the default; '' for none. It has to be one `project` can use."""
    if name:
        known = routines.routine_files(project, data_dir).get(name)
        try:
            ok = bool(known) and routines.parse_routine(_text(known[0]), known[0])["kind"] == "build"
        except routines.RoutineError:
            ok = False
        if not ok:
            return {"error": f"there is no implementation routine named {name} here"}
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "app-defaults.json").write_text(json.dumps({"implementation_routine": name}) + "\n")
    return {"default": name}


# ------------------------------------------------------------------ making one


def _checked(data_dir: Path, project: Path | None, kind: str, draft: dict) -> tuple[list[str], str, list[str]]:
    """(problems, the file's text, the draft in readable lines)."""
    name, text = str(draft.get("name") or ""), str(draft.get("text") or "")
    if not _NAME.match(name):
        return ["the draft needs a name of letters, digits, '-', '_' or '.'"], text, []
    if not text.strip() or len(text) > TEXT_LIMIT:
        return ["the draft needs the file's whole text in 'text'"], text, []
    text = text.rstrip("\n") + "\n"
    folder, suffix = KINDS[kind]
    target = data_dir / folder / f"{name}{suffix}"
    if target.exists():
        return [f"there is already one named {name}; choose another name"], text, []
    try:
        if kind in ("implementation-routine", "build-routine"):
            r = routines.parse_routine(text, target)
            if r["kind"] != "build" or r["name"] != name:
                return ["an implementation routine's kind is \"build\" and its name is the draft's name"], text, []
            known = routines.skills(project, data_dir)
            missing = [s for s in r["skills"] if s not in known]
            if missing:
                return [f"there is no implementation skill named {', '.join(missing)}; make it first"], text, []
            if r.get("review_gate"):
                playbook.check_persona_gates(playbook.parse_review_gates(r["review_gate"])[1])
            lines = [f'Implementation routine "{name}"', f"  check: {' && '.join(r['check'])}",
                     f"  implementation skills: {', '.join(r['skills']) or 'none'}",
                     f"  review gate: {r.get('review_gate') or 'Orchestra reviews'}"]
        elif kind in ("implementation-skill", "build-skill"):
            s = routines.parse_skill(text, target)
            if s["name"] != name:
                return ["the front matter's name must be the draft's name"], text, []
            for pattern in s["when"]:
                routines.glob_regex(pattern)
            lines = [f'Implementation skill "{name}": {s["applies"] or s["title"]}',
                     *(f"  {label}: {s[key].splitlines()[0]}" for key, label in
                       (("draft", "rules"), ("files", "files"), ("inventory", "inventory"), ("review", "review")) if s[key])]
        else:
            r = playbook.parse_rules(text, "build", require=True)
            lines = [f'Rules file "{name}": {r["title"]}', f"  files: {', '.join(e for e in r['files'].split())[:200]}",
                     f"  check: {' && '.join(r['check_commands'])}"]
    except (routines.RoutineError, playbook.PlaybookError) as exc:
        return [str(exc)], text, []
    return [], text, lines


def check(data_dir: Path, project: Path | None, kind: str, draft: dict) -> dict:
    problems, text, lines = _checked(data_dir, project, kind, draft)
    return {"problems": problems, "lines": lines, "draft": {"name": draft.get("name"), "text": text}}


def save(data_dir: Path, project: Path | None, kind: str, draft: dict) -> dict:
    """Writes a new one into your own folder; never over an existing file."""
    problems, text, _ = _checked(data_dir, project, kind, draft)
    if problems:
        return {"error": "; ".join(problems)}
    folder, suffix = KINDS[kind]
    target = data_dir / folder / f"{draft['name']}{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return {"error": f"there is already one named {draft['name']}"}
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    return {"path": str(target)}
