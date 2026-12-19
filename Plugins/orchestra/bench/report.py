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
PARTS = [("Tiered agents only", "port-regex-partial-tiered-only"), ("Digest only", "port-regex-partial-digest-only"),
         ("Gatekeeper only", "port-regex-partial-gatekeeper-only")]


def usd(x) -> str:
    return f"${Decimal(x):.2f}"


def tokens(r: dict) -> int:
    return sum(r["tokens_by_kind"].values())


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
        rs = runs.load_runs(data, task)
        off = [r for r in rs if r["orchestra"] == "off"]
        on = [r for r in rs if r["orchestra"] == "on"]
        c = runs.compare(rs)
        if c["difference"] is None:
            print(f"| {size} ({task}) | {arm_cell(off)} | {arm_cell(on)} | not enough runs | |")
            continue
        pct = c["difference"] / c["off"]["mean"] * 100
        checks = f"off {sum(r['check'] == 'pass' for r in off)}/{len(off)}, on {sum(r['check'] == 'pass' for r in on)}/{len(on)}"
        print(f"| {size} ({task}) | {arm_cell(off)} | {arm_cell(on)} | {'+' if pct > 0 else ''}{pct:.0f}% ({verdict(c)}) | {checks} |")

    print()
    print("| Long task, one part at a time | Runs | Check | Cost |")
    print("| --- | --- | --- | --- |")
    for name, task in PARTS + [("All together (playbook)", "port-regex-partial")]:
        rs = runs.load_runs(data, task)
        if task == "port-regex-partial":
            rs = [r for r in rs if r["orchestra"] == "on"]
        print(f"| {name} | {len(rs)} | {', '.join(r['check'] for r in rs) or '-'} | {cell(rs)} |")

    print()
    print("| Run | Task | Orchestra | Cost | Tokens (all kinds) | Of which cache reads | Output tokens | Record |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for _, task in SIZES + PARTS:
        for r in runs.load_runs(data, task):
            t = r["tokens_by_kind"]
            print(f"| {r['session_id'][:8]} | {task} | {r['orchestra']} | {usd(r['total_usd'])} | {tokens(r):,} | "
                  f"{t['cache_read']:,} | {t['output']:,} | runs/{task}/ |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
