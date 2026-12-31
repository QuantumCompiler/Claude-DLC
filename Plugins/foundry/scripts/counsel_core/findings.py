"""Checking what the reviewers reported: every finding validated, anchored to real lines, de-duplicated."""
import json
import re
from pathlib import Path

from . import LEVEL_RANK, LEVELS, coverage

CONFIDENCE = ('high', 'medium', 'low')
CONTEXT = 3
REQUIRED = ('level', 'title', 'file', 'start_line', 'end_line', 'blurb', 'confidence')
OPTIONAL_TEXT = ('beyond_diff', 'fix', 'fix_lang', 'why')
MAX_ALSO = 4        # other code spots a finding may point at
MAX_EVIDENCE = 6    # evidence points kept


class Rejected(Exception):
    pass


def _validate(f, root, line_counts: dict, shown=None) -> dict:
    """One finding checked and anchored. shown: for a diff-only review, the lines the diff shows per file
    ({line: text}); a finding must point at those, as there is no checkout to read."""
    if not isinstance(f, dict):
        raise Rejected('a finding must be an object')
    missing = [k for k in REQUIRED if f.get(k) in (None, '')]
    if missing:
        raise Rejected(f"missing {', '.join(missing)}")
    if f['level'] not in LEVELS:
        raise Rejected(f"level must be one of {', '.join(LEVELS)}, not {f['level']!r}")
    if f['confidence'] not in CONFIDENCE:
        raise Rejected(f"confidence must be one of {', '.join(CONFIDENCE)}")
    for k in ('title', 'file', 'blurb'):
        if not isinstance(f[k], str):
            raise Rejected(f'{k} must be text')
    s, e = f['start_line'], f['end_line']
    if not (isinstance(s, int) and isinstance(e, int)) or isinstance(s, bool) or isinstance(e, bool):
        raise Rejected('start_line and end_line must be whole numbers')
    if s < 1 or e < s:
        raise Rejected(f'line range {s}-{e} is not a range')
    rel = f['file'].strip().removeprefix('./')
    out = _kept(f, rel)
    out['snippet'] = _spot(rel, s, e, root, line_counts, shown)
    out['evidence'] = _evidence(f.get('evidence'))
    # The flagged lines first, then the other spots that back the finding; a spot that doesn't check out
    # is dropped, not the finding.
    locs = [{'file': rel, 'start_line': s, 'end_line': e, 'why': out.pop('why', ''), 'snippet': out['snippet']}]
    for a in (f.get('also') or [])[:MAX_ALSO] if isinstance(f.get('also'), list) else []:
        try:
            if not isinstance(a, dict) or not isinstance(a.get('file'), str):
                raise Rejected('bad spot')
            ar, as_, ae = a['file'].strip().removeprefix('./'), a.get('start_line'), a.get('end_line', a.get('start_line'))
            if not (isinstance(as_, int) and isinstance(ae, int)) or isinstance(as_, bool) or as_ < 1 or ae < as_:
                raise Rejected('bad lines')
            if (ar, as_, ae) == (rel, s, e):
                continue
            locs.append({'file': ar, 'start_line': as_, 'end_line': ae,
                         'why': a['why'].strip() if isinstance(a.get('why'), str) else '',
                         'snippet': _spot(ar, as_, ae, root, line_counts, shown)})
        except Rejected:
            continue
    out['locations'] = locs
    return out


def _evidence(ev) -> list:
    """Evidence as short points: a list of strings (an older single paragraph becomes one point)."""
    if isinstance(ev, str):
        ev = [ev]
    if not isinstance(ev, list):
        return []
    return [x.strip().lstrip('-• ').strip() for x in ev if isinstance(x, str) and x.strip()][:MAX_EVIDENCE]


def _spot(rel, s, e, root, line_counts, shown) -> dict:
    """The code at file:s-e, with a few lines around it; raises Rejected when those lines aren't there."""
    if shown is not None:
        return _shown_snippet(rel, s, e, shown)
    path = (root / rel).resolve()
    if root.resolve() not in path.parents:
        raise Rejected(f'{rel} is outside the repository')
    if not path.is_file():
        raise Rejected(f'{rel} does not exist in the reviewed revision')
    if rel not in line_counts:
        # Split on \n alone, as git counts lines (splitlines also breaks at form feeds and U+2028).
        text = path.read_text(errors='replace')
        line_counts[rel] = (text[:-1] if text.endswith('\n') else text).split('\n') if text else []
    lines = line_counts[rel]
    if e > len(lines):
        raise Rejected(f'{rel} has {len(lines)} lines; the finding points at {s}-{e}')
    lo, hi = max(1, s - CONTEXT), min(len(lines), e + CONTEXT)
    return {'start': lo, 'lines': lines[lo - 1:hi], 'flagged': list(range(s, e + 1))}


