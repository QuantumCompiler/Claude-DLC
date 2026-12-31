#!/usr/bin/env python3
"""The script steps of the `review` job pack (packs/review.json), run by Orchestra's engine.

    pack.py prepare|plan|check|progress|cleanup     one JSON object on stdin; `prepare`, `plan`, `check` print one

What the review skill says in prose is here: which agents run, what each is told, and the run's bookkeeping. The
review itself (runs, findings, report) is counsel_core's, as for every review. See docs/job-packs-design.md."""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from counsel_core import engine, findings, paths, report, rerun, routines, runs, settings  # noqa: E402

COUNSEL = Path(__file__).resolve().parent / 'counsel.py'
GIT = f'python3 "{COUNSEL}" git'
VOICE = {'self': 'direct and plain, as a colleague pointing out a problem in your own code',
         'peer': 'written to the author, constructive, the way a good colleague comments on a PR'}


def _readable(path: Path) -> bool:
    """Whether the engine lets agents read this folder: not the home folder or above it, nor in or around the
    Claude Code config folder."""
    home = Path.home().resolve()
    config = Path(os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude').resolve()
    p = path.resolve()
    return not (p == home or p in home.parents or p == config or config.is_relative_to(p) or p.is_relative_to(config))


def _context(items: list, run_dir: Path) -> tuple[list, list, list]:
    """(paths to tell the agents, folders to let them read, what was left out). A file is copied into the run
    folder, so that its whole folder is not opened; an attached folder is read where it is."""
    told, folders, left = [], [], []
    for n, item in enumerate(items):
        p = Path(item['path'])
        if item['kind'] == 'file':
            copy = run_dir / 'context' / f'{n}-{p.name}'
            copy.parent.mkdir(exist_ok=True)
            shutil.copyfile(p, copy)
            told.append(str(copy))
        elif _readable(p):
            told.append(str(p))
            folders.append(str(p))
        else:
            left.append(str(p))
    return told, folders, left


def _lines(pairs) -> str:
    return '\n'.join(f'{k}: {v}' for k, v in pairs if v not in (None, '', []))


def _model(value: str) -> dict:
    return {} if value in (None, '', 'inherit') else {'model': value}


def _common(job: dict) -> list:
    """What every agent of a run is told."""
    c = job['change']
    where = ([('diff_file (diff-only review: there is no checkout)', c.get('diff_file'))] if c.get('diff_only')
             else [('review_root', c.get('review_root'))])
    return [('git', None if c.get('diff_only') else GIT), ('run_dir', job['run_dir']), *where,
            ('base_sha', job['base_sha']), ('attached context', ', '.join(job['context']))]


def prepare(data: dict) -> dict:
    """Starts the run and lists the hunter, or writes the plan itself when the routine has no hunter."""
    want = data.get('input') or {}
    if want.get('gate_id'):
        os.environ['COUNSEL_GATE_ID'] = str(want['gate_id'])
    env = {'COUNSEL_AUTO': '1', 'COUNSEL_WORK_DIR': os.environ.get('COUNSEL_WORK_DIR') or str(paths.default_work_dir())}
    env['COUNSEL_WORKTREE_DIR'] = str(Path(env['COUNSEL_WORK_DIR']) / 'worktrees')  # the data folder is not readable
    os.environ.update(env)
    s = settings.load()
    out = runs.start(want.get('repo') or '.', mode=want.get('mode') or s['mode'], target=want.get('target'),
                     routine=want.get('routine') or s['routine'], base=want.get('base'), clone=bool(want.get('clone')),
                     diff_only=bool(want.get('diff_only')), context=want.get('context'),
                     keep_clone=bool(want.get('keep_clone')), skills=want.get('skills'), previous=want.get('previous'),
                     carry=bool(want.get('carry')), others=want.get('others'))
    run_id, run_dir = out['run_id'], Path(out['run_dir']).resolve()
    result = {'run_id': run_id, 'run_dir': str(run_dir)}
    if out['empty']:
        message = 'there is nothing to review between the branch and its base'
        return {'end': {'status': 'empty', 'message': message}, 'result': result | {'empty': True}}
    try:
        return _prepared(out, s, env, run_dir, result)
    except Exception:  # the engine never learns this run's id, so it is closed here
        _close(run_id, 'failed')
        raise


def _prepared(out: dict, s: dict, env: dict, run_dir: Path, result: dict) -> dict:
    change = out['change']
    if change['review_root'] and not _readable(Path(change['review_root'])):
        raise ValueError(f"the agents may not read {change['review_root']}: review a repository outside your home "
                         "folder's root and ~/.claude")
    # skill files live in the data folder, which agents may not read: they get copies
    (run_dir / 'skills').mkdir(exist_ok=True)
    pool = []
    for skill in out['pool']:
        copy = run_dir / 'skills' / f"{skill['name']}.md"
        shutil.copyfile(skill['path'], copy)
        pool.append({'name': skill['name'], 'applies': skill.get('applies', ''), 'path': str(copy)})
    told, folders, left = _context(out['inputs']['context'], run_dir)
    stored = runs.load_change(out['run_id'])
    job = {'run_dir': str(run_dir), 'change': change, 'base_sha': stored.get('base_sha'), 'context': told,
           'pool': pool, 'inputs': out['inputs'], 'routine': {k: out['routine'].get(k) for k in ('name', 'hunter', 'notes', 'min_level')},
           'models': {'hunter': s['hunter_model'], 'reviewer': s['reviewer_model']},
           'others': (out.get('others') or {}).get('comments', 0)}
    (run_dir / 'pack.json').write_text(json.dumps(job, indent=2))
    read = [change['review_root']] if change['review_root'] else []
    agents = []
    if job['routine']['hunter']:
        listed = '\n'.join(f"- {p['name']}: {p['applies']} ({p['path']})" for p in pool)
        agents.append({'id': 'hunter', 'agent': 'counsel-hunter', 'required': True,
                       'prompt': _lines(_common(job)) + f'\nThe pool of review skills, in order:\n{listed}\n',
                       **_model(job['models']['hunter'])})
    else:
        files = [f['path'] for f in change['files']]
        plan = {'run': [{'skill': p['name'], 'files': files, 'why': 'the routine runs every skill'} for p in pool],
                'skipped': []}
        (run_dir / 'plan.json').write_text(json.dumps(plan, indent=2))
    notes = {'context_left_out': left, 'context_missing': out['inputs'].get('context_missing'),
             'others_error': (out.get('others') or {}).get('error')}
    return {'agents': agents, 'read_dirs': read + folders, 'write_dir': str(run_dir), 'env': env,
            # agents' git may only look into what they may read (counsel_core.safegit)
            'agent_env': {'COUNSEL_GIT_ROOTS': os.pathsep.join(read + folders)},
            'result': result | {k: v for k, v in notes.items() if v}}


def _job(data: dict) -> tuple[str, Path, dict]:
    result = data['steps']['prepare']['result']
    run_dir = Path(result['run_dir'])
    return result['run_id'], run_dir, json.loads((run_dir / 'pack.json').read_text())


def plan(data: dict) -> dict:
    """One reviewer per planned skill, in the routine's order, and the judge when asked for."""
    run_id, run_dir, job = _job(data)
    planned = {p['skill']: p for p in json.loads((run_dir / 'plan.json').read_text()).get('run') or []}
    inputs, change = job['inputs'], job['change']
    chosen = [p for p in job['pool'] if p['name'] in planned]
    runs.set_phase(run_id, 'reviewing', total=len(chosen), done=0)
    agents = []
    for n, skill in enumerate(chosen, 1):
        pr = change.get('pr') or {}
        notes = [('skill', skill['name']), ('skill file', skill['path']),
                 ('files', ', '.join(planned[skill['name']].get('files') or [])),
                 ('voice', VOICE[inputs['mode']]), ("the routine's notes", job['routine']['notes']),
                 ('PR/MR title', pr.get('title')), ('PR/MR description', pr.get('body')),
                 ('existing comments are in', f'{run_dir}/change.json (pr.comments)' if inputs['mode'] == 'peer' else None)]
        if inputs.get('carry'):
            notes.append(('the earlier review of this change', f'{run_dir}/previous.json: check whether its findings '
                          "still hold; don't report again what the user marked not valid unless the code changed in a "
                          'way that makes it valid; a finding that still holds may be reported, saying it was found before'))
        if job['others']:
            notes.append(('what other people said', f"{run_dir}/others.json: don't repeat a comment; build on it only "
                          'with something new'))
        agents.append({'id': f'r-{n}', 'agent': 'counsel-reviewer', 'prompt': _lines(_common(job) + notes),
                       **_model(job['models']['reviewer'])})
    if inputs.get('others') == 'judge' and job['others']:
        agents.append({'id': 'judge', 'agent': 'counsel-judge', 'prompt': _lines(_common(job)),
                       'then': ['python3', str(COUNSEL), 'judged', '--run', run_id], **_model(job['models']['reviewer'])})
    return {'agents': agents}


def check(data: dict) -> dict:
    run_id, run_dir, job = _job(data)
    min_level = job['routine'].get('min_level')  # a clone may not hold the project's routine the run started with
    if not min_level:
        with paths.project(runs.load_state(run_id).get('repo_root')):
            min_level = routines.load(job['inputs']['routine'])['min_level']
    out = findings.check(runs.run_dir(run_id), min_level)
    runs.set_counts(run_id, out['counts'])
    view = rerun.view(runs.run_dir(run_id)) if job['inputs'].get('others') == 'judge' else None
    return {'result': data['steps']['prepare']['result'] | {
        'counts': out['counts'], 'rejected': len(out['rejected']), 'unread': len(out.get('unread') or []),
        'markdown': report.render(runs.run_dir(run_id)),
        **({'others': view} if view else {})}}


def progress(data: dict) -> dict:
    """What the status line and the app show while the engine works."""
    result = (data.get('steps', {}).get('prepare') or {}).get('result')
    if not result:
        return {}
    step = data.get('step')
    if step == 'hunt':
        runs.set_phase(result['run_id'], 'hunting')
    elif step == 'review':
        done = sum(1 for i in data.get('items') or [] if i['step'] == 'review' and i['id'].startswith('r-'))
        runs.set_phase(result['run_id'], 'reviewing', done=done)
    elif step == 'check':
        runs.set_phase(result['run_id'], 'checking')
    return {}


def _close(run_id: str, phase: str) -> None:
    """Ends a run and removes its temporary worktree and clone, whatever state it got to."""
    for step in (lambda: runs.finish(run_id), lambda: runs.set_phase(run_id, phase)):
        try:
            step()
        except Exception as e:  # one must not stop the other
            print(f'cleanup: {e}', file=sys.stderr)


def cleanup(data: dict) -> dict:
    result = (data.get('steps', {}).get('prepare') or {}).get('result')
    if result and not result.get('empty'):
        if data.get('status') != 'pass' and data.get('error'):
            why = engine.reason(data.get('run_id')) or data['error']
            runs.set_error(result['run_id'], why)
        _close(result['run_id'], 'done' if data.get('status') == 'pass' else 'failed')
    return {}


STEPS = {'prepare': prepare, 'plan': plan, 'check': check, 'progress': progress, 'cleanup': cleanup}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in STEPS:
        print(f"Usage: pack.py {'|'.join(STEPS)}", file=sys.stderr)
        return 2
    data = json.load(sys.stdin)
    try:
        out = STEPS[argv[0]](data)
    except Exception as e:  # what the caller is told, by counsel_core.engine
        print(f'error: {e}', file=sys.stderr)
        engine.keep_reason(str(data.get('run_id')), str(e))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
