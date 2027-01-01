#!/usr/bin/env python3
"""Run a unittest folder with its test files side by side, every test still run.

    testparts.py <folder> [--parts N] [--timeout SECONDS]

The folder is read as `python3 -m unittest discover -s <folder>` reads it, from the current folder. Each test file then
runs in a process of its own with its own HOME and TMPDIR, N at once (default 6, never more than the cores). It exits 0
only when every file passed and ran as many tests as discovery found; 1 otherwise; 2 when it could not run.

The whole run holds one machine-wide `tests` slot of Orchestra's resource gate, as the settings say: the hook does not
see the commands `nest check` runs, so this script asks itself. Without a slot nothing is run.

Standard library only. No model calls.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ORCHESTRA = SCRIPTS / "orchestra.py"
PARTS = 6
TIMEOUT = 900  # seconds for the tests, the wait for a slot apart
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

# What discovery finds in the folder argv[1]: [file name, number of tests] of each test file, as the last line.
_DISCOVER = """import json, os, sys, unittest
loader, found = unittest.defaultTestLoader, []
load = loader.loadTestsFromModule
def record(module, *args, **kwargs):
    suite = load(module, *args, **kwargs)
    found.append([os.path.basename(module.__file__), suite.countTestCases()])
    return suite
def skipped(suite):  # a file that skips itself while it is imported counts as one test
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            skipped(test)
        elif type(test).__name__ == "ModuleSkipped":
            found.append([test._testMethodName.rsplit(".", 1)[-1] + ".py", 1])
loader.loadTestsFromModule = record
suite = loader.discover(sys.argv[1])
skipped(suite)
if loader.errors:
    sys.exit("\\n".join(loader.errors))
if sum(count for _, count in found) != suite.countTestCases():
    sys.exit("the tests cannot be told apart by file")
print(json.dumps(found))
"""

# Kills the process groups named on its input when the input ends, which it does however this script dies: a SIGKILL of
# `nest check`'s own process group does not reach the parts, which have groups of their own.
_REAPER = """import os, signal, sys
groups = set()
for line in sys.stdin:
    sign, group = line.split()
    (groups.add if sign == "+" else groups.discard)(int(group))
for group in groups:
    try:
        os.killpg(group, signal.SIGKILL)
    except OSError:
        pass
"""


class Processes:
    """Every process group this run started, so that all of them can be killed."""

    def __init__(self):
        self.stopped = threading.Event()
        self._lock = threading.Lock()
        self._live = set()
        self._reaper = subprocess.Popen([sys.executable, "-c", _REAPER], stdin=subprocess.PIPE,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def _tell(self, sign: str, group: int) -> None:
        try:
            self._reaper.stdin.write(f"{sign} {group}\n".encode())
            self._reaper.stdin.flush()
        except (OSError, ValueError):
            pass

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass

    def finish(self, argv: list, deadline: float, **kwargs) -> int | None:
        """The exit code, or None when the time is up or the run was stopped. Whatever the process left behind in its
        group is killed, also after a clean exit."""
        with self._lock:
            left = deadline - time.monotonic()
            if left <= 0 or self.stopped.is_set():
                return None
            proc = subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL, **kwargs)
            self._live.add(proc)
            self._tell("+", proc.pid)
        try:
            return proc.wait(timeout=left)
        except subprocess.TimeoutExpired:
            return None
        finally:
            self._kill(proc)
            proc.wait()
            with self._lock:
                self._live.discard(proc)
                self._tell("-", proc.pid)

    def kill_all(self) -> None:
        self.stopped.set()
        with self._lock:
            for proc in self._live:
                self._kill(proc)

    def close(self) -> None:
        self.kill_all()
        try:
            self._reaper.stdin.close()
            self._reaper.wait(timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            self._reaper.kill()


# ------------------------------------------------------------------------------------------ the resource gate

class GateError(Exception):
    pass


def data_dir() -> Path | None:
    """Orchestra's data folder: the one Claude Code gives, else the installed plugin's. None when there is neither."""
    if os.environ.get("CLAUDE_PLUGIN_DATA"):
        return Path(os.environ["CLAUDE_PLUGIN_DATA"]).expanduser()
    base = Path.home() / ".claude" / "plugins" / "data"
    found = sorted(base.glob("orchestra-*"), key=lambda p: (p.name != "orchestra-orchestra-local", p.name))
    return next((path for path in found if path.is_dir()), None)


def project_dir() -> Path:
    """The repository the current folder is in, whose .claude/orchestra.json applies; else the current folder."""
    here = Path.cwd()
    return next((path for path in (here, *here.parents) if (path / ".git").exists()), here)


def slot(data: Path, words: list) -> dict:
    """`orchestra.py slot ...`, which decides as the gate's hook does."""
    argv = [sys.executable, str(ORCHESTRA), "--data", str(data), "--project", str(project_dir()), "slot", *words]
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3600)
        answer = json.loads(done.stdout.strip())
        if not isinstance(answer, dict):
            raise ValueError("not an object")
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise GateError(f"the resource gate gave no readable answer: {exc}") from None
    return answer


