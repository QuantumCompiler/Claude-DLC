"""The staged playbook (Task 05): inventory -> brief -> draft -> check -> review -> fix, then report.

Two kinds of job run through it. A **port** (/foundry:run port) writes a target from one source. An **implementation**
(/foundry:implement, which a model or another skill may start) makes a change in place in an existing git
repository: the rules file names the files or area, and what changed is read from git.

The main model only dispatches. Each step's instructions come from here, through the hooks (after
an agent returns) or the check script (after a check), so the order is decided by plain code, not by
the model. Prompts for the agents are built by the pre-agent hook from this run's state: the main
model never has to write the brief (output tokens on the strong model are the dearest kind).
"""

from __future__ import annotations

import glob
import hashlib
import json
import re
import subprocess
import time
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import cost_gates, ledger, owns, plan_limit, qagate, routines, scope, stages
from .digest import key_of, locked_json, touch_registry

STAGES = ["inventory", "brief", "draft", "check", "review", "fix"]  # "fix" includes the final report
SECTION_KEYS = {"job": "job", "inventory": "inventory", "draft": "draft", "review": "review",
                "check": "check", "open questions": "open_questions"}
# An implementation's rules file: '## Files' names the area, '## Rules' (or '## Draft') holds the invariants.
BUILD_SECTION_KEYS = {**SECTION_KEYS, "files": "files", "rules": "draft", "review gate": "review_gate"}
REQUIRED = {"port": ("job", "check"), "build": ("job", "files", "check")}

CHECK_TIMEOUT_S = 1800   # one check command, before it is stopped
CHECK_WAIT_S = 480       # one call of the check script waits this long, under the Bash tool's 10-minute cap
MAX_ROUNDS_LIMIT = 6
MAX_AREA_FILES = 80
DIFF_INLINE_BYTES = 12_000


class PlaybookError(Exception):
    pass


def stage_pack(state: dict) -> dict:
    """The run's stage pack, as it was read when the run started."""
    if state.get("stage_pack"):
        return state["stage_pack"]
    try:
        return stages.load(stages.DEFAULT[state.get("kind", "port")])
    except stages.StageError as exc:
        raise PlaybookError(str(exc)) from None


def _load_pack(name: str) -> dict:
    try:
        return stages.load(name)
    except stages.StageError as exc:
        raise PlaybookError(str(exc)) from None


def agent_for(state: dict, role: str) -> str:
    return stage_pack(state)["agents"][role]


def stage_agents() -> set[str]:
    """Every stage agent of the installed packs: started only by a run."""
    return {a for pack in stages.installed() for a in pack["agents"].values()}


def _fill(state: dict, template: str, **slots) -> str:
    try:
        return stages.fill(stage_pack(state), template, **slots)
    except stages.StageError as exc:
        raise PlaybookError(str(exc)) from None


def _default(state: dict, key: str) -> str:
    return stage_pack(state).get("defaults", {}).get(key, "")


# ------------------------------------------------------------------ rules


def parse_rules(text: str, kind: str = "port", require: bool = True) -> dict:
    """A rules file: '# Title', then '## Job', '## Inventory', '## Draft', '## Review', '## Check'
    (commands, one per line, optionally in a code block) and '## Open questions'. An implementation's also has
    '## Files' (required: the files or area, one per line) and may call '## Draft' '## Rules'."""
    keys = BUILD_SECTION_KEYS if kind == "build" else SECTION_KEYS
    title = ""
    sections: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            name = line[3:].strip().lower()
            current = keys.get(name)
            if current is None:
                raise PlaybookError(f"Unknown section '## {line[3:].strip()}' in the rules file. "
                                    f"Known: {', '.join('## ' + k.title() for k in keys)}.")
            sections[current] = []
            continue
        if current:
            sections[current].append(line)
    rules = {k: "\n".join(v).strip() for k, v in sections.items()}
    for need in REQUIRED[kind] if require else ():
        if not rules.get(need):
            raise PlaybookError(f"The rules file needs a '## {need.title()}' section.")
    commands = [ln.strip() for ln in rules.get("check", "").splitlines()
                if ln.strip() and not ln.strip().startswith(("```", "#"))]
    if not commands and (require or "check" in rules):
        raise PlaybookError("The '## Check' section lists no commands.")
    rules["check_commands"] = commands
    rules["title"] = title or "Playbook job"
    for k in ("job", "inventory", "draft", "review", "open_questions", "files", "review_gate"):
        rules.setdefault(k, "")
    if kind == "build":
        rules["counsel_routine"], rules["persona_gates"] = parse_review_gates(rules["review_gate"])
        rules["qa"] = wants_qa(rules["review_gate"])
        rules["file_entries"] = file_entries(rules["files"])
        if not rules["file_entries"] and (require or rules["files"]):
            raise PlaybookError("The '## Files' section names no files.")
    return rules


GATE_LINE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]*)\s+([A-Za-z0-9_.-]+)")
PERSONA_BLOCKS = ("critical", "medium")  # the levels that stop a persona's gate; low only warns


QA_LINES = (("foundry", "qa"), ("counsel-review", "qa"))


def _gate_lines(text: str) -> list[str]:
    return [re.sub(r"^[-*+]\s+", "", ln.strip()).strip("`").strip() for ln in text.replace(";", "\n").splitlines()
            if ln.strip() and not ln.strip().startswith(("```", "#"))]


def wants_qa(text: str) -> bool:
    """Whether a review gate lists QA: the line 'foundry qa', which comes last."""
    lines = _gate_lines(text)
    found = [i for i, ln in enumerate(lines) if tuple(ln.split()) in QA_LINES]
    if found and found != [len(lines) - 1]:
        raise PlaybookError("'## Review gate': 'foundry qa' is one line and comes last.")
    return bool(found)


def parse_review_gates(text: str) -> tuple[str | None, list[dict]]:
    """'## Review gate' -> (the Foundry routine or None, the persona gates in order). Foundry's line, when there is
    one, comes first: 'foundry sovereign' then 'atelier ui-review'. A persona gate is {'persona', 'routine'}. A last
    line 'foundry qa' is QA (`wants_qa`), never a review routine."""
    lines = _gate_lines(text)
    if wants_qa(text):
        lines = lines[:-1]
    counsel, extra = None, []
    for i, line in enumerate(lines):
        m = GATE_LINE.fullmatch(line)
        if not m:
            raise PlaybookError("'## Review gate' takes lines of '<plugin> <routine>', such as 'foundry sovereign' "
                                "('counsel-review <routine>' still works), then a persona's gate such as 'atelier ui-review'.")
        who, routine = m.groups()
        if who in ("foundry", "counsel-review"):
            if i or counsel:
                raise PlaybookError("'## Review gate': Foundry's gate is one line and comes first; a persona's gates follow it.")
            counsel = routine
        else:
            extra.append({"persona": who, "routine": routine})
    seen = [(g["persona"], g["routine"]) for g in extra]
    if len(set(seen)) != len(seen):
        raise PlaybookError("'## Review gate' names the same gate twice.")
    return counsel, extra


def parse_review_gate(text: str) -> str | None:
    """'## Review gate' -> the Foundry routine it names ('foundry sovereign' -> 'sovereign'); None when it names none."""
    return parse_review_gates(text)[0]


def check_persona_gates(extra: list[dict]) -> None:
    """A persona's gate runs only if that persona is installed, lists the routine under `gates` and has a job pack
    of the same name. Raises PlaybookError, so that a gate that cannot run is never taken for a pass."""
    from . import personas  # late: personas imports settings

    for g in extra:
        root = personas.find(g["persona"])
        label = f"{g['persona']} {g['routine']}"
        if root is None:
            raise PlaybookError(f"Review gate '{label}': no persona {g['persona']} is installed or beside Orchestra.")
        try:
            meta = json.loads((root / "persona.json").read_text())
        except (OSError, ValueError):
            raise PlaybookError(f"Review gate '{label}': {g['persona']}'s persona.json cannot be read.") from None
        if g["routine"] not in (meta.get("gates") or []):
            raise PlaybookError(f"Review gate '{label}': {g['persona']} does not list {g['routine']} under its gates.")
        if not isinstance((meta.get("jobs") or {}).get(g["routine"]), str):
            raise PlaybookError(f"Review gate '{label}': {g['persona']} has no job pack named {g['routine']}.")


