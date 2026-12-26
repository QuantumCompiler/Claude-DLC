"""The Plan-limit gate: how Orchestra reacts to the 5-hour and weekly plan percentages the status line writes.

The status line saves `<data>/plan-limits.json` (`five_hour` and `seven_day`: `used_percentage`, `resets_at`, and
`captured_at`). `plan_limit_state` turns that and the settings into a level per window (ok, warn, stop). This module
also holds the notices (one per window and level, deduped in the gate state file), the Agent hook's stop and the
engine's stop before the next stage. There is no model downgrade in this version.

The clock and the snapshot are injected, so tests need neither. Nothing here raises into a caller: `observe`, `take_pending`
and `engine_stop` log an error to hook-errors.log and go on.

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

from . import notices

SNAPSHOT_NAME = "plan-limits.json"
# (the snapshot's window, the settings' prefix, the words used for it)
WINDOWS = (("five_hour", "five_hour", "5-hour window"), ("seven_day", "weekly", "weekly"))
DEFAULT_WARN, DEFAULT_STOP = 80, 95
DEFAULT_STALE_MINUTES = 15
AT_STOP = ("ask", "finish_stage", "stop")
STOPPING_MODES = ("ask", "enforce")  # warn only tells; off does nothing
OPTIONS = ["go ahead", "wait until the window resets", "raise the limit setting", "do not run it"]


def _num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _percent(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 100


def thresholds(settings: dict) -> tuple[dict, list]:
    """({window: (warn, stop)}, problems). A pair that is not whole numbers 1..100 with stop at least warn is
    reported and replaced by the defaults for that pair."""
    out, problems = {}, []
    for window, prefix, _ in WINDOWS:
        warn = settings.get(f"gates.plan_limit.{prefix}_warn", DEFAULT_WARN)
        stop = settings.get(f"gates.plan_limit.{prefix}_stop", DEFAULT_STOP)
        if _percent(warn) and _percent(stop) and stop >= warn:
            out[window] = (warn, stop)
        else:
            problems.append(f"gates.plan_limit.{prefix}_warn and {prefix}_stop ({warn!r}, {stop!r}) must be whole "
                            f"numbers from 1 to 100 with stop at least warn; using {DEFAULT_WARN} and {DEFAULT_STOP}")
            out[window] = (DEFAULT_WARN, DEFAULT_STOP)
    return out, problems


def threshold_problems(settings: dict) -> list:
    return thresholds(settings)[1]


def _stale_seconds(settings: dict) -> float:
    minutes = settings.get("gates.plan_limit.stale_minutes", DEFAULT_STALE_MINUTES)
    if not _num(minutes) or minutes < 0:
        minutes = DEFAULT_STALE_MINUTES
    return minutes * 60


UNKNOWN = (f"Orchestra cannot read the plan-limit reading ({SNAPSHOT_NAME}), so plan use is unknown and the "
           "plan limit is not being checked.")


def _readable(data) -> bool:
    if not isinstance(data, dict):
        return False
    for window, _, _ in WINDOWS:
        value = data.get(window)
        if value is None:
            continue
        if not isinstance(value, dict) or any(value.get(k) is not None and not _num(value.get(k))
                                              for k in ("used_percentage", "resets_at")):
            return False
    return True


def read_snapshot(data_dir) -> dict | None:
    """The status line's last reading, or None. A file that is there and cannot be read is noted as unknown."""
    try:
        data = json.loads((Path(data_dir) / SNAPSHOT_NAME).read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        data = None
    if not _readable(data):
        notices.add("plan-limit-unknown", UNKNOWN)
    return data if isinstance(data, dict) else None


def plan_limit_state(settings: dict, snapshot, now: float) -> dict:
    """{window: {"percent", "level", "resets_at", "stale"}} for each window the snapshot holds.

    No snapshot, or no window in it, gives {} (no decision, never an error). A reading older than
    gates.plan_limit.stale_minutes is stale and its level is ok: it is not used. A window whose resets_at has passed
    is treated as reset (ok)."""
    if not isinstance(snapshot, dict):
        return {}
    limits, _ = thresholds(settings)
    captured = snapshot.get("captured_at")
    stale = not _num(captured) or now - captured > _stale_seconds(settings)
    out = {}
    for window, _, _ in WINDOWS:
        data = snapshot.get(window)
        if not isinstance(data, dict):
            continue
        used, resets = data.get("used_percentage"), data.get("resets_at")
        if not _num(used) or not _num(resets):
            continue
        warn, stop = limits[window]
        if resets <= now:
            level, used = "ok", 0
        elif stale:
            level = "ok"
        else:
            level = "stop" if used >= stop else "warn" if used >= warn else "ok"
        out[window] = {"percent": used, "level": level, "resets_at": resets, "stale": stale}
    return out


def fresh(state: dict) -> bool:
    """Whether any window holds a reading that may be used."""
    return any(not w["stale"] for w in state.values())


def _in(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _percent_text(value) -> str:
    return f"{value:g}%"


def message(state: dict, now: float) -> str:
    """"Plan limit: 5-hour window at 85% (resets in 1h 20m); weekly at 40%." Every window with a reading is named;
    the one(s) that reached a level also carry their reset time."""
    parts = []
    for window, _, name in WINDOWS:
        info = state.get(window)
        if not info or info["stale"]:
            continue
        text = f"{name} at {_percent_text(info['percent'])}"
        if info["level"] != "ok":
            text += f" (resets in {_in(info['resets_at'] - now)})"
        parts.append(text)
    return "Plan limit: " + "; ".join(parts) + "." if parts else ""


def stopping(settings: dict, state: dict) -> list:
    """The windows at the stop level, as (window, name, info)."""
    return [(w, n, state[w]) for w, _, n in WINDOWS if w in state and state[w]["level"] == "stop"]


def reset_text(info: dict, now: float) -> str:
    when = time.strftime("%H:%M", time.localtime(info["resets_at"]))
    return f"resets in {_in(info['resets_at'] - now)}, at {when}"


def stop_reason(settings: dict, state: dict, now: float) -> str | None:
    """Why a new stage may not start, or None. Applies in the ask and enforce modes only."""
    if settings.get("gates.plan_limit.mode", "off") not in STOPPING_MODES:
        return None
    hit = stopping(settings, state)
    if not hit:
        return None
    return "; ".join(f"the {name} is at {_percent_text(info['percent'])} ({reset_text(info, now)})"
                     for _, name, info in hit)


# ------------------------------------------------------------------ notices

def _log_error(data_dir) -> None:
    try:
        with open(Path(data_dir) / "hook-errors.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} plan_limit\n{traceback.format_exc()}\n")
    except OSError:
        pass


def observe(ctx, now: float | None = None, snapshot=None) -> list:
    """Queue one conductor notice each time a window first reaches a warn or stop level for its current resets_at,
    and keep the text for the next UserPromptSubmit. Returns the (window, level) pairs that were new. Never raises."""
    try:
        return _observe(ctx, time.time() if now is None else now, snapshot)
    except Exception:
        _log_error(ctx.data_dir)
        return []


def _observe(ctx, now: float, snapshot) -> list:
    from . import gates

    settings = ctx.settings
    if settings.get("gates.plan_limit.mode", "off") == "off":
        return []
    if snapshot is None:
        snapshot = read_snapshot(ctx.data_dir)
    state = plan_limit_state(settings, snapshot, now)
    crossed = []
    with gates._locked_state(ctx.data_dir) as box:
        seen = box.setdefault("plan_limit", {})
        for window, _, _ in WINDOWS:
            info = state.get(window)
            if not info or info["stale"] or info["level"] == "ok":
                continue
            entry = seen.get(window)
            if not isinstance(entry, dict) or entry.get("resets_at") != info["resets_at"]:
                entry = {"resets_at": info["resets_at"], "levels": []}
            seen[window] = entry
            if info["level"] in entry["levels"]:
                continue
            entry["levels"] = sorted({*entry["levels"], "warn", info["level"]})
            crossed.append((window, info))
        if crossed:
            box["plan_limit_pending"] = message(state, now)
    names = {w: n for w, _, n in WINDOWS}
    for window, info in crossed:
        reason = (f"plan limit: the {names[window]} reached {info['level']} at {_percent_text(info['percent'])} "
                  f"({reset_text(info, now)})")
        decision = gates.Decision("warn", reason, ctx.settings.get("gates.plan_limit.notify", "conductor"), [],
                                  "plan_limit", gates._ident("plan_limit", f"{window} {info['level']} {info['resets_at']}"))
        gates.record(decision, {"tool": "plan_limit", "input": {"command": f"{window} {info['level']}"}}, ctx,
                     {"window": window, "level": info["level"], "percent": info["percent"]})
    return [(w, i["level"]) for w, i in crossed]


def take_pending(data_dir) -> str:
    """The text for the next UserPromptSubmit, once: the session that asks first gets it. "" when there is none.
    Never raises."""
    try:
        from . import gates

        with gates._locked_state(data_dir) as box:
            return str(box.pop("plan_limit_pending", "") or "")
    except Exception:
        _log_error(data_dir)
        return ""


# ------------------------------------------------------------------ the engine

def engine_stop(state: dict, settings: dict, data_dir, now: float | None = None, snapshot=None) -> str | None:
    """The outcome to end an implementation run with before its next stage starts, or None to go on.

    The stage that is running has finished by the time this is asked: it is never cut. `finish_stage` and `stop` end
    the run here; `ask` ends it too, with an outcome that tells the caller to ask the user whether to go on anyway.
    Never raises: an error only logs."""
    try:
        return _engine_stop(state, settings, data_dir, time.time() if now is None else now, snapshot)
    except Exception:
        _log_error(data_dir)
        return None


def _engine_stop(state: dict, settings: dict, data_dir, now: float, snapshot) -> str | None:
    if settings.get("gates.plan_limit.mode", "off") == "off":
        return None
    if snapshot is None:
        snapshot = read_snapshot(data_dir)
        if "plan-limit-unknown" in notices.found:
            print(f"orchestra: {UNKNOWN}", file=sys.stderr)
    reading = plan_limit_state(settings, snapshot, now)
    ctx = SimpleNamespace(settings=settings, data_dir=Path(data_dir), session=state.get("session", ""),
                          project=state.get("project", ""), nested=False)
    observe(ctx, now, snapshot)
    why = stop_reason(settings, reading, now)
    if why is None:
        return None
    at_stop = settings.get("gates.plan_limit.at_stop", "ask")
    if at_stop == "ask":
        reset = min(i["resets_at"] for _, _, i in stopping(settings, reading))
        return (f"plan-limit: {why}. Ask the user whether to continue anyway: raise the gates.plan_limit "
                f"stop setting, or wait until the window resets ({reset_text({'resets_at': reset}, now)}). "
                "This run is finished and a restart is stopped again at once while the limit is still hit, so a yes "
                "only helps after the stop setting is raised or the window resets")
    if at_stop == "finish_stage":
        return f"plan-limit: {why}; the stage that was running finished and no next stage was started"
    return f"plan-limit: {why}; the run stopped before the next stage"
