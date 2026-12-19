"""Run records: one small JSON file per measured run, and the on/off comparison.

A run record holds the task name, whether Orchestra was on, start and end,
the cost breakdown and the acceptance-check result. Never prompt text or
file contents.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .ledger import Breakdown, LedgerError

TASK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
CHECKS = ("pass", "fail")


def runs_dir(data_dir: Path) -> Path:
    return data_dir / "runs"


def check_task(task: str) -> str:
    if not TASK_RE.match(task):
        raise LedgerError(
            f"task name {task!r} must be 1-64 letters, digits, '.', '_' or '-', starting with a letter or digit"
        )
    return task


def save_run(
    data_dir: Path,
    task: str,
    check: str,
    enabled: bool,
    session_id: str,
    breakdown: Breakdown,
    rates: dict,
    kind: str = "session",
    extra: dict | None = None,
) -> Path:
    check_task(task)
    if check not in CHECKS:
        raise LedgerError(f"check result must be pass or fail, not {check!r}")
    record = {
        "schema": 1,
        "task": task,
        "kind": kind,
        "orchestra": "on" if enabled else "off",
        "check": check,
        "session_id": session_id,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rates_read_on": str(rates["read_on"]),
        **breakdown.as_dict(),
    }
    if extra:
        record.update(extra)
    folder = runs_dir(data_dir) / task
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = folder / f"{stamp}-{record['orchestra']}-{session_id[:8]}.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path


def load_runs(data_dir: Path, task: str) -> list[dict]:
    check_task(task)
    folder = runs_dir(data_dir) / task
    runs = []
    for path in sorted(folder.glob("*.json")):
        try:
            run = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            raise LedgerError(f"damaged run record {path}: {exc}") from exc
        run["_path"] = str(path)
        runs.append(run)
    return runs


def is_measured(run) -> bool:
    if not isinstance(run, dict) or run.get("orchestra") not in ("on", "off") or run.get("check") not in CHECKS:
        return False
    cost = run.get("total_usd")
    if isinstance(cost, bool) or not isinstance(cost, (int, float, str)):
        return False
    try:
        return Decimal(cost).is_finite()
    except (ArithmeticError, ValueError):
        return False


def read_runs(data_dir: Path, task: str) -> tuple[list[dict], list[str]]:
    """The measured runs of a task folder, and the names of files that look like a run record but are not whole.
    Other JSON files (a playbook run's input.json and state.json) are not run records and are passed over."""
    check_task(task)
    folder = runs_dir(data_dir) / task
    measured, unfit = [], []
    for path in sorted(folder.glob("*.json")):
        try:
            run = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise LedgerError(f"damaged run record {path}: {exc}") from exc
        if is_measured(run):
            run["_path"] = str(path)
            measured.append(run)
        elif isinstance(run, dict) and "orchestra" in run:
            unfit.append(path.name)
    return measured, unfit


def summarize(runs: list[dict]) -> dict | None:
    if not runs:
        return None
    costs = [Decimal(r["total_usd"]) for r in runs]
    return {
        "n": len(runs),
        "mean": sum(costs) / len(costs),
        "min": min(costs),
        "max": max(costs),
        "passed": sum(1 for r in runs if r["check"] == "pass"),
    }


def ranges_overlap(a: dict, b: dict) -> bool:
    """True when the two arms' min..max ranges overlap: the difference cannot be told from run-to-run spread."""
    return a["min"] <= b["max"] and b["min"] <= a["max"]


def compare(runs: list[dict]) -> dict:
    off = summarize([r for r in runs if r["orchestra"] == "off"])
    on = summarize([r for r in runs if r["orchestra"] == "on"])
    result = {"off": off, "on": on, "difference": None, "percent": None, "within_spread": None}
    if off and on:
        diff = on["mean"] - off["mean"]
        result["difference"] = diff
        result["percent"] = (diff / off["mean"] * 100) if off["mean"] else None
        result["within_spread"] = ranges_overlap(off, on) if (off["n"] > 1 or on["n"] > 1) else None
    return result
