"""The staged playbook (Task 05): inventory -> brief -> draft -> check -> review -> fix, then report.

The main model only dispatches. Each step's instructions come from here, through the hooks (after
an agent returns) or the check script (after a check), so the order is decided by plain code, not by
the model. Prompts for the agents are built by the pre-agent hook from this run's state: the main
model never has to write the brief (output tokens on the strong model are the dearest kind).
"""

from __future__ import annotations

import json
import re
import time
from decimal import Decimal
from pathlib import Path

from . import ledger
from .digest import locked_json

INVENTORY = "orchestra:orchestra-inventory"
DRAFT = "orchestra:orchestra-draft"
DRAFT_STRONG = "orchestra:orchestra-draft-strong"
REVIEW = "orchestra:orchestra-review"
AGENTS = {INVENTORY: "inventory", DRAFT: "draft", DRAFT_STRONG: "step_up", REVIEW: "review"}

STAGES = ["inventory", "brief", "draft", "check", "review", "fix"]  # "fix" includes the final report
SECTION_KEYS = {"job": "job", "inventory": "inventory", "draft": "draft", "review": "review",
                "check": "check", "open questions": "open_questions"}


class PlaybookError(Exception):
    pass


# ------------------------------------------------------------------ rules


def parse_rules(text: str) -> dict:
    """A rules file: '# Title', then '## Job', '## Inventory', '## Draft', '## Review', '## Check'
    (commands, one per line, optionally in a code block) and '## Open questions'."""
    title = ""
    sections: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            name = line[3:].strip().lower()
            current = SECTION_KEYS.get(name)
            if current is None:
                raise PlaybookError(f"Unknown section '## {line[3:].strip()}' in the rules file. "
                                    f"Known: {', '.join('## ' + k.title() for k in SECTION_KEYS)}.")
            sections[current] = []
            continue
        if current:
            sections[current].append(line)
    rules = {k: "\n".join(v).strip() for k, v in sections.items()}
    for need in ("job", "check"):
        if not rules.get(need):
            raise PlaybookError(f"The rules file needs a '## {need.title()}' section.")
    commands = [ln.strip() for ln in rules["check"].splitlines()
                if ln.strip() and not ln.strip().startswith(("```", "#"))]
    if not commands:
        raise PlaybookError("The '## Check' section lists no commands.")
    rules["check_commands"] = commands
    rules["title"] = title or "Playbook job"
    for k in ("inventory", "draft", "review", "open_questions"):
        rules.setdefault(k, "")
    return rules


# ------------------------------------------------------------------ state


