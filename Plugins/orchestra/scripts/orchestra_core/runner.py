"""One-turn implementations: the whole playbook driven by one detached process, not by the calling session.

Without this, an implementation is a relay: for every stage the caller makes an Agent call, wakes on its completion
notice and runs `playbook-next`, each a model turn that re-reads the caller's whole context. Measured on a
long release session (about 250K tokens of context), that relay cost more than the inventory stage itself.

Here `implement-start` opens the run as before and then starts this runner, detached. The runner does every
stage itself: each agent stage is a headless `claude -p` session with the stage's agent defined inline
(prompt, tools and model read from the plugin's agents/*.md), so it starts from a context of a few thousand
tokens; the check runs the rules file's commands directly. The caller only runs `implement-wait`, which waits
up to `playbook.check_wait_s` per call and prints the final report once the run is over.

The order of stages, the prompts and the limits are the playbook's own (playbook.py): this module only
replaces who carries the steps out.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

from . import cost_gates, ledger, models, qagate, stop_all
from . import playbook as pb
from .digest import log_event

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = PLUGIN_ROOT / "scripts"
AGENT_TIMEOUT_S = 3600   # one headless stage, before it is stopped
AGENT_ATTEMPTS = 2       # a stage whose agent fails is tried once more, then the run ends
MAX_RELAUNCHES = 2       # implement-wait restarts a runner that died this many times at most
STAGE_OF = {"inventory": "inventory", "draft": "draft", "fix": "fix", "step_up": "fix", "review": "review"}


class RunnerError(Exception):
    sessions: tuple | list = ()   # headless sessions the failed attempt started: they cost money too
    budget_stopped = False        # claude ended the stage at its --max-budget-usd: it is not tried again


# What `playbook.cache_5m` adds to a headless stage's environment (the default on a subscription is a 1-hour cache).
CACHE_5M_ENV = {"CLAUDE_CODE_PROMPT_CACHE_TTL": "5m", "CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL": "5m"}


def cache_5m_enabled(data_dir: Path | str | None = None, project: Path | str | None = None) -> bool:
    """The `playbook.cache_5m` setting; False when the settings cannot be loaded."""
    try:
        from . import settings as cfg
        data = cfg.resolve_data_dir(str(data_dir) if data_dir else None)
        return cfg.load(data, Path(project) if project else None)["values"].get("playbook.cache_5m") is True
    except Exception:
        return False


# ------------------------------------------------------------------ agents


def agent_spec(agent: str) -> dict:
    """<plugin>/agents/<name>.md of 'plugin:name' -> {'name', 'prompt', 'tools', 'model'} ('model' None when the file
    says inherit)."""
    from . import packs  # packs imports this module

    plugin, _, name = agent.partition(":")
    try:
        path = packs.find_plugin(plugin)["root"] / "agents" / f"{name}.md"
    except packs.PackError as exc:
        raise RunnerError(str(exc)) from None
    try:
        text = path.read_text()
    except FileNotFoundError:
        raise RunnerError(f"no agent file {path}") from None
    m = re.match(r"^---\n(.*?)\n---\n(.*)\Z", text, re.DOTALL)
    if not m:
        raise RunnerError(f"{path.name} has no front matter")
    front = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            front[k.strip()] = v.strip()
    tools = [t.strip() for t in front.get("tools", "").split(",") if t.strip()]
    if not tools:
        raise RunnerError(f"{path.name} names no tools")
    model = front.get("model") or "inherit"
    return {"name": name, "prompt": m.group(2).strip(), "tools": tools,
            "model": None if model == "inherit" else model}


def claude_bin() -> str | None:
    return os.environ.get("ORCHESTRA_CLAUDE_BIN") or shutil.which("claude")


def caller_model(session: str) -> str | None:
    """The model the calling session last ran on: what an 'inherit' agent (the reviewer) would have used."""
    try:
        calls = ledger.read_calls(ledger.find_transcript(session), "main")
    except (ledger.LedgerError, OSError):
        return None
    for call in reversed(calls):
        if call.model:
            return call.model
    return None


def budget_arg(left: Decimal) -> str:
    """What is left of a cap, as `--max-budget-usd` takes it: rounded down to 4 places, at least 0.0001."""
    return str(max(left.quantize(Decimal("0.0001"), rounding=ROUND_DOWN), Decimal("0.0001")))


def agent_command(spec: dict, session_id: str, model: str | None, binary: str,
                  max_budget_usd: str | None = None) -> list[str]:
    defn = {"description": f"Orchestra playbook stage ({spec['name']})", "prompt": spec["prompt"],
            "tools": spec["tools"]}
    model = spec["model"] or model
    if model:
        defn["model"] = model
    cmd = [binary, "-p", "--agents", json.dumps({"orchestra-stage": defn}), "--agent", "orchestra-stage",
           "--session-id", session_id, "--permission-mode", "acceptEdits", "--tools", ",".join(spec["tools"]),
           "--strict-mcp-config", "--output-format", "json"]
    if model:
        cmd += ["--model", model]
    if max_budget_usd is not None:
        cmd += ["--max-budget-usd", max_budget_usd]
    return cmd


def parse_result(stdout: str) -> dict:
    """The JSON result object `claude -p --output-format json` prints last (warnings may come first)."""
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and ("result" in obj or obj.get("type") == "result"):
            return obj
    raise RunnerError("no result object in the agent's output: " + stdout.strip()[-400:])


def run_agent(agent: str, prompt: str, cwd: str, model: str | None, log_path: Path,
              timeout: int = AGENT_TIMEOUT_S, max_budget_usd: str | None = None) -> tuple[str, str]:
    """Run one stage headless. Returns (final text, headless session id). Raises RunnerError; one raised after the
    process ran names the session in `sessions`. `max_budget_usd` (dollar text) is passed as `--max-budget-usd`;
    claude ending at it raises with `budget_stopped` set."""
    binary = claude_bin()
    if not binary:
        raise RunnerError("the claude command is not on PATH")
    spec = agent_spec(agent)
    data = os.environ.get("CLAUDE_PLUGIN_DATA")  # drive() and a flow set it from their data folder
    spec = {**spec, "model": models.resolve(spec["model"], data, os.environ)}  # a family becomes its approved id
    sid = str(uuid.uuid4())
    cmd = agent_command(spec, sid, models.resolve(model, data, os.environ), binary, max_budget_usd)
    env = {**os.environ, "ORCHESTRA_PLAYBOOK": "1", "ORCHESTRA_HEADLESS_STAGE": "1"}
    if cache_5m_enabled(project=cwd):
        env.update(CACHE_5M_ENV)
    try:
        return _stage_result(cmd, prompt, cwd, env, log_path, timeout, sid)
    except RunnerError as exc:
        exc.sessions = [sid]
        raise


def _stage_result(cmd: list[str], prompt: str, cwd: str, env: dict, log_path: Path, timeout: int,
                  sid: str) -> tuple[str, str]:
    """The stage's process, run to its end."""
    with open(log_path, "w") as err_fh:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err_fh,
                                text=True, env=env, start_new_session=True)
        try:
            out, _ = proc.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(proc)
            raise RunnerError(f"the agent ran past {timeout} s and was stopped") from None
    try:
        res = parse_result(out)
    except RunnerError as exc:
        raise RunnerError(f"{exc} (exit code {proc.returncode}; stderr in {log_path})") from None
    text = res.get("result") if isinstance(res.get("result"), str) else ""
    if res.get("subtype") == "error_max_budget_usd":
        exc = RunnerError("the stage was stopped at the run's budget (error_max_budget_usd)")
        exc.budget_stopped = True
        raise exc
    if res.get("is_error") or proc.returncode != 0:
        raise RunnerError(f"the agent ended with an error ({res.get('subtype') or proc.returncode}): {text[:300]}")
    if not text.strip():
        raise RunnerError("the agent returned no text")
    return text, res.get("session_id") or sid


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
    except (ProcessLookupError, subprocess.TimeoutExpired, PermissionError):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        proc.wait()


