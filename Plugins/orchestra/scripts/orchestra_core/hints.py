"""Words added to a stop in Autonomous Mode that the form of a command caused: what kept it from being checked, and
how to write it. They change no decision, and each answers "" for anything else, and on any doubt or error.

A hook that runs past its time is ended and its call is not held, so the words have a short time of their own: all
that is read for one call's words is left unsaid once BUDGET_S is spent, whatever is still being read.

Standard library only. No model calls.
"""

from __future__ import annotations

import re
import shlex
import threading
import time

from . import gates, mr, routine, timebox
from . import stops as recognise

_SPLIT = re.compile(r"&&|\|\||;|\n")
_MOVES = ("cd", "pushd", "popd")
_MOST = 3  # the most steps of one call that are read again
BUDGET_S = 4.0  # all the time the words of one call may add

SEVERAL = "run each push, merge, branch delete, worktree removal or cleanup as a call of its own"
VARIABLE = ("write the folder as a literal full path, not as a variable or other text the shell has to work out "
            "first")
FETCH = ("the main branch's newest commit on GitHub is not in this repository, so the branch could not be compared "
         "with it: fetch first")


def _bounded(ctx, read) -> str:
    """What `read(deadline)` says, or "" when it fails or the call's time for words runs out first. What is still being
    read then is left behind: it only reads, and the process does not wait for it."""
    try:
        left = getattr(ctx, "hint_left", BUDGET_S)
        rest = timebox.left()  # the words count under the call's one limit too
        now = left if rest is None else min(left, rest)
        if now <= 0:
            return ""
        started = time.monotonic()
        deadline, said = started + now, []

        def run():
            try:
                said.append(read(deadline))
            except Exception:
                pass

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(now)
        ctx.hint_left = left - (time.monotonic() - started)
        return said[0] if said and time.monotonic() < deadline else ""
    except Exception:
        return ""


def _in_time(deadline: float) -> None:
    """Before each further check: nothing more is read once the time is spent."""
    if time.monotonic() >= deadline:
        raise TimeoutError


def _words(causes: list) -> str:
    if not causes:
        return ""
    return f"; the form of the command kept it from being checked: {'; '.join(causes)}. It is then checked again"


def _unresolved(text: str) -> bool:
    return "$" in text or "`" in text


def _pieces(raw: str) -> tuple:
    """(a leading `cd <folder>` or "", the other steps) of a command; ("", []) where it cannot be split safely."""
    if "<<" in raw or "\\\n" in raw:
        return "", []
    pieces = [piece.strip() for piece in _SPLIT.split(raw.strip()) if piece.strip()]
    lead = ""
    if pieces and pieces[0].startswith("cd "):
        lead = pieces.pop(0)
    if any(piece.split()[0] in _MOVES for piece in pieces):
        return "", []
    return lead, pieces


def _sends_out(raw: str, ctx) -> bool:
    """Whether the call also sends something out or releases: then nothing is said about its form."""
    text, cwd = gates.scrub_text(raw), gates._cwd(ctx)
    event = {"tool": "Bash", "input": {"command": raw}}
    found, _ = recognise.leaves(event, text, cwd, str(ctx.project), ctx.settings.get("gates.outward.allow_repos", []))
    return bool(found) or bool(recognise.releases(event, text, cwd))


def _destroys(command: str, ctx) -> bool:
    event = {"tool": "Bash", "input": {"command": command}}
    return bool(gates._destructive_steps(gates.scrub_text(command), gates._script_view(command), ctx)
                or gates._wider_destructive(event, ctx, command, []))


def _passes(command: str, ctx, deadline: float) -> list | None:
    """What of its form keeps one routine step from running: [] when nothing does, None when that is not the reason."""
    _in_time(deadline)
    if routine.command(command, ctx):
        return []
    _in_time(deadline)
    if routine.unfetched(command, ctx):
        return [FETCH]
    return None


