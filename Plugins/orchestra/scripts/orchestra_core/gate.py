"""Gatekeeper (Task 04): the read gate and the output filter. Plain rules only, no model calls.

What a hook can do here was established by experiment against Claude Code 2.1.289 (see NOTES.md):
- PostToolUse can replace the Bash tool's output (`updatedToolOutput`), but only for a command
  that exited 0. A command that exits non-zero fires PostToolUseFailure instead, whose output
  cannot be replaced, so failing runs always reach the model in full with their real exit code.
- Rewriting a command into a wrapper is checked against the user's permission rules as rewritten,
  and every wrapper shape that keeps the real exit code needs a rule broad enough to let any
  command through. So no wrapper is used.
"""

from __future__ import annotations

import re
import shlex
import time
from pathlib import Path

BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".ipynb"}

# ------------------------------------------------------------------ read gate


def read_gate_reason(*, size: int, ranged: bool, edited: bool, marked: bool, already_gated: bool,
                     reads_so_far: int, quiet_start: int, threshold: int, suffix: str) -> str | None:
    """Why the gate lets this read through, or None when it should stop it once.

    Returns 'small' for the common case (not logged), any other string is a logged decline.
    """
    if size < threshold:
        return "small"
    if suffix.lower() in BINARY_SUFFIXES:
        return "not_text"
    if ranged:
        return "line_range"
    if edited:
        return "edited"
    if marked:
        return "read_directly"
    if already_gated:
        return "second_attempt"
    if reads_so_far < quiet_start:
        return "quiet_start"
    return None


def gate_message(rel: str, size: int, lines: int, digest_ok: bool) -> str:
    kb = size / 1000
    msg = (f"Orchestra read gate: {rel} is {kb:,.0f} KB ({lines:,} lines). Reading it whole puts all of it in "
           f"context for the rest of the session. ")
    if digest_ok:
        msg += ("If you need one fact from it, ask the orchestra:orchestra-digest agent with a two-line prompt "
                "'FILE: <path>' and 'QUESTION: <one specific question>'. ")
    msg += ("If you know where to look, Grep for it or Read with offset and limit. "
            "If you really need the whole file, read it again: the gate stops each file only once.")
    return msg


# ------------------------------------------------------------------ output filter

_SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _words(segment: str) -> list[str]:
    try:
        words = shlex.split(segment)
    except ValueError:
        words = segment.split()
    while words and (_ENV_ASSIGN.match(words[0]) or words[0] in ("time", "env", "nice", "command")):
        words.pop(0)
    if words and "/" in words[0]:
        words[0] = Path(words[0]).name  # /usr/bin/make -> make
    return words


def noisy_prefix(command: str, prefixes: list[str]) -> str | None:
    """The configured prefix that one of the command's segments starts with, word for word, or None."""
    wanted = [(p, p.split()) for p in prefixes if p.split()]
    for segment in _SEGMENT_SPLIT.split(command or ""):
        words = _words(segment)
        for p, pw in wanted:
            if words[: len(pw)] == pw:
                return p
    return None


def command_kind(command: str) -> str:
    """The first word (two for 'npm run' style tools) of a command's first part: what tune would add to the list."""
    words = _words(_SEGMENT_SPLIT.split(command or "")[0])
    if not words:
        return ""
    if len(words) > 1 and words[0] in ("npm", "yarn", "pnpm", "cargo", "go", "swift", "dotnet", "cmake") :
        return " ".join(words[:2])
    return words[0]


# Lines that report a failure count, per tool. The numbers are copied from the log, never estimated.
_COUNT_LINES = [
    re.compile(r"^\s*\d+% tests passed, \d+ tests? failed out of \d+"),            # ctest
    re.compile(r"^=+ .*\b(failed|passed|error|errors)\b.* in [\d.]+s.*=+$"),        # pytest
    re.compile(r"^Tests:\s+.*\b(failed|passed)\b"),                                 # jest
    re.compile(r"^test result: (ok|FAILED)\. \d+ passed; \d+ failed"),              # cargo
    re.compile(r"^(ok|FAIL)\s+\S+\s+[\d.]+s"),                                      # go
    re.compile(r"^Executed \d+ tests?, with \d+ failures?"),                        # XCTest
    re.compile(r"Test run with \d+ tests? .*(passed|failed)"),                       # swift-testing
    re.compile(r"^ninja: build stopped"),                                           # ninja
    re.compile(r"^\[(\d+)/\1\] "),                                                   # ninja/cmake: last step reached
    re.compile(r"^BUILD (SUCCESSFUL|FAILED)"),                                      # gradle
    re.compile(r"^\*\* (BUILD|TEST) (SUCCEEDED|FAILED) \*\*"),                       # xcodebuild
]

