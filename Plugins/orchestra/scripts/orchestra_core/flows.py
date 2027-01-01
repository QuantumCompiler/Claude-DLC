"""Flow routines: ordered steps run one after another by a detached Orchestra process (docs/routines-design.md).

A flow routine (kind "flow") lists steps: an implementation or flow routine to run, an implementation skill for one headless agent, a
check command, a persona's job pack, or a question for the user. `graph` loads everything a flow reaches and checks it
before anything runs. A step may be left out (`unless`, `optional`): it is then `not run`, never `pass`.
A run keeps its folder, <data>/flows/<run_id>/: state.json (with the cost tree), runner.json, runner.err, report.md and
a job file for each implementation step that needs one. Every step's sessions are priced with the ledger as the step ends, so
the budget can be kept; a cost that cannot be priced ends the run rather than being guessed.

Standard library only. No model calls here: a step's agent runs through runner.run_agent.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import signal
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

from . import ledger, owns, packs, personas, routines, runner, stages, stop_all
from . import playbook as pb
from . import settings as cfg
from .digest import key_of, locked_json, touch_registry

TAIL_LINES = 30          # lines of a check's output kept in its note
MAX_NAMES = 10           # file names the report lists for one step
KILL_WAIT_S = 10         # flow-stop waits this long after SIGTERM before it kills
RUN_ID = re.compile(r"^[A-Za-z0-9_-]+$")
# {name} (a flow input or {item}), {<step id>.outputs}, .answer and .result; a brace after '$' is the shell's
PLACEHOLDER = re.compile(r"(?<!\$)\{(?:([A-Za-z0-9_-]+)\.(outputs|answer|result)|([A-Za-z_][A-Za-z0-9_]*))\}")
RESULT_MAX = 20000       # characters of a check's standard output kept as its {<id>.result}
RESULT_CUT = "\n[cut here: the output was longer than a flow keeps]"
YES = ("1", "true", "yes", "on")   # values of the input named by `unless` that leave its step out
PACK_POLL_S = 30         # one wait on a running job pack
MAX_OPTIONS, OPTION_MAX = 10, 40  # an ask step's options_from: how many lines, and how long each may be


class FlowError(Exception):
    pass


class _Stop(Exception):
    """The run ends `stopped` with this note."""


class _Pause(Exception):
    """An ask step is waiting for its answer."""


class _Fail(Exception):
    """The step fails with this message."""


# ------------------------------------------------------------------ the call graph


def graph(name: str, project: Path | None, data_dir: Path, settings: dict, checking: bool = False) -> dict[str, dict]:
    """Every routine a flow reaches through `run`, by name, the flow itself first. Raises FlowError for a routine
    that is missing or switched off, a conduct routine, an unknown implementation skill, a cycle or flows nested too deep.
    When `checking`, a persona's flow may run a bare routine that no project, superproject or user file gives: the
    project writes that one itself, so it is left out of the table. Also only when `checking`, a `run` or `pack` step
    of a persona's flow that needs a persona it names in `optional_personas`, one not installed or off, is passed over."""
    table: dict[str, dict] = {}
    limit = settings["flows.max_depth"]
    skill_sets: dict[str | None, dict] = {}

    def get(n: str, via: str) -> dict:
        if n not in table:
            try:
                table[n] = routines.load(n, project, data_dir)
            except routines.RoutineError as exc:
                raise FlowError(f"{via}{exc}") from None
        return table[n]

    def skills_for(n: str) -> dict:
        pid = routines.persona_of(n)
        if pid not in skill_sets:
            try:
                skill_sets[pid] = routines.skills(project, data_dir, pid)
            except routines.RoutineError as exc:
                raise FlowError(str(exc)) from None
        return skill_sets[pid]

    def visit(n: str, stack: list[str], via: str) -> None:
        r = get(n, via)
        if r["kind"] == "conduct":
            raise FlowError(f"{via}{n!r} is a conduct routine: a flow runs an implementation routine or a flow routine.")
        if r["kind"] != "flow":
            return
        if n in stack:
            raise FlowError("The flows call each other in a circle: " + " -> ".join([*stack[stack.index(n):], n]))
        stack = [*stack, n]
        if len(stack) > limit:
            raise FlowError(f"Flow {n!r} is nested {len(stack)} deep ({' -> '.join(stack)}); the limit is "
                            f"{limit} (setting flows.max_depth).")
        for s in r["step"]:
            where = f"Flow {n!r}, step {s['id']!r}: "
            if "else_run" in s:
                # `run` when that routine can be loaded (its persona installed and on), else `else_run`
                try:
                    routines.load(s["run"], project, data_dir)
                except routines.RoutineError as exc:
                    s.setdefault("fallback", (s["run"], str(exc)))  # said in the step's note
                    s["run"] = s["else_run"]
            if "run" in s:
                if s.get("optional"):
                    why = _not_loadable(s["run"], project, data_dir)
                    if why:
                        s["absent"] = (f"{s['fallback'][1]} And else_run: {why}" if "fallback" in s else why)
                        continue
                if (checking and routines.persona_of(n) and ":" not in s["run"]
                        and s["run"] not in routines._files("routines", ".toml", project, data_dir)):
                    continue  # the project's own routine, not written yet
                if checking and personas.does_without(routines.persona_of(n), routines.persona_of(s["run"]),
                                                      project, data_dir):
                    continue
                visit(s["run"], stack, where)
            elif "pack" in s:
                why = _pack_absent(s["pack"], project, data_dir)
                if why and s.get("optional"):
                    s["absent"] = why
                    continue
                if why and checking and personas.does_without(routines.persona_of(n), s["pack"].partition(":")[0],
                                                              project, data_dir):
                    continue
                if why:
                    raise FlowError(where + why)
                try:
                    packs.load_pack(s["pack"])
                except packs.PackError as exc:
                    raise FlowError(f"{where}{exc}") from None
            elif "agent" in s and s["agent"] not in skills_for(n):
                raise FlowError(f"{where}there is no implementation skill {s['agent']!r}.")

    root = get(name, "")
    if root["kind"] != "flow":
        raise FlowError(f"Routine {name!r} is a {root['kind']} routine, not a flow routine.")
    visit(name, [], "")
    return table


def _not_loadable(name: str, project: Path | None, data_dir: Path) -> str | None:
    """Why there is no routine `name` to run (persona not installed or off, no such routine), or None. A routine that
    is there but broken is None: it fails the check of the flow as usual."""
    try:
        routines.load(name, project, data_dir)
    except routines.RoutineError as exc:
        return None if name in routines.routine_files(project, data_dir) else str(exc)
    return None


def _pack_absent(name: str, project: Path | None, data_dir: Path) -> str | None:
    """Why the job pack `<persona>:<job>` may not be run here, or None: only an installed persona that is switched on,
    and only a job it declares."""
    pid, _, job = name.partition(":")
    if personas.find(pid) is None:
        return f"Pack {name!r}: no plugin {pid} with a persona.json is beside Orchestra or installed."
    if pid not in personas.enabled(project, data_dir):
        return f"Pack {name!r}: {pid} is switched off: add {pid!r} to the setting {personas.SETTING}."
    jobs = personas._meta(pid).get("jobs")
    if not isinstance(jobs, dict) or job not in jobs:
        return f"Pack {name!r}: {pid} has no job {job!r}."
    return None


