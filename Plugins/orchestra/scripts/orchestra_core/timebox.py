"""The time limit for the checks the gates make on one tool call.

`within` opens one limit for a whole call. Every program the checks start is started by `run`, which gives it no more
than its own timeout or what is left, whichever is shorter. A check that did not finish is noted, and the gates then
answer with the stricter decision (gates.check). Outside `within` nothing is limited or noted.

`lock` waits for a file lock, and `bounded` runs a piece of work, no longer than what is left.

Standard library only. No model calls.
"""

from __future__ import annotations

import contextlib
import fcntl
import signal
import subprocess
import threading
import time

LIMIT_S = 50.0  # for a call whose hook has 90 s (hooks/hooks.json)
FILE_LIMIT_S = 6.0  # for a file tool, whose hook has 10 s
LOG_WAIT_S = 1.0  # the most a log's lock is waited for
ERROR_LIMIT_S = 2.0  # for the answer to a check that failed, inside what a file tool's hook has left
POLL_S = 0.02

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
    _call = {"end": time.monotonic() + seconds, "missed": False, "yes": False, "busy": False}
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


class Busy(TimeoutError):
    """A file lock was still held when the wait for it ended."""


def lock(handle, log: bool = False) -> None:
    """Take an exclusive flock. Inside `within` the wait ends with the limit, as Busy; a lock that is free is taken
    even when no time is left. A `log`'s lock is waited for only briefly, so the checks keep their time."""
    rest = left()
    if rest is None:
        fcntl.flock(handle, fcntl.LOCK_EX)
        return
    if log:
        rest = 0.0 if _call["busy"] else min(LOG_WAIT_S, rest / 2)
    end = time.monotonic() + rest
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= end:
                if log:
                    _call["busy"] = True  # one wait a call is enough
                raise Busy("another process kept the file locked") from None
            time.sleep(POLL_S)


@contextlib.contextmanager
def bounded():
    """End the work inside, as TimeoutError, when the limit runs out; for work that starts no program and takes no
    timeout of its own. Outside `within`, and off the main thread, nothing is limited."""
    rest = left()
    if rest is None or threading.current_thread() is not threading.main_thread():
        yield
        return

    class Out(BaseException):  # not an Exception: the work must not swallow it
        pass

    armed = True

    def stop(*_):
        if armed:
            raise Out

    before = signal.signal(signal.SIGALRM, stop)
    try:
        signal.setitimer(signal.ITIMER_REAL, max(rest, 0.001))
        yield
    except Out:
        miss()
        raise TimeoutError("the time limit ran out") from None
    finally:
        armed = False
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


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
