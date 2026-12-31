"""A review's history as the page shows it: every generated report and every post, in one shape.

Both are a "bundle": a summary and threads, one per finding on changed lines. A report's threads are the
ones it would post; a post's are the ones it did post, with the replies people left on the PR/MR, fetched
with gh or glab when asked and kept in generated.json.

    {"kind": "report"|"post", "n", "at", "decision", "summary", "summary_replies": [...],
     "threads": [{"id", "title", "level", "path", "start_line", "line", "body", "snippet", "posted", "replies"}],
     "outside": [{"id", "title", "file"}], ...}
"""
import json
from datetime import datetime
from pathlib import Path

from . import comments, forge, generated


def _load(d: Path, name):
    try:
        return json.loads((d / name).read_text())
    except (OSError, ValueError):
        return None


def _findings(d: Path, reps: list) -> dict:
    """Every finding of the review by id: the reviewers' own, and each report's frozen copy (newest wins)."""
    out = {f.get('id'): f for f in (_load(d, 'findings.json') or {}).get('findings', [])}
    for rep in reps:
        out.update({f['id']: f for f in rep['findings']})
    return out


def _thread(c: dict, known: dict) -> dict:
    f = known.get(c.get('id'), {})
    return {'id': c.get('id'), 'title': f.get('title') or c.get('id'), 'level': f.get('level'),
            'path': c.get('path'), 'start_line': c.get('start_line') or c.get('line'), 'line': c.get('line'),
            'body': c.get('body') or '', 'snippet': f.get('snippet'), 'replies': []}


def _report(d: Path, change: dict, rep: dict, known: dict, g: dict, done: set) -> dict:
    found = {'findings': rep['findings'], 'counts': rep['counts']}
    inline, outside = comments._place(change, found)
    threads = []
    for c in inline:
        t = _thread(c, known)
        t['posted'] = c['id'] in done
        threads.append(t)
    return {'kind': 'report', 'n': rep['n'], 'at': rep['at'], 'decision': rep['decision'],
            'summary_text': rep['summary'],
            'summary': comments._summary(found, outside, {'decision': rep['decision'], 'comment': rep['summary']},
                                         d, change, folded=False),
            'threads': threads, 'added': len(rep['findings']),
            'outside': [{'id': f['id'], 'title': f['title'], 'file': f['file'], 'posted': f['id'] in done} for f in outside],
            'posts': [i + 1 for i, p in enumerate(g['posts']) if p.get('report') == rep['n']],
            'exports': [e | {'n': i + 1, 'exists': Path(e['path']).is_file()}
                        for i, e in enumerate(g['exports']) if e.get('report') == rep['n']]}


def _post(n: int, p: dict, known: dict) -> dict:
    sent = p.get('sent') or {}
    replies = p.get('replies') or {}
    threads = []
    for c in sent.get('inline') or []:
        t = _thread(c, known)
        t['posted'] = True
        t['replies'] = replies.get(c.get('id')) or []
        threads.append(t)
    return {'kind': 'post', 'n': n, 'at': p.get('at'), 'decision': p.get('decision') or 'comment',
            'report': p.get('report'), 'url': p.get('url'), 'forge': p.get('forge'), 'number': p.get('number'),
            'summary': sent.get('summary') or '', 'summary_replies': replies.get('summary') or [],
            'threads': threads, 'replies_at': p.get('replies_at'), 'legacy': bool(p.get('legacy'))}


def _legacy(d: Path) -> dict | None:
    """A review posted before reports were kept: what comments.json says went out."""
    c = _load(d, 'comments.json')
    # 'ids': a draft made from a report; 'kept': already moved into generated.json
    if not (isinstance(c, dict) and c.get('posted')) or c.get('ids') is not None or c.get('kept'):
        return None
    done = set(c.get('posted') or [])
    inline = [x for x in c.get('inline', []) if x.get('id') in done]
    try:
        at = (d / 'comments.json').stat().st_mtime
    except OSError:
        at = None
    return {'report': None, 'at': at, 'ids': [x.get('id') for x in inline], 'url': c.get('url'),
            'forge': c.get('forge'), 'number': c.get('number'), 'decision': c.get('decision', 'comment'),
            'sent': {'summary': c.get('summary'), 'inline': inline},
            'refs': {}, 'replies': (c.get('replies') or {}), 'replies_at': c.get('replies_at'), 'legacy': True}


def posts(d: Path) -> list:
    """Every post, oldest first, the one made before reports were kept included."""
    old = _legacy(d)
    return ([old] if old else []) + generated.load(d)['posts']


def keep_legacy(d: Path) -> None:
    """Before a new draft replaces comments.json, the post made before reports were kept moves into
    generated.json, so it stays in the history."""
    old = _legacy(d)
    if old:
        data = generated.load(d)
        data['posts'].insert(0, old)
        generated._write(d, data)
        c = _load(d, 'comments.json')
        c['kept'] = True
        (d / 'comments.json').write_text(json.dumps(c, indent=2, ensure_ascii=False))