def file_entries(text: str) -> list[str]:
    """'## Files' lines -> paths, folders or globs. '- `Sources/A.swift`: why' gives 'Sources/A.swift'."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("```", "#")):
            continue
        s = re.sub(r"^[-*+]\s+", "", s)
        m = re.match(r"`([^`]+)`", s)
        path = m.group(1) if m else re.split(r"\s+(?:[-–—:(]|#)", s, maxsplit=1)[0].split()[0]
        path = path.rstrip(":,")
        if path and path not in out:
            out.append(path)
    return out


# ------------------------------------------------------------------ state


def state_file(data_dir: Path, session_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", session_id or "unknown")
    return data_dir / "playbook" / f"{safe}.json"


def load(data_dir: Path, session_id: str) -> dict | None:
    try:
        return json.loads(state_file(data_dir, session_id).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def update(data_dir: Path, session_id: str):
    return locked_json(state_file(data_dir, session_id), None)


def run_dir(data_dir: Path, session_id: str, run_id: str | None = None) -> Path:
    """This run's folder (inventory, brief, check logs, diff, report). Runs from before run ids share one."""
    d = data_dir / "playbook" / re.sub(r"[^A-Za-z0-9_-]", "-", session_id)
    if run_id:
        d = d / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_run_dir(state: dict, data_dir: Path) -> Path:
    return run_dir(data_dir, state["session"], state.get("run_id"))


def _new_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:6]


def _stamp_project(state: dict, data_dir: Path) -> None:
    """Carry the project's key beside its path, and in the run's own folder (the session's state file is replaced by
    its next run, the folder stays). A failure only leaves the key out."""
    key = key_of(state.get("project"))
    if not key:
        return
    state["project_key"] = key
    try:
        folder = state_run_dir(state, data_dir)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "project_key").write_text(key + "\n")
    except OSError:
        pass


def take_pack(argv: list[str]) -> tuple[str | None, list[str]]:
    """(--pack's value or None, the other arguments)."""
    rest, pack = [], None
    i = 0
    while i < len(argv):
        if argv[i] == "--pack" and i + 1 < len(argv):
            pack = argv[i + 1]
            i += 2
            continue
        if argv[i].startswith("--pack="):
            pack = argv[i].split("=", 1)[1]
        else:
            rest.append(argv[i])
        i += 1
    return pack, rest


def parse_args(argv: list[str]) -> tuple[str, str, str]:
    rest, rules = [], None
    i = 0
    while i < len(argv):
        if argv[i] == "--rules" and i + 1 < len(argv):
            rules = argv[i + 1]
            i += 2
            continue
        if argv[i].startswith("--rules="):
            rules = argv[i].split("=", 1)[1]
            i += 1
            continue
        rest.append(argv[i])
        i += 1
    if len(rest) != 2 or not rules:
        raise PlaybookError("Usage: /orchestra:conduct port <source> <target> --rules <file>")
    return rest[0], rest[1], rules


def start(data_dir: Path, session_id: str, project: Path, argv: list[str], settings: dict) -> dict:
    pack_name, argv = take_pack(argv)
    source, target, rules_path = parse_args(argv)
    rp = (project / rules_path).resolve()
    sp = (project / source).resolve()
    if not rp.is_file():
        raise PlaybookError(f"No rules file at {rules_path}.")
    if not sp.exists():
        raise PlaybookError(f"No source at {source}.")
    rules = parse_rules(rp.read_text())
    pack = _load_pack(pack_name or stages.DEFAULT["port"])
    state = {
        "schema": 1, "session": session_id, "project": str(project), "started": _now(),
        "source": source, "source_abs": str(sp), "target": target, "target_abs": str((project / target).resolve()),
        "rules_path": rules_path, "rules": rules, "max_rounds": settings["playbook.max_fix_rounds"],
        "max_usd": default_cap(pack.get("max_usd"), settings), "confirm_step_up": bool(settings.get("playbook.confirm_step_up")),
        "rounds": 0, "fails_in_row": 0, "stepped_up": False, "reviews": 0, "changed_since_review": False,
        "checks": [], "review_history": [], "rounds_log": [], "opened_originals": [], "max_reviews": settings["playbook.max_reviews"],
        "inventory_path": None, "brief_path": None, "done": False, "outcome": None,
        "kind": "port", "run_id": _new_run_id(), "check_timeout_s": settings.get("playbook.check_timeout_s", CHECK_TIMEOUT_S),
        "check_wait_s": settings.get("playbook.check_wait_s", CHECK_WAIT_S),
        "stage_pack": pack, "next": {"agent": pack["agents"]["inventory"], "mode": "inventory"},
    }
    cost_gates.start_limits(state, settings, data_dir)
    _stamp_project(state, data_dir)
    with update(data_dir, session_id) as box:
        box["data"] = state
    touch_registry(data_dir, state["project"], counts=True)
    return state


# ------------------------------------------------------------------ build: a change in place


BUILD_USAGE = ("Usage: /foundry:implement --rules <file> | --routine <name> [--job <file>] [--files a,b] [--rules <file>]; "
               "options [--root <dir>] [--max-rounds <n>] [--max-usd <dollars>] [--confirm-step-up] "
               "[--check-timeout <seconds>] [--counsel <routine>] [--owns enforce] [--fix-levels <level,level>] "
               "[--require-review] [--ticket <number or file>]")


def parse_build_args(argv: list[str]) -> dict:
    opts = {"rules": None, "root": None, "max_rounds": None, "check_timeout": None, "counsel": None,
             "routine": None, "job": None, "files": None, "max_usd": None, "confirm_step_up": False, "owns": None,
             "fix_levels": None, "require_review": False, "ticket": None}
    names ={"--ticket": "ticket", "--max-usd": "max_usd","--rules": "rules", "--root": "root", "--max-rounds": "max_rounds", "--check-timeout": "check_timeout",
             "--counsel": "counsel", "--routine": "routine", "--job": "job", "--files": "files", "--owns": "owns",
             "--fix-levels": "fix_levels"}
    i = 0
    while i < len(argv):
        a = argv[i]
        key, value = None, None
        if a == "--confirm-step-up":
            opts["confirm_step_up"] = True
            i += 1
            continue
        if a == "--require-review":
            opts["require_review"] = True
            i += 1
            continue
        if a in names and i + 1 < len(argv):
            key, value = names[a], argv[i + 1]
            i += 2
        elif "=" in a and a.split("=", 1)[0] in names:
            key, value = names[a.split("=", 1)[0]], a.split("=", 1)[1]
            i += 1
        else:
            raise PlaybookError(f"Unexpected argument {a!r}. {BUILD_USAGE}")
        opts[key] = value
    if not opts["rules"] and not opts["routine"]:
        raise PlaybookError(BUILD_USAGE)
    if (opts["job"] or opts["files"]) and not opts["routine"]:
        raise PlaybookError("--job and --files go with --routine; without one, the rules file holds the job and files. "
                            + BUILD_USAGE)
    if opts["owns"] not in (None, owns.ENFORCE):
        raise PlaybookError(f"--owns takes only 'enforce' (a run can require the check, never lower it), "
                            f"not {opts['owns']!r}.")
    levels = [] if opts["fix_levels"] is None else [x.strip() for x in opts["fix_levels"].split(",")]
    if any(x not in LEVELS for x in levels):
        raise PlaybookError(f"--fix-levels takes {', '.join(LEVELS)}, separated by commas, not {opts['fix_levels']!r}.")
    opts["fix_levels"] = levels
    opts["files"] = [f.strip() for f in (opts["files"] or "").split(",") if f.strip()]
    if opts["max_usd"] is not None:
        try:
            opts["max_usd"] = Decimal(str(opts["max_usd"]).lstrip("$"))
        except InvalidOperation:
            raise PlaybookError(f"--max-usd needs a dollar amount, not {opts['max_usd']!r}.") from None
        if not opts["max_usd"].is_finite() or opts["max_usd"] < 0:
            raise PlaybookError("--max-usd must be 0 (no limit) or more.")
    for key, low, high in (("max_rounds", 1, MAX_ROUNDS_LIMIT), ("check_timeout", 30, 4 * 3600)):
        if opts[key] is not None:
            try:
                n = int(opts[key])
            except ValueError:
                raise PlaybookError(f"--{key.replace('_', '-')} needs a whole number, not {opts[key]!r}.") from None
            if not low <= n <= high:
                raise PlaybookError(f"--{key.replace('_', '-')} must be between {low} and {high}.")
            opts[key] = n
    return opts


