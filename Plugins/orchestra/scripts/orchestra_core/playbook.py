"""The staged playbook (Task 05): inventory -> brief -> draft -> check -> review -> fix, then report.

Two kinds of job run through it. A **port** (/orchestra:port) writes a target from one source. A **build**
(/orchestra:build, which a model or another skill may start) makes a change in place in an existing git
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
from decimal import Decimal
from pathlib import Path

from . import ledger, routines
from .digest import key_of, locked_json, touch_registry

INVENTORY = "orchestra:orchestra-inventory"
DRAFT = "orchestra:orchestra-draft"
DRAFT_STRONG = "orchestra:orchestra-draft-strong"
REVIEW = "orchestra:orchestra-review"
BUILD_DRAFT = "orchestra:orchestra-build"
BUILD_DRAFT_STRONG = "orchestra:orchestra-build-strong"
BUILD_REVIEW = "orchestra:orchestra-build-review"
AGENTS = {INVENTORY: "inventory", DRAFT: "draft", DRAFT_STRONG: "step_up", REVIEW: "review",
          BUILD_DRAFT: "draft", BUILD_DRAFT_STRONG: "step_up", BUILD_REVIEW: "review"}
# Which agent runs each role, by kind of job. The inventory agent is shared.
KIND_AGENTS = {
    "port": {"inventory": INVENTORY, "draft": DRAFT, "step_up": DRAFT_STRONG, "review": REVIEW},
    "build": {"inventory": INVENTORY, "draft": BUILD_DRAFT, "step_up": BUILD_DRAFT_STRONG, "review": BUILD_REVIEW},
}

STAGES = ["inventory", "brief", "draft", "check", "review", "fix"]  # "fix" includes the final report
SECTION_KEYS = {"job": "job", "inventory": "inventory", "draft": "draft", "review": "review",
                "check": "check", "open questions": "open_questions"}
# A build's rules file: '## Files' names the area, '## Rules' (or '## Draft') holds the invariants.
BUILD_SECTION_KEYS = {**SECTION_KEYS, "files": "files", "rules": "draft", "review gate": "review_gate"}
REQUIRED = {"port": ("job", "check"), "build": ("job", "files", "check")}

CHECK_TIMEOUT_S = 1800   # one check command, before it is stopped
CHECK_WAIT_S = 480       # one call of the check script waits this long, under the Bash tool's 10-minute cap
MAX_ROUNDS_LIMIT = 6
MAX_AREA_FILES = 80
DIFF_INLINE_BYTES = 12_000


def agent_for(state: dict, role: str) -> str:
    return KIND_AGENTS[state.get("kind", "port")][role]


class PlaybookError(Exception):
    pass


# ------------------------------------------------------------------ rules


def parse_rules(text: str, kind: str = "port", require: bool = True) -> dict:
    """A rules file: '# Title', then '## Job', '## Inventory', '## Draft', '## Review', '## Check'
    (commands, one per line, optionally in a code block) and '## Open questions'. A build's also has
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
        rules["counsel_routine"] = parse_review_gate(rules["review_gate"])
        rules["file_entries"] = file_entries(rules["files"])
        if not rules["file_entries"] and (require or rules["files"]):
            raise PlaybookError("The '## Files' section names no files.")
    return rules


def parse_review_gate(text: str) -> str | None:
    """'## Review gate' -> the counsel-review routine it names ('counsel-review sovereign' -> 'sovereign')."""
    lines = [re.sub(r"^[-*+]\s+", "", ln.strip()).strip("`").strip() for ln in text.splitlines()
             if ln.strip() and not ln.strip().startswith(("```", "#"))]
    if not lines:
        return None
    m = re.fullmatch(r"counsel-review\s+([A-Za-z0-9_.-]+)", lines[0])
    if not m or len(lines) > 1:
        raise PlaybookError("'## Review gate' takes one line: counsel-review <routine>, such as 'counsel-review sovereign'.")
    return m.group(1)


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
    source, target, rules_path = parse_args(argv)
    rp = (project / rules_path).resolve()
    sp = (project / source).resolve()
    if not rp.is_file():
        raise PlaybookError(f"No rules file at {rules_path}.")
    if not sp.exists():
        raise PlaybookError(f"No source at {source}.")
    rules = parse_rules(rp.read_text())
    state = {
        "schema": 1, "session": session_id, "project": str(project), "started": _now(),
        "source": source, "source_abs": str(sp), "target": target, "target_abs": str((project / target).resolve()),
        "rules_path": rules_path, "rules": rules, "max_rounds": settings["playbook.max_fix_rounds"],
        "rounds": 0, "fails_in_row": 0, "stepped_up": False, "reviews": 0, "changed_since_review": False,
        "checks": [], "review_history": [], "rounds_log": [], "opened_originals": [], "max_reviews": settings["playbook.max_reviews"],
        "inventory_path": None, "brief_path": None, "done": False, "outcome": None,
        "kind": "port", "run_id": _new_run_id(), "check_timeout_s": settings.get("playbook.check_timeout_s", CHECK_TIMEOUT_S),
        "check_wait_s": settings.get("playbook.check_wait_s", CHECK_WAIT_S),
        "next": {"agent": INVENTORY, "mode": "inventory"},
    }
    _stamp_project(state, data_dir)
    with update(data_dir, session_id) as box:
        box["data"] = state
    touch_registry(data_dir, state["project"], counts=True)
    return state


