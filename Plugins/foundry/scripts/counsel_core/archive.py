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

from . import coverage, gitx, paths, project, runs, triage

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


def group(state: dict, change: dict | None) -> str:
    """What the review is of, as a key: runs with the same key are one review run again, shown together. A
    PR/MR is itself (its link, or its forge, repository and number); a branch is the branch in its repository.
    A run with neither stands alone."""
    i = state.get('inputs', {}) or {}
    c = change or {}
    if i.get('mode') == 'peer':
        pr = c.get('pr') or {}
        remote = c.get('remote') or {}
        if pr.get('url'):
            return 'pr:' + str(pr['url']).rstrip('/')
        if pr.get('number') and remote.get('repo'):
            return f"pr:{remote.get('host') or ''}/{remote['repo']}#{pr['number']}"
        if i.get('target'):
            return 'pr:' + str(i['target']).rstrip('/')
    elif c.get('head') and state.get('repo_root'):
        return f"branch:{state['repo_root']}:{c['head']}"
    return 'run:' + str(state.get('run_id'))


def _summary(d: Path, now: float, keys=None) -> dict | None:
    state = _load(d, 'state.json')
    if not isinstance(state, dict) or 'run_id' not in state:
        return None
    change = _load(d, 'change.json')
    root = state.get('repo_root') or ''
    stats = (change or {}).get('stats') or {}
    key, name = (keys or project.Keys())(d, state) if status(state, now) != 'running' else (
        state.get('project_key') or '', (state.get('project') or {}).get('name') or '')
    return {
        'project': key,
        'project_name': name,
        'run_id': state['run_id'],
        'repo_root': root,
        'repo': Path(root).name or root,
        'repo_id': key or root,  # what the repository filter groups by: a clone and its original are one
        'inputs': state.get('inputs', {}),
        'phase': state.get('phase'),
        'status': status(state, now),
        'reviewers': state.get('reviewers', {'done': 0, 'total': 0}),
        'counts': state.get('counts'),
        'not_read': len(coverage.of(d)) if state.get('phase') == 'done' else 0,  # changed files no reviewer read
        'started_at': state.get('started_at'),
        'updated_at': state.get('updated_at'),
        'what': what(state, change),
        'files': len((change or {}).get('files') or []),
        'stats': stats,
        'error': state.get('error'),
        'outcome': outcome(d, state) if state.get('phase') == 'done' else None,
        'auto': _load(d, 'auto.json'),
        'group': group(state, change),
    }


def current_repo(cwd: str | None) -> str | None:
    if not cwd:
        return None
    try:
        return str(gitx.root(cwd))
    except gitx.GitError:
        return None


def _rows(now: float) -> list:
    """Every saved review's summary, newest first."""
    keys = project.Keys()
    rows = [s for d in runs.runs_dir().iterdir() if d.is_dir() and RUN_ID.match(d.name)
            for s in [_summary(d, now, keys)] if s]
    for found in keys.new.values():
        project.register(found)
    rows.sort(key=lambda r: r.get('started_at') or 0, reverse=True)
    return rows


def projects(cwd: str | None = None) -> dict:
    """The projects with saved reviews, most recently reviewed first, and the key of the session's own."""
    found: dict = {}
    for r in _rows(time.time()):
        p = found.setdefault(r['project'], {'key': r['project'], 'name': r['project_name'] or 'unknown',
                                            'reviews': 0, 'running': 0, 'last_used': r.get('updated_at') or 0})
        p['running' if r['status'] == 'running' else 'reviews'] += 1
        p['last_used'] = max(p['last_used'], r.get('updated_at') or 0)
    return {'projects': sorted((p for p in found.values() if p['key']), key=lambda p: p['last_used'], reverse=True),
            'unknown': found.get('', {}).get('reviews', 0), 'here': project.here(cwd)}


