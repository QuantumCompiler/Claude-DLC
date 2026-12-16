"""Review requests waiting for you: open PRs on GitHub and MRs on GitLab where someone asked for your review.

Asked for, not pushed: check() asks each forge through gh and glab (with the tokens in Settings, as every forge
call does) what is waiting for you now, so nothing needs a public address or admin rights on a repository.
GitHub: github.com, review requested from you or one of your teams. GitLab: gitlab.com and each host in
Settings' gitlab_hosts, where you are a reviewer.

Kept in inbox.json in the data folder: what was found, when, what each forge said when it couldn't answer,
and what you dismissed. A dismissed request comes back when it gets new commits.
"""
import json
import os
import time
from pathlib import Path
from urllib.parse import quote, urlparse

from . import forge, paths

KEEP = 100  # requests kept per forge host
EVERY = ('5', '10', '30', '60')  # minutes between checks, for Settings

GITHUB_QUERY = '''query($q: String!) {
  viewer { login }
  search(query: $q, type: ISSUE, first: 50) {
    nodes { ... on PullRequest {
      number title url isDraft createdAt updatedAt headRefOid headRefName baseRefName
      author { login } repository { nameWithOwner }
      commits(last: 1) { nodes { commit { author { email } } } }
      timelineItems(itemTypes: [REVIEW_REQUESTED_EVENT], last: 20) { nodes { ... on ReviewRequestedEvent {
        createdAt requestedReviewer { __typename ... on User { login } }
      } } }
    } }
  }
}'''


_seen_me: dict = {}  # your user name per host, as the last check found it


def _file() -> Path:
    return paths.data_dir() / 'inbox.json'


def _read() -> dict:
    try:
        d = json.loads(_file().read_text())
        if isinstance(d, dict):
            return {'checked_at': d.get('checked_at'), 'sources': d.get('sources') or [],
                    'items': d.get('items') or {}, 'dismissed': d.get('dismissed') or {}, 'me': d.get('me') or {}}
    except (OSError, ValueError):
        pass
    return {'checked_at': None, 'sources': [], 'items': {}, 'dismissed': {}, 'me': {}}


def _write(d: dict) -> None:
    f = _file()
    tmp = f.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, indent=1))
    os.replace(tmp, f)


def key(item: dict) -> str:
    return f"{item['kind']}:{item['host']}/{item['repo']}#{item['number']}"


def github(runner=forge.run_cli) -> list:
    """Open PRs on github.com waiting for your review (yours or a team's)."""
    out = forge._call(runner, ['gh', 'api', 'graphql', '-f', f'query={GITHUB_QUERY}',
                               '-f', 'q=is:open is:pr archived:false review-requested:@me'], None)
    data = json.loads(out or '{}').get('data') or {}
    nodes = (data.get('search') or {}).get('nodes') or []
    viewer = (data.get('viewer') or {}).get('login')
    _seen_me['github.com'] = viewer
    items = []
    for n in nodes:
        if not n or not n.get('number'):
            continue
        # When a review was last asked of you (or one of your teams): a later one than your review is a re-request.
        asks = [e.get('createdAt') for e in ((n.get('timelineItems') or {}).get('nodes') or []) if e and e.get('createdAt')
                and ((e.get('requestedReviewer') or {}).get('__typename') == 'Team'
                     or ((e.get('requestedReviewer') or {}).get('login') or '').lower() == (viewer or '').lower())]
        # The author's email from the newest commit: a profile email would need the user:email scope.
        commit = (((n.get('commits') or {}).get('nodes') or [{}])[0] or {}).get('commit') or {}
        items.append({'requested_at': max(asks) if asks else None,
                      'author_email': ((commit.get('author') or {}).get('email') or '').lower(),
                      'kind': 'github', 'host': 'github.com', 'repo': (n.get('repository') or {}).get('nameWithOwner', ''),
                      'number': n['number'], 'title': n.get('title', ''), 'url': n.get('url', ''),
                      'author': (n.get('author') or {}).get('login', ''), 'draft': bool(n.get('isDraft')),
                      'head': n.get('headRefName', ''), 'base': n.get('baseRefName', ''), 'head_sha': n.get('headRefOid', ''),
                      'created_at': n.get('createdAt'), 'updated_at': n.get('updatedAt')})
    return items[:KEEP]