# ------------------------------------------------------------------ build: a change in place


BUILD_USAGE = ("Usage: /orchestra:build --rules <file> | --routine <name> [--job <file>] [--files a,b] [--rules <file>]; "
               "options [--root <dir>] [--max-rounds <n>] [--check-timeout <seconds>] [--counsel <routine>]")


def parse_build_args(argv: list[str]) -> dict:
    opts = {"rules": None, "root": None, "max_rounds": None, "check_timeout": None, "counsel": None,
             "routine": None, "job": None, "files": None}
    names = {"--rules": "rules", "--root": "root", "--max-rounds": "max_rounds", "--check-timeout": "check_timeout",
             "--counsel": "counsel", "--routine": "routine", "--job": "job", "--files": "files"}
    i = 0
    while i < len(argv):
        a = argv[i]
        key, value = None, None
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
    opts["files"] = [f.strip() for f in (opts["files"] or "").split(",") if f.strip()]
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
    opts = parse_build_args(argv)
    base = Path(opts["root"]).expanduser() if opts["root"] else cwd
    if not base.is_absolute():
        base = cwd / base
    root = git_root(base) if base.is_dir() else None
    if root is None:
        raise PlaybookError(f"{base} is not inside a git repository: a build reads what changed from git.")
    rp = _find(opts["rules"], root, cwd, "rules file") if opts["rules"] else None
    routine_info = None
    if opts["routine"]:
        rules, routine_info = _routine_rules(opts, root, cwd, rp, data_dir)
        routine = routine_info.pop("_routine")
    else:
        rules, routine = parse_rules(rp.read_text(), "build"), {}
    area, new = expand_area(root, rules["file_entries"])
    head = _git(root, "rev-parse", "--verify", "HEAD").strip()
    max_rounds = next(v for v in (opts["max_rounds"], routine.get("max_rounds"), settings["playbook.max_fix_rounds"])
                      if v is not None)
    state = {
        "schema": 2, "kind": "build", "run_id": _new_run_id(), "session": session_id, "project": str(root),
        "started": _now(), "rules_path": str(rp) if rp else None, "rules": rules, "area": area, "area_new": new,
        "base_commit": head, "dirty_at_start": {},
        "max_rounds": max_rounds, "max_reviews": settings["playbook.max_reviews"],
        "check_timeout_s": (opts["check_timeout"] or routine.get("check_timeout")
                            or settings.get("playbook.check_timeout_s", CHECK_TIMEOUT_S)),
        "check_wait_s": settings.get("playbook.check_wait_s", CHECK_WAIT_S),
        "rounds": 0, "fails_in_row": 0, "stepped_up": False, "reviews": 0, "changed_since_review": False,
        "checks": [], "review_history": [], "rounds_log": [], "opened_originals": [],
        "inventory_path": None, "brief_path": None, "done": False, "outcome": None,
        "next": {"agent": INVENTORY, "mode": "inventory"},
    }
    if routine_info:
        state["routine"] = routine_info
    counsel = opts["counsel"] or rules.get("counsel_routine")
    if counsel:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", counsel):
            raise PlaybookError(f"--counsel needs a counsel-review routine name, not {counsel!r}.")
        # the review stage becomes a counsel-review gate (orchestra_core/runner.py runs it)
        state["gate"] = {"routine": counsel, "fix_levels": list(settings.get("playbook.counsel_fix_levels", ["critical"])),
                         "runs": [], "fell_back": None}
        # a fix the gate asked for is reviewed again by the gate, so the gate may run more than once
        state["max_reviews"] = max(state["max_reviews"], settings.get("playbook.counsel_max_reviews", 3))
    elif routine.get("review") == "skip":
        state["max_reviews"] = 0  # the check alone decides; a gate, when one is asked for, still runs
    _stamp_project(state, data_dir)
    rules_rel = _rules_rel(state)
    state["dirty_at_start"] = {k: v for k, v in _dirty(root).items() if k != rules_rel}
    if routine.get("inventory") == "skip":
        after_inventory(state, "(No inventory: routine " + routine["name"] + " skips it. Read the files listed under "
                        "Files and area yourself before changing them.)", data_dir)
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
    """A build by routine: its rules, and what the report says about the routine and its skills."""
    try:
        routine = routines.load(opts["routine"], root, data_dir, kind="build")
        rf = parse_rules(rp.read_text(), "build", require=False) if rp else None
        job, title, jp = "", "", None
        if opts["job"]:
            jp = _find(opts["job"], root, cwd, "job file")
            title, job = routines.read_job(jp.read_text(), routine.get("job_drop_sections", []))
        entries = list(dict.fromkeys(routine.get("files", []) + opts["files"] + (rf or {}).get("file_entries", [])))
        if not entries:
            raise PlaybookError("The build names no files: give --files a,b, or list them in the routine or a rules file.")
        known = routines.skills(root, data_dir)
        existing, new = expand_area(root, entries)
        used, left = routines.pick_skills(routine, known, existing + new)
        rules = routines.build_rules(routine, used, job, title, opts["files"], rf)
    except routines.RoutineError as exc:
        raise PlaybookError(str(exc)) from None
    info = {"name": routine["name"], "source": routine["source"], "path": routine["path"],
            "skills": [s["name"] for s in used], "left_out": left, "job_path": str(jp) if jp else None,
            "_routine": routine}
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
    """What the start output and the report say about a build's routine."""
    r = state.get("routine")
    if not r:
        return []
    out = [f"Routine: {r['name']} ({r['source']}); build skills: {', '.join(r['skills']) or 'none'}"]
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


