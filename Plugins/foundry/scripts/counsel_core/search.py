"""Search for the web app: saved reviews and their findings, routines, and review skills (their full text).

The page adds its own views and settings to these results, since their names and help live in the page.
Every word of the query must appear (case ignored); matches in a name rank above matches in the body.
"""
import json
import re

from . import archive, runs

SCOPES = ('all', 'reviews', 'routines')
LIMIT = 60


def words(q: str) -> list:
    return [w for w in re.split(r'\s+', (q or '').lower().strip()) if w]


def _hit(ws, title: str, body: str = ''):
    """A score when every word is in title or body, else None."""
    t, b = (title or '').lower(), (body or '').lower()
    if not all(w in t or w in b for w in ws):
        return None
    return sum(3 if w in t else 1 for w in ws) + (5 if t.startswith(ws[0]) else 0)


def _snippet(text: str, ws) -> str:
    """The first line of text that holds a query word, trimmed around it."""
    for line in (text or '').splitlines():
        low = line.lower()
        for w in ws:
            i = low.find(w)
            if i >= 0:
                s = line.strip()
                i = s.lower().find(w)
                start = max(0, i - 50)
                return ('…' if start else '') + s[start:start + 140] + ('…' if len(s) > start + 140 else '')
    return ''


def _reviews(ws, out):
    for r in _all_reviews():
        w = r['what']
        head = f"{w['title']} {w['subtitle']}"
        body = ' '.join([r['repo'], r['inputs'].get('routine') or '', r['inputs'].get('output') or '',
                         r['inputs'].get('target') or '', r['status'], r['run_id']])
        score = _hit(ws, head, body)
        if score is not None:
            out.append({'kind': 'review', 'title': w['title'], 'detail': f"{w['subtitle']} · {r['repo']}".strip(' ·'),
                        'href': f"#/reviews/{r['run_id']}", 'run_id': r['run_id'], 'status': r['status'],
                        'counts': r['counts'], 'started_at': r['started_at'], 'score': score})
        for f in _findings(r['run_id']):
            fb = ' '.join([f.get('file') or '', ' '.join(f.get('skills') or []), f.get('blurb') or '',
                           f.get('beyond_diff') or '', f.get('level') or ''])
            score = _hit(ws, f.get('title') or '', fb)
            if score is not None:
                out.append({'kind': 'finding', 'title': f.get('title') or '', 'level': f.get('level'),
                            'detail': f"{f.get('file')}:{f.get('start_line')} · {w['title']} · {r['repo']}",
                            'snippet': '' if all(x in (f.get('title') or '').lower() for x in ws)
                            else _snippet(f"{f.get('blurb') or ''}\n{f.get('beyond_diff') or ''}", ws),
                            'href': f"#/reviews/{r['run_id']}/finding/{f.get('id')}", 'run_id': r['run_id'],
                            'started_at': r['started_at'], 'score': score})


def _all_reviews():
    d = archive.listing()
    return d['running'] + d['reviews']


def _findings(run_id):
    try:
        return json.loads((runs.run_dir(run_id) / 'findings.json').read_text()).get('findings', [])
    except (OSError, ValueError):
        return []


def _routines(ws, out):
    from . import catalog, create, routines
    from . import settings
    try:
        default = settings.load()['routine']
    except ValueError:
        default = None
    for n in routines.names():
        try:
            r = routines.load(n)
        except ValueError:
            continue
        skills = 'every skill' if r['skills'] == 'all' else ', '.join(r['skills'])
        # Everything its row shows: who picks, the level it reports from, default, and where it came from.
        shown = ' '.join([skills, r.get('notes', ''), 'hunter picks' if r.get('hunter') else 'all run every skill always runs',
                          f"from {r['min_level']}", 'default' if n == default else '',
                          'store' if '/store/' in str(r.get('path', '')) else 'yours local'])
        score = _hit(ws, f"{n} {r.get('title', '')}", shown)
        if score is not None:
            out.append({'kind': 'routine', 'title': n, 'detail': skills, 'href': f'#/reviews/routines/routine/{n}',
                        'name': n, 'score': score})
    for k in catalog.skills().values():
        try:
            text = create.show_skill(k['name'])['text']
        except Exception:
            text = ''
        score = _hit(ws, k['name'], f"{k['applies']} {text}")
        if score is not None:
            out.append({'kind': 'skill', 'title': k['name'], 'detail': k['applies'],
                        'snippet': '' if _hit(ws, k['name'], k['applies']) is not None else _snippet(text, ws),
                        'href': f"#/reviews/routines/skill/{k['name']}", 'name': k['name'], 'score': score})


def search(q: str, scope: str = 'all', project: str = '', cwd: str | None = None) -> dict:
    """project: only that project's reviews (its key, or 'here' for the session's own); '' for all."""
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {', '.join(SCOPES)}")
    ws = words(q)
    if not ws:
        return {'query': q, 'results': []}
    out: list = []
    if scope in ('all', 'reviews'):
        _reviews(ws, out)
        if project:
            from . import archive
            keep = {r['run_id'] for k in ('running', 'reviews') for r in archive.listing(cwd, project)[k]}
            out = [r for r in out if r['href'].split('/')[2] in keep]
    if scope in ('all', 'routines'):
        _routines(ws, out)
    out.sort(key=lambda r: (-r['score'], -(r.get('started_at') or 0)))
    return {'query': q, 'results': out[:LIMIT], 'more': max(0, len(out) - LIMIT)}
