"""Orchestra gates: built-in policies that decide when work may proceed, when it must stop and ask, and who is told.

`evaluate(gate, event, ctx)` returns a Decision. Built so far: question, destructive, config, outward, automation,
concurrency (the last two use automation.py and concurrency.py), mr (mr.py: a Bash call that merges), scope
(scope.py: the engine checks it after a draft or fix stage, so a tool call never stops on it) and plan_limit
(plan_limit.py: an Agent call at the stop level asks; the engine stops before its next stage), and budget, escalation
and fix_round (cost_gates.py: the engine queues the notices and words the outcomes; a tool call never stops on them);
the rest are known to the settings store but decide nothing yet.

An event is {"tool": <tool name>, "input": <tool input>}. A ctx has settings (the effective flat settings), data_dir,
project, session and nested (True in a session a conductor started).

Files, all under <data>/gates/:
  state.json   decision counts, read and written under a lock
  log.jsonl    one line per decision that was not a plain allow
  queue.jsonl  asks and warnings for the conductor, one line each, append only

A yes is recorded only from the user's own message or answer (read by their session's hooks) or by the user in their
own terminal; provenance.py checks which, and approvals.py keeps the record. This makes a false yes harder and easier
to see; it cannot make one impossible.

Standard library only. No model calls.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import fnmatch
import glob
import hashlib
import importlib
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

BUILT = ("question", "destructive", "config", "outward", "automation", "concurrency", "mr", "scope", "plan_limit",
         "budget", "escalation", "fix_round", "pr")
KNOWN = ("question", "budget", "plan_limit", "mr", "outward", "destructive", "automation", "concurrency", "config",
         "escalation", "fix_round", "scope", "resource", "pr")
BACKUP_SUFFIX = ".orchestra-backup"
STRENGTH = {"allow": 0, "warn": 1, "ask": 2, "deny": 3}
RELAY_TOOLS = {"SendMessage", "mcp__ccd_session_mgmt__send_message"}
# Tools no gate may ever stop: the relay to the conductor and the user's own question tool, which is how a yes
# is given. A gate that stopped these would deadlock a stopped session.
NEVER_BLOCK = RELAY_TOOLS | {"AskUserQuestion", "ReadNotifications", "FetchInboxMessage"}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


@dataclass
class Decision:
    action: str = "allow"  # allow, warn (go ahead, tell), ask (stop and ask), deny (hard stop)
    reason: str = ""
    notify: str = "conductor"
    options: list = field(default_factory=list)
    gate: str = ""
    id: str = ""  # names the call, so a yes can be recorded against it
    covers: list = field(default_factory=list)  # a combined id lists itself and each step's own id: one yes covers all


def is_nested(environ=None) -> bool:
    """Whether this session was started by a conductor (it then relays its asks instead of asking the user).

    The marker is ORCHESTRA_GATES=conductor (or nested) in the session's environment. When it is missing, the denial
    still tells the model to relay to the conductor if one started it."""
    environ = os.environ if environ is None else environ
    return environ.get("ORCHESTRA_GATES", "").strip().lower() in {"conductor", "nested"}


NESTED_FILE = "nested.json"
NESTED_SENTINEL = "[orchestra: conductor-started session]"


def _nested_path(data_dir: Path) -> Path:
    return Path(data_dir) / "gates" / NESTED_FILE


def mark_nested(data_dir: Path, session: str) -> None:
    """Record a Claude Code session id as started by a conductor. Written by the UserPromptSubmit hook when a session's
    prompt opens with NESTED_SENTINEL (the conduct brief's first line), or by the user in a terminal; never by a
    model's tool call (the tamper rule). Atomic; read by every gate hook."""
    if not session:
        raise ValueError("give a session id")
    path = _nested_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.parent / "nested.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        marks = [m for m in read_nested(data_dir) if m.get("session") != session]
        marks.append({"session": session, "at": time.time()})
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(marks[-500:], indent=1))
        tmp.replace(path)


def read_nested(data_dir: Path) -> list:
    try:
        marks = json.loads(_nested_path(data_dir).read_text())
    except (OSError, ValueError, RecursionError):  # a damaged file marks no session
        return []
    return [m for m in marks if isinstance(m, dict)] if isinstance(marks, list) else []


def is_marked_nested(data_dir: Path, session: str) -> bool:
    return bool(session) and any(m.get("session") == session for m in read_nested(data_dir))


def nested_from_prompt(prompt: str, ctx) -> bool:
    """Mark the session when its prompt opens with the conduct brief's sentinel, as written or after the app's
    Background section (marker.py). A model cannot cause this: only a user message (the conductor's start_session
    prompt is one) reaches UserPromptSubmit."""
    if _sibling("marker").header(prompt or "", NESTED_SENTINEL, broad=False) is None:
        return False
    mark_nested(ctx.data_dir, ctx.session)
    return True


def switched_off(settings: dict, environ=None) -> bool:
    """Gates are skipped when Orchestra is disabled or ORCHESTRA_GATES=off."""
    environ = os.environ if environ is None else environ
    return not settings.get("enabled", True) or environ.get("ORCHESTRA_GATES", "").strip().lower() == "off"


def event_of(payload: dict) -> dict:
    return {"tool": payload.get("tool_name") or "", "input": payload.get("tool_input") or {}}


def _folder(ctx) -> Path:
    path = Path(ctx.data_dir) / "gates"
    path.mkdir(parents=True, exist_ok=True)
    return path


# ------------------------------------------------------------------ files

@contextlib.contextmanager
def _locked_state(data_dir: Path):
    folder = Path(data_dir) / "gates"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "state.json"
    with open(folder / "state.json.lock", "w") as lock:
        _sibling("timebox").lock(lock, log=True)  # counts and once-only notes: no decision rests on them
        try:
            state = json.loads(path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            state = {}
        if not isinstance(state, dict):
            state = {}
        state.setdefault("counts", {})
        yield state
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1))
        tmp.replace(path)