def missing_inputs(routine: dict, inputs: dict) -> list[str]:
    """The {name} placeholders a flow uses (outside its steps' own ids and {item}) that `inputs` does not give."""
    texts: list[str] = []
    for s in routine["step"]:
        texts += list(s.get("input", {}).values()) + list(s.get("check", [])) + [s.get("ask", "")]
    used = {m.group(3) for t in texts for m in PLACEHOLDER.finditer(t) if m.group(3)} - {"item"}
    return sorted(used - set(inputs))


# ------------------------------------------------------------------ files and state


def flow_dir(data_dir: Path, run_id: str) -> Path:
    return data_dir / "flows" / run_id


def state_file(data_dir: Path, run_id: str) -> Path:
    return flow_dir(data_dir, run_id) / "state.json"


def load(data_dir: Path, run_id: str) -> dict | None:
    if not RUN_ID.match(run_id or ""):
        return None
    try:
        return json.loads(state_file(data_dir, run_id).read_text())
    except (OSError, json.JSONDecodeError):
        return None


def update(data_dir: Path, run_id: str):
    """`with update(...) as box:` reads and writes the run's state under a lock (box["data"])."""
    return locked_json(state_file(data_dir, run_id), None)


def _node(path: str, id_: str, kind: str, routine: str = "") -> dict:
    return {"path": path, "id": id_, "kind": kind, "routine": routine, "status": "pending", "outputs": [],
            "answer": None, "cost_usd": "0", "note": "", "sessions": [], "children": []}


def own_cost(node: dict) -> Decimal:
    return Decimal(node.get("cost_usd") or 0)


def tree_cost(node: dict) -> Decimal:
    """What the node and everything below it cost."""
    return own_cost(node) + sum((tree_cost(c) for c in node["children"]), Decimal(0))


def find(node: dict, path: str) -> dict | None:
    if node["path"] == path:
        return node
    for c in node["children"]:
        got = find(c, path)
        if got:
            return got
    return None


def _union(nodes: list[dict]) -> list[str]:
    out: list[str] = []
    for n in nodes:
        out += [f for f in n["outputs"] if f not in out]
    return out


def _leaf_kind(step: dict, table: dict) -> str:
    if "run" in step:
        return "flow" if table.get(step["run"], {}).get("kind") == "flow" else "build"
    return "agent" if "agent" in step else "check" if "check" in step else "pack" if "pack" in step else "ask"


def _label(step: dict) -> str:
    return step.get("run") or step.get("agent") or step.get("pack") or ""


def _not_run(node: dict) -> list[tuple[str, str]]:
    """(path, why) of every step below the node that did not run."""
    out: list[tuple[str, str]] = []
    for c in node["children"]:
        out += [(c["path"], c["note"])] if c["status"] == "not run" else _not_run(c)
    return out


def _budget(routine: dict, settings: dict) -> Decimal:
    return Decimal(str(routine.get("budget_usd") or settings["flows.budget_usd"]))


def create(data_dir: Path, project: Path, session: str, name: str, inputs: dict, settings: dict) -> dict:
    """Check the flow and make its run (not started yet). Raises FlowError when it cannot run."""
    root = pb.git_root(Path(project)) if Path(project).is_dir() else None
    if root is None:
        raise FlowError(f"{project} is not inside a git repository: a flow reads what its steps changed from git.")
    table = graph(name, root, data_dir, settings)
    routine = table[name]
    missing = missing_inputs(routine, inputs)
    if missing:
        raise FlowError("The flow uses " + ", ".join("{" + m + "}" for m in missing) + ": give "
                        + " ".join(f"--input {m}=<value>" for m in missing) + ".")
    _refuse_if_busy(data_dir, str(root), None)
    run_id = pb._new_run_id()
    flow_dir(data_dir, run_id).mkdir(parents=True, exist_ok=True)
    tree = _node("", name, "flow", name)
    tree["children"] = [_node(s["id"], s["id"], "each" if s.get("for_each") else _leaf_kind(s, table), _label(s))
                        for s in routine["step"]]
    state = {"run_id": run_id, "project": str(root), "project_key": key_of(str(root)), "session": session,
             "routine": name, "inputs": dict(inputs), "model": runner.caller_model(session), "status": "running",
             # the files the user named, taken from their own inputs only: never from what a step computed
             "named": owns.input_names(root, inputs),
             "started": pb._now(), "steps_run": 0, "max_steps": int(settings["flows.max_steps"]),
             "budget_usd": str(_budget(routine, settings)), "question": None, "tree": tree}
    with update(data_dir, run_id) as box:
        box["data"] = state
    return state


def _refuse_if_busy(data_dir: Path, project: str, except_run: str | None) -> None:
    """One flow at a time per repository."""
    for f in sorted((data_dir / "flows").glob("*/state.json")):
        other = load(data_dir, f.parent.name)
        if (other and other["run_id"] != except_run and other.get("project") == project
                and other["status"] == "running" and is_live(data_dir, other["run_id"])):
            raise FlowError(f"Another flow of this repository is running ({other['routine']}, run {other['run_id']}): "
                            "wait for it, or stop it with flow-stop.")


def runner_info(data_dir: Path, run_id: str) -> dict:
    try:
        return json.loads((flow_dir(data_dir, run_id) / "runner.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def is_live(data_dir: Path, run_id: str) -> bool:
    """Whether the run's process is alive."""
    pid = runner_info(data_dir, run_id).get("pid")
    return bool(pid) and runner.alive(pid)


def launch(data_dir: Path, run_id: str) -> dict:
    """Start the run's process, detached, and note its pid."""
    state = load(data_dir, run_id)
    folder = flow_dir(data_dir, run_id)
    old = runner_info(data_dir, run_id)
    with open(folder / "runner.err", "a") as err_fh:
        proc = subprocess.Popen([sys.executable, str(runner.SCRIPTS_DIR / "orchestra.py"), "--data", str(data_dir),
                                 "flow-run", "--run", run_id],
                                cwd=state["project"], start_new_session=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=err_fh)
    info = {"pid": proc.pid, "started": time.time(), "launches": old.get("launches", 0) + 1}
    (folder / "runner.json").write_text(json.dumps(info))
    return info


def start(data_dir: Path, project: Path, session: str, name: str, inputs: dict, settings: dict) -> dict:
    """`create`, then start the process."""
    state = create(data_dir, project, session, name, inputs, settings)
    launch(data_dir, state["run_id"])
    return state


# ------------------------------------------------------------------ running


class _Output(str):
    """What a command printed (standard output, then standard error), with `stdout` the standard output alone."""

    def __new__(cls, stdout: str, stderr: str) -> "_Output":
        out = super().__new__(cls, stdout + stderr)
        out.stdout = stdout
        return out


def run_shell(cmd: str, cwd: Path, timeout: int, env: dict | None = None) -> tuple[int | None, str]:
    """A check step's command: (exit code, output); the code is None when it ran past its time or did not start.
    `env` holds the placeholder values the command refers to."""
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, **(env or {})})
    except subprocess.TimeoutExpired:
        return None, f"stopped after {timeout} s"
    except OSError as exc:
        return None, str(exc)
    return r.returncode, _Output(r.stdout, r.stderr)


