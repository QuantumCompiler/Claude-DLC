"""Flow routines: ordered steps run one after another by a detached Orchestra process (docs/routines-design.md).

A flow routine (kind "flow") lists steps: an implementation or flow routine to run, an implementation skill for one headless agent, a
check command, or a question for the user. `graph` loads everything a flow reaches and checks it before anything runs.
A run keeps its folder, <data>/flows/<run_id>/: state.json (with the cost tree), runner.json, runner.err, report.md and
a job file for each implementation step that needs one. Every step's sessions are priced with the ledger as the step ends, so
the budget can be kept; a cost that cannot be priced ends the run rather than being guessed.

Standard library only. No model calls here: a step's agent runs through runner.run_agent.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

from . import ledger, routines, runner, stages
from . import playbook as pb
from . import settings as cfg
from .digest import key_of, locked_json, touch_registry

TAIL_LINES = 30          # lines of a check's output kept in its note
MAX_NAMES = 10           # file names the report lists for one step
KILL_WAIT_S = 10         # flow-stop waits this long after SIGTERM before it kills
RUN_ID = re.compile(r"^[A-Za-z0-9_-]+$")
# {name} (a flow input or {item}), {<step id>.outputs} and {<step id>.answer}; a brace after '$' is the shell's
PLACEHOLDER = re.compile(r"(?<!\$)\{(?:([A-Za-z0-9_-]+)\.(outputs|answer)|([A-Za-z_][A-Za-z0-9_]*))\}")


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
    project writes that one itself, so it is left out of the table."""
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
                except routines.RoutineError:
                    s["run"] = s["else_run"]
            if "run" in s:
                if (checking and routines.persona_of(n) and ":" not in s["run"]
                        and s["run"] not in routines._files("routines", ".toml", project, data_dir)):
                    continue  # the project's own routine, not written yet
                visit(s["run"], stack, where)
            elif "agent" in s and s["agent"] not in skills_for(n):
                raise FlowError(f"{where}there is no implementation skill {s['agent']!r}.")

    root = get(name, "")
    if root["kind"] != "flow":
        raise FlowError(f"Routine {name!r} is a {root['kind']} routine, not a flow routine.")
    visit(name, [], "")
    return table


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
    return "agent" if "agent" in step else "check" if "check" in step else "ask"