def _append(path: Path, entry: dict) -> None:
    """One JSON line in one write on an O_APPEND file: whole lines even with hooks running together."""
    line = (json.dumps(entry) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def read_lines(path: Path) -> list[dict]:
    """The entries of a log or queue file; a damaged line is skipped."""
    out = []
    try:
        text = Path(path).read_text()
    except OSError:
        return out
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def approve(data_dir: Path, ident: str, scope: str = "once", session: str = "", project: str = "",
            group: str = "", also: list | None = None, how: str = "terminal", asked_in: str = "") -> bool:
    """Record the user's yes to one call: once, for this session's run, or for this project. `also` lists more ids
    approved by the same yes (a combined command's steps); all of them carry `group` (default: `ident`), and a once
    use of any of them uses up the whole group. `how` is how the yes arrived; one that cannot be traced to the user
    (provenance.py) is not recorded, and this returns False."""
    if scope not in {"once", "run", "project"}:
        raise ValueError(f"scope must be once, run or project, not {scope!r}")
    log, origin = _sibling("approvals"), _sibling("provenance")
    why = origin.refusal(how)
    if why:
        _sibling("notices").add(f"yes-refused:{ident}:{time.time()}", f"Orchestra did not record a yes to gate call "
                                f"{ident}: {why}. Say yes again in your own session, or record it in your own terminal with "
                                f"Orchestra's approve command (scripts/{Path(__file__).name} in the plugin folder).")
        return False
    ids = [ident] + [i for i in (also or []) if i != ident]
    group = group or ident
    with log.locked(data_dir) as (entries, add):
        group = f"{group}@{len(entries)}"  # each yes is its own group, so an earlier use does not spend a new one
        for one in ids:
            entry = add({"kind": "grant", "id": one, "scope": scope, "session": session, "project": project,
                         "group": group, "how": how, "asked_in": asked_in or session})
    _sibling("notices").add(f"yes-recorded:{entry['n']}", f"Orchestra recorded your yes ({scope}) to gate call "
                            f"{ident}, from {log.HOW.get(how, how)}.")
    return True


def _usable_grant(entries: list, ctx, ident: str) -> dict | None:
    """The open yes that answers this call id from this session and project, or None."""
    for grant in _sibling("approvals").open_grants(entries):
        if grant.get("id") != ident:
            continue
        if grant["scope"] == "run" and grant.get("session") not in ("", ctx.session):
            continue
        if grant["scope"] == "project" and grant.get("project") not in ("", str(ctx.project)):
            continue
        return grant
    return None


def find_approval(ctx, ident: str) -> dict | None:
    """The yes `take_approval` would use, left in place; None when it would find none."""
    with _sibling("approvals").locked(ctx.data_dir) as (entries, _):
        return _usable_grant(entries, ctx, ident)


def _take_approval(ctx, ident: str) -> bool:
    log = _sibling("approvals")
    with log.locked(ctx.data_dir) as (entries, add):
        grant = _usable_grant(entries, ctx, ident)
        if grant:
            used = add({"kind": "use", "grant": grant["n"], "id": ident, "scope": grant["scope"],
                        "group": grant.get("group"), "session": ctx.session, "project": str(ctx.project)})
            _sibling("timebox").used_yes()
            _sibling("notices").add(f"yes-used:{used['n']}", f"Orchestra: allowed gate call {ident} by your yes of "
                                    f"{log.clock(grant)}.")
            return True
    return False


def _yes(ctx, ident: str) -> bool:
    """`_take_approval` for a gate's decision: a yes that cannot be read, or whose use cannot be recorded, is not
    counted, so the call asks."""
    try:
        return _take_approval(ctx, ident)
    except Exception as exc:
        _sibling("notices").add("failed:yes", "Orchestra could not read or record your yes "
                                f"({type(exc).__name__}: {str(exc)[:200]}), so the call asks.")
        return False


# ------------------------------------------------------------------ helpers

def _ident(gate: str, subject: str) -> str:
    return hashlib.sha1(f"{gate}\0{subject}".encode()).hexdigest()[:10]



# ------------------------------------------------------------------ text that is not a command

_SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
_HEREDOC_START = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
# Text-carrying words: what stands before a quoted string that is only words (a commit message, a pull request body,
# an echo), as opposed to one that is run (`bash -c '...'`, `eval "..."`, `psql -c "..."`, `ssh host "..."`).
_TEXT_BEFORE = re.compile(
    r"(?:(?:^|[\s(])(?:echo|printf)(?:[ \t]+(?:-\S+|\"\"|''))*[ \t]+"
    r"|[ \t](?:-[A-Za-z]*m|--message|--body|-b|--title|-t|--subject|--notes?|--description|--comment|--reason"
    r"|--summary|--text|--msg|--annotation|--desc)(?:[ \t]+|=))$")


def scrub_text(command: str) -> str:
    """The command with the words that are only text taken out, for the gates that look for what a command does:
    here-document bodies (unless the text is fed to a shell) and quoted strings that are a message, a body or an echo
    (`git commit -m "..."`, `gh pr create --body "..."`, `echo '...'`). The strings that run stay: `bash -c '...'`,
    `sh -c`, `eval "..."`, and any quoted string with a command substitution in it. Never raises."""
    try:
        return _scrub(command)
    except Exception:
        return command


def _scrub(command: str) -> str:
    out: list[str] = []
    i, n = 0, len(command)
    pending: list[tuple[str, bool]] = []  # here-documents whose bodies start after the next line break
    seg_start = 0  # where the current step starts in `out` joined
    while i < n:
        c = command[i]
        if c == "\n" and pending:
            out.append(c)
            i += 1
            for word, keep in pending:
                while i < n:
                    end = command.find("\n", i)
                    line = command[i:(n if end < 0 else end)]
                    i = n if end < 0 else end + 1
                    if line.strip() == word:
                        break
                    if keep:
                        out.append(line + "\n")
            pending = []
            continue
        if c in "\"'":
            end = i + 1
            while end < n and command[end] != c:
                end += 2 if (c == '"' and command[end] == "\\") else 1
            if end >= n:  # an unclosed quote: leave the rest as it is
                out.append(command[i:])
                break
            body = command[i + 1:end]
            so_far = "".join(out)
            step = re.split(r"&&|\|\||;|\n|\|", so_far)[-1]
            runs = c == '"' and ("$(" in body or "`" in body)
            if _TEXT_BEFORE.search(step) and not runs:
                out.append(c + c)
            else:
                out.append(command[i:end + 1])
            i = end + 1
            continue
        if c == "<" and command.startswith("<<", i) and not command.startswith("<<<", i):
            m = _HEREDOC_START.match(command, i)
            if m:
                so_far = "".join(out)
                step = re.split(r"&&|\|\||;|\n|\|", so_far)[-1].split()
                prog = next((w.rsplit("/", 1)[-1] for w in step if "=" not in w and w not in ("sudo", "env", "exec")), "")
                pending.append((m.group(2), prog in _SHELLS))
                out.append(m.group(0))
                i = m.end()
                continue
        out.append(c)
        i += 1
    return "".join(out)


_STEPS = re.compile(r"\s*(?:&&|\|\||;|\n)\s*")


def _step_at(command: str, pos: int) -> str:
    """The step of a command (between && || ; and line breaks) that holds the text at `pos`, with its white space
    made even. A call's id is made from this step, not from the whole command: the same action asked again, alone or
    inside a longer command, gets the same id, so one yes covers it."""
    start = 0
    for m in _STEPS.finditer(command):
        if m.start() >= pos:
            break
        start = m.end()
    end = _STEPS.search(command, max(pos, start))
    return " ".join(command[start:end.start() if end else len(command)].split())


def _mode(ctx, gate: str) -> str:
    return ctx.settings.get(f"gates.{gate}.mode", "off")


def _notify(ctx, gate: str) -> str:
    return ctx.settings.get(f"gates.{gate}.notify", "conductor")


def _stop(mode: str, wants: str) -> str:
    """The action a mode takes when a gate wants to stop (wants is ask or deny)."""
    return {"off": "allow", "warn": "warn", "ask": wants, "enforce": "deny"}.get(mode, "allow")


def _regexes(patterns: list) -> list:
    out = []
    for text in patterns:
        try:
            out.append(re.compile(text, re.IGNORECASE))
        except re.error:
            continue  # a bad pattern must not break the others
    return out


def _tokens(command: str) -> list[str]:
    try:
        return shlex.split(command, posix=True)
    except ValueError:
        return command.split()


def _in_worktree(project: Path) -> bool:
    """A git worktree keeps a .git file (not a folder) that points at the main checkout."""
    return (Path(project) / ".git").is_file()


def _repo_root(path: Path) -> Path | None:
    for parent in [path, *path.parents]:
        if (parent / ".git").exists():
            return parent
    return None


def _project_git(folder: Path, *args) -> bytes:
    """What Git prints when run in `folder` with no GIT_* variable set; raises when it fails or takes too long."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    return _sibling("timebox").run(["git", "-C", str(folder), *args], capture_output=True, timeout=10, env=env,
                                   check=True).stdout


def _pointer(path: Path, prefix: str = "") -> str:
    """The path written in a one-line pointer file (a work tree's .git, an admin folder's gitdir)."""
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ValueError(f"{path} is not a regular file")
    text = os.fsdecode(path.read_bytes())
    line = text[:-1] if text.endswith("\n") else text
    if "\n" in line or not line.startswith(prefix) or not line[len(prefix):]:
        raise ValueError(f"{path} is not a pointer file")
    return line[len(prefix):]


def _same_repository(there: Path, here: Path, target: Path) -> bool:
    """Whether the work tree `there` is one Git lists for the repository of the project's work tree `here`, and
    `target` (resolved, inside `there`) is a file of that tree. All paths are resolved. Anything unclear is False."""
    try:
        if any(part.casefold() == ".git" for part in target.relative_to(there).parts):
            return False
        listing = os.fsdecode(_project_git(here, "worktree", "list", "--porcelain", "-z"))
        records = [record.split("\0") for record in listing.split("\0\0") if record]
        named = [record for record in records if record[0] == f"worktree {there}"]
        if len(named) != 1 or any(line == "bare" or line.split(" ")[0] == "prunable" for line in named[0]):
            return False
        answer = os.fsdecode(_project_git(here, "rev-parse", "--git-common-dir")).rstrip("\n")
        common = os.path.realpath(os.path.join(here, answer))
        dotgit = there / ".git"
        if stat.S_ISDIR(os.lstat(dotgit).st_mode):
            return os.path.realpath(dotgit) == common  # the main checkout
        admin = os.path.realpath(os.path.join(there, _pointer(dotgit, "gitdir: ")))
        if os.path.dirname(admin) != os.path.realpath(os.path.join(common, "worktrees")):
            return False
        return os.path.realpath(os.path.join(admin, _pointer(Path(admin) / "gitdir"))) == str(dotgit)
    except Exception:  # what cannot be read is not the same repository
        return False


# ------------------------------------------------------------------ the gates

def question(event: dict, ctx) -> Decision:
    """Where a session's questions go. It never blocks; its route shapes the words of every other stop."""
    route = ctx.settings.get("gates.question.route", "conductor")
    return Decision("allow", f"questions route to the {route}", _notify(ctx, "question"), [], "question")


_INTERPRETER = r"(?:python[0-9.]*|node|nodejs|ruby|perl|deno|bun)"
_PROGRAM = re.compile(rf"^{_INTERPRETER}$")
_SCRIPT_STRING = re.compile(
    rf"(?:^|[\s;&|(])(?:\S*/)?{_INTERPRETER}(?:[ \t]+[^\s\"'|&;]+)*?[ \t]+(?:-c|-e|--eval)[ \t]*"
    r"(\"(?:\\.|[^\"\\])*\"|'[^']*')")
_QUOTED_ITEM = r"(?:\"[^\"\n]*\"|'[^'\n]*'|[A-Za-z_][\w.]*)"
_QUOTED_LIST = re.compile(rf"\[\s*{_QUOTED_ITEM}(?:\s*,\s*{_QUOTED_ITEM})*\s*,?\s*\]")
_LIST_ITEM = re.compile(_QUOTED_ITEM)


def _list_as_command(match) -> str:
    """`['git', 'reset', '--hard']` as `git reset --hard`; a list that does not start with a string stays."""
    items = _LIST_ITEM.findall(match.group(0)[1:-1])
    if not items or items[0][0] not in "\"'":
        return match.group(0)
    return " ".join(i[1:-1] if i[0] in "\"'" else i for i in items)


def _script_view(command: str) -> str:
    """The scripts a python, node, ruby, perl, deno or bun call runs (a here-document, or the string of -c / -e /
    --eval), joined, with quoted lists written as command text. Built from the raw command, because `scrub_text`
    drops a here-document body; the -c / -e strings come from the scrubbed command, so a message that only names
    one is not a script. "" when there is none. Never raises."""
    try:
        bodies = []
        for m in _HEREDOC_START.finditer(command):
            if command.startswith("<<<", m.start()):
                continue
            step = re.split(r"&&|\|\||;|\n|\|", command[:m.start()])[-1].split()
            prog = next((w.rsplit("/", 1)[-1] for w in step if "=" not in w and w not in ("sudo", "env", "exec")), "")
            if not _PROGRAM.match(prog):
                continue
            newline = command.find("\n", m.end())
            if newline < 0:
                continue
            lines = []
            for line in command[newline + 1:].split("\n"):
                if line.strip() == m.group(2):
                    break
                lines.append(line)
            bodies.append("\n".join(lines))
        for m in _SCRIPT_STRING.finditer(scrub_text(command)):
            body = m.group(1)
            inner = body[1:-1]
            if body[0] == '"':
                inner = re.sub(r"\\([\"\\$`])", r"\1", inner)
            bodies.append(inner)
        return _QUOTED_LIST.sub(_list_as_command, "\n".join(bodies)) if bodies else ""
    except Exception:
        return ""


def _destructive_steps(command: str, view: str, ctx) -> list[tuple[str, str]]:
    """Every destructive step as (step text, what matched), in order, each step once. A step of the command is the
    text between && || ; and line breaks; a hit in a script is identified by its line, white space made even."""
    patterns = ctx.settings.get("gates.destructive.patterns", [])
    found: list[tuple[int, str, str]] = []
    # a hit inside the string of -c / -e is found again in the script view, where its line names it: count it there
    spans = [m.span(1) for m in _SCRIPT_STRING.finditer(command)] if view else []
    for rx in _regexes(patterns):
        for hit in rx.finditer(command):
            if any(a <= hit.start() < b for a, b in spans):
                continue
            found.append((hit.start(), _step_at(command, hit.start()), hit.group(0).strip()))
    if view:
        offset = len(command) + 1
        scripts = [*patterns, *ctx.settings.get("gates.destructive.script_patterns", [])]
        for rx in _regexes(scripts):
            for hit in rx.finditer(view):
                start = view.rfind("\n", 0, hit.start()) + 1
                end = view.find("\n", hit.start())
                line = " ".join(view[start:end if end >= 0 else len(view)].split())
                found.append((offset + hit.start(), line, hit.group(0).strip()))
    steps: list[tuple[str, str]] = []
    seen = set()
    for _, step, matched in sorted(found, key=lambda f: f[0]):
        if step not in seen:
            seen.add(step)
            steps.append((step, matched))
    return steps


def _cwd(ctx) -> str:
    return str((getattr(ctx, "payload", None) or {}).get("cwd") or ctx.project)


def _wider_destructive(event: dict, ctx, raw: str, steps: list) -> list:
    """What Autonomous Mode's "can't be undone" stop names beyond the gate's patterns, as (step text, why)."""
    mod = _sibling("stops")
    if mod.destroys_mcp(event["tool"]):
        return [(event["tool"], "deletes permanently")]
    if event["tool"] != "Bash":
        return []
    try:
        found = mod.destroys(scrub_text(raw), _cwd(ctx))
    except Exception:  # what cannot be read asks
        return [(" ".join(raw.split()), "Orchestra could not read the command")]
    # only adds: a step the patterns already found is not listed a second time
    seen = [_flat(step) for step, _ in steps]
    return [(step, why) for step, why in found if not any(_flat(step) in known for known in seen)]


def _session_began(ctx) -> float | None:
    """When the session began, from the first time its transcript records; None when that cannot be read."""
    path = (getattr(ctx, "payload", None) or {}).get("transcript_path")
    if not path:
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for number, line in enumerate(handle):
                if number >= 200:
                    break
                try:
                    stamp = json.loads(line)["timestamp"]
                    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except OSError:
        return None
    return None


def _git_says(folder: str, *args) -> subprocess.CompletedProcess:
    return _sibling("timebox").run(["git", "-C", folder, *args], capture_output=True, text=True, timeout=20,
                                   env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})


def _own_worktree(top: str, ctx) -> bool:
    """Whether `top` is the linked worktree the session itself works in."""
    if not os.path.isfile(os.path.join(top, ".git")):
        return False
    return _within(os.path.realpath(str(ctx.project)), top)


