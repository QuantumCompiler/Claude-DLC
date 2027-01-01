"""The controller (Task 06): proposes threshold changes from what the ledger and the decision log measured.

Arithmetic over records only, no model calls. It proposes; `tune --apply` writes the proposals to the
thresholds file (<data>/settings.json) and keeps the previous file so `tune --undo` puts it back byte for byte.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from . import confirm, ledger, runs
from .digest import AGENT_LABELS

BYTES_PER_TOKEN = Decimal("3.5")  # rough figure for source code; stated with every estimate that uses it
LOSS_SHARE = Decimal(2) / 3       # Digest lost in at least this share of cases -> raise its threshold
WIN_SHARE = Decimal("0.8")        # Digest won in at least this share below the threshold -> lower it
OVERRIDE_SHARE = Decimal(2) / 3   # the read gate was overridden this often -> raise its threshold
LOG_READ_SHARE = Decimal(1) / 2   # summaries were followed by a full-log read this often -> raise the filter's minimum
# Commands whose long output is the content the model asked for (a file, a diff, a search): never proposed as noisy.
VIEWERS = {"cat", "head", "tail", "sed", "awk", "less", "more", "grep", "rg", "find", "ls", "git", "diff", "nl", "wc", "jq"}


def thresholds_file(data_dir: Path) -> Path:
    return data_dir / "settings.json"


def backup_file(data_dir: Path) -> Path:
    return data_dir / "settings.json.before-tune"


def absent_marker(data_dir: Path) -> Path:
    return data_dir / "settings.json.before-tune.absent"


# ------------------------------------------------------------------ evidence


def read_events(data_dir: Path) -> list[dict]:
    p = data_dir / "events.jsonl"
    if not p.is_file():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


class Transcripts:
    """Per-session facts from Claude Code's transcripts, looked up lazily and cached."""

    def __init__(self, projects: Path | None, rates: dict):
        self.projects, self.rates, self._cache = projects, rates, {}

    def facts(self, session: str) -> dict:
        if session in self._cache:
            return self._cache[session]
        facts = {"cwd": None, "main_model": None, "reader_cost": {}, "digest_readers": []}
        try:
            t = ledger.find_transcript(session, self.projects)
        except Exception:
            self._cache[session] = facts
            return facts
        with t.open() as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if facts["cwd"] is None and r.get("cwd"):
                    facts["cwd"] = r["cwd"]
                if r.get("type") == "assistant" and (r.get("message") or {}).get("model", "<synthetic>") != "<synthetic>":
                    facts["main_model"] = r["message"]["model"]
                    break
        ids = ledger.agent_tool_use_ids(t)
        sub = t.with_suffix("") / "subagents"
        for f in sorted(sub.glob("agent-*.jsonl")):
            label = ledger.agent_label(f.with_suffix(".meta.json"), f.stem.removeprefix("agent-"))
            tu = ids.get(label)
            cost = sum((sum(ledger.price_call(c, self.rates).values(), Decimal(0))
                        for c in ledger.read_calls(f, label)), Decimal(0))
            if tu:
                facts["reader_cost"][tu] = cost
            if label.startswith(AGENT_LABELS):
                facts["digest_readers"].append(cost)
        self._cache[session] = facts
        return facts


def write_price(rates: dict, model: str | None) -> Decimal | None:
    if not model:
        return None
    try:
        return ledger.model_rates(rates, model)["cache_write_1h"] / ledger.MILLION
    except ledger.LedgerError:
        return None


def digest_cases(events: list[dict], tx: Transcripts) -> tuple[list[dict], int]:
    """One case per Digest answer whose size and reader cost are on record. Returns (cases, skipped)."""
    reread = {(e["session"], e["file"]) for e in events if e.get("action") == "read_after_digest"}
    cases, skipped = [], 0
    answers_per_session = defaultdict(int)
    for e in events:
        if e.get("part") == "digest" and e.get("action") == "answered":
            answers_per_session[e["session"]] += 1
    for e in events:
        if e.get("part") != "digest" or e.get("action") != "answered":
            continue
        facts = tx.facts(e["session"])
        reader = facts["reader_cost"].get(e.get("tool_use_id"))
        if reader is None and answers_per_session[e["session"]] == 1 and len(facts["digest_readers"]) == 1:
            reader = facts["digest_readers"][0]  # older events carry no tool-call id; one answer, one reader: unambiguous
        price = write_price(tx.rates, facts["main_model"])
        size, lines = e.get("bytes"), e.get("lines")
        if (size is None or lines is None) and facts["cwd"]:
            p = Path(e.get("project") or facts["cwd"]) / e["file"]
            if p.is_file():
                size = size if size is not None else p.stat().st_size
                lines = lines if lines is not None else sum(1 for _ in open(p, errors="replace"))
        if reader is None or price is None or size is None or lines is None:
            skipped += 1
            continue
        direct = Decimal(size) / BYTES_PER_TOKEN * price
        answer = Decimal(e.get("answer_bytes") or 600) / BYTES_PER_TOKEN * price
        lost_to_reread = (e["session"], e["file"]) in reread
        cost = reader + answer + (direct if lost_to_reread else 0)
        cases.append({"file": e["file"], "lines": lines, "bytes": size, "digest": cost, "direct": direct,
                      "won": cost < direct, "reread": lost_to_reread})
    return cases, skipped