# ------------------------------------------------------------------ the run


def _log(data_dir: Path, session: str, **event) -> None:
    log_event(data_dir, {"session": session, "part": "playbook", "via": "runner", **event})


def runner_file(state: dict, data_dir: Path) -> Path:
    return pb.state_run_dir(state, data_dir) / "runner.json"


def _settings(data_dir: Path, state: dict) -> dict | None:
    """The settings the Scope gate reads after a stage; None (no scope check) when they cannot be loaded."""
    try:
        from . import settings as cfg
        return cfg.load(data_dir, state.get("project"))["values"]
    except Exception:
        return None


def spent_usd(state: dict) -> Decimal | None:
    """What the run's headless stages have cost so far (a model with no price counts at the estimate); None when the
    cost is unknown: the prices cannot be read, or a stage session has no readable record (listed in the state as
    `unpriced`). An unknown cost is never counted as nothing."""
    try:
        priced = price_sessions([h["session"] for h in state.get("headless", [])])
    except Exception:
        return None
    state["unpriced"] = priced["unknown"]
    if priced["unknown"]:
        return None
    return priced["usd"] + Decimal(state.get("qa_usd") or "0")  # QA reports its own cost


def _remaining_usd(state: dict) -> str | None:
    """What is left of the run's budget (a positive amount as text), for a pack the run starts: None with no cap.
    At or over the cap, or with an unknown cost, the pack gets the smallest amount the engine accepts."""
    cap = pb._limit_usd(state.get("max_usd"))
    if cap is None:
        return None
    spent = spent_usd(copy.deepcopy(state))
    left = Decimal(cap) - spent if spent is not None else Decimal(0)
    return str(left) if left > 0 else "0.0001"