def run_pack(data_dir: Path, pack: str, input_file: Path, session: str, model: str | None, project: Path,
             max_usd: str, started) -> dict:
    """A pack step's job pack on the engine, waited for: its result object, with `sessions` the ids of every agent
    attempt. `started(run_id)` is called once the run exists, so that flow-stop can stop it."""
    run = packs.start(data_dir, pack, input_file, session, model, project, max_usd=max_usd)
    started(run)
    out = packs.wait(data_dir, run, PACK_POLL_S)
    while out["status"] == "running":
        out = packs.wait(data_dir, run, PACK_POLL_S)
    state = packs._load_state(packs.run_dir(data_dir, run)) or {}
    return {**out, "sessions": [s["session"] for s in state.get("sessions") or []]}


def _inside_outputs(project: Path, listed) -> list[str]:
    """The paths of `listed` that are project-relative and name an existing file inside the project; others are
    ignored."""
    root, out = project.resolve(), []
    for p in listed if isinstance(listed, list) else []:
        if not isinstance(p, str) or not p or posixpath.isabs(p):
            continue
        try:
            target = (root / p).resolve()
            if not (target.is_relative_to(root) and target.is_file()):
                continue
        except (OSError, ValueError):
            continue
        rel = target.relative_to(root).as_posix()
        if rel not in out:
            out.append(rel)
    return out


def _listed(printed: str) -> tuple[list[str], str]:
    """The outputs a check step with `items` states: the last non-empty line of its standard output, a JSON array of
    non-empty strings, in order and without repeats. Returns (outputs, "") or ([], why it cannot be read)."""
    last = next((ln.strip() for ln in reversed(printed.split("\n")) if ln.strip()), "")
    if not last:
        return [], "items: the step printed nothing on standard output; its last line must be a JSON array"
    try:
        listed = json.loads(last)
    except (ValueError, RecursionError):
        listed = None
    if not isinstance(listed, list):
        return [], "items: the last line of standard output is not a JSON array"
    for item in listed:
        # a NUL or a lone surrogate could not be handed on to a command
        if not (isinstance(item, str) and item.strip() and "\0" not in item
                and not any("\ud800" <= c <= "\udfff" for c in item)):
            return [], "items: every entry of the JSON array must be a non-empty string"
    return list(dict.fromkeys(listed)), ""


def price_sessions(headless: list[dict]) -> tuple[Decimal, list[str]]:
    """(what these sessions cost, the ones that could not be priced); `headless` is a playbook state's list. A model
    with no price counts at the estimate (the shared `runner.price_sessions`); an unreadable session is listed, never
    free, and never a raw ledger error."""
    priced = runner.price_sessions([h["session"] for h in headless])
    return priced["usd"], priced["unknown"]


class _Ctx:
    """Where a step runs: its flow routine and inputs, the nodes of its sibling steps, the flows around it."""

    def __init__(self, routine: dict, inputs: dict, by_id: dict, chain: list[dict], item: str | None = None):
        self.routine, self.inputs, self.by_id, self.chain, self.item = routine, inputs, by_id, chain, item

    def with_item(self, item: str) -> "_Ctx":
        return _Ctx(self.routine, self.inputs, self.by_id, self.chain, item)


