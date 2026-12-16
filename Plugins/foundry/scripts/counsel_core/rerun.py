"""Run again, with choices: what the dialog offers, what a new run carries over from the one before, and the
comments other people left on the PR/MR, read as context or judged.

Files a run may get, next to change.json:

    previous.json  the review it was started from: its findings with your calls, its latest report, and what
                   was posted, with the replies (only when you chose to carry them over)
    others.json    {"comments": [{"id": "c1", "author", "path", "line", "body", "url", "at", "reply_to"}],
                    "mode": "read" | "judge", "pr": {...}, "error": null}
    judgments.json {"judgments": [{"id": "c1", "verdict": "valid" | "partly" | "not_valid" | "unclear",
                    "reason": "..."}]}   (written by the judge, checked by `counsel judged`)
"""
import json
from pathlib import Path

from . import catalog, forge, routines

OTHERS = ('read', 'judge')
VERDICTS = ('valid', 'partly', 'not_valid', 'unclear')
REASON_MAX = 600


def _load(d: Path, name, default=None):
    try:
        return json.loads((Path(d) / name).read_text())
    except (OSError, ValueError):
        return default


def options(run_dir) -> dict:
    """What the Run again dialog offers, starting on what the review ran last time."""
    d = Path(run_dir)
    state = _load(d, 'state.json', {}) or {}
    change = _load(d, 'change.json', {}) or {}
    plan = _load(d, 'plan.json', {}) or {}
    i = state.get('inputs') or {}
    known = catalog.skills()
    found = _load(d, 'findings.json', {}) or {}
    from . import archive, generated, history, triage
    t = triage.load(d)['findings'] if (d / 'findings.json').exists() else {}
    others = _reachable(change)
    from . import renames
    names = routines.names()
    picked = i.get('skills')
    return {
        'routine': renames.follow('routine', i.get('routine') or 'default', names.__contains__),
        'routines': names,
        # the skills picked by hand last time (under their names now), or null for the routine's
        'skills': [renames.follow('skill', n, known.__contains__) for n in picked] if isinstance(picked, list) else picked,
        'ran': [p.get('skill') for p in plan.get('run') or [] if p.get('skill')],
        'all_skills': [{'name': s['name'], 'applies': s.get('applies', '')}
                       for s in sorted(known.values(), key=lambda s: s['name'])],
        # the routine's own attachments come back with the routine, so they aren't carried as yours
        'context': [c for c in archive.metadata(state, change).get('context') or [] if c.get('exists') and c.get('from') != 'routine'],
        'previous': {'findings': len(found.get('findings') or []),
                     'judged': sum(1 for x in t.values() if x.get('verdict')),
                     'reports': len(generated.load(d)['reports']),
                     'posts': len(history.posts(d))},
        'others': others,
        'last_others': i.get('others'),
    }


def _reachable(change: dict) -> dict:
    """Whether other people's comments can be read for this review: there must be a PR/MR."""
    if change.get('pr'):
        n = len([c for c in change['pr'].get('comments') or [] if (c.get('body') or '').strip()])
        return {'possible': True, 'why_not': None, 'known': n}
    from . import archive
    t = archive.post_target(change)
    if not t['possible']:
        return {'possible': False, 'why_not': t['why_not'], 'known': None}
    return {'possible': True, 'why_not': None, 'known': None}  # the open PR/MR for the branch, looked up at start


def carry(prev_dir) -> dict:
    """What a new run takes from the review it was started from."""
    d = Path(prev_dir)
    from . import generated, history, triage
    found = _load(d, 'findings.json', {}) or {}
    t = triage.load(d)['findings'] if (d / 'findings.json').exists() else {}
    keep = ('id', 'level', 'title', 'file', 'start_line', 'end_line', 'summary', 'skills')
    findings = []
    for f in found.get('findings') or []:
        call = t.get(f.get('id')) or {}
        findings.append({k: f.get(k) for k in keep} | {'your_verdict': call.get('verdict'), 'your_note': call.get('note') or None,
                                                       'in_report': bool(call.get('added'))})
    rep = generated.latest(d)
    posts = []
    for p in history.posts(d):
        replies = p.get('replies') or {}
        posts.append({'at': p.get('at'), 'url': p.get('url'), 'decision': p.get('decision'),
                      'findings': p.get('ids') or [],
                      'replies': {k: [{'author': r.get('author'), 'body': r.get('body')} for r in v] for k, v in replies.items()}})
    return {'run_id': d.name, 'findings': findings,
            'report': {'n': rep['n'], 'decision': rep['decision'], 'summary': rep['summary']} if rep else None,
            'posts': posts}


