#!/usr/bin/env python3
"""Orchestra command-line entry point. Every /orchestra:* command runs through here.

Local arithmetic over local files only: nothing here calls a model.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pycheck  # noqa: E402


def _old_python(argv: list) -> int:
    """The command line on an old Python: say why, in the form the caller reads, and do nothing else."""
    words = [a for i, a in enumerate(argv) if not a.startswith("-") and (i == 0 or argv[i - 1] not in ("--data", "--project"))]
    command = words[0] if words else ""
    if command == "statusbar":
        print(json.dumps({"disabled": False, "error": pycheck.message(), "roles": {}, "skipped_at": None}))
        return 0
    if command == "status":
        version = json.loads((Path(__file__).resolve().parents[1] / ".claude-plugin" / "plugin.json").read_text())
        print(f"Orchestra {version['version']}")
        print(f"Python:      {pycheck.found()} ({sys.executable})  TOO OLD")
    print(pycheck.message())
    return 0 if command in ("status", "info", "run-start") else 1


if __name__ == "__main__" and pycheck.too_old():  # before any import that needs a newer Python
    sys.exit(_old_python(sys.argv[1:]))

from orchestra_core import appdata, conduct, controller, events, flows, ledger, packs, playbook, routines, runner, runs, servers, statusbar  # noqa: E402
from orchestra_core import approve  # noqa: E402
from orchestra_core import autonomous  # noqa: E402
from orchestra_core import automation  # noqa: E402
from orchestra_core import claude_page  # noqa: E402
from orchestra_core import compact  # noqa: E402
from orchestra_core import digest as dg  # noqa: E402
from orchestra_core import discovery  # noqa: E402
from orchestra_core import drafter  # noqa: E402
from orchestra_core import flavor  # noqa: E402
from orchestra_core import gates  # noqa: E402
from orchestra_core import mobile  # noqa: E402
from orchestra_core import models  # noqa: E402
from orchestra_core import nest  # noqa: E402
from orchestra_core import phone  # noqa: E402
from orchestra_core import project_key  # noqa: E402
from orchestra_core import release_pr  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402
from orchestra_core.ledger import usd  # noqa: E402
from orchestra_core.model_names import model_name, model_with_id  # noqa: E402  (a copy: Shared/models/sync.py writes it)


def _project(args) -> Path:
    return Path(args.project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def _settings(args):
    data_dir = cfg.resolve_data_dir(args.data)
    return data_dir, cfg.load(data_dir, _project(args))


def cmd_claude_page(args) -> int:
    out = Path(args.out).expanduser()
    try:
        changed = claude_page.build(cfg.resolve_data_dir(args.data), out)
    except OSError as exc:
        print(f"orchestra: the page was not built: {exc}", file=sys.stderr)
        return 2
    print(f"{out}: " + ("changed, publish it" if changed else "nothing but the time changed, no need to publish"))
    return 0


def cmd_phone_addresses(args) -> int:
    print(json.dumps(phone.addresses(cfg.resolve_data_dir(args.data))))
    return 0


def cmd_status(args) -> int:
    data_dir, loaded = _settings(args)
    values, sources = loaded["values"], loaded["sources"]
    state = "on" if values["enabled"] else "off"
    print(f"Orchestra {cfg.plugin_version()}")
    print(f"State:       {state}  (from {sources['enabled']})")
    print(f"Data folder: {data_dir}")
    print(f"Python:      {pycheck.found()} ({sys.executable})")
    project = _project(args)
    by_hand = list(values["read_directly"])
    auto = [p for p in dg.auto_marked(data_dir, project) if p not in by_hand]
    if by_hand or auto:
        print(f"Marked 'read directly' in {project}:")
        for path in by_hand:
            print(f"  {path}  (set by hand)")
        for path in auto:
            print(f"  {path}  (marked automatically: read in full again after Digest)")
    else:
        print(f"Marked 'read directly' in {project}: none")
    if loaded["problems"]:
        print("Settings that could not be used:")
        for problem in loaded["problems"]:
            print(f"  {cfg.warning(problem)}")
    for line in cfg.waiting_lines(loaded["pending"], project):
        print(f"Waiting for your yes: {line}")
    print("Thresholds in force:")
    for key in ("gate.read_min_bytes", "gate.quiet_start_reads", "digest.min_file_lines",
                "filter.min_output_lines", "filter.noisy_commands"):
        print(f"  {key:<26} {values[key]!s:<28} (from {sources[key]})")
    return 0


def _print_breakdown(b: ledger.Breakdown) -> None:
    print(f"Total: {usd(b.total)}  ({b.calls} model calls)")
    print("By model:")
    by_name: dict = {}
    for model, cost in b.by_model.items():
        name = model_name(model)
        by_name[name] = by_name.get(name, Decimal(0)) + cost
    for name, cost in sorted(by_name.items(), key=lambda kv: -kv[1]):
        print(f"  {name:<24} {usd(cost):>10}")
    if len(b.by_agent) > 1:
        print("By agent:")
        for agent, v in sorted(b.by_agent.items(), key=lambda kv: -kv[1]["cost"]):
            print(f"  {agent:<40} {', '.join(sorted({model_name(m) for m in v['models']})):<20} {usd(v['cost']):>10}")
    print("By token kind:")
    for kind, cost in b.by_kind.items():
        count = b.tokens_by_kind.get(kind if kind != "web_search" else "web_searches", 0)
        unit = "searches" if kind == "web_search" else "tokens"
        print(f"  {kind:<16} {count:>12,} {unit:<8} {usd(cost):>10}")
    if b.estimated_calls:
        print(f"Includes an estimate: {b.estimated_calls} fast call(s) on a model with no fast price, priced at the "
              "dearest model's rates.")


def cmd_cost(args) -> int:
    rates = ledger.load_rates()
    b = ledger.session_cost(args.session, rates)
    print(f"Session {args.session} so far (prices read {rates['read_on']}):")
    _print_breakdown(b)
    return 0


def cmd_record(args) -> int:
    data_dir, loaded = _settings(args)
    rates = ledger.load_rates()
    runs.check_task(args.task)
    b = ledger.session_cost(args.session, rates)
    enabled = bool(loaded["values"]["enabled"])
    extra = {"orchestra_parts": events.digest_summary(data_dir, args.session, b)}
    pstate = playbook.load(data_dir, args.session)
    if pstate is not None:
        extra["playbook"] = {
            "stage_usd": playbook.stage_costs(data_dir, args.session, rates),
            "outcome": pstate.get("outcome"), "rounds": pstate["rounds"], "stepped_up": pstate["stepped_up"],
            "reviews": pstate["reviews"], "rounds_log": pstate["rounds_log"],
            "checks": [{"ok": c["ok"], "exit": c["exit"]} for c in pstate["checks"]],
            "opened_originals": pstate["opened_originals"],
            "review_verdicts": [r["verdict"] for r in pstate["review_history"]],
            "headless_first_calls": runner.headless_prefix(pstate, rates),
        }
    key = (pstate or {}).get("project_key") or dg.key_of(_project(args))
    if key:
        extra["project_key"] = key
    path = runs.save_run(data_dir, args.task, args.check, enabled, args.session, b, rates, extra=extra)
    dg.touch_registry(data_dir, (pstate or {}).get("project") or _project(args), counts=True)
    print(f"Recorded run of '{args.task}': Orchestra {'on' if enabled else 'off'}, check {args.check}, cost {usd(b.total)}")
    print(f"Record: {path}")
    return 0


def cmd_compare(args) -> int:
    data_dir = cfg.resolve_data_dir(args.data)
    all_runs = runs.load_runs(data_dir, args.task)
    if not all_runs:
        print(f"No recorded runs of '{args.task}'.")
        return 0
    result = runs.compare(all_runs)
    print(f"Task '{args.task}'")
    print(f"{'':10}{'runs':>6}{'mean':>12}{'min':>12}{'max':>12}{'passed':>8}")
    for label in ("off", "on"):
        s = result[label]
        if s:
            print(f"{label:10}{s['n']:>6}{usd(s['mean']):>12}{usd(s['min']):>12}{usd(s['max']):>12}{s['passed']:>5}/{s['n']}")
        else:
            print(f"{label:10}{'0':>6}  (no runs)")
    if result["difference"] is not None:
        d = result["difference"]
        pct = f" ({result['percent']:+.1f}%)" if result["percent"] is not None else ""
        word = "more" if d > 0 else "less"
        print(f"On costs {usd(abs(d))} {word} than off{pct}.")
        off, on = result["off"], result["on"]
        if on["max"] < off["min"]:
            print("Every on run cost less than every off run.")
        elif on["min"] > off["max"]:
            print("Every on run cost more than every off run.")
        if result["within_spread"]:
            print("The difference is smaller than the spread between runs of one kind, so it is not claimed as a measured difference.")
        elif result["within_spread"] is None:
            print("Only one run each way: no spread yet, so the difference is not yet a finding.")
    for r in all_runs:
        print(f"  {r['orchestra']:<3} {r['check']:<4} {usd(Decimal(r['total_usd'])):>10}  {r['start'][:19]}  {Path(r['_path']).name}")
    return 0


def cmd_tune(args) -> int:
    data_dir, loaded = _settings(args)
    if args.undo:
        print(controller.undo(data_dir))
        return 0
    rates = ledger.load_rates()
    result = controller.tune(data_dir, loaded["values"], rates)
    props = result["proposals"]
    if props:
        print("Proposed changes:")
        for i, p in enumerate(props, 1):
            print(f"{i}. {p['key']}: {p['old']} -> {p['new']}")
            print(f"   Evidence: {p['evidence']}")
    else:
        print("No changes proposed: the evidence on record is not enough or does not call for one.")
    print("Evidence considered:")
    for n in result["notes"]:
        print(f"  - {n}")
    for line in routines.stats_lines(data_dir):
        print("  " + line)
    if args.apply:
        if not props:
            print("Nothing to apply.")
            return 0
        path = controller.apply(data_dir, props)
        print(f"Applied to {path}. The previous file is kept: '/orchestra:create tune --undo' puts it back.")
    elif props:
        print("Nothing has changed. '/orchestra:create tune --apply' writes these; '/orchestra:create tune --undo' then reverses it.")
    return 0


WHY = {
    ("gate", "resource"): lambda e: f"Resource gate: a {e['class']} job {e['outcome']} after waiting {e['waited']} s"
        + (f" ({e['reason']})" if e.get("reason") else "") + ".",
    ("gate", "stopped_read"): lambda e: f"Read gate stopped a whole read of {e['file']}: {e['bytes']:,} bytes is over the "
        f"{e['threshold']:,} byte threshold" + (" (today's setting; not logged then)" if e.get("_threshold_now") else "")
        + (f", after {e['reads']} reads (quiet start passed)" if 'reads' in e else "") + ".",
    ("gate", "declined"): lambda e: f"Read gate let {e['file']} ({e['bytes']:,} bytes) through: " + {
        "quiet_start": "the session has not yet made enough reads (quiet start)", "second_attempt": "second attempt on the same file",
        "edited": "the file was edited in this session", "line_range": "the read named a line range",
        "read_directly": "the file is marked 'read directly'", "not_text": "not a text file"}.get(e["reason"], e["reason"]) + ".",
    ("filter", "summarised"): lambda e: f"Output filter replaced {e['lines']:,} lines of '{e['command']}' output "
        f"({e['bytes']:,} bytes) with a {e['summary_bytes']:,}-byte summary.",
    ("filter", "declined"): lambda e: f"Output filter left '{e['command']}' output alone: " + {
        "short": f"{e.get('lines')} lines, under the {e.get('threshold')}-line minimum",
        "command_failed": "the command failed, and a failing command's output cannot be replaced",
        "not_plain_output": "not plain text output"}.get(e["reason"], e["reason"]) + ".",
    ("filter", "long_unlisted"): lambda e: f"'{e['command']}' printed {e['lines']:,} lines but is not on the noisy list, so it was left alone.",
    ("digest", "cache_hit"): lambda e: f"Digest answered about {e['file']} from its cache: same file content, same question; no model call.",
    ("digest", "cache_miss"): lambda e: f"Digest ran its reader on {e['file']} ({e['lines']:,} lines): no cached answer for this content and question.",
    ("digest", "declined"): lambda e: f"Digest declined" + (f" {e['file']}" if 'file' in e else "") + ": " + {
        "small": f"{e.get('lines')} lines, under its {e.get('threshold')}-line threshold", "read_directly": "marked 'read directly'",
        "request": "the request was malformed or too general", "model_setting": "the model setting is unusable"}.get(e["reason"], e["reason"]) + ".",
    ("digest", "answered"): lambda e: f"Digest's {e['tier']} answered about {e['file']} ({e['confidence']})" + (", saved to its cache" if e.get("cached") else "") + ".",
    ("digest", "read_after_digest"): lambda e: f"{e['file']} was read in full after Digest (time {e['count']}); this counts against Digest" + (" and the file is now marked 'read directly'" if e.get("marked") else "") + ".",
    ("models", "not_applied"): lambda e: f"{e['agent']} ran on {', '.join(model_name(m) for m in e['ran'])}, not "
        f"{model_name(e['wanted'])}: Orchestra could not set its model.",
}


def describe_event(e: dict, values: dict) -> str:
    """One gate, filter or Digest decision in words (/orchestra:why, and the app's Activity page)."""
    if e["action"] == "stopped_read" and "threshold" not in e:
        e = {**e, "threshold": values["gate.read_min_bytes"], "_threshold_now": True}
    f = WHY.get((e["part"], e["action"]))
    try:
        return f(e) if f else f"{e['part']}: {e['action']}"
    except (KeyError, TypeError, ValueError):
        return f"{e['part']}: {e['action']} " + json.dumps({k: v for k, v in e.items() if k not in ('t', 'session', 'project')})


def cmd_why(args) -> int:
    data_dir, loaded = _settings(args)
    values = loaded["values"]
    evs = [e for e in controller.read_events(data_dir)
           if e.get("session") == args.session and e.get("part") in ("gate", "filter", "digest", "models")]
    if not evs:
        print("Gatekeeper and Digest made no decisions in this session (reads under the size threshold are not logged).")
        return 0
    print(f"The last {min(len(evs), args.limit)} decisions in this session:")
    for e in evs[-args.limit:]:
        text = describe_event(e, values)
        print(f"  {e['t'][11:19]}  {text}")
    return 0


def _automation_stop(args, data_dir, values, now=None) -> int | None:
    """The Automation gate before a run begins: None to go on, else the exit code of the refusal. In warn mode the
    reason is printed and the run goes on; ask and enforce stop it (an ask can be approved with `approve <id>`)."""
    mode = values.get("gates.automation.mode", "off")
    if mode == "off" or not values.get("enabled", True) or not automation.applies(values, "engine"):
        return None
    problems: list = []
    reason = automation.automation_check(values, now, None, problems)
    for problem in automation.new_problems(problems):
        print(f"orchestra: settings: {problem}", file=sys.stderr)
    if reason is None:
        return None
    if mode == "warn":
        print(f"Orchestra automation gate (warn): {reason}. The run goes on.")
        return None
    ident = gates._ident("automation", "run")
    ctx = SimpleNamespace(settings=values, data_dir=data_dir, project=_project(args), session=args.session,
                          nested=False)
    event = {"tool": "run-start", "input": {}}
    if gates.take_approval(ctx, ident):
        return None
    decision = gates.Decision("deny" if mode == "enforce" else "ask", reason, "conductor", [], "automation", ident)
    try:
        gates.record(decision, event, ctx)
    except Exception:
        pass
    print(f"Orchestra run could not start: the automation gate stopped it: {reason}.")
    if mode == "ask":
        print(f"To run it anyway the user says: approve {ident}")
    return 1


def _spend_stop(loaded: dict, what: str, argv: list) -> bool:
    """Say why a paid run may not start on a settings problem. A `--max-usd` given for it is its own limit."""
    if any("--max-usd" in str(a) for a in argv):
        return False
    refusal = cfg.spend_refusal(loaded["problems"])
    if refusal:
        print(f"{what} could not start: {refusal}")
    return refusal is not None


def cmd_playbook_start(args) -> int:
    data_dir, loaded = _settings(args)
    project = Path(args.project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    if not loaded["values"]["enabled"]:
        print("Orchestra is off for this session (ORCHESTRA=off or the 'enabled' setting): the playbook does not run.")
        return 0
    stopped = _automation_stop(args, data_dir, loaded["values"])
    if stopped is not None:
        return stopped
    if _spend_stop(loaded, "Orchestra playbook", args.rest):
        return 0
    try:
        state = playbook.start(data_dir, args.session, project, args.rest, loaded["values"])
    except playbook.PlaybookError as exc:
        print(f"Orchestra playbook could not start: {exc}")
        return 0
    r = state["rules"]
    print(f"Orchestra playbook started: {r['title']}")
    print(f"  source {state['source']}  ->  target {state['target']}   (rules: {state['rules_path']})")
    inventory, draft = (_stage_model(playbook.agent_for(state, role), data_dir, one_turn=False)
                        for role in ("inventory", "draft"))
    print(f"  stages: inventory ({inventory}), brief, draft ({draft}), check, review (this session's model), "
          f"fix (at most {state['max_rounds']} rounds), report")
    print(f"  check commands: " + " && ".join(r["check_commands"]))
    print()
    print(playbook.instruction(state, data_dir))
    return 0


def _stage_model(agent: str, data_dir: Path, one_turn: bool) -> str:
    """The name of the model a run starts the stage agent `agent` on. `one_turn`: each stage is a session of its own, so
    CLAUDE_CODE_SUBAGENT_MODEL_FORCE, which is for subagents, does not apply."""
    forced = os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE")
    if forced and not one_turn:
        return model_name(forced)
    try:
        model = runner.agent_spec(agent)["model"]
    except (runner.RunnerError, OSError, ValueError):
        return "model not known"
    if not model:  # the file says inherit, or names no model
        return "this session's model"
    family = model.partition("[")[0]
    mapped = os.environ.get(f"ANTHROPIC_DEFAULT_{family.upper()}_MODEL") if family in models.FAMILIES else None
    return model_name(mapped or models.resolve(model, data_dir, os.environ))


def cmd_build_start(args) -> int:
    data_dir, loaded = _settings(args)
    if not loaded["values"]["enabled"]:
        print("Orchestra is off for this session (ORCHESTRA=off or the 'enabled' setting): the playbook does not run.")
        return 0
    stopped = _automation_stop(args, data_dir, loaded["values"])
    if stopped is not None:
        return stopped
    if _spend_stop(loaded, "Orchestra playbook", args.rest):
        return 0
    try:
        state = playbook.start_build(data_dir, args.session, Path(os.getcwd()).resolve(), args.rest, loaded["values"])
    except playbook.PlaybookError as exc:
        print(f"Orchestra playbook could not start: {exc}")
        return 0
    r = state["rules"]
    print(f"Orchestra implementation started: {r['title']}")
    print(f"  repository {state['project']} at {state['base_commit'][:10]}"
          + (f"   (rules: {state['rules_path']})" if state.get("rules_path") else ""))
    for line in playbook.routine_lines(state):
        print("  " + line[0].lower() + line[1:])
    print(f"  area: {len(state['area'])} file(s)" + (f", {len(state['area_new'])} to create" if state["area_new"] else ""))
    if state["dirty_at_start"]:
        print(f"  note: {len(state['dirty_at_start'])} file(s) already had uncommitted changes; they count as changed "
              "only if the run changes them again")
    if state.get("replaced_unfinished"):
        print(f"  note: this replaces an unfinished run in this session ({state['replaced_unfinished']})")
    one_turn = bool(loaded["values"]["playbook.one_turn"] and runner.claude_bin())
    skip = state.get("inventory_path") and state["next"].get("mode") != "inventory"
    inventory = ("inventory skipped by the routine" if skip else
                 f"inventory ({_stage_model(playbook.agent_for(state, 'inventory'), data_dir, one_turn)})")
    draft = _stage_model(playbook.agent_for(state, "draft"), data_dir, one_turn)
    print(f"  stages: {inventory}, brief, draft ({draft}), check, "
          f"review (this session's model), fix (at most {state['max_rounds']} rounds), report")
    print(f"  check, in {state['project']} (each command stopped after {state['check_timeout_s']} s): "
          + " && ".join(r["check_commands"]))
    if (state.get("owns") or {}).get("mode") == "enforce":
        print(f"  owns: enforce; a change outside what {state['owns']['persona']} owns and the files you named fails "
              "the run")
    print()
    if one_turn:
        with playbook.update(data_dir, args.session) as box:
            st = box["data"]
            st["one_turn"] = True
            st["review_model"] = runner.caller_model(args.session)
            if st.get("gate"):
                st["gate"]["model"] = loaded["values"]["playbook.counsel_model"] or st["review_model"] or "sonnet"
            state = st
        runner.launch(data_dir, args.session)
        print("  one turn: Orchestra's runner carries out every stage in the background (each agent a headless "
              "session that starts small); this session only waits for the report.")
        if state.get("qa"):
            print(f"  QA: Foundry tests ticket {state['qa']['ticket']} in the app after the reviews pass; a failed "
                  "criterion or a proven Critical or Medium finding goes back to a fix round, and could not check "
                  "stops the run.")
        for g in state.get("pgates") or []:
            print(f"  review gate: {g['persona']} {g['routine']} runs after the review passes; findings rated "
                  f"{', '.join(g['blocks'])} go back to a fix round, low ones are listed in the report.")
        if state.get("gate"):
            gate_model = model_name(models.resolve(state["gate"]["model"], data_dir, os.environ))
            print(f"  review gate: Foundry {state['gate']['routine']} on {gate_model} reviews the "
                  f"change; findings rated {', '.join(state['gate']['fix_levels'])} go back to a fix round, the "
                  "rest are listed in the report.")
        print()
        print(runner.wait_instruction(state, data_dir))
        return 0
    if (state.get("gate") or {}).get("required"):
        why = ("playbook.one_turn is off" if not loaded["values"]["playbook.one_turn"]
               else "the claude command is not on PATH")
        with playbook.update(data_dir, args.session) as box:
            st = box["data"]
            st["aborted"] = True
            playbook._finish(st, f"failed: {playbook.REQUIRED_REVIEW} did not run (the review gate runs only in "
                                 f"one-turn implementations, and {why})")
            state = st
        _log(data_dir, args.session, part="playbook", action="finished", outcome=state["outcome"])
        print(f"  {state['outcome']}")
        print(playbook.instruction(state, data_dir))
        return 0
    if state.get("gate") or state.get("pgates"):
        print("  note: the review gate runs only in one-turn implementations; this run uses Orchestra's own reviewer.")
    if state.get("qa"):
        print("  note: QA runs only in one-turn implementations: this run will not end as passed.")
    print(playbook.instruction(state, data_dir))
    return 0


def cmd_run_start(args) -> int:
    """A run of a persona's stage pack: a port job's pack opens a port, any other an implementation."""
    name, _ = playbook.take_pack(args.rest)
    if name is None:
        print("Orchestra run could not start: --pack <plugin>:<job> says whose job it is.")
        return 1
    return cmd_playbook_start(args) if name.endswith(":port") else cmd_build_start(args)


def cmd_build_runner(args) -> int:
    """The detached process implement-start launches; not for a model to run."""
    data_dir = cfg.resolve_data_dir(args.data)
    return runner.main(data_dir, args.session, args.run)


def cmd_build_wait(args) -> int:
    data_dir, loaded = _settings(args)
    state = playbook.load(data_dir, args.session)
    if state is not None and not state.get("one_turn"):
        print(playbook.instruction(state, data_dir))
        return 2
    wait_s = args.wait if args.wait is not None else loaded["values"]["playbook.check_wait_s"]
    state, progress = runner.wait(data_dir, args.session, wait_s)
    if state is None:
        print(f"Orchestra implementation: {progress}.")
        return 2
    if state.get("paused"):
        print(runner.paused_instruction(state, data_dir))
        return 0
    if progress:
        print(progress + "\n")
        print(runner.wait_instruction(state, data_dir))
        return 0
    return _print_report(data_dir, state)


def cmd_build_confirm(args) -> int:
    data_dir, _ = _settings(args)
    try:
        what = runner.answer(data_dir, args.session, args.yes)
    except runner.RunnerError as exc:
        print(f"Orchestra implementation: {exc}.")
        return 2
    state = playbook.load(data_dir, args.session)
    print(f"Orchestra implementation: {what}.")
    if not state["done"]:
        print(runner.wait_instruction(state, data_dir))
    return 0


def _step_line(s: dict) -> str:
    what = (f"run {s['run']}" if "run" in s else f"agent {s['agent']} ({s['tier']})" if "agent" in s
            else f"check {' && '.join(s['check'])}" if "check" in s else f"pack {s['pack']}" if "pack" in s
            else f"ask {s['ask']}")
    return (f"  - {s['id']}: {what}" + (f", for each of {s['for_each']}" if s.get("for_each") else "")
            + (" (optional)" if s.get("optional") else "")
            + (f" (unless {s['unless']})" if s.get("unless") else ""))


def cmd_flow_start(args) -> int:
    """Check a flow routine, make its run and start it detached; prints the run id and the flow-wait command."""
    data_dir, loaded = _settings(args)
    if not loaded["values"]["enabled"]:
        print("Orchestra is off for this session (ORCHESTRA=off or the 'enabled' setting): the flow does not run.")
        return 0
    stopped = _automation_stop(args, data_dir, loaded["values"])
    if stopped is not None:
        return stopped
    if _spend_stop(loaded, "Orchestra flow", []):
        return 1
    inputs = {}
    for pair in args.input:
        key, eq, value = pair.partition("=")
        if not eq or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key.strip()):
            print(f"Orchestra flow could not start: --input takes name=value, not {pair!r}.")
            return 1
        inputs[key.strip()] = value
    try:
        state = flows.start(data_dir, Path(args.root or _project(args)).resolve(), args.session, args.routine, inputs,
                            loaded["values"])
        routine = routines.load(args.routine, Path(state["project"]), data_dir)
    except (flows.FlowError, routines.RoutineError) as exc:
        print(f"Orchestra flow could not start: {exc}")
        return 1
    print(f"Orchestra flow started: {args.routine} (run {state['run_id']})")
    if routine.get("notice"):
        print(f"  {routine['notice']}")
    print(f"  repository {state['project']}")
    print("  steps, one after another:")
    print("\n".join(_step_line(s) for s in routine["step"]))
    print(f"  budget {ledger.usd(Decimal(state['budget_usd']))}, at most {state['max_steps']} steps: "
          "a step already running is not cut off when the budget is spent; no step starts after that")
    if routine.get("owns") == "enforce" or loaded["values"].get("personas.owns_mode") == "enforce":
        print("  owns: enforce; a persona's step fails when it changes a file outside what it owns and you named")
    print()
    print(flows.wait_instruction(data_dir, state["run_id"]))
    return 0


def cmd_flow_run(args) -> int:
    """The detached process flow-start launches; not for a model to run."""
    return flows.main(cfg.resolve_data_dir(args.data), args.run)


def _flow_paused(data_dir: Path, state: dict) -> int:
    print(f"Orchestra flow paused: {state['routine']} (run {state['run_id']}) asks:\n")
    print(state["question"]["text"] + "\n")
    options = state["question"].get("options") or []
    if options:
        print("Options: " + ", ".join(options) + ", or stop (ends the flow). Offer exactly these.\n")
    print("Ask the user (AskUserQuestion), then run with Bash exactly, with the answer in place of the "
          f"placeholder: `{flows.resume_command(data_dir, state['run_id'])}`. "
          + ("An answer of stop ends the flow; any other answer than an option is refused."
             if options else "An answer of no ends the flow."))
    return 0


def cmd_flow_wait(args) -> int:
    """Wait for a flow: prints its report when it is over, or its question, or that it is still running."""
    data_dir, loaded = _settings(args)
    wait_s = args.wait if args.wait is not None else loaded["values"]["playbook.check_wait_s"]
    state, progress = flows.wait(data_dir, args.run, wait_s)
    if state is None:
        print(f"Orchestra flow: {progress}.")
        return 2
    if progress:
        print(progress + "\n")
        print(flows.wait_instruction(data_dir, args.run))
        return 0
    if state["status"] == "paused":
        return _flow_paused(data_dir, state)
    return _print_flow_report(data_dir, state)


def _print_flow_report(data_dir: Path, state: dict) -> int:
    print(flows.write_report(data_dir, state) + f"Report saved: {flows.flow_dir(data_dir, state['run_id']) / 'report.md'}")
    return 0


def cmd_flow_resume(args) -> int:
    """Answer a paused flow, or take up one that failed or stopped; starts its process again."""
    data_dir = cfg.resolve_data_dir(args.data)
    before = flows.load(data_dir, args.run)
    if before and _spend_stop(cfg.load(data_dir, Path(before["project"])), "Orchestra flow", []):
        return 1
    try:
        state = flows.resume(data_dir, args.run, args.answer)
    except flows.FlowError as exc:
        print(f"Orchestra flow: {exc}")
        return 1
    if state["status"] != "running":  # an answer of no
        return _print_flow_report(data_dir, state)
    print(f"Orchestra flow resumed: {state['routine']} (run {args.run})\n")
    print(flows.wait_instruction(data_dir, args.run))
    return 0


def cmd_flow_stop(args) -> int:
    """Stop a running flow: kills its process group and marks it stopped."""
    data_dir = cfg.resolve_data_dir(args.data)
    try:
        state = flows.stop(data_dir, args.run)
    except flows.FlowError as exc:
        print(f"Orchestra flow: {exc}")
        return 1
    print(f"Orchestra flow stopped: {state['routine']} (run {args.run}).")
    return 0


def cmd_flow_report(args) -> int:
    """The report of a flow run, as it stands."""
    data_dir = cfg.resolve_data_dir(args.data)
    state = flows.load(data_dir, args.run)
    if state is None:
        print(f"Orchestra flow: there is no flow run {args.run}.")
        return 1
    return _print_flow_report(data_dir, state)


def cmd_pack_start(args) -> int:
    """Check a job pack, make its run and start it detached. Prints {"run_id"} or {"error"}."""
    data_dir, loaded = _settings(args)
    if not loaded["values"]["enabled"]:
        print(json.dumps({"error": "Orchestra is off for this session (ORCHESTRA=off or the 'enabled' setting): "
                                   "the job pack does not run."}))
        return 1
    max_usd = getattr(args, "max_usd", None)
    if max_usd is not None:
        try:
            ok = Decimal(max_usd).is_finite() and Decimal(max_usd) >= 0
        except InvalidOperation:
            ok = False
        if not ok:
            print(json.dumps({"error": "--max-usd must be 0 (no limit) or more."}))
            return 1
    held = gates.release_stop(data_dir, _project(args), loaded["values"], "a new stage", args.session or "")
    if held:
        print(json.dumps({"error": held}))
        return 1
    try:
        run_id = packs.start(data_dir, args.pack, Path(args.input), args.session, args.model,
                              _project(args), max_usd=max_usd)
    except packs.PackError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps({"run_id": run_id}))
    return 0