def _git(root: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if r.returncode != 0:
        raise PlaybookError(f"git {' '.join(args)} failed in {root}: {r.stderr.strip()[:300]}")
    return r.stdout


def git_root(start: Path) -> Path | None:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start, capture_output=True, text=True)
    return Path(r.stdout.strip()).resolve() if r.returncode == 0 and r.stdout.strip() else None


def expand_area(root: Path, entries: list[str]) -> tuple[list[str], list[str]]:
    """'## Files' entries -> (existing files, tracked or not ignored; paths still to be created)."""
    existing, new = [], []
    for e in entries:
        if Path(e).is_absolute() or ".." in Path(e).parts:
            raise PlaybookError(f"'## Files' entry {e!r} must be a path inside the repository, relative to its root.")
        p = root / e
        if p.is_file():
            hits = [e]
        elif p.is_dir() or glob.has_magic(e):
            listed = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", e)
            hits = sorted(x for x in listed.split("\0") if x)
            if not hits and glob.has_magic(e):
                raise PlaybookError(f"'## Files' entry {e!r} matches no file.")
        else:
            new.append(e)
            continue
        existing += [h for h in hits if h not in existing]
    if len(existing) > MAX_AREA_FILES:
        raise PlaybookError(f"'## Files' covers {len(existing)} files, over the limit of {MAX_AREA_FILES}: "
                            "name the files the job touches rather than whole folders.")
    if not existing:
        raise PlaybookError("None of the '## Files' entries exists yet, so there is nothing to take an inventory of. "
                            "Name at least one existing file the change touches or follows.")
    return existing, new


def _dirty(root: Path) -> dict[str, str | None]:
    """Paths that differ from HEAD (changed, staged, new or deleted) -> a hash of their content now."""
    out = {}
    raw = _git(root, "status", "--porcelain", "-z", "--untracked-files=all")
    items = raw.split("\0")
    i = 0
    while i < len(items):
        item = items[i]
        i += 1
        if len(item) < 4:
            continue
        status, path = item[:2], item[3:]
        if "R" in status or "C" in status:
            i += 1  # the next item is the old name
        out[path] = _hash(root / path)
    return out


def _hash(p: Path) -> str | None:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except (FileNotFoundError, IsADirectoryError):
        return None


def start_build(data_dir: Path, session_id: str, cwd: Path, argv: list[str], settings: dict) -> dict:
    pack_name, argv = take_pack(argv)
    opts = parse_build_args(argv)
    base = Path(opts["root"]).expanduser() if opts["root"] else cwd
    if not base.is_absolute():
        base = cwd / base
    root = git_root(base) if base.is_dir() else None
    if root is None:
        raise PlaybookError(f"{base} is not inside a git repository: an implementation reads what changed from git.")
    rp = _find(opts["rules"], root, cwd, "rules file") if opts["rules"] else None
    routine_info = None
    if opts["routine"]:
        rules, routine_info = _routine_rules(opts, root, cwd, rp, data_dir)
        routine = routine_info.pop("_routine")
    else:
        rules, routine = parse_rules(rp.read_text(), "build"), {}
    pid = routines.persona_of(routine["name"]) if routine else None
    if opts["owns"] and not pid:
        raise PlaybookError("--owns enforce cannot be checked: only a run of a persona's routine "
                            "(--routine <persona>:<name>) has files it owns.")
    named = routine_info.pop("_named") if routine_info else []
    area, new = expand_area(root, rules["file_entries"])
    pack = _load_pack(routine.get("pack") or pack_name or stages.DEFAULT["build"])
    head = _git(root, "rev-parse", "--verify", "HEAD").strip()
    max_rounds = next(v for v in (opts["max_rounds"], routine.get("max_rounds"), settings["playbook.max_fix_rounds"])
                      if v is not None)
    state = {
        "schema": 2, "kind": "build", "run_id": _new_run_id(), "session": session_id, "project": str(root),
        "started": _now(), "rules_path": str(rp) if rp else None, "rules": rules, "area": area, "area_new": new,
        "base_commit": head, "dirty_at_start": {},
        "max_rounds": max_rounds, "max_reviews": settings["playbook.max_reviews"],
        "max_usd": (_limit_usd(opts["max_usd"]) if opts["max_usd"] is not None
                    else default_cap(pack.get("max_usd"), settings)),
        "confirm_step_up": bool(opts["confirm_step_up"] or settings.get("playbook.confirm_step_up")),
        "check_timeout_s": (opts["check_timeout"] or routine.get("check_timeout")
                            or settings.get("playbook.check_timeout_s", CHECK_TIMEOUT_S)),
        "check_wait_s": settings.get("playbook.check_wait_s", CHECK_WAIT_S),
        "rounds": 0, "fails_in_row": 0, "stepped_up": False, "reviews": 0, "changed_since_review": False,
        "checks": [], "review_history": [], "rounds_log": [], "opened_originals": [],
        "inventory_path": None, "brief_path": None, "done": False, "outcome": None,
        "stage_pack": pack, "next": {"agent": pack["agents"]["inventory"], "mode": "inventory"},
    }
    if routine_info:
        state["routine"] = routine_info
    counsel = opts["counsel"] or rules.get("counsel_routine")
    review_required = opts["require_review"] or routine.get("review_required", False)
    if review_required and not counsel:
        raise PlaybookError("The run could not start: it requires Foundry's review and names no Foundry gate. Add "
                            "'foundry <routine>' under the rules file's '## Review gate' or as the routine's "
                            "review_gate, or give --counsel <routine>.")
    if counsel:
        if counsel == "qa":
            raise PlaybookError("--counsel qa is not a review: QA is the line 'foundry qa' in the review gate.")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", counsel):
            raise PlaybookError(f"--counsel needs a Foundry routine name, not {counsel!r}.")
        # the review stage becomes a Foundry gate (orchestra_core/runner.py runs it)
        state["gate"] = {"routine": counsel,
                         "fix_levels": gate_fix_levels(settings, routine.get("gate_fix_levels", []), opts["fix_levels"]),
                         "runs": [], "fell_back": None}
        if review_required:
            state["gate"]["required"] = True
        # a fix the gate asked for is reviewed again by the gate, so the gate may run more than once
        state["max_reviews"] = max(state["max_reviews"], settings.get("playbook.counsel_max_reviews", 3))
    elif routine.get("review") == "skip":
        state["max_reviews"] = 0  # the check alone decides; a gate, when one is asked for, still runs
    extra = rules.get("persona_gates") or []
    if extra:
        check_persona_gates(extra)  # a gate that cannot run stops the start: it is never taken for a pass
        # each runs, in order, once the review before it passes; low findings only warn
        state["pgates"] = [{**g, "blocks": list(PERSONA_BLOCKS), "runs": [], "verdict": None} for g in extra]
        state["max_reviews"] = max(state["max_reviews"], settings.get("playbook.counsel_max_reviews", 3)) + len(extra)
    if rules.get("qa"):
        if not opts["ticket"]:
            raise PlaybookError("The run could not start: its review gate lists 'foundry qa', which tests a ticket. "
                                "Give --ticket <number or file>.")
        try:
            ticket, file = qagate.ticket_file(root, opts["ticket"], cwd)
        except qagate.QaGateError as exc:
            raise PlaybookError(f"The run could not start: {exc}.") from None
        state["qa"] = {"ticket": ticket, "file": str(file), "sha256": qagate.digest(file), "runs": [], "verdict": None}
        if state["max_reviews"]:  # every fix QA asks for is reviewed again before QA sees it
            state["max_reviews"] += max_rounds
    elif opts["ticket"]:
        raise PlaybookError("--ticket goes only with a build whose review gate lists 'foundry qa': this one does not, "
                            "so no QA would run.")
    cost_gates.start_limits(state, settings, data_dir)
    _stamp_project(state, data_dir)
    rules_rel = _rules_rel(state)
    state["dirty_at_start"] = {k: v for k, v in _dirty(root).items() if k != rules_rel}
    if routine.get("inventory") == "skip":
        after_inventory(state, "(No inventory: routine " + routine["name"] + " skips it. Read the files listed under "
                        "Files and area yourself before changing them.)", data_dir)
    if pid:
        required = owns.ENFORCE in (opts["owns"], routine.get("owns"))
        record = owns.begin(root, pid, settings, required, named)
        if record:
            if record["mode"] == owns.ENFORCE and record["error"]:
                raise PlaybookError(f"The run could not start: the owns check is required and cannot run: "
                                    f"{record['error']}.")
            state["owns"] = record
    with update(data_dir, session_id) as box:
        old = box["data"]
        if isinstance(old, dict) and not old.get("done"):
            state["replaced_unfinished"] = old.get("rules", {}).get("title")
        box["data"] = state
    touch_registry(data_dir, state["project"], counts=True)
    return state