def drive(data_dir: Path, session: str, run_id: str, review_model: str | None = None,
          agent_fn=run_agent, check_fn=None, gate_fn=None, spent_fn=None,
          max_usd=None, max_fix_rounds: int | None = None, confirm_step_up: bool | None = None,
          pgate_fn=None, qa_fn=None) -> dict:
    """Carry the run to its end. `agent_fn`, `check_fn`, `gate_fn`, `spent_fn` and `qa_fn` (what starts `qa.py run`,
    as qagate.call) are seams for tests.

    The run's limits (read them with `playbook.limits(state)`):
    - `max_usd` (else the run's own, from `playbook.max_usd` or `--max-usd`; 0 or None is no limit): when a stage
      would start after the run has spent that much, the run ends with an outcome starting `budget:`. Each headless
      stage is started with at most what is left (`--max-budget-usd`), which Claude Code checks between turns
      against its own estimate, so the run can end slightly over; a stage stopped there ends the run the same way
      and is not tried again. A failed attempt's cost counts. With a limit, a cost that is unknown (a session with
      no readable record, or prices that cannot be read) ends the run the same way, naming the session: an unknown
      cost is never free.
    - `confirm_step_up`: the run pauses (returns with state["paused"] set) before the step-up to the session's
      model, until `playbook.answer_pause` is applied (`implement-confirm`) and the runner is started again.
    - `max_fix_rounds` replaces the run's fix-round limit."""
    os.environ.setdefault("CLAUDE_PLUGIN_DATA", str(data_dir))  # run_agent reads playbook.cache_5m from the data folder
    if check_fn is None:
        check_fn = run_check
    if gate_fn is None:
        gate_fn = run_gate
    if pgate_fn is None:
        pgate_fn = run_persona_gate
    if spent_fn is None:
        spent_fn = spent_usd
    if max_usd is not None or max_fix_rounds is not None or confirm_step_up is not None:
        with pb.update(data_dir, session) as box:
            st = box["data"]
            if isinstance(st, dict) and st.get("run_id") == run_id:
                if max_usd is not None:
                    st["max_usd"] = pb._limit_usd(max_usd)
                if max_fix_rounds is not None:
                    st["max_rounds"] = max_fix_rounds
                if confirm_step_up is not None:
                    st["confirm_step_up"] = bool(confirm_step_up)
    failures = 0
    while True:
        state = pb.load(data_dir, session)
        if state is None or state.get("run_id") != run_id:
            raise RunnerError("the run was replaced by another one in this session")
        if state["done"]:
            if "fix rounds" in (state.get("outcome") or ""):  # the Fix-round gate's notice, once per run
                with pb.update(data_dir, session) as box:
                    cost_gates.rounds_used_up(box["data"], _settings(data_dir, state), data_dir)
            return state
        if stop_all.wait(data_dir, state["project"]):  # Stop everything: nothing new starts until Resume
            continue
        stops_before = stop_all.count(data_dir)
        nxt = state["next"]
        gate = state.get("gate")
        cap_left = None  # with a cap, what the next headless stage may spend at most
        if nxt.get("agent"):  # the budget: no stage starts once it is spent
            settings = _settings(data_dir, state)  # for the cost gates' notices; None when it cannot be loaded
            with pb.update(data_dir, session) as box:
                st = box["data"]
                spent = spent_fn(st) if st.get("max_usd") else None
                stopped = spent is not None and pb.budget_stop(st, spent)
                if not stopped and st.get("max_usd") and spent is None:
                    # the cost is unknown (prices unreadable, or a session with no record): the cap cannot be
                    # checked, and an unknown cost is not free, so no stage starts
                    st["spent_usd"] = None
                    if st.get("pending_agent"):
                        pb.give_back_pending(st)
                    st["budget_stopped"] = True
                    names = ", ".join(st.get("unpriced") or [])
                    pb._finish(st, "budget: the cost of the run is unknown ("
                                   + (f"no readable record for session {names}" if names else "the prices cannot be read")
                                   + f"), so its {ledger.usd(Decimal(st['max_usd']))} budget cannot be kept; "
                                   "no stage was started after that")
                    stopped = True
                if not stopped and st.get("max_usd"):
                    cap_left = budget_arg(Decimal(st["max_usd"]) - spent)
                cap = cost_gates.warn_cap(st, settings)
                if cap:  # warn mode: a copy is priced, so the run's own state stays as it is today
                    try:
                        seen = spent_fn(copy.deepcopy(st))
                    except Exception:
                        seen = None
                    if seen is not None:
                        cost_gates.budget_after(st, settings, data_dir, False, budget=cap, spent=seen)
                else:
                    cost_gates.budget_after(st, settings, data_dir, stopped)
                outcome = st.get("outcome")
            if stopped:
                _log(data_dir, session, action="finished", outcome=outcome)
                continue
            if nxt.get("mode") == "step_up":  # the Escalation gate: before the step-up, the run may end or ask
                with pb.update(data_dir, session) as box:
                    ended = pb.escalation_stop(box["data"], settings, data_dir)
                    outcome = box["data"].get("outcome")
                if ended:
                    _log(data_dir, session, action="finished", outcome=outcome)
                    continue
            with pb.update(data_dir, session) as box:
                waiting = pb.step_up_pause(box["data"])
            if waiting:
                _log(data_dir, session, action="paused", why="step_up", rounds=state["rounds"])
                return pb.load(data_dir, session)
        if nxt.get("agent") or nxt.get("qa") or nxt.get("persona_gate") is not None:  # Autonomous Mode's limit
            with pb.update(data_dir, session) as box:
                stopped = pb.release_limit_stop(box["data"], _settings(data_dir, box["data"]), data_dir)
                outcome = box["data"].get("outcome")
            if stopped:
                _log(data_dir, session, action="finished", outcome=outcome)
                continue
        if nxt.get("agent"):  # the Plan-limit gate: the stage that ran has finished, the next one is not started
            with pb.update(data_dir, session) as box:
                stopped = pb.plan_limit_stop(box["data"], _settings(data_dir, box["data"]), data_dir)
                outcome = box["data"].get("outcome")
            if stopped:
                _log(data_dir, session, action="finished", outcome=outcome)
                continue
        if nxt.get("agent") and nxt["mode"] in ("fix", "step_up"):  # the Fix-round and Escalation notices
            with pb.update(data_dir, session) as box:
                cost_gates.before_stage(box["data"], _settings(data_dir, box["data"]), data_dir, nxt["mode"])
        if nxt.get("qa"):  # QA, after the review and the persona gates passed
            with pb.update(data_dir, session) as box:
                box["data"]["runner_stage"] = {"mode": "QA", "since": pb._now()}
            _log(data_dir, session, action="stage", stage="review", mode="qa", agent="foundry qa")
            left = None
            if state.get("max_usd"):  # an unknown cost leaves nothing: it is never free
                spent = spent_fn(copy.deepcopy(state))
                left = Decimal(state["max_usd"]) - spent if spent is not None else Decimal(0)
            try:
                result = qagate.check(state["project"], state["project"], state["qa"], left, qa_fn)
            except Exception as exc:  # whatever went wrong, it was not checked
                result = qagate._outcome("unchecked", f"QA could not be run: {type(exc).__name__}: {exc}",
                                         state["qa"]["ticket"])
            if stop_all.cut_short(data_dir, state["project"], stops_before):
                continue  # not a verdict: QA runs again after Resume
            with pb.update(data_dir, session) as box:
                st = box["data"]
                pb.after_qa(st, result)
                if st["done"]:
                    _log(data_dir, session, action="finished", outcome=st["outcome"])
            _log(data_dir, session, action="gate", verdict=result["verdict"], gate="foundry qa")
            continue
        if nxt.get("persona_gate") is not None:  # a persona's gate, after the review that passed
            i = nxt["persona_gate"]
            pg = state["pgates"][i]
            who = f"{pg['persona']} {pg['routine']}"
            with pb.update(data_dir, session) as box:
                box["data"]["runner_stage"] = {"mode": f"review gate ({who})", "since": pb._now()}
            _log(data_dir, session, action="stage", stage="review", mode="persona gate", agent=who)
            result, failed = None, None
            try:
                result = pgate_fn(state, i, data_dir, review_model)
                with pb.update(data_dir, session) as box:
                    verdict, issues = pb.persona_gate_verdict(box["data"]["pgates"][i], result)
            except (RunnerError, pb.PlaybookError) as exc:
                failed = exc
            if stop_all.cut_short(data_dir, state["project"], stops_before):  # neither a verdict nor a failure
                with pb.update(data_dir, session) as box:
                    _gate_sessions(box["data"], getattr(failed, "sessions", []) if failed else result.get("sessions"))
                continue
            if failed:
                exc = failed
                failures += 1
                with pb.update(data_dir, session) as box:
                    st = box["data"]
                    _gate_sessions(st, getattr(exc, "sessions", []))
                    if failures >= AGENT_ATTEMPTS:  # a gate that cannot run is never a pass
                        st["aborted"] = True
                        pb._finish(st, f"the {who} gate failed {failures} times: {exc}")
                _log(data_dir, session, action="gate_failed", detail=str(exc)[:300])
                continue
            failures = 0
            with pb.update(data_dir, session) as box:
                st = box["data"]
                g = st["pgates"][i]
                keep = ("level", "title", "file", "start_line", "end_line")
                found = [{k: f.get(k) for k in keep} for f in result["findings"]]
                g["runs"].append({"run_id": result["run_id"], "findings": found,
                                  "blocking": [f for f in found if f["level"] in g["blocks"]]})
                _gate_sessions(st, result.get("sessions"))
                pb.after_persona_gate(st, i, verdict, issues)
                if st["done"]:
                    _log(data_dir, session, action="finished", outcome=st["outcome"])
            _log(data_dir, session, action="gate", run=result["run_id"], verdict=verdict, gate=who)
            continue
        if nxt.get("agent") and nxt["mode"] == "review" and gate and not gate.get("fell_back"):
            if gate_fn is run_gate and not gate_available():
                with pb.update(data_dir, session) as box:
                    st = box["data"]
                    why = "Foundry, which holds Foundry, is not installed where Orchestra can find it"
                    st["gate"]["fell_back"] = why
                    if st["gate"].get("required"):  # Orchestra's own reviewer does not stand in for it
                        st["aborted"] = True
                        pb._finish(st, f"failed: {pb.REQUIRED_REVIEW} did not run ({why})")
                        _log(data_dir, session, action="finished", outcome=st["outcome"])
                _log(data_dir, session, action="gate_fell_back")
                continue
            with pb.update(data_dir, session) as box:
                st = box["data"]
                st["pending_agent"] = {"mode": "review", "headless": True, "gate": True}
                st["runner_stage"] = {"mode": "review gate", "since": pb._now()}
            _log(data_dir, session, action="stage", stage="review", mode="gate", agent="counsel-review")
            result, failed = None, None
            try:
                result = gate_fn(state, data_dir, gate.get("model") or review_model)
            except RunnerError as exc:
                failed = exc
            if stop_all.cut_short(data_dir, state["project"], stops_before):  # neither a verdict nor a failure
                with pb.update(data_dir, session) as box:
                    st = box["data"]
                    pb.give_back_pending(st)
                    _gate_sessions(st, getattr(failed, "sessions", []) if failed else result.get("sessions"))
                continue
            if failed:
                exc = failed
                failures += 1
                with pb.update(data_dir, session) as box:
                    st = box["data"]
                    pb.give_back_pending(st)
                    _gate_sessions(st, getattr(exc, "sessions", []))
                    if failures >= AGENT_ATTEMPTS:
                        st["aborted"] = True
                        pb._finish(st, f"the Foundry gate failed {failures} times: {exc}")
                _log(data_dir, session, action="gate_failed", detail=str(exc)[:300])
                continue
            failures = 0
            with pb.update(data_dir, session) as box:
                st = box["data"]
                st["pending_agent"] = None
                verdict, issues = pb.gate_verdict(st, result)
                keep = ("level", "title", "file", "start_line", "end_line", "skills")
                found = [{k: f.get(k) for k in keep} for f in result.get("findings", [])]
                st["gate"]["runs"].append({
                    "run_id": result["run_id"], "counts": result.get("counts"),
                    "findings": found, "blocking": [f for f in found if f["level"] in st["gate"]["fix_levels"]]})
                _gate_sessions(st, result.get("sessions"))
                pb.after_review(st, verdict, issues)
                if st["done"]:
                    _log(data_dir, session, action="finished", outcome=st["outcome"])
            _log(data_dir, session, action="gate", run=result["run_id"], verdict=verdict, counts=result.get("counts"))
            continue
        if nxt.get("agent"):
            mode = nxt["mode"]
            with pb.update(data_dir, session) as box:
                st = box["data"]
                if st.get("pending_agent"):  # left by a runner that died mid-stage
                    pb.give_back_pending(st)
                pb.begin_round(st, mode)
                st["pending_agent"] = {"mode": mode, "headless": True}
                if mode == "inventory":
                    prompt = pb.inventory_prompt(st)
                elif mode == "review":
                    prompt = pb.review_prompt(st, data_dir)
                else:
                    prompt = pb.draft_prompt(st, mode)
                st["runner_stage"] = {"mode": mode, "since": pb._now()}
            _log(data_dir, session, action="stage", stage=STAGE_OF[mode], mode=mode, agent=nxt["agent"],
                 prompt_bytes=len(prompt))
            n = len(state.get("headless", [])) + 1
            log_path = pb.state_run_dir(state, data_dir) / f"agent-{n}-{mode}.err"
            # passed only to run_agent, so that a stand-in takes the five arguments alone
            budget = {"max_budget_usd": cap_left} if cap_left is not None and agent_fn is run_agent else {}
            text, sid, failed = None, None, None
            try:
                text, sid = agent_fn(nxt["agent"], prompt, state["project"], review_model, log_path, **budget)
            except RunnerError as exc:
                failed = exc
            if stop_all.cut_short(data_dir, state["project"], stops_before):
                # its calls were refused while stopped: not a result and not a failure, so the stage runs again
                with pb.update(data_dir, session) as box:
                    st = box["data"]
                    pb.give_back_pending(st)
                    st.setdefault("headless", []).extend(
                        {"session": s, "stage": STAGE_OF[mode], "mode": mode}
                        for s in (failed.sessions if failed else [sid]))
                _log(data_dir, session, action="stopped", mode=mode)
                continue
            if failed:
                exc = failed
                failures += 1
                with pb.update(data_dir, session) as box:
                    st = box["data"]
                    pb.give_back_pending(st)
                    if st.get("max_usd"):  # a failed attempt costs money too: the next one gets what is really left
                        st.setdefault("headless", []).extend(
                            {"session": s, "stage": STAGE_OF[mode], "mode": mode} for s in exc.sessions)
                    if exc.budget_stopped:
                        st["budget_stopped"] = st["budget_cut"] = True
                        of = f" of {ledger.usd(Decimal(st['max_usd']))}" if st.get("max_usd") else ""
                        pb._finish(st, f"budget: the {mode} stage was stopped at the run's budget{of}; "
                                       "it was not tried again")
                    elif failures >= AGENT_ATTEMPTS:
                        st["aborted"] = True
                        pb._finish(st, f"the {mode} agent failed {failures} times: {exc}")
                _log(data_dir, session, action="agent_failed", mode=mode, detail=str(exc)[:300])
                continue
            failures = 0
            with pb.update(data_dir, session) as box:
                st = box["data"]
                st.setdefault("headless", []).append({"session": sid, "stage": STAGE_OF[mode], "mode": mode})
                out = pb.complete_agent(st, text, data_dir, settings=_settings(data_dir, st))
                if st["done"]:
                    _log(data_dir, session, action="finished", outcome=st["outcome"])
            _log(data_dir, session, action="returned", mode=out["mode"], bytes=out["bytes"], session_id=sid)
            continue
        if nxt.get("check"):
            n = len(state["checks"]) + 1
            with pb.update(data_dir, session) as box:
                box["data"]["runner_stage"] = {"mode": "check", "since": pb._now()}
            _log(data_dir, session, action="check_started", n=n)
            code, summary, failed_log = check_fn(data_dir, session, n)
            with pb.update(data_dir, session) as box:
                st = box["data"]
                if len(st["checks"]) + 1 == n and st["next"].get("check"):
                    pb.after_check(st, code == 0, code, summary, failed_log)
                    if st["done"]:
                        _log(data_dir, session, action="finished", outcome=st["outcome"])
            _log(data_dir, session, action="check", n=n, exit=code)
            continue
        raise RunnerError(f"the run has no next step it can take: {nxt}")


