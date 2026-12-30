"""What the mod's button shows on the iPhone: the phone's address, the latest runs and what the sessions cost.

Local files only: no model call. Never the sign-in code, and no token in an address.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import phone, views
from . import settings as cfg

LAST = 3


def _phone(data_dir: Path) -> dict:
    cfg.load(data_dir, None)  # a broken settings file is an error here, not "off"
    on, port = phone.wanted(data_dir)
    names = phone.names() if on else []
    away = phone.anywhere_url(data_dir, port) if on else ""
    addresses = [f"http://{name}:{port}" for name in names] + ([away] if away else [])
    return {"on": bool(on), "port": int(port or 0), "addresses": addresses}


def _runs(data_dir: Path) -> dict:
    rows = views.list_runs(data_dir)
    return {"running": sum(1 for r in rows if r["result"] == "unfinished"),
            "last": [{"title": r["title"], "result": r["result"], "started": r["started"]} for r in rows[:LAST]]}


def _cost(data_dir: Path) -> dict:
    total, estimated = Decimal(0), 0
    for row in views.costs(data_dir)["sessions"]:
        try:
            total += Decimal(str(row["total_usd"]))
        except (KeyError, InvalidOperation):  # a session the ledger could not price
            continue
        estimated += row.get("estimated_calls", 0)
    return {"usd": float(total), **({"estimated_calls": estimated} if estimated else {})}


def summary(data_dir: Path) -> dict:
    """The JSON `orchestra.py mobile` prints. A part that cannot be read keeps its empty value and sets `error`."""
    out = {"phone": {"on": False, "port": 0, "addresses": []}, "runs": {"running": 0, "last": []},
           "cost": {"usd": 0.0}, "error": None}
    for part, read in (("phone", _phone), ("runs", _runs), ("cost", _cost)):
        try:
            out[part] = read(data_dir)
        except Exception as exc:  # the band must say why, never go blank
            out["error"] = out["error"] or f"{type(exc).__name__}: {exc}"
    return out