def _find(given: str, root: Path, cwd: Path, what: str) -> Path:
    p = Path(given).expanduser()
    p = p if p.is_absolute() else (root / p if (root / p).is_file() else cwd / p)
    if not p.is_file():
        raise PlaybookError(f"No {what} at {given} (looked in {root} and {cwd}).")
    return p


def _routine_rules(opts: dict, root: Path, cwd: Path, rp: Path | None, data_dir: Path) -> tuple[dict, dict]:
    """An implementation by routine: its rules, and what the report says about the routine and its skills."""
    try:
        routine = routines.load(opts["routine"], root, data_dir, kind="build")
        rf = parse_rules(rp.read_text(), "build", require=False) if rp else None
        job, title, jp = "", "", None
        if opts["job"]:
            jp = _find(opts["job"], root, cwd, "job file")
            title, job = routines.read_job(jp.read_text(), routine.get("job_drop_sections", []))
        entries = list(dict.fromkeys(routine.get("files", []) + opts["files"] + (rf or {}).get("file_entries", [])))
        if not entries:
            raise PlaybookError("The implementation names no files: give --files a,b, or list them in the routine or a rules file.")
        known = routines.skills(root, data_dir, routines.persona_of(routine["name"]))
        existing, new = expand_area(root, entries)
        used, left = routines.pick_skills(routine, known, existing + new)
        rules = routines.build_rules(routine, used, job, title, opts["files"], rf)
    except routines.RoutineError as exc:
        raise PlaybookError(str(exc)) from None
    info = {"name": routine["name"], "source": routine["source"], "path": routine["path"],
            "skills": [s["name"] for s in used], "left_out": left, "job_path": str(jp) if jp else None,
            "notice": routine.get("notice"), "_routine": routine,
            # what the user named for the run (not the routine's own files), for the owns check
            "_named": opts["files"] + (rf or {}).get("file_entries", []) + ([str(jp)] if jp else [])}
    return rules, info


def changed_files(state: dict) -> list[str]:
    """Files this run changed: differing from HEAD now and not exactly as they were when the run started."""
    root = Path(state["project"])
    before = state.get("dirty_at_start", {})
    now = _dirty(root)
    out = [p for p, h in now.items() if p not in before or before[p] != h]
    out += [p for p, h in before.items() if p not in now]  # put back as HEAD has it
    return sorted(set(out) - {_rules_rel(state)})


def _rules_rel(state: dict) -> str | None:
    """The rules file's path in the repository, if it is kept there: never counted as a change."""
    try:
        return str(Path(state["rules_path"]).resolve().relative_to(Path(state["project"]).resolve()))
    except (KeyError, ValueError, TypeError):
        return None


def routine_lines(state: dict) -> list[str]:
    """What the start output and the report say about an implementation's routine."""
    r = state.get("routine")
    if not r:
        return []
    out = [f"Routine: {r['name']} ({r['source']}); implementation skills: {', '.join(r['skills']) or 'none'}"]
    if r.get("notice"):
        out.append(f"  {r['notice']}")
    if r.get("left_out"):
        out.append(f"  left out by their 'when' (no file in the area matches): {', '.join(r['left_out'])}")
    return out


def write_diff(state: dict, data_dir: Path) -> tuple[str, str]:
    """The run's changes as a patch file; returns (path, patch text)."""
    root = Path(state["project"])
    files = changed_files(state)
    tracked = set(_git(root, "ls-files", "-z", "--", *files).split("\0")) - {""} if files else set()
    patch = _git(root, "diff", "HEAD", "--", *sorted(tracked)) if tracked else ""
    for f in files:
        if f not in tracked and (root / f).is_file():
            r = subprocess.run(["git", "diff", "--no-index", "--", "/dev/null", f], cwd=root, capture_output=True, text=True)
            patch += r.stdout
    path = state_run_dir(state, data_dir) / f"diff-{len(state['checks'])}.patch"
    path.write_text(patch)
    return str(path), patch


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ------------------------------------------------------------------ instructions


def instruction(state: dict, data_dir: Path) -> str:
    nxt = state["next"]
    if nxt.get("agent"):
        word = {"inventory": "INVENTORY", "draft": "DRAFT", "fix": "FIX", "step_up": "FIX", "review": "REVIEW"}[nxt["mode"]]
        return (f"Orchestra playbook, next step: call the Agent tool with subagent_type \"{nxt['agent']}\" "
                f"and prompt \"{word}\" (one word; Orchestra fills in the brief), in the foreground if you can. "
                "If it is launched in the background instead, wait for its completion notice, then run with Bash, "
                f"exactly: `{next_command(state, data_dir)}`, and follow what it prints. Do nothing else in between.")
    if nxt.get("check"):
        return ("Orchestra playbook, next step: run the check with Bash, with timeout 600000, exactly: "
                f"`{check_command(state, data_dir)}`. If it says the check is still running, run the same "
                "command again.")
    return ("Orchestra playbook, next step: the run is over (" + (state.get("outcome") or "") + "). "
            f"Run with Bash, exactly: `{report_command(state, data_dir)}`, and give its output as your final "
            "report, unchanged. Do not change any file.")


def check_command(state: dict, data_dir: Path) -> str:
    root = Path(__file__).resolve().parents[1]
    return f'python3 "{root / "playbook_check.py"}" "{data_dir}" "{state["session"]}"'


def next_command(state: dict, data_dir: Path) -> str:
    root = Path(__file__).resolve().parents[1]
    return f'python3 "{root / "orchestra.py"}" --data "{data_dir}" playbook-next --session "{state["session"]}"'


def waiting_instruction(state: dict, data_dir: Path) -> str:
    mode = (state.get("pending_agent") or {}).get("mode", "stage")
    return (f"Orchestra playbook: the {mode} agent is running in the background. Do nothing else: wait for its "
            f"completion notice, then run with Bash, exactly: `{next_command(state, data_dir)}`, and follow what "
            "it prints. If the notice says the agent was stopped or killed, not finished, add ` --stopped` to "
            "that command instead.")


def report_command(state: dict, data_dir: Path) -> str:
    root = Path(__file__).resolve().parents[1]
    return f'python3 "{root / "orchestra.py"}" --data "{data_dir}" playbook-report --session "{state["session"]}"'


# ------------------------------------------------------------------ transitions


def complete_agent(state: dict, text: str, data_dir: Path, break_draft: bool = False,
                   settings: dict | None = None) -> dict:
    """Apply the pending stage agent's final text and move the run on: the one place a stage ends,
    whether its result came from the Agent tool (foreground) or from SubagentStop (background).
    With `settings`, an implementation's draft or fix stage is then checked by the Scope gate, which may end the run.
    Returns what happened, for the caller's log and reply."""
    mode = state["pending_agent"]["mode"]
    state["pending_agent"] = None
    out = {"mode": mode, "bytes": len(text), "replaced": None, "broken": None}
    if mode == "inventory":
        after_inventory(state, text, data_dir)
        out["replaced"] = (f"Inventory saved ({len(text.splitlines())} lines) to {state['inventory_path']}; "
                           f"brief built at {state['brief_path']}.")
    elif mode == "review":
        verdict, issues = parse_review(text)
        after_review(state, verdict, issues)
    else:
        after_draft(state, mode)
        if break_draft and mode in ("draft", "fix"):
            out["broken"] = break_target(state)
        if settings is not None and state.get("kind") == "build" and mode in scope.STAGE_MODES:
            outcome = scope.after_stage(state, settings, data_dir, lambda: changed_files(state))
            if outcome:
                _finish(state, outcome)
    if settings is not None:
        plan_limit_stop(state, settings, data_dir)
    return out


