#!/usr/bin/env python3
"""counsel-review as an MCP server (stdio, newline-delimited JSON-RPC 2.0), for any MCP client: an editor, an
agent, a script. Standard library only.

Every tool is a thin call to counsel.py, so the rules live in one place: a review is started and read here, its
findings are judged by you (or by the client, with your say-so), and posting needs your yes, which the client
has to ask you for: the server cannot tell who is asking, so posting is two calls, a draft first, then the
post with confirm set to exactly "yes, post it" after you have said yes in the conversation.

counsel_review runs a whole review by itself: a Claude Code process of its own (claude -p), limited to reading,
git, counsel.py and counsel-review's data folder, the same as automatic reviews. That spends your Claude usage.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
COUNSEL = HERE / 'counsel.py'
PROTOCOL = '2024-11-05'
VERSION = '0.8.23'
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


def t_review(a):
    """Starts a whole review in the background (claude -p runs the review skill) and returns its run id."""
    from counsel_core import auto
    mode = a.get('mode', 'peer')
    if mode not in ('self', 'peer'):
        raise ValueError('mode is self (your branch) or peer (a PR/MR)')
    routine = a.get('routine') or 'default'
    folder = a.get('folder')
    args = [mode, '--routine', routine]
    if mode == 'self':
        folder = _str(folder, 'folder: the local repository to review, as a full path')
        if not Path(folder).is_dir():
            raise ValueError(f'{folder} is not a folder on this computer')
    else:
        args.insert(1, _str(a.get('target'), 'target: the PR/MR number or link'))
    if mode == 'peer':
        args.append('--diff-only' if a.get('diff_only') else '--clone')
        if not a.get('diff_only') and a.get('keep_clone'):
            args.append('--keep-clone')
    cmd = auto.headless(args, a.get('cwd') or folder or str(Path.home()))
    started = time.time()
    proc = subprocess.Popen(cmd['argv'], cwd=cmd['cwd'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True, env=cmd['env'])
    from counsel_core import runs
    deadline = started + WAIT_FOR_RUN
    while time.time() < deadline:
        for d in sorted(runs.runs_dir().glob('*/state.json')):
            try:
                st = json.loads(d.read_text())
            except (OSError, ValueError):
                continue
            if st.get('started_at', 0) >= started - 5 and (st.get('inputs') or {}).get('mode') == mode:
                return {'run_id': st['run_id'], 'status': 'running in the background', 'pid': proc.pid}
        if proc.poll() is not None and proc.returncode:
            return {'error': f'Claude Code stopped with exit code {proc.returncode} before the review started'}
        time.sleep(2)
    return {'run_id': None, 'status': 'starting', 'pid': proc.pid,
            'note': 'no run appeared yet; look it up with counsel_status later'}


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
                       'Uses Claude usage: one Claude Code process per review.',
                       {'mode': 'self or peer', 'target': 'peer: the PR/MR number or link', 'folder': 'self: the repository path',
                        'routine': 'the routine (default: the default routine)', 'diff_only': 'peer: review only the diff, no clone',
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
                f'counsel-review needs Python 3.11 or newer; this server runs on {sys.version.split()[0]} '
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