def _older_changes(path: str, ctx) -> str:
    """Why writing over `path` would lose changes this session did not make, or "". Such changes are those of a file
    git does not have as it is now (changed, staged, untracked or ignored) that was last written before the session
    began."""
    if not os.path.isfile(path):
        return ""
    try:
        folder = os.path.dirname(path)
        top = _git_says(folder, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return ""  # not in a repository: nothing is committed or uncommitted there
        if _own_worktree(os.path.realpath(top.stdout.strip()), ctx):
            return ""
        state = _git_says(folder, "status", "--porcelain", "--ignored", "--untracked-files=all", "--", path)
        if state.returncode == 0 and not state.stdout.strip():
            return ""
        began = _session_began(ctx)
        if state.returncode == 0 and began is not None and os.stat(path).st_mtime >= began:
            return ""
    except (OSError, subprocess.SubprocessError):  # what cannot be read asks
        return "Orchestra could not tell whether it holds uncommitted changes"
    return "it holds uncommitted changes this session did not make"


def _overwrite(event: dict, ctx) -> Decision:
    """Autonomous Mode's "can't be undone" stop on a file tool."""
    data = event["input"]
    named = data.get("file_path") or data.get("notebook_path")
    if not named:
        return Decision(gate="destructive")
    path = _real(str(named), _cwd(ctx))
    why = _older_changes(path, ctx)
    if not why:
        return Decision(gate="destructive")
    action = _stop(_mode(ctx, "destructive"), "ask")
    if not _sibling("stops").ticked(ctx.settings, "irreversible") and STRENGTH[action] > STRENGTH["warn"]:
        action = "warn"
    return Decision(action, f"the edit writes over {path}: {why}", _notify(ctx, "destructive"),
                    ["make the edit", "keep a copy first", "do not edit"], "destructive",
                    _ident("destructive", f"overwrite {path}"))


def destructive(event: dict, ctx) -> Decision:
    auto = _sibling("stops").on(ctx.settings)
    if auto and event["tool"] in EDIT_TOOLS:
        return _overwrite(event, ctx)
    if event["tool"] != "Bash" and not auto:
        return Decision(gate="destructive")
    raw = str(event["input"].get("command", "")) if event["tool"] == "Bash" else ""
    known = _destructive_steps(scrub_text(raw), _script_view(raw), ctx) if raw else []
    steps = known + (_wider_destructive(event, ctx, raw, known) if auto else [])
    if not steps:
        return Decision(gate="destructive")
    mode, notify = _mode(ctx, "destructive"), _notify(ctx, "destructive")
    options = ["run it as written", "run a safer form", "do not run it"]
    if ctx.settings.get("gates.destructive.allow_in_worktree") and _in_worktree(ctx.project):
        if not auto:
            return Decision(gate="destructive")
        return Decision("warn", f"the command does something that cannot be undone ({steps[0][1]}), allowed in a "
                        "worktree", notify, [], "destructive", _ident("destructive", steps[0][0]))
    action = _stop(mode, "ask")
    # with the stop unticked, what only the mode recognises is logged and never held
    if auto and not known and not _sibling("stops").ticked(ctx.settings, "irreversible") \
            and STRENGTH[action] > STRENGTH["warn"]:
        action = "warn"
    note = ""
    if auto and action == "ask" and raw:  # a routine step the user lets run without asking
        why = _sibling("routine").command(raw, ctx)
        if why:
            action, note = "warn", f"; Autonomous Mode runs it without asking: {why}"
        else:  # words only: where the command's form is why
            note = _sibling("hints").destructive(raw, ctx)
    if len(steps) == 1:
        step, matched = steps[0]
        return Decision(action, f"the command does something that cannot be undone ({matched}){note}", notify,
                        options, "destructive", _ident("destructive", step))
    own = [_ident("destructive", step) for step, _ in steps]
    combined = _ident("destructive", "\0".join(sorted(step for step, _ in steps)))
    listed = "; ".join(f"{step} ({matched})" for step, matched in steps)
    return Decision(action, f"the command does {len(steps)} things that cannot be undone: {listed}{note}",
                    notify, options, "destructive", combined, [combined, *own])


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _disk_name(path: str) -> str | None:
    """An absolute path as the disk itself names it: its nearest existing part asked for its name, the rest added.
    None where that cannot be asked."""
    ask = getattr(fcntl, "F_GETPATH", None)
    if ask is None or not os.path.isabs(path):
        return None
    rest = []
    while not os.path.lexists(path) and path != os.path.dirname(path):
        path, last = os.path.split(path)
        rest.insert(0, last)
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            found = fcntl.fcntl(handle, ask, bytes(1024))
        finally:
            os.close(handle)
    except (OSError, ValueError):
        return None
    return os.path.join(os.fsdecode(found.split(b"\0", 1)[0]), *rest)


def _canon(path: str) -> str:
    return _fold(_disk_name(path) or path)


def _guarded(path: str, ctx, fold: bool = False) -> bool:
    resolved = Path(path).expanduser()
    if not resolved.is_absolute():
        resolved = Path(ctx.project) / resolved
    text = os.path.normpath(str(resolved))
    if text.endswith(BACKUP_SUFFIX):
        return False
    for pattern in ctx.settings.get("gates.config.paths", []):
        pattern = os.path.expanduser(pattern)
        name = _fold(text) if fold else text
        if fold:
            pattern = _fold(pattern)
        if "/" not in pattern:
            if fnmatch.fnmatch(os.path.basename(name), pattern):
                return True
        elif fnmatch.fnmatch(name, pattern):
            return True
    return False


# A redirect into a file: > or >> (not 2>&1, not &>), the target being the next word.
_REDIRECT = re.compile(r"(?<![0-9&<>])>>?\|?\s*([^\s;&|<>]+)")
_SEGMENTS = re.compile(r"\s*(?:&&|\|\||;|\||\n)\s*")
# Commands that change the files named after them (every guarded word counts), by their first word.
_WRITERS = {"tee", "mv", "rm", "truncate", "touch", "ln", "install", "shred", "unlink"}


def _bash_config_writes(command: str, ctx) -> list[str]:
    found = _writes(command, lambda w: _guarded(w, ctx))
    read = _sibling("proven").named(command, _cwd(ctx))
    if read is None:
        return found
    paths, makes_folders = read
    disk = [_disk_name(spelled) for spelled, _ in paths]
    guarded = [real for (spelled, real), on_disk in zip(paths, disk)
               if any(name and _guarded(name, ctx, fold=True) for name in (spelled, real, on_disk))]
    if guarded:
        return found or list(dict.fromkeys(guarded))
    if not found:
        return []  # nothing to drop, so the disk is not searched
    # what was found is dropped only when every written path is known, by the disk's own name too, and none is guarded
    if makes_folders or not all(disk) or _is_guarded_file([real for _, real in paths], ctx):
        return found
    return []


def _guarded_existing(ctx) -> set[str]:
    """The files and folders on disk that the guarded patterns name, looked for from the project, the call's folder,
    the folders above them and the home folder."""
    bases = {os.path.expanduser("~")}
    for start in (str(ctx.project), str(_cwd(ctx))):
        here = Path(os.path.abspath(start))
        bases.update(str(p) for p in (here, *here.parents))
    out: set[str] = set()
    for pattern in ctx.settings.get("gates.config.paths", []):
        pattern = os.path.expanduser(pattern)
        if os.path.isabs(pattern):
            out.update(glob.glob(pattern, recursive=True))
            continue
        while pattern.startswith(("*/", "**/")):
            pattern = pattern.split("/", 1)[1]
        for base in bases:
            out.update(glob.glob(os.path.join(glob.escape(base), pattern), recursive=True))
    return {path for path in out if not path.endswith(BACKUP_SUFFIX)}


def _is_guarded_file(paths: list[str], ctx) -> bool:
    """Whether a path, or a folder above it, is the same file as a guarded one. What cannot be compared counts."""
    if not paths:
        return False
    try:
        with _sibling("timebox").bounded():  # a `**` pattern can search a large tree; unfinished counts as guarded
            guarded = _guarded_existing(ctx)
        for path in paths:
            while True:
                if os.path.exists(path) and any(os.path.samefile(path, one) for one in guarded):
                    return True
                if path == os.path.dirname(path):
                    break
                path = os.path.dirname(path)
    except (OSError, ValueError):
        return True
    return False


def _writes(command: str, _is) -> list[str]:
    """The guarded files a shell command writes to. Reading them (grep, cat, head, sed -n, rg, ls, wc, diff, ...)
    is not writing: only a redirect into one, or a command that changes its arguments, counts."""
    command = scrub_text(command)
    for shell_string in re.finditer(r"\b(?:bash|sh|zsh|dash)\s+(?:-\w+\s+)*-c\s+(['\"])(.*?)\1", command, re.S):
        command += "\n" + shell_string.group(2)  # a shell's own string is a command too
    targets = []
    for found in _REDIRECT.findall(command):
        if found != "/dev/null" and _is(found):
            targets.append(found)
    for segment in _SEGMENTS.split(command):
        words = [w for w in _tokens(segment) if w]
        while words and (_ENV_WORD.match(words[0]) or words[0] in ("sudo", "command", "time", "env")):
            words.pop(0)
        if not words:
            continue
        head = os.path.basename(words[0])
        args = [w for w in words[1:] if not w.startswith("-")]
        if head in _WRITERS:
            targets += [w for w in args if _is(w)]
        elif head == "cp" or head == "rsync":
            targets += [w for w in args[-1:] if _is(w)]  # only the destination is written
        elif head in ("sed", "perl", "ruby") and any(
                w == "--in-place" or (w.startswith("-") and not w.startswith("--") and "i" in w[1:])
                for w in words[1:]):
            targets += [w for w in args if _is(w)]
        elif head == "dd":
            targets += [w[3:] for w in words[1:] if w.startswith("of=") and _is(w[3:])]
    return list(dict.fromkeys(targets))


_ENV_WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


PLUGIN_FOLDER = Path(__file__).resolve().parents[2]


def _real(path: str, cwd) -> str:
    return os.path.realpath(os.path.join(str(cwd), os.path.expanduser(path)))


def _within(path: str, folder) -> bool:
    root = os.path.realpath(str(folder))
    return path == root or path.startswith(root + os.sep)


def _written(event: dict, cwd) -> list[str]:
    """The real paths a call writes, as far as they can be read from it."""
    data = event["input"]
    if event["tool"] in EDIT_TOOLS:
        path = data.get("file_path") or data.get("notebook_path")
        return [_real(str(path), cwd)] if path else []
    if event["tool"] != "Bash":
        return []
    command = str(data.get("command", ""))
    certain = _sibling("proven").written(command, str(cwd))
    if certain is not None:
        return certain  # the whole command is understood, quoting and variables included
    found, here = [], str(cwd)
    for step in _SEGMENTS.split(scrub_text(command)):
        words = _tokens(step)
        if len(words) == 2 and words[0] == "cd":
            here = _real(words[1], here)
            continue
        found += [_real(w, here) for w in _writes(step, lambda _: True)]
    return found


def _within_disk(path: str, folder) -> bool:
    """`_within`, also by the disk's own names and whatever the letter case."""
    if _within(path, folder):
        return True
    name, root = _canon(path), _canon(os.path.realpath(str(folder)))
    return name == root or name.startswith(root + os.sep)


def _set_aside(path: str, data_dir: Path) -> bool:
    """Whether a real path is a project's set-aside list, or a folder that holds such lists."""
    leads = os.path.realpath(data_dir / "leads")
    return _aside_shape(path, leads) or _aside_shape(_canon(path), _canon(leads))


def _aside_shape(path: str, leads: str) -> bool:
    if path == leads or os.path.dirname(path) == leads:
        return True
    return os.path.basename(path) == "aside.jsonl" and os.path.dirname(os.path.dirname(path)) == leads


_CAP_KEY = "gates.budget.release_cap_usd"
# Settings only the user changes: a command that sets or resets one asks first, in these words.
_ASKS_FIRST = {_CAP_KEY: "changing the budget per release asks first",
               "app.phone_stop": "changing the phone's Stop everything button asks first"}


def _setting_changes(event: dict) -> list[tuple[str, str]]:
    """(step, key) for each of `_ASKS_FIRST` that a step of a command sets or resets through `orchestra.py
    settings`. A command that reads the settings or only names a key has none."""
    if event["tool"] != "Bash":
        return []
    command = scrub_text(str(event["input"].get("command", "")).replace("\\\n", " "))
    for shell_string in re.finditer(r"\b(?:bash|sh|zsh|dash)\s+(?:-\w+\s+)*-c\s+(['\"])(.*?)\1", command, re.S):
        command += "\n" + shell_string.group(2)
    found = []
    for segment in _SEGMENTS.split(command):
        words = _tokens(segment)
        if "settings" not in words:
            continue
        at = words.index("settings")
        if not any("orchestra.py" in w or w.startswith("$") for w in words[:at]):
            continue
        rest = words[at + 1:]
        for number, word in enumerate(rest):
            flag, equals, value = word.partition("=")
            if not equals:
                value = rest[number + 1] if number + 1 < len(rest) else ""
            # argparse takes a flag's unambiguous beginning
            key = ""
            if len(flag) >= 4 and "--set".startswith(flag):
                key = value.partition("=")[0].strip()
            elif len(flag) >= 3 and "--reset".startswith(flag):
                key = value
            if key in _ASKS_FIRST:
                found.append((" ".join(words), key))
    return found


def _holds_cap(path: str, event: dict) -> bool:
    """Whether a written real path is a project's settings file that holds the budget per release, or the call's new
    text names it."""
    name = _canon(path)
    if os.path.basename(name) != "orchestra.json" or os.path.basename(os.path.dirname(name)) != ".claude":
        return False
    data = event["input"]
    if event["tool"] == "Bash":
        new = [data.get("command")]
    else:
        edits = data.get("edits")
        new = [data.get("content"), data.get("new_string"),
               *(e.get("new_string") for e in (edits if isinstance(edits, list) else []) if isinstance(e, dict))]
    if any(_CAP_KEY in str(text) for text in new if text):
        return True
    try:
        return _CAP_KEY in Path(path).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    except OSError:  # what cannot be read asks
        return True


def _guard(event: dict, ctx, cwd) -> Decision | None:
    """A write into the record of yeses or the gates' own files is refused; one to Orchestra's settings or to the
    running plugin's files, a command that changes one of `_ASKS_FIRST`, and a change of the budget per release in a
    project's settings file, are asked about."""
    written = _written(event, cwd)
    data_dir = Path(ctx.data_dir)
    if any(_within_disk(p, data_dir / "approvals") or _within_disk(p, data_dir / "gates")
           or _within_disk(p, data_dir / "models.json") for p in written):
        return Decision("deny", "only Orchestra writes its record of approvals, its gate files and the approved models", "conductor", [],
                        "config", _ident("guard", _subject(event)))
    if any(_set_aside(p, data_dir) for p in written):
        return Decision("deny", "only Orchestra writes the list of set-aside tickets: use `autonomous aside add` or "
                        "`aside clear`", "conductor", [], "config", _ident("guard", _subject(event)))
    hit = [p for p in written if _within_disk(p, data_dir / "settings.json") or _within_disk(p, PLUGIN_FOLDER)]
    files = [p for p in written if _holds_cap(p, event)]
    commands = _setting_changes(event)
    changes = files + [f"{step} [{key}]" for step, key in commands]
    if not (hit or changes):
        return None
    ident = _ident("config", "guard " + " ".join(hit + changes))  # one yes, for this whole set
    if _yes(ctx, ident):
        return None
    keys = {key for _, key in commands} | ({_CAP_KEY} if files else set())
    reasons = [f"{', '.join(hit)} decides what Orchestra's gates do; ask before changing it"] if hit else []
    reason = "; ".join(reasons + [words for key, words in _ASKS_FIRST.items() if key in keys])
    return Decision("ask", reason, "conductor", ["make the change", "do not change it"], "config", ident)


def _config_targets(event: dict, ctx) -> list[str]:
    if event["tool"] in EDIT_TOOLS:
        path = event["input"].get("file_path") or event["input"].get("notebook_path")
        return [str(path)] if path and _guarded(str(path), ctx) else []
    if event["tool"] == "Bash":
        command = str(event["input"].get("command", ""))
        if BACKUP_SUFFIX in command:
            return []  # copying to the backup is what the gate asks for
        return _bash_config_writes(command, ctx)
    return []


def config(event: dict, ctx) -> Decision:
    targets = _config_targets(event, ctx)
    if not targets:
        return Decision(gate="config")
    missing = []
    if ctx.settings.get("gates.config.require_backup"):
        for target in targets:
            path = Path(target).expanduser()
            if not path.is_absolute():
                path = Path(ctx.project) / path
            if path.exists() and not Path(str(path) + BACKUP_SUFFIX).exists():
                missing.append(str(path))
    notify = _notify(ctx, "config")
    names = ", ".join(targets)
    if missing:
        reason = (f"{names} is Claude configuration. Copy it first: cp {missing[0]} {missing[0]}{BACKUP_SUFFIX}, "
                  "then ask before editing")
    else:
        reason = f"{names} is Claude configuration; ask before editing it"
    return Decision(_stop(_mode(ctx, "config"), "ask"), reason, notify,
                    ["make the edit", "make a different edit", "do not edit"], "config",
                    _ident("config", names))


_OUTWARD_BASH = (
    ("publish", re.compile(r"\b(npm|pnpm|yarn)\s+publish\b|\bgh\s+release\s+create\b|\btwine\s+upload\b"
                           r"|\bcargo\s+publish\b", re.I)),
    ("post", re.compile(r"\bgh\s+(issue|pr)\s+(comment|create|edit|review|close)\b"
                        r"|\bcurl\b.*(-X\s*(POST|PUT|PATCH|DELETE)|--data\S*|\s-d\s)", re.I)),
)
_OUTWARD_MCP = (
    ("publish", re.compile(r"publish|release|deploy", re.I)),
    ("message", re.compile(r"send|message|email|notify|dm\b", re.I)),
    ("post", re.compile(r"post|comment|reply|tweet|create_issue|create_pull|create_pr", re.I)),
)


def _push_remote(command: str) -> str | None:
    """The remote named on a `git push`, "origin" when none, None when the command is not a push."""
    tokens = _tokens(command)
    for i, token in enumerate(tokens):
        if token == "git" and "push" in tokens[i + 1:i + 4]:
            rest = tokens[tokens.index("push", i) + 1:]
            stop = next((j for j, t in enumerate(rest) if t in {"&&", "||", ";", "|"}), len(rest))
            names = [t for t in rest[:stop] if not t.startswith("-")]
            return names[0] if names else "origin"
    return None


_URL = re.compile(r"https?://([^/\s:'\"]+|\[[^\]]+\])", re.I)
_LOOPBACK = {"localhost", "127.0.0.1", "[::1]", "0.0.0.0"}


def _only_loopback(command: str) -> bool:
    """Whether the command names URLs and every one is on this machine (and it is a curl, not a gh call)."""
    if re.search(r"\bgh\s+(issue|pr)\b", command):
        return False
    hosts = [h.lower() for h in _URL.findall(command)]
    return bool(hosts) and all(h in _LOOPBACK for h in hosts)


def _outward_category(event: dict, ctx) -> tuple[str, str] | None:
    """(category, what) when the call leaves the machine, else None."""
    tool, data = event["tool"], event["input"]
    if tool == "Bash":
        command = scrub_text(str(data.get("command", "")))
        for category, rx in _OUTWARD_BASH:
            hit = rx.search(command)
            if hit:
                if category == "post" and _only_loopback(command):
                    continue  # a request to this machine does not leave it
                return category, _step_at(command, hit.start())
        remote = _push_remote(command)
        if remote is not None:
            allowed = ["origin", *ctx.settings.get("gates.outward.allow_repos", [])]
            if not any(a and (remote == a or a in remote) for a in allowed):
                push = re.search(r"\bpush\b", command)
                return "other_repos", _step_at(command, push.start() if push else 0)
        return None
    if tool in RELAY_TOOLS:
        return None  # talking to another Claude session is the relay the gates themselves ask for
    if tool.startswith("mcp__"):
        name = tool.split("__")[-1]
        for category, rx in _OUTWARD_MCP:
            if rx.search(name):
                return category, tool
        return None
    if tool in EDIT_TOOLS:
        path = data.get("file_path") or data.get("notebook_path")
        if path:
            target = Path(str(path)).expanduser()
            if not target.is_absolute():
                target = Path(ctx.project) / target
            resolved = target.resolve()
            there, here = _repo_root(resolved), _repo_root(Path(ctx.project).resolve())
            if there and here and there != here and not _same_repository(there, here, resolved):
                return "other_repos", str(target)
    return None


_OUTWARD_NAMES = {"publish": "publishes something", "post": "posts to an outside service",
                  "message": "sends a message", "other_repos": "reaches a repository other than this one"}


def _outward_action(ctx, mod, category: str, kind: str, new: bool) -> str:
    """Autonomous Mode's decision for one thing a call sends out. A repository release belongs to "merging and
    releasing"; everything else here to "leaves your control". `new`: only the mode recognises it."""
    settings = ctx.settings
    if kind == "release":
        mode, setting = settings[mod.OUTWARD_SAVED], settings[mod.PUBLISH_SAVED]
        if setting == "allow":
            return "allow"
        action = _stop(mode, setting)
        if mod.ticked(settings, "merging"):
            return "allow" if action == "ask" else action  # the Merging gate asks, so it is asked once
        if settings[mod.LOWER_KEY] and mode == "ask":
            return "deny" if setting == "deny" else "warn"
        return action
    setting = settings.get(f"gates.outward.{category}", "ask")
    if setting == "allow":
        return "allow"
    mode = _mode(ctx, "outward")
    action = _stop(mode, setting)
    if setting == "deny" and settings.get("autonomous.outward_lowered"):
        return "deny"
    # with the stop unticked, what only the mode recognises is logged and never held
    if new and setting != "deny" and not mod.ticked(settings, "outward") and STRENGTH[action] > STRENGTH["warn"]:
        return "warn"
    return action


_OWN_PR = re.compile(r"\bgh\s+pr\s+create\b")
_REPO_RELEASE = re.compile(r"\bgh\s+release\s+create\b")


def _flat(text: str) -> str:
    """A step's words without quotes or spare white space, to compare two readings of one step."""
    return " ".join(re.sub(r"[\"']", " ", text).split())


def _recognised_before(event: dict, ctx, own: list, releases: list) -> list:
    """Everything the gate recognises with no mode, as (category, step): each step of a command judged on its own, and
    the command as a whole. Left out: an own-repository pull request (`own`), and a repository release the mode's
    reader placed with the Merging stop (`releases`)."""
    if event["tool"] != "Bash":
        found = _outward_category(event, ctx)
        return [found] if found and not own else []
    command = scrub_text(str(event["input"].get("command", "")))
    for rx, placed in ((_OWN_PR, own), (_REPO_RELEASE, releases)):
        # only when every mention is a step the reader placed: otherwise it stays recognised
        if len(rx.findall(command)) == sum(1 for text in placed if rx.search(text)):
            command = rx.sub("gh-placed", command)
    allowed = ["origin", *ctx.settings.get("gates.outward.allow_repos", [])]
    found = []
    for step in _STEPS.split(command):
        text = " ".join(step.split())
        for category, rx in _OUTWARD_BASH:
            if rx.search(step) and not (category == "post" and _only_loopback(step)):
                found.append((category, text))
        remote = _push_remote(step)
        if remote is not None and not any(a and (remote == a or a in remote) for a in allowed):
            found.append(("other_repos", text))
    whole = _outward_category({"tool": "Bash", "input": {"command": command}}, ctx)
    return found + ([whole] if whole else [])


def _outward_stops(event: dict, ctx) -> Decision:
    """The Outward gate while Autonomous Mode is on: every step of a call is read, and the strictest decides."""
    mod = _sibling("stops")
    before = _outward_category(event, ctx)
    raw = str(event["input"].get("command", "")) if event["tool"] == "Bash" else ""
    try:
        found, own = mod.leaves(event, scrub_text(raw), _cwd(ctx), str(ctx.project),
                                ctx.settings.get("gates.outward.allow_repos", []))
    except Exception:  # what cannot be read asks
        found, own = [("post", "other", " ".join(raw.split()) or event["tool"])], []
    releases = [step for _, kind, step in found if kind == "release"]
    for category, step in _recognised_before(event, ctx, own, releases):
        if not any(c == category and _flat(s) == _flat(step) for c, _, s in found):
            found.append((category, "before", step))

    def new(step: str) -> bool:
        if event["tool"] != "Bash":
            return before is None
        return _outward_category({"tool": "Bash", "input": {"command": step}}, ctx) is None

    hits = []
    for category, kind, step in found:
        action = _outward_action(ctx, mod, category, kind, kind != "before" and new(step))
        if action != "allow":
            hits.append((action, category, step))
    if not hits:
        return Decision(gate="outward")
    action, category, step = max(hits, key=lambda hit: STRENGTH[hit[0]])
    notify, options = _notify(ctx, "outward"), ["go ahead", "change it", "do not do it"]
    reason = f"the call {_OUTWARD_NAMES[category]}"
    if action == "ask" and event["tool"].startswith("mcp__"):
        why = _sibling("routine").publish(event, ctx)
        if why:
            action, reason = "warn", f"{reason}; Autonomous Mode runs it without asking: {why}"
    if action == "ask" and raw:
        reason += _sibling("hints").pull_request(raw, hits, ctx)
    parts = list(dict.fromkeys(hit[2] for hit in hits))
    if len(parts) == 1:
        return Decision(action, reason, notify, options, "outward", _ident("outward", step))
    combined = _ident("outward", "\0".join(sorted(parts)))
    return Decision(action, f"{reason}, among {len(parts)} things it sends out", notify, options, "outward", combined,
                    [combined, *[_ident("outward", part) for part in parts]])


def outward(event: dict, ctx) -> Decision:
    if _sibling("stops").on(ctx.settings):
        return _outward_stops(event, ctx)
    found = _outward_category(event, ctx)
    if not found:
        return Decision(gate="outward")
    category, what = found
    setting = ctx.settings.get(f"gates.outward.{category}", "ask")
    if setting == "allow":
        return Decision(gate="outward")
    action = _stop(_mode(ctx, "outward"), setting)
    if setting == "deny" and ctx.settings.get("autonomous.outward_lowered"):
        action = "deny"  # Autonomous Mode lowers Ask to Warn; a category the user set to deny stays blocked
    names = {"publish": "publishes something", "post": "posts to an outside service",
             "message": "sends a message", "other_repos": "reaches a repository other than this one"}
    return Decision(action, f"the call {names[category]}", _notify(ctx, "outward"),
                    ["go ahead", "change it", "do not do it"], "outward", _ident("outward", what))


def _sibling(name: str):
    """A module next to this one, whether this file is imported as part of the package or run as a script."""
    return importlib.import_module(f"{__package__}.{name}" if __package__ else name)


def automation(event: dict, ctx) -> Decision:
    """When an automated agent may run. Applies to a stage agent started with the Agent tool; a run start is checked
    by orchestra.py with the same `automation_check`."""
    if event["tool"] != "Agent":
        return Decision(gate="automation")
    sub = str(event["input"].get("subagent_type") or "")
    mod = _sibling("automation")
    if not mod.is_stage_agent(sub) or not mod.applies(ctx.settings, "agent"):
        return Decision(gate="automation")
    reason = mod.automation_check(ctx.settings, getattr(ctx, "now", None), getattr(ctx, "tz", None),
                                  getattr(ctx, "automation_problems", None))
    if reason is None:
        return Decision(gate="automation")
    return Decision(_stop(_mode(ctx, "automation"), "ask"), f"automated agents may not run now: {reason}",
                    _notify(ctx, "automation"), ["go ahead", "wait until it opens", "do not run it"], "automation",
                    _ident("automation", f"agent {sub}"))


def concurrency(event: dict, ctx) -> Decision:
    """Too many sessions at once (at an Agent call, a session start, or any other call of a session past the limit),
    or two sessions editing one file."""
    try:
        return _concurrency(event, ctx)
    except Exception:  # counting never breaks a call
        return Decision(gate="concurrency")


def _concurrency(event: dict, ctx) -> Decision:
    s, tool = ctx.settings, event["tool"]
    mod, res = _sibling("concurrency"), _sibling("resource")
    mdir = res.machine_dir(s)
    minutes = s.get("gates.concurrency.active_minutes", 15)
    mode, notify = _mode(ctx, "concurrency"), _notify(ctx, "concurrency")
    if tool in NEVER_BLOCK:
        return Decision(gate="concurrency")
    if tool in EDIT_TOOLS:
        limit = s.get("gates.concurrency.max_writers_per_file", 1)
        path = event["input"].get("file_path") or event["input"].get("notebook_path")
        if path and limit > 0:
            target = Path(path).expanduser()
            target = (target if target.is_absolute() else Path(ctx.project) / target).resolve()
            others = mod.other_writers(mdir, target, ctx.session, minutes)
            if len(others) + 1 > limit:
                return Decision(_stop(mode, "ask"), f"session {others[0]} is also editing this file ({target.name})",
                                notify, ["go ahead", "wait for the other session", "do not edit it"], "concurrency",
                                _ident("concurrency", f"edit {target}"))
        return _over_limit(mod, mdir, minutes, mode, notify, ctx)
    if tool in ("Agent", "SessionStart"):
        cap = s.get("gates.concurrency.max_sessions", 0)
        if cap <= 0:
            return Decision(gate="concurrency")
        n = mod.count(mdir, minutes, ctx.session)
        if n <= cap:
            return Decision(gate="concurrency")
        return Decision(_stop(mode, "ask"), f"{n} sessions are working at once (the limit is {cap})", notify,
                        ["go ahead", "wait for a session to finish", "do not start it"], "concurrency",
                        _ident("concurrency", f"sessions {ctx.session}"))
    return _over_limit(mod, mdir, minutes, mode, notify, ctx)


def _over_limit(mod, mdir, minutes, mode: str, notify: str, ctx) -> Decision:
    """A session that is not among the first `max_sessions` is stopped at any tool call, not only at an Agent call.
    Within the limit this costs one read of the session registry."""
    cap = ctx.settings.get("gates.concurrency.max_sessions", 0)
    if cap <= 0 or not mod.over_limit(mdir, minutes, ctx.session, cap):
        return Decision(gate="concurrency")
    if mode == "warn":
        try:
            with _locked_state(ctx.data_dir) as state:  # log it once per session, not on every call
                warned = state.setdefault("over_limit_warned", {})
                if ctx.session in warned:
                    return Decision(gate="concurrency")
                warned[ctx.session] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        except Exception:  # the note cannot be kept: the warning stands
            pass
    n = mod.count(mdir, minutes, ctx.session)
    return Decision(_stop(mode, "ask"),
                    f"{n} sessions are working at once (the limit is {cap}) and this session is not one of the first "
                    f"{cap}. \"Approve for this run\" lets this session continue (a once yes covers one call).",
                    notify, ["go ahead", "wait for a session to finish", "do not start it"], "concurrency",
                    _ident("concurrency", f"sessions {ctx.session}"))


def mr(event: dict, ctx) -> Decision:
    """Who may merge, and what must be true first. Only a Bash command that merges is looked at (`mr.classify`
    reads the text before anything runs); a check that cannot run never breaks a call.

    While Autonomous Mode is on the gate also looks at tags, releases and publishing to a store or registry."""
    auto = _sibling("stops").on(ctx.settings)
    if event["tool"] != "Bash" and not auto:
        return Decision(gate="mr")
    merged = None
    try:
        if not auto:
            return _mr(event, ctx)
        merged = _mr(event, ctx) if event["tool"] == "Bash" else Decision(gate="mr")
        return _with_releases(merged, _releases(event, ctx), ctx)
    except Exception as exc:
        what = f"{type(exc).__name__}: {str(exc)[:200]}"
        if merged is not None:  # the release reading failed: what the merge check decided is kept
            _sibling("notices").add("failed:release", f"Orchestra's release check failed ({what}).")
            if getattr(ctx, "incomplete", False):  # files of the plugin's own did not load: that alone adds no ask
                return merged
            return _release_unread(merged, event, what, ctx)
        try:
            looks = _sibling("mr").classify(str(event["input"].get("command", "")))
        except Exception:
            looks = None
        _sibling("notices").add("failed:mr", f"Orchestra's merge check failed ({what}).")
        if not looks:
            return Decision(gate="mr")
        return Decision(_stop(_mode(ctx, "mr"), "ask"), f"{looks['what']}: the merge check failed ({what})",
                        _notify(ctx, "mr"), ["merge it", "do not merge it"], "mr",
                        _ident("mr", str(event["input"].get("command", ""))))


def _release_unread(merged: Decision, event: dict, what: str, ctx) -> Decision:
    """The decision when what a call releases could not be read: the stronger of the merge decision and an ask."""
    action = _stop(_mode(ctx, "mr"), "ask")
    failed = f"the release check failed ({what})"
    reason = f"{merged.reason}; and {failed}" if merged.action != "allow" else failed
    # always an id of its own, for this exact call: a yes given for the merge alone does not answer it
    ident = _ident("mr", f"release unread {merged.id} {_whole(event)}")
    if STRENGTH[merged.action] >= STRENGTH[action] and merged.action != "allow":
        return Decision(merged.action, reason, merged.notify, merged.options, "mr", ident)
    return Decision(action, reason, _notify(ctx, "mr"), ["go ahead", "do not do it"], "mr", ident)


def _mr(event: dict, ctx) -> Decision:
    command = str(event["input"].get("command", ""))
    mod = _sibling("mr")
    run = getattr(ctx, "run", None)
    workdir = mod.command_dir(command, (getattr(ctx, "payload", None) or {}).get("cwd") or ctx.project)
    unread = []

    def branch():
        found = mod.git_branch(workdir, run)
        if found is None:
            unread.append(True)
        return found

    info = mod.classify(command, ctx.settings.get("gates.mr.default_branches"), branch)
    green = None  # Autonomous Mode, merging unticked: what a plain pull request merge was read to be
    if mod.merge_unticked(ctx.settings):
        cwd = _cwd(ctx)
        if mod.only_quotes(command, cwd) or mod.only_looks(command, cwd):
            return Decision(gate="mr")
        merges = bool(info) and info["what"].endswith("merge")
        green = mod.plain_merge(command, cwd)
        if green and merges:
            workdir = Path(green["folder"])
        elif merges or mod.mentions_merge(command):
            action = "deny" if _mode(ctx, "mr") == "enforce" else "ask"
            hint = _sibling("hints").merge(command, ctx) if action == "ask" else ""
            return Decision(action,
                            "the command names a pull request merge and is not one plain merge step, so its checks "
                            f"cannot be read (run the merge on its own: gh pr merge <number>){hint}",
                            _notify(ctx, "mr"), ["merge it", "do not merge it"], "mr",
                            _ident("mr", f"unread {workdir} {command}"))
        else:
            green = None
    if info is None and unread:  # a push that names no branch, and git would not say which one is checked out
        reason = "git push: git could not say which branch this updates, so it may be a default branch"
        _sibling("notices").add("mr-branch-unknown", f"Orchestra's merge check: {reason}.")
        return Decision(_stop(_mode(ctx, "mr"), "ask"), reason, _notify(ctx, "mr"), ["push it", "do not push it"],
                        "mr", _ident("mr", f"unknown branch {workdir} {command}"))
    if info is None:
        return Decision(gate="mr")
    asked = {**info, **green, "green": True} if green else info
    verdict = mod.decide(asked, ctx.settings, workdir, getattr(ctx, "sources", None), run,
                         getattr(ctx, "foundry_dirs", None))
    ident = _ident("mr", mod.action_key(info, workdir, mod.git_branch(workdir, run)))
    if verdict.get("unchecked"):  # Autonomous Mode, merging unticked: this asks where the gate would only warn
        action = "deny" if _mode(ctx, "mr") == "enforce" else "ask"
        return Decision(action, verdict["reason"], _notify(ctx, "mr"), verdict["options"], "mr", ident)
    if verdict["action"] == "allow":
        if verdict.get("lifted"):  # Autonomous Mode, merging unticked: who may merge is a warning, and logged
            return Decision("warn", f"{verdict['reason']}; Autonomous Mode does not ask who may merge",
                            _notify(ctx, "mr"), [], "mr", ident)
        return Decision("allow", verdict["reason"], _notify(ctx, "mr"), [], "mr", ident)
    return Decision(_stop(_mode(ctx, "mr"), "ask"), verdict["reason"], _notify(ctx, "mr"), verdict["options"], "mr",
                    ident)


def _releases(event: dict, ctx) -> list:
    """What a call releases that this gate is to stop or log, as (kind, step text). What another gate already asks
    about is left to it, so that one yes is enough."""
    mod = _sibling("stops")
    raw = str(event["input"].get("command", "")) if event["tool"] == "Bash" else ""
    try:
        found = mod.releases(event, scrub_text(raw), _cwd(ctx))
    except Exception:  # what cannot be read asks
        found = [("merge", " ".join(raw.split()))]
    stopping = ("ask", "enforce")
    out = []
    for kind, step in found:
        if kind == "release_delete" and _mode(ctx, "destructive") in stopping \
                and not (ctx.settings.get("gates.destructive.allow_in_worktree") and _in_worktree(ctx.project)):
            continue
        if kind == "registry" and _mode(ctx, "outward") in stopping \
                and ctx.settings.get("gates.outward.publish") != "allow":
            continue
        out.append((kind, step))
    return out


def _with_releases(merged: Decision, found: list, ctx) -> Decision:
    """The merge decision, with what the call also releases."""
    if not found:
        return merged
    mod = _sibling("stops")
    action = _stop(_mode(ctx, "mr"), "ask")
    # with the stop unticked a release is logged; a merge whose checks cannot be read still asks
    if not mod.ticked(ctx.settings, "merging") and not any(kind == "merge" for kind, _ in found) \
            and STRENGTH[action] > STRENGTH["warn"]:
        action = "warn"
    what = "merges with checks that cannot be read" if any(k == "merge" for k, _ in found) else "releases something"
    parts = sorted({step for _, step in found})
    key = "\0".join(parts)
    reason = f"the call {what} ({'; '.join(parts)})"
    if STRENGTH[action] < STRENGTH[merged.action]:  # the merge decides; the release only adds to what it says
        return Decision(merged.action, f"{merged.reason}; and {reason}", merged.notify, merged.options, "mr",
                        merged.id, merged.covers)
    if merged.action != "allow":  # one yes for the merge and the release together
        key, reason = f"{merged.id}\0{key}", f"{merged.reason}; and {reason}"
    return Decision(action, reason, _notify(ctx, "mr"), ["go ahead", "do not do it"], "mr", _ident("mr", key))


def scope(event: dict, ctx) -> Decision:
    """Scope is checked by the engine after each draft or fix stage (scope.py), not on a tool call."""
    return Decision(gate="scope")


def budget(event: dict, ctx) -> Decision:
    """Budget is checked by the engine before each stage (cost_gates.py), not on a tool call."""
    return Decision(gate="budget")


def escalation(event: dict, ctx) -> Decision:
    """Escalation is checked by the engine before the step-up (cost_gates.py), not on a tool call."""
    return Decision(gate="escalation")


def fix_round(event: dict, ctx) -> Decision:
    """Fix-round is checked by the engine as the fix rounds start and run out (cost_gates.py), not on a tool call."""
    return Decision(gate="fix_round")


def plan_limit(event: dict, ctx) -> Decision:
    """At the stop level of the 5-hour or weekly plan window, an Agent call for a stage agent (any Agent call in
    enforce mode) asks first. A hook cannot finish a stage, so every at_stop choice asks here. The engine's own stop
    is plan_limit.engine_stop. A reading that cannot be read never breaks a call."""
    if event["tool"] != "Agent":
        return Decision(gate="plan_limit")
    try:
        return _plan_limit(event, ctx)
    except Exception:
        return Decision(gate="plan_limit")


def _plan_limit(event: dict, ctx) -> Decision:
    mod = _sibling("plan_limit")
    mode = _mode(ctx, "plan_limit")
    sub = str(event["input"].get("subagent_type") or "")
    if mode not in mod.STOPPING_MODES or not (mode == "enforce" or _sibling("automation").is_stage_agent(sub)):
        return Decision(gate="plan_limit")
    now = getattr(ctx, "now_ts", None) or time.time()
    snapshot = getattr(ctx, "plan_snapshot", None)
    if snapshot is None:
        snapshot = mod.read_snapshot(ctx.data_dir)
    why = mod.stop_reason(ctx.settings, mod.plan_limit_state(ctx.settings, snapshot, now), now)
    if why is None:
        return Decision(gate="plan_limit")
    return Decision("ask", f"plan limit: {why}", _notify(ctx, "plan_limit"), mod.OPTIONS, "plan_limit",
                    _ident("plan_limit", f"agent {sub} {ctx.session}"))


_PR_COMMAND = re.compile(r"\b(?:gh(?:\s+(?:-R|--repo)[\s=]+\S+)?\s+pr|glab(?:\s+(?:-R|--repo)[\s=]+\S+)?\s+mr)"
                         r"\s+(?:create|new)\b")
_PR_ENDPOINT = re.compile(r"(?:^|[/\s\"'])(?:repos/[^/\s\"']+/[^/\s\"']+/pulls|projects/[^/\s\"']+/merge_requests)"
                          r"/?(?=[\s\"'?]|$)")
_POSTS = (r"-X\s*[\"']?POST|--(?:request|method)[=\s]+[\"']?POST|--data(?:-raw|-binary|-urlencode|-ascii)?|--json"
          r"|--form(?:-string)?|--input|--field|--raw-field|-d|-F")
_CURL_POSTS = re.compile(rf"(?:^|\s)(?:{_POSTS})(?=[\s=\"'@{{]|$|(?<=-d)|(?<=-F))")
_API_POSTS = re.compile(rf"(?:^|\s)(?:{_POSTS}|-f)(?=[\s=\"'@{{]|$|(?<=-d)|(?<=-F)|(?<=-f))")
_GETS = re.compile(r"(?:^|\s)(?:-X|--request|--method)[=\s]*[\"']?GET\b")
_PR_TOOL = re.compile(r"(?:create|open)_?(?:pull_?request|merge_?request|pr)(?:_with_copilot)?", re.I)


def _opens_pr(event: dict) -> str:
    """What a call opens a pull or merge request with, or ""."""
    tool = event["tool"]
    if tool.startswith("mcp__"):
        return tool if _PR_TOOL.fullmatch(tool.split("__")[-1]) else ""
    if tool != "Bash":
        return ""
    for step in _STEPS.split(scrub_text(str(event["input"].get("command", "")))):
        posts = _API_POSTS if re.search(r"\b(?:gh|glab)\s+api\b", step) else (
            _CURL_POSTS if re.search(r"\bcurl\b", step) else None)
        if _PR_COMMAND.search(step) or (posts and _PR_ENDPOINT.search(step) and posts.search(step)
                                        and not _GETS.search(step)):
            return " ".join(step.split())[:200]
    return ""


def pr(event: dict, ctx) -> Decision:
    """With gates.pr.mode at "ask", opening a pull or merge request asks first."""
    what = _opens_pr(event)
    if not what:
        return Decision(gate="pr")
    return Decision("ask", f"opening a pull request asks first (gates.pr.mode): {what}", "conductor",
                    ["open it", "do not open it"], "pr", _ident("pr", _subject(event)))


GATE_FUNCTIONS = {"pr": pr, "question": question,"destructive": destructive, "config": config, "outward": outward,
                  "automation": automation, "concurrency": concurrency, "mr": mr, "scope": scope,
                  "plan_limit": plan_limit, "budget": budget, "escalation": escalation, "fix_round": fix_round}


# ------------------------------------------------------------------ evaluate and record

def evaluate(gate: str, event: dict, ctx) -> Decision:
    """One gate's decision for one tool call. A gate that is not built yet, or is off, allows."""
    if gate not in KNOWN:
        raise ValueError(f"{gate} is not a gate")
    function = GATE_FUNCTIONS.get(gate)
    if function is None or _mode(ctx, gate) == "off":
        return Decision(gate=gate)
    decision = function(event, ctx)
    if decision.action in {"ask", "deny"} and decision.id and _yes(ctx, decision.id):
        return Decision("allow", f"{decision.reason} (approved)", decision.notify, [], gate, decision.id)
    return decision


def _whole(event: dict) -> str:
    """A call as a yes is tied to it: all of it, so a yes never covers a call that differs in anything."""
    return json.dumps(event, sort_keys=True)


def _subject(event: dict) -> str:
    data = event["input"]
    return str(data.get("command") or data.get("file_path") or data.get("notebook_path") or event["tool"])[:200]


def take_approval(ctx, ident: str) -> bool:
    """Whether the user said yes to this call id (a once approval is used up by the answer)."""
    return _take_approval(ctx, ident)


def record(decision: Decision, event: dict, ctx, extra: dict | None = None) -> None:
    """Log a decision that was not a plain allow, count it, and queue it for the conductor.
    `extra` adds fields to the entry (the Resource gate adds its class and the seconds it waited)."""
    if decision.action == "allow" and not decision.id:
        return
    entry = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "session": ctx.session,
             "project": str(ctx.project), "gate": decision.gate, "action": decision.action,
             "tool": event["tool"], "subject": _subject(event), "reason": decision.reason, "id": decision.id,
             "covers": list(decision.covers), **(extra or {})}
    folder = _folder(ctx)
    _append(folder / "log.jsonl", entry)
    if decision.action != "allow" and decision.notify in {"conductor", "digest"}:
        _append(folder / "queue.jsonl", {**entry, "options": decision.options, "notify": decision.notify,
                                         "nested": bool(getattr(ctx, "nested", False))})
    with _locked_state(ctx.data_dir) as state:
        key = f"{decision.gate}.{decision.action}"
        state["counts"][key] = state["counts"].get(key, 0) + 1