def cmd_pack_run(args) -> int:
    """The detached process pack-start launches; not for a model to run."""
    return packs.main(cfg.resolve_data_dir(args.data), args.run)


def cmd_pack_wait(args) -> int:
    """Wait for a job pack run; prints its result object (status "running" if it is not over yet)."""
    try:
        result = packs.wait(cfg.resolve_data_dir(args.data), args.run, args.wait)
    except packs.PackError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


def cmd_pack_stop(args) -> int:
    """Stop a job pack run, wait for its `finally`; prints its result object."""
    try:
        result = packs.stop(cfg.resolve_data_dir(args.data), args.run, args.wait)
    except packs.PackError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


def _print_report(data_dir: Path, state: dict) -> int:
    rates = ledger.load_rates()
    if state.get("one_turn"):
        costs, err = runner.run_costs(state, rates)
    else:
        costs, err = None, None
        try:
            costs = playbook.stage_costs(data_dir, state["session"], rates, since=state.get("started"))
        except (ledger.LedgerError, OSError) as exc:
            err = str(exc)
    text = playbook.report(state, data_dir, costs, err)
    if costs is not None and err:
        text += f"Cost note: {err}\n"
    path = playbook.state_run_dir(state, data_dir) / "report.md"
    path.write_text(text)
    dg.touch_registry(data_dir, state.get("project"), counts=True)
    print(text + f"Report saved: {path}")
    return 0


