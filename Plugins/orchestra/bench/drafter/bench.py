#!/usr/bin/env python3
"""The bench of ticket 112, run by a bench Lead: `bench.py [--data DIR] [--source REPO] [--runs-dir DIR] <action>`.

RULE.md says how it is judged. The runner never calls a model, and never prints a hidden check's result while runs are
left. A refusal is one line starting `Refused:`, exit 1.

Standard library only, Python 3.9 and later.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))

from orchestra_core import drafter, ledger, models  # noqa: E402

DATA = "~/.claude/plugins/data/orchestra-orchestra-local"
SOURCE = "~/Data/Development/Projects/Orchestra-bench/llama.cpp"
# Inside the repository: a Drafter started there edits its copy without asking the user.
RUNS_DIR = str(HERE.parents[3] / ".bench-runs")
# What a run is measured by. It may not change between init and the last run.
FIXED = ("scripts", "config", "hooks")
FIXED_FOR = ("init", "next", "work", "check", "round", "move-up", "finish")
BUDGET = Decimal(30)
ARMS = "ABBA"
MAX_ROUNDS = 2
TIMEOUT = 1800
TAIL = 60
FAMILY = {"A": "haiku", "B": "sonnet"}
ONLY_FILE = {"docs-scripts": "gguf-py/README.md"}
KINDS = (("foundry:implement", ("implement-weight-notation", "llama-size-suffix")),
         ("foundry:port", ("port-regex-partial",)))
REMOVED = ("CLAUDE.md", "AGENTS.md")
NO_WORK = 'There is no work yet: call no tool. Reply "ready" and end your turn; the work comes in a message.'
UNPRICED = "cannot be priced: stop and report"
_SESSION = re.compile(r"[A-Za-z0-9_-]{1,100}")


class Refused(Exception):
    pass


class Unusable(Exception):
    """The run's changes may not be copied to the source."""


def money(value: Decimal) -> str:
    return f"${value:.2f}"


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="replace") as out:
            out.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sh(command, cwd: Path, env=None, timeout: int = TIMEOUT):
    """(exit code, output with stderr) of a command: a list, or a line for the shell."""
    try:
        process = subprocess.Popen(command, cwd=str(cwd), env=env, shell=isinstance(command, str),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   start_new_session=True)
    except OSError as exc:
        return 127, f"{exc}\n"
    try:
        out, _ = process.communicate(timeout=timeout)
        code = process.returncode
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        out, _ = process.communicate()
        code = 124
        out += f"\ntimed out after {timeout} s\n".encode()
    return code, out.decode("utf-8", "replace")


def git(folder: Path, *args: str, ok=(0,)) -> str:
    ran = subprocess.run(["git", "-c", "core.quotePath=false", "-c", "core.hooksPath=/dev/null", "-C", str(folder),
                          *args], capture_output=True, timeout=TIMEOUT)
    if ran.returncode not in ok:
        said = ran.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Refused(f"git {args[0]} failed in {folder}: {said[-1] if said else ran.returncode}")
    return ran.stdout.decode("utf-8", "surrogateescape")


