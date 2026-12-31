"""A review that a script waits for: `counsel.py gate`.

A script can use this as its review stage: it runs a self review of a repository's change in a Claude Code run of
its own that does the whole review in one session (reading, git and counsel.py only), waits for it, and prints the
findings. It does not use Orchestra's engine; Orchestra's review_gate did until 0.13.0, when it began to run the
job pack itself. Unlike an automatic review:

- the model is pinned (`model`): the reviewers say `inherit`, and a run of its own would otherwise inherit the
  user's default model;
- the run's session is kept under a known id (`session_id`), so the caller can price it from its transcript;
- the run is found by a gate id put in its environment, recorded by `runs.start`, not guessed from timing.

Everything about the review itself (the routine, the skills, the hunter, the checks on findings) stays the
same (assets/gate-review.md), so a gate review is an ordinary review: it opens in the app like any other.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import uuid
from pathlib import Path

from . import auto, paths, runs, sandbox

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


def _quote(a: str) -> str:
    return a if re.fullmatch(r'[A-Za-z0-9_./:@#!%+=,-]+', a) else '"' + a.replace('"', '\\"') + '"'


def _option(args: list, name: str) -> list:
    return [args[i + 1] for i, a in enumerate(args[:-1]) if a == name]


def _inputs(args: list, root: str) -> tuple[list, list, list]:
    """(folders, files) the review reads besides the repository: what was attached to it or to its routine,
    and the folders of the skills it may run. The third is the attached items alone."""
    from . import catalog, routines, settings
    attached, skills = list(_option(args, '--context')), []
    with paths.project(root):
        try:
            r = routines.load((_option(args, '--routine') or [settings.load()['routine']])[0])
            attached += r.get('attach') or []
            picked = [n for x in _option(args, '--skills') for n in x.split(',')]
            known = catalog.skills()
            pool = [known[n] for n in picked if n in known] if picked else catalog.pool(r)
            skills = sandbox.skill_folders([s['path'] for s in pool])
        except (ValueError, OSError):
            pass  # `start` says what is wrong
    items = [Path(p).expanduser().resolve() for p in attached]
    items = [p for p in items if sandbox.readable(p)]
    return ([str(p) for p in items if p.is_dir()] + skills, [str(p) for p in items if p.is_file()],
            [str(p) for p in items])


def headless(args: list, cwd: str, claude: str | None = None) -> dict:
    """A Claude Code run of its own that does the review in one session (assets/gate-review.md): it may read and
    search the repository, what was attached and the skills, run Foundry's own script (which reads git, safegit),
    start the review agents and write the review's files in a folder of this run's own; everything else is refused
    (see sandbox). Returns what to start it with: argv, cwd and env."""
    text = (paths.PLUGIN_ROOT / 'assets' / 'gate-review.md').read_text()
    prompt = text.replace('${CLAUDE_PLUGIN_ROOT}', str(paths.PLUGIN_ROOT)).replace(
        '$ARGUMENTS', ' '.join(_quote(a) for a in args))
    root = str(paths._toplevel(cwd) or Path(cwd).resolve())
    work = str(paths.default_work_dir() / ('run-' + secrets.token_hex(8)))
    folders, files, attached = _inputs(args, root)
    folders = [root, str(paths.PLUGIN_ROOT), *folders]
    argv = sandbox.command(claude or shutil.which('claude') or 'claude', prompt,
                           ['Read', 'Grep', 'Glob', 'Bash', 'Write', 'Edit', 'Agent'],
                           [*folders, work], files, edit=[work])
    env = auto.clean_env() | {'COUNSEL_WORK_DIR': work, 'COUNSEL_GIT_ROOTS': os.pathsep.join([*folders, work]),
                              'COUNSEL_READ': os.pathsep.join([root, *attached])}
    return {'argv': argv, 'cwd': cwd, 'env': env}


def command(args: list, cwd: str, gate_id: str, session_id: str, model: str | None = None,
            claude: str | None = None) -> dict:
    """What to start the gate's run with: headless(), keeping the session and pinning the model."""
    cmd = headless(args, cwd, claude)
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
            'findings': found.get('findings', []), 'unread': found.get('unread', [])}
    if st.get('phase') != 'done':
        out['error'] = st.get('error') or (f'the review stopped in its {st.get("phase")} phase (exit code {code}): '
                                           + printed.strip()[-600:])
    return out