def state_file(data_dir: Path, session_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", session_id or "unknown")
    return data_dir / "playbook" / f"{safe}.json"


def load(data_dir: Path, session_id: str) -> dict | None:
    try:
        return json.loads(state_file(data_dir, session_id).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def update(data_dir: Path, session_id: str):
    return locked_json(state_file(data_dir, session_id), None)


def run_dir(data_dir: Path, session_id: str) -> Path:
    d = data_dir / "playbook" / re.sub(r"[^A-Za-z0-9_-]", "-", session_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def parse_args(argv: list[str]) -> tuple[str, str, str]:
    rest, rules = [], None
    i = 0
    while i < len(argv):
        if argv[i] == "--rules" and i + 1 < len(argv):
            rules = argv[i + 1]
            i += 2
            continue
        if argv[i].startswith("--rules="):
            rules = argv[i].split("=", 1)[1]
            i += 1
            continue
        rest.append(argv[i])
        i += 1
    if len(rest) != 2 or not rules:
        raise PlaybookError("Usage: /orchestra:port <source> <target> --rules <file>")
    return rest[0], rest[1], rules


def start(data_dir: Path, session_id: str, project: Path, argv: list[str], settings: dict) -> dict:
    source, target, rules_path = parse_args(argv)
    rp = (project / rules_path).resolve()
    sp = (project / source).resolve()
    if not rp.is_file():
        raise PlaybookError(f"No rules file at {rules_path}.")
    if not sp.exists():
        raise PlaybookError(f"No source at {source}.")
    rules = parse_rules(rp.read_text())
    state = {
        "schema": 1, "session": session_id, "project": str(project), "started": _now(),
        "source": source, "source_abs": str(sp), "target": target, "target_abs": str((project / target).resolve()),
        "rules_path": rules_path, "rules": rules, "max_rounds": settings["playbook.max_fix_rounds"],
        "rounds": 0, "fails_in_row": 0, "stepped_up": False, "reviews": 0, "changed_since_review": False,
        "checks": [], "review_history": [], "rounds_log": [], "opened_originals": [], "max_reviews": settings["playbook.max_reviews"],
        "inventory_path": None, "brief_path": None, "done": False, "outcome": None,
        "next": {"agent": INVENTORY, "mode": "inventory"},
    }
    with update(data_dir, session_id) as box:
        box["data"] = state
    return state


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ------------------------------------------------------------------ instructions


def instruction(state: dict, data_dir: Path) -> str:
    nxt = state["next"]
    if nxt.get("agent"):
        word = {"inventory": "INVENTORY", "draft": "DRAFT", "fix": "FIX", "step_up": "FIX", "review": "REVIEW"}[nxt["mode"]]
        return (f"Orchestra playbook, next step: call the Agent tool with subagent_type \"{nxt['agent']}\" "
                f"and prompt \"{word}\" (one word; Orchestra fills in the brief). Do nothing else in between.")
    if nxt.get("check"):
        return ("Orchestra playbook, next step: run the check with Bash, exactly: "
                f"`{check_command(state, data_dir)}`")
    return ("Orchestra playbook, next step: the run is over (" + (state.get("outcome") or "") + "). "
            "Write a short final report for the user: the files under the target, the last check result, the "
            "review verdict and any open issues listed above. Do not change any file.")


def check_command(state: dict, data_dir: Path) -> str:
    root = Path(__file__).resolve().parents[1]
    return f'python3 "{root / "playbook_check.py"}" "{data_dir}" "{state["session"]}"'


# ------------------------------------------------------------------ transitions


def after_inventory(state: dict, text: str, data_dir: Path) -> None:
    d = run_dir(data_dir, state["session"])
    inv = d / "inventory.md"
    inv.write_text(text)
    state["inventory_path"] = str(inv)
    brief = d / "brief.md"
    brief.write_text(build_brief(state, text))
    state["brief_path"] = str(brief)
    state["next"] = {"agent": DRAFT, "mode": "draft"}


def after_draft(state: dict, mode: str) -> None:
    state["changed_since_review"] = True
    state["next"] = {"check": True}


def after_check(state: dict, ok: bool, code: int, summary: str, log: str) -> None:
    state["checks"].append({"ok": ok, "exit": code, "summary": summary[-4000:], "log": log, "t": _now()})
    if ok:
        state["fails_in_row"] = 0
        if state["changed_since_review"] and state["reviews"] < state.get("max_reviews", 1):
            state["next"] = {"agent": REVIEW, "mode": "review"}
        else:
            _finish(state, "check passed; review limit reached" if state["reviews"] else "check passed")
        return
    state["fails_in_row"] += 1
    if state["rounds"] >= state["max_rounds"]:
        _finish(state, f"check still failing after {state['rounds']} fix rounds")
    elif state["fails_in_row"] >= 2 and not state["stepped_up"]:
        state["next"] = {"agent": DRAFT_STRONG, "mode": "step_up"}
    else:
        state["next"] = {"agent": DRAFT, "mode": "fix"}


def after_review(state: dict, verdict: str, issues: str) -> None:
    state["reviews"] += 1
    state["changed_since_review"] = False
    state["review_history"].append({"verdict": verdict, "issues": issues[:6000], "t": _now()})
    if verdict == "pass":
        _finish(state, "check passed and the reviewer accepted the draft")
    elif state["rounds"] < state["max_rounds"]:
        state["next"] = {"agent": DRAFT, "mode": "fix", "from": "review"}
    else:
        _finish(state, "the reviewer asked for changes but no fix rounds are left")


def begin_round(state: dict, mode: str) -> None:
    if mode in ("fix", "step_up"):
        state["rounds"] += 1
        if mode == "step_up":
            state["stepped_up"] = True
        state["rounds_log"].append({"round": state["rounds"], "mode": mode,
                                    "reason": state["next"].get("from", "check"), "t": _now()})


def _finish(state: dict, outcome: str) -> None:
    state["done"] = True
    state["outcome"] = outcome
    state["finished"] = _now()
    state["next"] = {"report": True}


def break_target(state: dict) -> list[str]:
    """Testing only (setting playbook.test_break_draft): spoil the drafted files so the check fails."""
    broken = []
    t = Path(state["target_abs"])
    files = [t] if t.is_file() else sorted(p for p in t.rglob("*") if p.is_file()) if t.is_dir() else []
    for p in files:
        with open(p, "a") as fh:
            fh.write("\n)( orchestra test: deliberately broken by playbook.test_break_draft\n")
        broken.append(str(p))
    return broken


# ------------------------------------------------------------------ prompts


def build_brief(state: dict, inventory: str) -> str:
    r = state["rules"]
    lines = sum(1 for _ in open(state["source_abs"], errors="replace")) if Path(state["source_abs"]).is_file() else None
    parts = [
        f"# Brief: {r['title']}",
        "## The job", r["job"],
        "## Rules for the draft", r["draft"] or "(none beyond the job)",
        "## Target", f"Write to `{state['target']}` (relative to the project root). Create folders as needed.",
        "## Source",
        f"`{state['source']}`" + (f" ({lines} lines)" if lines else "") + ". You may Read the source only for a "
        "named line range (offset and limit), and only when the inventory is not enough; each such read is recorded.",
        "## Inventory of the source", inventory.strip(),
        "## Open questions", r["open_questions"] or "(none)",
    ]
    return "\n\n".join(parts) + "\n"


def draft_prompt(state: dict, mode: str) -> str:
    brief = Path(state["brief_path"]).read_text()
    if mode == "draft":
        tail = "DRAFT: write the target from the brief above. Reply with the list of files you wrote."
    else:
        tail = f"FIX (round {state['rounds']} of {state['max_rounds']}"
        tail += ", stepped up to the strong model" if mode == "step_up" else ""
        tail += "): the files under the target already exist; change them, do not start over.\n"
        if state["next"].get("from") == "review":
            tail += "The reviewer asked for these changes:\n" + state["review_history"][-1]["issues"]
        else:
            tail += "The check failed. Its summary (exit code and failures copied from the real run):\n"
            tail += state["checks"][-1]["summary"]
        tail += "\nReply with the list of files you changed and one line per fix."
    return brief + "\n---\n\n## This round\n\n" + tail


def target_files(state: dict) -> list[str]:
    t = Path(state["target_abs"])
    if t.is_dir():
        files = sorted(p for p in t.rglob("*") if p.is_file())
    elif t.is_file():  # a single-file target: its folder too, for tests written next to it
        files = sorted(p for p in t.parent.iterdir() if p.is_file())
    else:
        files = []
    out = []
    for p in files:
        if "__pycache__" in p.parts:
            continue
        n = sum(1 for _ in open(p, errors="replace"))
        out.append(f"- `{Path(p).relative_to(state['project'])}` ({n} lines)")
    return out


def review_prompt(state: dict) -> str:
    r = state["rules"]
    inv = Path(state["inventory_path"]).read_text()
    last = state["checks"][-1]["summary"] if state["checks"] else "(no check run)"
    parts = [
        f"# Review: {r['title']}",
        "## The job", r["job"],
        "## What to check", r["review"] or "That the draft does the job, matches the inventory, and the open questions are settled.",
        "## Inventory of the source", inv.strip(),
        "## Open questions", r["open_questions"] or "(none)",
        "## Source", f"`{state['source']}`: open it only for a named line range (offset and limit); each read is recorded.",
        "## Draft files (read these in full)", "\n".join(target_files(state)) or "(none found)",
        "## Last check (from the real run)", last,
    ]
    return "\n\n".join(parts) + "\n\nREVIEW now. Reply in the fixed format from your instructions."


def inventory_prompt(state: dict) -> str:
    r = state["rules"]
    return (f"SOURCE: {state['source']}\n\n## What to list\n\n"
            + (r["inventory"] or "Public functions, types, behaviours and existing tests.")
            + "\n\nINVENTORY now, in the fixed format from your instructions.")


def parse_review(text: str) -> tuple[str, str]:
    m = re.search(r"^\s*VERDICT\s*:\s*(pass|fix)\b", text, re.IGNORECASE | re.MULTILINE)
    verdict = m.group(1).lower() if m else "fix"
    im = re.search(r"^\s*ISSUES\s*:\s*(.*)\Z", text, re.IGNORECASE | re.MULTILINE | re.DOTALL)
    issues = (im.group(1).strip() if im else text.strip()) or "(none)"
    return verdict, issues


# ------------------------------------------------------------------ cost by stage


def stage_costs(data_dir: Path, session_id: str, rates: dict, projects: Path | None = None) -> dict:
    """Split one session's cost into the six stages, from stage markers in the decision log.

    Main-conversation calls belong to the stage of the last tool call they made or followed; sub-agents to the
    stage their Agent call opened. Calls after the run finished (the report) count under 'fix'.
    """
    transcript = ledger.find_transcript(session_id, projects)
    markers, finished = {}, None
    events = data_dir / "events.jsonl"
    if events.is_file():
        for line in events.read_text().splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("session") != session_id or e.get("part") != "playbook":
                continue
            if e.get("action") == "stage" and e.get("tool_use_id"):
                markers[e["tool_use_id"]] = e["stage"]
            if e.get("action") == "finished":
                finished = e["t"]
    out = {s: Decimal(0) for s in STAGES}
    out["before"] = Decimal(0)
    current = "before"
    for call in ledger.read_calls(transcript, "main"):
        for t in call.tool_use_ids:
            if t in markers:
                current = markers[t]
        stage = "fix" if finished and call.timestamp and call.timestamp[:19] >= finished[:19] else current
        out[stage] += sum(ledger.price_call(call, rates).values())
    tool_ids = ledger.agent_tool_use_ids(transcript)
    sub = transcript.with_suffix("") / "subagents"
    for f in sorted(sub.glob("agent-*.jsonl")):
        agent_id = f.stem.removeprefix("agent-")
        label = ledger.agent_label(f.with_suffix(".meta.json"), agent_id)
        stage = markers.get(tool_ids.get(label), "before")
        for call in ledger.read_calls(f, label):
            out[stage] += sum(ledger.price_call(call, rates).values())
    return {k: str(v) for k, v in out.items()}
