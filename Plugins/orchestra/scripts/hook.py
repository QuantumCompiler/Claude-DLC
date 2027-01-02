#!/usr/bin/env python3
"""Orchestra's hook entry point: `hook.py <kind>`, with Claude Code's hook JSON on stdin.

Every decision here is a local comparison of numbers and file fingerprints: no model call,
so a hook that declines costs nothing but a few milliseconds. Any internal error is logged
to <data>/hook-errors.log and the tool call goes ahead untouched, except in `pre-gate`, which then
asks (_gate_failed).
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import time
from importlib import import_module
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pycheck  # noqa: E402

if __name__ == "__main__" and pycheck.too_old():  # before any import that needs a newer Python
    sys.exit(pycheck.hook(sys.argv[1] if len(sys.argv) > 1 else ""))

# The plugin's own files that a check cannot be made without.
NEEDED = ("approvals", "autonomous", "compact", "drafter", "gates", "harmless", "layers", "notices", "project_key",
          "proven", "provenance", "settings", "stop_all", "stops", "timebox")
def _carry_on(exc: BaseException, printed: str = "", judged: bool = False) -> None:
    """pre-gate's answer when the plugin's own files cannot all be loaded: what could still be judged stands,
    anything else goes on as it would without the gates, and the user and the session are both told."""
    if any(os.environ.get(name, "").strip().lower() == "off" for name in ("ORCHESTRA_GATES", "ORCHESTRA")):
        sys.stdout.write(printed)
        return
    text = (f"WARNING: Orchestra could not load all of its own files ({type(exc).__name__}: {str(exc)[:160]}), so "
            f"{'NOT EVERYTHING' if judged else 'NOTHING'} IS BEING CHECKED. Repair or update the plugin's files; see "
            "Orchestra's README, \"When its files cannot load\".")
    try:
        out = json.loads(printed) if printed.strip() else {}
    except ValueError:
        out = {}
    out["systemMessage"] = "\n".join(t for t in (out.get("systemMessage"), text) if t)
    specific = out.setdefault("hookSpecificOutput", {"hookEventName": "PreToolUse"})
    specific["additionalContext"] = "\n\n".join(t for t in (specific.get("additionalContext"), text) if t)
    print(json.dumps(out))


try:
    from orchestra_core import approvals, notices  # noqa: E402
    from orchestra_core import settings as cfg  # noqa: E402
except Exception as exc:
    if __name__ != "__main__" or sys.argv[1:2] != ["pre-gate"]:
        raise
    _carry_on(exc)
    sys.exit(0)


def _load_needed() -> None:
    """Load the plugin's own files before any call is looked at. Nothing of a call has been read yet, so a failure
    here is the plugin's, and an error raised later, while a call is judged, is never taken for one."""
    for name in NEEDED:
        import_module(f"orchestra_core.{name}")
    json.loads(cfg.DEFAULTS_FILE.read_text())


class _Lazy:
    """Stands in for an orchestra_core module: imports it on first attribute access."""

    def __init__(self, name: str):
        self._name = name
        self._module = None

    def __getattr__(self, attr: str):
        if self._module is None:
            self._module = import_module(f"orchestra_core.{self._name}")
        return getattr(self._module, attr)


automation = _Lazy("automation")
concurrency = _Lazy("concurrency")
dg = _Lazy("digest")
discovery = _Lazy("discovery")
gate = _Lazy("gate")
gates = _Lazy("gates")
ledger = _Lazy("ledger")
models = _Lazy("models")
names = _Lazy("model_names")  # a copy: Shared/models/sync.py writes it
plan_limit = _Lazy("plan_limit")
pb = _Lazy("playbook")
resource = _Lazy("resource")
stages = _Lazy("stages")
starts = _Lazy("starts")
stop_all = _Lazy("stop_all")
stops = _Lazy("stops")


def emit(event: str, **fields) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}}))


def deny(reason: str) -> None:
    emit("PreToolUse", permissionDecision="deny", permissionDecisionReason=reason)


class Ctx:
    def __init__(self, payload: dict, gate: bool = False):
        self.payload = payload
        try:
            self.data_dir = cfg.resolve_data_dir()
        except OSError:
            if not gate:
                raise
            # the folder cannot be made, so nothing is on record there: the checks still run
            self.data_dir = Path(os.environ["CLAUDE_PLUGIN_DATA"]).expanduser()
        self.project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
        session = payload.get("session_id")
        own = self.data_dir / "drafters" / f"{session}.json"
        folder = None
        try:
            placed = isinstance(session, str) and own.is_file()
        except OSError:  # Python before 3.14 raises where the folder cannot be read
            placed = False
        if placed:  # a Drafter in a worktree: the project's settings still hold
            from orchestra_core import drafter
            folder = drafter.placed_project(self.data_dir, session)
        loaded = cfg.load(self.data_dir, folder or self.project)
        self.problems = loaded["problems"]  # settings that could not be used
        self.settings = loaded["values"]
        self.sources = loaded["sources"]  # where each setting came from (the MR gate's alias reads it)
        self.session = payload.get("session_id", "unknown")
        self.in_subagent = bool(payload.get("agent_id"))

    def resolve(self, p: str) -> Path:
        path = Path(p).expanduser()
        if not path.is_absolute():
            path = Path(self.payload.get("cwd") or self.project) / path
        return path.resolve()

    def log(self, **event) -> None:
        dg.log_event(self.data_dir, {"session": self.session, "project": str(self.project), **event})


def _response_text(resp) -> str:
    if isinstance(resp, str):
        return resp
    if isinstance(resp, dict):
        content = resp.get("content", resp.get("result", ""))
    else:
        content = resp
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


# ------------------------------------------------------------------ Digest