def run_check(data_dir: Path, session: str, n: int) -> tuple[int, str, str]:
    """The rules file's check, run here in the runner (no Bash time limit applies to it)."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import playbook_check  # noqa: E402  (a script module next to orchestra.py)

    playbook_check.run_commands(data_dir, session, n)
    state = pb.load(data_dir, session)
    res = json.loads((playbook_check.job_dir(state, data_dir, n) / "result.json").read_text())
    return res["code"], res["summary"], res["failed_log"]


# ------------------------------------------------------------------ Foundry gate


GATE_PLUGIN = "foundry"
GATE_PACK = f"{GATE_PLUGIN}:review"
GATE_POLL_S = 30


def gate_available() -> bool:
    """Whether Foundry (a version with the review job pack) is beside Orchestra or installed."""
    from . import packs  # packs imports this module

    try:
        packs.find_plugin(GATE_PLUGIN)
    except packs.PackError:
        return False
    return True


def gate_input(state: dict) -> dict:
    """What the review pack is started with: a self review of the run's change."""
    g = state["gate"]
    want = {"mode": "self", "repo": state["project"], "base": state["base_commit"], "routine": g["routine"],
            # what Orchestra already knows about the area: the reviewers read it as background
            "context": [p for p in (state.get("inventory_path"), state.get("brief_path")) if p]}
    if g["runs"]:  # a review after a fix: only the skills that blocked, told what they found
        skills = pb.gate_rerun_skills(state)
        if skills:
            want["skills"] = skills
        want |= {"previous": g["runs"][-1]["run_id"], "carry": True}
    return {k: v for k, v in want.items() if v not in (None, "", [])}