class Bench:
    def __init__(self, args):
        self.args = args
        self.data = Path(os.path.abspath(os.path.expanduser(args.data)))
        self.source = Path(os.path.realpath(os.path.expanduser(args.source)))
        self.runs_dir = Path(os.path.realpath(os.path.expanduser(args.runs_dir)))
        self.tasks_file = Path(os.path.realpath(os.path.expanduser(args.tasks)))
        spec = json.loads(self.tasks_file.read_text(encoding="utf-8"))
        self.pin = spec["pin"]
        self.tasks = {t["name"]: t for t in spec["tasks"]}
        self.folder = self.data / "bench" / "drafter"
        self.me = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
        self.state = None
        self._rates = None
        self._prices = {}

    # ------------------------------------------------------------------ state

    def load(self) -> None:
        path = self.folder / "state.json"
        if not path.exists():
            raise Refused("there is no bench yet: run init")
        self.state = json.loads(path.read_text(encoding="utf-8"))

    def save(self) -> None:
        write_atomic(self.folder / "state.json", json.dumps(self.state, indent=2) + "\n")

    def log(self, name: str, text: str) -> None:
        write_atomic(self.folder / "logs" / name, text)

    def fingerprint(self) -> str:
        """Of the bench's tasks and checks, and Orchestra's runner, gate and prices."""
        roots = [self.tasks_file.parent.parent, HERE] + [HERE.parents[1] / name for name in FIXED]
        found = hashlib.sha256()
        for root in roots:
            for path in sorted(root.rglob("*")):
                name = path.relative_to(root)
                if "__pycache__" in name.parts or path.suffix == ".pyc" or not path.is_file():
                    continue
                found.update(f"{name.as_posix()}\0".encode() + hashlib.sha256(path.read_bytes()).digest())
        return found.hexdigest()

    def require_unchanged(self) -> None:
        if self.state.get("files") != self.fingerprint():
            raise Refused("the bench's files or Orchestra's scripts changed since init: stop and report")

    def open_run(self) -> dict:
        run = next((r for r in self.state["runs"] if r["status"] == "open"), None)
        if run is None:
            raise Refused("no run is open: run next")
        self.follow_lead(run)
        return run

    # ------------------------------------------------------------------ money

    def price(self, session: str) -> Decimal:
        """A session's cost: from its transcript, else the figure kept from when it could be read."""
        if session in self._prices:
            return self._prices[session]
        kept = self.state["figures"].get(session)
        try:
            if not _SESSION.fullmatch(session):
                raise ValueError("not a session id")
            if self._rates is None:
                self._rates = ledger.load_rates()
            calls = ledger.session_calls(ledger.find_transcript(session))
            value = ledger.cost_of_calls(calls, self._rates).total
        except (ledger.LedgerError, OSError, ValueError):
            if kept is None:
                raise Refused(f"session {session} {UNPRICED}")
            value = Decimal(kept)
        self.state["figures"][session] = str(value)
        self._prices[session] = value
        return value

    def marked(self) -> list:
        out = []
        for path in sorted(drafter.mark_folder(self.data).glob("*.json")):
            try:
                mark = drafter.read_mark(path)
            except (OSError, ValueError):
                continue
            if "bench_run" in mark:
                out.append(mark["session"])
        return out

    def spent(self) -> Decimal:
        sessions = set(self.state["leads"]) | set(self.state["figures"]) | set(self.marked())
        return sum((self.price(s) for s in sorted(sessions)), Decimal(0))

    def follow_lead(self, run: dict) -> None:
        """When another Lead takes the run over, close the last one's share and start this one's."""
        if run["lead"] == self.me:
            return
        run["lead_before"] = str(self.lead_growth(run))
        run["lead"], run["lead_start"] = self.me, str(self.price(self.me))

    def lead_growth(self, run: dict) -> Decimal:
        grown = self.price(run["lead"]) - Decimal(run["lead_start"])
        return Decimal(run["lead_before"]) + max(grown, Decimal(0))

    # ------------------------------------------------------------------ runs and Drafters

    def copy_of(self, run: dict) -> Path:
        return self.runs_dir / run["name"] / "llama.cpp"

    def sessions_of(self, one: dict) -> list:
        found = [m["session"] for m in drafter.marks_for(self.data, one["job"])]
        if one.get("session") and one["session"] not in found:
            found.append(one["session"])
        return found

    def drafters_cost(self, drafters: list) -> Decimal:
        sessions = {s for one in drafters for s in self.sessions_of(one)}
        return sum((self.price(s) for s in sorted(sessions)), Decimal(0))

    def write_cap(self, run: dict) -> None:
        other = self.drafters_cost(run["drafters"][:-1])
        if run["arm"] == "A":
            other += self.lead_growth(run)
        write_atomic(self.folder / "caps" / f"{run['name']}.json", json.dumps({"other_usd": float(other)}) + "\n")

    def add_drafter(self, run: dict, family: str) -> dict:
        number = len(run["drafters"]) + 1
        one = {"job": f"bench-{run['name']}-d{number}", "family": family, "session": None, "app_id": None,
               "worked": False, "rounds": 0, "findings": []}
        run["drafters"].append(one)
        return one

    def title(self, run: dict, moved: bool) -> str:
        return f"Orchestra Drafter - bench {run['name']} Coding" + (" (Sonnet)" if moved else "")

    def start_json(self, run: dict, one: dict) -> dict:
        cap = self.tasks[run["task"]]["cap"]
        prompt = "\n".join([drafter.SENTINEL, f"job: {one['job']}", f"area: {self.copy_of(run)}", f"bench-cap: {cap}",
                            f"bench-run: {run['name']}", "", NO_WORK])
        return {"title": self.title(run, len(run["drafters"]) > 1),
                "model": models.approved(self.data)[one["family"]], "permission_mode": "acceptEdits",
                "background": "A Drafter of one bench run. The work comes in a later message.", "prompt": prompt}

    # ------------------------------------------------------------------ the copies

    def has_pin(self) -> bool:
        if not (self.source / ".git").exists():
            return False
        ran = subprocess.run(["git", "-C", str(self.source), "cat-file", "-e", f"{self.pin}^{{commit}}"],
                             capture_output=True, timeout=TIMEOUT)
        return ran.returncode == 0

    def make_copy(self, copy: Path) -> None:
        here = os.path.realpath(os.getcwd())
        if not str(copy).startswith(here + os.sep):
            raise Refused(f"{copy} is outside this folder, so a Drafter started here would have to ask to edit it: "
                          "run this from the repository folder")
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        if not (self.runs_dir / ".gitignore").exists():
            (self.runs_dir / ".gitignore").write_text("*\n")
        if os.path.lexists(copy.parent):
            raise Refused(f"{copy.parent} already exists and is from no earlier run of this bench")
        copy.parent.mkdir(parents=True)
        try:
            git(self.source, "clone", "-q", "--shared", "--no-checkout", str(self.source), str(copy))
            git(copy, "checkout", "-q", "--detach", self.pin)
            git(copy, "rm", "-q", "-f", "--ignore-unmatch", "--", *REMOVED)
            for name in REMOVED:
                if os.path.lexists(copy / name):
                    (copy / name).unlink()
            git(copy, "-c", "user.name=bench", "-c", "user.email=bench@localhost", "-c", "commit.gpgsign=false",
                "commit", "-q", "--allow-empty", "-m", "bench: remove the agent files")
        except BaseException:
            shutil.rmtree(copy.parent, ignore_errors=True)
            raise

    def changed(self, copy: Path) -> tuple:
        """(tracked, untracked) files of a run copy that differ from its HEAD, ignored ones left out."""
        tracked = git(copy, "diff", "--name-only", "-z", "--no-renames", "HEAD").split("\0")
        untracked = git(copy, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
        return [f for f in tracked if f], [f for f in untracked if f]

    def diff(self, copy: Path, untracked: list) -> str:
        out = git(copy, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "HEAD")
        for name in untracked:
            if (copy / name).is_symlink() or (copy / name).is_dir():
                out += f"new: {name} (a symlink or a folder)\n"
                continue
            out +=git(copy, "diff", "--no-ext-diff", "--no-textconv", "--no-index", "--", "/dev/null", name,
                       ok=(0, 1))
        return out.encode("utf-8", "replace").decode("utf-8")

    def reset_source(self, build: bool = False) -> None:
        git(self.source, "checkout", "-q", "-f", "--detach", self.pin)
        git(self.source, "checkout", "-q", "--", ".")
        git(self.source, "clean", "-qfd", "-e", "build/", "-e", ".claude/")
        for name in REMOVED:
            if os.path.lexists(self.source / name):
                (self.source / name).unlink()
        if build and (self.source / "build").is_dir():
            sh(["ninja", "-C", "build"], self.source)

    def apply(self, copy: Path, files: list) -> None:
        """Copy or delete the changed files in the source. All are checked before any is touched."""
        for name in files:
            parts = name.split("/")
            if os.path.isabs(name) or ".." in parts or any(p.casefold() in (".git", ".claude") for p in parts):
                raise Unusable(f"{name!r} may not be changed")
            walked = copy
            for part in parts:
                walked = walked / part
                if walked.is_symlink():
                    raise Unusable(f"{name!r} is, or is under, a symlink")
            if (copy / name).is_dir() or name.endswith("/"):
                raise Unusable(f"{name!r} is a folder or a repository of its own")
        gone = [n for n in files if not (copy / n).exists()]
        for name in gone + [n for n in files if n not in gone]:
            target = self.source / name
            parent = os.path.realpath(target.parent)
            if parent != str(self.source) and not parent.startswith(str(self.source) + os.sep):
                raise Unusable(f"{name!r} leads out of the source")
            if target.is_symlink() or target.is_file():
                target.unlink()
            if name not in gone:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(copy / name, target)
                shutil.copymode(copy / name, target)

    def judged(self, copy: Path, files: list, commands: list, env=None) -> list:
        """(command, exit code, output) of the commands on a clean source with the run's changes, up to the first
        that fails."""
        self.reset_source()
        results = []
        try:
            self.apply(copy, files)
            for command in commands:
                code, out = sh(command, self.source, env)
                results.append((command, code, out))
                if code:
                    break
        finally:
            self.reset_source()
        return results

    # ------------------------------------------------------------------ actions

    def init(self) -> None:
        if not self.has_pin():
            raise Refused(f"{self.source} is missing or does not hold the pin {self.pin}")
        if (self.folder / "state.json").exists():
            self.load()
            self.require_unchanged()
        else:
            runs = []
            for task in self.tasks:
                for arm in ARMS:
                    runs.append({"id": f"r{len(runs) + 1:02d}", "task": task, "arm": arm, "status": "pending",
                                 "drops": 0, "tries": []})
            self.state = {"leads": [], "figures": {}, "runs": runs, "files": self.fingerprint()}
        if self.me not in self.state["leads"]:
            self.state["leads"].append(self.me)
        self.save()
        print(f"Bench ready: {len(self.state['runs'])} runs. This session is a bench Lead.")

    def next(self) -> None:
        running = next((r for r in self.state["runs"] if r["status"] == "open"), None)
        if running:
            raise Refused(f"run {running['name']} is open: finish or drop it first")
        run = next((r for r in self.state["runs"] if r["status"] != "done"), None)
        if run is None:
            raise Refused("every run is finished: report")
        cap = self.tasks[run["task"]]["cap"]
        spent = self.spent()
        if BUDGET - spent < Decimal(str(cap)):
            self.save()
            raise Refused(f"{money(spent)} of ${BUDGET} is spent and the next run may cost ${cap}: stop: report")
        name = run["id"] if not run["drops"] else f"{run['id']}-{run['drops'] + 1}"
        lead_start = str(self.price(self.me))
        run["name"] = name
        self.make_copy(self.copy_of(run))
        run.update(status="open", opened_at=time.time(), started_at=None, lead=self.me, lead_start=lead_start,
                   lead_before="0", drafters=[], rounds=0, moveups=0, failed_checks=0, checks=0, checked=False,
                   action=None)
        one = self.add_drafter(run, FAMILY[run["arm"]])
        write_atomic(self.folder / "caps" / f"{name}.json", json.dumps({"other_usd": 0}) + "\n")
        self.save()
        print(json.dumps(self.start_json(run, one), indent=2))

    def started(self) -> None:
        run = self.open_run()
        run["drafters"][-1]["app_id"] = self.args.session_id
        self.save()
        print(f"Recorded for {run['drafters'][-1]['job']}.")

    def work(self) -> None:
        run = self.open_run()
        if run["action"]:
            raise Refused("run move-up" if run["action"] == "move-up" else "finish the run")
        one, copy = run["drafters"][-1], self.copy_of(run)
        marks = drafter.marks_for(self.data, one["job"])
        if len(marks) != 1:
            raise Refused(f"{len(marks)} marks have the job {one['job']}, not one: give this Drafter no work")
        mark = marks[0]
        if (mark["areas"] != [str(copy)] or mark.get("cap_usd") != self.tasks[run["task"]]["cap"]
                or mark.get("bench_run") != run["name"] or mark["session"] in self.state["leads"]):
            raise Refused(f"the mark of {one['job']} does not have this run's area, cap and run: give it no work")
        one["session"], one["worked"] = mark["session"], True
        self.write_cap(run)
        if run["started_at"] is None:
            run["started_at"] = time.time()
        self.save()
        task = (self.tasks_file.parent / self.tasks[run["task"]]["work"]).read_text(encoding="utf-8").strip()
        said = (f"{task}\n\nWork in {copy}. Use absolute paths, and give Grep and Glob a path inside it. You cannot run "
                "anything: change the files only. When done, say what you changed and what you are unsure of.")
        if run["moveups"]:
            found = list(dict.fromkeys(k for d in run["drafters"] for k in d.get("earlier", []) + d["findings"]))
            said += f"\n\nOpen findings: {', '.join(found) or 'none recorded'}."
        print(said)

    def check(self) -> None:
        run = self.open_run()
        if run["arm"] != "A":
            raise Refused("arm B has no check")
        if not run["drafters"][-1]["worked"]:
            raise Refused("this Drafter has had no work: run work")
        if run["action"]:
            raise Refused("run move-up" if run["action"] == "move-up" else "finish the run")
        task, copy = self.tasks[run["task"]], self.copy_of(run)
        tracked, untracked = self.changed(copy)
        files = tracked + untracked
        diff = self.diff(copy, untracked)
        output, passed = "Nothing changed.\n", False
        if files:
            try:
                results = self.judged(copy, files, task["visible"])
            except Unusable as exc:
                output = f"The changes cannot be judged: {exc}.\n"
            else:
                output = "".join(f"$ {command}\n{out.rstrip()}\n[exit {code}]\n" for command, code, out in results)
                passed = all(code == 0 for _, code, _ in results)
                only = ONLY_FILE.get(run["task"])
                if only and files != [only]:
                    output += f"Only {only} may change.\n"
                    passed = False
        run["checks"] += 1
        run["checked"] = True
        run["failed_checks"] = 0 if passed else run["failed_checks"] + 1
        self.log(f"{run['name']}-check-{run['checks']}.diff", diff)
        self.log(f"{run['name']}-check-{run['checks']}.log", output)
        self.save()
        tail = "\n".join(output.splitlines()[-TAIL:])
        print(f"Changed files:\n{chr(10).join(files) or 'none'}\n\nDiff:\n{diff}\nOutput:\n{tail}\n\n"
              f"Check: {'pass' if passed else 'fail'}")

    def round(self) -> None:
        args = self.args
        found = list(dict.fromkeys(k.strip() for k in (args.findings or "").split(",") if k.strip()))
        run = self.open_run()
        if run["arm"] != "A":
            raise Refused("arm B has no round")
        if run["action"]:
            raise Refused("run move-up" if run["action"] == "move-up" else "finish the run")
        if not run["checked"]:
            raise Refused("run check first")
        if not (found or args.false_claim or args.outside_area or args.cannot):
            raise Refused("a round needs a finding (--findings) or a flag")
        one = run["drafters"][-1]
        again = [k for k in found if k in one["findings"]]
        reason = ("the Drafter says it cannot" if args.cannot
                  else "a false claim" if args.false_claim
                  else "an edit outside the area was tried" if args.outside_area
                  else f"the same finding twice: {', '.join(again)}" if again
                  else "two failed checks in a row" if run["failed_checks"] >= 2
                  else f"the limit of {MAX_ROUNDS} rounds is reached" if one["rounds"] >= MAX_ROUNDS
                  else None)
        one["findings"] = list(dict.fromkeys(one["findings"] + found))
        if reason is None:
            self.write_cap(run)
            one["rounds"] += 1
            run["rounds"] += 1
            run["checked"] = False
            said = f"Round {one['rounds']} of {MAX_ROUNDS}: send it by message"
        elif one["family"] == "haiku":
            run["action"] = "move-up"
            said = f"Move up: {reason}. Run move-up."
        else:
            run["action"] = "stop"
            said = f"Stop: finish the run ({reason})"
        self.save()
        print(said)

    def move_up(self) -> None:
        run = self.open_run()
        if self.args.refused:
            return self.keep_session(run)
        if run["action"] != "move-up":
            raise Refused("no move-up was called")
        one = self.add_drafter(run, "sonnet")
        run.update(action=None, checked=False, failed_checks=0, moveups=run["moveups"] + 1)
        self.write_cap(run)
        self.save()
        print(json.dumps(self.start_json(run, one), indent=2))

    def keep_session(self, run: dict) -> None:
        """The Sonnet start was refused: the Haiku Drafter's session goes on, on Sonnet."""
        drafters = run["drafters"]
        unstarted = len(drafters) == 2 and not (drafters[1]["worked"] or drafters[1]["app_id"])
        if not (run["action"] == "move-up" or unstarted):
            raise Refused("there is no move-up that is still to be started")
        old = drafters[0]
        if not old["app_id"]:
            raise Refused(f"no session id is recorded for {old['job']}: run started first")
        del drafters[1:]
        old.update(family="sonnet", earlier=old["findings"], findings=[], rounds=0)
        run.update(action=None, checked=False, failed_checks=0, moveups=1)
        self.write_cap(run)
        self.save()
        print(json.dumps({"session_id": old["app_id"], "model": models.approved(self.data)["sonnet"],
                          "title": self.title(run, True)}, indent=2))

    def finish(self) -> None:
        ended = time.time()
        run = self.open_run()
        if run["started_at"] is None:
            raise Refused("the run has had no work: run work, or drop it")
        task, copy = self.tasks[run["task"]], self.copy_of(run)
        judge = (self.tasks_file.parent / task["judge"]).resolve()
        if not judge.is_file():
            raise Refused(f"the hidden check {judge} is missing")
        self.require_models(run)
        lead = self.lead_growth(run)
        dollars = self.drafters_cost(run["drafters"]) + (lead if run["arm"] == "A" else 0)
        tracked, untracked = self.changed(copy)
        self.log(f"{run['name']}-final.diff", self.diff(copy, untracked))
        try:
            results = self.judged(copy, tracked + untracked, [f"bash {shlex.quote(str(judge))}"],
                                  {**os.environ, "ORCHESTRA_BENCH": str(self.source)})
            passed, output = results[0][1] == 0, results[0][2]
        except Unusable as exc:
            passed, output = False, f"The changes cannot be judged: {exc}.\n"
        self.reset_source(build=True)
        self.log(f"{run['name']}-judge.log", output)
        run.update(status="done", finished_at=ended, seconds=ended - run["started_at"], passed=passed,
                   dollars=str(dollars), lead_dollars=str(lead))
        self.save()
        print(f"Recorded {run['name']}. Spent so far {money(self.spent())} of ${BUDGET}.")
        self.save()

    def require_models(self, run: dict) -> None:
        """A run counts only when each Drafter that had work ran on its arm's model."""
        approved = models.approved(self.data)
        for one in (d for d in run["drafters"] if d["worked"]):
            families = {one["family"], "haiku"} if "earlier" in one else {one["family"]}
            used = set()
            for session in self.sessions_of(one):
                self.price(session)
                try:
                    used |= {call.model for call in ledger.session_calls(ledger.find_transcript(session))}
                except (ledger.LedgerError, OSError, ValueError):
                    raise Refused(f"the models of {one['job']} cannot be read: stop and report") from None
            other = sorted(m for m in used if not any(m.startswith(approved[f]) for f in families))
            if other or not used:
                raise Refused(f"{one['job']} ran on {', '.join(other) or 'no model'}, not {one['family']}: drop the run")

    def drop(self) -> None:
        run = next((r for r in self.state["runs"] if r["status"] == "open"), None)
        if run is None:
            raise Refused("no run is open")
        for session in [s for one in run["drafters"] for s in self.sessions_of(one)]:
            try:
                self.price(session)
            except Refused:  # next refuses until it can be priced
                pass
        run["tries"].append({"name": run["name"], "reason": self.args.reason, "dropped_at": time.time(),
                             "drafters": run["drafters"]})
        run.update(status="pending", drops=run["drops"] + 1, drafters=[])
        self.save()
        print(f"Dropped {run['name']}; next takes {run['id']} again.")

    def status(self) -> None:
        spent = self.spent()
        self.save()
        for run in self.state["runs"]:
            print(f"{run['id']}  {run['task']}  {run['arm']}  {run['status']}")
        print(f"Spent {money(spent)} of ${BUDGET}.")

    def report(self) -> None:
        runs = self.state["runs"]
        left = [r["id"] for r in runs if r["status"] != "done"]
        if left and not self.args.stopped:
            raise Refused(f"{len(left)} runs are unfinished: run them, or report --stopped")
        for task in self.tasks:
            print(f"## {task}")
            print("| run | arm | pass | rounds | move-ups | seconds | dollars | Lead's share |")
            print("| --- | --- | --- | --- | --- | --- | --- | --- |")
            for r in (r for r in runs if r["task"] == task):
                if r["status"] != "done":
                    print(f"| {r['id']} | {r['arm']} | not finished | - | - | - | - | - |")
                    continue
                print(f"| {r['id']} | {r['arm']} | {'pass' if r['passed'] else 'fail'} | {r['rounds']} | "
                      f"{r['moveups']} | {r['seconds']:.0f} | {Decimal(r['dollars']):.4f} | "
                      f"{Decimal(r['lead_dollars']):.4f} |")
            decision = decide([r for r in runs if r["task"] == task])
            print(f"Decision: {'not decided' if decision is None else 'Haiku' if decision else 'stays on Sonnet'}\n")
        gets = [kind for kind, tasks in KINDS
                if all(t in self.tasks and decide([r for r in runs if r["task"] == t]) for t in tasks)]
        print(f"nest.haiku_kinds gets: {', '.join(gets) or 'nothing'}")
        try:
            print(f"Spent {money(self.spent())} of ${BUDGET}.")
        except Refused as exc:
            print(f"Spent: {exc}.")
        self.save()


def decide(runs: list):
    """RULE.md for one task's runs: True when Haiku takes the kind, None when it is not decided."""
    if len(runs) != len(ARMS) or any(r["status"] != "done" for r in runs):
        return None
    a, b = ([r for r in runs if r["arm"] == arm] for arm in "AB")

    def mean(group, key):
        return sum(Decimal(str(r[key])) for r in group) / len(group)

    return (all(r["passed"] for r in a) and mean(a, "dollars") < mean(b, "dollars")
            and mean(a, "seconds") <= Decimal("1.5") * mean(b, "seconds"))


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="bench.py")
    top.add_argument("--data", default=DATA)
    top.add_argument("--source", default=SOURCE)
    top.add_argument("--runs-dir", default=RUNS_DIR)
    top.add_argument("--tasks", default=str(HERE / "tasks.json"))
    actions = top.add_subparsers(dest="action", required=True)
    for name in ("init", "next", "work", "check", "finish", "status"):
        actions.add_parser(name)
    actions.add_parser("started").add_argument("--session-id", required=True)
    one = actions.add_parser("round")
    one.add_argument("--findings")
    for flag in ("--false-claim", "--outside-area", "--cannot"):
        one.add_argument(flag, action="store_true")
    actions.add_parser("move-up").add_argument("--refused", action="store_true")
    actions.add_parser("drop").add_argument("--reason", required=True)
    actions.add_parser("report").add_argument("--stopped", action="store_true")
    return top


def main(argv: list) -> int:
    args = parser().parse_args(argv)
    try:
        bench = Bench(args)
        if not _SESSION.fullmatch(bench.me):
            raise Refused("CLAUDE_CODE_SESSION_ID is not set: the Lead's session is unknown")
        os.environ["CLAUDE_PLUGIN_DATA"] = str(bench.data)  # the ledger takes approved models' prices from it
        if args.action != "init":
            bench.load()
            if bench.me not in bench.state["leads"]:
                raise Refused("this session is not a bench Lead: run init")
            if args.action in FIXED_FOR:
                bench.require_unchanged()
        getattr(bench, args.action.replace("-", "_"))()
        return 0
    except Refused as exc:
        print(f"Refused: {exc}")
    except (OSError, ValueError, KeyError, ledger.LedgerError, subprocess.SubprocessError) as exc:
        print(f"Refused: {type(exc).__name__}: {' '.join(str(exc).split())}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