def _log(decision: Decision, event: dict, ctx) -> None:
    """`record` inside a check: a log that cannot be written is skipped and the decision stands."""
    try:
        record(decision, event, ctx)
    except Exception as exc:
        _sibling("notices").add("failed:gate-log", "Orchestra could not log a gate decision "
                                f"({type(exc).__name__}: {str(exc)[:200]}); the decision stands.")


_TAMPER = re.compile(r"gates\.py\b.*\b(approve|nested)\b|gates/(state|nested)\.json|approvals/log\.jsonl"
                     r"|leads/[^/\s]+/aside\.jsonl|hook\.py\b.*\b(user-prompt|post-question)\b")


def _tampers(event: dict, cwd: str = ".") -> bool:
    """Whether a call would record an approval itself: only the user's own message may do that. A command that names
    the store or the recording code is let through only when harmless.py can tell it just reads, or writes a
    document about them."""
    data = event["input"]
    if event["tool"] == "Bash":
        command = str(data.get("command", ""))
        try:
            harmless = _sibling("harmless")
            if _TAMPER.search(command):
                return not harmless.only_reads_or_writes_documents(command, cwd)
            return harmless.runs_a_document(command, cwd, _TAMPER)
        except Exception:  # what cannot be judged stays blocked
            return bool(_TAMPER.search(command))
    if event["tool"] in EDIT_TOOLS:
        return "gates/state.json" in str(data.get("file_path") or data.get("notebook_path") or "")
    return False


