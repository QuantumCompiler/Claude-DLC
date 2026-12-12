#!/usr/bin/env python3
"""Status line command: prints the session's running cost from Orchestra's ledger.

Claude Code pipes a JSON object to a status line command on stdin; this uses its
`transcript_path`. Plugins cannot supply a status line, so the user adds it to
their own settings (see README.md). Local arithmetic only: no model call.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra_core import ledger  # noqa: E402


def main() -> int:
    try:
        info = json.load(sys.stdin)
        transcript = Path(info["transcript_path"])
        if not transcript.is_file():
            print("orchestra: no transcript yet")
            return 0
        b = ledger.cost_of_calls(ledger.session_calls(transcript), ledger.load_rates())
        agents = len(b.by_agent) - 1
        extra = f" · {agents} sub-agent{'s' if agents != 1 else ''}" if agents > 0 else ""
        print(f"orchestra {ledger.usd(b.total)}{extra}")
    except (ledger.LedgerError, KeyError, json.JSONDecodeError) as exc:
        print(f"orchestra: cost unknown ({exc})"[:120])
    return 0


if __name__ == "__main__":
    sys.exit(main())
