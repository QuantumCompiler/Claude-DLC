#!/usr/bin/env python3
"""counsel-review as an MCP server (stdio, newline-delimited JSON-RPC 2.0), for any MCP client: an editor, an
agent, a script. Standard library only.

Every tool is a thin call to counsel.py, so the rules live in one place: a review is started and read here, its
findings are judged by you (or by the client, with your say-so), and posting needs your yes, which the client
has to ask you for: the server cannot tell who is asking, so posting is two calls, a draft first, then the
post with confirm set to exactly "yes, post it" after you have said yes in the conversation.

counsel_review runs a whole review by itself, on Orchestra's engine: the same review agents, with the same limits,
as every other review. That spends your Claude usage.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COUNSEL = HERE / 'counsel.py'
PROTOCOL = '2024-11-05'
VERSION = '0.9.0'
CONFIRM = 'yes, post it'
WAIT_FOR_RUN = 120  # seconds to wait for a started review to show up as a run


OLD_PYTHON = sys.version_info < (3, 11)


def _counsel(*args, cwd=None, timeout=600) -> dict:
    """Runs counsel.py with these arguments and returns its JSON; an error becomes {'error': ...}."""
    p = subprocess.run([sys.executable, str(COUNSEL), *args], capture_output=True, text=True, cwd=cwd, timeout=timeout)
    try:
        out = json.loads(p.stdout or '{}')
    except ValueError:
        out = {'error': (p.stderr or p.stdout or f'counsel.py exited with {p.returncode}').strip()[-2000:]}
    if p.returncode and 'error' not in out:
        out = {'error': f'counsel.py exited with {p.returncode}'}
    return out


def _str(v, field):
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f'{field} is needed')
    return v.strip()


# ---------- tools ----------

def t_routines(a):
    return _counsel('routines', 'list')


def t_skills(a):
    return _counsel('skills')


def t_inbox(a):
    return _counsel('inbox')


def _is_number(target: str) -> bool:
    from counsel_core import forge
    return forge.parse_target(target)['repo'] is None


def _local_copy(folder, target) -> tuple:
    """(the local repository the PR/MR belongs to, None), or (None, why there is none)."""
    from counsel_core import forge, gitx
    if not folder:
        return None, 'no local copy of the repository was given (folder)'
    try:
        root = gitx.root(os.path.expanduser(folder))
    except (gitx.GitError, OSError):
        return None, f'{folder} is not a git repository'
    info = forge.parse_target(target)
    if info['repo'] and not forge.same_repo(gitx.remote_url(root), info['host'], info['repo']):
        return None, f'the link is to another repository than the one at {folder}'
    return str(root), None


def t_review(a):
    """Starts a whole review on Orchestra's engine and returns its run id."""
    from counsel_core import auto, engine
    mode = a.get('mode', 'peer')
    if mode not in ('self', 'peer'):
        raise ValueError('mode is self (your branch) or peer (a PR/MR)')
    folder = a.get('folder')
    copy = {}
    if mode == 'self':
        folder = _str(folder, 'folder: the local repository to review, as a full path')
        if not Path(folder).is_dir():
            raise ValueError(f'{folder} is not a folder on this computer')
    else:
        _str(a.get('target'), 'target: the PR/MR number or link')
        copy = {'diff_only': True} if a.get('diff_only') else {'clone': True, 'keep_clone': bool(a.get('keep_clone'))}
    local, no_local = folder, None
    if mode == 'peer':
        local, no_local = _local_copy(folder or a.get('cwd'), a['target'])
        if local and not a.get('diff_only') and _is_number(a['target']):
            copy = {}  # a number names a PR/MR of the local copy: it is reviewed from there, not from a clone
    routine, why = a.get('routine'), 'you named it'
    if not routine and local:
        from counsel_core import routines, settings
        try:
            default = settings.load()['routine']
        except (OSError, ValueError):
            default = 'default'
        routine, why = routines.for_project(local, default)
    elif not routine:
        routine, why = 'default', f'the default routine: {no_local}'
    used = {'routine': routine, 'routine_why': why}
    started = engine.want(mode, repo=folder or a.get('cwd') or str(Path.home()), target=a.get('target') if mode == 'peer' else None,
                          routine=routine, **copy)
    run, out = engine.begin(started, env=auto.clean_env(), wait_s=WAIT_FOR_RUN)
    if out['status'] == 'fail':
        return {'error': out.get('error'), 'run_id': engine.review_id(out), **used}
    run_id = engine.review_id(out)
    if run_id is None:
        return {'run_id': None, 'status': 'starting', 'engine_run': run, **used,
                'note': 'the review has not been prepared yet; look for it with counsel_status later'}
    status = {'running': 'running in the background', 'empty': 'nothing to review', 'pass': 'done'}[out['status']] \
        if out['status'] != 'stopped' else 'stopped'
    return {'run_id': run_id, 'status': status, 'engine_run': run, **used}


def t_status(a):
    return _counsel('status', '--run', _str(a.get('run_id'), 'run_id'))


def t_findings(a):
    return _counsel('findings', '--run', _str(a.get('run_id'), 'run_id'))


def t_render(a):
    return _counsel('render', '--run', _str(a.get('run_id'), 'run_id'))


def t_draft(a):
    """The post as it would go: the decision, the summary and each inline comment. Posts nothing."""
    return _counsel('comments', '--run', _str(a.get('run_id'), 'run_id'), '--report')