def asker(data_dir: Path, ident: str) -> dict | None:
    """The log entry of the latest call that asked under this id (its session and project), else None."""
    return _askers(data_dir).get(ident)


def _askers(data_dir: Path) -> dict:
    """id -> the log entry of the latest call that asked under it, from one reading of the gate log."""
    return {entry["id"]: entry for entry in read_lines(Path(data_dir) / "gates" / "log.jsonl")
            if isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"]
            and entry.get("action") in ("ask", "deny")}


def _record_yes(ctx, ident: str, scope: str, how: str, asked: dict | None = None,
                without: set | frozenset = frozenset()) -> bool:
    """Record the user's yes. A run or project yes belongs to the session (and project) that ASKED under this id,
    which is not the session the user answered in when the ask was relayed (a conductor answers for a nested
    session): scoping it to the answering session would never cover the call that asked. `asked` is that call's log
    entry when the caller has read it; the ids in `without` are not covered as steps."""
    session, project = "", ""
    if asked is None:
        asked = asker(ctx.data_dir, ident) or {}
    if scope in {"run", "project"}:
        session = (asked.get("session") or ctx.session) if scope == "run" else ""
        project = (asked.get("project") or str(ctx.project)) if scope == "project" else ""
    # a combined command's yes also covers each of its steps (the asker's `covers`), as one group
    covers = [c for c in (asked.get("covers") or []) if isinstance(c, str) and c not in without]
    return approve(ctx.data_dir, ident, scope, session, project, group=ident, also=covers, how=how,
                   asked_in=str(asked.get("session") or ctx.session))


