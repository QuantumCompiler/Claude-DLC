"""The MR gate's facts: is this Bash command a merge, and what is true about the pull request now.

`classify` reads the command text only (no subprocess), so a command that is not a merge costs nothing. `decide`
gathers the facts best effort (CI state through `gh`, open Critical findings from Foundry's review store, read only)
and never raises. Every subprocess call goes through an injectable `run(args, cwd, timeout) -> stdout | None`, so
tests need no network.

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from pathlib import Path

TIMEOUT_S = 8  # one budget for every call that gathers facts: the hook that runs this has a 10 s limit
CI_WAIT_S = 60  # how long an empty check list is re-checked when the repository has workflows (hook limit: 90 s)
CI_POLL_S = 5
DEFAULT_BRANCHES = ["main", "master"]
SESSION = "session_after_checks"
FOUNDRY_DATA_GLOB = "foundry*"  # under ~/.claude/plugins/data: Foundry's default is foundry-foundry-local
MAX_RUNS_READ = 300

_QUICK = re.compile(r"\b(?:gh|glab|git)\b")
_SPLIT = re.compile(r"&&|\|\||[;|\n]")
_ENV_WORD = re.compile(r"[A-Za-z_]\w*=")
_PREFIX_WORDS = {"sudo", "command", "exec", "time", "env", "nohup"}
_PR_URL = re.compile(r"/(?:pull|merge_requests)/(\d+)")
_API_MERGE = re.compile(r"/(?:pulls|merge_requests)/(\d+)/merge\b")


def _tokens(text: str) -> list[str]:
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


def _number(words: list[str]) -> str | None:
    for w in words:
        if w.isdigit():
            return w
        found = _PR_URL.search(w)
        if found:
            return found.group(1)
    return None


def _push_target(rest: list[str], branches: list[str], current_branch) -> str | None:
    """The default branch a `git push` (its arguments after `push`) updates, else None."""
    flags = [a for a in rest if a.startswith("-")]
    words = [a for a in rest if not a.startswith("-")]
    specs = words[1:]  # the first word is the remote
    if "--all" in flags or "--mirror" in flags:
        return branches[0] if branches else None
    for spec in specs:
        spec = spec.lstrip("+")
        dst = spec.split(":", 1)[1] if ":" in spec else spec
        dst = dst.removeprefix("refs/heads/")
        if dst == "HEAD" and current_branch is not None:
            dst = current_branch() or ""
        if dst in branches:
            return dst
    if not specs and current_branch is not None:
        now = current_branch()
        if now in branches:
            return now
    return None


def _segment(text: str, branches: list[str], current_branch) -> dict | None:
    t = _tokens(text)
    while t and (_ENV_WORD.match(t[0]) or t[0] in _PREFIX_WORDS):
        t = t[1:]
    if not t:
        return None
    prog, args = Path(t[0]).name, t[1:]
    words = [a for a in args if not a.startswith("-")]
    if prog in ("gh", "glab"):
        noun = "pr" if prog == "gh" else "mr"
        if words[:2] == [noun, "merge"]:
            n = _number(words[2:])
            return {"tool": prog, "what": f"{prog} {noun} merge", "number": n,
                    "target": f"{'PR' if prog == 'gh' else 'MR'} #{n}" if n else "the current branch's pull request"}
        if words[:1] == ["api"]:
            for w in words[1:]:
                found = _API_MERGE.search(w)
                if found:
                    n = found.group(1)
                    return {"tool": prog, "what": f"{prog} api merge", "number": n, "target": f"#{n}"}
        return None
    if prog == "git":
        at = next((i for i, a in enumerate(args[:4]) if a == "push"), None)
        if at is None:
            return None
        dst = _push_target(args[at + 1:], branches, current_branch)
        if dst:
            return {"tool": "git", "what": f"git push to {dst}", "number": None, "target": f"branch {dst}"}
    return None


def classify(command: str, branches: list[str] | None = None, current_branch=None) -> dict | None:
    """What kind of merge this command is ({tool, what, number, target}), or None when it is not one.
    `current_branch` is called only for a push that names no branch."""
    if not command or not _QUICK.search(command) or not re.search(r"merge|push", command):
        return None
    branches = list(branches or DEFAULT_BRANCHES)
    for part in _SPLIT.split(command):
        found = _segment(part, branches, current_branch)
        if found:
            return found
    return None


def effective_who(settings: dict, sources: dict | None = None) -> str:
    """`gates.mr.who`, with conduct.merge_without_asking as its alias while the user has not set `who`.
    A project file's alias is ignored: a checkout may not give a session the right to merge."""
    sources = sources or {}
    who = settings.get("gates.mr.who", "user")
    given = sources.get("gates.mr.who")
    unset = given == "default" if given is not None else who == "user"
    alias = sources.get("conduct.merge_without_asking", "default")
    if unset and settings.get("conduct.merge_without_asking") and not str(alias).startswith("project"):
        return SESSION
    return who


