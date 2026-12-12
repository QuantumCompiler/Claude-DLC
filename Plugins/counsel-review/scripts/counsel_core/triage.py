"""Your call on each finding of a review: whether you think it is valid, your note for the author, and
whether it goes in what you hand them (the PR/MR comments, or a Markdown report).

Kept in <run_dir>/triage.json. Reviewers never write it; only you, through the web app.
"""
import json
import os
import time
from pathlib import Path

from . import LEVELS

VERDICTS = ('valid', 'invalid', 'unsure')
DECISIONS = ('comment', 'approve', 'request_changes')
NOTE_MAX = 4000
DEFAULT_REVIEW = {'decision': 'comment', 'comment': ''}


def _path(run_dir) -> Path:
    return Path(run_dir) / 'triage.json'


def load(run_dir) -> dict:
    try:
        data = json.loads(_path(run_dir).read_text())
        if not (isinstance(data, dict) and isinstance(data.get('findings'), dict)):
            data = {'findings': {}}
    except (OSError, ValueError):
        data = {'findings': {}}
    data['review'] = {**DEFAULT_REVIEW, **(data.get('review') if isinstance(data.get('review'), dict) else {})}
    return data


def _write(run_dir, data) -> None:
    tmp = _path(run_dir).with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    os.replace(tmp, _path(run_dir))


def save_review(run_dir, decision=..., comment=...) -> dict:
    """Your overall review of the PR/MR: comment only, approve or request changes, and a comment to go with it."""
    data = load(run_dir)
    r = data['review']
    if decision is not ...:
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {', '.join(DECISIONS)}")
        r['decision'] = decision
    if comment is not ...:
        if not isinstance(comment, str):
            raise ValueError('comment must be text')
        if len(comment) > NOTE_MAX:
            raise ValueError(f'the comment is {len(comment)} characters; the most is {NOTE_MAX}')
        r['comment'] = comment
    _write(run_dir, data)
    return data


def _found(run_dir) -> dict:
    try:
        return json.loads((Path(run_dir) / 'findings.json').read_text())
    except (OSError, ValueError):
        return {'findings': [], 'rejected': [], 'counts': None}


def save(run_dir, finding_id: str, verdict=..., note=..., added=...) -> dict:
    """Changes what is given (verdict, note, added) for one finding and returns the whole triage."""
    ids = {f.get('id') for f in _found(run_dir).get('findings', [])}
    if not isinstance(finding_id, str) or finding_id not in ids:
        raise ValueError(f'this review has no finding {finding_id!r}')
    data = load(run_dir)
    t = data['findings'].setdefault(finding_id, {'verdict': None, 'note': '', 'added': False})
    if verdict is not ...:
        if verdict is not None and verdict not in VERDICTS:
            raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}, or null")
        t['verdict'] = verdict
    if note is not ...:
        if not isinstance(note, str):
            raise ValueError('note must be text')
        if len(note) > NOTE_MAX:
            raise ValueError(f'the note is {len(note)} characters; the most is {NOTE_MAX}')
        t['note'] = note
    if added is not ...:
        if not isinstance(added, bool):
            raise ValueError('added must be true or false')
        t['added'] = added
    if t['added'] and t['verdict'] == 'invalid':
        raise ValueError('a finding you marked not valid can’t go in the review; change your call first')
    t['updated_at'] = time.time()
    _write(run_dir, data)
    return data


def picked(run_dir) -> dict:
    """The findings you added, in review order, each with your note, and their counts."""
    found = _found(run_dir)
    tri = load(run_dir)['findings']
    keep = []
    for f in found.get('findings', []):
        t = tri.get(f.get('id')) or {}
        if t.get('added'):
            g = dict(f)
            if (t.get('note') or '').strip():
                g['note'] = t['note'].strip()
            keep.append(g)
    counts = {lv: sum(1 for f in keep if f['level'] == lv) for lv in LEVELS}
    return {'findings': keep, 'rejected': [], 'counts': counts}


def summary(run_dir) -> dict:
    """How many findings you have judged and added, for the page and the send skill."""
    data = load(run_dir)
    tri = data['findings']
    total = len(_found(run_dir).get('findings', []))
    return {'total': total,
            'judged': sum(1 for t in tri.values() if t.get('verdict')),
            'added': sum(1 for t in tri.values() if t.get('added')),
            'decision': data['review']['decision'],
            'has_comment': bool(data['review']['comment'].strip())}