# Names of failing tests or targets.
_FAIL_NAMES = [
    re.compile(r"^\s*\d+ - (\S+) \((Failed|SEGFAULT|Subprocess aborted|Exception|Timeout|Not Run|"
               r"Child aborted|ILLEGAL|BUS|OTHER_FAULT|\*\*\*Exception)"),        # ctest summary list
    re.compile(r"^FAILED (\S+::\S+)"),                                              # pytest short summary
    re.compile(r"^ERROR (\S+::\S+|\S+\.py)"),                                       # pytest collection errors
    re.compile(r"^\s*[✕×]\s+(.+?)(?:\s+\(\d+ ?ms\))?$"),                            # jest
    re.compile(r"^---- (\S+) stdout ----"),                                         # cargo
    re.compile(r"^\s*--- FAIL: (\S+)"),                                             # go
    re.compile(r"Test Case '-\[(\S+ \S+)\]' failed"),                               # XCTest
    re.compile(r"^✘ Test (.+?) (?:failed|recorded an issue)"),                     # swift-testing
    re.compile(r"^FAILED: (?:\[code=\d+\] )?(\S+)"),                                 # ninja target
    re.compile(r'^\s*File "[^"]*\.py", line \d+ in (test\w*)$'),                       # Python crash (faulthandler)
]

_ERROR_LINE = re.compile(r"(\berror\b\s*[:\[]|\bfatal (python )?error\b|^Traceback|\bpanicked at\b|\bSegmentation fault\b|"
                         r"\*\*\*Exception|\bundefined reference\b|\bAssertion .* failed)", re.IGNORECASE)
_WARNING_LINE = re.compile(r"\bwarning\s*:", re.IGNORECASE)

MAX_ERROR_LINES = 30
TAIL_LINES = 12


def summarize(text: str) -> dict:
    """Plain-rule summary of a command's output. Every value is copied or counted from the text."""
    lines = text.splitlines()
    counts, names, errors = [], [], []
    warnings = 0
    for line in lines:
        s = line.rstrip()
        if any(p.search(s) for p in _COUNT_LINES):
            counts.append(s.strip())
        for p in _FAIL_NAMES:
            m = p.search(s)
            if m and m.group(1) not in names:
                names.append(m.group(1))
                break
        if _ERROR_LINE.search(s) and len(errors) < MAX_ERROR_LINES:
            errors.append(s.strip()[:300])
        if _WARNING_LINE.search(s):
            warnings += 1
    return {
        "lines": len(lines),
        "count_lines": counts[-5:],
        "failing": names,
        "errors": errors,
        "warnings": warnings,
        "tail": [line[:300] for line in lines[-TAIL_LINES:]],
        "recognised": bool(counts or names or errors),
    }


def format_summary(command_prefix: str, exit_code: int, s: dict, log_path: str) -> str:
    out = [f"Orchestra output filter: {s['lines']:,} lines from this '{command_prefix}' command were replaced "
           f"by this summary. Exit code {exit_code} (from the run). Full output: {log_path}"]
    if s["count_lines"]:
        out.append("Result lines from the log:")
        out += [f"  {c}" for c in s["count_lines"]]
    if s["failing"]:
        out.append(f"Failing ({len(s['failing'])}): " + ", ".join(s["failing"]))
    if s["errors"]:
        out.append(f"Error lines ({len(s['errors'])}{'+' if len(s['errors']) == MAX_ERROR_LINES else ''}):")
        out += [f"  {e}" for e in s["errors"]]
    if s["warnings"]:
        out.append(f"Warning lines: {s['warnings']} (see the full log).")
    if not s["recognised"]:
        out.append("No result, failure or error lines were recognised; read the full log if the tail is not enough.")
    out.append(f"Last {len(s['tail'])} lines:")
    out += [f"  {t}" for t in s["tail"]]
    return "\n".join(out)


def save_log(data_dir: Path, session_id: str, tool_use_id: str, stdout: str, stderr: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", session_id or "unknown")[:36]
    folder = data_dir / "logs" / safe
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    path = folder / f"{stamp}-{re.sub(r'[^A-Za-z0-9_-]', '-', tool_use_id)[-12:]}.log"
    body = stdout if not stderr else f"{stdout}\n----- stderr -----\n{stderr}"
    path.write_text(body)
    return path


def trim_logs(data_dir: Path, max_mb: float) -> int:
    """Drop the oldest saved logs once their total passes max_mb. Returns how many were removed."""
    root = data_dir / "logs"
    if not root.is_dir():
        return 0
    files = sorted((p for p in root.rglob("*.log")), key=lambda p: p.stat().st_mtime)
    total = sum(p.stat().st_size for p in files)
    removed = 0
    while files and total > max_mb * 1_000_000:
        p = files.pop(0)
        total -= p.stat().st_size
        p.unlink(missing_ok=True)
        removed += 1
    return removed
