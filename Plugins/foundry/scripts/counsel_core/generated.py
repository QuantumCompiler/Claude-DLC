"""Generated reports: the review as you finished it, frozen, and what was done with each.

Generating a report freezes your summary, your decision and the findings you added, each with its final
comment. Markdown and PR/MR comments are made only from a generated report. Kept in
<run_dir>/generated.json:

    {"reports": [{"n", "at", "decision", "summary", "findings", "counts", "fingerprint"}, ...],
     "posts":   [{"report", "at", "ids", "url", "forge", "number", "decision",
                  "sent": {"summary", "inline": [{"id", "path", "start_line", "line", "body"}]},
                  "refs": {"review", "summary", "threads": {<finding id>: <forge thread id>}},
                  "replies": {"summary": [...], <finding id>: [...]}, "replies_at"}, ...],
     "exports": [{"report", "at", "path"}, ...]}
"""
import hashlib
import json
import os
import time
from pathlib import Path

from . import triage


class NeedsClaude(ValueError):
    """Some findings are left to Claude (Auto) and not decided yet, or added with a comment it has not
    written yet."""

    def __init__(self, ids, decide=()):
        what = []
        if decide:
            what.append(f"decide {', '.join(decide)} (counsel decided --run … --finding … --add yes|no)")
        if ids:
            what.append(f"write the comments for {', '.join(ids)} (counsel written --run … --finding …)")
        super().__init__('first ' + ' and '.join(what))
        self.ids = list(decide) + [i for i in ids if i not in decide]
        self.decide = list(decide)


def _path(run_dir) -> Path:
    return Path(run_dir) / 'generated.json'


def load(run_dir) -> dict:
    try:
        data = json.loads(_path(run_dir).read_text())
    except (OSError, ValueError):
        data = {}
    return {k: data.get(k) if isinstance(data.get(k), list) else [] for k in ('reports', 'posts', 'exports')}


def _write(run_dir, data) -> None:
    tmp = _path(run_dir).with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    os.replace(tmp, _path(run_dir))


def latest(run_dir) -> dict | None:
    reports = load(run_dir)['reports']
    return reports[-1] if reports else None


def fingerprint(run_dir) -> str:
    """What a report is made of, as it stands in the app now: a new report is due when this changes."""
    found = triage.picked(run_dir)
    review = triage.load(run_dir)['review']
    keys = ('id', 'file', 'start_line', 'end_line', 'text', 'pending', 'fix', 'signature')
    parts = {'decision': review['decision'], 'summary': review['comment'].strip(),
             'findings': [{k: f.get(k) for k in keys} for f in found['findings']]}
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def generate(run_dir) -> dict:
    """Freezes the review as it stands into a new report. Refused while Claude still owes comments."""
    found = triage.picked(run_dir)
    waiting = [f['id'] for f in found['findings'] if f.get('pending')]
    decide = triage.undecided(run_dir)
    if waiting or decide:
        raise NeedsClaude(waiting, decide)
    review = triage.load(run_dir)['review']
    data = load(run_dir)
    rep = {'n': len(data['reports']) + 1, 'at': time.time(), 'decision': review['decision'],
           'summary': review['comment'].strip(), 'findings': found['findings'], 'counts': found['counts'],
           'fingerprint': fingerprint(run_dir)}
    data['reports'].append(rep)
    _write(run_dir, data)
    return rep


def posted_ids(run_dir) -> set:
    return {i for p in load(run_dir)['posts'] for i in p.get('ids') or []}


def post_check(run_dir) -> dict:
    """Whether the latest report may be posted, and which of its findings would go: the ones not posted
    before. Once a review has been posted, it can only be posted again with findings that are new."""
    rep = latest(run_dir)
    if rep is None:
        return {'ok': False, 'why': 'generate a report first', 'new': []}
    done = posted_ids(run_dir)
    new = [f['id'] for f in rep['findings'] if f['id'] not in done]
    if load(run_dir)['posts'] and not new:
        return {'ok': False, 'new': [],
                'why': 'this review was already posted, and this report has no findings that were not posted then'}
    if not rep['findings'] and rep['decision'] == 'comment' and not rep['summary']:
        return {'ok': False, 'new': [], 'why': 'the report is empty: no findings, no summary and no approval'}
    return {'ok': True, 'why': None, 'new': new}


def record_post(run_dir, report_n: int, ids: list, url=None, forge=None, number=None, decision=None,
                sent=None, refs=None) -> None:
    """sent: exactly what went to the PR/MR; refs: the forge's ids for it, to find the replies later."""
    data = load(run_dir)
    data['posts'].append({'report': report_n, 'at': time.time(), 'ids': list(ids), 'url': url,
                          'forge': forge, 'number': number, 'decision': decision,
                          'sent': sent, 'refs': refs or {}, 'replies': {}, 'replies_at': None})
    _write(run_dir, data)


def save_replies(run_dir, replies_by_post: dict) -> None:
    """replies_by_post: {post index: {"summary": [...], <finding id>: [...]}}, as fetched just now."""
    data = load(run_dir)
    now = time.time()
    for i, replies in replies_by_post.items():
        if 0 <= i < len(data['posts']):
            data['posts'][i]['replies'] = replies
            data['posts'][i]['replies_at'] = now
    _write(run_dir, data)


def record_export(run_dir, report_n: int, path: str) -> None:
    data = load(run_dir)
    data['exports'].append({'report': report_n, 'at': time.time(), 'path': path})
    _write(run_dir, data)
