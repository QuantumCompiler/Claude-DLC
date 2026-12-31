"""Findings as PR/MR comments: built as a draft first, posted only after the user says yes."""
import json
from pathlib import Path

from . import LEVEL_ICON, LEVEL_LABEL, coverage, forge, report


def _load(d: Path, name):
    return json.loads((d / name).read_text())


def comment_body(f) -> str:
    # Short, for the author: what's wrong, your note, and the fix if it goes with it. The evidence and the
    # reviewer's context are for you, in the app.
    parts = [f"**{LEVEL_ICON[f['level']]} {LEVEL_LABEL[f['level']]} · {f['title']}**", comment_text(f)]
    if f.get('fix'):
        parts.append(f"**Suggested fix:**\n```{f.get('fix_lang', '')}\n{f['fix'].rstrip()}\n```")
    if f.get('signature'):
        parts.append(f['signature'])
    parts.append(f"<sub>Foundry · found by {', '.join(f['skills'])} · confidence: {f['confidence']}</sub>")
    return '\n\n'.join(parts)


def comment_text(f) -> str:
    """The words of a finding's comment: what you typed, what Claude wrote for it, or the reviewer's summary."""
    if f.get('text'):
        return f['text'].strip()
    if f.get('pending'):
        b = f.get('brief') or {}
        how = 'its spot, fix and wording are Claude’s call' if b.get('decides') else \
              f"{b.get('length', 'standard')} length, {b.get('human', 70)}/100 human"
        return f"_Claude writes this comment when you generate the report ({how})._"
    return f['blurb'].strip()


BODY_LIMIT = {'gitlab': 1_000_000, 'github': 65_000}  # characters a posted comment may hold


def _summary(found, outside, review=None, run_dir=None, change=None, folded=True) -> str:
    """The review's top comment, which always names the changed files no reviewer read (of run_dir's review),
    folded and kept within the forge's size as it is posted."""
    text = _verdict(found, outside, review, bool(run_dir) and bool(coverage.of(run_dir)))
    unread = coverage.of(run_dir) if run_dir else []
    if not unread:
        return text
    limit = BODY_LIMIT.get((change or {}).get('forge'), BODY_LIMIT['github'])
    return text + '\n\n' + coverage.section(unread, coverage.total(run_dir), fold=folded, budget=limit - len(text) - 2)


def _verdict(found, outside, review, partial: bool) -> str:
    """With your own review (from the app), your comment leads; a review with no findings of yours is just
    that comment."""
    review = review or {'decision': 'comment', 'comment': ''}
    out = []
    if review['decision'] == 'request_changes':
        out.append('**Changes requested.**')
    if review['comment'].strip():
        out.append(review['comment'].strip())
    if not found['findings'] and out:
        return '\n\n'.join(out)
    out += ['## Foundry', report.counts_table(found['counts'])]
    if outside:
        out.append('**Findings outside the changed lines**')
        out.extend(report.finding_block(f, evidence=False) for f in outside)
    elif not found['findings']:
        out.append('No findings in the files read.' if partial else 'No findings.')
    return '\n\n'.join(out)


def _open_pr(kind, change, runner) -> dict:
    """The open PR/MR for the reviewed branch: its number, head commit and (GitLab) diff refs."""
    try:
        if kind == 'github':
            raw = json.loads(runner(['gh', 'pr', 'view', '--json', 'number,url,headRefOid'], cwd=change['repo_root']))
            return {'number': int(raw['number']), 'head_sha': raw.get('headRefOid'), 'diff_refs': None}
        raw = json.loads(runner(['glab', 'mr', 'view', '-F', 'json'], cwd=change['repo_root']))
        return {'number': int(raw['iid']), 'head_sha': raw.get('sha'), 'diff_refs': raw.get('diff_refs')}
    except (forge.ForgeError, ValueError, KeyError):
        raise forge.ForgeError(f"no open PR/MR for {change['head']}; open one first, or export the review as Markdown instead")


def _anchor(f, ranges_by_path):
    """The lines a comment can sit on: the finding's lines clamped to the first changed hunk they
    overlap, since GitHub and GitLab refuse a comment on lines outside the diff."""
    for lo, hi in ranges_by_path.get(f['file'], []):
        if f['start_line'] <= hi and lo <= f['end_line']:
            return max(f['start_line'], lo), min(f['end_line'], hi)
    return None


def _place(change, found):
    """Which findings become inline comments (on changed lines) and which go in the review comment."""
    ranges = {x['path']: x.get('ranges', []) for x in change.get('files', [])}
    inline, outside = [], []
    for f in found['findings']:
        spot = _anchor(f, ranges) if f.get('in_diff') else None
        if spot is None:
            outside.append(f)
        else:
            inline.append({'id': f['id'], 'path': f['file'], 'start_line': spot[0], 'line': spot[1], 'body': comment_body(f)})
    return inline, outside