# ------------------------------------------------------------------ proposals


def _round_up(n: int, step: int) -> int:
    return int(math.ceil(n / step) * step)


def propose_digest(cases: list[dict], current: int, min_runs: int) -> tuple[dict | None, str]:
    n = len(cases)
    if n < min_runs:
        return None, (f"Digest: {n} answer(s) with size and cost on record; {min_runs} needed (tune.min_runs) "
                      "before proposing a change to its smallest file.")
    # Raise: the largest line count L above the threshold under which Digest lost in most cases.
    best = None
    # A band ends just past a case Digest lost, so it never stretches over the big files where Digest wins.
    for L in sorted({_round_up(c["lines"] + 1, 50) for c in cases if c["lines"] >= current and not c["won"]}):
        under = [c for c in cases if c["lines"] < L and c["lines"] >= current]
        lost = sum(not c["won"] for c in under)
        if len(under) >= min_runs and Decimal(lost) / len(under) >= LOSS_SHARE:
            best = (L, lost, len(under))
    if best:
        L, lost, m = best
        return ({"key": "digest.min_file_lines", "old": current, "new": L,
                 "evidence": f"Files of {current} to {L - 1} lines: Digest cost more than a direct read in {lost} of {m} "
                             f"cases (direct read estimated at {BYTES_PER_TOKEN} bytes per token, written once to the "
                             "main model's cache; a file digested and then read in full counts as a loss)."},
                "")
    # Lower: cases below the threshold (only from deliberate measurements) where Digest kept winning.
    below = sorted((c for c in cases if c["lines"] < current), key=lambda c: c["lines"])
    for i in range(len(below)):
        tail = below[i:]
        won = sum(c["won"] for c in tail)
        if len(tail) >= min_runs and Decimal(won) / len(tail) >= WIN_SHARE:
            L = max(tail[0]["lines"] // 10 * 10, 10)  # round down, so the band includes the smallest winning case
            return ({"key": "digest.min_file_lines", "old": current, "new": L,
                     "evidence": f"Files of {L} to {current - 1} lines (measured with the threshold lowered): Digest "
                                 f"cost less than a direct read in {won} of {len(tail)} cases."}, "")
    won = sum(c["won"] for c in cases)
    return None, (f"Digest: {n} answers on record, cheaper than a direct read in {won}; no size band where it "
                  f"clearly loses (at least {LOSS_SHARE:.0%} of {min_runs}+ cases), so no change.")


def propose_gate(events: list[dict], current: int, min_runs: int) -> tuple[dict | None, str]:
    stops = [e for e in events if e.get("part") == "gate" and e.get("action") == "stopped_read"]
    seconds = {(e["session"], e["file"]) for e in events if e.get("part") == "gate" and e.get("reason") == "second_attempt"}
    n = len(stops)
    if n < min_runs:
        return None, f"Read gate: {n} stopped read(s) on record; {min_runs} needed before proposing a change."
    overridden = [e for e in stops if (e["session"], e["file"]) in seconds]
    if Decimal(len(overridden)) / n >= OVERRIDE_SHARE:
        new = _round_up(max(e["bytes"] for e in overridden) + 1, 10_000)
        return ({"key": "gate.read_min_bytes", "old": current, "new": new,
                 "evidence": f"The read gate stopped {n} reads and the file was read whole anyway in {len(overridden)}: "
                             "each of those stops only added a turn. Raise the threshold above the largest such file."}, "")
    return None, f"Read gate: stopped {n} reads; the file was read whole anyway in {len(overridden)}, so it is kept."


def propose_filter(events: list[dict], settings: dict, min_runs: int) -> tuple[list[dict], list[str]]:
    props, notes = [], []
    summarised = [e for e in events if e.get("part") == "filter" and e.get("action") == "summarised"]
    log_reads = {e["session"] for e in events if e.get("part") == "filter" and e.get("action") == "log_read" and e.get("full")}
    n = len(summarised)
    if n < min_runs:
        notes.append(f"Output filter: {n} summarised output(s) on record; {min_runs} needed before proposing a change.")
    else:
        followed = sum(e["session"] in log_reads for e in summarised)
        if Decimal(followed) / n >= LOG_READ_SHARE:
            cur = settings["filter.min_output_lines"]
            props.append({"key": "filter.min_output_lines", "old": cur, "new": cur * 2,
                          "evidence": f"After {followed} of {n} summaries the full log was read anyway in the same session: "
                                      "the summary did not save that read. Summarise only longer output."})
        else:
            notes.append(f"Output filter: {n} summaries; the full log was read afterwards in {followed}, so it is kept.")
    kinds = defaultdict(list)
    for e in events:
        if (e.get("part") == "filter" and e.get("action") == "long_unlisted" and e.get("command")
                and e["command"].split()[0] not in VIEWERS):
            kinds[e["command"]].append(e["lines"])
    listed = list(settings["filter.noisy_commands"])
    add = [k for k, v in sorted(kinds.items()) if len(v) >= min_runs and k not in listed]
    if add:
        props.append({"key": "filter.noisy_commands", "old": listed, "new": listed + add,
                      "evidence": "; ".join(f"'{k}' printed {settings['filter.min_output_lines']}+ lines "
                                            f"{len(kinds[k])} times (median {sorted(kinds[k])[len(kinds[k]) // 2]:,} lines)"
                                            for k in add)})
    elif kinds:
        notes.append("Output filter: long output from unlisted commands so far: " + ", ".join(
            f"'{k}' x{len(v)}" for k, v in sorted(kinds.items())) + f" (each needs {min_runs} before it is proposed).")
    return props, notes


def run_notes(data_dir: Path) -> list[str]:
    notes = []
    root = data_dir / "runs"
    if not root.is_dir():
        return notes
    for task_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if not runs.TASK_RE.match(task_dir.name):
            continue
        rs, _ = runs.read_runs(data_dir, task_dir.name)
        c = runs.compare(rs)
        if c["difference"] is None:
            continue
        verdict = ("within the spread: not a finding" if c["within_spread"] else
                   "only one run each way: not a finding yet" if c["within_spread"] is None else "a measured difference")
        notes.append(f"Runs of '{task_dir.name}': on {ledger.usd(c['on']['mean'])} ({c['on']['n']} runs) vs off "
                     f"{ledger.usd(c['off']['mean'])} ({c['off']['n']}): {verdict}.")
    return notes


def tune(data_dir: Path, settings: dict, rates: dict, projects: Path | None = None) -> dict:
    events = read_events(data_dir)
    min_runs = settings["tune.min_runs"]
    tx = Transcripts(projects, rates)
    proposals, notes = [], []
    cases, skipped = digest_cases(events, tx)
    p, note = propose_digest(cases, settings["digest.min_file_lines"], min_runs)
    proposals += [p] if p else []
    notes += [note] if note else []
    if skipped:
        notes.append(f"Digest: {skipped} older answer(s) skipped: no size or reader cost on record.")
    p, note = propose_gate(events, settings["gate.read_min_bytes"], min_runs)
    proposals += [p] if p else []
    notes += [note] if note else []
    fp, fn = propose_filter(events, settings, min_runs)
    proposals += fp
    notes += fn
    notes.append("Quiet start (gate.quiet_start_reads): no rule yet; it needs sessions where the gate stopped a read "
                 "early and the stop did not pay, which the log cannot tell apart yet.")
    notes += run_notes(data_dir)
    return {"proposals": proposals, "notes": notes, "digest_cases": len(cases)}


# ------------------------------------------------------------------ apply / undo


def apply(data_dir: Path, proposals: list[dict]) -> Path:
    tf, bf, absent = thresholds_file(data_dir), backup_file(data_dir), absent_marker(data_dir)
    read = {}

    def values():
        # the backup is the very read the new file is made from
        read["was"] = tf.read_bytes() if tf.is_file() else None
        now = json.loads(read["was"]) if read["was"] is not None else {}
        return {**now, **{p["key"]: p["new"] for p in proposals}}

    confirm.replace(data_dir, None, tf, values)
    original = read["was"]
    # the previous file is kept only once the change is in, so a refused one leaves the last undo as it was
    if original is None:
        bf.unlink(missing_ok=True)
        absent.write_text("settings.json did not exist before tune --apply\n")
    else:
        bf.write_bytes(original)
        absent.unlink(missing_ok=True)
    return tf


def undo(data_dir: Path) -> str:
    tf, bf, absent = thresholds_file(data_dir), backup_file(data_dir), absent_marker(data_dir)
    if bf.is_file():
        confirm.replace(data_dir, None, tf, bf.read_bytes)
        bf.unlink()
        return f"Restored {tf} as it was before the last tune --apply."
    if absent.is_file():
        confirm.replace(data_dir, None, tf, lambda: None)
        absent.unlink()
        return f"Removed {tf}: it did not exist before the last tune --apply."
    return "Nothing to undo: no tune --apply on record."