def listing(cwd: str | None = None, only: str = '') -> dict:
    """Every saved review, newest first, with the running ones apart and the repositories they cover.
    only: a project's key, or 'here' for the session's own; '' for all."""
    if only == 'here':
        only = project.here(cwd)
    rows = [r for r in _rows(time.time()) if not only or r['project'] == only]
    repos: dict = {}
    named: set = set()  # repositories already named after a folder of the user's, not a temporary clone
    for r in rows:
        x = repos.setdefault(r['repo_id'], {'id': r['repo_id'], 'name': r['repo'], 'count': 0})
        x['count'] += 1
        if r['repo_id'] not in named and not project.is_clone(r['repo_root']):
            x['name'] = r['repo']
            named.add(r['repo_id'])
    mine = current_repo(cwd)
    return {
        'current_repo': (project.here(cwd) or mine) if mine else None,
        'project': only,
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
        'unread': coverage.of(d),  # the changed files no reviewer read
        'same_repo': current_repo(cwd) == s['repo_root'],
        'triage': triage.load(d)['findings'],
        'review': triage.load(d)['review'],
        'signature_default': _signature_default(),
        'triage_summary': triage.summary(d),
        'meta': metadata(state, change),
        'final': _final(d),
        'post': post_target(change),
        'outcome': outcome(d, state),
        'history': _history(d) if s['phase'] == 'done' else None,
        'others': _others(d),
    }
    # The other runs of the same branch or PR/MR, newest first: the page links back to them together.
    now = time.time()
    out['group_runs'] = [x['run_id'] for x in sorted(
        (s2 for d2 in runs.runs_dir().iterdir() if d2.is_dir() and RUN_ID.match(d2.name) for s2 in [_summary(d2, now)] if s2),
        key=lambda x: x.get('started_at') or 0, reverse=True) if x['group'] == s['group']]
    return out


def metadata(state: dict, change: dict | None) -> dict:
    """What the review's top card shows: the repository, the branches and commits compared, how the code was
    read, and the PR/MR with its people, state and labels when there is one."""
    from . import forge
    c = change or {}
    i = state.get('inputs', {}) or {}
    remote = c.get('remote') or {}
    root = state.get('repo_root') or ''
    slug, host = remote.get('repo'), remote.get('host')
    if not slug and root and not c.get('diff_only'):
        url = gitx.remote_url(root) if Path(root).is_dir() else ''
        slug, host = forge.slug_of(url), forge.host_of(url) or None
    if c.get('diff_only'):
        source = 'the PR/MR diff only (nothing downloaded)'
    elif root and Path(root).is_relative_to(paths.local_dir('clones')):
        source = 'a clone made for this review' + ('' if Path(root).is_dir() else ', deleted after it')
    elif i.get('mode') == 'peer':
        source = 'your local copy, in a temporary worktree'
    else:
        source = 'your checkout' + (', uncommitted changes included' if c.get('uncommitted') else '')
    pr = c.get('pr') or {}
    out = {
        'repo': {'name': (slug or '').rsplit('/', 1)[-1] or Path(root).name or root, 'slug': slug, 'host': host,
                 'path': None if c.get('diff_only') else root or None, 'forge': c.get('forge') or i.get('forge')},
        'source': source,
        'clone': _clone(state, i),
        'head': c.get('head'), 'head_sha': c.get('head_sha'),
        'base': c.get('base'), 'base_sha': c.get('base_sha'),
        'pr': None,
        # Extra folders and files the user attached for the reviewers, each marked when no longer there.
        'context': [x | {'exists': Path(x['path']).exists()} for x in (i.get('context') or []) if isinstance(x, dict) and x.get('path')],
        'skills': i.get('skills'),
        'previous': _previous_ref(i.get('previous')),
        'carry': bool(i.get('carry')),
        'others': i.get('others'),
    }
    if pr:
        out['pr'] = {k: pr.get(k) for k in ('number', 'url', 'title', 'author', 'state', 'draft')}
        for k in ('assignees', 'reviewers', 'labels'):
            out['pr'][k] = [x for x in pr.get(k) or [] if x]
    return out