def _me(kind, cwd, runner) -> str | None:
    try:
        if kind == 'github':
            return runner(['gh', 'api', 'user', '--jq', '.login'], cwd=cwd).strip() or None
        raw = json.loads(runner(['glab', 'api', 'user'], cwd=cwd) or '{}')
        return raw.get('username')
    except Exception:
        return None


def others(change: dict, run_dir, mode: str, runner=forge.run_cli) -> dict:
    """Other people's comments on the PR/MR, read only: everything but your own (and so Counsel Review's).
    In self mode they come from the open PR/MR for the branch."""
    if mode not in OTHERS:
        raise ValueError(f"others must be one of {', '.join(OTHERS)}")
    kind = change.get('forge')
    cwd = change.get('repo_root') or str(run_dir)
    pr = change.get('pr')
    out = {'mode': mode, 'comments': [], 'pr': None, 'error': None}
    try:
        if not pr:
            if kind not in ('github', 'gitlab'):
                raise forge.ForgeError("this repository's remote isn't on GitHub or GitLab")
            from . import comments as cm
            found = cm._open_pr(kind, change, runner)
            pr = forge.fetch_pr(kind, found['number'], cwd, runner=runner)
        me = _me(kind, cwd, runner)
    except Exception as exc:  # the review still runs; the page says why there are no comments
        out['error'] = str(exc)
        return out
    out['pr'] = {'number': pr.get('number'), 'url': pr.get('url'), 'title': pr.get('title')}
    ids = {}
    for c in pr.get('comments') or []:
        if not (c.get('body') or '').strip() or (me and c.get('author') == me):
            continue
        cid = f'c{len(ids) + 1}'
        if c.get('id') is not None:
            ids[c['id']] = cid
        out['comments'].append({'id': cid, 'author': c.get('author'), 'path': c.get('path'), 'line': c.get('line'),
                                'body': c['body'], 'url': c.get('url'), 'at': c.get('at'),
                                'reply_to': c.get('reply_to')})
    for c in out['comments']:
        c['reply_to'] = ids.get(c['reply_to'])
    return out


def check_judgments(run_dir) -> dict:
    """The judge's verdicts, checked against the comments it was given: unknown ids and bad verdicts dropped."""
    d = Path(run_dir)
    known = {c['id'] for c in (_load(d, 'others.json', {}) or {}).get('comments') or []}
    raw = _load(d, 'judgments.json', {}) or {}
    kept, dropped = [], 0
    seen = set()
    for j in raw.get('judgments') or []:
        if not isinstance(j, dict) or j.get('id') not in known or j['id'] in seen or j.get('verdict') not in VERDICTS:
            dropped += 1
            continue
        seen.add(j['id'])
        kept.append({'id': j['id'], 'verdict': j['verdict'], 'reason': str(j.get('reason') or '').strip()[:REASON_MAX]})
    (d / 'judgments.json').write_text(json.dumps({'judgments': kept}, indent=2, ensure_ascii=False))
    counts = {v: sum(1 for j in kept if j['verdict'] == v) for v in VERDICTS}
    return {'judged': len(kept), 'dropped': dropped, 'of': len(known), 'counts': counts}


def view(run_dir) -> dict | None:
    """Other people's comments for the review's page, each with the judge's verdict when there is one."""
    d = Path(run_dir)
    o = _load(d, 'others.json')
    if not o:
        return None
    verdicts = {j['id']: j for j in (_load(d, 'judgments.json', {}) or {}).get('judgments') or []}
    return {'mode': o.get('mode'), 'pr': o.get('pr'), 'error': o.get('error'),
            'comments': [c | {'judgment': verdicts.get(c['id'])} for c in o.get('comments') or []],
            'judged': bool(verdicts)}