# ------------------------------------------------------------------ running things

def run_command(args: list[str], cwd, timeout: float) -> str | None:
    """Standard output of a command, or None when it cannot run or times out. A nonzero exit still gives its
    output (`gh pr checks` exits 8 while checks are pending)."""
    try:
        done = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return done.stdout


class _Budget:
    def __init__(self, run, cwd, total: float = TIMEOUT_S):
        self.run, self.cwd = run or run_command, cwd
        self.end = time.monotonic() + total

    def __call__(self, args: list[str]) -> str | None:
        left = self.end - time.monotonic()
        if left <= 0:
            return None
        try:
            return self.run(args, self.cwd, min(TIMEOUT_S, left))
        except Exception:
            return None


def git_branch(cwd, run=None) -> str | None:
    out = _Budget(run, cwd)(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    return out.strip() if out and out.strip() else None


# ------------------------------------------------------------------ CI

_PASS, _FAIL, _WAIT = "pass", "fail", "pending"


def _word_bucket(word: str) -> str:
    w = str(word or "").upper()
    if w in {"SUCCESS", "PASS", "NEUTRAL", "SKIPPED", "SKIPPING"}:
        return _PASS
    if w in {"FAILURE", "FAIL", "ERROR", "TIMED_OUT", "CANCELLED", "CANCEL", "ACTION_REQUIRED", "STARTUP_FAILURE"}:
        return _FAIL
    return _WAIT


def _verdict(items: list[tuple[str, str]]) -> tuple[str, str] | None:
    """[(name, bucket)] -> (green | red | pending, detail); None when there are no checks."""
    if not items:
        return None
    bad = [n for n, b in items if b == _FAIL]
    if bad:
        return "red", f"{len(bad)} failing: {', '.join(bad[:5])}"
    waiting = [n for n, b in items if b == _WAIT]
    if waiting:
        return "pending", f"{len(waiting)} still running: {', '.join(waiting[:5])}"
    return "green", f"{len(items)} checks passed"


def _from_checks(out: str | None) -> tuple[str, str] | None:
    try:
        data = json.loads(out or "")
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    items = []
    for e in data:
        if isinstance(e, dict):
            items.append((str(e.get("name") or "check"), _word_bucket(e.get("bucket") or e.get("state"))))
    return _verdict(items)


def _from_rollup(out: str | None) -> tuple[str, str] | None:
    try:
        data = json.loads(out or "")
    except ValueError:
        return None
    rollup = data.get("statusCheckRollup") if isinstance(data, dict) else None
    if not isinstance(rollup, list):
        return None
    if not rollup:  # gh answered, and the pull request has no checks at all: no CI is configured
        return "none", "no CI is configured: the pull request has no checks"
    items = []
    for e in rollup:
        if isinstance(e, dict):
            word = e.get("conclusion") or e.get("state") or e.get("status")
            items.append((str(e.get("name") or e.get("context") or "check"), _word_bucket(word)))
    return _verdict(items)


def has_workflows(project) -> bool:
    """True when the repository (the project folder or a parent) has a GitHub workflow file."""
    try:
        here = Path(str(project)).resolve()
    except (OSError, ValueError):
        return False
    for folder in [here, *here.parents]:
        flows = folder / ".github" / "workflows"
        try:
            if flows.is_dir() and any(f.suffix in (".yml", ".yaml") for f in flows.iterdir()):
                return True
        except OSError:
            return False
        if (folder / ".git").exists():
            break
    return False


def _poll(info: dict, call) -> tuple[str, str] | None:
    number = [info["number"]] if info.get("number") else []
    found = _from_checks(call(["gh", "pr", "checks", *number, "--json", "name,state,bucket"]))
    if found is None:
        found = _from_rollup(call(["gh", "pr", "view", *number, "--json", "statusCheckRollup"]))
    return found


def ci_state(info: dict, call, project=None, sleep=time.sleep, wait_s: float | None = None,
             poll_s: float | None = None, clock=time.monotonic) -> tuple[str, str]:
    """(green | none | red | pending | unknown, detail) for the pull request a merge command names. `none` is gh
    answering that the pull request has no checks and the repository has no workflows (no CI configured); `unknown`
    is gh not answering at all. With workflows, an empty list may only mean the checks have not started yet, so it is
    re-checked for up to `wait_s` seconds and then counts as pending."""
    if info["tool"] != "gh":
        why = "a push to a default branch has no pull request" if info["tool"] == "git" else "glab merges are not checked"
        return "unknown", why
    found = _poll(info, call)
    if found is None or found[0] != "none":
        return found or ("unknown", "gh gave no checks (no gh, no network or no pull request)")
    if not has_workflows(project):
        return found
    wait_s = CI_WAIT_S if wait_s is None else wait_s
    poll_s = CI_POLL_S if poll_s is None else poll_s
    end = clock() + wait_s
    while clock() < end:
        sleep(poll_s)
        found = _poll(info, call)
        if found is None:
            return "unknown", "gh stopped answering while waiting for the checks to start"
        if found[0] != "none":
            return found
    return "pending", f"the repository has workflows but no checks showed up in {int(wait_s)} s"


# ------------------------------------------------------------------ Foundry's review store (read only)

def foundry_data_dirs() -> list[Path]:
    """Foundry's data folders: its default one (counsel_core/paths.py) and any other `foundry*` install."""
    base = Path.home() / ".claude" / "plugins" / "data"
    try:
        return sorted(p for p in base.glob(FOUNDRY_DATA_GLOB) if (p / "runs").is_dir())
    except OSError:
        return []


def _json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _same(a, b) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except (OSError, TypeError, ValueError):
        return False


def open_critical(project, branch: str | None, dirs: list | None = None) -> tuple[int | None, str]:
    """(count, run id) of open Critical findings in the latest finished review of this repository and branch;
    (None, "") when no such review is found. A finding the user marked invalid in triage is not open."""
    best = None  # (started_at, run folder)
    for data in (dirs if dirs is not None else foundry_data_dirs()):
        runs = Path(data) / "runs"
        try:
            names = sorted((p for p in runs.iterdir() if p.is_dir()), reverse=True)[:MAX_RUNS_READ]
        except OSError:
            continue
        for run in names:
            state = _json(run / "state.json")
            if not isinstance(state, dict) or state.get("phase") != "done" or not state.get("repo_root"):
                continue
            if not _same(state["repo_root"], project):
                continue
            change = _json(run / "change.json")
            if branch and isinstance(change, dict) and change.get("head") not in (None, branch):
                continue
            started = state.get("started_at") or 0
            if best is None or started > best[0]:
                best = (started, run)
    if best is None:
        return None, ""
    found = _json(best[1] / "findings.json")
    if not isinstance(found, dict):
        return None, ""
    triage = _json(best[1] / "triage.json")
    calls = triage.get("findings") if isinstance(triage, dict) and isinstance(triage.get("findings"), dict) else {}
    count = 0
    for f in found.get("findings") or []:
        if not isinstance(f, dict) or f.get("level") != "critical":
            continue
        call = calls.get(f.get("id"))
        if isinstance(call, dict) and call.get("verdict") == "invalid":
            continue
        count += 1
    return count, best[1].name


# ------------------------------------------------------------------ the decision

def decide(info: dict, settings: dict, project, sources: dict | None = None, run=None,
           foundry_dirs: list | None = None, sleep=None) -> dict:
    """{action: allow | ask, reason, options} for a merge command. Never raises."""
    who = effective_who(settings, sources)
    device = list(settings.get("gates.mr.device_checks_required") or [])
    head = f"{info['what']} ({info['target']})"
    options = ["merge it", "do not merge it"]
    notes = []
    if device:
        notes.append("device checks you must have done: " + ", ".join(device))
    if who == "user":
        return {"action": "ask", "options": options,
                "reason": "; ".join([f"{head}: only the user may merge, so ask the user first", *notes])}
    if who == "conductor":
        return {"action": "ask", "options": options,
                "reason": "; ".join([f"{head}: merges go through the conductor, so ask the conductor, which asks "
                                     "the user", *notes])}
    unmet, facts = [], []
    try:
        call = _Budget(run, project, TIMEOUT_S + CI_WAIT_S + 10)
        if settings.get("gates.mr.require_ci_green", True):
            state, detail = ci_state(info, call, project, sleep=sleep or time.sleep)
            facts.append(f"CI: {state} ({detail})" if state != "unknown" else f"CI state unknown ({detail})")
            if state not in ("green", "none"):
                unmet.append("CI state unknown, which counts as not green" if state == "unknown"
                             else f"CI is not green ({detail})")
        if settings.get("gates.mr.block_on_critical", True):
            count, review = open_critical(project, git_branch(project, run), foundry_dirs)
            if count is None:
                facts.append("no Foundry review found")
                if settings.get("gates.mr.require_review", False):
                    unmet.append("no Foundry review found for this branch")
            else:
                facts.append(f"Foundry review {review}: {count} open Critical finding(s)")
                if count:
                    unmet.append(f"{count} open Critical Foundry finding(s) in review {review}")
    except Exception:  # facts are best effort: what could not be read is unmet or noted, never a crash
        unmet.append("the facts could not be gathered")
    if not unmet and not device:
        return {"action": "allow", "options": [], "reason": f"{head}: the session may merge ({'; '.join(facts) or 'no checks required'})"}
    parts = [f"{head}: not allowed to merge yet"] if unmet else [f"{head}: needs the user's word"]
    parts += [f"unmet: {u}" for u in unmet] + notes
    if facts:
        parts.append("facts: " + "; ".join(facts))
    return {"action": "ask", "options": options, "reason": "; ".join(parts)}