def cmd_playbook_next(args) -> int:
    """The next step, for a caller whose stage agent ran in the background: its result was taken by the
    SubagentStop hook, so the caller asks here once the completion notice arrives."""
    data_dir, loaded = _settings(args)
    state = playbook.load(data_dir, args.session)
    if state is None:
        print("Orchestra playbook: no playbook run in this session.")
        return 2
    pending = state.get("pending_agent")
    if pending and pending.get("stash") and pending["stash"].get("text", "").strip():
        # the agent stopped but the Agent tool's own hook never ran: finish the stage from what it left
        with playbook.update(data_dir, args.session) as box:
            st = box["data"]
            if st.get("pending_agent") and st["pending_agent"].get("stash"):
                out = playbook.complete_agent(st, st["pending_agent"]["stash"]["text"], data_dir,
                                              loaded["values"]["playbook.test_break_draft"], loaded["values"])
                _log(data_dir, args.session, part="playbook", action="returned", mode=out["mode"],
                     bytes=out["bytes"], via="playbook_next")
                if st["done"]:
                    _log(data_dir, args.session, part="playbook", action="finished", outcome=st["outcome"])
            state = st
    elif pending and getattr(args, "stopped", False):
        # the completion notice said the agent was stopped or killed: no SubagentStop will come, so
        # give the stage back and ask for it again
        with playbook.update(data_dir, args.session) as box:
            st = box["data"]
            if st.get("pending_agent"):
                mode = st["pending_agent"]["mode"]
                playbook.give_back_pending(st)
                _log(data_dir, args.session, part="playbook", action="agent_stopped", mode=mode, via="playbook_next")
            state = st
    elif pending:
        print(playbook.waiting_instruction(state, data_dir)
              + " If no completion notice has arrived yet, wait for it; do not start the agent again.")
        return 0
    print(playbook.instruction(state, data_dir))
    return 0