def _step_reason(folder: Path, error: str) -> str:
    """The engine only says which script step failed; the step's log ends with why."""
    m = re.match(r"Step (\S+) exited with code", error)
    if not m:
        return error
    try:
        lines = (folder / "logs" / f"{m.group(1)}.log").read_text().strip().splitlines()
    except OSError:
        return error
    return f"{lines[-1].removeprefix('error: ')} ({error})" if lines else error


def run_gate(state: dict, data_dir: Path, model: str | None) -> dict:
    """Run Foundry's review job pack on the engine and wait for it. Returns the review's run id, counts and
    findings, and the engine's agent sessions (for the cost)."""
    from . import packs

    run = state["gate"].get("pack_run")  # a runner that died left its review going: take it up again
    if not run or packs._load_state(packs.run_dir(data_dir, run)) is None:
        want = pb.state_run_dir(state, data_dir) / f"gate-{len(state['gate']['runs']) + 1}.json"
        want.write_text(json.dumps(gate_input(state), indent=2))
        try:
            # an implementation a flow runs has a made-up session; the review belongs to the session that called the flow
            run = packs.start(data_dir, GATE_PACK, want, state.get("caller_session") or state["session"], model,
                              max_usd=_remaining_usd(state))
        except packs.PackError as exc:
            raise RunnerError(str(exc)) from None
        with pb.update(data_dir, state["session"]) as box:
            box["data"]["gate"]["pack_run"] = run
    folder = packs.run_dir(data_dir, run)
    try:
        out = packs.wait(data_dir, run, GATE_POLL_S)
        while out["status"] == "running":  # the pack's own time limit ends it
            out = packs.wait(data_dir, run, GATE_POLL_S)
    except packs.PackError as exc:
        raise RunnerError(str(exc)) from None
    with pb.update(data_dir, state["session"]) as box:
        box["data"]["gate"]["pack_run"] = None
    sessions = [s["session"] for s in (packs._load_state(folder) or {}).get("sessions") or []]

    def failed(why: str) -> RunnerError:
        exc = RunnerError(why)
        exc.sessions = sessions  # what the failed review cost is still the run's cost
        return exc

    result = out.get("result") or {}
    if out["status"] == "empty":
        raise failed(f"Foundry: {out.get('error') or 'there was nothing to review'}")
    if out["status"] != "pass":
        raise failed("Foundry: " + _step_reason(folder, out.get("error") or f"the review ended {out['status']}"))
    try:
        # a finished review has moved from its work folder (result.run_dir) into Foundry's data folder
        record = packs.find_plugin(GATE_PLUGIN)["data"] / "runs" / Path(result["run_id"]).name
        found = json.loads((record / "findings.json").read_text())
    except (KeyError, OSError, json.JSONDecodeError, packs.PackError) as exc:
        raise failed(f"the review's findings could not be read ({exc}; see {folder})") from None
    return {"run_id": result["run_id"], "sessions": sessions, "counts": found.get("counts") or result.get("counts"),
            "findings": found.get("findings", [])}