_APPROVE = re.compile(r"^[ \t]*approve[ \t]+([0-9a-f]{10})(?:[ \t]+(once|run|project))?[ \t]*$", re.I | re.M)
_ID_IN_TEXT = re.compile(r"\bgate call ([0-9a-f]{10})\b", re.I)
_BARE_ID = re.compile(r"(?<![0-9a-z])[0-9a-f]{10}(?![0-9a-z])", re.I)


def approval_from_prompt(prompt: str, ctx) -> str | None:
    """Record the user's yes when their message is `approve <id> [once|run|project]`; return the id, else None."""
    if "<cross-session-message" in (prompt or ""):
        return None  # another session's words (a model's) never record a yes
    found = _APPROVE.search(prompt or "")  # a line of its own anywhere: the app may put text before the message
    if not found:
        return None
    ident, scope = found.group(1).lower(), (found.group(2) or "once").lower()
    return ident if _record_yes(ctx, ident, scope, "message") else None


_TURN_OFF = re.compile(r"\s*turn (?:it off|off autonomous mode)\s*[.!?…]*\s*", re.I)


def off_words(prompt: str, ctx) -> bool:
    """Whether a message is, as a whole, "turn it off" or "turn off Autonomous Mode" (case and end punctuation aside),
    in a project in Autonomous Mode."""
    text = prompt or ""
    if "<cross-session-message" in text or not _TURN_OFF.fullmatch(text):
        return False
    return _sibling("autonomous").state(ctx.data_dir, ctx.project).on


