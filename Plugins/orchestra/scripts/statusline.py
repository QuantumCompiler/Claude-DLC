#!/usr/bin/env python3
"""Status line command: prints the session's running cost from Orchestra's ledger.

Claude Code pipes a JSON object to a status line command on stdin; this uses its
`transcript_path`. Plugins cannot supply a status line, so the user adds it to
their own settings (see README.md). Local arithmetic only: no model call.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pycheck  # noqa: E402

if __name__ == "__main__" and pycheck.too_old():
    print(f"Orchestra: needs Python 3.11+, found {pycheck.found()}")
    sys.exit(0)

from orchestra_core import ledger  # noqa: E402

PLAN_LIMITS_NAME = "plan-limits.json"


def save_plan_limits(info, data_dir: Path | None = None) -> None:
    """Record the subscriber's limits Claude Code puts in the status line's input (`rate_limits`), for the app.

    Keeps a window only if present. Written atomically in the data folder (CLAUDE_PLUGIN_DATA); with no data
    folder nothing is written. Never raises: the status line must still print."""
    try:
        if data_dir is None:
            given = os.environ.get("CLAUDE_PLUGIN_DATA")
            if not given:
                return
            data_dir = Path(given).expanduser()
        limits = info.get("rate_limits")
        if not isinstance(limits, dict):
            return
        snap: dict = {"captured_at": time.time()}
        for name in ("five_hour", "seven_day"):
            w = limits.get(name)
            if isinstance(w, dict) and "used_percentage" in w and "resets_at" in w:
                snap[name] = {"used_percentage": w["used_percentage"], "resets_at": w["resets_at"]}
        if len(snap) == 1:
            return
        data_dir.mkdir(parents=True, exist_ok=True)
        tmp = data_dir / (PLAN_LIMITS_NAME + ".tmp")
        tmp.write_text(json.dumps(snap))
        os.replace(tmp, data_dir / PLAN_LIMITS_NAME)
    except Exception:  # noqa: BLE001  the status line must never fail on this
        pass


def main() -> int:
    try:
        info = json.load(sys.stdin)
        save_plan_limits(info)
        transcript = Path(info["transcript_path"])
        if not transcript.is_file():
            print("orchestra: no transcript yet")
            return 0
        b = ledger.cost_of_calls(ledger.session_calls(transcript), ledger.load_rates())
        agents = len(b.by_agent) - 1
        extra = f" · {agents} sub-agent{'s' if agents != 1 else ''}" if agents > 0 else ""
        mark = " est." if b.estimated_calls else ""
        print(f"orchestra {ledger.usd(b.total)}{mark}{extra}")
    except (ledger.LedgerError, KeyError, json.JSONDecodeError) as exc:
        print(f"orchestra: cost unknown ({exc})"[:120])
    return 0


if __name__ == "__main__":
    sys.exit(main())