class _Run:
    """One run of a flow in this process. The seams are for tests: agent_fn(agent, prompt, cwd, model, log_path),
    check_fn(command, cwd, timeout, env), drive_fn(data_dir, session, run_id, review_model), price_fn(headless),
    pack_fn (as run_pack)."""

    def __init__(self, data_dir: Path, state: dict, settings: dict, agent_fn=None, check_fn=None, drive_fn=None,
                 price_fn=None, pack_fn=None):
        self.data_dir, self.state, self.settings = data_dir, state, settings
        os.environ.setdefault("CLAUDE_PLUGIN_DATA", str(data_dir))  # run_agent reads the data folder, as in drive()
        self.agent_fn = agent_fn or runner.run_agent
        self.check_fn = check_fn or run_shell
        self.drive_fn = drive_fn or runner.drive
        self.price_fn = price_fn or price_sessions
        self.pack_fn = pack_fn or run_pack
        self.project = Path(state["project"])
        self.folder = flow_dir(data_dir, state["run_id"])
        self.table: dict[str, dict] = {}
        self.record: dict | None = None  # the running step's owns record; its snapshot stays out of state.json

    def save(self) -> None:
        with update(self.data_dir, self.state["run_id"]) as box:
            box["data"] = self.state

    def go(self) -> None:
        state, root = self.state, self.state["tree"]
        try:
            self.table = graph(state["routine"], self.project, self.data_dir, self.settings)
        except FlowError as exc:
            self.finish("fail", str(exc))
            return
        routine = self.table[state["routine"]]
        state["max_steps"] = int(self.settings["flows.max_steps"])
        state["budget_usd"] = root["budget_usd"] = str(_budget(routine, self.settings))
        state["question"] = None
        root["status"] = "running"
        try:
            result = self.level(root, routine, state["inputs"], [root])
        except _Pause:
            self.finish("paused")
        except _Stop as exc:
            self.finish("stopped", str(exc))
        else:
            self.finish(result)

    def finish(self, status: str, note: str = "") -> None:
        """End the run for now: settle the nodes still running, save, write the report."""
        root = self.state["tree"]
        _settle(root, {"paused": "paused", "stopped": "pending"}.get(status, "fail"))
        root["status"] = {"pass": "pass", "paused": "paused"}.get(status, "fail")
        if status == "pass" and _not_run(root):
            note = "\n".join(["did not run:", *(f"{path}: {why}" for path, why in _not_run(root))])
        if note:
            root["note"] = note
        self.state["status"] = status
        if status != "paused":
            self.state["question"] = None
        self.save()
        write_report(self.data_dir, self.state)

    # -------------------------------------------------------------- one level of steps

    def kids(self, node: dict, routine: dict) -> list[dict]:
        old = {c["id"]: c for c in node["children"]}
        out = []
        for s in routine["step"]:
            path = f"{node['path']}/{s['id']}" if node["path"] else s["id"]
            out.append(old.get(s["id"]) or _node(path, s["id"], "each" if s.get("for_each") else _leaf_kind(s, self.table),
                                                 _label(s)))
        node["children"] = out
        return out

    def level(self, node: dict, routine: dict, inputs: dict, chain: list[dict]) -> str:
        """Run a flow's steps in order. Returns pass or fail."""
        if routine.get("owns") == owns.ENFORCE:
            node["require_owns"] = True  # for every step below this flow too
        if routine.get("gate_fix_levels"):
            node["gate_fix_levels"] = list(routine["gate_fix_levels"])  # for every step below this flow too
        if routine.get("review_required"):
            node["require_review"] = True  # for every step below this flow too
        kids = self.kids(node, routine)
        by_id = {k["id"]: k for k in kids}
        ctx = _Ctx(routine, inputs, by_id, chain)
        result = "pass"
        for step, kid in zip(routine["step"], kids):
            if kid["status"] == "pass":
                continue
            bad = [n for n in step["needs"] if by_id[n]["status"] in ("fail", "skipped")]
            if bad:
                kid["status"], kid["note"] = "skipped", f"needs {', '.join(bad)}, which did not pass"
                self.save()
                continue
            why = self.left_out(step, ctx)
            if why:  # costs nothing, counts no step, and is never a pass; a resume looks again
                kid.update(status="not run", note=why, outputs=[], answer=None)
                kid.pop("result", None)
                self.save()
                continue
            if step.get("for_each"):
                self.each(step, kid, ctx)
            else:
                self.one(step, kid, ctx)
            self.save()
            if kid["status"] == "fail":
                result = "fail"
                if step["on_fail"] != "continue":
                    break
        return result

    def left_out(self, step: dict, ctx: _Ctx) -> str:
        """Why the step does not run, or "": a step it needs did not run, its `unless` input, or nothing to run."""
        missed = [n for n in step["needs"] if ctx.by_id[n]["status"] == "not run"]
        if missed:
            return f"needs {', '.join(missed)}, which did not run"
        name = step.get("unless")
        if name and str(ctx.inputs.get(name, "")).strip().lower() in YES:
            return f"the input {name} is set"
        return step.get("absent", "")

    @staticmethod
    def say_fallback(step: dict, node: dict) -> None:
        """A step that ran its else_run says so, and why. One whose routine never started says no such thing."""
        ran = node.get("ran") or any(c.get("ran") for c in node["children"])
        if "fallback" in step and ran:
            name, why = step["fallback"]
            said = f"ran {step['run']} instead of {name}: {why}"
            node["note"] = "\n".join(x for x in (said, node["note"]) if x)

    def each(self, step: dict, node: dict, ctx: _Ctx) -> None:
        """A step over each output of another step: one child per item."""
        source = ctx.by_id[step["for_each"].rsplit(".", 1)[0]]
        items = sorted(source["outputs"], key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p)])
        node.update(status="running", note="", outputs=[])
        self.save()
        if not items:
            node.update(status="pass", note=f"nothing to repeat over: step {source['id']} made no files", children=[])
            return
        old = {c["path"]: c for c in node["children"]}
        node["children"] = [old.get(f"{node['path']}[{i}]") or _node(f"{node['path']}[{i}]", step["id"],
                                                                      _leaf_kind(step, self.table), _label(step))
                            for i in range(1, len(items) + 1)]
        failed = False
        for item, child in zip(items, node["children"]):
            if child["status"] == "pass":
                continue
            self.one(step, child, ctx.with_item(item))
            self.save()
            if child["status"] == "fail":
                failed = True
                if step["on_fail"] != "continue":
                    break
        node["outputs"] = [] if failed and step.get("items") else _union(node["children"])
        node["status"] = "fail" if failed else "pass"
        self.say_fallback(step, node)

    def hold(self) -> None:
        """Stop everything: the flow waits here until Resume."""
        stop_all.wait(self.data_dir, self.project)

    def one(self, step: dict, node: dict, ctx: _Ctx) -> None:
        self.hold()
        node.update(status="running", note="", outputs=[], answer=None)
        for key in ("child", "result", "pack_run", "ran"):
            node.pop(key, None)
        self.save()
        self.record = None
        try:
            try:
                if "ask" in step:
                    self.do_ask(step, node, ctx)
                elif "check" in step:
                    self.do_check(step, node, ctx)
                elif "agent" in step:
                    self.do_agent(step, node, ctx)
                elif "pack" in step:
                    self.do_pack(step, node, ctx)
                else:
                    target = self.table[step["run"]]
                    (self.do_flow if target["kind"] == "flow" else self.do_build)(step, node, ctx, target)
            except _Fail as exc:
                node["status"], node["note"] = "fail", str(exc)
        finally:  # also when the step raised or the budget stopped it
            if self.record:
                record, self.record = self.record, None
                self.judge(node, owns.end(self.project, record), record)
                if step.get("items") and node["status"] != "pass":
                    node["outputs"] = []  # a failed step lists nothing
                self.save()
                self.pending(node).unlink(missing_ok=True)
        self.say_fallback(step, node)

    # -------------------------------------------------------------- what a persona owns

    @staticmethod
    def required(ctx: _Ctx) -> bool:
        return any(flow.get("require_owns") for flow in ctx.chain)

    def watch(self, node: dict, ctx: _Ctx, pid: str | None) -> None:
        """Before a step a persona answers for: take the snapshot `one` compares with when the step is over."""
        if pid:
            record = owns.begin(self.project, pid, self.settings, self.required(ctx), self.state.get("named", []))
            self.record = self.keep(node, ctx, record)

    def pending(self, node: dict) -> Path:
        """Where a step's owns record stays until the step is judged: a killed process leaves it."""
        return self.folder / f"owns-{hashlib.sha256(node['path'].encode()).hexdigest()[:16]}.json"

    def keep(self, node: dict, ctx: _Ctx, record: dict | None) -> dict | None:
        """The record to check the step with: the one an attempt that never ended left, else `record`, now on disk."""
        path = self.pending(node)
        try:
            left = json.loads(path.read_text())
        except FileNotFoundError:
            left = None
        except (OSError, ValueError):
            return record and {**record, "error": "an interrupted attempt's record could not be read"}
        if left:  # a new snapshot would take what that attempt changed as there before the run
            if owns.mode(self.settings, self.required(ctx)) == owns.ENFORCE:
                left["mode"] = owns.ENFORCE
            return left
        if record:
            part = path.with_suffix(".part")
            part.write_text(json.dumps(record))
            os.replace(part, path)
        return record

    def judge(self, node: dict, result: dict, record: dict) -> None:
        """Keep a step's owns result on its node, say it in the note and fail the step when the result does."""
        earlier = node.get("owns")
        head = (record.get("before") or {}).get("head")
        if earlier and earlier["outside"]:
            # an earlier attempt of this step is the same run's: what it did not restore is still the run's change
            head = earlier.get("head") or head
            try:
                still = set(owns.changed(self.project, {"head": head, "files": {}}))
            except (owns.OwnsError, OSError):
                still = set(earlier["outside"])
            left = [p for p in earlier["outside"] if p in still and p not in result["outside"]]
            if left:
                result = {**result, "outside": sorted([*result["outside"], *left]),
                          "mode": owns.ENFORCE if earlier["failed"] else result["mode"],
                          "failed": result["failed"] or earlier["failed"]}
        node["owns"] = {**result, "head": head}
        said = owns.lines(result)
        if said:
            node["note"] = "\n".join(x for x in (node["note"], *said) if x)
        if result["failed"]:
            node["status"] = "fail"

    # -------------------------------------------------------------- placeholders and limits

    def sub(self, text: str, ctx: _Ctx, env: dict | None = None, files: bool = False) -> str:
        """Fill the placeholders of `text`. With `env` (a shell command) no value is put into the text: each goes
        into an environment variable, added to `env`, and the text refers to it. A shell never runs what a variable
        holds, whatever quotes the command's author wrote around the placeholder. With `files` outputs are joined
        with commas."""
        def one(m: re.Match) -> str:
            ref, what, plain = m.groups()
            if plain:
                if plain == "item" and ctx.item is not None:
                    values = [ctx.item]
                elif plain in ctx.inputs:
                    values = [str(ctx.inputs[plain])]
                else:
                    raise _Fail(f"unknown placeholder {{{plain}}}: it is not an input of the flow"
                                + (" and there is no for_each here" if plain == "item" else ""))
            else:
                src = ctx.by_id.get(ref)
                if (src is None or src["status"] != "pass" or (what == "answer" and src["kind"] != "ask")
                        or (what == "result" and "result" not in src)):
                    kind = {"answer": "ask ", "result": "check or pack "}.get(what, "")
                    raise _Fail(f"unknown placeholder {{{ref}.{what}}}: there is no finished "
                                f"{kind}step {ref!r} before this one")
                if what == "answer" and src.get("options") and (src["answer"] or "") not in src["options"]:
                    # never a choice: a missing or unreadable answer is not one of the options
                    raise _Fail(f"the answer of ask step {ref!r} is missing or not one of its options "
                                f"({', '.join(src['options'])})")
                if what == "result":
                    text_of = (json.dumps(src["result"], ensure_ascii=False) if src["kind"] == "pack"
                               else src["result"])
                    values = [text_of.replace("\0", "")]  # an environment variable holds no NUL
                else:
                    values = list(src["outputs"]) if what == "outputs" else [src["answer"] or ""]
            if env is not None:
                names = []
                for v in values:
                    names.append(f"ORCHESTRA_V{len(env)}")
                    env[names[-1]] = v
                return " ".join(f'"${{{n}}}"' for n in names)
            return ("," if files else " ").join(values)
        return PLACEHOLDER.sub(one, text)

    def values(self, step: dict, ctx: _Ctx) -> dict:
        return {k: self.sub(v, ctx, files=(k == "files")) for k, v in step.get("input", {}).items()}

    def left(self, ctx: _Ctx) -> Decimal:
        """What is left for a step: the least any flow around it has left of its budget."""
        return min(Decimal(flow["budget_usd"]) - tree_cost(flow) for flow in ctx.chain)

    def check_budgets(self, ctx: _Ctx) -> None:
        """Stop the run when a flow around the step has spent its budget."""
        for flow in ctx.chain:
            spent, budget = tree_cost(flow), Decimal(flow["budget_usd"])
            if spent >= budget:
                raise _Stop(f"budget: {'the flow' if flow['path'] == '' else 'flow ' + flow['path']} has spent "
                            f"{ledger.usd(spent)} of its {ledger.usd(budget)}; no step was started after that")

    def begin(self, ctx: _Ctx) -> None:
        """Before a run, agent, check or pack step: its flows' budgets and the step limit."""
        self.check_budgets(ctx)
        if self.state["steps_run"] >= self.state["max_steps"]:
            raise _Stop(f"the step limit of {self.state['max_steps']} was reached (setting flows.max_steps)")
        self.state["steps_run"] += 1

    def release_limit(self) -> None:
        """Before an agent or pack step: Autonomous Mode's release limit. An implementation step's runner checks it
        before each of its own stages."""
        from . import gates  # late: only the mode needs it

        why = gates.release_stop(self.data_dir, self.project, self.settings, "a new stage",
                                 self.state.get("session") or "")
        if why:
            raise _Stop(why)

    def charge(self, node: dict, headless: list[dict], qa_usd: Decimal = Decimal(0)) -> None:
        """Price a step's sessions into its own cost, with `qa_usd`, what a build's QA reported (QA is none of its
        sessions). A session that cannot be priced ends the run."""
        if not headless and not qa_usd:
            return
        node["sessions"] += [h["session"] for h in headless]
        total, missing = self.price_fn(headless) if headless else (Decimal(0), [])
        node["cost_usd"] = str(own_cost(node) + total + qa_usd)
        self.save()
        if missing:
            raise _Stop(f"the cost of step {node['path']} could not be read (session {', '.join(missing)}), so the "
                        "budget can no longer be kept; nothing was guessed")

    def next_n(self) -> int:
        self.state["counter"] = self.state.get("counter", 0) + 1
        return self.state["counter"]

    # -------------------------------------------------------------- the kinds of step

    def do_ask(self, step: dict, node: dict, ctx: _Ctx) -> None:
        text = self.sub(step["ask"], ctx)
        node.pop("options", None)
        options = (self.options_from(step["options_from"], ctx) if "options_from" in step
                   else list(step.get("options") or []))
        node.update(status="paused", note=text)
        if options:
            node["options"] = options
        self.state["question"] = {"path": node["path"], "text": text, **({"options": options} if options else {})}
        raise _Pause()

    def options_from(self, ref: str, ctx: _Ctx) -> list[str]:
        """The options of an ask step: the lines the check step `ref` printed, stripped, without empty ones. Lines that
        differ only in case are one, as an answer is matched without case."""
        src = ctx.by_id.get(ref)
        if src is None or src["status"] != "pass" or "result" not in src:
            raise _Fail(f"options_from: there is no finished check step {ref!r} before this one")
        lines: dict[str, str] = {}
        for line in src["result"].splitlines():
            if line.strip():
                lines.setdefault(line.strip().lower(), line.strip())
        options = list(lines.values())
        if len(options) < 2:
            raise _Fail(f"options_from: step {ref!r} printed fewer than two different lines, so there is nothing to choose")
        if len(options) > MAX_OPTIONS:
            raise _Fail(f"options_from: step {ref!r} printed {len(options)} different lines; the most is {MAX_OPTIONS}")
        if any(len(o) > OPTION_MAX for o in options):
            raise _Fail(f"options_from: step {ref!r} printed a line over {OPTION_MAX} characters")
        return options

    def do_check(self, step: dict, node: dict, ctx: _Ctx) -> None:
        env: dict[str, str] = {}
        cmds = [self.sub(c, ctx, env=env) for c in step["check"]]
        self.begin(ctx)
        self.watch(node, ctx, routines.persona_of(ctx.routine["name"]))
        lines: list[str] = []
        printed = ""
        code: int | None = 0
        for cmd in cmds:
            self.hold()  # the command that was running has finished; the next is a new step
            code, out =self.check_fn(cmd, self.project, step["check_timeout"], env)
            printed += getattr(out, "stdout", out)
            lines += out.strip().splitlines()
            if code != 0:
                lines.append(f"failed ({'exit ' + str(code) if code is not None else 'not finished'}): {cmd}")
                break
        node["status"] = "pass" if code == 0 else "fail"
        node["note"] = "\n".join(lines[-TAIL_LINES:])
        node["result"] = (printed if len(printed) <= RESULT_MAX
                          else printed[:RESULT_MAX - len(RESULT_CUT)] + RESULT_CUT)
        if step.get("items") and code == 0:
            # read from all that was printed: the result above may be cut
            listed, why = _listed(printed)
            if why:
                node["status"], node["note"] = "fail", "\n".join([*lines[-TAIL_LINES:], why])
            else:
                node["outputs"] = listed

    def do_pack(self, step: dict, node: dict, ctx: _Ctx) -> None:
        values = self.values(step, ctx)
        values.setdefault("root", str(self.project))
        try:
            loaded = packs.load_pack(step["pack"])
            # as packs.start does for a run given no cap of its own, which this one is given
            refusal = cfg.spend_refusal(cfg.load(self.data_dir, self.project)["problems"])
        except (packs.PackError, cfg.SettingsError) as exc:
            raise _Fail(str(exc)) from None
        if refusal:
            raise _Fail(f"The run could not start: {refusal}")
        self.release_limit()
        self.begin(ctx)
        self.watch(node, ctx, step["pack"].partition(":")[0])
        left = self.left(ctx)
        # the lower of what the job would get anyway and what the flow has left
        own = packs.run_cap(self.data_dir, loaded.get("max_usd"), None, self.project)
        cap = str(left) if own is None or left <= Decimal(own) else own
        path = self.folder / f"pack-{self.next_n()}.json"
        path.write_text(json.dumps(values, indent=2))

        def started(run_id: str) -> None:
            node["pack_run"] = run_id
            self.save()

        try:
            out = self.pack_fn(self.data_dir, step["pack"], path, self.state["session"], self.state.get("model"),
                               self.project, cap, started)
        except (packs.PackError, OSError) as exc:
            raise _Fail(str(exc)) from None
        status, error, result = out.get("status"), str(out.get("error") or ""), out.get("result")
        if result is not None:
            node["result"] = result
        if status == "pass":
            node["status"], node["note"] = "pass", ""
            node["outputs"] = _inside_outputs(self.project, result.get("outputs") if isinstance(result, dict) else None)
        else:
            node["status"] = "fail"
            node["note"] = f"{step['pack']} ended {status}: {error or 'no reason given'}"
        self.charge(node, [{"session": s, "stage": "pack", "mode": "pack"} for s in out.get("sessions") or []])
        if status == "stopped" and error.startswith("budget:"):
            raise _Stop(f"budget: the job pack of step {node['path']} was stopped: {error[len('budget:'):].strip()}")

    def do_agent(self, step: dict, node: dict, ctx: _Ctx) -> None:
        values = self.values(step, ctx)
        skill = routines.skills(self.project, self.data_dir, routines.persona_of(ctx.routine["name"])).get(step["agent"])
        if skill is None:
            raise _Fail(f"there is no implementation skill {step['agent']!r}")
        try:
            pack = pb._load_pack(stages.DEFAULT["build"])
            before = pb._dirty(self.project)
        except pb.PlaybookError as exc:
            raise _Fail(str(exc)) from None
        agent = pack["agents"]["step_up" if step["tier"] == "strong" else "draft"]
        parts = [f"## {head}\n{skill[key]}" for key, head in (("draft", "Rules"), ("inventory", "Inventory")) if skill[key]]
        parts += [f"## {k}\n{v}" for k, v in values.items()] + ["Change only what these ask."]
        self.release_limit()
        self.begin(ctx)
        self.watch(node, ctx, routines.persona_of(ctx.routine["name"]))
        log = self.folder / f"agent-{self.next_n()}.err"
        headless, failure = [], None
        try:
            tries = 0
            while tries < runner.AGENT_ATTEMPTS:  # one failed attempt is tried once more
                self.hold()
                stops_before = stop_all.count(self.data_dir)
                if failure:
                    self.check_budgets(ctx)
                # passed only to run_agent, so that a stand-in takes the five arguments alone
                budget = ({"max_budget_usd": runner.budget_arg(self.left(ctx))}
                          if self.agent_fn is runner.run_agent else {})
                try:
                    _, sid = self.agent_fn(agent, "\n\n".join(parts), str(self.project), self.state.get("model"), log,
                                           **budget)
                except runner.RunnerError as exc:
                    self.charge(node, [{"session": s, "stage": "draft", "mode": "draft"} for s in exc.sessions])
                    if stop_all.cut_short(self.data_dir, self.project, stops_before):
                        continue  # not a failure: it runs again after Resume
                    failure = exc
                    tries += 1
                    if exc.budget_stopped:
                        break
                    continue
                if stop_all.cut_short(self.data_dir, self.project, stops_before):
                    self.charge(node, [{"session": sid, "stage": "draft", "mode": "draft"}])
                    continue
                headless, failure = [{"session": sid, "stage": "draft", "mode": "draft"}], None
                break
        finally:
            try:
                after = pb._dirty(self.project)
                node["outputs"] = sorted(p for p in {*before, *after}
                                         if (p in before) != (p in after) or before.get(p) != after.get(p))
            except pb.PlaybookError:
                pass
        node["status"], node["note"] = ("fail", str(failure)) if failure else ("pass", "")
        self.charge(node, headless)
        if failure and failure.budget_stopped:
            raise _Stop(f"budget: step {node['path']} was stopped at what its flow had left; it was not tried again")

    def do_flow(self, step: dict, node: dict, ctx: _Ctx, target: dict) -> None:
        values = self.values(step, ctx)
        self.begin(ctx)
        node["ran"] = True
        parent = ctx.chain[-1]
        # a child's budget is what its parent has left, or less when it names its own
        left = Decimal(parent["budget_usd"]) - (tree_cost(parent) - tree_cost(node))
        node["budget_usd"] = str(min(left, Decimal(str(target["budget_usd"]))) if "budget_usd" in target else left)
        result = self.level(node, target, values, [*ctx.chain, node])
        node["outputs"] = _union(node["children"])
        node["status"] = result

    def ticket(self, values: dict, job: str, ctx: _Ctx) -> str:
        """The ticket a step builds, or "": its input `ticket`, else its job when that is a ticket file of the queue,
        else the flow's input `ticket`."""
        given = values.pop("ticket", "").strip()
        if given:
            return given
        if job:
            path = (self.project / job).resolve()  # an absolute job stays as it is
            queues = (self.project / "docs" / "queue" / "tickets", self.project / "tickets")
            if path.suffix == ".md" and path.is_file() and path.parent in [q.resolve() for q in queues]:
                return str(path)
        return str(ctx.inputs.get("ticket", "")).strip()

    def do_build(self, step: dict, node: dict, ctx: _Ctx, target: dict) -> None:
        values = self.values(step, ctx)
        job, files = values.pop("job", ""), values.pop("files", "")
        try:  # --ticket goes only with a routine whose review gate lists QA: any other refuses it
            qa = pb.wants_qa(target.get("review_gate") or "")
        except pb.PlaybookError as exc:
            raise _Fail(str(exc)) from None
        ticket = self.ticket(values, job, ctx) if qa else ""
        n = self.next_n()
        jobfile = ""
        if job and not values:
            jobfile = job if Path(job).is_absolute() else str(self.project / job)
        elif job or values:
            text = f"# {ctx.routine['name']}: {step['id']}\n\n"
            if job:
                try:
                    p = Path(job) if Path(job).is_absolute() else self.project / job
                    text += p.read_text().strip() + "\n\n"
                except OSError:
                    raise _Fail(f"there is no job file at {job}") from None
            text += "".join(f"## {k}\n\n{v}\n\n" for k, v in values.items())
            jobfile = str(self.folder / f"job-{n}.md")
            Path(jobfile).write_text(text)
        else:
            raise _Fail("an implementation step needs input.job, or other input to make its job from")
        self.begin(ctx)
        session = f"flow-{self.state['run_id']}-{n}"
        argv = ["--routine", step["run"], "--job", jobfile, "--root", str(self.project)]
        if files:
            argv += ["--files", files]
        if ticket:
            argv += ["--ticket", ticket]
        if self.required(ctx) and routines.persona_of(target["name"]):
            argv += ["--owns", owns.ENFORCE]
        levels = [lv for lv in pb.LEVELS if any(lv in flow.get("gate_fix_levels", ()) for flow in ctx.chain)]
        if levels:
            argv += ["--fix-levels", ",".join(levels)]
        if any(flow.get("require_review") for flow in ctx.chain):
            argv.append("--require-review")
        try:
            st = pb.start_build(self.data_dir, session, self.project, argv, self.settings)
        except pb.PlaybookError as exc:
            node["status"], node["note"] = "fail", str(exc)
            return
        review_model = self.state.get("model")
        # the build's cap is the lower of its own (pack and user limits) and what the flow has left
        left = self.left(ctx)
        flow_capped = st.get("max_usd") is None or left <= Decimal(st["max_usd"])
        with pb.update(self.data_dir, session) as box:
            if flow_capped:
                box["data"]["max_usd"] = str(left)
            box["data"].update(caller_session=self.state["session"], flow_run=self.state["run_id"], one_turn=True,
                               review_model=review_model)
            if box["data"].get("owns"):
                # the files the user named for the flow, not what this step was given
                box["data"]["owns"]["named"] = self.state.get("named", [])
            record = self.keep(node, ctx, box["data"].get("owns"))
            if record:
                box["data"]["owns"] = st["owns"] = record
            if box["data"].get("gate"):
                box["data"]["gate"]["model"] = (self.settings.get("playbook.counsel_model") or review_model
                                                or "sonnet")
        node["child"] = {"session": session, "run": st["run_id"]}
        node["ran"] = True
        (pb.state_run_dir(st, self.data_dir) / "flow_run").write_text(self.state["run_id"] + "\n")
        self.save()
        error = None
        try:
            self.drive_fn(self.data_dir, session, st["run_id"], review_model)
        except runner.RunnerError as exc:
            error = str(exc)
        final = pb.load(self.data_dir, session) or st
        try:
            self.build_report(final)
        except OSError:
            pass
        try:
            node["outputs"] = pb.changed_files(final)
        except pb.PlaybookError:
            pass
        # a run the budget stopped is never a pass, even after a passed check: its review did not finish
        if error is None and pb.passed(final) and not pb.budget_stopped(final):
            node["status"], node["note"] = "pass", ""
        else:
            node["status"], node["note"] = "fail", error or final.get("outcome") or "the implementation did not pass"
        checked = final.get("owns_result")
        if checked is None and final.get("owns"):  # the build never finished, so it did not check itself
            checked = owns.end(self.project, final["owns"])
        if checked:
            self.judge(node, checked, final["owns"])
            self.save()
            self.pending(node).unlink(missing_ok=True)
        self.charge(node, final.get("headless", []), Decimal(final.get("qa_usd") or "0"))
        if str(final.get("outcome") or "").startswith("release-limit:"):
            raise _Stop(final["outcome"])
        if flow_capped and pb.budget_stopped(final):
            raise _Stop(f"budget: the implementation of step {node['path']} was stopped at what its flow had left "
                        f"({ledger.usd(left)})")

    def build_report(self, final: dict) -> None:
        """The implementation's own report.md, as `implement-wait` writes it; the calling session's cost belongs to no flow child."""
        costs, err = None, None
        try:
            stages_cost, missing = runner.headless_costs(final, ledger.load_rates(), estimate=True)
            costs = {s: str(stages_cost.get(s, Decimal(0))) for s in pb.STAGES}
            costs["review"] = str(Decimal(costs["review"]) + Decimal(final.get("qa_usd") or "0"))  # as run_costs does
            err = f"{len(missing)} stage session(s) not found" if missing else None
        except (ledger.LedgerError, OSError) as exc:
            err = str(exc)
        text = pb.report(final, self.data_dir, costs, err)
        if costs is not None and err:
            text += f"Cost note: {err}\n"
        (pb.state_run_dir(final, self.data_dir) / "report.md").write_text(text)
        touch_registry(self.data_dir, final.get("project"), counts=True)


