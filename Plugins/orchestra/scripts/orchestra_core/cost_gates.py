"""The cost gates: Budget, Escalation and Fix-round.

The limits themselves belong to the run (playbook.max_usd, playbook.confirm_step_up, playbook.max_fix_rounds and the
budget stop and step-up pause in playbook.py). These gates only add conductor notices, a few settings and an "ask what
to do" outcome. Mode `warn` queues notices and changes nothing else; mode `off` does nothing; modes `ask` and
`enforce` also tighten or explain a limit.

Scope in this version: Budget is the run only (no session or day budget, no model downgrade). Escalation is the one
step-up to the session's model (the engine steps up at most once); `effort_cap`, `strong_models` and per-stage effort
are not built.

A notice is queued once per run and level: the keys it has used are kept in the run state under `cost_notices`.

Nothing here raises into a run: an error goes to hook-errors.log and the run goes on exactly as without the gate.

Standard library only. No model calls.
"""

from __future__ import annotations

import time
import sys
import traceback
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

DEFAULT_WARN_AT = [70, 90]
ASK_BUDGET = "ask the user whether to raise the budget (playbook.max_usd / --max-usd) and rerun"
ASK_ROUNDS = ("ask the user whether to allow more rounds (raise playbook.max_fix_rounds or "
              "gates.fix_round.max_rounds) and rerun")
STOPPING = ("ask", "enforce")  # warn only tells; off does nothing


def _log_error(data_dir, note: str = "") -> None:
    try:
        with open(Path(data_dir) / "hook-errors.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} cost_gates {note}\n"
                    f"{traceback.format_exc() if not note else ''}\n")
    except OSError:
        pass


def _mode(settings, gate: str) -> str:
    if not isinstance(settings, dict):
        return "off"
    return settings.get(f"gates.{gate}.mode", "off")


def warn_levels(settings: dict, data_dir=None) -> list[int]:
    """The `gates.budget.warn_at` percents: whole numbers 1..99, ascending. A bad list is reported (hook-errors.log)
    and the default is used."""
    raw = settings.get("gates.budget.warn_at", DEFAULT_WARN_AT)
    try:
        levels = [int(str(v).strip()) for v in raw]
        if levels and all(1 <= v <= 99 for v in levels) and all(a < b for a, b in zip(levels, levels[1:])):
            return levels
    except (TypeError, ValueError):
        pass
    if data_dir is not None:
        _log_error(data_dir, f"gates.budget.warn_at {raw!r} must be whole percents from 1 to 99, ascending; "
                             f"using {DEFAULT_WARN_AT}")
    return list(DEFAULT_WARN_AT)


def start_limits(state: dict, settings: dict | None, data_dir=".") -> None:
    """Called when a run starts, once the run's own limits are set. Never raises.
    - Budget: `cap_usd` becomes the run's budget only when the run has none of its own (modes ask and enforce; in
      warn mode the run state is left alone and `warn_cap` gives the notices their budget).
    - Fix-round: in modes ask and enforce `max_rounds` can only tighten the run's limit, and `at_limit` ask is
      remembered for the outcome."""
    try:
        if not isinstance(settings, dict):
            return
        mode = _mode(settings, "budget")
        cap = settings.get("gates.budget.cap_usd", 0)
        if mode in STOPPING and isinstance(cap, int) and not isinstance(cap, bool) and cap > 0 \
                and not state.get("max_usd"):
            state["max_usd"] = str(Decimal(cap))
        if _mode(settings, "fix_round") in STOPPING:
            most = settings.get("gates.fix_round.max_rounds", 0)
            if isinstance(most, int) and not isinstance(most, bool) and most > 0:
                state["max_rounds"] = min(state["max_rounds"], most)
            if settings.get("gates.fix_round.at_limit", "step_up") == "ask":
                state["fix_round_ask"] = True
    except Exception:
        _log_error(data_dir)


def _notice(state: dict, settings: dict, data_dir, gate: str, key: str, reason: str) -> None:
    seen = state.setdefault("cost_notices", [])
    if key in seen:
        return
    seen.append(key)
    from . import gates
    ctx = SimpleNamespace(settings=settings, data_dir=Path(data_dir), session=state.get("session", ""),
                          project=state.get("project", ""), nested=False)
    decision = gates.Decision("warn", reason, settings.get(f"gates.{gate}.notify", "conductor"), [], gate, "")
    gates.record(decision, {"tool": "playbook", "input": {"command": f"{gate} notice for the run"}}, ctx,
                 {"run": state.get("run_id", ""), "level": key})


def _money(value: Decimal) -> str:
    from . import ledger
    return ledger.usd(value)