def default_cap(pack_cap, settings: dict) -> str | None:
    """The cap of a run given no --max-usd: the lower of the pack's `max_usd` and the user's own limit, so a plugin's
    default never raises a limit the user set. The user's limit is `playbook.max_usd`, else `gates.budget.cap_usd`
    (modes ask and enforce), which is how those two already rank."""
    budget = {"max_usd": None, "max_rounds": 0}  # start_limits also tightens max_rounds: not used here
    cost_gates.start_limits(budget, settings)
    user = _limit_usd(settings.get("playbook.max_usd")) or budget["max_usd"]
    caps = [c for c in (_limit_usd(pack_cap), user) if c]
    return min(caps, key=Decimal) if caps else None


def _limit_usd(value) -> str | None:
    """A dollar limit as stored in the run: text of a positive amount, or None for no limit (0, empty, bad)."""
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return str(d) if d.is_finite() and d > 0 else None


def limits(state: dict) -> dict:
    """What a run's limits are and how much of each is used, for the Gates session and the status views to read.
    `max_usd` is None for no limit; `spent_usd` is the last figure the runner priced (None until the first stage
    is about to start); `paused` is the question the run waits on, or None."""
    spent = state.get("spent_usd")
    max_usd = state.get("max_usd")
    return {"max_usd": max_usd, "spent_usd": spent,
            "left_usd": str(Decimal(max_usd) - Decimal(spent)) if max_usd and spent is not None else None,
            "budget_spent": bool(max_usd and spent is not None and Decimal(spent) >= Decimal(max_usd)),
            "rounds": state.get("rounds", 0), "max_fix_rounds": state.get("max_rounds"),
            "fix_rounds_left": max(0, state.get("max_rounds", 0) - state.get("rounds", 0)),
            "stepped_up": bool(state.get("stepped_up")), "confirm_step_up": bool(state.get("confirm_step_up")),
            "step_up_confirmed": bool(state.get("step_up_confirmed")),
            "step_up_next": (state.get("next") or {}).get("mode") == "step_up",
            "paused": state.get("paused")}


def budget_stop(state: dict, spent: Decimal) -> bool:
    """Record what the run has spent; end it, before its next stage starts, when that is the budget or more.
    The outcome starts with `budget:`. True when the run was ended."""
    state["spent_usd"] = str(spent)
    max_usd = state.get("max_usd")
    if state.get("done") or not max_usd or spent < Decimal(max_usd):
        return False
    if state.get("pending_agent"):
        give_back_pending(state)
    state["budget_stopped"] = True
    _finish(state, f"budget: the run has spent {ledger.usd(spent)} of its {ledger.usd(Decimal(max_usd))} budget; "
                   "no stage was started after that")
    return True


def step_up_pause(state: dict) -> bool:
    """Pause, before the step-up to the session's model, when the run asks first and has not been answered.
    True when the run is now waiting."""
    if not state.get("confirm_step_up") or state.get("step_up_confirmed") or state.get("paused"):
        return bool(state.get("paused"))
    if (state.get("next") or {}).get("mode") != "step_up":
        return False
    state["paused"] = {"kind": "step_up", "since": _now(), "rounds": state["rounds"], "max_rounds": state["max_rounds"],
                       "question": f"The check failed {state['fails_in_row']} times in a row. Step up to the session's "
                                   "model for fix round %d of %d? It costs more than the mid-tier fix."
                                   % (state["rounds"] + 1, state["max_rounds"]),
                       "options": ["yes: step up", "no: end the run here"]}
    return True


def answer_pause(state: dict, yes: bool) -> str:
    """Apply the answer to a pause. Returns what happened."""
    pause = state.get("paused")
    if not pause:
        raise PlaybookError("the run is not waiting for an answer")
    state["paused"] = None
    if yes:
        state["step_up_confirmed"] = True
        return "step-up confirmed"
    _finish(state, "the step-up to the session's model was declined; the run ended before it")
    return "step-up declined"


def plan_limit_stop(state: dict, settings: dict | None, data_dir: Path) -> bool:
    """End the run before its next agent stage when the Plan-limit gate says so (the stage that just ran has already
    finished, so none is cut). The outcome starts with `plan-limit:`. Never raises; True when the run was ended."""
    try:
        if settings is None or state.get("done") or not (state.get("next") or {}).get("agent"):
            return False
        outcome = plan_limit.engine_stop(state, settings, data_dir)
        if not outcome:
            return False
        if state.get("pending_agent"):
            give_back_pending(state)
        _finish(state, outcome)
        return True
    except Exception:
        return False


def release_limit_stop(state: dict, settings: dict | None, data_dir: Path) -> bool:
    """For Orchestra's own runner: end the run before its next stage when Autonomous Mode's release limit holds it
    (the stage that just ran has finished). A run the session relays is held at its Agent call instead, so a yes is
    asked for once. The outcome starts with `release-limit:`. True when the run was ended."""
    nxt = state.get("next") or {}
    if settings is None or state.get("done") or not (nxt.get("agent") or nxt.get("qa")
                                                     or nxt.get("persona_gate") is not None):
        return False
    from . import gates  # late: only the mode needs it

    why = gates.release_stop(data_dir, state.get("project") or ".", settings, "a new stage", state.get("session", ""))
    if not why:
        return False
    if state.get("pending_agent"):
        give_back_pending(state)
    _finish(state, f"release-limit: {why}")
    return True


def escalation_stop(state: dict, settings: dict | None, data_dir: Path) -> bool:
    """The Escalation gate, before the step-up to the session's model: end the run when the gate does not allow the
    step-up (outcome starts `escalation:`), or turn on this run's confirm_step_up (`ask_above`). Never raises;
    True when the run was ended."""
    try:
        outcome = cost_gates.escalation_check(state, settings, data_dir)
        if not outcome:
            return False
        if state.get("pending_agent"):
            give_back_pending(state)
        _finish(state, outcome)
        return True
    except Exception:
        return False


def give_back_pending(state: dict) -> None:
    """The pending agent produced nothing: forget it, and give back the round it opened."""
    mode = state["pending_agent"]["mode"]
    state["pending_agent"] = None
    if mode in ("fix", "step_up"):
        state["rounds"] -= 1
        state["rounds_log"].pop()


def after_inventory(state: dict, text: str, data_dir: Path) -> None:
    d = state_run_dir(state, data_dir)
    inv = d / "inventory.md"
    inv.write_text(text)
    state["inventory_path"] = str(inv)
    brief = d / "brief.md"
    brief.write_text(build_change_brief(state, text) if state.get("kind") == "build" else build_brief(state, text))
    state["brief_path"] = str(brief)
    state["next"] = {"agent": agent_for(state, "draft"), "mode": "draft"}


def after_draft(state: dict, mode: str) -> None:
    state["changed_since_review"] = True
    for g in state.get("pgates") or []:
        g["verdict"] = None  # changed code goes past every persona gate again
    if state.get("qa"):
        state["qa"]["verdict"] = None  # and past QA
    state["next"] = {"check": True}


def after_check(state: dict, ok: bool, code: int, summary: str, log: str) -> None:
    state["checks"].append({"ok": ok, "exit": code, "summary": summary[-4000:], "log": log, "t": _now()})
    if ok:
        state["fails_in_row"] = 0
        if state["changed_since_review"] and state["reviews"] < state.get("max_reviews", 1):
            state["next"] = {"agent": agent_for(state, "review"), "mode": "review"}
        elif state.get("qa") and not state.get("max_reviews"):  # the routine skips the review: QA still runs
            _to_qa(state)
        else:
            _finish(state, "check passed; review limit reached" if state["reviews"] else "check passed")
        return
    state["fails_in_row"] += 1
    if state["rounds"] >= state["max_rounds"]:
        _finish(state, f"check still failing after {state['rounds']} fix rounds" + cost_gates.ask_rounds_text(state))
    elif state["fails_in_row"] >= 2 and not state["stepped_up"]:
        state["next"] = {"agent": agent_for(state, "step_up"), "mode": "step_up"}
    else:
        state["next"] = {"agent": agent_for(state, "draft"), "mode": "fix"}