def _kept(f, rel) -> dict:
    out = {k: f[k] for k in REQUIRED}
    out['file'] = rel
    for k in OPTIONAL_TEXT:
        if isinstance(f.get(k), str) and f[k].strip():
            out[k] = f[k]
    return out


def _shown_snippet(rel, s, e, shown) -> dict:
    lines = shown.get(rel)
    if lines is None:
        raise Rejected(f'{rel} is not in the diff (this review saw only the diff)')
    missing = [n for n in range(s, e + 1) if n not in lines]
    if missing:
        raise Rejected(f'{rel} lines {s}-{e} are not all shown in the diff (this review saw only the diff)')
    lo = s
    while lo - 1 in lines and lo > s - CONTEXT:
        lo -= 1
    hi = e
    while hi + 1 in lines and hi < e + CONTEXT:
        hi += 1
    return {'start': lo, 'lines': [lines[n] for n in range(lo, hi + 1)], 'flagged': list(range(s, e + 1))}


def _words(title: str) -> set:
    return {w for w in re.findall(r'[a-z0-9]+', title.lower()) if len(w) >= 3}


def _same_problem(a, b) -> bool:
    if a['file'] != b['file'] or a['end_line'] < b['start_line'] or b['end_line'] < a['start_line']:
        return False
    wa, wb = _words(a['title']), _words(b['title'])
    if not (wa and wb):
        return False
    if len(wa & wb) / len(wa | wb) >= 0.5:
        return True
    # Two skills often describe one problem in their own words: the same exact lines at the same
    # level, with some shared vocabulary, is the same finding.
    same_spot = (a['start_line'], a['end_line'], a['level']) == (b['start_line'], b['end_line'], b['level'])
    return same_spot and len(wa & wb) >= 2


def _dedupe(items: list) -> list:
    kept = []
    for f in sorted(items, key=lambda x: LEVEL_RANK[x['level']]):
        for k in kept:
            if _same_problem(k, f):
                for s in f['skills']:
                    if s not in k['skills']:
                        k['skills'].append(s)
                break
        else:
            kept.append(f)
    return kept


def _in_diff(f, ranges: dict) -> bool:
    return any(s <= f['end_line'] and f['start_line'] <= e for s, e in ranges.get(f['file'], []))


def check(run_dir, min_level: str) -> dict:
    run_dir = Path(run_dir)
    change = json.loads((run_dir / 'change.json').read_text())
    root = Path(change['review_root']) if change.get('review_root') else None
    shown = None
    if change.get('diff_only'):
        raw = json.loads((run_dir / 'diff_lines.json').read_text())
        shown = {p: {int(k): v for k, v in x['lines'].items()} for p, x in raw.items()}
    ranges = {f['path']: f['ranges'] for f in change['files']}
    line_counts, kept, rejected = {}, [], []
    for fp in sorted((run_dir / 'findings').glob('*.json')):
        skill = fp.stem
        try:
            data = json.loads(fp.read_text())
            items = data['findings'] if isinstance(data, dict) else data
            if not isinstance(items, list):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            rejected.append({'skill': skill, 'title': None, 'reason': 'the file is not valid JSON with a findings list'})
            continue
        for f in items:
            try:
                v = _validate(f, root, line_counts, shown)
            except Rejected as e:
                title = f.get('title') if isinstance(f, dict) else None
                rejected.append({'skill': skill, 'title': title, 'reason': str(e)})
                continue
            v['skills'] = [skill]
            kept.append(v)
    kept = [f for f in kept if LEVEL_RANK[f['level']] <= LEVEL_RANK[min_level]]
    kept = _dedupe(kept)
    for f in kept:
        f['in_diff'] = _in_diff(f, ranges)
        for loc in f['locations']:
            loc['in_diff'] = _in_diff(loc, ranges)
    try:  # the run's inputs: the routine's skill order, and which skills came from the store, so their findings say so
        inputs = json.loads((run_dir / 'state.json').read_text())['inputs']
    except (OSError, ValueError, KeyError, TypeError):
        inputs = {}
    from_store = set(inputs.get('store_skills') or [])
    rank = {n: i for i, n in enumerate(inputs.get('order') or [])}
    # By level, then by the routine's order of the first skill that found it (skills it doesn't name come last), then by place.
    kept.sort(key=lambda f: (LEVEL_RANK[f['level']], min((rank.get(s, len(rank)) for s in f['skills']), default=len(rank)),
                             f['file'], f['start_line']))
    for i, f in enumerate(kept, 1):
        f['id'] = f'F{i}'
        f['store_skills'] = [s for s in f['skills'] if s in from_store]
    counts = {lv: sum(1 for f in kept if f['level'] == lv) for lv in LEVELS}
    out = {'findings': kept, 'rejected': rejected, 'counts': counts}
    unread = coverage.compute(run_dir)
    if unread is not None:  # the changed files no reviewer read: kept with the findings, which never read alone
        out['unread'] = unread
    (run_dir / 'findings.json').write_text(json.dumps(out, indent=2, ensure_ascii=False))
    return out
