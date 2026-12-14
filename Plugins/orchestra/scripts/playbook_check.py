#!/usr/bin/env python3
"""The playbook's check stage: `playbook_check.py <data_dir> <session_id>`.

Runs the '## Check' commands from the run's rules file (written by the user) in the project folder, one
after another, stopping at the first failure. The full output goes to a log file; what is printed is
Gatekeeper's plain-rule summary. The exit code is the real one from the first failing command (or 0),
and the failure count and names are copied from the log, never from a model.

The commands run in a detached runner (`--run`), so a check longer than the Bash tool's 10-minute limit
still finishes: each call waits up to the run's `check_wait_s`, and if the check is still going it says
so and asks for the same command again, which picks up the same runner. Each command is stopped after
the run's `check_timeout_s`.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra_core import gate, playbook  # noqa: E402
from orchestra_core.digest import log_event  # noqa: E402



def job_dir(state: dict, data_dir: Path, n: int) -> Path:
    d = playbook.state_run_dir(state, data_dir) / f"check-{n}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_commands(data_dir: Path, session: str, n: int) -> int:
    """The runner: run every check command, write the logs and then result.json."""
    state = playbook.load(data_dir, session)
    jd = job_dir(state, data_dir, n)
    timeout = int(state.get("check_timeout_s") or playbook.CHECK_TIMEOUT_S)
    logdir = playbook.state_run_dir(state, data_dir)
    code, parts, failed_log = 0, [], ""
    for i, cmd in enumerate(state["rules"]["check_commands"], 1):
        cmd_text = cmd.replace("{target}", state.get("target") or "").replace("{source}", state.get("source") or "")
        log = logdir / f"check-{n}-{i}.log"
        started = time.monotonic()
        with open(log, "w") as out_fh:
            proc = subprocess.Popen(cmd_text, shell=True, cwd=state["project"], stdout=out_fh, stderr=subprocess.STDOUT,
                                    text=True, start_new_session=True, env={**os.environ, "ORCHESTRA_PLAYBOOK": "1"})
            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                rc = 124
        out = log.read_text(errors="replace")
        if rc == 124 and time.monotonic() - started >= timeout:
            out += f"\n[orchestra] timed out after {timeout} s"
            log.write_text(out)
        s = gate.summarize(out)
        parts.append(f"$ {cmd_text}\n" + gate.format_summary(cmd_text.split()[0], rc, s, str(log)))
        if rc != 0:
            code, failed_log = rc, str(log)
            break
    tmp = jd / "result.tmp"
    tmp.write_text(json.dumps({"code": code, "summary": "\n\n".join(parts), "failed_log": failed_log}))
    os.replace(tmp, jd / "result.json")
    return 0


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
    except (ProcessLookupError, subprocess.TimeoutExpired, PermissionError):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        proc.wait()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a finished child of ours that nobody reaped is a zombie: not running
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


def front(data_dir: Path, session: str) -> int:
    state = playbook.load(data_dir, session)
    if state is None:
        print("Orchestra playbook: no playbook run in this session.")
        return 2
    if not state["next"].get("check"):
        print(playbook.instruction(state, data_dir))
        return 2
    n = len(state["checks"]) + 1
    jd = job_dir(state, data_dir, n)
    runner = jd / "runner.json"
    result = jd / "result.json"
    if not runner.exists():
        with open(jd / "runner.err", "w") as err_fh:
            proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--run", str(data_dir), session, str(n)],
                                    start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=err_fh)
        runner.write_text(json.dumps({"pid": proc.pid, "started": time.time()}))
        log_event(data_dir, {"session": session, "part": "playbook", "action": "check_started", "n": n})
    info = json.loads(runner.read_text())
    wait = float(state.get("check_wait_s") or playbook.CHECK_WAIT_S)
    deadline = time.monotonic() + wait
    while not result.exists():
        if not _alive(info["pid"]):
            time.sleep(0.2)  # the runner writes result.json just before it exits
            if result.exists():
                break
            err = (jd / "runner.err").read_text(errors="replace")[-2000:] if (jd / "runner.err").exists() else ""
            result.write_text(json.dumps({"code": 1, "failed_log": str(jd / "runner.err"),
                                          "summary": "[orchestra] the check runner stopped without a result.\n" + err}))
            break
        if time.monotonic() >= deadline:
            ran = int(time.time() - info["started"])
            print(f"Orchestra playbook check {n}: still running ({ran} s so far; each command may run "
                  f"{state.get('check_timeout_s') or playbook.CHECK_TIMEOUT_S} s).\n")
            print("Orchestra playbook, next step: run the same command again with Bash, with timeout 600000, exactly: "
                  f"`{playbook.check_command(state, data_dir)}`")
            return 0  # not a result: the check has neither passed nor failed yet
        time.sleep(min(1.0, max(0.05, deadline - time.monotonic())))
    res = json.loads(result.read_text())
    code, summary = res["code"], res["summary"]
    with playbook.update(data_dir, session) as box:
        st = box["data"]
        if len(st["checks"]) + 1 == n and st["next"].get("check"):  # not already recorded by another call
            playbook.after_check(st, code == 0, code, summary, res["failed_log"])
            if st["done"]:
                log_event(data_dir, {"session": session, "part": "playbook", "action": "finished", "outcome": st["outcome"]})
            log_event(data_dir, {"session": session, "part": "playbook", "action": "check", "n": n, "exit": code})
        nxt = playbook.instruction(st, data_dir)
    print(f"Orchestra playbook check {n}: {'passed' if code == 0 else f'FAILED, exit code {code}'}\n")
    print(summary)
    print("\n" + nxt)
    return code


def main() -> int:
    if len(sys.argv) == 5 and sys.argv[1] == "--run":
        return run_commands(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    if len(sys.argv) != 3:
        print("usage: playbook_check.py <data_dir> <session_id>", file=sys.stderr)
        return 2
    return front(Path(sys.argv[1]), sys.argv[2])


if __name__ == "__main__":
    sys.exit(main())
