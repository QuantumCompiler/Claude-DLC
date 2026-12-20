#!/usr/bin/env python3
"""Print the Task 08 tables from the ledger's run records. Every figure here is read from those records.

Usage: python3 bench/report.py [--data <data folder>]
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import runs  # noqa: E402

SIZES = [("Long", "port-regex-partial"), ("Medium", "llama-size-suffix"), ("Short", "short-weight-notation")]
CACHE = [("1-hour cache (today)", "implement-weight-notation"), ("5-minute cache", "implement-weight-notation-5m")]
PARTS = [("Tiered agents only", "port-regex-partial-tiered-only"), ("Digest only", "port-regex-partial-digest-only"),
         ("Gatekeeper only", "port-regex-partial-gatekeeper-only")]


def usd(x) -> str:
    return f"${Decimal(x):.2f}"


def tokens(r: dict) -> int:
    return sum((r.get("tokens_by_kind") or {}).values())


def is_failed_zero(r: dict) -> bool:
    """A run that failed and cost nothing: the session never started (the records stay on disk, out of the figures)."""
    return r["check"] == "fail" and Decimal(r["total_usd"]) == 0


def split_failed(rs: list[dict]) -> tuple[list[dict], list[dict]]:
    """(runs that count, failed $0 runs left out)."""
    return [r for r in rs if not is_failed_zero(r)], [r for r in rs if is_failed_zero(r)]


def left_out(n: int) -> str:
    return f" (+{n} failed $0 left out)" if n else ""


def cell(rs: list[dict]) -> str:
    return " / ".join(usd(r["total_usd"]) for r in rs) or "none"


def arm_cell(rs: list[dict]) -> str:
    """One arm: mean, min-max and the number of runs."""
    st = runs.summarize(rs)
    if st is None:
        return "none"
    return f"{usd(st['mean'])} ({usd(st['min'])}-{usd(st['max'])}, {st['n']} runs)"


def verdict(c: dict) -> str:
    """'within spread' when the arms' ranges overlap, 'beyond spread' when they do not."""
    return {True: "within spread", False: "beyond spread", None: "one run each"}[c["within_spread"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(Path.home() / ".claude/plugins/data/orchestra-orchestra-local"))
    data = Path(ap.parse_args().data)

    print("| Task | Orchestra off: mean (min-max, runs) | Orchestra on: mean (min-max, runs) | Difference (means) | Check passed, both ways |")
    print("| --- | --- | --- | --- | --- |")
    for size, task in SIZES:
        rs, dropped = split_failed(runs.load_runs(data, task))
        off = [r for r in rs if r["orchestra"] == "off"]
        on = [r for r in rs if r["orchestra"] == "on"]
        c = runs.compare(rs)
        gone = left_out(len(dropped))
        if c["difference"] is None:
            print(f"| {size} ({task}) | {arm_cell(off)} | {arm_cell(on)}{gone} | not enough runs | |")
            continue
        pct = c["difference"] / c["off"]["mean"] * 100
        checks = f"off {sum(r['check'] == 'pass' for r in off)}/{len(off)}, on {sum(r['check'] == 'pass' for r in on)}/{len(on)}"
        print(f"| {size} ({task}) | {arm_cell(off)} | {arm_cell(on)}{gone} | {'+' if pct > 0 else ''}{pct:.0f}% ({verdict(c)}) | {checks} |")

    print()
    print("| Long task, one part at a time | Runs | Check | Cost |")
    print("| --- | --- | --- | --- |")
    for name, task in PARTS + [("All together (playbook)", "port-regex-partial")]:
        rs, dropped = split_failed(runs.load_runs(data, task))
        if task == "port-regex-partial":
            rs = [r for r in rs if r["orchestra"] == "on"]
        print(f"| {name} | {len(rs)}{left_out(len(dropped))} | {', '.join(r['check'] for r in rs) or '-'} | {cell(rs)} |")

    print()
    print("| Cache TTL on headless stages (/foundry:implement) | Runs | Check passed | Cost: mean (min-max, runs) |")
    print("| --- | --- | --- | --- |")
    arms = []
    for name, task in CACHE:
        rs = split_failed(runs.load_runs(data, task))[0]
        arms.append(rs)
        print(f"| {name} | {len(rs)} | {sum(r['check'] == 'pass' for r in rs)}/{len(rs)} | {arm_cell(rs)} |")
    a, b = (runs.summarize(rs) for rs in arms)
    if a and b:
        pct = (b["mean"] - a["mean"]) / a["mean"] * 100
        print()
        print(f"5-minute against 1-hour: {'+' if pct > 0 else ''}{pct:.0f}% on the means; "
              + ("within spread (the ranges overlap)." if not (b["max"] < a["min"] or a["max"] < b["min"])
                 else "beyond spread (the ranges do not overlap)."))

    print()
    print("| Run | Task | Orchestra | Cost | Tokens (all kinds) | Of which cache reads | Output tokens | Record |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for _, task in SIZES + PARTS:
        for r in split_failed(runs.load_runs(data, task))[0]:
            t = {"cache_read": 0, "output": 0, **(r.get("tokens_by_kind") or {})}
            print(f"| {r['session_id'][:8]} | {task} | {r['orchestra']} | {usd(r['total_usd'])} | {tokens(r):,} | "
                  f"{t['cache_read']:,} | {t['output']:,} | runs/{task}/ |")

    print()
    print(prefix_table(data))
    return 0


def prefix_rows(r: dict):
    """(label, first-call record, whole cost) per stage: from the headless stages' record when it has one, else
    (older records) per agent."""
    stages = (r.get("playbook") or {}).get("headless_first_calls")
    if stages:
        for stage, f in stages.items():
            yield f"stage {stage}", f, f["usd"]
        return
    for agent, a in (r.get("by_agent") or {}).items():
        if a.get("first_call"):
            yield agent, a["first_call"], a["usd"]


def prefix_table(data: Path) -> str:
    """Per stage (or agent, in older records) in each run record: harness overhead next to the whole cost."""
    lines = ["| Run | Task | Stage / agent | First call: 5m write / 1h write / read | Harness overhead | Working + overhead cost | Overhead share |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for _, task in SIZES + PARTS + CACHE:
        for r in split_failed(runs.load_runs(data, task))[0]:
            for label, f, total in prefix_rows(r):
                oh, tot = Decimal(f["overhead_usd"]), Decimal(total)
                share = f"{oh / tot * 100:.0f}%" if tot else "-"
                lines.append(f"| {r['session_id'][:8]} | {task} | {label} | {f['cache_write_5m']:,} / "
                             f"{f['cache_write_1h']:,} / {f['cache_read']:,} | {usd(oh)} | {usd(tot)} | {share} |")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
