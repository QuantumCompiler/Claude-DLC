"""GitHub (gh) and GitLab (glab): telling them apart, reading a PR/MR, and the runner both go through."""
import json
import os
import re
import subprocess
from urllib.parse import urlparse


class ForgeError(Exception):
    pass


CLI = {'github': 'gh', 'gitlab': 'glab'}
NAME = {'github': 'GitHub', 'gitlab': 'GitLab'}


def run_cli(args, cwd=None, stdin=None) -> str:
    """Runs gh or glab and returns stdout; raises ForgeError with what to do when it fails."""
    from . import tokens
    saved = tokens.env()
    try:
        p = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True,
                           env={**os.environ, **saved} if saved else None)
    except FileNotFoundError:
        raise ForgeError(f'{args[0]} is not installed; install it and run `{args[0]} auth login`, or add a token in Settings')
    if p.returncode != 0:
        why = p.stderr.strip() or p.stdout.strip()
        if args[0] in ('gh', 'glab') and re.search(r'401|Bad credentials|Unauthorized|auth login', why):
            why += ' (check the token in Counsel Review’s Settings, or run `' + args[0] + ' auth login`)'
        raise ForgeError(f"{' '.join(args[:3])} failed: {why}")
    return p.stdout


def _call(runner, args, cwd, stdin=None):
    try:
        return runner(args, cwd=cwd, stdin=stdin)
    except FileNotFoundError:
        raise ForgeError(f'{args[0]} is not installed; install it and run `{args[0]} auth login`')


def host_of(url: str) -> str | None:
    if not url:
        return None
    m = re.match(r'^[\w.-]+@([\w.-]+):', url)  # scp-like: git@host:path
    if m:
        return m.group(1)
    return urlparse(url).hostname


def detect(remote_url: str, gitlab_hosts: list) -> str | None:
    host = host_of(remote_url)
    if not host:
        return None
    if host == 'github.com':
        return 'github'
    if host == 'gitlab.com' or host in gitlab_hosts:
        return 'gitlab'
    return None


def parse_target(target: str) -> dict:
    t = target.strip()
    m = re.fullmatch(r'([#!]?)(\d+)', t)
    if m:
        kind = {'#': 'github', '!': 'gitlab'}.get(m.group(1))
        return {'number': int(m.group(2)), 'kind': kind, 'host': None, 'repo': None}
    u = urlparse(t)
    if u.scheme in ('http', 'https') and u.hostname:
        m = re.match(r'^/(.+?)/-/merge_requests/(\d+)', u.path)
        if m:
            return {'number': int(m.group(2)), 'kind': 'gitlab', 'host': u.hostname, 'repo': m.group(1)}
        m = re.match(r'^/([^/]+/[^/]+)/pull/(\d+)', u.path)
        if m:
            return {'number': int(m.group(2)), 'kind': 'github', 'host': u.hostname, 'repo': m.group(1)}
    raise ValueError(f'{target!r} is not a PR/MR: give a number (482, #482, !97) or its URL')


def slug_of(remote_url: str) -> str | None:
    """owner/repo (or group/sub/project) from a git remote URL, without .git."""
    if not remote_url:
        return None
    m = re.match(r'^[\w.-]+@[\w.-]+:(.+)$', remote_url)
    path = m.group(1) if m else urlparse(remote_url).path
    path = path.strip('/').removesuffix('.git')
    return path or None


def same_repo(remote_url: str, host: str, slug: str) -> bool:
    """Whether a local clone's remote is the repository a PR/MR link points at."""
    return ((host_of(remote_url) or '').lower() == (host or '').lower()
            and (slug_of(remote_url) or '').lower() == (slug or '').lower())


def repo_flag(kind: str, host: str | None, repo: str) -> str:
    """What gh/glab's -R takes for a repository on a host: the bare path on github.com and gitlab.com."""
    if not host or host in ('github.com', 'gitlab.com'):
        return repo
    return f'{host}/{repo}' if kind == 'github' else f'https://{host}/{repo}'