def _settle(node: dict, to: str) -> None:
    """A node still `running` when the run ends for now becomes `to`."""
    for c in node["children"]:
        _settle(c, to)
    if node["status"] == "running":
        node["status"] = to


def execute(data_dir: Path, run_id: str, settings: dict, agent_fn=None, check_fn=None, drive_fn=None,
            price_fn=None, pack_fn=None) -> dict:
    """Run a flow to its end or to its next question, in this process. Returns the final state."""
    state = load(data_dir, run_id)
    if state is None:
        raise FlowError(f"There is no flow run {run_id}.")
    run = _Run(data_dir, state, settings, agent_fn, check_fn, drive_fn, price_fn, pack_fn)
    run.go()
    return run.state


def main(data_dir: Path, run_id: str) -> int:
    """The detached process: `orchestra.py flow-run`. Any unexpected error ends the run `fail` with a note."""
    state = load(data_dir, run_id)
    if state is None or state["status"] != "running":
        return 2
    try:
        execute(data_dir, run_id, cfg.load(data_dir, Path(state["project"]))["values"])
    except Exception as exc:  # the run must end with a reason, never hang half-done
        end(data_dir, run_id, "fail", f"the flow stopped: {type(exc).__name__}: {exc}")
        return 1
    return 0


def end(data_dir: Path, run_id: str, status: str, note: str, nodes_to: str = "fail") -> dict | None:
    """End a run that is still `running` from outside its process (it crashed, died, or was stopped)."""
    with update(data_dir, run_id) as box:
        state = box["data"]
        if not isinstance(state, dict) or state["status"] != "running":
            return state
        _settle(state["tree"], nodes_to)
        state["tree"]["status"] = "fail"
        state["tree"]["note"] = note
        state["status"], state["question"] = status, None
    write_report(data_dir, state)
    return state


