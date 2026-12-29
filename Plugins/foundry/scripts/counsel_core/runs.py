"""A review run: its folder under <data>/runs/, its inputs, and the state the status line reads."""
import json
import os
import secrets
import time
from pathlib import Path

from . import MODES, catalog, change, forge, gitx, paths, project, routines, settings

PHASES = ('collecting', 'hunting', 'reviewing', 'judging', 'checking', 'done', 'failed')
RECENT = 15 * 60   # a finished run stays on the status line this long
STALE = 30 * 60    # an "active" run untouched this long is treated as abandoned


def runs_dir() -> Path:
    d = paths.local_dir('runs')
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_dir(run_id: str) -> Path:
    d = runs_dir() / run_id
    if not d.is_dir():
        raise ValueError(f'no run {run_id!r}')
    return d


def _write(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    os.replace(tmp, path)


def load_state(run_id: str) -> dict:
    return json.loads((run_dir(run_id) / 'state.json').read_text())


def finish(run_id: str) -> dict:
    """After a review: removes its temporary worktree, and its clone unless the review keeps it."""
    c = load_change(run_id)
    removed = change.cleanup(c)
    clone = (_load_state_quiet(run_id).get('inputs') or {}).get('clone')
    dropped = bool(clone) and not clone.get('keep') and change.drop_clone(run_id)
    return {'removed': removed, 'clone_deleted': dropped}


def _load_state_quiet(run_id: str) -> dict:
    try:
        return json.loads((runs_dir() / run_id / 'state.json').read_text())
    except (OSError, ValueError):
        return {}


def load_change(run_id: str) -> dict:
    return json.loads((run_dir(run_id) / 'change.json').read_text())


def _save_state(run_id: str, state: dict) -> None:
    state['updated_at'] = time.time()
    _write(run_dir(run_id) / 'state.json', state)


CONTEXT_MAX = 20


def context_items(paths) -> list:
    """Extra folders and files the user attached to a review, checked: each must exist. Kept with the run so the
    reviewers read them and the review's page shows what was fed in."""
    out, seen = [], set()
    for raw in paths or []:
        p = Path(str(raw)).expanduser()
        if not p.is_absolute():
            raise ValueError(f'context: {raw} is not a full path')
        p = p.resolve()
        if str(p) in seen:
            continue
        seen.add(str(p))
        if p.is_dir():
            n = 0
            for _, dirs, fs in os.walk(p):
                dirs[:] = [x for x in dirs if not x.startswith('.') and x != 'node_modules']
                n += sum(1 for x in fs if not x.startswith('.'))
                if n > 10000:
                    break
            out.append({'path': str(p), 'kind': 'folder', 'files': n})
        elif p.is_file():
            out.append({'path': str(p), 'kind': 'file', 'size': p.stat().st_size})
        else:
            raise ValueError(f'context: {p} does not exist')
    if len(out) > CONTEXT_MAX:
        raise ValueError(f'context: at most {CONTEXT_MAX} folders and files')
    return out


def _claim() -> tuple:
    """A new run's id with its folder, which is made exclusively, so that no two runs share one: `(id, runs/<id>,
    the folder the run writes in)`. The last two differ for a headless run, where the first is a link to the second."""
    work = paths.work_dir()  # a headless run: its agents write in a folder outside ~/.claude
    for _ in range(100):
        run_id = time.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(2)
        d = runs_dir() / run_id
        real = d if work is None else work / run_id
        try:
            real.mkdir()
        except FileExistsError:
            continue
        if real != d:
            try:
                d.symlink_to(real, target_is_directory=True)
            except FileExistsError:  # a finished run has the id
                real.rmdir()
                continue
        (real / 'findings').mkdir()
        return run_id, d, real
    raise ValueError('no free id for a new review: try again')


def _release(d: Path, real: Path) -> None:
    """Removes what `_claim` made."""
    import shutil
    if d.is_symlink():
        d.unlink()
    shutil.rmtree(real, ignore_errors=True)


def start(repo, mode, target, routine, base, clone=False, diff_only=False, context=None, keep_clone=False,
          skills=None, previous=None, carry=False, others=None, runner=None) -> dict:
    """Starts a review run. repo: the local repository (for peer mode, a local copy of the PR's repository);
    clone: peer mode with no local copy, reviewed from a fresh clone of the PR link's repository, made for this
    review and deleted when it finishes (cleanup) unless keep_clone.
    skills: the skills to run, picked by hand, in place of the routine's. previous: the review this one was
    started from (Run again); carry: give the reviewers its findings, your calls and what was posted.
    others: 'read' gives the reviewers other people's PR/MR comments; 'judge' also has each one judged."""
    from . import rerun
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}, not {mode!r}")
    if mode == 'peer' and not target:
        raise ValueError('peer mode needs a target: the PR/MR number or URL')
    with paths.project(repo):  # the project's own .claude/foundry routines and skills
        try:
            r = routines.load(routine)
        except ValueError as e:
            raise ValueError(f'routine: {e}')
        pool = catalog.pool(r)
    if not pool and not skills:
        raise ValueError(f"routine {r['name']} has no review skill to run: none is installed; "
                         'install some from the Store (/foundry:create store)')
    if skills:
        from . import renames
        with paths.project(repo):
            known = catalog.skills()
        skills = [renames.follow('skill', n, known.__contains__) for n in skills]
        missing = [n for n in skills if n not in known]
        if missing:
            raise ValueError(f"no skill named {', '.join(missing)}")
        pool = [known[n] for n in dict.fromkeys(skills)]
    if others is not None and others not in rerun.OTHERS:
        raise ValueError(f"others must be one of {', '.join(rerun.OTHERS)}")
    prev_dir = None
    if previous:
        prev_dir = runs_dir() / previous
        if not (prev_dir / 'state.json').is_file():
            raise ValueError(f'no review {previous!r} to start from')
    if carry and not prev_dir:
        raise ValueError('carrying the last review over needs the review it starts from')
    attached = context_items(context)
    # The routine's own attachments come too; one that is gone is left out and named, not a reason to stop.
    have = {c['path'] for c in attached}
    missing = []
    for p in r.get('attach') or []:
        try:
            item = context_items([p])[0]
        except ValueError:
            missing.append(p)
            continue
        if item['path'] not in have:
            have.add(item['path'])
            attached.append(item | {'from': 'routine'})
    if len(attached) > CONTEXT_MAX:
        n = sum(1 for c in attached if c.get('from') == 'routine')
        raise ValueError(f"context: at most {CONTEXT_MAX} folders and files, counting the {n} the routine {r['name']} attaches")
    if (clone or diff_only) and mode != 'peer':
        raise ValueError('only a peer review can be done without a local copy')
    if keep_clone and not clone:
        raise ValueError('keeping the clone goes with --clone')
    run_id, d, real = _claim()  # before anything uses the id
    try:
        if clone:
            repo = change.clone_for(target, run_id)
        if diff_only:
            if not forge.parse_target(target)['repo']:
                raise ValueError('reviewing the diff only needs the PR/MR link, not just its number')
            root = None
        else:
            root = gitx.root(repo)
            from . import repos
            repos.remember(root)
        proj = project.of_review(repo if clone else root, target, clone=bool(clone), diff_only=diff_only)
        inputs = {'mode': mode, 'target': target, 'routine': r['name'], 'forge': None, 'context': attached,
                  'skills': [s['name'] for s in pool] if skills else None, 'previous': previous, 'carry': bool(carry),
                  'others': others, 'store_skills': [s['name'] for s in pool if s.get('source') == 'store'],
                  'order': [s['name'] for s in pool],  # the routine's order: reviewers start in it, and findings of a level list in it
                  'context_missing': missing,
                  'clone': {'keep': bool(keep_clone)} if clone else None,
                  'gate_id': os.environ.get('COUNSEL_GATE_ID') or None}  # set by `counsel.py gate`, to find this run
        state = {'run_id': run_id, 'repo_root': str(root) if root else None, 'inputs': inputs, 'phase': 'collecting',
                 'reviewers': {'done': 0, 'total': 0}, 'counts': None, 'started_at': time.time(), 'report': None,
                 'project_key': proj['key'] if proj else None, 'project': proj}
        _save_state(run_id, state)
    except BaseException:  # there is no run yet: its folder and clone go
        _release(d, real)
        if clone:
            change.drop_clone(run_id)
        raise
    try:
        if mode == 'self':
            c = change.collect_self(root, base)
        elif diff_only:
            c = change.collect_diff(target, d)
            state['repo_root'] = c['repo_root']
        else:
            c = change.collect_peer(root, target, run_id)
    except Exception as e:
        state['phase'] = 'failed'
        state['error'] = str(e)
        _save_state(run_id, state)
        if clone:
            change.drop_clone(run_id)
        raise
    if clone:  # so gh/glab can still reach the repository once the clone is gone
        info = forge.parse_target(target)
        c['remote'] = {'host': info['host'], 'repo': info['repo']}
    _write(d / 'change.json', c)
    inputs['forge'] = c['forge'] or _forge_of(root)
    if carry:
        _write(d / 'previous.json', rerun.carry(prev_dir))
    if others:
        _write(d / 'others.json', rerun.others(c | {'forge': inputs['forge']}, d, others,
                                               **({'runner': runner} if runner else {})))
    inputs['diff_only'] = bool(c.get('diff_only'))
    empty = not c['files']
    if empty:
        state['phase'] = 'done'
        state['counts'] = {'critical': 0, 'medium': 0, 'low': 0}
        finish(run_id)
    _save_state(run_id, state)
    if empty:
        settle(run_id)
        real = d
    project.register(proj)
    return {
        'run_id': run_id,
        'run_dir': str(real),
        'inputs': inputs,
        'empty': empty,
        'others': _others_brief(d) if others else None,
        'routine': r,
        'pool': pool,
        'change': {k: c[k] for k in ('mode', 'forge', 'base', 'head', 'head_sha', 'uncommitted', 'stats', 'review_root')}
                  | {'diff_only': bool(c.get('diff_only')), 'diff_file': c.get('diff_file')}
                  | {'files': c['files'], 'pr': _pr_brief(c['pr'])},
    }