def after_review(state: dict, verdict: str, issues: str) -> None:
    state["reviews"] += 1
    state["changed_since_review"] = False
    state["review_history"].append({"verdict": verdict, "issues": issues[:6000], "t": _now()})
    if verdict == "pass" and state.get("pgates"):
        if state.get("one_turn"):
            state["next"] = {"persona_gate": 0, "mode": "review"}
        else:  # only Orchestra's runner runs a persona's gate: no run ends as passed without it
            state["aborted"] = True
            _finish(state, "the persona review gate runs only in one-turn builds, so it did not run")
    elif verdict == "pass" and state.get("qa"):
        _to_qa(state)
    elif verdict == "pass":
        _finish(state, "check passed and the reviewer accepted the draft")
    elif state["rounds"] < state["max_rounds"]:
        state["next"] = {"agent": agent_for(state, "draft"), "mode": "fix", "from": "review"}
    else:
        _finish(state, "the reviewer asked for changes but no fix rounds are left" + cost_gates.ask_rounds_text(state))


def after_persona_gate(state: dict, i: int, verdict: str, issues: str) -> None:
    """A persona gate's verdict: the next gate, the end of the run, or a fix round that goes back through the check
    and every review."""
    g = state["pgates"][i]
    g["verdict"] = verdict
    if verdict == "pass":
        if i + 1 < len(state["pgates"]):
            state["next"] = {"persona_gate": i + 1, "mode": "review"}
        elif state.get("qa"):
            _to_qa(state)
        else:
            _finish(state, "check passed and the reviewer and the persona gates accepted the draft")
        return
    state["reviews"] += 1
    state["changed_since_review"] = False
    state["review_history"].append({"verdict": verdict, "issues": f"[{g['persona']} {g['routine']}]\n{issues}"[:6000], "t": _now()})
    if state["rounds"] < state["max_rounds"]:
        state["next"] = {"agent": agent_for(state, "draft"), "mode": "fix", "from": "review"}
    else:
        _finish(state, f"the {g['persona']} gate asked for changes but no fix rounds are left" + cost_gates.ask_rounds_text(state))


def _to_qa(state: dict) -> None:
    if state.get("one_turn"):
        state["next"] = {"qa": True, "mode": "review"}
    else:  # only Orchestra's runner runs QA: no run ends as passed without it
        state["aborted"] = True
        _finish(state, "QA runs only in one-turn builds, so it did not run")


def after_qa(state: dict, result: dict) -> None:
    """QA's verdict (qagate.check): the end of the run, or a fix round that goes back through the check, every review
    and QA. Could not check ends the run: neither a pass nor a failure."""
    state["qa"]["runs"].append(result)
    state["qa"]["verdict"] = result["verdict"]
    state["qa_usd"] = str(Decimal(state.get("qa_usd") or "0") + Decimal(result["cost"]))
    if result["verdict"] == "pass":
        _finish(state, "check passed, the reviews accepted the draft and QA passed"
                if state.get("review_history") else "check passed and QA passed")
    elif result["verdict"] == "unchecked":
        _finish(state, f"QA could not check: {result['reason']}"
                + (f" (report: {result['report']})" if result["report"] else ""))
    else:
        state["changed_since_review"] = False
        state["review_history"].append({"verdict": "fix", "issues": f"[foundry qa]\n{qagate.issues(result['failures'])}"[:6000],
                                        "t": _now()})
        if state["rounds"] < state["max_rounds"]:
            state["next"] = {"agent": agent_for(state, "draft"), "mode": "fix", "from": "review"}
        else:
            _finish(state, "QA failed but no fix rounds are left" + cost_gates.ask_rounds_text(state))


def persona_gate_verdict(g: dict, result: dict) -> tuple[str, str]:
    """A persona gate's findings -> 'pass' or 'fix' and the issues for the fix round. Raises PlaybookError when the
    result carries no usable findings list: no verdict is never a pass."""
    found = result.get("findings") if isinstance(result, dict) else None
    if not isinstance(found, list) or not all(isinstance(f, dict) and f.get("level") in LEVELS for f in found):
        raise PlaybookError(f"the {g['persona']} gate returned no usable findings, so it has no verdict")
    blocking = [f for f in found if f["level"] in g["blocks"]]
    if not blocking:
        return "pass", "(none)"
    out = []
    for n, f in enumerate(blocking[:8], 1):
        item = f"{n}. {f.get('file')}:{f.get('start_line')}-{f.get('end_line')} [{f['level']}] {f.get('title')}: {str(f.get('blurb', '')).strip()}"
        if f.get("fix"):
            item += "\n   Suggested fix: " + str(f["fix"]).strip()[:600]
        out.append(item)
    if len(blocking) > 8:
        out.append(f"({len(blocking) - 8} more of these levels; fix the ones above first)")
    return "fix", "\n".join(out)


def persona_gate_lines(state: dict) -> list[str]:
    lines = []
    for g in state.get("pgates") or []:
        if not g["runs"]:
            lines.append(f"Review gate: {g['persona']} {g['routine']}: never ran")
            continue
        last = g["runs"][-1]
        lines.append(f"Review gate: {g['persona']} {g['routine']}, {len(g['runs'])} run(s), last {last['run_id']}: "
                     + ("passed" if g["verdict"] == "pass" else "still blocked" if last.get("blocking") else "not passed"))
        for f in last.get("findings", []):
            if f["level"] not in g["blocks"] or g["verdict"] != "pass":
                lines.append(f"  {f['level'].title()}: {f.get('file')}:{f.get('start_line')}-{f.get('end_line')} {f.get('title')}")
    return lines


def begin_round(state: dict, mode: str) -> None:
    if mode in ("fix", "step_up"):
        state["rounds"] += 1
        if mode == "step_up":
            state["stepped_up"] = True
        state["rounds_log"].append({"round": state["rounds"], "mode": mode,
                                    "reason": state["next"].get("from", "check"), "t": _now()})


def _finish(state: dict, outcome: str) -> None:
    if state.get("owns"):
        result = owns.end(Path(state["project"]), state["owns"])
        state["owns_result"] = result
        if result["failed"]:
            # appended, never put first: budget_stopped reads how the outcome begins
            why = ("the owns check could not run" if result["error"]
                   else f"changed files outside what {result['persona']} owns")
            if f"; failed: {why}" not in outcome:
                outcome += f"; failed: {why}"
    missing = review_missing(state)
    checks = state.get("checks")
    if missing and checks and checks[-1]["ok"] and REQUIRED_REVIEW not in outcome:
        outcome += f"; failed: {REQUIRED_REVIEW} {missing}"  # appended, for the same reason
    state["done"] = True
    state["outcome"] = outcome
    state["finished"] = _now()
    state["next"] = {"report": True}


def break_target(state: dict) -> list[str]:
    """Testing only (setting playbook.test_break_draft): spoil the drafted files so the check fails."""
    broken = []
    if not state.get("target_abs"):
        return broken
    t = Path(state["target_abs"])
    files = [t] if t.is_file() else sorted(p for p in t.rglob("*") if p.is_file()) if t.is_dir() else []
    for p in files:
        with open(p, "a") as fh:
            fh.write("\n)( orchestra test: deliberately broken by playbook.test_break_draft\n")
        broken.append(str(p))
    return broken


# ------------------------------------------------------------------ prompts


def build_brief(state: dict, inventory: str) -> str:
    r = state["rules"]
    lines = sum(1 for _ in open(state["source_abs"], errors="replace")) if Path(state["source_abs"]).is_file() else None
    return _fill(state, "brief", title=r["title"], job=r["job"], rules=r["draft"] or _default(state, "rules"),
                 target=state["target"], source=state["source"], lines=f" ({lines} lines)" if lines else "",
                 inventory=inventory.strip(), questions=r["open_questions"] or "(none)") + "\n"