def _log(data_dir: Path, session: str, **event) -> None:
    dg.log_event(data_dir, {"session": session, "project": os.environ.get("CLAUDE_PROJECT_DIR", ""), **event})


def cmd_playbook_report(args) -> int:
    data_dir = cfg.resolve_data_dir(args.data)
    state = playbook.load(data_dir, args.session)
    if state is None:
        print("Orchestra playbook: no playbook run in this session.")
        return 2
    return _print_report(data_dir, state)


def cmd_settings(args) -> int:
    """JSON for /orchestra:settings: every setting, after saving any --set and --reset. Errors as {"error"}."""
    try:
        data_dir = cfg.resolve_data_dir(args.data)
        project = _project(args)
        if args.set or args.reset:
            values = {}
            for pair in args.set:
                key, sep, value = pair.partition("=")
                if not sep:
                    raise cfg.SettingsError(f"--set needs key=value, not {pair!r}")
                values[key.strip()] = value
            if os.environ.get("CLAUDE_CODE_SESSION_ID"):
                refused = compact.session_refusal(cfg.load(data_dir, project)["values"], values, args.reset)
                if refused:
                    raise cfg.SettingsError(refused)
            cfg.save(data_dir, project, args.scope, values, args.reset)
        described = cfg.describe(data_dir, project)
    except cfg.SettingsError as exc:
        if args.text:
            print(f"orchestra: {exc}", file=sys.stderr)
            return 2
        print(json.dumps({"error": str(exc)}))
        return 0
    if not args.text:
        print(json.dumps(described))
        return 0
    print(f"All projects: {described['scopes']['user']}")
    print(f"This project: {described['scopes']['project']}")
    if described["environment"]:
        print(f"Environment:  {described['environment']} (overrides 'enabled' for this session)")
    for row in described["settings"]:
        value = ", ".join(row["value"]) if row["kind"] == "list" else row["value"]
        if row["key"].endswith("_model"):
            value = model_with_id(value)
        note = "  [informational]" if row["readonly"] else ""
        print(f"  {row['key']:<26} {str(value)[:60]:<60} ({row['source']}){note}")
    for line in cfg.waiting_lines([r["key"] for r in described["settings"] if r["pending"]], project):
        print(f"Waiting for your yes: {line}")
    return 0