def _others_brief(d: Path) -> dict:
    o = json.loads((d / 'others.json').read_text())
    return {'comments': len(o['comments']), 'error': o['error'], 'file': str(d / 'others.json')}


def _pr_brief(pr):
    if not pr:
        return None
    return {k: pr[k] for k in ('number', 'url', 'title', 'body', 'author')} | {'comments': len(pr['comments'])}


def _forge_of(root):
    from . import forge
    return forge.detect(gitx.remote_url(root), settings.load()['gitlab_hosts'])


def set_phase(run_id: str, phase: str, total=None, done=None) -> dict:
    if phase not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}")
    s = load_state(run_id)
    s['phase'] = phase
    if total is not None:
        s['reviewers']['total'] = int(total)
    if done is not None:
        s['reviewers']['done'] = int(done)
    _save_state(run_id, s)
    if phase in ('done', 'failed'):
        settle(run_id)
        project.register(s.get('project'))
    return s


def settle(run_id: str) -> None:
    """A run made in the work folder (a headless run) moves into the data folder once it has ended."""
    import shutil
    link = runs_dir() / run_id
    if not link.is_symlink():
        return
    target = link.resolve()
    link.unlink()
    if target.is_dir():
        shutil.move(str(target), str(link))
    else:
        link.mkdir()