def gitlab(host: str, runner=forge.run_cli) -> list:
    """Open MRs on one GitLab host where you are a reviewer."""
    me = json.loads(forge._call(runner, ['glab', 'api', '--hostname', host, 'user'], None) or '{}').get('username')
    _seen_me[host] = me
    if not me:
        raise forge.ForgeError(f'glab couldn’t say who you are on {host}; run `glab auth login --hostname {host}`')
    out = forge._call(runner, ['glab', 'api', '--hostname', host,
                               f'merge_requests?scope=all&state=opened&reviewer_username={quote(me)}&per_page={KEEP}'], None)
    items = []
    seen = _reviews()
    for m in json.loads(out or '[]'):
        url = m.get('web_url', '')
        repo = urlparse(url).path.strip('/').split('/-/merge_requests')[0]
        items.append({'kind': 'gitlab', 'host': host, 'repo': repo, 'number': m.get('iid'), 'title': m.get('title', ''),
                      'url': url, 'author': (m.get('author') or {}).get('username', ''),
                      'draft': bool(m.get('draft') or m.get('work_in_progress')),
                      'head': m.get('source_branch', ''), 'base': m.get('target_branch', ''), 'head_sha': m.get('sha') or '',
                      'created_at': m.get('created_at'), 'updated_at': m.get('updated_at'),
                      'requested_at': _gitlab_asked(host, m, me, runner) if url.rstrip('/') in seen else None,
                      'author_email': _gitlab_email(host, m, runner)})
    return [i for i in items if i['number']][:KEEP]


def _gitlab_asked(host, m, me, runner):
    """When a review was last asked of you on this MR, from its system notes; only read for MRs you reviewed."""
    try:
        notes = json.loads(forge._call(runner, ['glab', 'api', '--hostname', host,
                                                f"projects/{m['project_id']}/merge_requests/{m['iid']}/notes?sort=desc&order_by=created_at&per_page=100"], None) or '[]')
    except (forge.ForgeError, ValueError, KeyError):
        return None
    at = [x.get('created_at') for x in notes if x.get('system') and 'requested review from' in (x.get('body') or '')
          and f'@{me.lower()}' in (x.get('body') or '').lower()]
    return max(at) if at else None


def _gitlab_email(host, m, runner):
    """The MR's author email, from its newest commit; only read when a policy names someone by email."""
    from . import auto
    if not auto.emails_wanted():
        return ''
    try:
        cs = json.loads(forge._call(runner, ['glab', 'api', '--hostname', host,
                                             f"projects/{m['project_id']}/merge_requests/{m['iid']}/commits?per_page=1"], None) or '[]')
    except (forge.ForgeError, ValueError, KeyError):
        return ''
    return ((cs[0] if cs else {}).get('author_email') or '').lower()


def _approved_runs(days: int = 30, most: int = 20) -> list:
    """Your recent reviews that approved a PR/MR, newest first, one per PR/MR: what to check for a revoked approval."""
    from . import runs
    d = runs.runs_dir()
    out, urls = [], set()
    cutoff = time.time() - days * 86400
    for run in sorted(d.iterdir(), reverse=True) if d.is_dir() else []:
        try:
            c = json.loads((run / 'comments.json').read_text())
            change = json.loads((run / 'change.json').read_text())
        except (OSError, ValueError):
            continue
        url = ((change.get('pr') or {}).get('url') or '').rstrip('/')
        if not url or url in urls or run.stat().st_mtime < cutoff or c.get('decision') != 'approve':
            continue
        done = (c.get('refs') or {}).get('review') if c.get('forge') == 'github' else 'approve' in (c.get('posted') or [])
        if done:
            urls.add(url)
            out.append({'run_id': run.name, 'url': url, 'forge': c.get('forge'), 'review': (c.get('refs') or {}).get('review')})
        if len(out) >= most:
            break
    return out