# ------------------------------------------------------------------ waiting, resuming, stopping


def wait_command(data_dir: Path, run_id: str) -> str:
    return f'python3 "{runner.SCRIPTS_DIR / "orchestra.py"}" --data "{data_dir}" flow-wait --run "{run_id}"'


def resume_command(data_dir: Path, run_id: str) -> str:
    return (f'python3 "{runner.SCRIPTS_DIR / "orchestra.py"}" --data "{data_dir}" flow-resume --run "{run_id}" '
            '--answer "<the answer>"')


def wait_instruction(data_dir: Path, run_id: str) -> str:
    return ("Orchestra flow, next step: run with Bash, with timeout 600000, exactly: "
            f"`{wait_command(data_dir, run_id)}`. It prints the final report when the flow is over, or the question "
            "when it needs an answer; if it says the flow is still running, run the same command again. "
            "Do nothing else in between.")


def current(node: dict) -> str:
    """The path of the deepest node running now."""
    for c in node["children"]:
        if c["status"] == "running":
            return current(c)
    return node["path"] or node["id"]


def wait(data_dir: Path, run_id: str, wait_s: float) -> tuple[dict | None, str]:
    """Wait up to wait_s for the run to end or to ask. Returns (state, progress line); state is None if no run."""
    deadline = time.monotonic() + wait_s
    while True:
        state = load(data_dir, run_id)
        if state is None:
            return None, "there is no such flow run"
        if state["status"] != "running":
            return state, ""
        if not is_live(data_dir, run_id):
            time.sleep(0.3)  # it may have finished just now
            state = load(data_dir, run_id)
            if state["status"] != "running":
                return state, ""
            end(data_dir, run_id, "fail", "the flow's process is gone without finishing "
                                          f"(see {flow_dir(data_dir, run_id) / 'runner.err'})")
            return load(data_dir, run_id), ""
        if time.monotonic() >= deadline:
            ran = int(time.time() - runner_info(data_dir, run_id).get("started", time.time()))
            return state, (f"Orchestra flow: still running ({ran} s so far; {state['steps_run']} step(s) run; "
                           f"now: {current(state['tree'])}).")
        time.sleep(min(1.0, max(0.05, deadline - time.monotonic())))