def run_persona_gate(state: dict, i: int, data_dir: Path, model: str | None) -> dict:
    """Run persona gate `i`'s job pack (`<persona>:<routine>`) on the engine and wait for it. The pack's script steps
    print a `result` of {"findings": [...]}; with none, or a pack that does not pass, this raises RunnerError."""
    from . import packs

    g = state["pgates"][i]
    pack = f"{g['persona']}:{g['routine']}"
    want = pb.state_run_dir(state, data_dir) / f"pgate-{i + 1}-{len(g['runs']) + 1}.json"
    want.write_text(json.dumps({"repo": state["project"], "base": state["base_commit"], "routine": g["routine"],
                                "files": state["rules"].get("file_entries") or [],
                                "job": state["rules"].get("job") or "",
                                "context": [p for p in (state.get("inventory_path"), state.get("brief_path")) if p]}, indent=2))
    try:
        run = packs.start(data_dir, pack, want, state.get("caller_session") or state["session"], model, state["project"],
                          max_usd=_remaining_usd(state))
        out = packs.wait(data_dir, run, GATE_POLL_S)
        while out["status"] == "running":
            out = packs.wait(data_dir, run, GATE_POLL_S)
    except packs.PackError as exc:
        raise RunnerError(str(exc)) from None
    sessions = [s["session"] for s in (packs._load_state(packs.run_dir(data_dir, run)) or {}).get("sessions") or []]
    if out["status"] != "pass":
        exc = RunnerError(f"{pack} ended {out['status']}: {out.get('error') or 'no reason given'}")
        exc.sessions = sessions
        raise exc
    result = out.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("findings"), list):
        exc = RunnerError(f"{pack} returned no findings list")
        exc.sessions = sessions
        raise exc
    return {"run_id": run, "sessions": sessions, "findings": result["findings"]}


def _gate_sessions(state: dict, sessions) -> None:
    state.setdefault("headless", []).extend({"session": s, "stage": "review", "mode": "gate"} for s in sessions or [])


