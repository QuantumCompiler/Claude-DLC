"""GitHub (gh) and GitLab (glab): telling them apart, reading a PR/MR, and the runner both go through."""
import json
import re
import subprocess
from urllib.parse import urlparse


class ForgeError(Exception):
    pass


CLI = {'github': 'gh', 'gitlab': 'glab'}
NAME = {'github': 'GitHub', 'gitlab': 'GitLab'}


def run_cli(args, cwd=None, stdin=None) -> str:
    """Runs gh or glab and returns stdout; raises ForgeError with what to do when it fails."""
    try:
        p = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True)
    except FileNotFoundError:
        raise ForgeError(f'{args[0]} is not installed; install it and run `{args[0]} auth login`')
    if p.returncode != 0:
        raise ForgeError(f"{' '.join(args[:3])} failed: {p.stderr.strip() or p.stdout.strip()}")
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
        return {'number': int(m.group(2)), 'kind': kind, 'host': None}
    u = urlparse(t)
    if u.scheme in ('http', 'https') and u.hostname:
        m = re.search(r'/-/merge_requests/(\d+)', u.path)
        if m:
            return {'number': int(m.group(1)), 'kind': 'gitlab', 'host': u.hostname}
        m = re.search(r'/pull/(\d+)', u.path)
        if m:
            return {'number': int(m.group(1)), 'kind': 'github', 'host': u.hostname}
    raise ValueError(f'{target!r} is not a PR/MR: give a number (482, #482, !97) or its URL')


def fetch_pr(kind: str, number: int, cwd, runner=run_cli) -> dict:
    if kind == 'github':
        raw = json.loads(_call(runner, ['gh', 'pr', 'view', str(number), '--json',
                                        'number,url,title,body,author,headRefOid,baseRefName,headRefName,comments'], cwd))
        review = json.loads(_call(runner, ['gh', 'api', '--paginate',
                                           f'repos/{{owner}}/{{repo}}/pulls/{number}/comments'], cwd) or '[]')
        comments = [{'path': c.get('path'), 'line': c.get('line'), 'author': (c.get('user') or {}).get('login'),
                     'body': c.get('body', '')} for c in review]
        comments += [{'path': None, 'line': None, 'author': (c.get('author') or {}).get('login'),
                      'body': c.get('body', '')} for c in raw.get('comments', [])]
        return {'number': raw['number'], 'url': raw['url'], 'title': raw['title'], 'body': raw.get('body') or '',
                'author': (raw.get('author') or {}).get('login'), 'head_sha': raw['headRefOid'],
                'base': raw['baseRefName'], 'head_ref': raw['headRefName'], 'comments': comments}
    if kind == 'gitlab':
        raw = json.loads(_call(runner, ['glab', 'mr', 'view', str(number), '-F', 'json'], cwd))
        discussions = json.loads(_call(runner, ['glab', 'api', '--paginate',
                                                f'projects/:id/merge_requests/{number}/discussions'], cwd) or '[]')
        comments = []
        for d in discussions:
            for n in d.get('notes', []):
                if n.get('system'):
                    continue
                pos = n.get('position') or {}
                comments.append({'path': pos.get('new_path'), 'line': pos.get('new_line'),
                                 'author': (n.get('author') or {}).get('username'), 'body': n.get('body', '')})
        return {'number': raw['iid'], 'url': raw['web_url'], 'title': raw['title'], 'body': raw.get('description') or '',
                'author': (raw.get('author') or {}).get('username'), 'head_sha': raw['sha'],
                'base': raw['target_branch'], 'head_ref': raw['source_branch'], 'comments': comments,
                'diff_refs': raw.get('diff_refs')}
    raise ForgeError(f'unknown forge {kind!r}')


def fetch_ref(kind: str, number: int) -> str:
    """The remote ref holding a PR/MR's head."""
    return f'pull/{number}/head' if kind == 'github' else f'merge-requests/{number}/head'