def _previous_ref(run_id) -> dict | None:
    """The review a run was started from, by id and what it reviewed, when it is still saved."""
    if not run_id or not RUN_ID.match(str(run_id)):
        return None
    d = runs.runs_dir() / run_id
    if not (d / 'state.json').is_file():
        return {'run_id': run_id, 'title': None, 'exists': False}
    st = _load(d, 'state.json', {}) or {}
    return {'run_id': run_id, 'exists': True, 'started_at': st.get('started_at'),
            'title': what(st, _load(d, 'change.json')).get('title')}


def rerun_options(run_id: str) -> dict:
    from . import rerun
    return rerun.options(_check_id(run_id))


def post_target(change: dict) -> dict:
    """Where this review's comments could go: the PR/MR it reviewed, or the open one for the reviewed branch."""
    change = change or {}
    kind = change.get('forge')
    word = 'MR' if kind == 'gitlab' else 'PR'
    pr = change.get('pr')
    if pr:
        sign = '!' if kind == 'gitlab' else '#'
        return {'possible': True, 'forge': kind, 'label': f"{word} {sign}{pr['number']}", 'why_not': None}
    if kind not in ('github', 'gitlab'):
        return {'possible': False, 'forge': None, 'label': 'a PR/MR',
                'why_not': "this repository's remote isn't on GitHub or GitLab, so there's no PR/MR to post to"}
    if change.get('uncommitted'):
        return {'possible': False, 'forge': kind, 'label': f'the {word} for {change.get("head")}',
                'why_not': f'this review includes uncommitted changes, which the {word} does not have'}
    return {'possible': True, 'forge': kind, 'label': f"the open {word} for {change.get('head')}", 'why_not': None}


def outcome(d: Path, state: dict | None = None) -> dict:
    """What you did with a finished review: posted it, exported Markdown, or saved it for later."""
    from . import generated
    state = state if state is not None else (_load(d, 'state.json', {}) or {})
    g = generated.load(d)
    c = _load(d, 'comments.json')
    legacy_posted = isinstance(c, dict) and bool(c.get('posted')) and not g['posts']
    exports = [e | {'n': i + 1, 'exists': Path(e['path']).is_file()} for i, e in enumerate(g['exports'])]
    path = exports[-1]['path'] if exports else state.get('report')
    latest = g['reports'][-1] if g['reports'] else None
    return {'posted': bool(g['posts']) or legacy_posted,
            'post_url': next((p['url'] for p in reversed(g['posts']) if p.get('url')), None),
            'markdown': path if path and Path(path).is_file() else None,
            'saved_at': triage.load(d)['review'].get('saved_at'),
            'report': {'n': latest['n'], 'at': latest['at']} if latest else None,
            'posts': [{k: p.get(k) for k in ('report', 'at', 'ids', 'url', 'forge', 'number', 'decision')} for p in g['posts']],
            'exports': exports}


def _others(d: Path) -> dict | None:
    from . import rerun
    try:
        return rerun.view(d)
    except Exception as exc:
        return {'comments': [], 'error': str(exc)}


def _history(d: Path) -> dict:
    """Every report and every post of the review, newest first, as the page cycles through them."""
    from . import history
    try:
        return history.bundles(d)
    except Exception as exc:  # an old or partial run: say so instead of failing the page
        return {'reports': [], 'posts': [], 'error': str(exc)}


def read_export(run_id: str, n) -> dict:
    """The Markdown file of the review's export n (1 is the first), as it is on disk now. Only files the
    review itself wrote are read: the page names an export by its number, never by a path."""
    from . import generated
    d = _check_id(run_id)
    exports = generated.load(d)['exports']
    try:
        i = int(n)
    except (TypeError, ValueError):
        raise ValueError('expected an export number')
    if not 1 <= i <= len(exports):
        raise ValueError(f'this review has no Markdown file {i}')
    e = exports[i - 1]
    path = Path(e['path'])
    if not path.is_file():
        raise ValueError(f'{path} is no longer there')
    return {'n': i, 'report': e.get('report'), 'at': e.get('at'), 'path': str(path), 'markdown': path.read_text()}


