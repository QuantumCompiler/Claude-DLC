#!/usr/bin/env python3
"""Orchestra's hook entry point: `hook.py <kind>`, with Claude Code's hook JSON on stdin.

Every decision here is a local comparison of numbers and file fingerprints: no model call,
so a hook that declines costs nothing but a few milliseconds. Any internal error is logged
to <data>/hook-errors.log and the tool call goes ahead untouched.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra_core import digest as dg  # noqa: E402
from orchestra_core import gate  # noqa: E402
from orchestra_core import gates  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402
from orchestra_core import stages  # noqa: E402


def emit(event: str, **fields) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}}))


def deny(reason: str) -> None:
    emit("PreToolUse", permissionDecision="deny", permissionDecisionReason=reason)


class Ctx:
    def __init__(self, payload: dict):
        self.payload = payload
        self.data_dir = cfg.resolve_data_dir()
        self.project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
        self.settings = cfg.load(self.data_dir, self.project)["values"]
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
        ti_out = {k: v for k, v in ti.items() if k != "model"}  # let the agent file's pinned model run
    else:
        ti_out = {**ti, "model": override}
    emit("PreToolUse", permissionDecision="allow",
         permissionDecisionReason=f"Orchestra Digest on {model}", updatedInput=ti_out)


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


def mark_check(ctx: Ctx) -> None:
    if "playbook_check.py" in (ctx.payload.get("tool_input") or {}).get("command", ""):
        ctx.log(part="playbook", action="stage", stage="check", tool_use_id=ctx.payload.get("tool_use_id"))


def post_bash(ctx: Ctx) -> None:
    s = ctx.settings
    mark_check(ctx)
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
    out = pb.complete_agent(st, text, ctx.data_dir, ctx.settings["playbook.test_break_draft"])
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
    ctx.nested = gates.is_nested()
    decision = gates.check(gates.event_of(ctx.payload), ctx)
    if decision.action in ("ask", "deny"):
        return deny(gates.deny_reason(decision, ctx))


def user_prompt(ctx: Ctx) -> None:
    """The user's own message `approve <id>` records a yes to a call a gate stopped."""
    if gates.switched_off(ctx.settings):
        return
    ident = gates.approval_from_prompt(str(ctx.payload.get("prompt") or ""), ctx)
    if ident:
        emit("UserPromptSubmit", additionalContext=f"Orchestra recorded your yes to gate call {ident}.")


def session_start(ctx: Ctx) -> None:
    """Tell other plugins where the job pack engine is: <hub>/engine.json. Never fails the session."""
    from orchestra_core import packs  # only a session start needs it

    packs.write_engine_json(ctx.data_dir)
    try:
        if ctx.settings.get("flavor.enabled"):
            from orchestra_core import flavor, project_key  # only a session start needs them

            key = project_key.identify(ctx.project.resolve())["key"]
            text = flavor.digest(ctx.data_dir, key, ctx.settings["flavor.max_chars"],
                                 ctx.settings["flavor.suggest_from_session"])
            if text:
                emit("SessionStart", additionalContext=text)
    except Exception:  # flavor is a nicety: it never fails the session
        pass


HANDLERS = {"session-start": session_start, "pre-agent": pre_agent, "post-agent": post_agent, "post-read": post_read,
            "pre-read": pre_read, "post-edit": post_edit, "post-bash": post_bash,
            "post-bash-failure": post_bash_failure, "subagent-stop": subagent_stop, "pre-gate": pre_gate,
            "user-prompt": user_prompt}


def main() -> int:
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    started = time.perf_counter()
    try:
        payload = json.load(sys.stdin)
        HANDLERS[kind](Ctx(payload))
    except Exception:  # never break the user's session over Orchestra
        try:
            data_dir = cfg.resolve_data_dir()
            with open(data_dir / "hook-errors.log", "a") as fh:
                fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {kind}\n{traceback.format_exc()}\n")
        except Exception:
            pass
    if os.environ.get("ORCHESTRA_HOOK_TIMING"):
        print(f"{kind} {1000 * (time.perf_counter() - started):.1f} ms", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