def _variable_folder(lead: str, piece: str, ctx, deadline: float) -> list | None:
    """The causes when the folder of a routine Git step is unresolved text and the rest of it can be read, else None.
    A removal of files by an unresolved path gets none: nothing shows whether it would need the user."""
    words = shlex.split(piece)
    moved = _unresolved(lead)
    if words[:1] != ["git"]:
        return None
    if words[1:2] == ["-C"] and len(words) > 3 and _unresolved(words[2]):
        words, moved = ["git", *words[3:]], True
    if not moved or any(_unresolved(word) for word in words):
        return None
    # a worktree named relative to the unknown folder cannot be judged
    if words[1:3] == ["worktree", "remove"] and not words[-1].startswith("/"):
        return None
    # the step is judged as it reads from the session's own folder: what needs the user there gets no words
    rest = _passes(shlex.join(words), ctx, deadline)
    return None if rest is None else [VARIABLE, *rest]


def destructive(raw: str, ctx) -> str:
    """For a "can't be undone" question about a Bash command. Said only when every step of it that cannot be undone is
    a routine step that the command's form alone, as far as can be read, kept from being checked."""
    def read(deadline):
        # with the stop unticked, or a record that cannot be trusted, no routine step is checked whatever its form
        if not routine._holds(ctx, "irreversible"):
            return ""
        lead, pieces = _pieces(raw)
        steps = []
        for piece in pieces:
            _in_time(deadline)
            whole = f"{lead} && {piece}" if lead else piece
            if _destroys(whole, ctx):
                steps.append((piece, whole))
                if len(steps) > _MOST:
                    return ""
        _in_time(deadline)
        if not steps or _sends_out(raw, ctx):
            return ""
        causes: list = []
        for piece, whole in steps:
            found = None if _unresolved(lead) else _passes(whole, ctx, deadline)
            if found is None:
                found = _variable_folder(lead, piece, ctx, deadline)
            if found is None:
                return ""
            causes += found
        # every step reads as routine on its own, so what is left is that they came together
        if len(pieces) > 1 or (lead and not causes):
            causes.insert(0, SEVERAL)
        return _words(list(dict.fromkeys(causes)))

    return _bounded(ctx, read)


def merge(raw: str, ctx) -> str:
    """For a merge that asks because it is not one plain merge step (the merging stop unticked)."""
    def read(deadline):
        lead, pieces = _pieces(raw)
        cwd = gates._cwd(ctx)
        merges = [piece for piece in pieces if mr.mentions_merge(piece) and not mr.only_looks(piece, cwd)]
        _in_time(deadline)
        if not merges or _sends_out(raw, ctx):
            return ""
        for piece in merges:
            _in_time(deadline)
            whole = f"{lead} && {piece}" if lead and not _unresolved(lead) else piece
            if "--admin" in piece or not mr.plain_merge(whole, cwd):
                return ""
        causes = [SEVERAL] if len(pieces) > 1 else []
        if _unresolved(lead):
            causes.append(VARIABLE)
        elif lead and not causes and not mr.plain_merge(raw, cwd):
            causes.append(SEVERAL)
        return _words(causes)

    return _bounded(ctx, read)


def pull_request(raw: str, hits: list, ctx) -> str:
    """For a question about a pull request whose folder cannot be read, in a project whose own pull requests do not
    ask. `hits` is the Outward gate's [(action, category, step)]."""
    def read(deadline):
        if not hits or not all(category == "post" and gates._flat(step).split()[:3] == ["gh", "pr", "create"]
                               for _, category, step in hits):
            return ""
        found = [step for step in recognise.steps(gates.scrub_text(raw), gates._cwd(ctx))
                 if step.program == "gh" and step.plain()[:2] == ["pr", "create"]]
        _in_time(deadline)
        if not any(_unresolved(step.cwd) for step in found) or not recognise._own_repository(str(ctx.project), None):
            return ""
        for step in found:
            _in_time(deadline)
            if recognise._named_repo(step.args) is not None:
                return ""
            if not _unresolved(step.cwd) and not recognise._own_repository(step.cwd, None):
                return ""
        return _words([VARIABLE])

    return _bounded(ctx, read)