def fetch_replies(run_id: str) -> dict:
    """Reads the replies people left on the review's posts, from the PR/MR."""
    from . import history
    return history.fetch_replies(_check_id(run_id))


def generate_report(run_id: str) -> dict:
    """Generate report: freezes the review now, or, when Claude still owes some comments, says which, so the
    page hands the rest to the conversation."""
    from . import generated
    d = _check_id(run_id)
    try:
        rep = generated.generate(d)
    except generated.NeedsClaude as e:
        return {'needs_claude': e.ids, 'to_decide': e.decide}
    return {'report': rep['n']}


def export_md(run_id: str) -> dict:
    """The Markdown file, made from the latest generated report."""
    from . import report
    d = _check_id(run_id)
    path = report.write_md(d, from_report=True)
    return {'path': str(path), 'markdown': path.read_text()}


def _final(d: Path) -> dict | None:
    """The latest generated report as the page shows it, and whether your choices have changed since."""
    from . import comments, generated
    try:
        view = comments.report_view(d)
    except Exception as exc:  # a report the code can no longer place: say so instead of failing the page
        return {'error': str(exc)}
    if view is None:
        return None
    try:
        view['fresh'] = generated.fingerprint(d) == generated.latest(d).get('fingerprint')
    except Exception:
        view['fresh'] = False
    return view


def save_for_later(run_id: str) -> dict:
    d = _check_id(run_id)
    triage.mark_saved(d)
    return {'outcome': outcome(d)}


def _signature_default() -> str:
    from . import settings
    try:
        return settings.load()['signature']
    except ValueError:
        return settings.DEFAULTS['signature']


def preview(run_id: str) -> dict:
    """What Send on this review would hand on now: PR/MR comments, or a Markdown report."""
    from . import comments, report
    d = _check_id(run_id)
    state = _load(d, 'state.json', {}) or {}
    if post_target(_load(d, 'change.json'))['possible']:
        return comments.preview(d)
    n = triage.summary(d)['added']
    return {'kind': 'md', 'empty': n == 0, 'added': n, 'markdown': report.render(d, picked=True) if n else ''}


def _clone(state: dict, inputs: dict):
    """A review's own clone: where it is and whether it is still there (kept after the review, or the review is
    still running). None for a review without one."""
    if not inputs.get('clone'):
        return None
    from . import change as change_mod
    d = change_mod.clone_dir(state.get('run_id') or '')
    return {'path': str(d), 'there': d.is_dir(), 'keep': bool(inputs['clone'].get('keep'))}


def delete_clone(run_id: str) -> dict:
    """Deletes the clone a review kept. A running review is refused: its reviewers are reading it."""
    d = _check_id(run_id)
    state = _load(d, 'state.json', {}) or {}
    if status(state) == 'running':
        raise ValueError('that review is still running; delete its clone once it has finished')
    change = _load(d, 'change.json')
    from . import change as change_mod
    if change and change.get('mode') == 'peer':
        try:
            change_mod.cleanup(change)
        except Exception:
            pass
    if not change_mod.drop_clone(run_id):
        raise ValueError('that review has no clone left to delete')
    return {'deleted': run_id}


def delete_many(run_ids: list) -> dict:
    """Deletes several saved reviews. Every one is checked first (it exists, it isn't running): if any can't
    go, none is deleted."""
    ids = list(dict.fromkeys(run_ids))
    for run_id in ids:
        d = _check_id(run_id)
        if status(_load(d, 'state.json', {}) or {}) == 'running':
            raise ValueError(f'review {run_id} is still running; delete it once it has finished')
    return {'deleted': [delete(run_id)['deleted'] for run_id in ids]}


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
    from . import change as change_mod
    change_mod.drop_clone(run_id)  # and a clone kept after it
    shutil.rmtree(d)
    return {'deleted': run_id}