def complete_agent(state: dict, text: str, data_dir: Path, break_draft: bool = False) -> dict:
    """Apply the pending stage agent's final text and move the run on: the one place a stage ends,
    whether its result came from the Agent tool (foreground) or from SubagentStop (background).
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
    return out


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
    state["next"] = {"check": True}


def after_check(state: dict, ok: bool, code: int, summary: str, log: str) -> None:
    state["checks"].append({"ok": ok, "exit": code, "summary": summary[-4000:], "log": log, "t": _now()})
    if ok:
        state["fails_in_row"] = 0
        if state["changed_since_review"] and state["reviews"] < state.get("max_reviews", 1):
            state["next"] = {"agent": agent_for(state, "review"), "mode": "review"}
        else:
            _finish(state, "check passed; review limit reached" if state["reviews"] else "check passed")
        return
    state["fails_in_row"] += 1
    if state["rounds"] >= state["max_rounds"]:
        _finish(state, f"check still failing after {state['rounds']} fix rounds")
    elif state["fails_in_row"] >= 2 and not state["stepped_up"]:
        state["next"] = {"agent": agent_for(state, "step_up"), "mode": "step_up"}
    else:
        state["next"] = {"agent": agent_for(state, "draft"), "mode": "fix"}


def after_review(state: dict, verdict: str, issues: str) -> None:
    state["reviews"] += 1
    state["changed_since_review"] = False
    state["review_history"].append({"verdict": verdict, "issues": issues[:6000], "t": _now()})
    if verdict == "pass":
        _finish(state, "check passed and the reviewer accepted the draft")
    elif state["rounds"] < state["max_rounds"]:
        state["next"] = {"agent": agent_for(state, "draft"), "mode": "fix", "from": "review"}
    else:
        _finish(state, "the reviewer asked for changes but no fix rounds are left")


def begin_round(state: dict, mode: str) -> None:
    if mode in ("fix", "step_up"):
        state["rounds"] += 1
        if mode == "step_up":
            state["stepped_up"] = True
        state["rounds_log"].append({"round": state["rounds"], "mode": mode,
                                    "reason": state["next"].get("from", "check"), "t": _now()})


def _finish(state: dict, outcome: str) -> None:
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
    parts = [
        f"# Brief: {r['title']}",
        "## The job", r["job"],
        "## Rules for the draft", r["draft"] or "(none beyond the job)",
        "## Target", f"Write to `{state['target']}` (relative to the project root). Create folders as needed.",
        "## Source",
        f"`{state['source']}`" + (f" ({lines} lines)" if lines else "") + ". You may Read the source only for a "
        "named line range (offset and limit), and only when the inventory is not enough; each such read is recorded.",
        "## Inventory of the source", inventory.strip(),
        "## Open questions", r["open_questions"] or "(none)",
    ]
    return "\n\n".join(parts) + "\n"


def draft_prompt(state: dict, mode: str) -> str:
    if state.get("kind") == "build":
        return change_draft_prompt(state, mode)
    brief = Path(state["brief_path"]).read_text()
    if mode == "draft":
        tail = "DRAFT: write the target from the brief above. Reply with the list of files you wrote."
    else:
        tail = f"FIX (round {state['rounds']} of {state['max_rounds']}"
        tail += ", stepped up to the strong model" if mode == "step_up" else ""
        tail += "): the files under the target already exist; change them, do not start over.\n"
        if state["next"].get("from") == "review":
            tail += "The reviewer asked for these changes:\n" + state["review_history"][-1]["issues"]
        else:
            tail += "The check failed. Its summary (exit code and failures copied from the real run):\n"
            tail += state["checks"][-1]["summary"]
        tail += "\nReply with the list of files you changed and one line per fix."
    return brief + "\n---\n\n## This round\n\n" + tail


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
    inv = Path(state["inventory_path"]).read_text()
    last = state["checks"][-1]["summary"] if state["checks"] else "(no check run)"
    parts = [
        f"# Review: {r['title']}",
        "## The job", r["job"],
        "## What to check", r["review"] or "That the draft does the job, matches the inventory, and the open questions are settled.",
        "## Inventory of the source", inv.strip(),
        "## Open questions", r["open_questions"] or "(none)",
        "## Source", f"`{state['source']}`: open it only for a named line range (offset and limit); each read is recorded.",
        "## Draft files (read these in full)", "\n".join(target_files(state)) or "(none found)",
        "## Last check (from the real run)", last,
    ]
    return "\n\n".join(parts) + "\n\nREVIEW now. Reply in the fixed format from your instructions."


def inventory_prompt(state: dict) -> str:
    r = state["rules"]
    if state.get("kind") == "build":
        return change_inventory_prompt(state)
    return (f"SOURCE: {state['source']}\n\n## What to list\n\n"
            + (r["inventory"] or "Public functions, types, behaviours and existing tests.")
            + "\n\nINVENTORY now, in the fixed format from your instructions.")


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
    return ("SOURCE: the files below, in the repository at " + state["project"] + " (paths relative to it). "
            "Read each one.\n" + _area_lines(state) + "\n\n## The job (for what is relevant; do not do it)\n\n"
            + r["job"] + "\n\n## What to list\n\n"
            + (r["inventory"] or "For each file: the types, functions, properties and constants the job touches or "
               "depends on, with exact signatures and line ranges; how the code around them is written (naming, error "
               "handling, documentation comments, access control); the existing tests that cover them; and, in "
               "documentation files, the passages the job would change.")
            + "\n\nINVENTORY now, in the fixed format from your instructions.")


def build_change_brief(state: dict, inventory: str) -> str:
    r = state["rules"]
    parts = [
        f"# Brief: {r['title']}",
        "## The job", r["job"],
        "## Rules (invariants the change must keep)", r["draft"] or "(none beyond the job)",
        "## Repository", f"`{state['project']}`. Paths below are relative to it. Change the files in place.",
        "## Files and area", _area_lines(state),
        "## Inventory of the area", inventory.strip(),
        "## Open questions", r["open_questions"] or "(none)",
        "## The check that runs after you", "```\n" + "\n".join(r["check_commands"]) + "\n```",
    ]
    return "\n\n".join(parts) + "\n"


def change_draft_prompt(state: dict, mode: str) -> str:
    brief = Path(state["brief_path"]).read_text()
    if mode == "draft":
        tail = ("DRAFT: make the change the job asks for, in place. Reply with the list of files you changed or "
                "created and one line each on what changed.")
    else:
        tail = f"FIX (round {state['rounds']} of {state['max_rounds']}"
        tail += ", stepped up to the strong model" if mode == "step_up" else ""
        tail += "): your change is already in the files; correct it, do not start over.\n"
        try:
            files = changed_files(state)
        except PlaybookError:
            files = []
        if files:
            tail += "Files changed so far:\n" + "\n".join(f"- `{f}`" for f in files) + "\n"
        if state["next"].get("from") == "review":
            tail += "The reviewer asked for these changes:\n" + state["review_history"][-1]["issues"]
        else:
            last = state["checks"][-1]
            tail += "The check failed. Its summary (exit code and failures copied from the real run):\n"
            tail += last["summary"]
            if last.get("log"):
                tail += (f"\nThe full output is in `{last['log']}`: Read it, with offset and limit for a long log, "
                         "when the summary does not show the cause.")
        tail += "\nReply with the list of files you changed and one line per fix."
    return brief + "\n---\n\n## This round\n\n" + tail


def change_review_prompt(state: dict, data_dir: Path | None) -> str:
    r = state["rules"]
    inv = Path(state["inventory_path"]).read_text()
    last = state["checks"][-1]["summary"] if state["checks"] else "(no check run)"
    files = changed_files(state)
    if data_dir is not None:
        diff_path, patch = write_diff(state, data_dir)
        if len(patch.encode()) <= DIFF_INLINE_BYTES:
            diff = f"(also saved at `{diff_path}`)\n```diff\n{patch.rstrip()}\n```"
        else:
            diff = f"{len(patch.encode()):,} bytes: Read `{diff_path}` in full."
    else:
        diff = "(not available)"
    parts = [
        f"# Review: {r['title']}",
        "## The job", r["job"],
        "## Rules (invariants the change must keep)", r["draft"] or "(none beyond the job)",
        "## What to check", r["review"] or "That the change does the whole job, keeps every rule, and settles the open questions.",
        "## Repository", f"`{state['project']}` (paths relative to it).",
        "## Inventory of the area (taken before the change)", inv.strip(),
        "## Open questions", r["open_questions"] or "(none)",
        "## Files changed (read the changed parts, and enough around them to judge)",
        "\n".join(f"- `{f}`" for f in files) or "(none: nothing changed)",
        "## The change", diff,
        "## Last check (from the real run)", last,
    ]
    return "\n\n".join(parts) + "\n\nREVIEW now. Reply in the fixed format from your instructions."


# ------------------------------------------------------------------ final report


def passed(state: dict) -> bool:
    """The run finished, its last check passed and no reviewer issue was left without a fix round."""
    if not state.get("done") or not state.get("checks") or not state["checks"][-1]["ok"]:
        return False
    if state.get("aborted"):
        return False  # an agent, the gate or the runner failed: a stage the run needed never finished
    g = state.get("gate")
    if g and not g.get("fell_back") and g["runs"] and g["runs"][-1].get("blocking"):
        return False  # the gate's last word was blocking findings: fixed or not, no review has passed them
    return "no fix rounds are left" not in (state.get("outcome") or "")


def report(state: dict, data_dir: Path, costs: dict | None, cost_error: str | None = None) -> str:
    r = state["rules"]
    ok = passed(state)
    kind = state.get("kind", "port")
    lines = [f"Orchestra {kind} report: {r['title']}",
             f"RESULT: {'pass' if ok else 'fail'}",
             f"Why: {state.get('outcome') or 'the run has not finished'}"]
    verdicts = [h["verdict"] for h in state.get("review_history", [])]
    lines.append(f"Rounds: {state['rounds']} of {state['max_rounds']} fix rounds"
                 + (", stepped up to the strong model" if state.get("stepped_up") else "")
                 + f"; reviews: {', '.join(verdicts) or 'none'}")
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
            lines += [f"Last review asked for changes ({'fixed afterwards' if ok else 'still open'}):", h["issues"].strip()]
    lines += routine_lines(state)
    lines += gate_report_lines(state)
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


# ------------------------------------------------------------------ counsel-review gate


LEVELS = ("critical", "medium", "low")


def gate_verdict(state: dict, result: dict) -> tuple[str, str]:
    """A counsel-review gate's findings -> the playbook's review verdict and the issues for the FIX round."""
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
    if g.get("fell_back"):
        return [f"Review gate: counsel-review {g['routine']} did not run ({g['fell_back']}); Orchestra's own reviewer "
                "reviewed the change instead."]
    if not g["runs"]:
        return [f"Review gate: counsel-review {g['routine']}: never ran"]
    last = g["runs"][-1]
    counts = last.get("counts") or {}
    fixed = sum(len(r.get("blocking", [])) for r in g["runs"][:-1])
    lines = [f"Review gate: counsel-review {g['routine']}, {len(g['runs'])} review(s), last {last['run_id']}: "
             + ("passed" if not last.get("blocking") else "still blocked")
             + (f" after fixing {fixed} finding(s)" if fixed else ""),
             "  Left in the last review: " + ", ".join(f"{lv} {counts.get(lv, 0)}" for lv in LEVELS)]
    for lv in LEVELS:
        if lv in g["fix_levels"] and not last.get("blocking"):
            continue
        for f in [f for f in last.get("findings", []) if f.get("level") == lv]:
            lines.append(f"  {lv.title()}: {f.get('file')}:{f.get('start_line')}-{f.get('end_line')} {f.get('title')}")
    lines.append(f"  Every finding, with its evidence: /counsel-review, review {last['run_id']}.")
    return lines