def main(data_dir: Path, session: str, run_id: str) -> int:
    """The detached process: `orchestra.py implement-runner`."""
    state = pb.load(data_dir, session)
    if state is None or state.get("run_id") != run_id:
        return 2
    try:
        drive(data_dir, session, run_id, state.get("review_model"))
    except Exception as exc:  # the run must end with a reason, never hang half-done
        with pb.update(data_dir, session) as box:
            st = box["data"]
            if isinstance(st, dict) and st.get("run_id") == run_id and not st.get("done"):
                if st.get("pending_agent"):
                    pb.give_back_pending(st)
                st["aborted"] = True
                pb._finish(st, f"the runner stopped: {type(exc).__name__}: {exc}")
        _log(data_dir, session, action="runner_error", detail=f"{type(exc).__name__}: {exc}"[:300])
        return 1
    return 0


def launch(data_dir: Path, session: str) -> dict:
    """Start the runner for this session's open run, detached, and note its pid."""
    state = pb.load(data_dir, session)
    rf = runner_file(state, data_dir)
    err = pb.state_run_dir(state, data_dir) / "runner.err"
    with open(err, "a") as err_fh:
        proc = subprocess.Popen([sys.executable, str(SCRIPTS_DIR / "orchestra.py"), "--data", str(data_dir),
                                 "implement-runner", "--session", session, "--run", state["run_id"]],
                                cwd=state["project"], start_new_session=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=err_fh)
    info = {"pid": proc.pid, "started": time.time(),
            "launches": (json.loads(rf.read_text()).get("launches", 0) if rf.exists() else 0) + 1}
    rf.write_text(json.dumps(info))
    _log(data_dir, session, action="runner_started", pid=proc.pid, launches=info["launches"])
    return info


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


# ------------------------------------------------------------------ waiting and cost


def wait_command(state: dict, data_dir: Path) -> str:
    return (f'python3 "{SCRIPTS_DIR / "orchestra.py"}" --data "{data_dir}" implement-wait '
            f'--session "{state["session"]}"')


def wait_instruction(state: dict, data_dir: Path) -> str:
    return ("Orchestra implementation, next step: run with Bash, with timeout 600000, exactly: "
            f"`{wait_command(state, data_dir)}`. It prints the final report when the run is over; if it says the "
            "run is still going, run the same command again. Do nothing else in between.")


def wait(data_dir: Path, session: str, wait_s: float) -> tuple[dict | None, str]:
    """Wait up to wait_s for the run to end. Returns (state, progress line); state is None if no run."""
    deadline = time.monotonic() + wait_s
    while True:
        state = pb.load(data_dir, session)
        if state is None:
            return None, "no playbook run in this session"
        if state["done"]:
            return state, ""
        if state.get("paused"):  # the runner ended on purpose and waits for an answer: do not start it again
            return state, "paused"
        rf = runner_file(state, data_dir)
        info = json.loads(rf.read_text()) if rf.exists() else {}
        if not info or not alive(info.get("pid", -1)):
            time.sleep(0.3)  # it may have finished just now
            state = pb.load(data_dir, session)
            if state["done"]:
                return state, ""
            if info.get("launches", 0) >= MAX_RELAUNCHES:
                with pb.update(data_dir, session) as box:
                    st = box["data"]
                    if not st["done"]:
                        if st.get("pending_agent"):
                            pb.give_back_pending(st)
                        st["aborted"] = True
                        pb._finish(st, f"the runner stopped {info.get('launches')} times without finishing "
                                       f"(see {pb.state_run_dir(st, data_dir) / 'runner.err'})")
                continue
            launch(data_dir, session)
            continue
        if time.monotonic() >= deadline:
            stage = state.get("runner_stage") or {}
            ran = int(time.time() - info.get("started", time.time()))
            return state, (f"Orchestra implementation: still running ({ran} s so far; now: {stage.get('mode', 'starting')}, "
                           f"fix rounds {state['rounds']} of {state['max_rounds']}).")
        time.sleep(min(1.0, max(0.05, deadline - time.monotonic())))


def paused_instruction(state: dict, data_dir: Path) -> str:
    q = state["paused"]
    cmd = (f'python3 "{SCRIPTS_DIR / "orchestra.py"}" --data "{data_dir}" implement-confirm --session "{state["session"]}"')
    return (f"Orchestra implementation: PAUSED. {q['question']}\n"
            "Ask the user (or, as a conductor, the person you work for) now; do not answer for them. Then run exactly one of:\n"
            f"  {cmd} --yes\n  {cmd} --no\n"
            "and afterwards run implement-wait again.")


def answer(data_dir: Path, session: str, yes: bool) -> str:
    """Apply the answer to a paused run; on yes the runner is started again. Returns what happened."""
    with pb.update(data_dir, session) as box:
        st = box["data"]
        if st is None or st.get("done"):
            raise RunnerError("this session has no unfinished run")
        try:
            what = pb.answer_pause(st, yes)
        except pb.PlaybookError as exc:
            raise RunnerError(str(exc)) from None
        if st["done"]:
            _log(data_dir, session, action="finished", outcome=st["outcome"])
        rf = runner_file(st, data_dir)
    _log(data_dir, session, action="answered", answer="yes" if yes else "no")
    if yes:
        rf.unlink(missing_ok=True)  # a fresh start, not a relaunch of a runner that died
        launch(data_dir, session)
    return what


def _session_calls(session: str, mode: str, projects: Path | None = None) -> list:
    transcript = ledger.find_transcript(session, projects)
    calls = ledger.read_calls(transcript, mode)
    for f in sorted((transcript.with_suffix("") / "subagents").glob("agent-*.jsonl")):
        calls += ledger.read_calls(f, f.stem)  # a gate's hunter and reviewers
    return calls