def set_error(run_id: str, why: str) -> None:
    s = load_state(run_id)
    s['error'] = why
    _save_state(run_id, s)


def set_counts(run_id: str, counts: dict) -> None:
    s = load_state(run_id)
    s['counts'] = counts
    _save_state(run_id, s)


def set_report(run_id: str, report: str) -> None:
    s = load_state(run_id)
    s['report'] = report
    _save_state(run_id, s)


def _defaults(repo: bool) -> dict:
    s = settings.load()
    return {'repo': repo, 'active': False, 'run_id': None, 'phase': None,
            'inputs': {'mode': s['mode'], 'target': None, 'routine': s['routine'], 'forge': None},
            'reviewers': {'done': 0, 'total': 0}, 'counts': None}


def state_for(cwd, latest=False) -> dict:
    """What the status line shows for this folder: the newest recent run of its repository, else the defaults.
    latest: the newest recent run of any repository (a review started from the app on another one)."""
    try:
        root = str(gitx.root(cwd))
    except gitx.GitError:
        if not latest:
            return _defaults(False)
        root = None
    out = _defaults(root is not None)
    try:
        out['inputs']['forge'] = _forge_of(root)
    except Exception:
        pass
    now = time.time()
    newest = None
    for d in runs_dir().iterdir():
        f = d / 'state.json'
        if not f.is_file():
            continue
        try:
            st = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if not latest and st.get('repo_root') != root:
            continue
        if newest is None or st.get('started_at', 0) > newest.get('started_at', 0):
            newest = st
    if newest is None:
        return out
    age = now - newest.get('updated_at', 0)
    finished = newest['phase'] in ('done', 'failed')
    if (finished and age > RECENT) or (not finished and age > STALE):
        return out
    out.update({'active': not finished, 'run_id': newest['run_id'], 'phase': newest['phase'],
                'inputs': newest['inputs'], 'reviewers': newest['reviewers'], 'counts': newest['counts']})
    return out
