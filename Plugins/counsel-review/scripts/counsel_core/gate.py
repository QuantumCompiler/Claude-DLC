"""A review that a script waits for: `counsel.py gate`.

Another tool (Orchestra's build runner) uses this as its review stage: it runs a self review of a repository's
change in a Claude Code run of its own, the same run an automatic review uses (reading, git and counsel.py
only), waits for it, and prints the findings. Unlike an automatic review:

- the model is pinned (`model`): the reviewers say `inherit`, and a run of its own would otherwise inherit the
  user's default model;
- the run's session is kept under a known id (`session_id`), so the caller can price it from its transcript;
- the run is found by a gate id put in its environment, recorded by `runs.start`, not guessed from timing.

Everything about the review itself (the routine, the skills, the hunter, the checks on findings) stays the
review skill's, so a gate review is an ordinary review: it opens in the app like any other.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import uuid

from . import auto, runs

TIMEOUT = 3600  # one gate review, before it is stopped
LEVELS = ('critical', 'medium', 'low')


def review_args(repo, base, routine, context=(), skills=None, previous=None, carry=False) -> list:
    args = ['self', '--repo', str(repo), '--routine', routine, '--base', base]
    for c in context or ():
        args += ['--context', str(c)]
    if skills:
        args += ['--skills', ','.join(skills)]
    if previous:
        args += ['--from', previous]
        if carry:
            args.append('--carry')
    return args


def command(args: list, cwd: str, gate_id: str, session_id: str, model: str | None = None,
            claude: str | None = None) -> dict:
    """What to start the gate's run with: auto.headless's command, keeping the session and pinning the model."""
    cmd = auto.headless(args, cwd, claude)
    argv = list(cmd['argv'])
    i = argv.index('--no-session-persistence')
    argv[i:i + 1] = ['--session-id', session_id]
    if model:
        argv += ['--model', model]
    return {'argv': argv, 'cwd': cmd['cwd'], 'env': cmd['env'] | {'COUNSEL_GATE_ID': gate_id}}


def find_run(gate_id: str) -> str | None:
    for d in sorted(runs.runs_dir().iterdir(), reverse=True):
        try:
            st = json.loads((d / 'state.json').read_text())
        except (OSError, ValueError):
            continue
        if (st.get('inputs') or {}).get('gate_id') == gate_id:
            return st['run_id']
    return None


def run(repo, base, routine, context=(), skills=None, previous=None, carry=False, model=None,
        session_id=None, claude=None, timeout=TIMEOUT, launch=None) -> dict:
    """Run the review and wait for it. Returns the run id, its phase, counts and findings; or an error."""
    gate_id = secrets.token_hex(8)
    session_id = session_id or str(uuid.uuid4())
    cmd = command(review_args(repo, base, routine, context, skills, previous, carry), str(repo), gate_id,
                  session_id, model, claude)
    out = {'run_id': None, 'session_id': session_id, 'phase': None, 'counts': None, 'findings': [], 'error': None}
    try:
        if launch:
            code, printed = launch(cmd)
        else:
            p = subprocess.run(cmd['argv'], cwd=cmd['cwd'], env=cmd['env'], capture_output=True, text=True,
                               timeout=timeout, stdin=subprocess.DEVNULL)
            code, printed = p.returncode, (p.stdout or '')[-4000:] + (p.stderr or '')[-4000:]
    except FileNotFoundError:
        return out | {'error': f"{cmd['argv'][0]} is not installed or not on the PATH"}
    except subprocess.TimeoutExpired:
        code, printed = 124, f'the review ran past {timeout} s and was stopped'
    run_id = find_run(gate_id)
    if not run_id:
        return out | {'error': f'no review was started (exit code {code}): {printed.strip()[-600:]}'}
    st = runs.load_state(run_id)
    d = runs.run_dir(run_id)
    f = d / 'findings.json'
    found = json.loads(f.read_text()) if f.exists() else {}
    out |= {'run_id': run_id, 'run_dir': str(d), 'phase': st.get('phase'), 'counts': found.get('counts') or st.get('counts'),
            'findings': found.get('findings', [])}
    if st.get('phase') != 'done':
        out['error'] = st.get('error') or (f'the review stopped in its {st.get("phase")} phase (exit code {code}): '
                                           + printed.strip()[-600:])
    return out
