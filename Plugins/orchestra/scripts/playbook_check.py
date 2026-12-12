#!/usr/bin/env python3
"""The playbook's check stage: `playbook_check.py <data_dir> <session_id>`.

Runs the '## Check' commands from the run's rules file (written by the user) in the project folder, one
after another, stopping at the first failure. The full output goes to a log file; what is printed is
Gatekeeper's plain-rule summary. The exit code is the real one from the first failing command (or 0),
and the failure count and names are copied from the log, never from a model.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra_core import gate, playbook  # noqa: E402
from orchestra_core.digest import log_event  # noqa: E402

TIMEOUT_S = 900


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: playbook_check.py <data_dir> <session_id>", file=sys.stderr)
        return 2
    data_dir, session = Path(sys.argv[1]), sys.argv[2]
    state = playbook.load(data_dir, session)
    if state is None:
        print("Orchestra playbook: no playbook run in this session.")
        return 2
    if not state["next"].get("check"):
        print(playbook.instruction(state, data_dir))
        return 2
    n = len(state["checks"]) + 1
    logdir = playbook.run_dir(data_dir, session)
    code, parts, failed_log = 0, [], ""
    for i, cmd in enumerate(state["rules"]["check_commands"], 1):
        cmd_text = cmd.replace("{target}", state["target"]).replace("{source}", state["source"])
        try:
            r = subprocess.run(cmd_text, shell=True, cwd=state["project"], capture_output=True, text=True,
                               timeout=TIMEOUT_S, env={**os.environ, "ORCHESTRA_PLAYBOOK": "1"})
            out, rc = r.stdout + (("\n" + r.stderr) if r.stderr else ""), r.returncode
        except subprocess.TimeoutExpired as exc:
            out, rc = (exc.stdout or "") if isinstance(exc.stdout, str) else "", 124
            out += f"\n[orchestra] timed out after {TIMEOUT_S} s"
        log = logdir / f"check-{n}-{i}.log"
        log.write_text(out)
        s = gate.summarize(out)
        parts.append(f"$ {cmd_text}\n" + gate.format_summary(cmd_text.split()[0], rc, s, str(log)))
        if rc != 0:
            code, failed_log = rc, str(log)
            break
    summary = "\n\n".join(parts)
    with playbook.update(data_dir, session) as box:
        st = box["data"]
        playbook.after_check(st, code == 0, code, summary, failed_log)
        if st["done"]:
            log_event(data_dir, {"session": session, "part": "playbook", "action": "finished", "outcome": st["outcome"]})
        log_event(data_dir, {"session": session, "part": "playbook", "action": "check", "n": n, "exit": code})
        nxt = playbook.instruction(st, data_dir)
    print(f"Orchestra playbook check {n}: {'passed' if code == 0 else f'FAILED, exit code {code}'}\n")
    print(summary)
    print("\n" + nxt)
    return code


if __name__ == "__main__":
    sys.exit(main())