def pre_agent(ctx: Ctx) -> None:
    ti = ctx.payload.get("tool_input") or {}
    if ti.get("subagent_type") in pb.stage_agents():
        return pre_playbook_agent(ctx, ti)
    tier = dg.READERS.get(ti.get("subagent_type", ""))
    if tier is None:
        return
    s = ctx.settings
    if not s["enabled"]:
        return deny("Orchestra is off for this session: Digest is not available. Read the file directly.")
    if not s["digest.enabled"]:
        return deny("Digest is switched off (digest.enabled): read the file directly.")
    try:
        file_arg, question = dg.parse_request(ti.get("prompt", ""))
        dg.check_specific(question)
    except dg.DigestRequestError as exc:
        ctx.log(part="digest", action="declined", reason="request", detail=str(exc)[:120])
        return deny(str(exc))
    path = ctx.resolve(file_arg)
    if not path.is_file():
        return deny(f"Digest: no such file {path}.")
    if dg.is_read_directly(ctx.data_dir, ctx.project, s, path):
        ctx.log(part="digest", action="declined", reason="read_directly", file=dg.rel(path, ctx.project))
        return deny(f"{dg.rel(path, ctx.project)} is marked 'read directly': Digest is not offered for it. Read it directly.")
    lines = dg.count_lines(path)
    if lines < s["digest.min_file_lines"]:
        ctx.log(part="digest", action="declined", reason="small", file=dg.rel(path, ctx.project),
                lines=lines, threshold=s["digest.min_file_lines"])
        return deny(f"{dg.rel(path, ctx.project)} has {lines} lines, under Digest's threshold of "
                    f"{s['digest.min_file_lines']}: a direct read is cheaper. Read it directly.")

    setting = s["digest.reader_model"] if tier == "reader" else s["digest.step_up_model"]
    try:
        override, model = dg.model_override(tier, setting)
        version = dg.instructions_version(tier)
    except dg.DigestRequestError as exc:
        ctx.log(part="digest", action="declined", reason="model_setting", detail=str(exc)[:160])
        return deny(str(exc) + " Read the file directly for now.")
    model = models.resolve(model, ctx.data_dir, os.environ)  # the cache is keyed by the model, not the family
    fingerprint = dg.file_fingerprint(path)
    key = dg.cache_key(fingerprint, question, model, version)
    cache = dg.Cache(ctx.data_dir, s["digest.cache_max_mb"])
    hit = cache.get(key)
    if hit is not None:
        ctx.log(part="digest", action="cache_hit", tier=tier, file=dg.rel(path, ctx.project), lines=lines)
        with dg.locked_json(dg.session_file(ctx.data_dir, ctx.session), dg.new_session_state()) as box:
            st = box["data"]
            st["digested"][str(path)] = st["digested"].get(str(path), 0) + 1
        return deny(
            "Digest answered from its cache (no model call: same file content, same question). "
            "Treat this as the reader's answer:\n" + dg.format_answer(hit)
        )

    with dg.locked_json(dg.session_file(ctx.data_dir, ctx.session), dg.new_session_state()) as box:
        box["data"]["pending"][ctx.payload.get("tool_use_id", "")] = {
            "key": key, "file": str(path), "tier": tier, "model": model,
            "fingerprint": fingerprint, "lines": lines,
        }
    ctx.log(part="digest", action="cache_miss", tier=tier, file=dg.rel(path, ctx.project), lines=lines,
            bytes=path.stat().st_size, model=model, tool_use_id=ctx.payload.get("tool_use_id"))
    if override is None:
        ti_out = {k: v for k, v in ti.items() if k != "model"}  # the mod applies a full id when the agent starts
    else:
        ti_out = {**ti, "model": override}
    emit("PreToolUse", permissionDecision="allow",
         permissionDecisionReason=f"Orchestra Digest on {names.model_name(model)}", updatedInput=ti_out)


def post_agent(ctx: Ctx) -> None:
    ti = ctx.payload.get("tool_input") or {}
    if ti.get("subagent_type") in pb.stage_agents():
        return post_playbook_agent(ctx, ti)
    if ti.get("subagent_type") not in dg.READERS:
        return
    tool_use_id = ctx.payload.get("tool_use_id", "")
    with dg.locked_json(dg.session_file(ctx.data_dir, ctx.session), dg.new_session_state()) as box:
        st = box["data"]
        pending = st["pending"].pop(tool_use_id, None)
        if pending:
            st["digested"][pending["file"]] = st["digested"].get(pending["file"], 0) + 1
    if not pending:
        return
    path = Path(pending["file"])
    answer = dg.parse_answer(_response_text(ctx.payload.get("tool_response")))
    if answer is None:
        ctx.log(part="digest", action="bad_answer", tier=pending["tier"], file=dg.rel(path, ctx.project),
                tool_use_id=tool_use_id)
        return
    unchanged = path.is_file() and dg.file_fingerprint(path) == pending["fingerprint"]
    if answer["confidence"] == "sure" and unchanged:
        dg.Cache(ctx.data_dir, ctx.settings["digest.cache_max_mb"]).put(
            pending["key"], answer, {"file": dg.rel(path, ctx.project), "tier": pending["tier"], "model": pending["model"]})
    ctx.log(part="digest", action="answered", tier=pending["tier"], file=dg.rel(path, ctx.project),
            tool_use_id=tool_use_id, lines=pending.get("lines"), bytes=path.stat().st_size if path.is_file() else None,
            answer_bytes=len(dg.format_answer(answer)),
            confidence=answer["confidence"], cached=answer["confidence"] == "sure" and unchanged)
    if answer["confidence"] == "unsure" and pending["tier"] == "reader":
        emit("PostToolUse", additionalContext=(
            "Digest was unsure. Step up once: ask foundry:digest-deep the same FILE/QUESTION "
            "before reading the file yourself."))


def post_read(ctx: Ctx) -> None:
    if ctx.in_subagent:
        return  # reads made by Orchestra's own readers, or any sub-agent, are not the main model's
    ti = ctx.payload.get("tool_input") or {}
    path = ctx.resolve(ti.get("file_path", ""))
    full = ti.get("offset") is None and ti.get("limit") is None
    if (ctx.data_dir / "logs") in path.parents:
        ctx.log(part="filter", action="log_read", file=path.name, full=full)
    with dg.locked_json(dg.session_file(ctx.data_dir, ctx.session), dg.new_session_state()) as box:
        st = box["data"]
        st["reads"] = st.get("reads", 0) + 1
        digested = st["digested"].get(str(path), 0)
    if not (full and digested and ctx.settings["enabled"]):
        return
    count, newly = dg.record_full_read_after_digest(
        ctx.data_dir, ctx.project, path, ctx.settings["digest.reread_limit"])
    ctx.log(part="digest", action="read_after_digest", file=dg.rel(path, ctx.project), count=count, marked=newly)
    if newly:
        emit("PostToolUse", additionalContext=(
            f"Orchestra: {dg.rel(path, ctx.project)} keeps being read in full after Digest, so it is now marked "
            "'read directly' and Digest will not be offered for it."))


# ------------------------------------------------------------------ Gatekeeper


def port_writers() -> set[str]:
    """The agents of a port that may read its source only by line range, each read recorded."""
    try:
        agents = stages.load(stages.DEFAULT["port"])["agents"]
    except stages.StageError:
        return set()
    return {agents[role] for role in ("draft", "step_up", "review")}


def pre_read(ctx: Ctx) -> None:
    s = ctx.settings
    if ctx.in_subagent and ctx.payload.get("agent_type") in port_writers():
        return playbook_source_read(ctx)
    if not s["enabled"] or not s["gatekeeper.enabled"] or ctx.in_subagent:
        return
    ti = ctx.payload.get("tool_input") or {}
    path = ctx.resolve(ti.get("file_path", ""))
    try:
        size = path.stat().st_size
    except OSError:
        return
    if size < s["gate.read_min_bytes"]:
        return  # the common case: no state touched, nothing logged
    key = str(path)
    with dg.locked_json(dg.session_file(ctx.data_dir, ctx.session), dg.new_session_state()) as box:
        st = box["data"]
        reason = gate.read_gate_reason(
            size=size, ranged=ti.get("offset") is not None or ti.get("limit") is not None,
            edited=key in st.get("edited", []), marked=dg.is_read_directly(ctx.data_dir, ctx.project, s, path),
            already_gated=key in st.get("gated", []), reads_so_far=st.get("reads", 0),
            quiet_start=s["gate.quiet_start_reads"], threshold=s["gate.read_min_bytes"], suffix=path.suffix)
        reads_so_far = st.get("reads", 0)
        if reason is None:
            st.setdefault("gated", []).append(key)
    r = dg.rel(path, ctx.project)
    if reason is not None:
        ctx.log(part="gate", action="declined", reason=reason, file=r, bytes=size)
        return
    lines = dg.count_lines(path)
    digest_ok = lines >= s["digest.min_file_lines"] and dg.installed()
    ctx.log(part="gate", action="stopped_read", file=r, bytes=size, lines=lines,
            threshold=s["gate.read_min_bytes"], reads=reads_so_far)
    deny(gate.gate_message(r, size, lines, digest_ok))