def bundles(run_dir) -> dict:
    """{"reports": newest first, "posts": newest first, "fresh": whether the latest report has your choices}."""
    d = Path(run_dir)
    g = generated.load(d)
    change = _load(d, 'change.json') or {}
    known = _findings(d, g['reports'])
    done = generated.posted_ids(d)
    reports = []
    for rep in g['reports']:
        try:
            reports.append(_report(d, change, rep, known, g, done))
        except Exception as exc:  # a report the code can no longer place: say so instead of failing the page
            reports.append({'kind': 'report', 'n': rep.get('n'), 'at': rep.get('at'), 'error': str(exc)})
    ps = [_post(i + 1, p, known) for i, p in enumerate(posts(d))]
    try:
        fresh = bool(g['reports']) and generated.fingerprint(d) == g['reports'][-1].get('fingerprint')
    except Exception:
        fresh = False
    latest = reports[-1] if reports else None
    if latest and 'error' not in latest:
        latest['post'] = generated.post_check(d)
        latest['fresh'] = fresh
    return {'reports': reports[::-1], 'posts': ps[::-1], 'fresh': fresh}


# Replies -----------------------------------------------------------------------------------------------

def _stream(text: str) -> list:
    """gh/glab --paginate print one JSON array per page: read them all as one list."""
    out, i, dec = [], 0, json.JSONDecoder()
    text = text or ''
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            return out
        v, i = dec.raw_decode(text, i)
        out.extend(v if isinstance(v, list) else [v])


def _ts(s) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def _reply(author, at, body, url=None) -> dict:
    return {'author': author or 'someone', 'at': _ts(at), 'body': body or '', 'url': url}


def _github(d, change, plist, runner) -> dict:
    cwd, host, repo, _ = comments.where(d, change)
    n = plist[0]['number']
    review_comments = _stream(runner(['gh', 'api', *host, '--paginate', f'{repo}/pulls/{n}/comments'], cwd=cwd))
    conversation = _stream(runner(['gh', 'api', *host, '--paginate', f'{repo}/issues/{n}/comments'], cwd=cwd))
    roots = [c for c in review_comments if not c.get('in_reply_to_id')]
    out = {}
    times = [p.get('at') or 0 for p in plist] + [float('inf')]
    for i, p in enumerate(plist):
        rid = (p.get('refs') or {}).get('review')
        mine = [c for c in roots if rid and c.get('pull_request_review_id') == rid] or roots
        got = {}
        for s in (p.get('sent') or {}).get('inline') or []:
            # The comment this post made for the finding: same file and the same words.
            root = next((c for c in mine if c.get('path') == s.get('path') and (c.get('body') or '').strip() == (s.get('body') or '').strip()), None)
            if root is None:
                continue
            got[s['id']] = [_reply((c.get('user') or {}).get('login'), c.get('created_at'), c.get('body'), c.get('html_url'))
                            for c in sorted(review_comments, key=lambda c: c.get('created_at') or '')
                            if c.get('in_reply_to_id') == root.get('id')]
        # A GitHub review comment has no thread of its own: what people wrote on the PR's conversation after
        # this post (until the next one) answers it.
        got['summary'] = [_reply((c.get('user') or {}).get('login'), c.get('created_at'), c.get('body'), c.get('html_url'))
                          for c in conversation if times[i] <= (_ts(c.get('created_at')) or 0) < times[i + 1]]
        out[i] = got
    return out


def _gitlab(d, change, plist, runner) -> dict:
    cwd, host, _, project = comments.where(d, change)
    n = plist[0]['number']
    discussions = _stream(runner(['glab', 'api', *host, '--paginate', f'{project}/merge_requests/{n}/discussions'], cwd=cwd))
    by_id = {x.get('id'): x.get('notes') or [] for x in discussions}
    by_first_note = {(x.get('notes') or [{}])[0].get('id'): x.get('notes') or [] for x in discussions}

    def replies(notes):
        return [_reply((x.get('author') or {}).get('username'), x.get('created_at'), x.get('body'))
                for x in notes[1:] if not x.get('system')]
    out = {}
    for i, p in enumerate(plist):
        refs = p.get('refs') or {}
        got = {}
        for fid, did in (refs.get('threads') or {}).items():
            if did in by_id:
                got[fid] = replies(by_id[did])
        if refs.get('summary') in by_first_note:
            got['summary'] = replies(by_first_note[refs['summary']])
        out[i] = got
    return out


def fetch_replies(run_dir, runner=forge.run_cli) -> dict:
    """Reads the replies to every post from the PR/MR (read only) and keeps them with the posts."""
    d = Path(run_dir)
    plist = posts(d)
    if not plist:
        return {'fetched': 0}
    change = _load(d, 'change.json') or {}
    kind = plist[-1].get('forge')
    got = (_github if kind == 'github' else _gitlab)(d, change, plist, runner)
    if _legacy(d):  # the post made before reports were kept still lives in comments.json
        import time
        c = _load(d, 'comments.json')
        c['replies'], c['replies_at'] = got.pop(0, {}), time.time()
        (d / 'comments.json').write_text(json.dumps(c, indent=2, ensure_ascii=False))
        got = {i - 1: v for i, v in got.items()}
    if got:
        generated.save_replies(d, got)
    return {'fetched': sum(len(v) for r in got.values() for v in r.values())}