def has_answered(ctx) -> bool:
    """Whether this session's transcript already holds a turn of the assistant's. A transcript that is missing or
    cannot be read holds none."""
    path = (getattr(ctx, "payload", None) or {}).get("transcript_path")
    if not path:
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"assistant"' not in line:
                    continue
                try:
                    if json.loads(line).get("type") == "assistant":
                        return True
                except (ValueError, AttributeError):
                    continue
    except OSError:
        return False
    return False


def off_from_prompt(prompt: str, ctx) -> str | None:
    """The user's yes to turning Autonomous Mode off: their message is the words `off_words` names, and the session has
    already answered once. It is recorded for that change only, and by the same test of whose message it is as
    `approve <id>`. Returns the change's id, else None."""
    if not off_words(prompt, ctx) or not has_answered(ctx):
        return None
    ident = _sibling("autonomous").off_ident(ctx.data_dir, ctx.project)
    return ident if _record_yes(ctx, ident, "once", "message") else None


# Tools whose input becomes a later prompt, or a new session's. The first three are not MCP tools: no other gate looks
# at them.
_WAKES = {"ScheduleWakeup", "CronCreate", "RemoteTrigger"}
_PROMPT_TOOLS = _WAKES | {"create_scheduled_task", "update_scheduled_task", "start_session", "hand_off_to_session",
                          "spawn_task"}


def _texts(value, depth: int = 0):
    """Every piece of text in a tool's input, JSON text opened too."""
    if depth > 8:
        return
    if isinstance(value, str):
        yield value
        if value.lstrip()[:1] in ("{", "["):
            try:
                yield from _texts(json.loads(value), depth + 1)
            except ValueError:
                return
    elif isinstance(value, dict):
        for one in value.values():
            yield from _texts(one, depth + 1)
    elif isinstance(value, list):
        for one in value:
            yield from _texts(one, depth + 1)


def _prompts_a_yes(event: dict, ctx) -> Decision | None:
    """In Autonomous Mode, the refusal of a call that would put the user's words of a yes into a later or new prompt."""
    tool = event["tool"]
    name = tool.split("__")[-1] if tool.startswith("mcp__") else tool
    if name not in _PROMPT_TOOLS or not _sibling("stops").on(ctx.settings):
        return None
    if not any(_TURN_OFF.fullmatch(text) or _APPROVE.search(text) for text in _texts(event["input"])):
        return None
    return Decision("deny", "the call would send the words of the user's yes as a prompt; only the user sends them",
                    "conductor", [], "config", _ident("prompt", json.dumps(event["input"], sort_keys=True)))


def _prefilled(tool_input) -> bool:
    """Whether an AskUserQuestion call carries answers or annotations the model supplied itself."""
    data = tool_input if isinstance(tool_input, dict) else {}
    return bool(data.get("answers")) or bool(data.get("annotations"))


def _answers(response) -> dict:
    """question text -> the answer the user gave, from an AskUserQuestion tool result (dict or text)."""
    if isinstance(response, dict):
        given = response.get("answers")
        if isinstance(given, dict):
            return {str(k): str(v) for k, v in given.items()}
        response = json.dumps(response)
    text = response if isinstance(response, str) else json.dumps(response)
    return {q: a for q, a in re.findall(r'"([^"]+)"="([^"]*)"', text)}


def approvals_from_question(tool_input: dict, tool_response, ctx) -> tuple[list, list]:
    """Record the user's yeses from their real answers to an AskUserQuestion whose questions name `gate call <id>`.
    Returns (the ids recorded, [(id, why not)]).

    Each question stands by itself: it names one id, no other question names that id, and the yes is the user's answer
    to that question. The answer must be one of its options and begin with "Approve" (once by default; "Approve for
    this run" or "Approve for this project" widen it). It comes from the tool's result, which only the user's click can
    fill, never from model text. When in doubt, nothing is recorded."""
    # The app writes the user's answers into the call's own input before this runs, so `answers` here is not a sign
    # of forgery. A model that fills `answers` itself is refused before the call runs (see check()).
    questions = tool_input.get("questions") if isinstance(tool_input, dict) else None
    questions = questions if isinstance(questions, list) else []
    texts = [str(q.get("question", "")) if isinstance(q, dict) else "" for q in questions]
    called = [[i.lower() for i in _ID_IN_TEXT.findall(text)] for text in texts]
    tokens = [[i.lower() for i in _BARE_ID.findall(text)] for text in texts]
    askers = _askers(ctx.data_dir) if any(tokens) else {}  # the gate log is read once
    known = set(askers).union(*called)
    names = [list(dict.fromkeys(called[n] + [t for t in tokens[n] if t in known])) for n in range(len(texts))]
    uses = [i for one in names for i in one]
    # a result that is not the tool's own `answers` is read from text, where one question's words could pass for
    # another's answer: it is read only for a card of one question
    readable = len(questions) == 1 or (isinstance(tool_response, dict)
                                       and isinstance(tool_response.get("answers"), dict))
    answers = _answers(tool_response) if readable else {}
    yes, missed = {}, {}  # id -> (question number, scope); id -> why not
    for n, named in enumerate(names):
        if not named:
            continue
        options = questions[n].get("options")
        labels = {str(o.get("label", "")).strip() for o in options if isinstance(o, dict)} \
            if isinstance(options, list) else set()
        answer = answers.get(texts[n], "").strip()
        low = answer.lower()
        if texts.count(texts[n]) > 1:
            why = "two questions have the same text"
        elif len(named) > 1:
            why = "its question names more than one gate call"
        elif uses.count(named[0]) > 1:
            why = "more than one question names it"
        elif named[0] not in called[n]:
            why = "its question does not name it with the words gate call"
        elif not readable:
            why = "the answers came back as text, which is read only for a card of one question"
        elif not low.startswith("approve") or answer not in labels:
            why = "the answer was not one of its options that begins with Approve"
        elif any(t.lower() != named[0] for t in _BARE_ID.findall(answer)):
            why = "the answer chosen names another gate call"
        else:
            yes[named[0]] = (n, "run" if "run" in low else "project" if "project" in low else "once")
            continue
        for ident in named:
            missed.setdefault(ident, why)
    # a yes to a combined call also covers its steps, but never one the card names or speaks of without a yes: each
    # id on the card is answered by its own question alone
    said_yes = {n for n, _ in yes.values()}
    spoken = set(uses).union(*[found for n, found in enumerate(tokens) if n not in said_yes])
    recorded = []
    for ident, (_, scope) in yes.items():
        try:
            if _record_yes(ctx, ident, scope, "question", asked=askers.get(ident, {}), without=spoken - {ident}):
                recorded.append(ident)
            else:
                missed[ident] = "Orchestra could not record it"
        except Exception as exc:  # one that fails leaves the others their yes
            missed[ident] = f"Orchestra could not finish recording it: {type(exc).__name__}"
    return recorded, list(missed.items())


def approval_from_question(tool_input: dict, tool_response, ctx) -> str | None:
    """`approvals_from_question`, as the first id recorded or None."""
    recorded, _ = approvals_from_question(tool_input, tool_response, ctx)
    return recorded[0] if recorded else None


# ------------------------------------------------------------------ the release limit (Autonomous Mode)

# Tools that start a session. A new stage is an Agent call for a stage agent; a new ticket is checked where it is
# taken (`nest next`, `nest hand-over`), and the engine checks before each of its own stages.
_SESSION_STARTS = ("start_session", "hand_off_to_session", "spawn_task")


# Sub-agents that do whatever work they are given; "" is an Agent call that names none.
_GENERAL_AGENTS = {"", "general-purpose", "claude", "fork"}
# `claude` commands that start no work.
_CLAUDE_LOOKS = {"--version", "-v", "--help", "-h", "mcp", "plugin", "plugins", "auth", "config", "doctor", "update",
                 "install"}


def starts(event: dict, ctx) -> str:
    """What a call starts that the release limit holds, or ""."""
    tool = event["tool"]
    if tool.startswith("mcp__") and tool.split("__")[-1] in _SESSION_STARTS:
        return "a new session"
    if tool == "Agent":
        agent = event["input"].get("subagent_type")
        if is_stage(agent):
            return "a new stage"
        return "a general-purpose sub-agent" if str(agent or "") in _GENERAL_AGENTS else ""
    if not (_sibling("stops").on(ctx.settings) or _release_cap(ctx.settings)):
        return ""
    if tool in RELAY_TOOLS:
        return "work sent to another session" if _gives_work(event, ctx) else ""
    if tool == "Bash" and _runs_claude(str(event["input"].get("command", "")), _cwd(ctx)):
        return "a claude session from a shell"
    return ""


def _runs_claude(command: str, cwd: str) -> bool:
    if "claude" not in command:
        return False
    try:
        steps = _sibling("stops").steps(scrub_text(command), cwd)
        return any(step.program == "claude" and not (step.args and step.args[0] in _CLAUDE_LOOKS) for step in steps)
    except Exception:  # what cannot be read is held
        return True


def _bare(ident) -> str:
    """A session id as compared here: without the app's `local_` prefix."""
    text = str(ident or "").split(" [")[0].strip()
    return text[len("local_"):] if text.startswith("local_") else text