def _reset(node: dict) -> None:
    """For a resume: what did not pass is run again from its start; what passed is kept, and so is every cost."""
    for c in node["children"]:
        _reset(c)
    if node["status"] != "pass" and not (node["status"] == "skipped" and node["note"] == "declined"):
        node.update(status="pending", note="", outputs=[], answer=None)


def _declined(node: dict) -> bool:
    return (node["status"] == "skipped" and node["note"] == "declined") or any(_declined(c) for c in node["children"])


def resume(data_dir: Path, run_id: str, answer: str | None) -> dict:
    """Take the answer of a paused run, or take up a run that failed or stopped, and start its process again."""
    state = load(data_dir, run_id)
    if state is None:
        raise FlowError(f"There is no flow run {run_id}.")
    status = state["status"]
    if status == "running":
        raise FlowError(f"The flow run {run_id} is running.")
    if status == "pass":
        raise FlowError(f"The flow run {run_id} passed; there is nothing to resume.")
    if status == "stopped" and _declined(state["tree"]):
        raise FlowError(f"The flow run {run_id} was declined at its question; start the flow again.")
    _refuse_if_busy(data_dir, state["project"], run_id)
    if status == "paused":
        if answer is None or not answer.strip():
            raise FlowError(f"The flow run {run_id} is waiting for an answer to: {state['question']['text']} "
                            "Give it with --answer.")
        node = find(state["tree"], state["question"]["path"])
        if node is None:
            raise FlowError("The question's step is not in the run any more.")
        options = state["question"].get("options") or []
        if options:
            given = answer.strip()
            if given.lower() == "stop":  # always allowed, listed or not
                node.update(status="skipped", note="declined")
                return end_declined(data_dir, state, "the question was answered stop")
            match = next((o for o in options if o.lower() == given.lower()), None)
            if match is None:
                raise FlowError(f"{given!r} is not one of the options for run {run_id}: {', '.join(options)}, or "
                                "stop. The flow is still waiting; answer with one of them.")
            node.update(status="pass", answer=match, note="")
        elif answer.strip().lower() == "no":
            node.update(status="skipped", note="declined")
            return end_declined(data_dir, state)
        else:
            node.update(status="pass", answer=answer.strip(), note="")
    _reset(state["tree"])
    state.update(status="running", question=None)
    state["tree"]["status"] = "running"
    with update(data_dir, run_id) as box:
        box["data"] = state
    launch(data_dir, run_id)
    return state