def held_by_the_hook(data: Path) -> bool:
    """Whether the gate's hook already holds a slot for this command. Only when the `gates.resource.classes` setting
    calls this command `tests` (the built-in classes do not) and this session holds a live `tests` lease: asking for a
    second slot would then wait for the first, which lasts until this command ends."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        return False
    sys.path.insert(0, str(SCRIPTS))
    from orchestra_core import resource, settings  # late: needed only here

    values = settings.load(data, project_dir())["values"]
    command = "python3 " + shlex.join(sys.argv)
    if resource.classify(command, values.get("gates.resource.classes")) != "tests":
        return False
    folder = resource.machine_dir(values) / "slots" / "tests"
    for path in folder.glob("tests-*.json"):
        try:
            lease = json.loads(path.read_text())
            if lease["owner"] == session and float(lease["expires"]) > time.time():
                return True
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return False


def take_slot(data: Path) -> str | None:
    """A lease to release after the run, or None when there is none to release (the gate is off, or the hook holds the
    slot). The wait is the gates.resource.wait_seconds setting. Raises GateError. Never an override."""
    if held_by_the_hook(data):
        return None
    answer = slot(data, ["acquire", "--class", "tests", "--owner", f"testparts-{os.getpid()}", "--pid",
                         str(os.getpid()), "--wait", "3000"])
    if "error" in answer:
        raise GateError(f"the resource gate failed: {answer['error']}")
    if answer.get("off") is True:
        return None
    if answer.get("lease"):
        return str(answer["lease"])
    raise GateError(f"no resource slot: {answer.get('reason')}. Nothing was run; try again when the machine is free")


# ---------------------------------------------------------------------------------------------- the tests

def run(folder: str, parts: int, limit: int, scratch: Path, procs: Processes) -> int:
    deadline = time.monotonic() + limit
    homes, temps = scratch / "h", scratch / "t"
    homes.mkdir()
    temps.mkdir()

    def own_env(name: str) -> dict:
        env = {**os.environ, "ORCHESTRA_NO_DIALOG": "1"}  # confirm.py: nothing is asked during tests
        for key, base in (("HOME", homes), ("TMPDIR", temps)):  # short names: a socket's path is limited
            (base / name).mkdir()
            env[key] = str(base / name)
        return env

    listed, errors = scratch / "list.out", scratch / "list.err"
    with open(listed, "wb") as out, open(errors, "wb") as err:
        code = procs.finish([sys.executable, "-c", _DISCOVER, folder], deadline, env=own_env("list"), stdout=out,
                            stderr=err)
    if code != 0:
        print(errors.read_text(errors="replace"), end="")
        print(f"FAIL: the test files of {folder} could not be listed "
              + (f"in {limit} seconds" if code is None else f"(exit code {code})"))
        return 1
    try:
        found = json.loads(listed.read_text(errors="replace").splitlines()[-1])
        modules = [(str(name), int(count)) for name, count in found if count]
    except (ValueError, TypeError, IndexError):
        print("FAIL: the list of test files cannot be read")
        return 1
    if not modules:
        print("FAIL: Ran 0 tests")
        return 1
    names = [name for name, _ in modules]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        print(f"FAIL: two test files are named {', '.join(twice)}")
        return 1

    def part(number: int, name: str) -> tuple:
        """(exit code or None, the number of tests it says it ran or None, its output)."""
        said = scratch / f"p{number}.out"
        with open(said, "wb") as out:
            code = procs.finish([sys.executable, "-m", "unittest", "discover", "-s", folder, "-p", name], deadline,
                                env=own_env(f"p{number}"), stdout=out, stderr=out)
        text = said.read_bytes()
        ran = re.findall(rb"^Ran (\d+) tests? in ", text, re.M)
        return code, int(ran[-1]) if ran else None, text.decode("utf-8", "replace")

    pool = ThreadPoolExecutor(max_workers=parts)
    try:
        futures = [pool.submit(part, number, name) for number, name in enumerate(names, 1)]
        pending = set(futures)
        while pending:  # in steps, so that a signal is seen
            _, pending = wait(pending, timeout=0.2)
        done = [future.result() for future in futures]
    except BaseException:
        procs.kill_all()
        raise
    finally:
        pool.shutdown(wait=True)

    problems = []
    for (name, count), (code, ran, text) in zip(modules, done):
        if code is None:
            problem = f"not done in {limit} seconds"
        elif code:
            problem = f"exit code {code}"
        elif ran is None:
            problem = "unittest did not say how many tests it ran"
        elif ran != count:
            problem = f"ran {ran} of {count} tests"
        else:
            continue
        print(f"----- {name}\n{text.rstrip()}")
        problems.append(f"{name}: {problem}")
    said = [ran for _, ran, _ in done if ran is not None]
    for problem in problems:
        print(f"FAIL: {problem}")
    print(f"{sum(said)} of {sum(count for _, count in modules)} tests in {len(said)} of {len(modules)} files")
    return 1 if problems else 0


def _interrupt(signum, frame):
    for number in SIGNALS:  # a second signal must not stop the cleanup
        signal.signal(number, signal.SIG_IGN)
    raise KeyboardInterrupt


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(prog="testparts.py", description=__doc__.splitlines()[0])
    parser.add_argument("folder", help="the folder `python3 -m unittest discover -s` would be given")
    parser.add_argument("--parts", type=int, default=PARTS, help="test files at once (never more than the cores)")
    parser.add_argument("--timeout", type=int, default=TIMEOUT, help="seconds for all the tests together")
    args = parser.parse_args(argv)
    if args.parts < 1 or args.timeout < 1:
        parser.error("--parts and --timeout are 1 or more")
    if not os.path.isdir(args.folder):
        print(f"could not run: {args.folder} is not a folder", file=sys.stderr)
        return 2
    for number in SIGNALS:
        if number == signal.SIGTERM or signal.getsignal(number) != signal.SIG_IGN:  # nohup stays so
            signal.signal(number, _interrupt)
    lease, data, procs, scratch = None, None, None, None
    try:
        scratch = Path(os.path.realpath(tempfile.mkdtemp(prefix="tp-")))
        data = data_dir() or scratch / "d"  # no data folder: the gate's default settings
        lease = take_slot(data)
        procs = Processes()
        return run(args.folder, min(args.parts, os.cpu_count() or 1), args.timeout, scratch, procs)
    except GateError as exc:
        print(f"could not run: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        print("interrupted: this does not count as a pass", file=sys.stderr)
    except Exception as exc:  # anything unexpected is never a pass
        print(f"could not run: {type(exc).__name__}: {exc}", file=sys.stderr)
    finally:
        if procs:
            procs.close()
        if lease:
            try:
                slot(data, ["release", "--id", lease])
            except GateError as exc:  # the lease dies with this process
                print(f"the slot {lease} was not released: {exc}", file=sys.stderr)
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)
    return 2


if __name__ == "__main__":
    sys.exit(main())