def revoked(found: dict, me: dict, runner=forge.run_cli) -> dict:
    """Open PRs/MRs whose approval by you (posted from counsel-review) was dismissed, reset or withdrawn since.
    Each comes back as a request, marked with the run that approved it; one that can't be read is left out."""
    out = {}
    for a in _approved_runs():
        try:
            t = forge.parse_target(a['url'])
            if a['forge'] == 'github':
                state = json.loads(forge._call(runner, ['gh', 'api', f"repos/{t['repo']}/pulls/{t['number']}/reviews/{a['review']}"], None) or '{}')
                if state.get('state') != 'DISMISSED':
                    continue
                pr = json.loads(forge._call(runner, ['gh', 'api', f"repos/{t['repo']}/pulls/{t['number']}"], None) or '{}')
                if pr.get('state') != 'open':
                    continue
                it = {'kind': 'github', 'host': 'github.com', 'repo': t['repo'], 'number': t['number'], 'title': pr.get('title', ''),
                      'url': pr.get('html_url', a['url']), 'author': (pr.get('user') or {}).get('login', ''), 'draft': bool(pr.get('draft')),
                      'head': (pr.get('head') or {}).get('ref', ''), 'base': (pr.get('base') or {}).get('ref', ''),
                      'head_sha': (pr.get('head') or {}).get('sha', ''), 'created_at': pr.get('created_at'), 'updated_at': pr.get('updated_at')}
            else:
                host, who = t['host'], me.get(t['host'])
                proj = f"projects/{quote(t['repo'], safe='')}/merge_requests/{t['number']}"
                mr = json.loads(forge._call(runner, ['glab', 'api', '--hostname', host, proj], None) or '{}')
                if mr.get('state') != 'opened' or not who:
                    continue
                ap = json.loads(forge._call(runner, ['glab', 'api', '--hostname', host, proj + '/approvals'], None) or '{}')
                if any(((x.get('user') or {}).get('username') or '').lower() == who.lower() for x in ap.get('approved_by') or []):
                    continue
                it = {'kind': 'gitlab', 'host': host, 'repo': t['repo'], 'number': t['number'], 'title': mr.get('title', ''),
                      'url': mr.get('web_url', a['url']), 'author': (mr.get('author') or {}).get('username', ''),
                      'draft': bool(mr.get('draft')), 'head': mr.get('source_branch', ''), 'base': mr.get('target_branch', ''),
                      'head_sha': mr.get('sha') or '', 'created_at': mr.get('created_at'), 'updated_at': mr.get('updated_at')}
        except (forge.ForgeError, ValueError, KeyError, TypeError):
            continue
        k = key(it)
        out[k] = (found.get(k) or it) | {'revoked': {'run_id': a['run_id']}}
    return out


def sources() -> list:
    """Where to look: github.com, gitlab.com and each self-hosted GitLab in Settings."""
    from . import settings
    try:
        hosts = settings.load()['gitlab_hosts']
    except ValueError:
        hosts = []
    return [('github', 'github.com')] + [('gitlab', h) for h in dict.fromkeys(['gitlab.com', *hosts])]