def preview(run_dir) -> dict:
    """What Send would post now, from the findings you added and your review: the same comments the draft
    gets, without asking the forge anything or writing a file."""
    from . import triage
    d = Path(run_dir)
    change = _load(d, 'change.json')
    found = triage.picked(d)
    review = triage.load(d)['review']
    inline, outside = _place(change, found)
    snippets = {f['id']: f.get('snippet') for f in found['findings']}
    for c in inline:
        c['snippet'] = snippets.get(c['id'])
    empty = not found['findings'] and review['decision'] == 'comment' and not review['comment'].strip()
    return {'kind': 'pr', 'decision': review['decision'], 'empty': empty,
            'summary': '' if empty else _summary(found, outside, review, d, change), 'inline': inline,
            'outside': [{'id': f['id'], 'title': f['title'], 'file': f['file']} for f in outside],
            'added': len(found['findings'])}


def report_view(run_dir) -> dict | None:
    """The latest generated report as it reads in the app: its summary, its decision, and each finding as a
    comment on its lines (or in the summary, outside the changed lines), marked when already posted."""
    from . import generated
    d = Path(run_dir)
    rep = generated.latest(d)
    if rep is None:
        return None
    change = _load(d, 'change.json')
    found = {'findings': rep['findings'], 'counts': rep['counts']}
    review = {'decision': rep['decision'], 'comment': rep['summary']}
    inline, outside = _place(change, found)
    snippets = {f['id']: f.get('snippet') for f in rep['findings']}
    done = generated.posted_ids(d)
    for c in inline:
        c['snippet'] = snippets.get(c['id'])
        c['posted'] = c['id'] in done
    return {'n': rep['n'], 'at': rep['at'], 'decision': rep['decision'], 'summary_text': rep['summary'],
            'summary': _summary(found, outside, review, d, change, folded=False), 'inline': inline,
            'outside': [{'id': f['id'], 'title': f['title'], 'file': f['file'], 'posted': f['id'] in done} for f in outside],
            'added': len(rep['findings']), 'post': generated.post_check(d)}


def build(run_dir, runner=forge.run_cli, picked=False, from_report=False) -> dict:
    """The draft. picked: only the findings you added in the app, each with your note. from_report: the latest
    generated report's findings that were not posted before, with its summary and decision."""
    d = Path(run_dir)
    change = _load(d, 'change.json')
    review = {'decision': 'comment', 'comment': ''}
    report_n, ids = None, None
    if from_report:
        from . import generated, history
        history.keep_legacy(d)
        check = generated.post_check(d)
        if not check['ok']:
            raise ValueError(f"can't post: {check['why']}")
        rep = generated.latest(d)
        keep = [f for f in rep['findings'] if f['id'] in check['new']]
        found = {'findings': keep, 'counts': {lv: sum(1 for f in keep if f['level'] == lv) for lv in rep['counts']}}
        review = {'decision': rep['decision'], 'comment': rep['summary']}
        report_n, ids = rep['n'], [f['id'] for f in keep]
    elif picked:
        from . import triage
        found = triage.picked(d)
        review = triage.load(d)['review']
        if not found['findings'] and review['decision'] == 'comment' and not review['comment'].strip():
            raise ValueError('nothing to send: add findings in the app, write a review comment, or approve')
        waiting = [f['id'] for f in found['findings'] if f.get('pending')]
        if waiting:
            raise ValueError(f"write the comments first: {', '.join(waiting)} (counsel written --run … --finding …)")
    else:
        found = _load(d, 'findings.json')
    kind = change.get('forge') or _load(d, 'state.json')['inputs'].get('forge')
    if kind not in ('github', 'gitlab'):
        raise forge.ForgeError("can't post: this repository's remote isn't recognised as GitHub or GitLab")
    if change.get('pr'):
        pr = {'number': change['pr']['number'], 'head_sha': change['head_sha'], 'diff_refs': change['pr'].get('diff_refs')}
    else:
        pr = _open_pr(kind, change, runner)
        # Self mode reviewed the local branch: its lines only match the PR's when they are the same commit.
        if change.get('uncommitted'):
            raise forge.ForgeError('this review includes uncommitted changes, which the PR/MR does not have; '
                                   'commit and push them and review again, or export the review as Markdown instead')
        if pr['head_sha'] and pr['head_sha'] != change['head_sha']:
            raise forge.ForgeError(f"the PR/MR's head ({pr['head_sha'][:8]}) is not your local HEAD "
                                   f"({change['head_sha'][:8]}); push or pull, review again, or export the review as Markdown instead")
    inline, outside = _place(change, found)
    refs = pr.get('diff_refs') or {}
    payload = {'forge': kind, 'number': pr['number'], 'head_sha': change['head_sha'],
               'base_sha': refs.get('base_sha') or change['base_sha'],
               'start_sha': refs.get('start_sha') or refs.get('base_sha') or change['base_sha'],
               'inline': inline, 'summary': _summary(found, outside, review, d, change | {'forge': kind}),
               'decision': review['decision'],
               'posted': [], 'report': report_n, 'ids': ids}
    (d / 'comments.json').write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return payload