def t_post(a):
    """Posts the latest report. Only after the user has said yes to this draft in the conversation."""
    rid = _str(a.get('run_id'), 'run_id')
    if a.get('confirm') != CONFIRM:
        raise ValueError(f'not posted: post only after the user says yes to the draft, then call with confirm set to exactly "{CONFIRM}"')
    _counsel('comments', '--run', rid, '--report')
    return _counsel('post', '--run', rid, '--yes')


TOOLS = {
    'counsel_routines': (t_routines, 'List the review routines: which skills each runs, and its minimum level.',
                         {}),
    'counsel_skills': (t_skills, 'List the review skills, built-in and your own, and when each applies.', {}),
    'counsel_inbox': (t_inbox, 'The PRs/MRs waiting for your review, as last checked, with each one’s automatic-review status.', {}),
    'counsel_review': (t_review,
                       'Start a whole review in the background and return its run id. mode "self" reviews your branch '
                       'in folder (a full path to the repository); mode "peer" reviews a PR/MR by target (number or link). '
                       'Uses Claude usage: several Claude Code processes per review.',
                       {'mode': 'self or peer', 'target': 'peer: the PR/MR number or link',
                        'folder': 'the repository path: what self reviews; for peer, your local copy of the PR/MR’s '
                                  'repository (needed for a number, which is reviewed from it)',
                        'routine': 'the routine (left out: the own default or only routine of the project in folder, unless the '
                                   'PR/MR link is to another repository; else the default routine)',
                        'diff_only': 'peer, with a link: review only the diff, no clone',
                        'keep_clone': 'peer: keep the review’s clone afterwards (deleted by default)'}),
    'counsel_status': (t_status, 'The state of a review: its phase, reviewers done, counts.', {'run_id': 'the review’s run id'}),
    'counsel_findings': (t_findings, 'Every finding of a review with its level, location, text and the reviewer’s confidence.',
                         {'run_id': 'the review’s run id'}),
    'counsel_render': (t_render, 'The review as Markdown, the same text the review skill shows.', {'run_id': 'the review’s run id'}),
    'counsel_draft': (t_draft, 'What posting would send: the decision, the summary and each inline comment. Posts nothing.',
                      {'run_id': 'the review’s run id'}),
    'counsel_post': (t_post, 'Post the review to its PR/MR. Only after the user has said yes to counsel_draft’s draft in this '
                              'conversation; never on your own initiative.',
                     {'run_id': 'the review’s run id', 'confirm': f'exactly "{CONFIRM}", only after the user’s yes'}),
}
REQUIRED = {'counsel_review': ['target'], 'counsel_status': ['run_id'], 'counsel_findings': ['run_id'],
            'counsel_render': ['run_id'], 'counsel_draft': ['run_id'], 'counsel_post': ['run_id', 'confirm']}


def _schema(name, props):
    p = {}
    for k, desc in props.items():
        p[k] = {'type': 'boolean' if k in ('diff_only', 'keep_clone') else 'string', 'description': desc}
    return {'type': 'object', 'properties': p, 'required': REQUIRED.get(name, []), 'additionalProperties': False}


# ---------- JSON-RPC ----------

def _reply(msg_id, result=None, error=None) -> dict:
    out = {'jsonrpc': '2.0', 'id': msg_id}
    if error is not None:
        out['error'] = error
    else:
        out['result'] = result
    return out


def handle(msg: dict):
    method, mid, params = msg.get('method'), msg.get('id'), msg.get('params') or {}
    if method == 'notifications/initialized' or mid is None:
        return None
    if method == 'initialize':
        return _reply(mid, {'protocolVersion': params.get('protocolVersion', PROTOCOL), 'capabilities': {'tools': {}},
                            'serverInfo': {'name': 'counsel-review', 'title': 'Counsel Review MCP', 'version': VERSION}})
    if method == 'ping':
        return _reply(mid, {})
    if method == 'tools/list':
        return _reply(mid, {'tools': [{'name': n, 'description': d, 'inputSchema': _schema(n, props)}
                                       for n, (_, d, props) in TOOLS.items()]})
    if method == 'tools/call':
        name = params.get('name')
        if name not in TOOLS:
            return _reply(mid, error={'code': -32602, 'message': f'no tool named {name!r}'})
        if OLD_PYTHON:
            return _reply(mid, {'content': [{'type': 'text', 'text':
                f'Foundry needs Python 3.11 or newer; this server runs on {sys.version.split()[0]} '
                f'({sys.executable}). Register it with a newer python3, by its full path.'}], 'isError': True})
        try:
            out = TOOLS[name][0](params.get('arguments') or {})
            return _reply(mid, {'content': [{'type': 'text', 'text': json.dumps(out, ensure_ascii=False, indent=2)}],
                                'isError': bool(isinstance(out, dict) and out.get('error'))})
        except Exception as e:  # every failure goes back to the client as a readable tool error
            return _reply(mid, {'content': [{'type': 'text', 'text': str(e)}], 'isError': True})
    return _reply(mid, error={'code': -32601, 'message': f'{method} is not supported'})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            out = _reply(None, error={'code': -32700, 'message': 'not JSON'})
        else:
            out = handle(msg)
        if out is not None:
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + '\n')
            sys.stdout.flush()


if __name__ == '__main__':
    main()