def _label(step: dict) -> str:
    return step.get("run") or step.get("agent") or ""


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
    return r.returncode, r.stdout + r.stderr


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
    check_fn(command, cwd, timeout, env), drive_fn(data_dir, session, run_id, review_model), price_fn(headless)."""

    def __init__(self, data_dir: Path, state: dict, settings: dict, agent_fn=None, check_fn=None, drive_fn=None,
                 price_fn=None):
        self.data_dir, self.state, self.settings = data_dir, state, settings
        os.environ.setdefault("CLAUDE_PLUGIN_DATA", str(data_dir))  # run_agent reads the data folder, as in drive()
        self.agent_fn = agent_fn or runner.run_agent
        self.check_fn = check_fn or run_shell
        self.drive_fn = drive_fn or runner.drive
        self.price_fn = price_fn or price_sessions
        self.project = Path(state["project"])
        self.folder = flow_dir(data_dir, state["run_id"])
        self.table: dict[str, dict] = {}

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

    def each(self, step: dict, node: dict, ctx: _Ctx) -> None:
        """A step over each file another step made: one child per item."""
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
        node["outputs"] = _union(node["children"])
        node["status"] = "fail" if failed else "pass"

    def one(self, step: dict, node: dict, ctx: _Ctx) -> None:
        node.update(status="running", note="", outputs=[], answer=None)
        node.pop("child", None)
        self.save()
        try:
            if "ask" in step:
                self.do_ask(step, node, ctx)
            elif "check" in step:
                self.do_check(step, node, ctx)
            elif "agent" in step:
                self.do_agent(step, node, ctx)
            else:
                target = self.table[step["run"]]
                (self.do_flow if target["kind"] == "flow" else self.do_build)(step, node, ctx, target)
        except _Fail as exc:
            node["status"], node["note"] = "fail", str(exc)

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
                if src is None or src["status"] != "pass" or (what == "answer" and src["kind"] != "ask"):
                    raise _Fail(f"unknown placeholder {{{ref}.{what}}}: there is no finished "
                                f"{'ask ' if what == 'answer' else ''}step {ref!r} before this one")
                if what == "answer" and src.get("options") and (src["answer"] or "") not in src["options"]:
                    # never a choice: a missing or unreadable answer is not one of the options
                    raise _Fail(f"the answer of ask step {ref!r} is missing or not one of its options "
                                f"({', '.join(src['options'])})")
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
        """Before a run, agent or check step: its flows' budgets and the step limit."""
        self.check_budgets(ctx)
        if self.state["steps_run"] >= self.state["max_steps"]:
            raise _Stop(f"the step limit of {self.state['max_steps']} was reached (setting flows.max_steps)")
        self.state["steps_run"] += 1

    def charge(self, node: dict, headless: list[dict]) -> None:
        """Price a step's sessions into its own cost. A session that cannot be priced ends the run."""
        if not headless:
            return
        node["sessions"] += [h["session"] for h in headless]
        total, missing = self.price_fn(headless)
        node["cost_usd"] = str(own_cost(node) + total)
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
        options = list(step.get("options") or [])
        node.update(status="paused", note=text)
        if options:
            node["options"] = options
        self.state["question"] = {"path": node["path"], "text": text, **({"options": options} if options else {})}
        raise _Pause()

    def do_check(self, step: dict, node: dict, ctx: _Ctx) -> None:
        env: dict[str, str] = {}
        cmds = [self.sub(c, ctx, env=env) for c in step["check"]]
        self.begin(ctx)
        lines: list[str] = []
        code: int | None = 0
        for cmd in cmds:
            code, out = self.check_fn(cmd, self.project, step["check_timeout"], env)
            lines += out.strip().splitlines()
            if code != 0:
                lines.append(f"failed ({'exit ' + str(code) if code is not None else 'not finished'}): {cmd}")
                break
        node["status"] = "pass" if code == 0 else "fail"
        node["note"] = "\n".join(lines[-TAIL_LINES:])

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
        self.begin(ctx)
        log = self.folder / f"agent-{self.next_n()}.err"
        headless, failure = [], None
        try:
            for _ in range(runner.AGENT_ATTEMPTS):  # one failed attempt is tried once more
                if failure:
                    self.check_budgets(ctx)
                # passed only to run_agent, so that a stand-in takes the five arguments alone
                budget = ({"max_budget_usd": runner.budget_arg(self.left(ctx))}
                          if self.agent_fn is runner.run_agent else {})
                try:
                    _, sid = self.agent_fn(agent, "\n\n".join(parts), str(self.project), self.state.get("model"), log,
                                           **budget)
                except runner.RunnerError as exc:
                    failure = exc
                    self.charge(node, [{"session": s, "stage": "draft", "mode": "draft"} for s in exc.sessions])
                    if exc.budget_stopped:
                        break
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
        parent = ctx.chain[-1]
        # a child's budget is what its parent has left, or less when it names its own
        left = Decimal(parent["budget_usd"]) - (tree_cost(parent) - tree_cost(node))
        node["budget_usd"] = str(min(left, Decimal(str(target["budget_usd"]))) if "budget_usd" in target else left)
        result = self.level(node, target, values, [*ctx.chain, node])
        node["outputs"] = _union(node["children"])
        node["status"] = result

    def do_build(self, step: dict, node: dict, ctx: _Ctx, target: dict) -> None:
        values = self.values(step, ctx)
        job, files = values.pop("job", ""), values.pop("files", "")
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
            if box["data"].get("gate"):
                box["data"]["gate"]["model"] = (self.settings.get("playbook.counsel_model") or review_model
                                                or "sonnet")
        node["child"] = {"session": session, "run": st["run_id"]}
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
        self.charge(node, final.get("headless", []))
        if flow_capped and pb.budget_stopped(final):
            raise _Stop(f"budget: the implementation of step {node['path']} was stopped at what its flow had left "
                        f"({ledger.usd(left)})")

    def build_report(self, final: dict) -> None:
        """The implementation's own report.md, as `implement-wait` writes it; the calling session's cost belongs to no flow child."""
        costs, err = None, None
        try:
            stages_cost, missing = runner.headless_costs(final, ledger.load_rates(), estimate=True)
            costs = {s: str(stages_cost.get(s, Decimal(0))) for s in pb.STAGES}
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
            price_fn=None) -> dict:
    """Run a flow to its end or to its next question, in this process. Returns the final state."""
    state = load(data_dir, run_id)
    if state is None:
        raise FlowError(f"There is no flow run {run_id}.")
    run = _Run(data_dir, state, settings, agent_fn, check_fn, drive_fn, price_fn)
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
    return end(data_dir, run_id, "stopped", "stopped with flow-stop", "pending") or state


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