def headless_costs(state: dict, rates: dict, projects: Path | None = None,
                   estimate: bool = False) -> tuple[dict, list[str]]:
    """Cost of the run's headless stage sessions, by stage; and the sessions that could not be priced. A model with
    no price raises, unless `estimate` is set (then it is priced at the dearest model's entry)."""
    out: dict[str, Decimal] = {}
    missing = []
    for h in state.get("headless", []):
        try:
            calls = _session_calls(h["session"], h["mode"], projects)
        except (ledger.LedgerError, OSError):
            missing.append(h["session"])
            continue
        out[h["stage"]] = out.get(h["stage"], Decimal(0)) + sum(
            (sum(ledger.price_call(c, rates, estimate).values()) for c in calls), Decimal(0))
    return out, missing


def price_sessions(sessions, rates: dict | None = None, projects: Path | None = None) -> dict:
    """What agent sessions (ids, with their sub-agents) cost, never counting one as free.
    Returns {usd: Decimal (estimates included), estimated_usd: Decimal (the part that is an estimate),
    estimated: ids with a model that has no price (priced at the dearest model), unknown: ids with no readable
    transcript (every id when the rates cannot be read)}."""
    ids = list(dict.fromkeys(sessions or []))
    zero = Decimal(0)
    if rates is None:
        try:
            rates = ledger.load_rates()
        except (ledger.LedgerError, OSError):
            return {"usd": zero, "estimated_usd": zero, "estimated": [], "unknown": ids}
    total = estimated_usd = zero
    estimated: list[str] = []
    unknown: list[str] = []
    for sid in ids:
        try:
            calls = _session_calls(sid, "main", projects)
            cost = zero
            guessed = zero
            for c in calls:
                c_usd = sum(ledger.price_call(c, rates, True).values(), zero)
                cost += c_usd
                if ledger.is_estimate(c, rates):
                    guessed += c_usd
        except (ledger.LedgerError, OSError):
            unknown.append(sid)
            continue
        total += cost
        if guessed:
            estimated_usd += guessed
            estimated.append(sid)
        elif any(ledger.is_estimate(c, rates) for c in calls):
            estimated.append(sid)
    return {"usd": total, "estimated_usd": estimated_usd, "estimated": estimated, "unknown": unknown}


def unpriced_models(sessions, rates: dict | None = None, projects: Path | None = None) -> list[str]:
    """The ids of the models in these sessions that have no price (what `price_sessions` estimates)."""
    found: set[str] = set()
    try:
        rates = rates or ledger.load_rates()
    except (ledger.LedgerError, OSError):
        return []
    for sid in dict.fromkeys(sessions or []):
        try:
            calls = _session_calls(sid, "main", projects)
        except (ledger.LedgerError, OSError):
            continue
        found.update(c.model for c in calls if ledger.is_estimate(c, rates))
    return sorted(found)


def headless_prefix(state: dict, rates: dict, projects: Path | None = None) -> dict:
    """Per stage, summed over its headless sessions and, for a gate, its hunter and reviewer sub-agents: each
    one's first call's cache writes (5m and 1h apart), cache read and their cost (the harness overhead), next to the
    whole cost of those sessions. Sessions that cannot be read are skipped."""
    out: dict[str, dict] = {}
    for h in state.get("headless", []):
        try:
            transcript = ledger.find_transcript(h["session"], projects)
            files = [(transcript, h["mode"])] + [
                (f, f.stem) for f in sorted((transcript.with_suffix("") / "subagents").glob("agent-*.jsonl"))]
            per_file = [ledger.read_calls(f, label) for f, label in files]
        except (ledger.LedgerError, OSError):
            continue
        o = out.setdefault(h["stage"], {"cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0,
                                         "overhead_usd": Decimal(0), "usd": Decimal(0), "first_calls": 0})
        for calls in per_file:
            if not calls:
                continue
            rec = ledger.first_call_record(calls[0], ledger.price_call(calls[0], rates))
            for k in ("cache_write_5m", "cache_write_1h", "cache_read"):
                o[k] += rec[k]
            o["overhead_usd"] += Decimal(rec["overhead_usd"])
            o["first_calls"] += 1
            o["usd"] += sum((sum(ledger.price_call(c, rates).values()) for c in calls), Decimal(0))
    return {k: {**v, "overhead_usd": str(v["overhead_usd"]), "usd": str(v["usd"])} for k, v in out.items()}


def dispatch_cost(session: str, since: str, rates: dict, projects: Path | None = None) -> Decimal:
    """The calling session's own calls since the run started: what relaying the run cost it."""
    calls = ledger.read_calls(ledger.find_transcript(session, projects), "main")
    return sum((sum(ledger.price_call(c, rates).values()) for c in calls
                if c.timestamp and c.timestamp[:19] >= since[:19]), Decimal(0))


def run_costs(state: dict, rates: dict, projects: Path | None = None) -> tuple[dict | None, str | None]:
    costs = {s: Decimal(0) for s in pb.STAGES}
    stages, missing = headless_costs(state, rates, projects, estimate=True)
    for k, v in stages.items():
        costs[k] += v
    costs["review"] += Decimal(state.get("qa_usd") or "0")
    err = None
    try:
        costs["dispatch"] = dispatch_cost(state["session"], state["started"], rates, projects)
    except (ledger.LedgerError, OSError) as exc:
        err = f"the calling session's own cost is missing ({exc})"
    if missing:
        err = (err + "; " if err else "") + f"{len(missing)} stage session(s) not found"
    return {k: str(v) for k, v in costs.items()}, err