def cmd_autonomous(args) -> int:
    """Autonomous Mode of one project (orchestra_core/autonomous.py)."""
    code, text = autonomous.run(cfg.resolve_data_dir(args.data), _project(args), args.action, args.value,
                                args.stops, args.limit, file=args.file, name=args.name)
    print(text)
    return code


def cmd_conduct(args) -> int:
    """The conductor's rules and brief, for /orchestra:conduct."""
    if args.action == "units":
        if not args.routine:
            print("Usage: conduct units --routine <name>")
            return 2
        try:
            print(conduct.units_text(routines.load(args.routine, _project(args), data_dir_of(args), kind="conduct")))
        except routines.RoutineError as exc:
            print(f"Orchestra conduct units: {exc}")
            return 1
        return 0
    _, loaded = _settings(args)
    if not loaded["values"]["enabled"]:
        print("Orchestra is off for this session (ORCHESTRA=off or the 'enabled' setting): it does not conduct.")
        return 0
    routine, model = None, None
    if args.routine:
        try:
            routine = routines.load(args.routine, _project(args), data_dir_of(args), kind="conduct")
        except routines.RoutineError as exc:
            print(f"Orchestra could not conduct by routine: {exc}")
            return 0
        model = runner.caller_model(args.session) if args.session else None
    compact.note_conductor(data_dir_of(args), os.environ.get("CLAUDE_CODE_SESSION_ID"))
    verify =(f'python3 "{Path(__file__).resolve()}" --data "{data_dir_of(args)}" --project "{_project(args)}" '
              f"verify --routine {args.routine}") if args.routine else ""
    print(conduct.rules(loaded["values"], routine, verify, model, data_dir_of(args),
                        autonomous.choice_rule(data_dir_of(args), _project(args)),
                        cfg.waiting_lines(loaded["pending"], _project(args))))
    return 0


def cmd_model_for(args) -> int:
    """JSON for the mod: which model an agent of these plugins is to run on."""
    print(json.dumps(models.for_agent(args.agent, args.model, cfg.resolve_data_dir(args.data), _project(args),
                                      os.environ)))
    return 0


CLI_LEASE_S = 7200


def cmd_slot(args) -> int:
    """The resource gate for a job outside the hook (Foundry's QA run). One JSON line. It decides as the hook does
    (`pre_resource`), and releases only what it handed out itself (owner `cli:...`)."""
    from orchestra_core import resource
    try:
        values = _settings(args)[1]["values"]
        mdir = resource.machine_dir(values)
        if args.action == "release":
            owner = resource.lease_owner(mdir, args.id or "")
            released = str(owner or "").startswith("cli:") and resource.release(mdir, args.id)
            print(json.dumps({"released": released}))
            return 0 if released else 1
        mode = values.get("gates.resource.mode", "ask")
        if gates.switched_off(values) or mode == "off":
            print(json.dumps({"lease": None, "off": True, "reason": "the resource gate is off"}))
            return 0
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.cls or "") or not args.owner or not (args.pid or 0) > 0:
            raise resource.SlotError("acquire needs --class, --owner and --pid")
        hw = resource.detect_hardware(mdir)
        raw = os.environ.get("ORCHESTRA_FAKE_LOAD")
        fake = json.loads(raw) if raw else None
        wait = 0 if mode == "warn" or values.get("gates.resource.at_cap", "ask") == "refuse" else max(
            0, min(args.wait, values.get("gates.resource.wait_seconds", 600)))
        owner = f"cli:{args.owner}"
        lease, reason, _ = resource.wait_for_slot(
            mdir, args.cls, owner, resource.cap_for(args.cls, hw, values), CLI_LEASE_S, wait,
            check=lambda: resource.load_check(hw, values, args.cls, fake=fake), pid=args.pid)
        if not lease and mode == "warn":  # warn never refuses, and the job is still counted
            lease = resource.acquire(mdir, args.cls, owner, sys.maxsize, CLI_LEASE_S, args.pid)
        print(json.dumps({"lease": lease, "off": False, "reason": reason}))
        return 0
    except Exception as exc:  # fail closed, as the hook does
        why = f"{type(exc).__name__}: {exc}"
        answer = {"released": False} if args.action == "release" else {"lease": None, "off": False}
        print(json.dumps(answer | {"reason": why, "error": why}))
        return 1


def _version_line(version: dict) -> str:
    if version["needed"] is None:
        return "The published pages name no minimum version."
    if version["ok"] is None:
        return f"Your Claude Code version could not be checked (this model needs {version['needed']} or later)."
    if version["ok"]:
        return f"Your Claude Code {version['installed']} is new enough."
    return f"Update Claude Code to {version['needed']} or later first."


def _print_proposal(p: dict, command: str) -> None:
    """Current and new side by side, what stays as it is, and the commands that answer."""
    rows = [("", "Now", "New"), ("Model", model_with_id(p["current"]), model_with_id(p["proposed"]))]
    for label, kind in (("Input, per million tokens", "input"), ("Output, per million tokens", "output"),
                        ("Cache read, per million tokens", "cache_read")):
        rows.append((label, *(f"${price[kind]}" if price and price[kind] is not None else "not known"
                              for price in (p["current_price"], p["proposed_price"]))))
    left, middle = (max(len(row[i]) for row in rows) for i in (0, 1))
    print(f"\n{p['proposed_name']} is available (you run {p['current_name']}).")
    for label, now, new in rows:
        print(f"  {label:<{left}}  {now:<{middle}}  {new}")
    print(f"  {_version_line(p['version'])}")
    if p["pins"]:
        print("  Stays as it is (pinned):")
        for pin in p["pins"]:
            print(f"    {pin['where']}: {model_with_id(pin['model'])}")
    else:
        print("  No pinned models here or in your settings.")
    print(f"  Approve: {command} approve {p['family']} {p['proposed']}")
    print(f"  Not now: {command} dismiss {p['family']} {p['proposed']}")


def _print_models(state: dict, command: str) -> None:
    print(f"Weekly check for new models: {'on' if state['enabled'] else 'off'}")
    if state["checked_at"] is None:
        print("Last check: never")
    else:
        when = datetime.fromtimestamp(state["checked_at"]).strftime("%Y-%m-%d %H:%M")
        print(f"Last check: {when}{'' if state['ok'] else ', failed'}")
    if state["error"]:
        print(f"Problem: {state['error']}")
    for p in state["proposals"]:
        _print_proposal(p, command)
    if not state["proposals"]:
        print("No newer model to propose.")
    if state["undo"]:
        print("\nCan be undone:")
        for u in state["undo"]:
            print(f"  {u['family']}: from {model_with_id(u['current'])} back to {model_with_id(u['previous'])}")
            print(f"    {command} undo {u['family']}")


# What follows each `models` action.
_MODELS_ARGUMENTS = {"check": (), "status": (), "approve": ("family", "model_id"), "dismiss": ("family", "model_id"),
                     "undo": ("family",)}


def cmd_models(args) -> int:
    """`models check` reads the pages for new models; `models status` shows what is known. Neither switches one.
    `approve`, `dismiss` and `undo` are the person's answer (from a session, only with a yes of theirs that Orchestra recorded)."""
    wanted = _MODELS_ARGUMENTS[args.action]
    given = tuple(name for name in ("family", "model_id") if getattr(args, name) is not None)
    if given != wanted:
        usage = " ".join(["models", args.action, *(f"<{name.replace('_', ' ')}>" for name in wanted)])
        print(f"orchestra: use it as: {usage}", file=sys.stderr)
        return 2
    data_dir = cfg.resolve_data_dir(args.data)
    project = _project(args)
    command = f'python3 "{Path(__file__).resolve()}" --data "{data_dir}" models'
    if args.action == "check":
        if args.scheduled and not (discovery.enabled(data_dir, project) and discovery.due(data_dir)):
            return 0
        checked = discovery.check(data_dir)
        if not args.scheduled:  # the scheduled check is detached: nobody reads it
            _print_models(discovery.status(data_dir, project), command)
        return 0 if checked["ok"] else 1
    try:
        if args.action == "approve":
            p = approve.approve(data_dir, project, args.family, args.model_id, os.environ)
            print(f"Approved: {p['proposed_name']} is now the {args.family} model in every plugin. "
                  f"To go back: {command} undo {args.family}")
        elif args.action == "dismiss":
            p = approve.dismiss(data_dir, args.family, args.model_id)
            print(f"Not now: {p['proposed_name']} is not offered again until its model, price or minimum version "
                  "changes.")
        elif args.action == "undo":
            back = approve.undo(data_dir, args.family, project, os.environ)
            print(f"Undone: the {args.family} model is {model_name(back)} again.")
        else:
            _print_models(discovery.status(data_dir, project), command)
    except approve.Refused as exc:
        print(f"orchestra: {exc}", file=sys.stderr)
        return 1
    return 0


def data_dir_of(args) -> Path:
    return cfg.resolve_data_dir(args.data)