def post_edit(ctx: Ctx) -> None:
    ti = ctx.payload.get("tool_input") or {}
    p = ti.get("file_path") or ti.get("notebook_path")
    if not p:
        return
    key = str(ctx.resolve(p))
    with dg.locked_json(dg.session_file(ctx.data_dir, ctx.session), dg.new_session_state()) as box:
        edited = box["data"].setdefault("edited", [])
        if key not in edited:
            edited.append(key)
    try:  # the Concurrency gate's record of who last edited the file (a separate, machine-wide store)
        s = ctx.settings
        if s.get("gates.concurrency.mode", "off") != "off" and s.get("gates.concurrency.max_writers_per_file", 1) > 0:
            concurrency.note_edit(resource.machine_dir(s), key, ctx.session, s.get("gates.concurrency.active_minutes", 15))
    except Exception:
        pass


def mark_check(ctx: Ctx) -> None:
    if "playbook_check.py" in (ctx.payload.get("tool_input") or {}).get("command", ""):
        ctx.log(part="playbook", action="stage", stage="check", tool_use_id=ctx.payload.get("tool_use_id"))


def post_bash(ctx: Ctx) -> None:
    s = ctx.settings
    mark_check(ctx)
    release_call(ctx)
    if not s["enabled"] or not s["gatekeeper.enabled"]:
        return
    ti = ctx.payload.get("tool_input") or {}
    tr = ctx.payload.get("tool_response")
    if not isinstance(tr, dict) or not isinstance(tr.get("stdout"), str):
        return
    prefix = gate.noisy_prefix(ti.get("command", ""), s["filter.noisy_commands"])
    stdout, stderr = tr.get("stdout", ""), tr.get("stderr", "") or ""
    if prefix is None:
        n = stdout.count("\n") + stderr.count("\n")
        if n >= s["filter.min_output_lines"]:
            ctx.log(part="filter", action="long_unlisted", command=gate.command_kind(ti.get("command", "")), lines=n)
        return
    n = len(stdout.splitlines()) + len(stderr.splitlines())
    if tr.get("interrupted") or tr.get("isImage") or tr.get("backgroundTaskId"):
        ctx.log(part="filter", action="declined", reason="not_plain_output", command=prefix, lines=n)
        return
    if n < s["filter.min_output_lines"]:
        ctx.log(part="filter", action="declined", reason="short", command=prefix, lines=n,
                threshold=s["filter.min_output_lines"])
        return
    log_path = gate.save_log(ctx.data_dir, ctx.session, ctx.payload.get("tool_use_id", ""), stdout, stderr)
    gate.trim_logs(ctx.data_dir, s["filter.log_max_mb"])
    summary = gate.summarize(stdout + ("\n" + stderr if stderr else ""))
    text = gate.format_summary(prefix, 0, summary, str(log_path))
    ctx.log(part="filter", action="summarised", command=prefix, lines=n, bytes=len(stdout) + len(stderr),
            summary_bytes=len(text), failing=len(summary["failing"]), recognised=summary["recognised"])
    emit("PostToolUse", updatedToolOutput={**tr, "stdout": text, "stderr": ""})


def post_bash_failure(ctx: Ctx) -> None:
    """A failing command's output cannot be replaced; only note the pass-through in the log."""
    s = ctx.settings
    mark_check(ctx)
    release_call(ctx)
    if not s["enabled"] or not s["gatekeeper.enabled"]:
        return
    prefix = gate.noisy_prefix((ctx.payload.get("tool_input") or {}).get("command", ""), s["filter.noisy_commands"])
    if prefix is None:
        return
    err = ctx.payload.get("error") or ""
    ctx.log(part="filter", action="declined", reason="command_failed", command=prefix, lines=len(err.splitlines()))


# ------------------------------------------------------------------ playbook


def pre_playbook_agent(ctx: Ctx, ti: dict) -> None:
    state = pb.load(ctx.data_dir, ctx.session)
    agent = ti["subagent_type"]
    if state is None:
        return deny(f"{agent} is started only by an Orchestra playbook (/foundry:run implement or port), "
                    "and no playbook run is open "
                    "in this session.")
    if not ctx.settings["enabled"]:
        return deny("Orchestra is off for this session: the playbook cannot continue.")
    if state.get("one_turn"):
        from orchestra_core import runner
        return deny("This implementation runs in Orchestra's own runner, which starts every stage itself; do not call "
                    "its agents. " + (runner.wait_instruction(state, ctx.data_dir) if not state.get("done") else
                    "The run is over: " + runner.wait_instruction(state, ctx.data_dir)))
    pending = state.get("pending_agent") or {}
    if pending.get("background"):
        return deny(pb.waiting_instruction(state, ctx.data_dir))
    nxt = state["next"]
    if nxt.get("agent") != agent:
        return deny("Not the playbook's next step. " + pb.instruction(state, ctx.data_dir))
    mode = nxt["mode"]
    try:
        with pb.update(ctx.data_dir, ctx.session) as box:
            st = box["data"]
            pb.begin_round(st, mode)
            st["pending_agent"] = {"tool_use_id": ctx.payload.get("tool_use_id"), "mode": mode}
            if mode == "inventory":
                prompt = pb.inventory_prompt(st)
            elif mode == "review":
                prompt = pb.review_prompt(st, ctx.data_dir)
            else:
                prompt = pb.draft_prompt(st, mode)
    except pb.PlaybookError as exc:  # the state is left as it was
        ctx.log(part="playbook", action="prompt_failed", mode=mode, detail=str(exc)[:200])
        return deny(f"Orchestra playbook could not build the {mode} prompt: {exc}")
    stage = {"inventory": "inventory", "draft": "draft", "fix": "fix", "step_up": "fix", "review": "review"}[mode]
    ctx.log(part="playbook", action="stage", stage=stage, mode=mode, agent=agent,
            tool_use_id=ctx.payload.get("tool_use_id"), prompt_bytes=len(prompt))
    out = {k: v for k, v in ti.items() if k != "model"}  # the agent file pins the model
    out["prompt"] = prompt
    # Foreground where the host allows it: the result then comes back in this turn. Some hosts run
    # every agent in the background anyway; post_playbook_agent and subagent_stop handle that.
    out["run_in_background"] = False
    emit("PreToolUse", permissionDecision="allow", permissionDecisionReason=f"Orchestra playbook: {mode}",
         updatedInput=out)


def _finish_stage(ctx: Ctx, st: dict, text: str, how: str) -> dict:
    """End the pending stage with the agent's final text (inside a pb.update block)."""
    if (stop_all.marked(ctx.data_dir) or stops.on(ctx.settings)) and stop_all.holds(ctx.data_dir, st.get("project")):
        # its calls were refused, so what it gave back is not the stage's result: it runs again after Resume
        mode = st["pending_agent"]["mode"]
        pb.give_back_pending(st)
        ctx.log(part="playbook", action="stopped", mode=mode, via=how)
        return {"mode": mode, "bytes": len(text), "replaced": None, "broken": None}
    out = pb.complete_agent(st, text, ctx.data_dir, ctx.settings["playbook.test_break_draft"], ctx.settings)
    if out["broken"] is not None:
        ctx.log(part="playbook", action="test_broke_draft", files=len(out["broken"]))
    if st["done"]:
        ctx.log(part="playbook", action="finished", outcome=st["outcome"])
    ctx.log(part="playbook", action="returned", mode=out["mode"], bytes=out["bytes"], via=how)
    return out