def end_declined(data_dir: Path, state: dict, note: str = "the question was declined") -> dict:
    state.update(status="stopped", question=None)
    state["tree"].update(status="fail", note=note)
    with update(data_dir, state["run_id"]) as box:
        box["data"] = state
    write_report(data_dir, state)
    return state


def stop(data_dir: Path, run_id: str) -> dict:
    """Kill a running flow's process group and mark it stopped."""
    state = load(data_dir, run_id)
    if state is None:
        raise FlowError(f"There is no flow run {run_id}.")
    if state["status"] != "running":
        raise FlowError(f"The flow run {run_id} is not running (it is {state['status']}).")
    pid = runner_info(data_dir, run_id).get("pid")
    if pid and runner.alive(pid):
        try:
            os.killpg(pid, signal.SIGTERM)
            deadline = time.monotonic() + KILL_WAIT_S
            while runner.alive(pid) and time.monotonic() < deadline:
                time.sleep(0.1)
            if runner.alive(pid):
                os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    # read before the run is ended, which settles the running nodes
    packed = _running_packs((load(data_dir, run_id) or state)["tree"])
    ended = end(data_dir, run_id, "stopped", "stopped with flow-stop", "pending") or state
    # a job pack runs in its own process group, so killing the flow's left it
    for path, pack_run in packed:
        ended = _stop_pack(data_dir, run_id, path, pack_run) or ended
    return ended


def _running_packs(node: dict) -> list[tuple[str, str]]:
    """(node path, pack run id) of every pack step still running."""
    out = [(node["path"], node["pack_run"])] if node["status"] == "running" and node.get("pack_run") else []
    return out + [x for c in node["children"] for x in _running_packs(c)]


def _stop_pack(data_dir: Path, run_id: str, path: str, pack_run: str) -> dict | None:
    """Stop the pack run of a stopped flow's step and charge its sessions to the step. Returns the new state."""
    try:
        packs.stop(data_dir, pack_run)
    except packs.PackError:
        return None
    run = packs._load_state(packs.run_dir(data_dir, pack_run)) or {}
    sessions = [s["session"] for s in run.get("sessions") or []]
    if not sessions:
        return None
    usd, _ = price_sessions([{"session": s} for s in sessions])
    with update(data_dir, run_id) as box:
        state = box["data"]
        node = find(state["tree"], path)
        node["sessions"] += sessions
        node["cost_usd"] = str(own_cost(node) + usd)
    write_report(data_dir, state)
    return state


# ------------------------------------------------------------------ the report


def _names(files: list[str]) -> str:
    return ", ".join(files[:MAX_NAMES]) + (f", +{len(files) - MAX_NAMES} more" if len(files) > MAX_NAMES else "")


def report_text(state: dict, data_dir: Path | None = None) -> str:
    """The report: the result, the budget and steps used, and the tree with what each node cost."""
    spent = tree_cost(state["tree"])
    lines = [f"Orchestra flow report: {state['routine']}", f"RESULT: {state['status']}",
             f"Repository: {state['project']}",
             f"Budget: {ledger.usd(spent)} of {ledger.usd(Decimal(state['budget_usd']))} spent",
             f"Steps run: {state['steps_run']} of at most {state['max_steps']}", ""]

    def show(node: dict, depth: int) -> None:
        pad = "  " * depth
        what = " ".join(x for x in (node["kind"], node["routine"]) if x)
        label = node["path"].rsplit("/", 1)[-1] or node["id"]
        lines.append(f"{pad}{node['status']} {label} ({what})  own {ledger.usd(own_cost(node))}, "
                     f"with its steps {ledger.usd(tree_cost(node))}")
        for i, ln in enumerate(node["note"].splitlines()):
            lines.append(f"{pad}  {'note: ' if i == 0 else '      '}{ln}")
        if node.get("answer"):
            lines.append(f"{pad}  answer: {node['answer']}")
        if node["outputs"]:
            lines.append(f"{pad}  outputs: {_names(node['outputs'])}")
        child = node.get("child")
        if child and data_dir is not None:
            safe = re.sub(r"[^A-Za-z0-9_-]", "-", child["session"])
            lines.append(f"{pad}  report: {data_dir / 'playbook' / safe / child['run'] / 'report.md'}")
        for c in node["children"]:
            show(c, depth + 1)

    show(state["tree"], 0)
    return "\n".join(lines) + "\n"


def write_report(data_dir: Path, state: dict) -> str:
    """Save report.md in the run's folder and keep the project's registry current; returns the text."""
    text = report_text(state, data_dir)
    try:
        (flow_dir(data_dir, state["run_id"]) / "report.md").write_text(text)
    except OSError:
        pass
    if state["status"] != "running":
        touch_registry(data_dir, state.get("project"), counts=True)
    return text