def draft_prompt(state: dict, mode: str) -> str:
    if state.get("kind") == "build":
        return change_draft_prompt(state, mode)
    tail = _fill(state, "draft") if mode == "draft" else _fix_tail(state, mode)
    return _fill(state, "round", brief=Path(state["brief_path"]).read_text(), tail=tail)


def _fix_tail(state: dict, mode: str, **more) -> str:
    if state["next"].get("from") == "review":
        why = _fill(state, "from-review", issues=state["review_history"][-1]["issues"])
    else:
        last = state["checks"][-1]
        log = ""
        if state.get("kind") == "build" and last.get("log"):
            log = _fill(state, "log", log=last["log"])
        why = _fill(state, "from-check", summary=last["summary"], log=log)
    return _fill(state, "fix", round=state["rounds"], max_rounds=state["max_rounds"],
                 stepped=", stepped up to the strong model" if mode == "step_up" else "", why=why, **more)


def target_files(state: dict) -> list[str]:
    t = Path(state["target_abs"])
    if t.is_dir():
        files = sorted(p for p in t.rglob("*") if p.is_file())
    elif t.is_file():  # a single-file target: its folder too, for tests written next to it
        files = sorted(p for p in t.parent.iterdir() if p.is_file())
    else:
        files = []
    out = []
    for p in files:
        if "__pycache__" in p.parts:
            continue
        n = sum(1 for _ in open(p, errors="replace"))
        out.append(f"- `{Path(p).relative_to(state['project'])}` ({n} lines)")
    return out


def review_prompt(state: dict, data_dir: Path | None = None) -> str:
    if state.get("kind") == "build":
        return change_review_prompt(state, data_dir)
    r = state["rules"]
    return _fill(state, "review", title=r["title"], job=r["job"], check=r["review"] or _default(state, "review"),
                 inventory=Path(state["inventory_path"]).read_text().strip(),
                 questions=r["open_questions"] or "(none)", source=state["source"],
                 files="\n".join(target_files(state)) or "(none found)",
                 last=state["checks"][-1]["summary"] if state["checks"] else "(no check run)")


def inventory_prompt(state: dict) -> str:
    if state.get("kind") == "build":
        return change_inventory_prompt(state)
    return _fill(state, "inventory", source=state["source"],
                 what=state["rules"]["inventory"] or _default(state, "inventory"))