def cmd_app_data(args) -> int:
    """What a persona's app reads and writes of the engine (orchestra_core/appdata.py); prints one JSON object."""
    data_dir = data_dir_of(args)
    project = Path(args.project_dir) if args.project_dir else None
    if args.what == "runs":
        out = appdata.runs(data_dir, args.project_key)
    elif args.what == "run":
        out = appdata.run(data_dir, args.session or "", args.run or "")
    elif args.what == "library":
        out = appdata.library(data_dir, project)
    elif args.what == "default":
        out = appdata.set_default(data_dir, project, args.name or "") if args.name is not None \
            else {"default": appdata.default_routine(data_dir, project)}
    else:
        try:
            draft = json.loads(Path(args.input).read_text())
        except (OSError, ValueError, TypeError):
            draft = None
        if args.kind not in appdata.KINDS or not isinstance(draft, dict):
            out = {"error": "app-data check and save take --kind and --input <a JSON file>"}
        else:
            out = getattr(appdata, args.what)(data_dir, project, args.kind, draft)
    print(json.dumps(out))
    return 0


def cmd_routines(args) -> int:
    """/orchestra:routines: list, show or check the implementation and conduct routines and implementation skills."""
    data_dir, project = cfg.resolve_data_dir(args.data), _project(args)
    try:
        if args.action == "show":
            if not args.name:
                print("Usage: routines show <name> [--files a,b]")
                return 2
            files = [f.strip() for f in args.files.split(",") if f.strip()] if args.files is not None else None
            print(routines.show(args.name, project, data_dir, files))
        elif args.action == "check":
            problems = routines.check(project, data_dir, args.name)
            print("\n".join(["Routine check: " + ("all good" if not problems else f"{len(problems)} problem(s)")]
                            + [f"- {p}" for p in problems]))
            return 1 if problems else 0
        else:
            print(routines.listing(project, data_dir))
    except routines.RoutineError as exc:
        print(f"Orchestra routines: {exc}")
        return 1
    return 0


def cmd_drafter(args) -> int:
    """Whether the Drafter gate is on (status), and whether one job's session is marked (confirm)."""
    try:
        data_dir, loaded = _settings(args)
        reason = drafter.off_reason(loaded["values"]["enabled"])
    except (cfg.SettingsError, OSError, ValueError, KeyError) as exc:
        data_dir, reason = None, f"the settings or data folder cannot be read: {exc}"
    if args.action == "status":
        print("Drafter gate: on" if reason is None else f"Drafter gate: off ({reason}). Start no Drafter.")
        return 0 if reason is None else 1
    marks = []
    if reason is not None:
        why = f"the Drafter gate is off ({reason})"
    elif not args.job:
        why = "no job was given (--job <id>)"
    else:
        marks = drafter.marks_for(data_dir, args.job)
        why = f"{len(marks) or 'no'} sessions are marked for job {args.job}"
    if len(marks) != 1:
        print(f"Not confirmed: {why}. Give this Drafter no work.")
        return 1
    mark = marks[0]
    print(f"Confirmed: job {args.job} is a Drafter.")
    print(f"session: {mark['session']}")
    print(f"areas:   {', '.join(mark['areas']) or 'none (no edits)'}")
    print(f"tools:   {', '.join(mark['tools']) or 'no extra tools'}")
    return 0


def cmd_nest(args) -> int:
    """Nested sessions: a Lead's jobs, brief and Drafters (orchestra_core/nest.py)."""
    data_dir, loaded = _settings(args)
    return nest.run(args, data_dir, loaded["values"], _project(args))


def cmd_release(args) -> int:
    """One pull request per release: the settings, title, body, commit subject check and tag (release_pr.py)."""
    _, loaded = _settings(args)
    return release_pr.run(args, loaded["values"], _project(args))


def cmd_verify(args) -> int:
    """A conduct routine's checks, in one call: each command with its {placeholders} filled in."""
    data_dir, project = cfg.resolve_data_dir(args.data), _project(args)
    try:
        routine = routines.load(args.routine, project, data_dir, kind="conduct")
    except routines.RoutineError as exc:
        print(f"Orchestra verify: {exc}")
        return 2
    values = {}
    for pair in args.set:
        if "=" not in pair:
            print(f"Orchestra verify: --set takes key=value, not {pair!r}.")
            return 2
        k, v = pair.split("=", 1)
        values[k.strip()] = v.strip()
    print(routines.verify(routine, values, project, args.timeout))
    return 0


def cmd_servers(args) -> int:
    project = Path(args.project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    try:
        result = servers.write(project, cfg.resolve_data_dir(args.data), adopt=args.adopt, refresh=args.refresh)
    except (servers.ServersError, OSError) as exc:
        print(f"orchestra: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


def cmd_info(args) -> int:
    """The app's addresses, for /orchestra:info."""
    print(phone.info(cfg.resolve_data_dir(args.data), args.desktop))
    return 0


def cmd_statusbar(args) -> int:
    """JSON for the status line mod. Always prints JSON and exits 0: a problem is reported as `error`."""
    try:
        data_dir = cfg.resolve_data_dir(args.data)
        out = statusbar.state(data_dir, _project(args), args.session, since=args.since)
    except Exception as exc:  # the line must say Error, never go blank
        out = {"disabled": False, "error": f"{type(exc).__name__}: {exc}", "roles": {}, "skipped_at": None}
    print(json.dumps(out))
    return 0


def cmd_mobile(args) -> int:
    """JSON for the button on the iPhone (orchestra_core/mobile.py). Always prints JSON and exits 0."""
    try:
        out = mobile.summary(cfg.resolve_data_dir(args.data))
    except Exception as exc:  # the band must say why, never go blank
        out = {"phone": {"on": False, "port": 0, "addresses": []}, "runs": {"running": 0, "last": []},
               "cost": {"usd": 0.0}, "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(out))
    return 0


def cmd_probe(args) -> int:
    """TEMPORARY (0.21.6): the phone probe's log. `--line` appends one timestamped line, `--read` prints the last 40.
    `--line` does nothing while `phone-probe.off` is in the data folder. Never fails: always exits 0."""
    try:
        data_dir = cfg.resolve_data_dir(args.data)
        log = data_dir / "phone-probe.log"
        if args.read:  # reading the result works even when the probe is off
            if log.exists():
                print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]))
        elif args.line and not (data_dir / "phone-probe.off").exists():
            data_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            with log.open("a", encoding="utf-8") as fh:
                fh.write(f"{stamp} {' '.join(args.line.splitlines())}\n")
    except Exception:  # a probe is never in the way
        pass
    return 0


def _flavor_line(entry: dict) -> str:
    text = entry.get("text") or "(switched off here)"
    over = f" (overrides {entry['overrides']})" if entry.get("overrides") else ""
    return f"{entry['id']}  [{entry.get('strength', 'lean')}] {entry.get('category', '')}: {text}{over}"


