"""The Reviews archive: every saved review run, across repositories, as the web app lists and shows them.

A run's folder (<data>/runs/<run_id>/) already holds all of it: state.json (choices, phase, counts),
change.json (what was reviewed), plan.json (the hunter's plan), findings.json (kept and dropped findings),
and comments.json (a PR/MR draft and what was posted). Nothing here changes a run except delete().
"""
import json
import re
import shutil
import time
from pathlib import Path

from . import gitx, runs, triage

RUN_ID = re.compile(r'^\d{8}-\d{6}-[0-9a-f]{4}$')
FINISHED = ('done', 'failed')


def _load(d: Path, name: str, default=None):
    try:
        return json.loads((d / name).read_text())
    except (OSError, ValueError):
        return default


def _check_id(run_id: str) -> Path:
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise ValueError(f'{run_id!r} is not a review id')
    return runs.run_dir(run_id)


def status(state: dict, now: float | None = None) -> str:
    """running, done, failed, or abandoned (a run that stopped reporting without finishing)."""
    phase = state.get('phase')
    if phase in FINISHED:
        return phase
    now = time.time() if now is None else now
    return 'abandoned' if now - state.get('updated_at', 0) > runs.STALE else 'running'


def what(state: dict, change: dict | None) -> dict:
    """What was reviewed, in words: a title and a subtitle."""
    i = state.get('inputs', {})
    c = change or {}
    if i.get('mode') == 'peer':
        pr = c.get('pr') or {}
        mark = '!' if (c.get('forge') or i.get('forge')) == 'gitlab' else '#'
        number = pr.get('number')
        title = f"{'MR' if mark == '!' else 'PR'} {mark}{number}" if number else f"PR/MR {i.get('target') or ''}".strip()
        return {'title': title, 'subtitle': pr.get('title') or '', 'url': pr.get('url')}
    head, base = c.get('head'), c.get('base')
    title = head or 'Your branch'
    sub = f'against {base}' if base else ''
    if c.get('uncommitted'):
        sub = (sub + ', with uncommitted changes').lstrip(', ')
    return {'title': title, 'subtitle': sub, 'url': None}


def _summary(d: Path, now: float) -> dict | None:
    state = _load(d, 'state.json')
    if not isinstance(state, dict) or 'run_id' not in state:
        return None
    change = _load(d, 'change.json')
    root = state.get('repo_root') or ''
    stats = (change or {}).get('stats') or {}
    return {
        'run_id': state['run_id'],
        'repo_root': root,
        'repo': Path(root).name or root,
        'inputs': state.get('inputs', {}),
        'phase': state.get('phase'),
        'status': status(state, now),
        'reviewers': state.get('reviewers', {'done': 0, 'total': 0}),
        'counts': state.get('counts'),
        'started_at': state.get('started_at'),
        'updated_at': state.get('updated_at'),
        'what': what(state, change),
        'files': len((change or {}).get('files') or []),
        'stats': stats,
        'error': state.get('error'),
    }


def current_repo(cwd: str | None) -> str | None:
    if not cwd:
        return None
    try:
        return str(gitx.root(cwd))
    except gitx.GitError:
        return None


def listing(cwd: str | None = None) -> dict:
    """Every saved review, newest first, with the running ones apart and the repositories they cover."""
    now = time.time()
    rows = [s for d in runs.runs_dir().iterdir() if d.is_dir() and RUN_ID.match(d.name) for s in [_summary(d, now)] if s]
    rows.sort(key=lambda r: r.get('started_at') or 0, reverse=True)
    repos: dict = {}
    for r in rows:
        repos.setdefault(r['repo_root'], {'root': r['repo_root'], 'name': r['repo'], 'count': 0})['count'] += 1
    here = current_repo(cwd)
    return {
        'current_repo': here,
        'repos': sorted(repos.values(), key=lambda x: x['name'].lower()),
        'running': [r for r in rows if r['status'] == 'running'],
        'reviews': [r for r in rows if r['status'] != 'running'],
    }


def detail(run_id: str, cwd: str | None = None) -> dict:
    """One review in full: its summary, plan, findings, dropped findings and report."""
    d = _check_id(run_id)
    s = _summary(d, time.time())
    if s is None:
        raise ValueError(f'review {run_id} has no readable state')
    change = _load(d, 'change.json') or {}
    found = _load(d, 'findings.json', {}) or {}
    plan = _load(d, 'plan.json')
    state = _load(d, 'state.json', {})
    out = s | {
        'base': change.get('base'),
        'head_sha': change.get('head_sha'),
        'plan': plan if isinstance(plan, dict) else None,
        'findings': found.get('findings', []),
        'rejected': found.get('rejected', []),
        'same_repo': current_repo(cwd) == s['repo_root'],
        'triage': triage.load(d)['findings'],
        'review': triage.load(d)['review'],
        'triage_summary': triage.summary(d),
        'sends_to': 'pr' if change.get('mode') == 'peer' else 'md',
        'report': _report(d, s, state),
    }
    return out


def _report(d: Path, s: dict, state: dict) -> dict | None:
    if s['phase'] != 'done':
        return None
    output = s['inputs'].get('output')
    if output == 'md':
        path = state.get('report')
        return {'kind': 'md', 'path': path, 'exists': bool(path) and Path(path).is_file()}
    if output == 'pr':
        c = _load(d, 'comments.json')
        if not isinstance(c, dict):
            return {'kind': 'pr', 'drafted': False}
        posted = set(c.get('posted') or [])
        found = _load(d, 'findings.json', {}) or {}
        snippets = {f.get('id'): f.get('snippet') for f in found.get('findings', [])}
        return {
            'kind': 'pr', 'drafted': True, 'forge': c.get('forge'), 'number': c.get('number'),
            'summary': c.get('summary'), 'summary_posted': 'summary' in posted,
            'decision': c.get('decision', 'comment'),
            'inline': [{'path': x.get('path'), 'start_line': x.get('start_line'), 'line': x.get('line'),
                        'body': x.get('body'), 'posted': x.get('id') in posted,
                        'snippet': snippets.get(x.get('id'))} for x in c.get('inline', [])],
        }
    from . import report
    try:
        return {'kind': 'session', 'markdown': report.render(d)}
    except Exception as exc:  # an old or partial run: say so instead of failing the page
        return {'kind': 'session', 'markdown': None, 'error': str(exc)}


def delete(run_id: str) -> dict:
    """Removes a saved review for good. A running review is refused."""
    d = _check_id(run_id)
    state = _load(d, 'state.json', {}) or {}
    if status(state) == 'running':
        raise ValueError('that review is still running; delete it once it has finished')
    change = _load(d, 'change.json')
    if change and change.get('mode') == 'peer':
        from . import change as change_mod
        try:
            change_mod.cleanup(change)  # a leftover temporary worktree goes too
        except Exception:
            pass
    shutil.rmtree(d)
    return {'deleted': run_id}