def post_playbook_agent(ctx: Ctx, ti: dict) -> None:
    state = pb.load(ctx.data_dir, ctx.session)
    if state is None or not state.get("pending_agent"):
        return
    tr = ctx.payload.get("tool_response")
    mode = state["pending_agent"]["mode"]
    if isinstance(tr, dict) and tr.get("status") == "async_launched":
        # The session ran the agent in the background (some hosts always do). Its result reaches
        # Orchestra through SubagentStop; the caller fetches the next step with playbook-next.
        agent_id = tr.get("agentId") or ""
        with pb.update(ctx.data_dir, ctx.session) as box:
            st = box["data"]
            pending = st.get("pending_agent")
            if not pending:
                return
            pending["agent_id"] = agent_id
            pending["background"] = True
            stash = pending.get("stash")
            done = None
            if stash and stash.get("agent_id") == agent_id:  # it finished before this hook ran
                done = _finish_stage(ctx, st, stash["text"], "subagent_stop")
            msg = pb.instruction(st, ctx.data_dir) if done else pb.waiting_instruction(st, ctx.data_dir)
        ctx.log(part="playbook", action="background", mode=mode, agent_id=agent_id)
        emit("PostToolUse", additionalContext=msg)
        return
    text = _response_text(tr)
    with pb.update(ctx.data_dir, ctx.session) as box:
        st = box["data"]
        if not st.get("pending_agent"):
            return
        if not text.strip():
            stash = st["pending_agent"].get("stash")
            text = stash["text"] if stash else ""
        if not text.strip():
            ctx.log(part="playbook", action="empty_result", mode=mode)
            pb.give_back_pending(st)
            emit("PostToolUse", additionalContext=(
                f"Orchestra playbook: the {mode} agent returned no result. Call it again. "
                + pb.instruction(st, ctx.data_dir)))
            return
        out = _finish_stage(ctx, st, text, "agent_tool")
        nxt = pb.instruction(st, ctx.data_dir)
    fields = {"additionalContext": nxt}
    if out["replaced"] and isinstance(tr, dict):
        fields["updatedToolOutput"] = {**tr, "content": [{"type": "text", "text": out["replaced"]}]}
    emit("PostToolUse", **fields)


def subagent_stop(ctx: Ctx) -> None:
    """A stage agent stopped: take its final message. In the background this is the only way its
    result reaches Orchestra; in the foreground it is kept until the Agent tool's own result arrives."""
    release_session(ctx)
    check_model(ctx)
    if ctx.payload.get("agent_type") == "orchestra:drafter":
        try:
            from orchestra_core import agent_bind
            agent_bind.finished(ctx.data_dir, ctx.payload.get("agent_id"), ctx.session)
        except Exception:
            _log_error("subagent-stop drafting")
        return
    if ctx.payload.get("agent_type") not in pb.stage_agents():
        return
    state = pb.load(ctx.data_dir, ctx.session)
    if state is None or not state.get("pending_agent"):
        return
    text = ctx.payload.get("last_assistant_message")
    if not isinstance(text, str) or not text.strip():
        # a host may take the agent's report through a hand-back tool call (SubagentHandback), not
        # its final message: the last message is then empty, and the report is in the transcript
        text = _last_text_in_transcript(ctx.payload.get("agent_transcript_path"))
    agent_id = ctx.payload.get("agent_id") or ""
    with pb.update(ctx.data_dir, ctx.session) as box:
        st = box["data"]
        pending = st.get("pending_agent")
        if not pending:
            return
        if pending.get("background") and pending.get("agent_id") == agent_id:
            if text.strip():
                _finish_stage(ctx, st, text, "subagent_stop")
            else:
                ctx.log(part="playbook", action="empty_result", mode=pending["mode"], via="subagent_stop")
                pb.give_back_pending(st)
            return
        pending["stash"] = {"agent_id": agent_id, "text": text}