def warn_cap(state: dict, settings: dict | None) -> int | None:
    """In warn mode a `cap_usd` is not made the run's budget (the run must not change); when the run has no budget of
    its own this gives the cap the notices read, else None. Never raises."""
    try:
        cap = settings.get("gates.budget.cap_usd", 0) if isinstance(settings, dict) else 0
        if (_mode(settings, "budget") == "warn" and not state.get("max_usd")
                and isinstance(cap, int) and not isinstance(cap, bool) and cap > 0):
            return cap
    except Exception as exc:
        _log_error(state.get("data_dir", "."), f"warn_cap: {type(exc).__name__}")
        print(f"orchestra: the budget cap could not be read ({type(exc).__name__}: {str(exc)[:200]}), so this run "
              "gives no budget notices", file=sys.stderr)
    return None


def budget_after(state: dict, settings: dict | None, data_dir, stopped: bool, budget=None, spent=None) -> None:
    """After the runner priced the run: queue a notice for each `warn_at` percent the spend has reached, and one when
    the budget is reached. When U4's budget stop ended the run (`stopped`), in modes ask and enforce with `at_cap`
    ask the outcome says to ask the user about the budget. `budget` and `spent` are given for a warn-mode `cap_usd`
    (the run has no budget of its own and its state is not written). Never raises."""
    try:
        if _mode(settings, "budget") == "off":
            return
        if state.get("max_usd"):
            budget, spent = state.get("max_usd"), state.get("spent_usd")
        if not budget or spent is None:
            return
        cap, used = Decimal(budget), Decimal(spent)
        if cap <= 0:
            return
        for level in warn_levels(settings, data_dir):
            if used * 100 >= level * cap:
                _notice(state, settings, data_dir, "budget", f"budget:{level}",
                        f"the run has spent {_money(used)} of its {_money(cap)} budget ({level}% reached); "
                        f"{_money(max(cap - used, Decimal(0)))} left")
        if used >= cap:
            _notice(state, settings, data_dir, "budget", "budget:100",
                    f"the run has spent {_money(used)} of its {_money(cap)} budget; 0 left")
            if stopped and _mode(settings, "budget") in STOPPING and settings.get("gates.budget.at_cap", "ask") == "ask":
                state["outcome"] = f"{state['outcome']}; {ASK_BUDGET}"
    except Exception:
        _log_error(data_dir)


def before_stage(state: dict, settings: dict | None, data_dir, mode: str) -> None:
    """Before a fix or step-up stage starts: the Fix-round notice for the last round and the Escalation notice for
    the step-up. Never raises."""
    try:
        if mode not in ("fix", "step_up") or not isinstance(settings, dict):
            return
        n, most = state["rounds"] + 1, state["max_rounds"]
        if _mode(settings, "fix_round") != "off" and n == most:
            _notice(state, settings, data_dir, "fix_round", f"fix_round:last:{n}",
                    f"fix round {n} of {most}, the last one")
        if _mode(settings, "escalation") != "off" and mode == "step_up":
            _notice(state, settings, data_dir, "escalation", "escalation:step_up",
                    f"stage stepped up to the session's model for fix round {n}")
    except Exception:
        _log_error(data_dir)


def rounds_used_up(state: dict, settings: dict | None, data_dir) -> None:
    """When the run has ended because its fix rounds are used up: one notice. Never raises."""
    try:
        outcome = state.get("outcome") or ""
        if "check still failing after" not in outcome and "no fix rounds are left" not in outcome:
            return
        if _mode(settings, "fix_round") == "off":
            return
        _notice(state, settings, data_dir, "fix_round", f"fix_round:used:{state.get('rounds', 0)}",
                f"the fix rounds are used up: {state.get('rounds', 0)} of {state.get('max_rounds')}")
    except Exception:
        _log_error(data_dir)


def ask_rounds_text(state: dict) -> str:
    """What to add to a "no fix rounds are left" outcome (Fix-round at_limit ask)."""
    return f"; {ASK_ROUNDS}" if state.get("fix_round_ask") else ""


def escalation_check(state: dict, settings: dict | None, data_dir) -> str | None:
    """Before the step-up to the session's model (modes ask and enforce only). Returns the outcome to end the run
    with when the step-up is not allowed; with `ask_above` step_up it turns on the run's `confirm_step_up` and
    returns None. Never raises."""
    try:
        if state.get("done") or (state.get("next") or {}).get("mode") != "step_up":
            return None
        if _mode(settings, "escalation") not in STOPPING:
            return None
        if not settings.get("gates.escalation.allow_step_up", True) or settings.get("gates.escalation.max_step_ups", 1) < 1:
            return ("escalation: the run needs the step-up to the session's model for fix round "
                    f"{state['rounds'] + 1} and gates.escalation does not allow it; the run ended before it. To allow it, "
                    "turn on gates.escalation.allow_step_up (and set gates.escalation.max_step_ups to 1), then rerun")
        if settings.get("gates.escalation.ask_above", "never") == "step_up":
            state["confirm_step_up"] = True
        return None
    except Exception:
        _log_error(data_dir)
        return None