def where(d: Path, change: dict) -> tuple:
    """How gh/glab reach the review's repository: (cwd, host args, GitHub repos path, GitLab project path).
    A diff-only review, or one whose clone was deleted after it, has no copy to tell gh/glab which repository,
    so it names it."""
    gone = not change.get('repo_root') or not Path(change['repo_root']).is_dir()
    remote = change.get('remote') if change.get('diff_only') or gone else None
    cwd = str(d) if remote else change['repo_root']
    host = ['--hostname', remote['host']] if remote and remote['host'] not in ('github.com', 'gitlab.com') else []
    gh_repo = f"repos/{remote['repo']}" if remote else 'repos/{owner}/{repo}'
    from urllib.parse import quote
    gl_project = f"projects/{quote(remote['repo'], safe='')}" if remote else 'projects/:id'
    return cwd, host, gh_repo, gl_project


def _id(raw):
    try:
        return (json.loads(raw or '{}') or {}).get('id')
    except (ValueError, AttributeError):
        return None


def post(run_dir, yes: bool, runner=forge.run_cli) -> dict:
    if not yes:
        raise ValueError('not confirmed: show the draft to the user and pass --yes only after they agree')
    d = Path(run_dir)
    p = _load(d, 'comments.json')
    change = _load(d, 'change.json')
    n = p['number']
    cwd, host, gh_repo, gl_project = where(d, change)
    if p['forge'] == 'github':
        cs = []
        for c in p['inline']:
            item = {'path': c['path'], 'line': c['line'], 'side': 'RIGHT', 'body': c['body']}
            if c['start_line'] != c['line']:
                item.update(start_line=c['start_line'], start_side='RIGHT')
            cs.append(item)
        event = {'approve': 'APPROVE', 'request_changes': 'REQUEST_CHANGES'}.get(p.get('decision'), 'COMMENT')
        body = {'commit_id': p['head_sha'], 'event': event, 'body': p['summary'], 'comments': cs}
        raw = runner(['gh', 'api', *host, '--method', 'POST', f'{gh_repo}/pulls/{n}/reviews', '--input', '-'],
                     cwd=cwd, stdin=json.dumps(body))
        out = json.loads(raw or '{}') or {}
        url = out.get('html_url')
        p['refs'] = {'review': out.get('id')}
        _record(d, p, url)
        return {'posted': len(cs), 'url': url, 'decision': p.get('decision', 'comment')}
    # GitLab takes one call per discussion: what went out is recorded as it goes, so a retry after a
    # failure part-way posts only the rest.
    posted = p.setdefault('posted', [])
    refs = p.setdefault('refs', {'threads': {}})
    for c in p['inline']:
        if c['id'] in posted:
            continue
        body = {'body': c['body'], 'position': {'position_type': 'text', 'base_sha': p['base_sha'],
                                                'start_sha': p.get('start_sha') or p['base_sha'], 'head_sha': p['head_sha'],
                                                'new_path': c['path'], 'new_line': c['line']}}
        raw = runner(['glab', 'api', *host, '--method', 'POST', f'{gl_project}/merge_requests/{n}/discussions', '--input', '-'],
                     cwd=cwd, stdin=json.dumps(body))
        refs.setdefault('threads', {})[c['id']] = _id(raw)
        posted.append(c['id'])
        (d / 'comments.json').write_text(json.dumps(p, indent=2, ensure_ascii=False))
    if 'summary' not in posted:
        raw = runner(['glab', 'api', *host, '--method', 'POST', f'{gl_project}/merge_requests/{n}/notes', '--input', '-'],
                     cwd=cwd, stdin=json.dumps({'body': p['summary']}))
        refs['summary'] = _id(raw)
        posted.append('summary')
        (d / 'comments.json').write_text(json.dumps(p, indent=2, ensure_ascii=False))
    # GitLab can approve through its API; it has no "request changes" state glab can set, so that one is
    # the summary comment's opening line.
    if p.get('decision') == 'approve' and 'approve' not in posted:
        runner(['glab', 'api', *host, '--method', 'POST', f'{gl_project}/merge_requests/{n}/approve'], cwd=cwd)
        posted.append('approve')
        (d / 'comments.json').write_text(json.dumps(p, indent=2, ensure_ascii=False))
    _record(d, p, None)
    return {'posted': len(p['inline']), 'url': None, 'decision': p.get('decision', 'comment')}


def _record(d: Path, p: dict, url) -> None:
    """A draft made from a generated report is recorded with it once posted, so the same findings can't go twice."""
    if p.get('report') is None:
        return
    from . import generated
    sent = {'summary': p.get('summary'),
            'inline': [{k: c.get(k) for k in ('id', 'path', 'start_line', 'line', 'body')} for c in p.get('inline', [])]}
    generated.record_post(d, p['report'], p.get('ids') or [], url=url, forge=p.get('forge'),
                          number=p.get('number'), decision=p.get('decision'), sent=sent, refs=p.get('refs'))
    p['report'] = None  # recorded once, even if post runs again
    (d / 'comments.json').write_text(json.dumps(p, indent=2, ensure_ascii=False))