def _gives_work(event: dict, ctx) -> bool:
    """Whether a message to another session gives it work: one to a Lead or a Drafter, or one the user's own session
    sends. A report to the sender's own Lead or Conductor does not."""
    data = event["input"]
    to = _bare(data.get("to") or data.get("session_id") or data.get("sessionId"))
    if not to:
        return False
    own = {_bare(ctx.session), _bare(os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"))} - {""}
    try:
        parents, workers = _sibling("nest").relatives(ctx.data_dir, ctx.project, own, _bare)
    except Exception:  # what cannot be read is held
        return True
    if to in parents:
        return False
    return to in workers or not getattr(ctx, "nested", False)


_STAGE_PLUGINS = ("foundry:", "charter:", "orchestra:", "compass:", "atelier:")


def is_stage(agent) -> bool:
    """Whether an Agent call starts a stage of one of these plugins; a Digest reader is not one."""
    name = str(agent or "")
    return name.startswith(_STAGE_PLUGINS) and not name.startswith("foundry:digest")


def _release_cap(settings: dict) -> int:
    """gates.budget.release_cap_usd in whole dollars; 0 is none."""
    value = settings.get("gates.budget.release_cap_usd", 0)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _not_counted() -> str:
    try:
        return _sibling("release_budget").NOT_COUNTED
    except Exception:
        return ""


def _release_notice(ctx, found: dict) -> None:
    """One notice at 70 and one at 90 percent of a budget per release, once each per release. It stops nothing."""
    if not getattr(ctx, "tells", True):  # a command's check: nothing would show the notice, so it is not used up
        return
    try:
        limit = found["limit_usd"]
        spent = float(found["counted_usd"])
        reached = [p for p in (70, 90) if limit and spent * 100 >= limit * p]
        folder = Path(ctx.data_dir) / "gates"
        folder.mkdir(parents=True, exist_ok=True)
        new = []
        for percent in reached:
            ident = _ident("release-notice", f"{ctx.project}\0{found['since']}\0{percent}")
            try:
                (folder / f"release-notice-{ident}").open("x").close()
            except FileExistsError:
                continue
            new.append(percent)
        if new:
            _sibling("notices").add(f"release-budget:{new[-1]}",
                                    f"Orchestra: this release has cost ${spent:.2f}, over {new[-1]}% of its "
                                    f"${limit} budget. Nothing is stopped.")
    except Exception:
        _sibling("notices").add("failed:release-notice", "Orchestra could not check the release budget's notices.")


def release_check(what: str, ctx) -> Decision:
    """The release's cost against Autonomous Mode's limit, before `what` starts. At the limit, or with a cost that
    cannot be read: the spending stop ticked asks (a Budget gate at Block blocks), unticked logs and goes on. With the
    mode off, the same count is held against gates.budget.release_cap_usd; with that at 0 nothing is read."""
    stops = _sibling("stops")
    on = stops.on(ctx.settings)
    cap = 0 if on else _release_cap(ctx.settings)
    if not on and not cap:
        return Decision(gate="budget")
    ticked = stops.ticked(ctx.settings, "spending") if on else True
    try:
        mod = _sibling("release_budget")
        found = mod.figures(ctx.data_dir, ctx.project, None if on else cap)
        if not found["at_limit"]:
            if not on:
                _release_notice(ctx, found)
            return Decision(gate="budget")
        said, start, limit = mod.words(found), found["since"], found["limit_usd"]
    except Exception as exc:  # what cannot be read asks
        said, start, limit = (f"the release's cost cannot be read ({type(exc).__name__}: {str(exc)[:200]}), which "
                              "counts as at the limit"), "", cap or ""
    action = ("deny" if _mode(ctx, "budget") == "enforce" else "ask") if ticked else "warn"
    ident = _ident("release", f"{ctx.project}\0{start}\0{limit}")
    command = f'python3 "{Path(__file__).resolve().parents[1] / "orchestra.py"}" --data "{ctx.data_dir}" ' \
              f'--project "{ctx.project}" autonomous'
    reason = (f"release limit: {said}, so {what} does not start by itself; work already running finishes. The user "
              f"can raise the limit (`{command} limit <dollars>`), start a new release (`{command} release start "
              f"--name <name>`) or leave it")
    if not on:
        reason = (f"budget per release: {said}, so {what} does not start by itself; work already running finishes. "
                  f"{_not_counted()} The user can raise gates.budget.release_cap_usd or leave it")
    if action == "warn":
        reason = f"release limit: {said}; the spending stop is unticked, so {what} starts"
    elif action == "ask" and _yes(ctx, ident):
        return Decision("allow", f"{reason} (approved)", _notify(ctx, "budget"), [], "budget", ident)
    return Decision(action, reason, _notify(ctx, "budget"), ["start it anyway", "raise the limit", "do not start it"],
                    "budget", ident)


def release_stop(data_dir, project, settings: dict, what: str, session: str = "") -> str:
    """For what starts outside a tool call (a ticket, an engine stage): why `what` does not start, or "" to go on.
    What it decides is logged like any gate's decision."""
    if switched_off(settings) or not (_sibling("stops").on(settings) or _release_cap(settings)):
        return ""
    ctx = argparse.Namespace(settings=settings, data_dir=Path(data_dir), project=Path(project),
                             session=session or "unknown", nested=False, tells=False)
    decision = release_check(what, ctx)
    try:
        record(decision, {"tool": "start", "input": {"command": what}}, ctx)
    except Exception:
        _sibling("notices").add("failed:release-log", "Orchestra could not log a release limit decision.")
    if decision.action not in ("ask", "deny"):
        return ""
    if decision.action == "deny":
        return f"{decision.reason}. The Budget gate is at Block, so no yes lifts it"
    return (f"{decision.reason}. Ask the user, with `gate call {decision.id}` in the question (options: Approve once, "
            f"Approve for this run, Do not run it), or they send: approve {decision.id}")


def stop_decision(event: dict, ctx) -> Decision | None:
    """Stop everything's refusal of a call, or None. A project not in Autonomous Mode reads no record."""
    stop = _sibling("stop_all")
    if not (stop.marked(ctx.data_dir) or _sibling("stops").on(ctx.settings)):
        return None
    cwd = (getattr(ctx, "payload", None) or {}).get("cwd")
    why = stop.refusal(event["tool"], event["input"], ctx.data_dir, [ctx.project, cwd], getattr(ctx, "session", ""))
    return Decision("deny", why, "conductor", [], "stop", "") if why else None


def check(event: dict, ctx) -> Decision:
    """Run every built gate on one tool call, record what they decided, and return the strongest decision. The checks
    have one time limit; when one did not finish, a call that would go ahead asks instead."""
    box = _sibling("timebox")
    with box.within(box.FILE_LIMIT_S if event["tool"] in EDIT_TOOLS else box.LIMIT_S):
        found = _check(event, ctx)
        # a yes used on this call stands: asking again would spend it and ask without end
        if found.action in ("ask", "deny") or not box.missed() or box.said_yes() \
                or event["tool"] in NEVER_BLOCK | _WAKES:
            return found
        late = Decision("ask", "Orchestra's checks did not finish within their time limit", "conductor",
                        ["run it", "do not run it"], "config",
                        _ident("time", f"{_cwd(ctx)} {_whole(event)}"))
        if _yes(ctx, late.id):
            late = Decision("allow", f"{late.reason} (approved)", late.notify, [], late.gate, late.id)
        _log(late, event, ctx)
        return late


def _check(event: dict, ctx) -> Decision:
    if event["tool"] == "AskUserQuestion" and _prefilled(event.get("input")):
        decision = Decision("deny", "an AskUserQuestion call may not carry answers or annotations: only the user "
                            "answers a question; ask again without them", "conductor", [], "config",
                            _ident("prefilled", _subject(event)))
        _log(decision, event, ctx)
        return decision
    held = stop_decision(event, ctx)
    if held:
        _log(held, event, ctx)
        return held
    refused = _prompts_a_yes(event, ctx)
    if refused:
        _log(refused, event, ctx)
        return refused
    if event["tool"] in _WAKES:
        return Decision()
    if event["tool"] in NEVER_BLOCK:
        what = starts(event, ctx) if event["tool"] in RELAY_TOOLS else ""
        if not what:  # no gate stops a report or a question; only a message that gives work meets the release limit
            return Decision()
        decision = release_check(what, ctx)
        _log(decision, event, ctx)
        return decision
    cwd = str((getattr(ctx, "payload", None) or {}).get("cwd") or ctx.project)
    if _tampers(event, cwd):
        decision = Decision("deny", "approvals are recorded only from the user's own message, never by a tool call",
                            "conductor", [], "config", _ident("tamper", _subject(event)))
        _log(decision, event, ctx)
        return decision
    strongest = Decision()
    cwd = str((getattr(ctx, "payload", None) or {}).get("cwd") or ctx.project)
    guarded = _guard(event, ctx, cwd)
    if guarded:
        _log(guarded, event, ctx)
        if guarded.action == "deny":
            return guarded
        strongest = guarded
    ctx.partial = strongest  # what is decided so far, for a caller whose check fails later on
    for gate in BUILT:
        decision = evaluate(gate, event, ctx)
        _log(decision, event, ctx)
        if STRENGTH[decision.action] > STRENGTH[strongest.action]:
            strongest = ctx.partial = decision
    if strongest.action not in ("ask", "deny"):  # last: a yes to it is used up only when the call may run
        what = starts(event, ctx)
        if what:
            decision = release_check(what, ctx)
            _log(decision, event, ctx)
            if STRENGTH[decision.action] > STRENGTH[strongest.action]:
                strongest = decision
    return strongest


def deny_reason(decision: Decision, ctx) -> str:
    """What the denied model is told to do: relay to the conductor in a nested session, ask the user otherwise."""
    route = ctx.settings.get("gates.question.route", "conductor")
    if decision.action == "deny":
        named = (f" No yes lifts it. If it stopped something harmless, report it as gate call {decision.id}."
                 if decision.id else "")
        return (f"Orchestra gate {decision.gate} blocked this: {decision.reason}. This is a hard stop; "
                f"do not retry it.{named}")
    options = "; ".join(decision.options)
    head = f"Orchestra gate {decision.gate} stopped this call: {decision.reason}."
    if getattr(ctx, "nested", False) and route != "session":
        how = ("You are in a session a conductor started: do not ask the user yourself. Send the conductor, with "
               f"SendMessage, the gate ({decision.gate}), the facts above, your options ({options}) and the one you "
               "recommend, then end your turn. ")
    else:
        how = (f"Ask the user now, with the gate ({decision.gate}), the facts above, your options ({options}) and "
               "the one you recommend. If a conductor session started you, send it all that with SendMessage "
               "instead of asking the user. ")
    try:  # a note that cannot be added never costs the words the yes is given by
        if _sibling("stops").on(ctx.settings):
            how += _sibling("aside").GATE_NOTE + " "
    except Exception:
        pass
    return (f"{head} {how}The user gives a yes by answering the AskUserQuestion you ask (put the words `gate call "
            f"{decision.id}` in the question; options: `Approve once`, `Approve for this run`, `Do not run it`), or by "
            f"sending a line `approve {decision.id}` (add `run` or `project` to widen it); you cannot record it "
            "yourself. Several stopped calls may go on one card, one question each. After that, run the call again; "
            "otherwise do not run it.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record a yes to a call a gate stopped.")
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("approve")
    one.add_argument("id")
    one.add_argument("--data", required=True)
    one.add_argument("--scope", default="once", choices=["once", "run", "project"])
    one.add_argument("--session", default="")
    one.add_argument("--project", default="")
    two = sub.add_parser("nested", help="mark a Claude Code session id as started by a conductor (for the user)")
    two.add_argument("--data", required=True)
    two.add_argument("--session", required=True, help="the Claude Code session id (a UUID), not the local_ id")
    args = parser.parse_args(argv)
    if args.command == "nested":
        mark_nested(Path(args.data).expanduser(), args.session)
        print(f"marked nested: session={args.session}")
        return 0
    if not approve(Path(args.data).expanduser(), args.id, args.scope, args.session, args.project):
        print(" ".join(_sibling("notices").found.values()), file=sys.stderr)
        return 1
    print(f"approved {args.id} ({args.scope})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
