#!/usr/bin/env python3
"""Run this repository's checks on this computer, on a clean copy of one commit merged with the current main.

    ci.py run <pull request number | commit sha> [--main SHA] [--jobs N] [--home DIR] [--repo DIR]
              [--orchestra-data DIR] [--no-mark]
    ci.py verify <pull request number> [--repo DIR] [--home DIR]
    ci.py install [--repo DIR] [--orchestra-data DIR]
    ci.py clean-branches [--dry-run] [--repo DIR] [--orchestra-data DIR]

Exit codes: 0 pass, 1 not a pass, 2 refused, interrupted or could not run at all, 75 not a pass only because no
resource slot was free (every check that did not pass got none; the last line then starts `no resource slot`).

run: everything happens in a run folder of its own. The working files of --repo are never read or written. A pull
request from another repository is refused. After a finished run it posts ONE commit status on the checked head
commit, with the user's own gh: context `local-ci`, state success or failure, and a count such as `6/6 checks passed`
(nothing else). Nothing is posted with --main, with --no-mark or after an interrupt, and a success is posted only by a
ci.py that equals scripts/ci.py of the main that was checked.

verify: passes only if a saved result of the pull request's newest head, merged with the current origin/main, passed.
It reads no commit status and posts nothing.

install: fast-forwards the main checkout's branch main to origin's, and leaves uncommitted, untracked and submodule
changes as they are. When the fast-forward added or changed a file under Plugins/*/agents/, one line says that open
Claude sessions need a reload to know the new agent types. It then runs clean-branches. Neither of the two changes
install's exit code.

clean-branches: deletes, here and on origin, each branch whose work is finished: its tip is in origin's main, or a pull
request from this repository into main was merged at exactly that tip. It keeps main, the branch at HEAD, a branch some worktree
holds, one an open pull request uses, the last branch of an Orchestra Drafter, a young branch with nothing of its
own, and <prefix>/chore/base-<job> while <prefix>/chore/work-<job> exists or that job is open in Orchestra. When any of that cannot be read, nothing is deleted. Each deletion is written to clean-branches.log in Orchestra's
data folder first: `git branch <name> <commit>` brings a branch back.

This script never merges a pull request and never approves. The only thing it pushes is that deletion of a branch.
"""
from __future__ import annotations

import argparse
import contextlib
import getpass
import hashlib
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

TIMEOUT = 900       # seconds for one check, all its steps together
GATE_RETRY = 30     # seconds between two requests for a resource slot
GATE_LIMIT = 1200   # seconds a step waits for a slot before its check is an error
ORCHESTRA = Path(__file__).resolve().parents[1] / "Plugins/orchestra/scripts/orchestra.py"
GITHUB_USED = "GitHub used Linux, Python 3.12 and Node 22"
SELF = Path(__file__).read_bytes()  # the code that is running, read once, before anything can change the file
MARK = "local-ci"   # the context of the commit status
BENCH = re.compile(r"bench/([^ ]*/)?run\.(sh|py)")
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
ORCHESTRA_DATA = ".claude/plugins/data/orchestra-orchestra-local"  # under the user's home folder
PR_LIMIT = 5000     # a list of pull requests this long may be cut off, so clean-branches does not rely on it
YOUNG = 3600        # seconds a branch with nothing of its own is kept
STALE_DAYS = 14     # an unmerged branch whose tip is older than this is named


# ---------------------------------------------------------------------------------------------- the checks

@dataclass(frozen=True)
class Step:
    argv: tuple
    cwd: str = "."
    node: bool = False    # holds a "node" slot of Orchestra's resource gate while it runs
    store: bool = False   # the counsel-review store check: its own workspace, and its JSON is read
    parts: int = 0        # a unittest step: each test file in a process of its own, this many at once (0: one process)


@dataclass(frozen=True)
class Check:
    name: str
    paths: tuple
    steps: tuple
    github: bool = True


def _py(*words: str, cwd: str = ".") -> Step:
    return Step(("python3", *words), cwd)


_UNIT = ("-m", "unittest", "discover", "-s")
_NPM_CI = ("npm", "ci", "--no-audit", "--no-fund")
_PLUGIN_PATHS = ("Plugins/**", ".github/workflows/plugin-tests.yml")


def _plugin(name: str) -> Check:
    folder = f"Plugins/{name}"
    steps = [Step(("python3", *_UNIT, "tests"), folder, parts=6 if name == "foundry" else 0)]
    if name == "charter":
        steps.append(_py("tests/run.py", cwd=folder))
    return Check(f"plugin tests ({name})", _PLUGIN_PATHS, tuple(steps))


# A plugin with many tests runs them in parts, side by side.
CHECKS = (
    Check("context budget",
          ("Plugins/**", "Skills/**", ".claude/orchestra/checks/check_context_budget.py",
           ".claude/orchestra/context-budget.json", ".github/workflows/context-budget.yml"),
          (_py(".claude/orchestra/checks/check_context_budget.py"),)),
    Check("counsel-review store", ("Store/counsel-review/**",),
          (Step(("python3", "<scripts>/counsel.py", "store", "check", "pr/Store/counsel-review",
                 "--main", "base/Store/counsel-review"), store=True),)),
    Check("ink",
          ("Ink/**", "Plugins/*/vendor/ink/**", "Plugins/*/app/vendor/ink/**", "Plugins/*/vendor/ink-mod/**",
           "Plugins/*/vendor/ink-server/**", ".github/workflows/ink.yml"),
          (Step(_NPM_CI, "Ink", node=True),
           Step(("npm", "run", "build"), "Ink", node=True),
           Step(("node", "Ink/scripts/sync.mjs", "--check")),
           Step(("node", "Ink/scripts/sync.mjs", "--mod", "--check")),
           Step(("node", "Ink/scripts/sync.mjs", "--server", "--check")),
           _py(*_UNIT, "Ink/server/tests"),
           _py(*_UNIT, "Ink/templates/mcp-server/tests"))),
    Check("orchestra typecheck", ("Plugins/orchestra/**",),
          (Step(_NPM_CI, "Plugins/orchestra/app", node=True),
           Step(("app/node_modules/.bin/tsc", "-p", "typecheck/tsconfig.json"), "Plugins/orchestra"))),
    *(_plugin(p) for p in ("orchestra", "foundry", "charter", "atelier", "compass")),
    # NOT from GitHub: no workflow runs this one. It tests this script and its neighbours.
    Check("local checks", ("scripts/**",), (_py(*_UNIT, "scripts/tests"),), github=False),
)


def glob_regex(glob: str) -> re.Pattern:
    """A workflow path filter: `**` matches anything, `*` anything but `/`; the whole path must match."""
    parts = re.split(r"(\*\*|\*)", glob)
    return re.compile("".join(".*" if p == "**" else "[^/]*" if p == "*" else re.escape(p) for p in parts), re.S)