def fetch_pr(kind: str, number: int, cwd, runner=run_cli, repo=None, host=None) -> dict:
    """A PR/MR's details and existing comments. repo (owner/repo) names the repository explicitly, as a
    pasted link does; without it, gh and glab use the one cwd is a clone of."""
    if kind == 'github':
        on = ['-R', repo_flag(kind, host, repo)] if repo else []
        api_host = ['--hostname', host] if repo and host and host != 'github.com' else []
        path = f'repos/{repo}' if repo else 'repos/{owner}/{repo}'
        raw = json.loads(_call(runner, ['gh', 'pr', 'view', str(number), *on, '--json',
                                        'number,url,title,body,author,headRefOid,baseRefName,headRefName,comments,'
                                        'assignees,reviewRequests,state,isDraft,labels'], cwd))
        review = json.loads(_call(runner, ['gh', 'api', *api_host, '--paginate',
                                           f'{path}/pulls/{number}/comments'], cwd) or '[]')
        comments = [{'path': c.get('path'), 'line': c.get('line'), 'author': (c.get('user') or {}).get('login'),
                     'body': c.get('body', ''), 'id': c.get('id'), 'url': c.get('html_url'), 'at': c.get('created_at'),
                     'reply_to': c.get('in_reply_to_id')} for c in review]
        comments += [{'path': None, 'line': None, 'author': (c.get('author') or {}).get('login'),
                      'body': c.get('body', ''), 'id': c.get('id'), 'url': c.get('url'), 'at': c.get('createdAt'),
                      'reply_to': None} for c in raw.get('comments', [])]
        return {'number': raw['number'], 'url': raw['url'], 'title': raw['title'], 'body': raw.get('body') or '',
                'author': (raw.get('author') or {}).get('login'), 'head_sha': raw['headRefOid'],
                'base': raw['baseRefName'], 'head_ref': raw['headRefName'], 'comments': comments,
                'assignees': [a.get('login') for a in raw.get('assignees') or [] if a.get('login')],
                'reviewers': [r.get('login') or r.get('name') for r in raw.get('reviewRequests') or [] if r.get('login') or r.get('name')],
                'state': (raw.get('state') or '').lower() or None, 'draft': bool(raw.get('isDraft')),
                'labels': [x.get('name') for x in raw.get('labels') or [] if x.get('name')]}
    if kind == 'gitlab':
        from urllib.parse import quote
        on = ['-R', repo_flag(kind, host, repo)] if repo else []
        api_host = ['--hostname', host] if repo and host and host != 'gitlab.com' else []
        project = quote(repo, safe='') if repo else ':id'
        raw = json.loads(_call(runner, ['glab', 'mr', 'view', str(number), *on, '-F', 'json'], cwd))
        discussions = json.loads(_call(runner, ['glab', 'api', *api_host, '--paginate',
                                                f'projects/{project}/merge_requests/{number}/discussions'], cwd) or '[]')
        comments = []
        for d in discussions:
            first = None
            for n in d.get('notes', []):
                if n.get('system'):
                    continue
                pos = n.get('position') or {}
                comments.append({'path': pos.get('new_path'), 'line': pos.get('new_line'),
                                 'author': (n.get('author') or {}).get('username'), 'body': n.get('body', ''),
                                 'id': n.get('id'), 'url': None, 'at': n.get('created_at'), 'reply_to': first})
                first = first or n.get('id')
        return {'number': raw['iid'], 'url': raw['web_url'], 'title': raw['title'], 'body': raw.get('description') or '',
                'author': (raw.get('author') or {}).get('username'), 'head_sha': raw['sha'],
                'base': raw['target_branch'], 'head_ref': raw['source_branch'], 'comments': comments,
                'diff_refs': raw.get('diff_refs'),
                'assignees': [a.get('username') for a in raw.get('assignees') or [] if a.get('username')],
                'reviewers': [r.get('username') for r in raw.get('reviewers') or [] if r.get('username')],
                'state': raw.get('state'), 'draft': bool(raw.get('draft') or raw.get('work_in_progress')),
                'labels': [x if isinstance(x, str) else x.get('name') for x in raw.get('labels') or []]}
    raise ForgeError(f'unknown forge {kind!r}')


def fetch_ref(kind: str, number: int) -> str:
    """The remote ref holding a PR/MR's head."""
    return f'pull/{number}/head' if kind == 'github' else f'merge-requests/{number}/head'