def check(runner=forge.run_cli) -> dict:
    """Asks every forge what is waiting for you, keeps it, and returns view(). A forge that can't answer keeps
    what it had last time, and says why; a missing gh or glab just means that forge isn't used."""
    d = _read()
    now = time.time()
    before = d['items']
    found, states = {}, []
    for kind, host in sources():
        try:
            got = github(runner) if kind == 'github' else gitlab(host, runner)
        except (forge.ForgeError, ValueError) as e:
            why = str(e)
            unused = 'is not installed' in why
            states.append({'kind': kind, 'host': host, 'ok': False, 'unused': unused, 'why': why})
            if not unused:  # keep what it had: a network blip doesn't empty the list
                found.update({k: v for k, v in before.items() if v.get('kind') == kind and v.get('host') == host})
            continue
        states.append({'kind': kind, 'host': host, 'ok': True, 'count': len(got)})
        for it in got:
            k = key(it)
            it['first_seen'] = (before.get(k) or {}).get('first_seen') or now
            found[k] = it
    try:
        found.update(revoked(found, d['me'] | {h: n for h, n in _seen_me.items() if n}, runner))
    except Exception:  # never lets a broken check hide the requests
        pass
    for k in found:
        found[k]['first_seen'] = found[k].get('first_seen') or (before.get(k) or {}).get('first_seen') or now
    # A dismissed request stays dismissed until its head moves; once it's gone, so is the dismissal.
    dismissed = {k: sha for k, sha in d['dismissed'].items() if k in found and found[k].get('head_sha') == sha}
    me = d['me'] | {h: name for h, name in _seen_me.items() if name}  # who you are on each host, for auto
    _seen_me.clear()
    _write({'checked_at': now, 'sources': states, 'items': found, 'dismissed': dismissed, 'me': me})
    # New since the last check, to announce; the first check ever announces nothing.
    new = [] if d['checked_at'] is None else [
        {'key': k, 'title': it['title'], 'repo': it['repo'], 'number': it['number'], 'kind': it['kind'], 'author': it['author']}
        for k, it in found.items() if k not in before and k not in dismissed]
    return view() | {'new': new}


def _reviews() -> dict:
    """Your past reviews of PRs/MRs, by link: the newest one's id and the commit it read."""
    from . import runs
    out = {}
    d = runs.runs_dir()
    for run in sorted(d.iterdir()) if d.is_dir() else []:
        try:
            change = json.loads((run / 'change.json').read_text())
        except (OSError, ValueError):
            continue
        url = ((change.get('pr') or {}).get('url') or '').rstrip('/')
        if url:
            try:
                at = json.loads((run / 'state.json').read_text()).get('started_at')
            except (OSError, ValueError):
                at = None
            out[url] = {'run_id': run.name, 'head_sha': change.get('head_sha') or '', 'at': at}
    return out


def view() -> dict:
    """What the app shows: the requests waiting (newest activity first), each with your last review of it if any,
    how many you dismissed, when it was last checked and how each forge answered."""
    d = _read()
    seen = _reviews()
    waiting, hidden = [], 0
    for k, it in d['items'].items():
        if k in d['dismissed']:
            hidden += 1
            continue
        r = seen.get((it.get('url') or '').rstrip('/'))
        waiting.append(it | {'key': k, 'reviewed': None if r is None else
                             r | {'new_commits': bool(it.get('head_sha')) and r['head_sha'] != it['head_sha']}})
    waiting.sort(key=lambda i: i.get('updated_at') or '', reverse=True)
    return {'checked_at': d['checked_at'], 'sources': d['sources'], 'items': waiting, 'dismissed': hidden}


def dismiss(k: str) -> dict:
    """Hides one request until it gets new commits."""
    d = _read()
    if k not in d['items']:
        raise ValueError('that review request isn’t in the list any more; check again')
    d['dismissed'][k] = d['items'][k].get('head_sha') or ''
    _write(d)
    return view()


def restore() -> dict:
    """Shows every dismissed request again."""
    d = _read()
    d['dismissed'] = {}
    _write(d)
    return view()


def me(host: str | None) -> str | None:
    """Your user name on a forge host, as the last check found it."""
    return _read()['me'].get(host or '')


def due(minutes: float) -> bool:
    """Whether it's time to check again."""
    at = _read()['checked_at']
    return at is None or time.time() - at >= minutes * 60


def count() -> int:
    """How many requests wait for you, for the status line: 0 when none were ever checked, or Settings has
    checking off."""
    from . import settings
    try:
        if settings.load()['inbox'] != 'on':
            return 0
    except ValueError:
        pass
    d = _read()
    return sum(1 for k in d['items'] if k not in d['dismissed'])
