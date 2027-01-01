"""The time limit for the checks the gates make on one tool call.

`within` opens one limit for a whole call. Every program the checks start is started by `run`, which gives it no more
than its own timeout or what is left, whichever is shorter. A check that did not finish is noted, and the gates then
answer with the stricter decision (gates.check). Outside `within` nothing is limited or noted.

Standard library only. No model calls.
"""

from __future__ import annotations

import contextlib
import subprocess
import time

LIMIT_S = 50.0  # for a call whose hook has 90 s (hooks/hooks.json)
FILE_LIMIT_S = 6.0  # for a file tool, whose hook has 10 s

_call: dict | None = None  # one hook process checks one tool call


class Spent(subprocess.TimeoutExpired):
    """No time is left to start another program; handled as a program that took too long."""


@contextlib.contextmanager
def within(seconds: float):
    """One limit for everything inside. Inside an open limit, that one holds."""
    global _call
    if _call is not None:
        yield
        return
    _call = {"end": time.monotonic() + seconds, "missed": False, "yes": False}
    try:
        yield
    finally:
        _call = None


def left() -> float | None:
    """The seconds left, or None when no limit is open."""
    return None if _call is None else max(0.0, _call["end"] - time.monotonic())


def miss() -> None:
    if _call is not None:
        _call["missed"] = True


def missed() -> bool:
    """Whether a check did not finish, or the time is spent."""
    return _call is not None and (_call["missed"] or left() <= 0)


def used_yes() -> None:
    """Note that a yes of the user's answered part of this call."""
    if _call is not None:
        _call["yes"] = True


def said_yes() -> bool:
    return _call is not None and _call["yes"]


def run(argv: list, *, timeout: float, **kwargs) -> subprocess.CompletedProcess:
    """`subprocess.run` with the timeout capped by what is left."""
    rest = left()
    if rest is not None:
        if rest <= 0:
            miss()
            raise Spent(argv, 0)
        timeout = min(timeout, rest)
    try:
        return subprocess.run(argv, timeout=timeout, **kwargs)
    except subprocess.TimeoutExpired:
        miss()
        raise