def parse_review(text: str) -> tuple[str, str]:
    m = re.search(r"^\s*VERDICT\s*:\s*(pass|fix)\b", text, re.IGNORECASE | re.MULTILINE)
    verdict = m.group(1).lower() if m else "fix"
    im = re.search(r"^\s*ISSUES\s*:\s*(.*)\Z", text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
    issues = (im.group(1).strip() if im else text.strip()) or "(none)"
    return verdict, issues


# ------------------------------------------------------------------ cost by stage


def stage_costs(data_dir: Path, session_id: str, rates: dict, projects: Path | None = None,
                since: str | None = None) -> dict:
    """Split one session's cost into the six stages, from stage markers in the decision log.

    Main-conversation calls belong to the stage of the last tool call they made or followed; sub-agents to the
    stage their Agent call opened. Calls after the run finished (the report) count under 'fix'. With `since`
    (a run's start), only that run counts: earlier calls and markers go under 'before'.
    """
    transcript = ledger.find_transcript(session_id, projects)
    markers, finished = {}, None
    events = data_dir / "events.jsonl"
    if events.is_file():
        for line in events.read_text().splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("session") != session_id or e.get("part") != "playbook":
                continue
            if since and e.get("t") and e["t"][:19] < since[:19]:
                continue
            if e.get("action") == "stage" and e.get("tool_use_id"):
                markers[e["tool_use_id"]] = e["stage"]
            if e.get("action") == "finished" and not finished:
                finished = e["t"]
    out = {s: Decimal(0) for s in STAGES}
    out["before"] = Decimal(0)
    current = "before"
    for call in ledger.read_calls(transcript, "main"):
        for t in call.tool_use_ids:
            if t in markers:
                current = markers[t]
        stage = "fix" if finished and call.timestamp and call.timestamp[:19] >= finished[:19] else current
        if since and call.timestamp and call.timestamp[:19] < since[:19]:
            stage = "before"
        out[stage] += sum(ledger.price_call(call, rates).values())
    tool_ids = ledger.agent_tool_use_ids(transcript)
    sub = transcript.with_suffix("") / "subagents"
    for f in sorted(sub.glob("agent-*.jsonl")):
        agent_id = f.stem.removeprefix("agent-")
        label = ledger.agent_label(f.with_suffix(".meta.json"), agent_id)
        stage = markers.get(tool_ids.get(label), "before")
        for call in ledger.read_calls(f, label):
            out[stage] += sum(ledger.price_call(call, rates).values())
    return {k: str(v) for k, v in out.items()}


# ------------------------------------------------------------------ build prompts


def _area_lines(state: dict) -> str:
    lines = [f"- `{f}`" for f in state["area"]]
    lines += [f"- `{f}` (does not exist yet)" for f in state.get("area_new", [])]
    return "\n".join(lines)


def change_inventory_prompt(state: dict) -> str:
    r = state["rules"]
    return _fill(state, "inventory", project=state["project"], area=_area_lines(state), job=r["job"],
                 what=r["inventory"] or _default(state, "inventory"))


def build_change_brief(state: dict, inventory: str) -> str:
    r = state["rules"]
    return _fill(state, "brief", title=r["title"], job=r["job"], rules=r["draft"] or _default(state, "rules"),
                 project=state["project"], area=_area_lines(state), inventory=inventory.strip(),
                 questions=r["open_questions"] or "(none)", commands="\n".join(r["check_commands"])) + "\n"


def change_draft_prompt(state: dict, mode: str) -> str:
    if mode == "draft":
        tail = _fill(state, "draft")
    else:
        try:
            files = changed_files(state)
        except PlaybookError:
            files = []
        changed = _fill(state, "changed", files="\n".join(f"- `{f}`" for f in files)) if files else ""
        tail = _fix_tail(state, mode, changed=changed)
    return _fill(state, "round", brief=Path(state["brief_path"]).read_text(), tail=tail)


def change_review_prompt(state: dict, data_dir: Path | None) -> str:
    r = state["rules"]
    files = changed_files(state)
    if data_dir is not None:
        diff_path, patch = write_diff(state, data_dir)
        if len(patch.encode()) <= DIFF_INLINE_BYTES:
            diff = _fill(state, "diff-inline", path=diff_path, patch=patch.rstrip())
        else:
            diff = _fill(state, "diff-file", bytes=f"{len(patch.encode()):,}", path=diff_path)
    else:
        diff = "(not available)"
    return _fill(state, "review", title=r["title"], job=r["job"], rules=r["draft"] or _default(state, "rules"),
                 check=r["review"] or _default(state, "review"), project=state["project"],
                 inventory=Path(state["inventory_path"]).read_text().strip(),
                 questions=r["open_questions"] or "(none)",
                 files="\n".join(f"- `{f}`" for f in files) or "(none: nothing changed)", diff=diff,
                 last=state["checks"][-1]["summary"] if state["checks"] else "(no check run)")


# ------------------------------------------------------------------ final report


REQUIRED_REVIEW = "the Foundry review this run requires"


def review_missing(state: dict) -> str | None:
    """For a run that requires Foundry's review: what is missing of it, said after REQUIRED_REVIEW; else None."""
    g = state.get("gate")
    if not g or not g.get("required"):
        return None
    if g.get("fell_back"):
        return f"did not run ({g['fell_back']})"
    if not g["runs"]:
        return "never ran"
    if state.get("changed_since_review"):
        return "did not cover the last change"
    return None


def passed(state: dict) -> bool:
    """The run finished, its last check passed and no reviewer issue was left without a fix round."""
    if not state.get("done") or not state.get("checks") or not state["checks"][-1]["ok"]:
        return False
    if state.get("aborted"):
        return False  # an agent, the gate or the runner failed: a stage the run needed never finished
    if state.get("owns_result", {}).get("failed"):
        return False
    if review_missing(state):
        return False
    g = state.get("gate")
    if g and not g.get("fell_back") and g["runs"] and g["runs"][-1].get("blocking"):
        return False  # the gate's last word was blocking findings: fixed or not, no review has passed them
    if any(g.get("verdict") != "pass" for g in state.get("pgates") or []):
        return False  # a persona's gate asked for changes, or never ran: no one has passed the change
    if state.get("qa") and state["qa"].get("verdict") != "pass":
        return False  # QA failed, could not check or never ran
    return "no fix rounds are left" not in (state.get("outcome") or "")


def unreviewed(state: dict) -> bool:
    """A review asked for changes and what was changed after it was never reviewed: the check alone has seen it."""
    return bool(state.get("review_history")) and state["review_history"][-1]["verdict"] != "pass" \
        and bool(state.get("changed_since_review"))


def budget_stopped(state: dict) -> bool:
    """The budget stop ended the run: its outcome begins with `budget:`."""
    return bool(state.get("budget_stopped")) and (state.get("outcome") or "").startswith("budget:")


def report(state: dict, data_dir: Path, costs: dict | None, cost_error: str | None = None) -> str:
    r = state["rules"]
    ok = passed(state)
    kind = state.get("kind", "port")
    if budget_stopped(state):
        result = "stopped (budget)"  # the reviewer never saw the work, whatever the check says
    elif (state.get("qa") or {}).get("verdict") == "unchecked":
        result = "stopped (QA could not check)"  # neither a pass nor a failure
    else:
        result = f"{'pass' if ok else 'fail'}{' (last fix not reviewed)' if ok and unreviewed(state) else ''}"
    lines = [f"Orchestra {'implementation' if kind == 'build' else kind} report: {r['title']}",
             f"RESULT: {result}",
             f"Why: {state.get('outcome') or 'the run has not finished'}"]
    if state.get("owns_result"):
        lines += owns.lines(state["owns_result"])
    verdicts = [h["verdict"] for h in state.get("review_history", [])]
    lines.append(f"Rounds: {state['rounds']} of {state['max_rounds']} fix rounds"
                 + (", stepped up to the strong model" if state.get("stepped_up") else "")
                 + f"; reviews: {', '.join(verdicts) or 'none'}")
    if state.get("max_usd"):
        spent = state.get("spent_usd")
        lines.append(f"Budget: {ledger.usd(Decimal(spent)) if spent is not None else 'not priced'} of "
                     f"{ledger.usd(Decimal(state['max_usd']))} spent when the last stage started"
                     + (" (budget reached: a stage was stopped at it)" if state.get("budget_cut") else
                        " (budget reached: the run was stopped before its next stage)" if state.get("budget_stopped")
                        else ""))
    if kind == "build":
        try:
            files = changed_files(state)
        except PlaybookError as exc:
            files, lines = [], lines + [f"Files changed: unknown ({exc})"]
        lines.append(f"Files changed ({len(files)}):")
        lines += [f"- {f}" for f in files] or ["- none"]
        if state.get("dirty_at_start"):
            lines.append(f"Note: {len(state['dirty_at_start'])} file(s) already differed from {state['base_commit'][:10]} "
                         "when the run started; they are listed above only if the run changed them again.")
    else:
        lines.append(f"Target: {state.get('target')}")
    checks = state.get("checks", [])
    if checks:
        c = checks[-1]
        result = "passed" if c["ok"] else "FAILED, exit code %s" % c["exit"]
        lines.append(f"Check: {result} "
                     f"(run {len(checks)}; earlier: {', '.join('pass' if x['ok'] else 'fail' for x in checks[:-1]) or 'none'})")
        lines += ["Check summary:", c["summary"].strip()]
    else:
        lines.append("Check: never ran")
    if state.get("review_history"):
        h = state["review_history"][-1]
        if h["verdict"] != "pass":
            lines += [f"Last review asked for changes ({'then fixed, not reviewed again' if ok else 'still open'}):", h["issues"].strip()]
    lines += routine_lines(state)
    scope_line = scope.report_line(state)
    if scope_line:
        lines.append(scope_line)
    lines += gate_report_lines(state)
    lines += persona_gate_lines(state)
    lines += qagate.report_lines(state.get("qa"))
    if costs is not None:
        run = {k: Decimal(v) for k, v in costs.items() if k != "before"}
        total = sum(run.values(), Decimal(0))
        lines.append(f"Cost of this run: {ledger.usd(total)} ("
                     + ", ".join(f"{k} {ledger.usd(v)}" for k, v in run.items() if v) + ")")
    else:
        lines.append(f"Cost of this run: unavailable ({cost_error or 'no session record'})")
    if state.get("opened_originals"):
        lines.append(f"Source reads by line range: {len(state['opened_originals'])}")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ Foundry gate


LEVELS = ("critical", "medium", "low")


def gate_fix_levels(settings: dict, *more: list[str]) -> list[str]:
    """The levels that send a change back from the Foundry gate: the setting's, with those a routine or the run's
    `--fix-levels` adds, in LEVELS' order. They only add. With nothing to add, the setting is used as it is."""
    have = list(settings.get("playbook.counsel_fix_levels", ["critical"]))
    added = {level for levels in more for level in levels}
    if added <= set(have):
        return have
    return [lv for lv in LEVELS if lv in added or lv in have] + [x for x in have if x not in LEVELS]


def gate_verdict(state: dict, result: dict) -> tuple[str, str]:
    """A Foundry gate's findings -> the playbook's review verdict and the issues for the FIX round."""
    levels = state["gate"]["fix_levels"]
    blocking = [f for f in result.get("findings", []) if f.get("level") in levels]
    if not blocking:
        return "pass", "(none)"
    out = []
    for i, f in enumerate(blocking[:8], 1):
        item = f"{i}. {f.get('file')}:{f.get('start_line')}-{f.get('end_line')} [{f.get('level')}] {f.get('title')}: {f.get('blurb', '').strip()}"
        if f.get("evidence"):
            item += "\n   Evidence: " + "; ".join(str(e) for e in f["evidence"][:4])
        if f.get("fix"):
            item += "\n   Suggested fix: " + str(f["fix"]).strip()[:600]
        out.append(item)
    if len(blocking) > 8:
        out.append(f"({len(blocking) - 8} more of these levels; fix the ones above first)")
    return "fix", "\n".join(out)


def gate_rerun_skills(state: dict) -> list[str] | None:
    """The skills to run in the next gate: those whose findings blocked the last one (None: the routine's)."""
    runs = state["gate"]["runs"]
    if not runs:
        return None
    names = []
    for f in runs[-1].get("blocking", []):
        for sk in f.get("skills") or []:
            if sk not in names:
                names.append(sk)
    return names or None


def gate_report_lines(state: dict) -> list[str]:
    g = state.get("gate")
    if not g:
        return []
    required = " (required)" if g.get("required") else ""
    if g.get("fell_back"):
        if required:
            return [f"Review gate: Foundry {g['routine']}{required} did not run ({g['fell_back']}); the run fails."]
        return [f"Review gate: Foundry {g['routine']} did not run ({g['fell_back']}); Orchestra's own reviewer "
                "reviewed the change instead."]
    if not g["runs"]:
        return [f"Review gate: Foundry {g['routine']}{required}: never ran"]
    last = g["runs"][-1]
    counts = last.get("counts") or {}
    fixed = sum(len(r.get("blocking", [])) for r in g["runs"][:-1])
    lines = [f"Review gate: Foundry {g['routine']}{required}, {len(g['runs'])} review(s), last {last['run_id']}: "
             + ("passed" if not last.get("blocking") else "still blocked")
             + (f" after fixing {fixed} finding(s)" if fixed else ""),
             "  Left in the last review: " + ", ".join(f"{lv} {counts.get(lv, 0)}" for lv in LEVELS)]
    if required and state.get("changed_since_review"):
        lines.append("  The last change was not reviewed, and this run requires the review.")
    for lv in LEVELS:
        if lv in g["fix_levels"] and not last.get("blocking"):
            continue
        for f in [f for f in last.get("findings", []) if f.get("level") == lv]:
            lines.append(f"  {lv.title()}: {f.get('file')}:{f.get('start_line')}-{f.get('end_line')} {f.get('title')}")
    lines.append(f"  Every finding, with its evidence: /foundry:info open, review {last['run_id']}.")
    return lines
