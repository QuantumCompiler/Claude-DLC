#!/usr/bin/env python3
"""Count each plugin's always-loaded text and fail above a per-plugin budget.

Usage: python3 .claude/orchestra/checks/check_context_budget.py [--budget TOKENS] [--top N] [--root DIR]

Always-loaded text is what every session pays before the user types anything:
- each skill's name and description (skills/*/SKILL.md front matter);
- each agent's name and description (agents/*.md);
- each command's name and description (commands/*.md);
- text injected at SessionStart. Orchestra's is the Flavor digest, capped by `flavor.max_chars` in its
  config/settings.default.json (counted at the cap, so an ESTIMATE of the worst case: the real digest is shorter
  and gate notices are added only when a gate speaks). Other plugins inject nothing at SessionStart.

A "plugin" is each folder under Plugins/; each folder under Skills/ holding a SKILL.md counts as its own unit.
Tokens are estimated as bytes / 3.5. Budget: --budget, else $CONTEXT_BUDGET_TOKENS, else the config file
.claude/orchestra/context-budget.json ("default_tokens", and "plugins": {name: tokens} for an agreed override),
else 600. Standard library only. Exits 1 and lists the plugins over budget with their top contributors.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

BYTES_PER_TOKEN = 3.5
DEFAULT_BUDGET = 600
CONFIG = ".claude/orchestra/context-budget.json"


def front_matter(path: Path) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    out: dict[str, str] = {}
    for line in (m.group(1).splitlines() if m else []):
        km = re.match(r"([A-Za-z][\w-]*):\s*(.*)$", line)
        if km:
            out[km.group(1)] = km.group(2).strip().strip("\"'")
    return out


def entry(kind: str, path: Path, fallback: str) -> tuple[str, int]:
    fm = front_matter(path)
    name = fm.get("name", fallback)
    return f"{kind} {name}", len(f"- {name}: {fm.get('description', '')}".encode("utf-8"))


def session_start(plugin: Path) -> list[tuple[str, int]]:
    cfg = plugin / "config" / "settings.default.json"
    if not cfg.is_file():
        return []
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        settings = data.get("settings", data)
        if settings["flavor.enabled"]["default"]:
            return [("SessionStart flavor digest (estimate: cap flavor.max_chars)", int(settings["flavor.max_chars"]["default"]))]
    except (KeyError, ValueError, TypeError, AttributeError):
        pass
    return []


def measure(unit: Path, is_skill_folder: bool) -> list[tuple[str, int]]:
    items: list[tuple[str, int]] = []
    if is_skill_folder:
        return [entry("skill", unit / "SKILL.md", unit.name)]
    for p in sorted((unit / "skills").glob("*/SKILL.md")):
        items.append(entry("skill", p, p.parent.name))
    for p in sorted((unit / "agents").glob("*.md")):
        items.append(entry("agent", p, p.stem))
    for p in sorted((unit / "commands").glob("*.md")):
        items.append(entry("command", p, p.stem))
    return items + session_start(unit)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--budget", type=float)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--root", default=".")
    a = ap.parse_args()
    root = Path(a.root)
    cfg_path = root / CONFIG
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
    default = a.budget or float(os.environ.get("CONTEXT_BUDGET_TOKENS", 0)) or float(cfg.get("default_tokens", DEFAULT_BUDGET))
    overrides = {} if a.budget else cfg.get("plugins", {})

    units = [(d, False) for d in sorted((root / "Plugins").glob("*")) if d.is_dir()]
    units += [(d, True) for d in sorted((root / "Skills").glob("*")) if (d / "SKILL.md").is_file()]
    over = 0
    for unit, is_skill in units:
        items = measure(unit, is_skill)
        total = sum(b for _, b in items) / BYTES_PER_TOKEN
        budget = float(overrides.get(unit.name, default))
        bad = total > budget
        over += bad
        print(f"{'OVER' if bad else 'ok  '} {unit.name}: {total:.0f} tokens of {budget:.0f}")
        if bad:
            for label, b in sorted(items, key=lambda i: -i[1])[: a.top]:
                print(f"       {b / BYTES_PER_TOKEN:5.0f}  {label}")
    print(f"{len(units)} unit(s) checked: " + ("ALL WITHIN BUDGET" if not over else f"{over} over budget"))
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