def cmd_flavor(args) -> int:
    """/orchestra:flavor: the user's flavor entries and suggestions, as plain text (--json for list and preview)."""
    data_dir, loaded = _settings(args)
    values = loaded["values"]
    key = project_key.identify(_project(args).resolve())["key"] if args.here else None
    scope = key or flavor.GLOBAL
    where = f"project {key}" if key else "global"
    action = args.action
    try:
        if action == "list":
            mine = flavor.entries(data_dir, scope)
            pending = flavor.suggestions(data_dir, scope, "pending")
            if args.json:
                print(json.dumps({"scope": scope, "entries": mine, "suggestions": pending}))
                return 0
            print(f"Flavor ({where}): {len(mine)} entries, {len(pending)} pending suggestions")
            for entry in mine:
                print(_flavor_line(entry))
            for item in pending:
                print(f"{item['id']}  suggested x{item.get('count', 1)} [{item.get('strength', 'lean')}] "
                      f"{item['category']}: {item['text']}")
        elif action == "preview":
            text = flavor.digest(data_dir, key, values["flavor.max_chars"], values["flavor.suggest_from_session"])
            if args.json:
                print(json.dumps({"scope": scope, "enabled": values["flavor.enabled"], "digest": text,
                                  "chars": len(text)}))
            else:
                print(text or "(nothing: flavor is empty)")
                if not values["flavor.enabled"]:
                    print("Flavor is switched off (flavor.enabled), so no session receives this.")
        elif action == "add":
            if not args.category or args.text is None:
                print("Usage: flavor add --category <c> --text <text> [--strength rule|lean] [--overrides <id>] [--project]")
                return 2
            entry = flavor.add(data_dir, scope, args.category, args.text, args.strength or "lean", args.overrides,
                               evidence=args.evidence or "")
            print(f"Added to {where}: {_flavor_line(entry)}")
        elif action == "edit":
            if not args.id:
                print("Usage: flavor edit <id> [--text ...] [--category ...] [--strength ...] [--project]")
                return 2
            entry = flavor.edit(data_dir, scope, args.id, args.text, args.category, args.strength)
            print(f"Changed in {where}: {_flavor_line(entry)}")
        elif action == "rm":
            if not args.id:
                print("Usage: flavor rm <id> [--project]")
                return 2
            print(f"Removed from {where}: {_flavor_line(flavor.remove(data_dir, scope, args.id))}")
        elif action == "suggest":
            if not values["flavor.enabled"]:
                print("Orchestra flavor is off (the 'flavor.enabled' setting): nothing recorded.")
                return 1
            if not args.category or args.text is None:
                print("Usage: flavor suggest --category <c> --text <text> [--strength rule|lean] [--project]")
                return 2
            item, outcome = flavor.suggest(data_dir, scope, args.category, args.text, args.strength or "lean",
                                           evidence=args.evidence or "")
            print({"added": f"Suggested ({where}): {item['id']} {item['text']}",
                   "counted": f"Seen again ({where}): {item['id']} now x{item.get('count', 1)}",
                   "dismissed": f"Not suggested: {item['id']} was dismissed before.",
                   "known": f"Already in the flavor: {item['id']}."}[outcome])
        elif action == "accept":
            if not args.id:
                print("Usage: flavor accept <suggestion id> [--text ...] [--category ...] [--strength ...]")
                return 2
            entry = flavor.accept(data_dir, args.id, args.text, args.category, args.strength)
            print(f"Accepted: {_flavor_line(entry)}")
        elif action == "dismiss":
            if not args.id:
                print("Usage: flavor dismiss <suggestion id>")
                return 2
            print(f"Dismissed: {flavor.dismiss(data_dir, args.id)['id']}")
        elif action == "import-memory":
            queued, skipped = flavor.import_memory(data_dir, Path(args.root) if args.root else None)
            print(f"Memory import: {queued} queued as suggestions, {skipped} skipped (already known).")
    except flavor.FlavorError as exc:
        print(f"Orchestra flavor could not {action}: {exc}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser =argparse.ArgumentParser(prog="orchestra")
    parser.add_argument("--data", help="data folder (default: $CLAUDE_PLUGIN_DATA)")
    parser.add_argument("--project", help="project folder (default: $CLAUDE_PROJECT_DIR or cwd)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="version, on/off, data folder")
    p = sub.add_parser("cost", help="a session's cost so far")
    p.add_argument("--session", required=True)
    p = sub.add_parser("record", help="save a session as a measured run")
    p.add_argument("--session", required=True)
    p.add_argument("task")
    p.add_argument("check", choices=runs.CHECKS)
    p = sub.add_parser("compare", help="on and off runs of a task side by side")
    p.add_argument("task")
    p = sub.add_parser("tune", help="propose threshold changes from the records")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true")
    g.add_argument("--undo", action="store_true")
    p = sub.add_parser("why", help="explain this session's recent decisions")
    p.add_argument("--session", required=True)
    p.add_argument("--limit", type=int, default=10)
    p = sub.add_parser("settings", help="every setting as JSON, saving --set and --reset first")
    p.add_argument("--scope", choices=("user", "project"), default="user")
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--reset", action="append", default=[], metavar="KEY")
    p.add_argument("--text", action="store_true", help="a readable table instead of JSON")
    p = sub.add_parser("conduct", help="the conductor's rules and brief (used by /orchestra:conduct)")
    p.add_argument("action", nargs="?", default="rules", choices=["rules", "units"],
                   help="rules (default): the conductor's rules; units: a routine's units and standing sessions")
    p.add_argument("--routine", help="a conduct routine to conduct by")
    p.add_argument("--session", help="this session's id, to compare its model with the routine's")
    p = sub.add_parser("routines", help="list, show or check routines and implementation skills (used by /orchestra:routines)")
    p.add_argument("action", nargs="?", default="list", choices=["list", "show", "check"])
    p.add_argument("name", nargs="?")
    p.add_argument("--files", help="with show: which skills apply to these files (comma-separated)")
    p = sub.add_parser("drafter", help="whether the Drafter gate is on, and whether a job's session is marked")
    p.add_argument("action", choices=["status", "confirm"])
    p.add_argument("--job", help="with confirm: the job id in the Drafter's marker header")
    p = sub.add_parser("nest", help="nested sessions: a Lead's jobs, brief and Drafters (nest.enabled)")
    p.add_argument("action", choices=list(nest.ACTIONS))
    for flag in ("--plugin", "--job", "--ticket", "--name", "--activity", "--area", "--check", "--session-id",
                 "--nested-under", "--lead", "--branch", "--pr", "--text", "--current", "--path", "--routine"):
        p.add_argument(flag)
    p.add_argument("--record", help="which open record of the job, when parts of it are drafted by several agents")
    p.add_argument("--agent-id", help="with place: the drafting agent's id")
    p.add_argument("--replace", help="with draft: the agent record a new agent takes over")
    p.add_argument("--workflow", action="store_true", help="with draft: one part of a job that a Workflow drafts")
    p.add_argument("--findings", help="with round: a short key for each problem, comma-separated")
    p.add_argument("--false-claim", action="store_true", help="with round: the Drafter's note claimed what is not so")
    p.add_argument("--outside-area", action="store_true", help="with round: it says it tried to edit outside its area")
    p.add_argument("--cannot", action="store_true", help="with round: it says it cannot do the job")
    p.add_argument("--from", dest="source", help="with draft: the local branch the worktree is cut from")
    p.add_argument("--result", choices=["started", "refused"], help="with start-result")
    p.add_argument("--turn", choices=list(nest.starts.TURNS), help="with start-result: what began the turn")
    p.add_argument("--remote-control", action="store_true", help="with start-result: Remote Control was on")
    p.add_argument("--working", help="with stalled: the working sessions' ids, comma-separated, or none")
    p.add_argument("--role", choices=["conductor", "lead", "drafter"], help="with title")
    p.add_argument("--jobs", dest="jobs_file", help="with lead-brief and add-jobs: the jobs, a JSON file")
    p.add_argument("--number", type=int, default=1, help="with title: which Drafter with this activity")
    p.add_argument("--try", dest="attempt", type=int, default=1, help="with title: which try")
    p.add_argument("--moved-up", action="store_true", help="with title: moved up to Sonnet")
    p.add_argument("--context-percent", type=float, help="with next: how full the Lead's context is; with hand-over: the Drafter's")
    p.add_argument("--context-window", type=int,
                   help="with --context-percent: the model's context window in tokens, to count against the role's "
                        "auto-compact number")
    p.add_argument("--files", help="with explain: ignored files that were read, comma-separated")
    p.add_argument("--timeout", type=int, default=nest.CHECK_TIMEOUT, help="with check: seconds for the command")
    p = sub.add_parser("release", help="one pull request per release: settings, title, body, check, tag (nothing is "
                                       "pushed or merged)")
    p.add_argument("action", choices=["settings", "title", "body", "check", "tag"])
    p.add_argument("--version", help="the release's version, as 1.2.3")
    p.add_argument("--words", help="with title and tag: the release in a few words")
    p.add_argument("--item", action="append", default=[], help="with body: a ticket not built yet (repeat)")
    p.add_argument("--shipped", action="append", default=[], help="with body: a ticket shipped (repeat)")
    p.add_argument("--subject", help="with check: one commit subject")
    p.add_argument("--from", dest="since", help="with check: every commit from this branch to HEAD")
    p.add_argument("--commit", help="with tag: the merge commit")
    p = sub.add_parser("verify", help="run a conduct routine's checks in one call")
    p.add_argument("--routine", required=True)
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--timeout", type=int, default=120, help="seconds for each command")
    p = sub.add_parser("info", help="the app's addresses (used by /orchestra:info)")
    p.add_argument("--desktop", help="this computer's address, from the running server")
    sub.add_parser("phone-addresses", help="the phone's addresses alone, as JSON, without the code")
    p = sub.add_parser("servers", help="write the desktop app's servers list, .claude/launch.json")
    p.add_argument("--adopt", action="store_true", help="also replace hand-made entries of the same names")
    p.add_argument("--refresh", action="store_true", help="only update a list that already has Orchestra's entries")
    p = sub.add_parser("statusbar", help="JSON for the status line (used by the mod)")
    p.add_argument("--session", required=True)
    p.add_argument("--since", type=float, default=0.0, help="session start, seconds since the epoch")
    sub.add_parser("mobile", help="JSON for the button on the iPhone (used by the mod)")
    p = sub.add_parser("model-for", help="JSON: the model an agent is to run on (used by the mod)")
    p.add_argument("--agent", required=True, help="<plugin>:<name>")
    p.add_argument("--model", help="the model the call itself asked for")
    p = sub.add_parser("slot", help="hold a slot of the resource gate for a job outside the hook (used by /foundry:run qa)")
    p.add_argument("action", choices=["acquire", "release"])
    p.add_argument("--class", dest="cls", help="with acquire: simulator, xcodebuild, ...")
    p.add_argument("--owner", help="with acquire: who holds it")
    p.add_argument("--pid", type=int, help="with acquire: the process whose end frees it")
    p.add_argument("--wait", type=float, default=0.0, help="with acquire: seconds to wait for a slot")
    p.add_argument("--id", help="with release: the lease")
    p = sub.add_parser("models", help="look for new models, show what was found, or approve, dismiss or undo one")
    p.add_argument("action", choices=["check", "status", "approve", "dismiss", "undo"])
    p.add_argument("family", nargs="?", help="with approve, dismiss and undo: haiku, sonnet, opus or fable")
    p.add_argument("model_id", nargs="?", help="with approve and dismiss: the proposed model's id")
    p.add_argument("--scheduled", action="store_true",
                   help="with check: only when models.check_weekly is on and the last check is over a week old")
    p = sub.add_parser("probe", help="TEMPORARY: the phone probe's log (used by the mod); --read prints its last 40 lines")
    p.add_argument("--line", help="a line to append, with a timestamp")
    p.add_argument("--read", action="store_true", help="print the log's last 40 lines")
    p = sub.add_parser("playbook-start", help="open a playbook run (used by /foundry:run port)")
    p.add_argument("--session", required=True)
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p = sub.add_parser("implement-start", aliases=["build-start"], help="open an implementation run: a change in place (used by /foundry:implement)")
    p.add_argument("--session", required=True)  # the implementation's own options (--rules, ...) are read by playbook.py
    p = sub.add_parser("run-start", help="open a run of a persona's stage pack (used by /orchestra:run)")
    p.add_argument("--session", required=True)
    p = sub.add_parser("playbook-next", help="the next step of this session's playbook run (after a background agent)")
    p.add_argument("--session", required=True)
    p.add_argument("--stopped", action="store_true",
                   help="the stage agent was stopped or killed, not finished: give the stage back")
    p = sub.add_parser("implement-runner", aliases=["build-runner"], help="the detached runner of a one-turn implementation (started by implement-start)")
    p.add_argument("--session", required=True)
    p.add_argument("--run", required=True)
    p = sub.add_parser("implement-wait", aliases=["build-wait"], help="wait for this session's one-turn implementation; prints the report when it ends")
    p.add_argument("--session", required=True)
    p.add_argument("--wait", type=float, help="seconds to wait in this call (default: playbook.check_wait_s)")
    p = sub.add_parser("implement-confirm", help="answer a paused implementation (the step-up to the session's model)")
    p.add_argument("--session", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--yes", action="store_true", help="step up")
    g.add_argument("--no", action="store_true", help="end the run before the step-up")
    p = sub.add_parser("flow-start", help="check and start a flow routine in the background (used by /orchestra:conduct)")
    p.add_argument("--session", required=True)
    p.add_argument("routine")
    p.add_argument("--input", action="append", default=[], metavar="NAME=VALUE", help="a value for a {name} the flow uses")
    p.add_argument("--root", help="the repository the flow works in (default: the project folder)")
    p = sub.add_parser("flow-run", help="the detached process of a flow run (started by flow-start)")
    p.add_argument("--run", required=True)
    p = sub.add_parser("flow-wait", help="wait for a flow run; prints its report, or its question")
    p.add_argument("--run", required=True)
    p.add_argument("--wait", type=float, help="seconds to wait in this call (default: playbook.check_wait_s)")
    p = sub.add_parser("flow-resume", help="answer a paused flow, or take up one that failed or stopped")
    p.add_argument("--run", required=True)
    p.add_argument("--answer", help="the answer to the flow's question (required when it is paused)")
    p = sub.add_parser("flow-stop", help="stop a running flow")
    p.add_argument("--run", required=True)
    p = sub.add_parser("flow-report", help="the report of a flow run")
    p.add_argument("--run", required=True)
    p = sub.add_parser("playbook-report", help="the final report of this session's latest playbook run")
    p.add_argument("--session", required=True)
    p = sub.add_parser("pack-start", help="check and start a job pack run: prints {\"run_id\"}")
    p.add_argument("--pack", required=True, help="<plugin>:<job>")
    p.add_argument("--input", required=True, help="a JSON file the pack's scripts get as `input`")
    p.add_argument("--session", help="the calling session, if any")
    p.add_argument("--model", help="the caller's model, for agents that inherit")
    p.add_argument("--max-usd", help="the run's dollar cap (else the pack's max_usd, playbook.max_usd, "
                                     "gates.budget.cap_usd); no agent starts once it is spent")
    p = sub.add_parser("pack-run", help="the detached process of a job pack run (started by pack-start)")
    p.add_argument("--run", required=True)
    p = sub.add_parser("pack-wait", help="wait for a job pack run; prints its result object")
    p.add_argument("--run", required=True)
    p.add_argument("--wait", type=float, default=packs.WAIT_S, help="seconds to wait in this call")
    p = sub.add_parser("pack-stop", help="stop a job pack run (its finally runs with status stopped); prints its "
                                         "result object")
    p.add_argument("--run", required=True)
    p.add_argument("--wait", type=float, default=packs.STOP_WAIT_S, help="seconds to wait for the run to end")

    p = sub.add_parser("flavor", help="the user's flavor: how they like work done (list, add, edit, rm, suggest, "
                                      "accept, dismiss, preview, import-memory)")
    p.add_argument("action", choices=["list", "add", "edit", "rm", "suggest", "accept", "dismiss", "preview",
                                      "import-memory"])
    p.add_argument("--root", help="with import-memory: the Claude folder to read memory from (default ~/.claude)")
    p.add_argument("id", nargs="?", help="an entry id (edit, rm) or suggestion id (accept, dismiss)")
    p.add_argument("--category")
    p.add_argument("--text")
    p.add_argument("--strength", choices=flavor.STRENGTHS)
    p.add_argument("--overrides", help="with add and --project: the global entry id this replaces")
    p.add_argument("--evidence", help="a short note, never code or file contents")
    p.add_argument("--project", dest="here", action="store_true", help="this project's flavor, not the global one")
    p.add_argument("--json", action="store_true", help="with list and preview: JSON instead of text")

    p = sub.add_parser("autonomous", help="Autonomous Mode of this project: status, plan, on, off, tick, untick, limit, "
                                          "choice add|list|read, release [show|start], stop|resume|stopped, "
                                          "aside add|list|clear, waiting, report")
    p.add_argument("action", choices=autonomous.ACTIONS)
    p.add_argument("value", nargs="?", help=f"tick and untick: a stop ({', '.join(autonomous.STOPS)}); limit: dollars; "
                                            "choice: add or list; release: show (the default) or start")
    p.add_argument("--name", help="with release start: what the release is called")
    p.add_argument("--file", help="with choice add: a JSON file with chosen, others, why and ticket")
    p.add_argument("--stops", help="with on and plan: the ticked stops, comma separated, or none (default: all four)")
    p.add_argument("--limit", help="with on and plan: whole dollars a release (default 50)")

    p = sub.add_parser("claude-page", help="the look-only page of Orchestra for the Claude app: build --out <file>")
    p.add_argument("action", choices=["build"])
    p.add_argument("--out", required=True, help="the HTML file to write")

    p = sub.add_parser("app-data", help="runs, routines and rules files as JSON, for a persona's app")
    p.add_argument("what", choices=("runs", "run", "library", "default", "check", "save"))
    p.add_argument("--project-key", help="runs of one project only")
    p.add_argument("--project-dir", help="the folder whose .claude/orchestra files are included")
    p.add_argument("--session")
    p.add_argument("--run")
    p.add_argument("--kind")
    p.add_argument("--name", help="with default: the implementation routine to make the default, '' for none")
    p.add_argument("--input", help="the draft, a JSON file {name, text}")

    args, extra = parser.parse_known_args(argv)
    if args.command in ("implement-start", "build-start", "run-start"):
        args.rest = extra
    elif extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    if args.data and not os.environ.get("CLAUDE_PLUGIN_DATA"):  # where ledger.load_rates looks for found models
        os.environ["CLAUDE_PLUGIN_DATA"] = str(Path(args.data).expanduser())
    handlers = {"status": cmd_status, "cost": cmd_cost, "record": cmd_record, "compare": cmd_compare,
                "playbook-start": cmd_playbook_start, "implement-start": cmd_build_start, "build-start": cmd_build_start,
                "run-start": cmd_run_start,
                "playbook-report": cmd_playbook_report,
                "implement-runner": cmd_build_runner, "build-runner": cmd_build_runner,
                "implement-wait": cmd_build_wait, "implement-confirm": cmd_build_confirm, "build-wait": cmd_build_wait,
                "pack-start": cmd_pack_start, "pack-run": cmd_pack_run, "pack-wait": cmd_pack_wait,
                "pack-stop": cmd_pack_stop, "flow-start": cmd_flow_start, "flow-run": cmd_flow_run,
                "flow-wait": cmd_flow_wait, "flow-resume": cmd_flow_resume, "flow-stop": cmd_flow_stop,
                "flow-report": cmd_flow_report,
                "playbook-next": cmd_playbook_next, "tune": cmd_tune, "why": cmd_why,
                "app-data": cmd_app_data, "statusbar": cmd_statusbar, "mobile": cmd_mobile, "probe": cmd_probe, "conduct": cmd_conduct, "routines": cmd_routines, "verify": cmd_verify, "info": cmd_info, "phone-addresses": cmd_phone_addresses, "settings": cmd_settings, "servers": cmd_servers,
                "flavor": cmd_flavor, "model-for": cmd_model_for, "models": cmd_models, "slot": cmd_slot,
                "drafter": cmd_drafter, "nest": cmd_nest, "release": cmd_release, "autonomous": cmd_autonomous, "claude-page": cmd_claude_page}
    try:
        return handlers[args.command](args)
    except (cfg.SettingsError, ledger.LedgerError, models.ModelError) as exc:
        print(f"orchestra: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
