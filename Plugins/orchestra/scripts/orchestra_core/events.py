"""Orchestra's decision log (<data>/events.jsonl), summarised per session for run records."""

from __future__ import annotations

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from .digest import AGENT_LABELS
from .ledger import Breakdown, agent_tool_use_ids, find_transcript


def session_events(data_dir: Path, session_id: str) -> list[dict]:
    path = data_dir / "events.jsonl"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("session") == session_id:
            out.append(e)
    return out


def digest_summary(data_dir: Path, session_id: str, breakdown: Breakdown) -> dict:
    """What Digest did in a session and what it cost, with digested-then-read-anyway counted against it."""
    events = session_events(data_dir, session_id)
    actions = Counter(f"{e.get('part')}.{e.get('action')}" for e in events)
    reread = {e["file"] for e in events if e.get("action") == "read_after_digest"}
    calls_by_tool = {e.get("tool_use_id"): e.get("file") for e in events
                     if e.get("action") in ("answered", "bad_answer") and e.get("tool_use_id")}
    try:
        tool_ids = agent_tool_use_ids(find_transcript(session_id))
    except Exception:
        tool_ids = {}
    digest_cost = Decimal(0)
    wasted = Decimal(0)
    for agent, v in breakdown.by_agent.items():
        if not agent.startswith(AGENT_LABELS):
            continue
        digest_cost += v["cost"]
        if calls_by_tool.get(tool_ids.get(agent)) in reread:
            wasted += v["cost"]
    return {
        "events": dict(sorted(actions.items())),
        "digest_reader_usd": str(digest_cost),
        "digested_then_read_in_full": sorted(reread),
        "digest_wasted_usd": str(wasted),
    }