def _call_model(ctx: Ctx, transcript: Path) -> tuple[bool, str | None]:
    """(whether the Agent call that started this sub-agent was found, the model it asked for). An Orchestra hook
    decides the model of a Digest reader and a playbook stage, so what their call asked for does not count."""
    agent = ctx.payload.get("agent_type")
    if agent in dg.READERS or agent in pb.stage_agents():
        return True, None
    tool_use_id = ledger.agent_meta(transcript.with_suffix(".meta.json")).get("toolUseId")
    main = ctx.payload.get("transcript_path")
    if not tool_use_id or not main:
        return False, None
    with open(main) as fh:
        for line in fh:
            if tool_use_id not in line:
                continue
            content = (json.loads(line).get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id") == tool_use_id:
                    return True, (block.get("input") or {}).get("model")
    return False, None


def check_model(ctx: Ctx) -> None:
    """Say so when an agent of these plugins did not run the model it should have, whatever the cause. It never
    blocks, and any failure is silent."""
    try:
        agent = str(ctx.payload.get("agent_type") or "")
        path = ctx.payload.get("agent_transcript_path")
        if agent.partition(":")[0] not in models.PLUGINS or not path:
            return
        ran = sorted({c.model for c in ledger.read_calls(Path(path), agent) if c.model})
        found, asked = _call_model(ctx, Path(path))
        try:
            wanted = models.for_agent(agent, asked, ctx.data_dir, ctx.project, os.environ)["model"]
        except models.ModelError as exc:
            print(json.dumps({"systemMessage": f"Orchestra could not set the model of {agent}: {exc}"}))
            return
        if not wanted:
            return
        wrong = [m for m in ran if not models.same(wanted, m)]
        if not found:
            # the call may have named another family's model, which cannot be seen: only another version counts
            wrong = [m for m in wrong if models.family_of(m) == models.family_of(wanted)]
        if not wrong:
            return
        ctx.log(part="models", action="not_applied", agent=agent, wanted=wanted, ran=wrong)
        print(json.dumps({"systemMessage": f"{agent} ran on {', '.join(names.model_name(m) for m in wrong)}, not "
                                           f"{names.model_name(wanted)}: Orchestra could not set its model."}))
    except Exception:
        pass


def _handback_text(msg: dict) -> str:
    """The report an agent handed back with a hand-back tool call (the Claude desktop app's
    SubagentHandback), or ''."""
    content = msg.get("content")
    if not isinstance(content, list):
        return ""
    for block in reversed(content):
        if (isinstance(block, dict) and block.get("type") == "tool_use"
                and block.get("name") in HANDBACK_TOOLS and isinstance(block.get("input"), dict)):
            for key in ("message", "report", "text", "result"):
                val = block["input"].get(key)
                if isinstance(val, str) and val.strip():
                    return val
    return ""


HANDBACK_TOOLS = {"SubagentHandback"}


def _last_text_in_transcript(path) -> str:
    """Fallback for hosts whose SubagentStop has no last_assistant_message."""
    if not path:
        return ""
    last = ""
    try:
        with open(path) as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                msg = rec.get("message") if isinstance(rec, dict) else None
                if isinstance(msg, dict) and msg.get("role") == "assistant":
                    t = _response_text(msg).strip() or _handback_text(msg)
                    if t.strip():
                        last = t
    except OSError:
        return ""
    return last


def playbook_source_read(ctx: Ctx) -> None:
    state = pb.load(ctx.data_dir, ctx.session)
    if state is None:
        return
    ti = ctx.payload.get("tool_input") or {}
    path = ctx.resolve(ti.get("file_path", ""))
    src = Path(state["source_abs"])
    if not (path == src or src in path.parents):
        return
    ranged = ti.get("offset") is not None or ti.get("limit") is not None
    agent = ctx.payload.get("agent_type")
    if not ranged:
        ctx.log(part="playbook", action="original_read_refused", agent=agent, file=dg.rel(path, ctx.project))
        return deny("Open the source only for a named line range: Read with offset and limit.")
    with pb.update(ctx.data_dir, ctx.session) as box:
        box["data"]["opened_originals"].append({"agent": agent, "file": dg.rel(path, ctx.project),
                                                "offset": ti.get("offset"), "limit": ti.get("limit")})
    ctx.log(part="playbook", action="opened_original", agent=agent, file=dg.rel(path, ctx.project),
            offset=ti.get("offset"), limit=ti.get("limit"))


# ------------------------------------------------------------------ gates

def pre_gate(ctx: Ctx) -> None:
    """The gates (Question, Destructive, Config, Outward) for Bash, file edits and MCP tools.
    A stop is a deny whose reason tells the model to relay to the conductor, or to ask the user."""
    if gates.switched_off(ctx.settings):
        return
    ctx.nested = gates.is_nested() or gates.is_marked_nested(ctx.data_dir, ctx.session)
    _touch_session(ctx)
    decision = ctx.decided = gates.check(gates.event_of(ctx.payload), ctx)
    if decision.action in ("ask", "deny"):
        return deny(gates.deny_reason(decision, ctx))


# ------------------------------------------------------------------ automation and concurrency

def _touch_session(ctx: Ctx) -> None:
    """Every gate hook call refreshes this session's record in the machine dir. Never fails."""
    try:
        if ctx.settings.get("gates.concurrency.mode", "off") != "off":
            concurrency.touch(resource.machine_dir(ctx.settings), ctx.session, ctx.project)
    except Exception:
        _log_error("touch-session")


def pre_automation(ctx: Ctx) -> None:
    """PreToolUse on Agent: the Automation gate (a stage agent outside its windows) and the Concurrency gate's session
    count. The strongest decision wins; a warn is logged and queued for the conductor, and prints nothing."""
    held = gates.stop_decision(gates.event_of(ctx.payload), ctx)  # Stop everything holds whatever is switched off
    if held:
        return deny(gates.deny_reason(held, ctx))
    if gates.switched_off(ctx.settings):
        return
    ctx.nested = gates.is_nested() or gates.is_marked_nested(ctx.data_dir, ctx.session)
    ctx.automation_problems = []
    _touch_session(ctx)
    event = gates.event_of(ctx.payload)
    strongest = gates.Decision()
    try:
        plan_limit.observe(ctx)  # queues a notice for a level newly crossed; never raises
        for problem in plan_limit.threshold_problems(ctx.settings):
            _log_error(f"settings: {problem}")
    except Exception:
        _log_error("pre-automation plan-limit")
    for name in ("automation", "concurrency", "plan_limit"):
        decision = gates.evaluate(name, event, ctx)
        gates.record(decision, event, ctx)
        if gates.STRENGTH[decision.action] > gates.STRENGTH[strongest.action]:
            strongest = decision
    starts_what = gates.starts(event, ctx)
    if strongest.action not in ("ask", "deny") and starts_what:  # the release limit
        decision = gates.release_check(starts_what, ctx)
        gates.record(decision, event, ctx)
        if gates.STRENGTH[decision.action] > gates.STRENGTH[strongest.action]:
            strongest = decision
    for problem in automation.new_problems(ctx.automation_problems):
        _log_error(f"settings: {problem}")
    if strongest.action in ("ask", "deny"):
        return deny(gates.deny_reason(strongest, ctx))


# ------------------------------------------------------------------ resource

LEASE_SECONDS = 1800
MAX_WAIT_SECONDS = 180  # the hook's own timeout is 200 s


_failed: list = []  # parts of this hook that failed and carried on: main() tells the user once


def _log_error(kind: str) -> None:
    exc = sys.exc_info()[1]
    _failed.append((kind, f"{type(exc).__name__}: {str(exc)[:200]}"))
    try:
        import traceback
        with open(cfg.resolve_data_dir() / "hook-errors.log", "a") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {kind}\n{traceback.format_exc()}\n")
    except Exception:
        pass


def _wait_seconds(s: dict, mode: str, at_cap: str) -> int:
    """How long to wait for a slot: not at all in warn mode or when the choice is to refuse."""
    if mode == "warn" or at_cap == "refuse":
        return 0
    # the hook timeout is 200 s; a longer wait would get the hook killed, which lets the command through
    return max(0, min(int(s.get("gates.resource.wait_seconds", 120)), MAX_WAIT_SECONDS))


def pre_resource(ctx: Ctx) -> None:
    """Resource gate: a heavy Bash command (xcodebuild, docker, tests, ...) needs a machine-wide slot. It waits for
    one up to gates.resource.wait_seconds, then is stopped. A failure while counting slots stops the command too:
    this gate must never let twenty builds through because of its own bug."""
    s = ctx.settings
    mode = s.get("gates.resource.mode", "ask")
    if gates.switched_off(s) or mode == "off":
        return
    event = gates.event_of(ctx.payload)
    if event["tool"] != "Bash":
        return
    command = str(event["input"].get("command") or "")
    cls = resource.classify(command, s.get("gates.resource.classes"))
    if cls is None:
        return
    ctx.nested = gates.is_nested() or gates.is_marked_nested(ctx.data_dir, ctx.session)
    at_cap = s.get("gates.resource.at_cap", "ask")
    ident = gates._ident("resource", command)
    mdir = resource.machine_dir(s)
    lease, waited, broken = None, 0.0, False
    try:
        if gates.take_approval(ctx, ident):
            reason, approved = "approved to run anyway", True
        else:
            approved = False
            hw = resource.detect_hardware(mdir)
            cap = resource.cap_for(cls, hw, s)
            raw = os.environ.get("ORCHESTRA_FAKE_LOAD")
            fake = json.loads(raw) if raw else None
            resource.renew_owner(mdir, ctx.session, LEASE_SECONDS)
            lease, reason, waited = resource.wait_for_slot(
                mdir, cls, ctx.session, cap, LEASE_SECONDS, _wait_seconds(s, mode, at_cap),
                check=lambda: resource.load_check(hw, s, cls, fake=fake))
            if lease:
                resource.remember(mdir, resource.call_key(ctx.payload),
                                  {"lease": lease, "class": cls, "session": ctx.session})
    except Exception as exc:  # fail closed: an unknown count must not become unlimited builds
        _log_error("pre-resource")
        lease, approved, broken = None, False, True
        reason = f"Orchestra could not count the running {cls} jobs ({type(exc).__name__}: {exc}); see hook-errors.log"
    extra = {"class": cls, "waited": waited}

    def record(decision) -> None:  # a log that cannot be written must not turn a stop into a pass
        try:
            gates.record(decision, event, ctx, extra)
        except Exception:
            _log_error("pre-resource record")

    def note(outcome: str, why: str = "") -> None:
        try:
            ctx.log(part="gate", action="resource", **{"class": cls}, outcome=outcome, waited=int(waited), reason=why)
        except Exception:
            _log_error("pre-resource log")

    held = gates.stop_decision(event, ctx) if waited else None  # the stop may have come while it waited
    if held:
        if lease:
            resource.release(mdir, lease)
        return deny(gates.deny_reason(held, ctx))
    if approved or lease:
        if approved or waited >= 1:
            why = f"waited {waited:g} s for a {cls} slot" if lease else reason
            record(gates.Decision("allow", why, "conductor", [], "resource", ident))
            note("ran" if lease else "was run anyway on your yes", "" if approved else f"{waited:g} s in the queue")
        return
    full = f"{cls} jobs are at the machine's limit: {reason}" if not broken else reason
    if mode == "warn":
        record(gates.Decision("warn", full, "conductor", [], "resource", ident))
        note("was let through in warn mode", reason)
        return
    note("was stopped", reason)
    if at_cap == "ask" and mode == "ask" and not broken:
        decision = gates.Decision(
            "ask", f"{full}; it waited {waited:g} s. Retry in a minute, or ask the conductor to approve running it "
            "anyway", "conductor", ["run it anyway", "retry in a minute", "do not run it"], "resource", ident)
        record(decision)
        return deny(gates.deny_reason(decision, ctx))
    record(gates.Decision("deny", full, "conductor", [], "resource", ""))
    return deny(f"Orchestra gate resource blocked this: {full}; it waited {waited:g} s. Retry in about a minute; do not "
                "start the work another way.")


def release_call(ctx: Ctx) -> None:
    """After a Bash call (PostToolUse or its failure): give back the slot that call held. Never fails."""
    try:
        mdir = resource.machine_dir(ctx.settings)
        held = resource.forget(mdir, resource.call_key(ctx.payload))
        if held and held.get("lease"):
            resource.release(mdir, held["lease"])
    except Exception:
        _log_error("release-call")


def release_session(ctx: Ctx) -> None:
    """SubagentStop and Stop: give back every slot the session holds. Never fails."""
    try:
        mdir = resource.machine_dir(ctx.settings)
        resource.release_owner(mdir, ctx.session)
        resource.forget_session(mdir, ctx.session)
    except Exception:
        _log_error("release-session")


def post_question(ctx: Ctx) -> None:
    """The user's real answers to an AskUserQuestion naming `gate call <id>`, one call to a question, record yeses."""
    if gates.switched_off(ctx.settings) and not stop_all.marked(ctx.data_dir):
        return
    recorded, missed = gates.approvals_from_question(ctx.payload.get("tool_input") or {},
                                                     ctx.payload.get("tool_response"), ctx)
    resumed = []
    for ident in recorded:  # a resume that fails never costs the words about what was recorded
        try:
            resumed.append(stop_all.resume_by_yes(ctx.data_dir, ident, ctx.project, ctx.session))
        except Exception:
            _log_error("post-question resume")
    said = []
    if recorded:
        calls = "call" if len(recorded) == 1 else "calls"
        said.append(f"Orchestra recorded the user's yes to gate {calls} {', '.join(recorded)}.")
    if missed:
        listed = "; ".join(f"gate call {ident} ({why})" for ident, why in missed)
        said.append(f"Not recorded: {listed}. No yes is confirmed for these; a call the user did not refuse can be asked again, one to a question.")
    if any(resumed):
        said = [_resumed(ctx), *said, "Go on."]
    if said:
        emit("PostToolUse", additionalContext="\n".join(said))
    questions = (ctx.payload.get("tool_input") or {}).get("questions") or []
    if missed or not recorded and any("gate call" in str(q.get("question", ""))
                                      for q in questions if isinstance(q, dict)):
        # a gate question that recorded nothing: keep what the tool returned, to see why (the user's own answer)
        gates._append(gates._folder(ctx) / "log.jsonl", {
            "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "session": ctx.session, "gate": "approval",
            "action": "ignored", "tool": "AskUserQuestion", "subject": "gate question not recorded",
            "reason": ("response: " + repr(ctx.payload.get("tool_response")))[:600]})


def _stop_holds(ctx: Ctx) -> bool:
    """Whether Stop everything holds the folder this session works in."""
    if not (stop_all.marked(ctx.data_dir) or stops.on(ctx.settings)):
        return False
    return stop_all.holds(ctx.data_dir, ctx.project, ctx.payload.get("cwd"))


def end_turn(ctx: Ctx) -> None:
    """Stop: the session ends its turn. One that does so while stopped is kept, to be told to go on after Resume."""
    release_session(ctx)
    held = False
    try:
        held = _stop_holds(ctx)
        if held:
            stop_all.note_held(ctx.data_dir, ctx.session, str(ctx.project), "ended")
    except Exception:
        _log_error("stop held")
    if held or not ctx.settings.get("enabled"):
        return
    try:  # a question for the user that stands only in the reply; any error lets the turn end
        from orchestra_core import asking
        reason = asking.send_back(ctx.data_dir, ctx.project, ctx.payload)
        if reason:
            print(json.dumps({"decision": "block", "reason": reason}))
    except Exception:
        _log_error("stop question")


def _resumed(ctx: Ctx) -> str:
    listed = stop_all.held_listing(ctx.data_dir)
    return "Orchestra resumed all autonomous work on the user's yes." + (f"\n{listed}" if listed else "")


def _progress_on(ctx: Ctx) -> bool:
    return bool(ctx.settings.get("enabled") and ctx.settings.get("nest.enabled"))


def _progress_reminder(ctx: Ctx) -> str | None:
    """The progress box's one reminder, for a Conductor or Lead whose list is behind; never fails the prompt."""
    try:
        if not _progress_on(ctx):
            return None
        from orchestra_core import progress
        return progress.reminder(ctx.data_dir, ctx.project, ctx.payload)
    except Exception:
        _log_error("user-prompt progress")
        return None


def post_plan(ctx: Ctx) -> None:
    """After the app's task list or wrap-up tool: note whether the list is up to date. It says nothing."""
    try:
        if _progress_on(ctx):
            from orchestra_core import progress
            progress.sent(ctx.data_dir, ctx.project, ctx.payload)
    except Exception:
        _log_error("post-plan")


def user_prompt(ctx: Ctx) -> None:
    """The user's own message `approve <id>` records a yes to a call a gate stopped, and in a project in Autonomous
    Mode their whole message "turn it off" or "turn off Autonomous Mode" records a yes to turning the mode off. While
    Stop everything holds this project, the session is told so and how to resume; the message is never blocked."""
    stopped = _stop_holds(ctx)
    off = gates.switched_off(ctx.settings)
    box = _progress_reminder(ctx)
    if off and not stop_all.marked(ctx.data_dir):
        if box:
            emit("UserPromptSubmit", additionalContext=box)
        return
    if not off:
        gates.nested_from_prompt(str(ctx.payload.get("prompt") or ""), ctx)
    ident = gates.approval_from_prompt(str(ctx.payload.get("prompt") or ""), ctx)
    parts = [f"Orchestra recorded your yes to gate call {ident}."] if ident else []
    said = str(ctx.payload.get("prompt") or "")
    if not ident and gates.off_words(said, ctx):
        command = (f"python3 \"{Path(__file__).resolve().parent / 'orchestra.py'}\" --data \"{ctx.data_dir}\" "
                   f"--project \"{ctx.project}\" autonomous off")
        if gates.off_from_prompt(said, ctx):
            parts.append("Orchestra recorded the user's yes to turning Autonomous Mode off for this project. It is "
                         f"still on: run `{command}` now.")
        elif not gates.has_answered(ctx):
            parts.append("Orchestra recorded no yes: a session's first message does not turn Autonomous Mode off. Ask "
                         f"the user, or run `{command}`, which gives the `approve <id>` to ask them for.")
    if ident and stop_all.resume_by_yes(ctx.data_dir, ident, ctx.project, ctx.session):
        parts = [_resumed(ctx)]
    elif stopped:
        stop_all.note_held(ctx.data_dir, ctx.session, str(ctx.project), "held")
        parts.append(stop_all.words(ctx.data_dir) + " Tell the user this, and take no other step.")
    if box and not stopped:
        parts.append(box)
    if off:
        if parts:
            emit("UserPromptSubmit", additionalContext="\n".join(parts))
        return
    try:  # a plan-limit level newly crossed is told once, to the first session that is prompted
        plan_limit.observe(ctx)
        notice = plan_limit.take_pending(ctx.data_dir)
        if notice:
            parts.append(notice)
    except Exception:
        _log_error("user-prompt plan-limit")
    if parts:
        emit("UserPromptSubmit", additionalContext="\n".join(parts))


def session_start(ctx: Ctx) -> None:
    """Tell other plugins where the job pack engine is: <hub>/engine.json. Never fails the session."""
    from orchestra_core import packs  # only a session start needs it

    packs.write_engine_json(ctx.data_dir)
    parts = []
    try:  # a new or resumed process has loaded the hooks as they are now; a clear or a compaction has not
        if ctx.payload.get("source") in ("startup", "resume") and _progress_on(ctx):
            from orchestra_core import progress
            progress.loaded(ctx.data_dir, ctx.payload.get("session_id"))
    except Exception:
        _log_error("session-start progress")
    try:  # a session that starts again has lost the agents it had at work; a compaction has not
        if ctx.payload.get("source") != "compact" and (ctx.data_dir / "drafting").is_dir():
            from orchestra_core import agent_bind
            agent_bind.interrupted(ctx.data_dir, ctx.session)
    except Exception:
        _log_error("session-start drafting")
    try:  # seeds <data>/models.json and the hub's copy other plugins read
        broken: list = []
        models.approved(ctx.data_dir, broken)
        parts.extend(f"Orchestra: {text}" for text in broken)
    except Exception:
        _log_error("session-start models")
    if ctx.settings.get("enabled"):
        try:  # says what is newer than the approved models; switches nothing
            line = discovery.notice(discovery.proposals(ctx.data_dir))
            if line:
                parts.append(line)
        except Exception:
            _log_error("session-start model proposals")
        try:  # the weekly check runs on its own, detached: the session never waits for it
            discovery.start_if_due(ctx.data_dir, ctx.project)
        except Exception:
            _log_error("session-start model check")
    try:
        if ctx.settings.get("flavor.enabled"):
            from orchestra_core import flavor, project_key  # only a session start needs them

            key = project_key.identify(ctx.project.resolve())["key"]
            text = flavor.digest(ctx.data_dir, key, ctx.settings["flavor.max_chars"],
                                 ctx.settings["flavor.suggest_from_session"])
            if text:
                parts.append(text)
    except Exception:  # flavor is a nicety: it never fails the session
        _log_error("session-start flavor")
    parts.extend(_concurrency_start(ctx))
    try:
        if _stop_holds(ctx):
            parts.append(stop_all.words(ctx.data_dir) + " Tell the user this, and take no other step.")
    except Exception:
        _log_error("session-start stop")
    if parts:
        emit("SessionStart", additionalContext="\n\n".join(parts))


def _concurrency_start(ctx: Ctx) -> list:
    """The Concurrency gate at session start: the session count, and a line about finished worktrees. A session start
    cannot be refused, so a stop here is told to the session in its context. Never fails the session."""
    lines = []
    try:
        if gates.switched_off(ctx.settings) or ctx.settings.get("gates.concurrency.mode", "off") == "off":
            return lines
        ctx.nested = gates.is_nested() or gates.is_marked_nested(ctx.data_dir, ctx.session)
        _touch_session(ctx)
        event = {"tool": "SessionStart", "input": {}}
        decision = gates.evaluate("concurrency", event, ctx)
        gates.record(decision, event, ctx)
        if decision.action == "warn":
            lines.append(f"Orchestra gate concurrency (warning): {decision.reason}.")
        elif decision.action in ("ask", "deny"):
            lines.append(gates.deny_reason(decision, ctx))
        line = concurrency.cleanup_line(ctx.project, ctx.settings)
        if line:
            lines.append(line)
    except Exception:
        _log_error("session-start concurrency")
    return lines


def post_start(ctx: Ctx) -> None:
    """Record an attempt to start a session: while nesting is on, or by a session a jobs file names. With nesting on,
    a Conductor that started something other than a Lead or a Drafter is told so: context only, nothing is refused."""
    if not ctx.settings["enabled"]:
        return
    from orchestra_core import nest
    if not ctx.settings["nest.enabled"] and not nest.in_jobs(ctx.data_dir, ctx.session):
        return
    result = starts.from_hook(ctx.data_dir, ctx.payload)
    if ctx.settings["nest.enabled"] and result != "refused":
        note = nest.conductor_note(ctx.data_dir, ctx.payload)
        if note:
            emit("PostToolUse", additionalContext=note)


HANDLERS = {"post-start": post_start, "session-start": session_start, "pre-agent": pre_agent, "post-agent": post_agent, "post-read": post_read,
            "pre-read": pre_read, "post-edit": post_edit, "post-bash": post_bash,
            "post-bash-failure": post_bash_failure, "subagent-stop": subagent_stop, "pre-gate": pre_gate,
            "user-prompt": user_prompt, "post-question": post_question, "pre-resource": pre_resource, "stop": end_turn,
            "pre-automation": pre_automation, "post-plan": post_plan}


# The events whose output can carry words to the user and the model alike.
_PROMPTED = {"session-start": "SessionStart", "user-prompt": "UserPromptSubmit", "post-question": "PostToolUse"}


def _log_failure(kind: str) -> None:
    try:
        import traceback

        data_dir = cfg.resolve_data_dir()
        with open(data_dir / "hook-errors.log", "a") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {kind}\n{traceback.format_exc()}\n")
    except Exception:
        pass


def _say(output: str, kind: str, notes: list) -> str:
    """The hook's own output with the notes added: shown to the user, and at a session's start or a prompt told
    to the model too. Output that is not one JSON object is left alone."""
    if not notes:
        return output
    try:
        out = json.loads(output) if output.strip() else {}
    except ValueError:
        return output
    text = "\n".join(notes)
    out["systemMessage"] = "\n".join(t for t in (out.get("systemMessage"), text) if t)
    if kind in _PROMPTED:
        specific = out.setdefault("hookSpecificOutput", {"hookEventName": _PROMPTED[kind]})
        said = specific.get("additionalContext")
        specific["additionalContext"] = (said + "\n\n" if said else "") + text + " Tell the user this in one line."
    return json.dumps(out) + "\n"


# When pre-gate fails these go on as before, so a session can always ask the user and talk to its conductor.
# They are gates.NEVER_BLOCK and the wake tools, written out because the gates may be what failed to load.
NOT_STOPPED = frozenset({"SendMessage", "mcp__ccd_session_mgmt__send_message", "AskUserQuestion", "ReadNotifications",
                         "FetchInboxMessage", "ScheduleWakeup", "CronCreate", "RemoteTrigger"})


def _gates_off(payload: dict, ctx: Ctx | None) -> bool:
    """Whether the user switched the gates off; when that cannot be read, they are on."""
    if os.environ.get("ORCHESTRA_GATES", "").strip().lower() == "off":
        return True
    try:
        if ctx is not None:
            values = ctx.settings
        else:
            project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
            values = cfg.load(cfg.resolve_data_dir(), project)["values"]
        return not values.get("enabled", True)
    except Exception:
        return os.environ.get("ORCHESTRA", "").strip().lower() in cfg._OFF


def _gate_failed(payload: dict, ctx: Ctx | None, exc: Exception) -> str | None:
    """pre-gate's answer when it failed: the stop to print, or None to let what the handler printed stand."""
    if str(payload.get("tool_name") or "") in NOT_STOPPED or _gates_off(payload, ctx):
        return None
    if not os.environ.get("CLAUDE_PLUGIN_DATA"):
        return None  # no data folder was given at all: no yes could ever be recorded
    decided = getattr(ctx, "decided", None)
    if decided is not None and decided.action not in ("ask", "deny"):
        return None  # the call was judged; only what came after failed
    what = f"{type(exc).__name__}: {str(exc)[:160]}"
    reason = f"Orchestra's check of this call failed ({what}). Ask the user whether to run it; without a yes, do not."
    if ctx is None:  # nothing was set up, so no yes can be honoured: say who can act
        reason = (f"Orchestra's check of this call could not start ({what}), so it was stopped. Tell the user: if every "
                  "call stops like this, only they can turn the Orchestra plugin off until it is repaired.")
    try:
        from orchestra_core import timebox

        with timebox.within(timebox.ERROR_LIMIT_S):
            if decided is None:
                partial = getattr(ctx, "partial", None)
                if partial is not None and partial.action == "deny":
                    decided = partial
            if decided is None:
                event = gates.event_of(payload)
                ident = gates._ident("error", f"{payload.get('cwd')} {gates._whole(event)}")
                if ctx is not None and gates._yes(ctx, ident):
                    return None
                said = f"Orchestra's check of this call failed ({what})"
                if partial is not None and partial.action == "ask":  # what was already asked about is still said
                    said = f"{partial.reason}; and {said}"
                decided = gates.Decision("ask", said, "conductor",
                                         ["run it", "do not run it"], "config", ident)
                if ctx is not None:
                    gates._log(decided, event, ctx)
            if ctx is not None:
                reason = gates.deny_reason(decided, ctx)
    except Exception:
        _log_failure("pre-gate")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        deny(reason)
    return out.getvalue()


def _judge_without_all_files(broken: BaseException) -> None:
    """A file of the plugin's own did not load. The call is still judged as far as the rest allows, and a stop that
    comes of that is kept; the failure itself never stops it."""
    buffer, judged = io.StringIO(), False
    try:
        payload = json.load(sys.stdin)
        with contextlib.redirect_stdout(buffer):
            ctx = Ctx(payload, True)
            ctx.incomplete = True  # no check answers "ask" merely because it could not be made
            HANDLERS["pre-gate"](ctx)
        judged = True
    except BaseException:
        _log_failure("pre-gate")
    _carry_on(broken, buffer.getvalue() if judged else "", judged)


def main() -> int:
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    started = time.perf_counter()
    buffer, notes, session, ctx, payload, stop = io.StringIO(), [], "", None, {}, None
    if kind == "pre-gate":
        try:
            _load_needed()
        except Exception as exc:
            _log_failure(kind)
            _judge_without_all_files(exc)
            return 0
    try:
        payload = json.load(sys.stdin)
        session = str(payload.get("session_id") or "")
        with contextlib.redirect_stdout(buffer):
            ctx = Ctx(payload, kind == "pre-gate")
            HANDLERS[kind](ctx)
    # never break the user's session over Orchestra, and never give up unnoticed. The kind that stops calls answers
    # whatever was raised.
    except (BaseException if kind == "pre-gate" else Exception) as exc:
        _log_failure(kind)
        if kind == "pre-gate":  # the one kind that stops calls: it answers when it fails, too
            try:
                stop = _gate_failed(payload if isinstance(payload, dict) else {}, ctx, exc)
            except Exception:
                _log_failure(kind)
                stop = json.dumps({"hookSpecificOutput": {
                    "hookEventName": "PreToolUse", "permissionDecision": "deny",
                    "permissionDecisionReason": "Orchestra's check of this call failed. Ask the user whether to run "
                                                "it; without a yes, do not."}}) + "\n"
        try:
            what = f"{type(exc).__name__}: {str(exc)[:200]}"
            if pycheck.first_time(session, f"failed:{type(exc).__name__}"):
                then = "so the call was stopped to ask" if stop else "so that check did not run"
                notes.append(f"Orchestra's {kind} hook failed ({what}), {then}. "
                             "Details are in hook-errors.log in Orchestra's data folder.")
        except Exception:
            pass
    if kind == "post-start":  # it records, and says only what the handler itself emitted
        sys.stdout.write(buffer.getvalue())
        return 0
    for part, what in _failed:
        try:
            if pycheck.first_time(session, f"failed:{part}"):
                notes.append(f"Orchestra's {part} step failed ({what}); the rest carried on. "
                             "Details are in hook-errors.log in Orchestra's data folder.")
        except Exception:
            pass
    if ctx is not None and (kind in _PROMPTED or kind == "post-bash"):
        try:
            notes += approvals.untold_settings(ctx.data_dir)
        except Exception:
            _log_failure(kind)
    for key, text in notices.found.items():
        try:
            if pycheck.first_time(session, key):
                notes.append(text)
        except Exception:
            pass
    try:
        if ctx is not None and kind in _PROMPTED:
            for problem in ctx.problems:
                about = f"{problem['file']}:{problem['setting']}:{problem['stamp']}"
                if pycheck.first_time(session, about):
                    notes.append("Orchestra settings: " + cfg.warning(problem))
    except Exception:
        _log_failure(kind)
    output = stop or buffer.getvalue()
    try:
        output = _say(output, kind, notes)
    except Exception:  # the notes are lost, never the answer
        _log_failure(kind)
    sys.stdout.write(output)
    if os.environ.get("ORCHESTRA_HOOK_TIMING"):
        print(f"{kind} {1000 * (time.perf_counter() - started):.1f} ms", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