def select(changed: list) -> list:
    return [c for c in CHECKS if any(glob_regex(g).fullmatch(f) for g in c.paths for f in changed)]


# ---------------------------------------------------------------------------------------- verdict and results

def verdict(selected: list, checks: list) -> str:
    """`pass` only when every selected check has a result and every result is exactly `pass`."""
    names = [c.get("name") for c in checks]
    complete = len(names) == len(set(names)) and set(selected) == set(names)
    return "pass" if complete and all(c.get("status") == "pass" for c in checks) else "fail"


def result_path(home: Path, head: str, main: str) -> Path:
    return Path(home) / "results" / f"{head}-{main}.json"


def save_result(home: Path, record: dict) -> None:
    path = result_path(home, record["head"], record["main"])
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(record, out, indent=2)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def load_result(home: Path, head: str, main: str) -> dict | None:
    """The saved result of this commit merged with this main (full shas), or None."""
    try:
        record = json.loads(result_path(home, head, main).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("head") != head or record.get("main") != main:
        return None
    return record


def passed(result: dict | None) -> bool:
    try:
        return (result["state"] == "done" and result["result"] == "pass"
                and verdict(result["selected"], result["checks"]) == "pass")
    except (KeyError, TypeError, AttributeError):
        return False


# ---------------------------------------------------------------------------------------------------- git

class Refused(Exception):
    pass


def _own_env() -> dict:
    """The user's environment for this script's own git and gh, without what would point them elsewhere."""
    drop = {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
            "GIT_NAMESPACE", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GH_REPO"}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _command(argv: list, cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, cwd=cwd, env=_own_env(), stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="surrogateescape", timeout=900)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Refused(f"{argv[0]} could not run: {exc}") from None


def git(folder: Path, *words: str) -> subprocess.CompletedProcess:
    return _command(["git", "-c", "core.hooksPath=/dev/null", "-C", str(folder), *words])


def git_out(folder: Path, *words: str) -> str:
    done = git(folder, *words)
    if done.returncode:
        raise Refused(f"git {' '.join(words)} failed: {done.stderr.strip()}")
    return done.stdout


def commit_of(clone: Path, name: str) -> str:
    done = git(clone, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}")
    if done.returncode:
        raise Refused(f"there is no commit {name} in the origin repository")
    full = done.stdout.strip()
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", name) and not full.startswith(name.lower()):
        raise Refused(f"{name} names a branch or tag, not the commit with that sha")
    return full


def origin_url(repo: Path) -> str:
    url = git_out(repo, "remote", "get-url", "origin").strip()
    if not url:
        raise Refused(f"{repo} has no origin URL")
    local = repo / url
    return str(local.resolve()) if ":" not in url and local.is_dir() else url


def resolve_pull_request(clone: Path, number: int) -> str:
    done = _command(["gh", "pr", "view", str(number), "--json",
                     "number,headRefOid,isCrossRepository,baseRefName,state"], cwd=clone)
    if done.returncode:
        raise Refused(f"gh could not read pull request {number}: {done.stderr.strip()}")
    try:
        info = json.loads(done.stdout)
        cross, base, oid = info.get("isCrossRepository"), info.get("baseRefName"), info.get("headRefOid")
    except (ValueError, AttributeError):
        raise Refused(f"gh gave no readable answer for pull request {number}") from None
    if cross is not False:
        raise Refused(f"pull request {number} comes from another repository, or gh does not say it does not")
    if base != "main":
        raise Refused(f"pull request {number} is against {base!r}, not main")
    git_out(clone, "fetch", "--quiet", "origin", f"refs/pull/{number}/head")
    head = commit_of(clone, "FETCH_HEAD")
    if head != oid:
        raise Refused(f"pull request {number}: its head ref is {head}, but gh says {oid}")
    return head


def resolve_commit(clone: Path, sha: str) -> str:
    head = commit_of(clone, sha)
    branches = git_out(clone, "branch", "-r", "--contains", head).splitlines()
    if not any(line.strip().startswith("origin/") for line in branches):
        raise Refused(f"commit {sha} is on no branch of origin (a commit from a fork is not run)")
    return head


def is_mains_script(clone: Path, main: str) -> bool:
    """Whether the running ci.py is, byte for byte, scripts/ci.py of that main commit. Missing there: no."""
    argv = ["git", "-c", "core.hooksPath=/dev/null", "--no-replace-objects", "-C", str(clone),
            "cat-file", "blob", f"{main}:scripts/ci.py"]
    try:
        done = subprocess.run(argv, env=_own_env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=900)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0 and done.stdout == SELF


def post_mark(clone: Path, head: str, state: str, description: str) -> str | None:
    """Put the one commit status on `head`. gh fills {owner}/{repo} from the clone's remote. The error, or None."""
    argv = ["gh", "api", "--method", "POST", "repos/{owner}/{repo}/statuses/" + head,
            "-f", f"state={state}", "-f", f"context={MARK}", "-f", f"description={description}"]
    try:
        done = _command(argv, cwd=clone)
    except Refused as exc:
        return str(exc)
    if done.returncode:
        return done.stderr.strip() or f"gh exit code {done.returncode}"
    return None


# -------------------------------------------------------------------------------------- the checks' processes

class Interrupted(Exception):
    pass


class Processes:
    """Every process group a check started, so that all of them can be killed."""

    def __init__(self):
        self.stopped = threading.Event()
        self._lock = threading.Lock()
        self._live = set()

    def start(self, argv: list, **kwargs) -> subprocess.Popen:
        with self._lock:
            if self.stopped.is_set():
                raise Interrupted("interrupted")
            proc = subprocess.Popen(argv, start_new_session=True, **kwargs)
            self._live.add(proc)
        return proc

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass

    def end(self, proc: subprocess.Popen) -> None:
        """Also after a clean exit: a server the step left behind dies here."""
        self._kill(proc)
        proc.wait()
        with self._lock:
            self._live.discard(proc)

    def kill_all(self) -> None:
        self.stopped.set()
        with self._lock:
            for proc in self._live:
                self._kill(proc)


# ------------------------------------------------------------------------------------------ the resource gate

class GateError(Exception):
    pass


class NoSlot(GateError):
    """The gate kept answering that there is no room until the time was up: the check did not run to its end."""


NO_SLOT_EXIT = 75  # EX_TEMPFAIL: every check that did not pass got no slot


_owners = itertools.count(1)


def slot_command(repo: Path, data: Path, words: list) -> dict:
    """`orchestra.py slot ...` from beside this script (never the clone's), with the user's own environment."""
    if not ORCHESTRA.is_file():
        raise GateError(f"{ORCHESTRA} is missing")
    argv = [sys.executable, str(ORCHESTRA), "--data", str(data), "--project", str(repo), "slot", *words]
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)
        answer = json.loads(done.stdout.strip())
        if not isinstance(answer, dict):
            raise ValueError("not an object")
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise GateError(f"the resource gate gave no readable answer: {exc}") from None
    return answer


def acquire_slot(ctx: "Context") -> str | None:
    """A lease to release after the step, or None when the gate is off. Raises GateError. Never an override."""
    words = ["acquire", "--class", "node", "--owner", f"ci-{os.getpid()}-{next(_owners)}",
             "--pid", str(os.getpid()), "--wait", "60"]
    deadline = time.monotonic() + GATE_LIMIT
    while True:
        if ctx.procs.stopped.is_set():
            raise Interrupted("interrupted")
        answer = slot_command(ctx.repo, ctx.data, words)
        if "error" in answer:
            raise GateError(f"the resource gate failed: {answer['error']}")
        if answer.get("off") is True:
            return None
        if answer.get("lease"):
            return str(answer["lease"])
        if time.monotonic() >= deadline:
            raise NoSlot(f"no resource slot: {answer.get('reason')}")
        ctx.procs.stopped.wait(GATE_RETRY)


def release_slot(ctx: "Context", lease: str, log: Path) -> None:
    try:
        slot_command(ctx.repo, ctx.data, ["release", "--id", lease])
    except GateError as exc:  # the lease dies with this process; the step's status stands
        with open(log, "a", encoding="utf-8") as out:
            out.write(f"the slot {lease} was not released: {exc}\n")


# ---------------------------------------------------------------------------------------- running one check

@dataclass
class Context:
    repo: Path
    data: Path
    home: Path
    run: Path
    logs: Path
    clone: Path
    main: str
    procs: Processes


def _real_program(name: str, question: list) -> str | None:
    """The program itself, not a version manager's shim, which would not work in a check's environment."""
    found = shutil.which(name)
    if not found:
        return None
    try:
        done = subprocess.run([found, *question], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    real = done.stdout.strip()
    return real if done.returncode == 0 and Path(real).is_file() else None


def make_bin(folder: Path) -> None:
    """The only tools of a check besides the system's: no claude and no gh."""
    folder.mkdir()
    node22 = Path("/opt/homebrew/opt/node@22/bin")

    def node_tool(name: str) -> str | None:
        if (node22 / name).exists():
            return str(node22 / name)
        return _real_program("node", ["-p", "process.execPath"]) if name == "node" else shutil.which(name)

    tools = {"python3": _real_program("python3.12", ["-c", "import sys; print(sys.executable)"]) or sys.executable,
             "git": shutil.which("git")}
    tools.update({name: node_tool(name) for name in ("node", "npm", "npx")})
    for name, target in tools.items():
        if target:
            (folder / name).symlink_to(target)


def check_env(run: Path, home: Path, user_home: Path, tmp: Path) -> dict:
    """A check's environment, built from scratch: nothing is inherited."""
    user = getpass.getuser()
    return {"PATH": f"{run / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(user_home), "TMPDIR": str(tmp),
            "LANG": "en_US.UTF-8", "USER": user, "LOGNAME": user, "CI": "true",
            "npm_config_cache": str(home / "npm-cache")}


def versions(env: dict) -> dict:
    found = {}
    for name, tool in (("python", "python3"), ("node", "node"), ("git", "git")):
        try:
            done = subprocess.run([tool, "--version"], env=env, capture_output=True, text=True, timeout=60)
            found[name] = done.stdout.strip() if done.returncode == 0 else "not found"
        except (OSError, subprocess.TimeoutExpired):
            found[name] = "not found"
    return found


def _store_answer(code: int, text: str, log: Path) -> tuple:
    """(status, detail, notes) of the store check: what main's counsel.py printed."""
    try:
        answer = json.loads(text)
        if not isinstance(answer, dict):
            raise ValueError("not an object")
        if "error" in answer:
            return "fail", f"the checker reported: {answer['error']}", []
        notes = [f"problem: {p}" for p in answer.get("problems") or []]
        notes += [f"flag (not a failure): Store/counsel-review/{f['path']}:{f['line']}: {f['why']}"
                  for f in answer.get("flags") or []]
    except (ValueError, KeyError, TypeError) as exc:
        return "error", f"the checker's answer cannot be read: {exc}", []
    with open(log, "a", encoding="utf-8") as out:
        out.write("".join(f"{line}\n" for line in notes))
    if code == 0 and answer.get("ok") is True:
        return "pass", "", notes
    return "fail", f"exit code {code}, ok is {answer.get('ok')!r}", notes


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


def _finish(procs: Processes, argv: list, deadline: float, **kwargs) -> int | None:
    """The exit code, or None when the time is up (the process is then killed, or was never started)."""
    left = deadline - time.monotonic()
    if left <= 0:
        return None
    proc = procs.start(argv, stdin=subprocess.DEVNULL, **kwargs)
    try:
        return proc.wait(timeout=left)
    except subprocess.TimeoutExpired:
        return None
    finally:
        procs.end(proc)


def run_parts(step: Step, work: Path, env: dict, log: Path, budget: float, procs: Processes) -> tuple:
    """(status, detail, notes) of a step whose test files run side by side, all within `budget` seconds."""
    deadline = time.monotonic() + budget
    cwd = work / step.cwd
    answer = log.with_suffix(".stdout")
    with open(log, "ab") as out, open(answer, "wb") as apart:
        out.write(f"$ list the test files of {step.argv[-1]}  (in {step.cwd})\n".encode())
        out.flush()
        code = _finish(procs, [step.argv[0], "-c", _DISCOVER, step.argv[-1]], deadline, cwd=cwd, env=env,
                       stdout=apart, stderr=out)
    if procs.stopped.is_set():
        return "error", "interrupted", []
    if code is None:
        return "timeout", f"over {TIMEOUT} seconds", []
    if code == 127:
        return "error", "a tool it needs was not found (exit code 127)", []
    if code:
        return "fail", f"the test files could not be listed (exit code {code})", []
    try:
        listed = json.loads(answer.read_text(encoding="utf-8", errors="replace").splitlines()[-1])
        modules = [(str(name), int(count)) for name, count in listed if count]
    except (ValueError, TypeError, IndexError):
        return "fail", "the list of test files cannot be read", []
    if not modules:
        return "fail", "Ran 0 tests", []
    names = [name for name, _ in modules]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        return "fail", f"two test files are named {', '.join(twice)}", []

    def part(number: int, name: str) -> tuple:
        """(exit code or None, the number of tests it says it ran or None, its output)."""
        own = dict(env)
        for key in ("HOME", "TMPDIR"):  # short names: a socket's path is limited
            folder = Path(env[key]) / f"p{number}"
            folder.mkdir()
            own[key] = str(folder)
        said = Path(env["TMPDIR"]) / f"p{number}.out"
        with open(said, "wb") as out:
            code = _finish(procs, [*step.argv, "-p", name], deadline, cwd=cwd, env=own, stdout=out, stderr=out)
        text = said.read_bytes()
        ran = re.findall(rb"^Ran (\d+) tests? in ", text, re.M)
        return code, int(ran[-1]) if ran else None, text

    with ThreadPoolExecutor(max_workers=step.parts) as pool:
        done = list(pool.map(part, range(1, len(names) + 1), names))
    passed_parts, bad_parts, problems = [], [], []
    for (name, count), (code, ran, text) in zip(modules, done):
        if code is None:
            problem = ("timeout", f"over {TIMEOUT} seconds")
        elif code == 127:
            problem = ("error", "a tool it needs was not found (exit code 127)")
        elif code:
            problem = ("fail", f"exit code {code}")
        elif ran is None:
            problem = ("fail", "unittest did not say how many tests it ran")
        elif ran != count:
            problem = ("fail", f"ran {ran} of {count} tests")
        else:
            problem = None
        head = f"$ {' '.join([*step.argv, '-p', name])}  (in {step.cwd})\n".encode()
        (bad_parts if problem else passed_parts).append(head + text + (b"" if text.endswith(b"\n") else b"\n"))
        if problem:
            problems.append((problem[0], f"{name}: {problem[1]}"))
    said_all = [ran for _, ran, _ in done if ran is not None]
    total = (f"parts: {len(said_all)} of {len(modules)} files, "
             f"{sum(said_all)} of {sum(count for _, count in modules)} tests\n")
    with open(log, "ab") as out:  # the failures last: the report shows the end of the log
        out.write(b"".join(passed_parts + bad_parts) + total.encode())
    if procs.stopped.is_set():
        return "error", "interrupted", []
    if not problems:
        return "pass", "", []
    worst = next(s for s in ("timeout", "error", "fail") if any(status == s for status, _ in problems))
    return worst, "; ".join(why for _, why in problems), []


def run_step(step: Step, work: Path, env: dict, log: Path, budget: float, procs: Processes) -> tuple:
    """(status, detail, notes) of one step, which may take `budget` seconds."""
    if budget <= 0:
        return "timeout", "no time left", []
    if step.parts:
        return run_parts(step, work, env, log, budget, procs)
    argv = list(step.argv)
    if step.store:
        scripts = "base/Plugins/foundry/scripts"
        if not (work / scripts).is_dir():  # main may be from before the plugin became Foundry
            scripts = "base/Plugins/counsel-review/scripts"
        argv = [a.replace("<scripts>", scripts) for a in argv]
    answer = log.with_suffix(".stdout")
    with open(log, "ab") as out:
        out.write(f"$ {' '.join(argv)}  (in {step.cwd})\n".encode())
        out.flush()
        offset = out.tell()
        with open(answer if step.store else os.devnull, "wb") as apart:
            proc = procs.start(argv, cwd=work / step.cwd, env=env, stdin=subprocess.DEVNULL,
                               stdout=apart if step.store else out, stderr=out)
            try:
                code = proc.wait(timeout=budget)
            except subprocess.TimeoutExpired:
                return "timeout", f"over {TIMEOUT} seconds", []
            finally:
                procs.end(proc)
    if procs.stopped.is_set():
        return "error", "interrupted", []
    if code == 127:
        return "error", "a tool it needs was not found (exit code 127)", []
    if step.store:
        return _store_answer(code, answer.read_text(encoding="utf-8", errors="replace"), log)
    if code:
        return "fail", f"exit code {code}: {' '.join(argv)}", []
    if "unittest" in argv:
        with open(log, "rb") as back:
            back.seek(offset)
            said = back.read().decode("utf-8", "replace")
        if re.search(r"^Ran 0 tests\b", said, re.M):
            return "fail", "Ran 0 tests", []
        if not re.search(r"^Ran [1-9]\d* tests?\b", said, re.M):
            return "fail", "unittest did not say how many tests it ran", []
    return "pass", "", []


def log_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") + ".log"


def run_check(check: Check, number: int, ctx: Context) -> dict:
    """One check in its own copy of the merged tree, with its own HOME and TMPDIR. Never raises."""
    started = time.monotonic()
    log = ctx.logs / log_name(check.name)
    status, detail, notes = "error", "it has no steps", []
    no_slot = False
    try:
        log.write_bytes(b"")
        folder = ctx.run / f"c{number}"
        user_home, tmp, work = folder / "h", folder / "t", folder / "w"
        user_home.mkdir(parents=True)
        tmp.mkdir()
        if any(step.store for step in check.steps):
            shutil.copytree(ctx.clone, work / "pr", symlinks=True)
            shutil.copytree(ctx.clone, work / "base", symlinks=True)
            git_out(work / "base", "checkout", "--quiet", "--force", "--detach", ctx.main)
            git_out(work / "base", "clean", "-qfdx")
        else:
            shutil.copytree(ctx.clone, work, symlinks=True)
        env = check_env(ctx.run, ctx.home, user_home, tmp)
        budget = TIMEOUT
        for step in check.steps:
            if ctx.procs.stopped.is_set():
                raise Interrupted("interrupted")
            lease = acquire_slot(ctx) if step.node else None
            began = time.monotonic()  # the wait for a slot does not count
            try:
                status, detail, more = run_step(step, work, env, log, budget, ctx.procs)
            finally:
                budget -= time.monotonic() - began
                if lease:
                    release_slot(ctx, lease, log)
            notes += more
            if status != "pass":
                break
    except OSError as exc:
        status, detail = "error", f"could not start: {exc}"
    except NoSlot as exc:
        status, detail, no_slot = "error", str(exc), True
    except Exception as exc:  # anything unexpected is never a pass
        status, detail = "error", f"{type(exc).__name__}: {exc}"
    if detail and status != "pass":
        try:
            with open(log, "a", encoding="utf-8", errors="replace") as out:
                out.write(f"{status}: {detail}\n")
        except OSError:
            pass
    return {"name": check.name, "status": status, "seconds": round(time.monotonic() - started, 1),
            "detail": detail, "notes": notes, **({"no_slot": True} if no_slot else {})}


def run_checks(selected: list, ctx: Context, jobs: int) -> dict:
    """name -> result, for the checks that gave one. On an interrupt every group is killed."""
    pool = ThreadPoolExecutor(max_workers=jobs)
    futures = {}
    try:
        for number, check in enumerate(selected, 1):
            futures[pool.submit(run_check, check, number, ctx)] = check.name
        pending = set(futures)
        while pending:
            _, pending = wait(pending, timeout=0.2)
    except KeyboardInterrupt:
        _ignore_signals()
        ctx.procs.kill_all()
        with contextlib.suppress(OSError):  # after a hangup there may be no terminal to write to
            print("interrupted: stopping the checks", file=sys.stderr)
        raise  # an interrupted run has no result, whatever its finished checks said
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    return {name: f.result() for f, name in futures.items() if f.done() and not f.cancelled() and not f.exception()}


# ------------------------------------------------------------------------------------------------ one run

def _interrupt(signum, frame):
    _ignore_signals()  # a second signal must not stop the cleanup
    raise KeyboardInterrupt


def _ignore_signals() -> None:
    if threading.current_thread() is threading.main_thread():
        for number in SIGNALS:
            signal.signal(number, signal.SIG_IGN)


def remove_run_folder(folder: Path) -> None:
    try:
        shutil.rmtree(folder)
    except OSError:
        for path, _, _ in os.walk(folder):  # a check may have made folders read-only
            try:
                os.chmod(path, 0o700)
            except OSError:
                pass
        shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():
        print(f"warning: the run folder could not be removed: {folder}", file=sys.stderr)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _places(args) -> tuple:
    """(repo, home) of `run` and `verify`."""
    repo = Path(args.repo).resolve() if args.repo else Path(__file__).resolve().parents[1]
    home = Path(args.home or os.environ.get("CLAUDE_DLC_CI_HOME") or "~/.cache/claude-dlc-ci").expanduser().resolve()
    if home.is_relative_to(repo):
        raise Refused("--home is inside the repository, and nothing is written there")
    return repo, home


@contextlib.contextmanager
def temporary_clone(url: str):
    """(run folder, a clone of `url` in it). The folder is removed afterwards, whatever happens."""
    run = Path(os.path.realpath(tempfile.mkdtemp(prefix="ci-")))
    try:
        clone = run / "r"
        git_out(run, "clone", "--quiet", "--", url, str(clone))
        yield run, clone
    finally:
        _ignore_signals()
        remove_run_folder(run)


def cmd_run(args) -> int:
    is_number = re.fullmatch(r"[0-9]{1,6}", args.target)
    if not is_number and not re.fullmatch(r"[0-9a-fA-F]{7,40}", args.target):
        raise Refused(f"{args.target!r} is neither a pull request number nor a commit sha")
    if args.main and not re.fullmatch(r"[0-9a-fA-F]{7,40}", args.main):
        raise Refused(f"--main {args.main!r} is not a commit sha")
    if args.jobs < 1:
        raise Refused("--jobs must be 1 or more")
    repo, home = _places(args)
    installed = Path.home() / ".claude/plugins/data/orchestra-orchestra-local"
    data = (Path(args.orchestra_data).expanduser().resolve() if args.orchestra_data
            else installed if installed.is_dir() else home / "orchestra-data")

    with temporary_clone(origin_url(repo)) as (run, clone):
        number = int(args.target) if is_number else None
        head = resolve_pull_request(clone, number) if is_number else resolve_commit(clone, args.target)
        tip = commit_of(clone, "refs/remotes/origin/main")
        main = commit_of(clone, args.main) if args.main else tip
        if git(clone, "merge-base", "--is-ancestor", main, tip).returncode != 0:
            raise Refused(f"--main {args.main} is not an ancestor of origin/main")
        if git(clone, "merge-base", "--is-ancestor", head, main).returncode == 0:
            raise Refused(f"{head[:12]} is already in main {main[:12]}: there is nothing to check")
        return check_merge(args, repo, data, home, run, clone, number, head, main)


def check_merge(args, repo, data, home, run, clone, number, head, main) -> int:
    (home / "logs").mkdir(parents=True, exist_ok=True)
    logs = Path(tempfile.mkdtemp(prefix=f"{head[:12]}-{main[:12]}-", dir=home / "logs"))  # never another run's
    (home / "npm-cache").mkdir(exist_ok=True)
    record = {"state": "running", "result": "incomplete", "head": head, "main": main, "pr": number,
              "selected": [], "checks": [], "changed": 0, "versions": {}, "started": _now(), "finished": None,
              "logs": str(logs), "by_mains_script": False}
    try:
        save_result(home, record)  # over any older result: a run that dies leaves no old pass
        return _check(args, repo, data, home, run, clone, record, logs)
    except KeyboardInterrupt:
        _ignore_signals()
        current = load_result(home, head, main)
        if current is None or current.get("logs") == record["logs"]:  # another run's result is its own
            save_result(home, {**record, "state": "interrupted", "result": "incomplete", "finished": _now()})
        raise


def _check(args, repo, data, home, run, clone, record, logs) -> int:
    head, main = record["head"], record["main"]
    record["by_mains_script"] = is_mains_script(clone, main)  # asked before any check's code has run
    changed = [f for f in git_out(clone, "diff", "--name-only", "--no-renames", "-z",
                                  f"{main}...{head}").split("\0") if f]
    record["changed"] = len(changed)
    make_bin(run / "bin")
    for folder in ("h", "t"):
        (run / folder).mkdir()
    record["versions"] = versions(check_env(run, home, run / "h", run / "t"))
    print(f"head {head}\nmain {main}\n{len(changed)} changed file(s); logs in {logs}")
    print("here: " + ", ".join(record["versions"].values()) + f"; {GITHUB_USED}")

    git_out(clone, "checkout", "--quiet", "--detach", main)
    merge = git(clone, "-c", "user.name=ci", "-c", "user.email=ci@localhost", "-c", "commit.gpgsign=false",
                "merge", "--no-ff", "--no-edit", head)
    if merge.returncode:
        log = logs / log_name("merge")
        log.write_text(merge.stdout + merge.stderr, encoding="utf-8", errors="replace")
        selected = ["merge"]
        checks = [{"name": "merge", "status": "fail", "seconds": 0.0,
                   "detail": "the commit does not merge into main", "notes": []}]
    else:
        git_out(clone, "remote", "set-url", "--push", "origin", "no-push")  # a check cannot push from its copy
        chosen = select(changed)
        selected = [c.name for c in chosen]
        record["selected"] = selected
        save_result(home, record)
        ctx = Context(repo, data, home, run, logs, clone, main, Processes())
        done = run_checks(chosen, ctx, args.jobs) if chosen else {}
        checks = [done.get(name) or {"name": name, "status": "skipped", "seconds": 0.0,
                                     "detail": "it gave no result", "notes": []} for name in selected]

    result = verdict(selected, checks)
    record.update(state="done", result=result, selected=selected, checks=checks, finished=_now())
    save_result(home, record)
    report(selected, checks, logs, head, main, result)
    mark(args, clone, record)
    if result == "pass":
        return 0
    bad = [c for c in checks if c["status"] != "pass"]
    if not bad or not all(c.get("no_slot") for c in bad):
        return 1
    print(f"no resource slot for {len(bad)} check(s): this is not a pass, run it again")  # last: nest reads it
    return NO_SLOT_EXIT


def mark(args, clone: Path, record: dict) -> None:
    """Post the finished run's status, or say why not. The result and the exit code are not changed."""
    result = record["result"]
    if args.no_mark:
        print("no mark posted: --no-mark")
    elif args.main:
        print("no mark posted: --main was given")
    elif result == "pass" and not record["by_mains_script"]:
        print(f"no mark posted: this ci.py is not scripts/ci.py of main {record['main'][:12]}, "
              "so it may not post a success")
    else:
        good = sum(c["status"] == "pass" for c in record["checks"])
        count = f"{good}/{len(record['selected'])} checks passed" if record["selected"] else "0 checks apply"
        state = "success" if result == "pass" else "failure"
        error = post_mark(clone, record["head"], state, count)
        if error:
            print(f"warning: THERE IS NO MARK on the commit; the run's result is still {result}: {error}",
                  file=sys.stderr)
        else:
            print(f"mark posted: {MARK} {state}, {count}")


# ------------------------------------------------------------------------------------------------- verify

def cmd_verify(args) -> int:
    if not re.fullmatch(r"[0-9]{1,6}", args.number):
        raise Refused(f"{args.number!r} is not a pull request number")
    repo, home = _places(args)
    with temporary_clone(origin_url(repo)) as (_, clone):
        head = resolve_pull_request(clone, int(args.number))
        main = commit_of(clone, "refs/remotes/origin/main")
        if not is_mains_script(clone, main):
            raise Refused(f"this ci.py is not scripts/ci.py of main {main[:12]}, so it accepts no pass")
    saved = load_result(home, head, main)
    if saved is None:
        why = "there is no result for this head with this main"
    elif not passed(saved):
        why = "the saved result is not a pass"
    elif saved.get("by_mains_script") is not True:
        why = "the saved result was not made by main's ci.py"
    else:
        print(f"verified: head {head[:12]} passed, merged with main {main[:12]}")
        return 0
    print(f"not verified: head {head[:12]}, main {main[:12]}: {why}")
    return 1


# ------------------------------------------------------------------------------------------------ install

def process_list() -> list | None:
    """The command line of every process, or None when it cannot be read."""
    try:
        done = subprocess.run(["ps", "-axww", "-o", "command="], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = done.stdout.splitlines()
    return lines if done.returncode == 0 and lines else None


def main_checkout(repo: Path) -> Path:
    first = git_out(repo, "worktree", "list", "--porcelain").split("\n\n")[0].splitlines()
    if not first or not first[0].startswith("worktree ") or "bare" in first:
        raise Refused(f"{repo} has no main checkout")
    top = Path(first[0][len("worktree "):])
    if git(top, "symbolic-ref", "--quiet", "HEAD").stdout.strip() != "refs/heads/main":
        raise Refused(f"the main checkout {top} does not have branch main checked out")
    return top


def _digest(path: Path) -> str:
    """What is at `path` now. A repository inside (a submodule): its HEAD and its own changes."""
    if path.is_symlink():
        return f"link {os.readlink(path)}"
    if path.is_file():
        found = hashlib.sha256()
        with open(path, "rb") as back:
            for block in iter(lambda: back.read(1 << 20), b""):
                found.update(block)
        return f"file {path.stat().st_mode:o} {found.hexdigest()}"
    if not path.is_dir():
        return "missing"
    if not (path / ".git").exists():
        return "folder"
    head = git(path, "rev-parse", "--verify", "--quiet", "HEAD").stdout.strip()
    return f"repository {head} {json.dumps(snapshot(path), sort_keys=True)}"


def snapshot(top: Path) -> dict:
    """path -> state, of every uncommitted, untracked and submodule change."""
    status = git_out(top, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
                     "--ignore-submodules=none")
    index = {}
    for entry in git_out(top, "ls-files", "--stage", "-z").split("\0"):
        if entry:
            staged, name = entry.split("\t", 1)
            index.setdefault(name, []).append(staged)
    found = {}
    for entry in status.split("\0"):
        if not entry:
            continue
        code, name = entry[:2], entry[3:]
        state = _digest(top / name)
        if not state.startswith("repository "):  # a fast-forward may move a submodule's pointer, not its folder
            state = f"{code} {index.get(name)} {state}"
        found[name] = state
    return found


def note_agent_changes(top: Path, old: str, new: str) -> None:
    """One line when old -> new added or changed an agent file. It never changes install's exit code."""
    try:
        if git_out(top, "diff", "--name-only", "--no-renames", "--diff-filter=AMT", old, new, "--",
                   ":(glob)Plugins/*/agents/**").strip():
            print("agent types were added or changed: reload open Claude sessions so they know them")
    except (Exception, KeyboardInterrupt) as exc:
        with contextlib.suppress(Exception):
            print(f"agent types: not checked: {' '.join(str(exc).split()) or type(exc).__name__}")


# After installing, finished branches are cleaned (clean-branches).
def cmd_install(args) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path(__file__).resolve().parents[1]
    top = main_checkout(repo)
    running = process_list()
    if running is None:
        raise Refused("the running processes cannot be read, so a bench may be running")
    if any(BENCH.search(line) for line in running):
        raise Refused("a bench is running")
    before = snapshot(top)
    old = git_out(top, "rev-parse", "HEAD").strip()
    git_out(top, "fetch", "--quiet", "--no-recurse-submodules", "origin", "refs/heads/main")
    tip = git_out(top, "rev-parse", "--verify", "FETCH_HEAD^{commit}").strip()
    done = git(top, "-c", "submodule.recurse=false", "merge", "--quiet", "--ff-only", "--no-autostash",
               "--no-overwrite-ignore", tip)
    new = git_out(top, "rev-parse", "HEAD").strip()
    after = snapshot(top)
    # a submodule whose HEAD main now points at no longer shows in status, so it is looked up on disk
    differs = sorted(name for name, state in before.items()
                     if after.get(name) != state and not (name not in after and _digest(top / name) == state))
    if differs:
        print(f"install: these changes are not as they were before ({old[:12]} -> {new[:12]}): "
              + ", ".join(differs), file=sys.stderr)
        return 2
    if done.returncode:
        raise Refused(f"main cannot be fast-forwarded, nothing was changed: {done.stderr.strip()}")
    print(f"already up to date at {new[:12]}" if new == old else f"main: {old[:12]} -> {new[:12]}")
    if new != old:
        note_agent_changes(top, old, new)
    clean_after_install(top, args.orchestra_data)
    return 0


# ----------------------------------------------------------------------------------------- finished branches

def gh_run(argv: list, cwd: Path) -> subprocess.CompletedProcess:
    """How clean-branches runs gh."""
    return _command(argv, cwd=cwd)


def orchestra_data(given: str | None) -> Path:
    return Path(given).expanduser().resolve() if given else Path.home() / ORCHESTRA_DATA


def pull_requests(repo: Path) -> list:
    """Every pull request of origin's repository; Refused when the list cannot be read or may be cut off."""
    argv = ["gh", "pr", "list", "--state", "all", "--limit", str(PR_LIMIT), "--json",
            "number,headRefName,headRefOid,baseRefName,state,isCrossRepository"]
    github = re.search(r"github\.com[:/]+([^/:]+/[^/]+?)(?:\.git)?/?$", origin_url(repo))
    if github:  # with several remotes gh could otherwise answer for another one
        argv += ["--repo", github.group(1)]
    done = gh_run(argv, repo)
    if done.returncode:
        raise Refused(f"gh could not list the pull requests: {done.stderr.strip()}")
    try:
        found = json.loads(done.stdout)
        if not (isinstance(found, list) and all(
                isinstance(pr["headRefName"], str) and isinstance(pr["headRefOid"], str)
                and isinstance(pr["baseRefName"], str) and pr["state"] in ("OPEN", "MERGED", "CLOSED")
                for pr in found)):
            raise ValueError("not a list of pull requests")
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused(f"gh gave no readable list of pull requests ({exc})") from None
    if len(found) >= PR_LIMIT:
        raise Refused(f"the list of pull requests may be cut off at {PR_LIMIT}")
    return found


def _entries(folder: Path) -> list:
    """The paths in a folder, [] when there is none; OSError otherwise."""
    try:
        with os.scandir(folder) as found:
            return [Path(entry.path) for entry in found]
    except (FileNotFoundError, NotADirectoryError):
        return []


def nest_records(data: Path) -> tuple:
    """(branches, open jobs) from Orchestra's nest records (leads/<project>/<plugin>/jobs.jsonl). The branches: the
    last recorded one of each Drafter session, which `hand-over` looks for before it gives the session a next job, and
    each parked job's. The open jobs: (plugin, job id) of each job that is not done. No records: none. Records that
    cannot be read: Refused."""
    found, open_jobs = set(), set()
    try:
        files = [file for project in _entries(data / "leads") for plugin in _entries(project)
                 for file in _entries(plugin) if file.name == "jobs.jsonl"]
        for file in files:
            last = {}  # session -> (how often it was handed a job, its branches at that count)
            for line in file.read_text(encoding="utf-8").split("\n"):
                if not line.strip():
                    continue
                job = json.loads(line)
                if job["state"] not in ("done", "dropped"):
                    open_jobs.add((file.parent.name.casefold(), str(job["id"]).casefold()))
                if job.get("parked"):
                    found.add(job["kept"]["branch"])
                for one in job["drafters"]:
                    branch = one.get("branch")
                    if branch is None:
                        continue
                    if not isinstance(branch, str):
                        raise ValueError("a branch that is not text")
                    session, handed = one.get("session") or one.get("id"), one.get("handed", 0)
                    most, branches = last.get(session, (handed, set()))
                    if handed >= most:
                        last[session] = (handed, (branches if handed == most else set()) | {branch})
            found.update(branch for _, branches in last.values() for branch in branches)
        return {branch.casefold() for branch in found}, open_jobs
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Refused(f"Orchestra's records in {data} cannot be read ({type(exc).__name__}: {exc})") from None


def bases_in_use(names, open_jobs: set) -> set:
    """The <prefix>/chore/base-<job> branches among `names` (casefolded) whose job still needs them: its work-<job>
    branch is among `names`, or the job is open in the records. A base has no commits of its own."""
    used = set()
    for name in names:
        base = re.fullmatch(r"([^/]+)/chore/base-(.+)", name)
        if base and (f"{base[1]}/chore/work-{base[2]}" in names or (base[1], base[2]) in open_jobs):
            used.add(name)
    return used


def held_branches(repo: Path) -> set:
    """The branches some worktree of the repository is on, or is rebasing or bisecting."""
    held = {field[len("branch refs/heads/"):]
            for field in git_out(repo, "worktree", "list", "--porcelain", "-z").split("\0")
            if field.startswith("branch refs/heads/")}
    common = Path(git_out(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\n"))
    try:
        for folder in [common, *_entries(common / "worktrees")]:
            for name in ("rebase-merge/head-name", "rebase-apply/head-name", "BISECT_START"):
                if (folder / name).is_file():
                    held.add((folder / name).read_text(encoding="utf-8").strip().removeprefix("refs/heads/"))
    except (OSError, ValueError) as exc:
        raise Refused(f"the worktrees cannot be read ({exc})") from None
    return {branch.casefold() for branch in held}


def remote_heads(repo: Path) -> dict:
    """name -> commit of every branch on origin, as origin says now."""
    found = {}
    for line in git_out(repo, "ls-remote", "--heads", "origin").splitlines():
        sha, ref = line.split("\t", 1)
        found[ref.removeprefix("refs/heads/")] = sha
    return found


def local_heads(repo: Path) -> dict:
    """name -> commit of every local branch that is not a symbolic ref."""
    listed = git_out(repo, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)", "refs/heads/")
    found = {}
    for line in listed.splitlines():
        ref, sha, symref = line.split("\0")
        if not symref:
            found[ref.removeprefix("refs/heads/")] = sha
    return found


def in_main(repo: Path, commit: str, main: str) -> bool:
    done = git(repo, "merge-base", "--is-ancestor", commit, main)
    if done.returncode not in (0, 1):
        raise Refused(f"git cannot tell whether {commit[:12]} is in main: {done.stderr.strip()}")
    return done.returncode == 0


def young(repo: Path, ref: str) -> bool:
    """Whether the ref's first reflog entry is less than YOUNG seconds old, or its age cannot be told."""
    if git(repo, "rev-parse", "--verify", "--quiet", ref).returncode:
        return True
    lines = git_out(repo, "log", "-g", "--date=unix", "--format=%gd", ref, "--").splitlines()
    if not lines:  # an empty reflog file is what expiry leaves of an old ref; no file at all tells nothing
        file = Path(git_out(repo, "rev-parse", "--path-format=absolute", "--git-path", f"logs/{ref}").rstrip("\n"))
        return not (file.is_file() and file.stat().st_size == 0)
    stamp = re.search(r"@\{(\d+)\}$", lines[-1])
    return not stamp or time.time() - int(stamp.group(1)) < YOUNG


def clean_branches(repo: Path, data: Path, dry_run: bool = False) -> int:
    """Delete the finished branches of `repo` and of its origin. 1 when a deletion was not made, else 0."""
    records, open_jobs = nest_records(data)
    remote = remote_heads(repo)
    if "main" not in remote:
        raise Refused("origin has no branch main")
    fetch = ["fetch", "--quiet", "--no-tags", "--no-recurse-submodules"]
    if dry_run:  # the commits only: no ref is written
        git_out(repo, *fetch, "--no-write-fetch-head", "--refmap=", "origin",
                *(f"refs/heads/{name}" for name in remote))
    else:
        git_out(repo, *fetch, "--prune", "origin", "+refs/heads/*:refs/remotes/origin/*")
    main = remote["main"]
    local = local_heads(repo)
    prs = pull_requests(repo)
    ours = [pr for pr in prs if pr.get("isCrossRepository") is False]
    merged = {(pr["headRefName"], pr["headRefOid"]) for pr in ours
              if pr["state"] == "MERGED" and pr["baseRefName"] == "main"}  # into another branch: maybe not in main
    # a fork's branch is not ours; a pull request gh does not place still protects the name
    open_ones = [pr for pr in prs if pr["state"] == "OPEN"]
    used = {pr["headRefName"] for pr in open_ones if pr.get("isCrossRepository") is not True}
    used |= {pr["baseRefName"] for pr in open_ones}
    current = git(repo, "symbolic-ref", "--quiet", "HEAD").stdout.strip().removeprefix("refs/heads/")
    protected = {name.casefold() for name in {"main", current, *used}} | records | held_branches(repo)
    protected |= bases_in_use({name.casefold() for name in {*local, *remote}}, open_jobs)

    finished, stale = [], set()
    for where, heads, prefix in (("local", local, "refs/heads/"), ("remote", remote, "refs/remotes/origin/")):
        for name, tip in sorted(heads.items()):
            if name.casefold() in protected:
                continue
            was_merged = (name, tip) in merged
            if not (was_merged or in_main(repo, tip, main)):
                made = int(git_out(repo, "show", "--no-patch", "--format=%ct", f"{tip}^{{commit}}").split()[-1])
                if time.time() - made > STALE_DAYS * 86400:
                    stale.add(name)
            elif was_merged or not young(repo, prefix + name):
                finished.append((where, name, tip))

    done, failed = {"local": 0, "remote": 0}, []
    for where, name, tip in finished:
        ref = f"refs/heads/{name}"
        if dry_run:
            print(f"would delete {where} {ref} {tip}")
            done[where] += 1
            continue
        if where == "local" and name.casefold() in held_branches(repo):  # asked again: a worktree may be new
            continue
        _log_deletion(data, where, ref, tip)
        if where == "local":
            gone = git(repo, "update-ref", "--no-deref", "-d", ref, tip)
            if not gone.returncode:
                git(repo, "config", "--remove-section", f"branch.{name}")  # there may be none
        else:
            gone = git(repo, "push", "--quiet", f"--force-with-lease={ref}:{tip}", "origin", f":{ref}")
        if gone.returncode:
            failed.append(f"{where} {name}")
        else:
            done[where] += 1

    if stale:
        print(f"unmerged for over {STALE_DAYS} days, not deleted: {', '.join(sorted(stale))}")
    total = len(local) + len(remote)
    print(f"clean-branches: {'would delete' if dry_run else 'deleted'} {done['local']} local and {done['remote']} "
          f"remote of {total} branches" + (f"; NOT deleted: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


def _log_deletion(data: Path, where: str, ref: str, tip: str) -> None:
    """Written before the deletion, so that the branch can be brought back. Refused when it cannot be written."""
    try:
        data.mkdir(parents=True, exist_ok=True)
        with open(data / "clean-branches.log", "a", encoding="utf-8", errors="surrogateescape") as out:
            out.write(f"{_now()}\t{where}\t{ref}\t{tip}\n")
    except (OSError, ValueError) as exc:
        raise Refused(f"the log of deletions cannot be written, so no more is deleted ({exc})") from None


def clean_after_install(top: Path, data: str | None) -> None:
    """clean-branches as part of `install`: whatever goes wrong is one line, and nothing else changes."""
    try:
        clean_branches(top, orchestra_data(data))
    except (Exception, KeyboardInterrupt) as exc:
        with contextlib.suppress(Exception):
            print(f"clean-branches: not done: {' '.join(str(exc).split()) or type(exc).__name__}")


def cmd_clean_branches(args) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path(__file__).resolve().parents[1]
    return clean_branches(repo, orchestra_data(args.orchestra_data), args.dry_run)


def report(selected: list, checks: list, logs: Path, head: str, main: str, result: str) -> None:
    local = {c.name for c in CHECKS if not c.github}
    if not selected:
        print("0 checks apply")
    for c in checks:
        mark = " (local, not from GitHub)" if c["name"] in local else ""
        print(f"{c['status']:<7} {c['seconds']:>7.1f}s  {c['name']}{mark}")
        for note in c["notes"]:
            print(f"    {note}")
        if c["status"] != "pass":
            print(f"    {c['detail']}")
            try:
                lines = (logs / log_name(c["name"])).read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                lines = []
            for line in lines[-40:]:
                print(f"    | {line}")
    good = sum(c["status"] == "pass" for c in checks)
    print(f"RESULT {result}: {good}/{len(selected)} checks passed (head {head[:12]} merged with main {main[:12]})")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ci.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="check a pull request or a commit, merged with main")
    run.add_argument("target", help="a pull request number, or a commit sha (7 to 40 hex characters)")
    run.add_argument("--main", help="an older commit of origin/main to merge with")
    run.add_argument("--jobs", type=int, default=4, help="checks at once")
    run.add_argument("--home", help="results, logs and caches (default $CLAUDE_DLC_CI_HOME)")
    run.add_argument("--repo", help="a checkout whose origin URL is cloned")
    run.add_argument("--orchestra-data", help="Orchestra's data folder, for the resource gate")
    run.add_argument("--no-mark", action="store_true", help="post no commit status")
    run.set_defaults(handler=cmd_run)
    verify = sub.add_parser("verify", help="has the pull request's newest head passed against the current main?")
    verify.add_argument("number", help="a pull request number")
    verify.add_argument("--repo", help="a checkout whose origin URL is cloned")
    verify.add_argument("--home", help="results (default $CLAUDE_DLC_CI_HOME)")
    verify.set_defaults(handler=cmd_verify)
    install = sub.add_parser("install", help="fast-forward the main checkout to origin's main")
    install.add_argument("--repo", help="a checkout or worktree of the repository")
    install.add_argument("--orchestra-data", help="Orchestra's data folder, for clean-branches")
    install.set_defaults(handler=cmd_install)
    clean = sub.add_parser("clean-branches", help="delete finished branches, here and on origin")
    clean.add_argument("--dry-run", action="store_true", help="list them and delete nothing")
    clean.add_argument("--repo", help="a checkout or worktree of the repository")
    clean.add_argument("--orchestra-data", help="Orchestra's data folder: its Drafter records and the deletion log")
    clean.set_defaults(handler=cmd_clean_branches)
    return ap


def main(argv: list | None = None) -> int:
    args = parser().parse_args(argv)
    previous = {}
    if threading.current_thread() is threading.main_thread():
        previous = {s: signal.getsignal(s) for s in SIGNALS}
        for number, handler in previous.items():
            if number == signal.SIGTERM or handler != signal.SIG_IGN:  # nohup and background jobs stay so
                signal.signal(number, _interrupt)
    try:
        return args.handler(args)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        with contextlib.suppress(OSError):
            print("interrupted: this does not count as a pass", file=sys.stderr)
    except Exception as exc:
        print(f"could not run: {type(exc).__name__}: {exc}", file=sys.stderr)
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler if handler is not None else signal.SIG_DFL)
    return 2


if __name__ == "__main__":
    sys.exit(main())
