#!/usr/bin/env python3
"""The tester's MCP server (stdio, newline-delimited JSON-RPC 2.0), registered by the plugin. It holds the one
simulator of a tester run, so that the testing agent needs no shell: its only tools are `look`, `act`, `problem`, `again` and `confirm`.
`start`, `progress` and `stop` are for the session that started it. Standard library only.

It is single-threaded on purpose: a run is ended from the main thread, on `stop`, after ten idle minutes, when the
session goes away (stdin closes) or on a signal.

With `FOUNDRY_TESTER_RUN` in the environment there is no session: the app started the run (`qa_core/background.py`),
which gave a folder holding what to run. Then only the five guard tools exist, the run starts on the first of them, and
`live.json` in that folder says what it is doing."""
from __future__ import annotations

import base64
import json
import os
import select
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PROTOCOL = '2024-11-05'
OLD_PYTHON = sys.version_info < (3, 11)
NONE = 'there is no tester run: it was not started, or it has ended'


def _schema(name: str, description: str, props: dict, required=()) -> dict:
    return {'name': name, 'description': description,
            'inputSchema': {'type': 'object', 'properties': props, 'required': list(required),
                            'additionalProperties': False}}


TEXT = {'type': 'string'}
NUMBER = {'type': 'number'}
FLAG = {'type': 'boolean'}
TOOLS = [
    _schema('start', 'For the session, not the testing agent. Build the app, put it in a new simulator and launch it. '
            'Answers with a question when the user has to be asked first.',
            {'project': TEXT, 'request': TEXT, 'commit': TEXT, 'asked': FLAG, 'allow_network': FLAG,
             'account_email': TEXT, 'account_password': TEXT}, ['project', 'request']),
    _schema('progress', 'For the session: the steps taken since the last call, and what was found.', {}),
    _schema('stop', 'For the session: delete the simulator and write the report.', {'why': TEXT}),
    _schema('look', 'The screen now: its elements and a picture.', {}),
    _schema('act', 'One thing a person would do. action: tap (element number, or label, or x and y), type (text, or '
            'value account_email / account_password), swipe (direction up/down/left/right, optional x and y to start '
            'at), back, key (value return, escape or backspace), restart, appearance (value light or dark), text_size '
            '(value normal or large). restart starts the app as new.',
            {'action': TEXT, 'element': NUMBER, 'label': TEXT, 'x': NUMBER, 'y': NUMBER, 'text': TEXT,
             'direction': TEXT, 'value': TEXT}, ['action']),
    _schema('again', 'Check a problem: starts the app as new (data wiped), does its steps again and shows the screen.',
            {'problem': NUMBER}, ['problem']),
    _schema('confirm', 'Say whether the problem was there after `again`.', {'problem': NUMBER, 'happened': FLAG},
            ['problem', 'happened']),
    _schema('problem', 'Write down a problem on the screen you just looked at (kind broken or odd), or something you '
            'saw and did not try (kind untried). For broken, seen: picture or list (only the element list shows it).',
            {'kind': TEXT, 'title': TEXT, 'detail': TEXT, 'seen': TEXT}, ['kind', 'title']),
]


def _seen(words: str, picture: Path) -> list:
    return [{'type': 'text', 'text': words},
            {'type': 'image', 'mimeType': 'image/jpeg', 'data': base64.b64encode(picture.read_bytes()).decode()}]


GUARD = [t for t in TOOLS if t['name'] not in ('start', 'progress', 'stop')]


class Server:
    def __init__(self, folder: str | None = None):
        self.tester = self.close = None
        self.folder = Path(folder) if folder else None
        self.started, self.error, self.seen = False, None, {}
        # Claude Code starts a server again when one it was talking to is gone. The run was the first one's: this one
        # finds no spec, starts nothing and leaves live.json as it is.
        self.over = bool(self.folder) and not (self.folder / 'spec.json').exists()

    def live(self, phase: str) -> None:
        """What the run is doing, for the app. Nothing is written when a session started the run."""
        if not self.folder or self.over:
            return
        from qa_core import background
        t = self.tester
        if t:
            self.seen = {'steps': t.steps, 'log': t.log[-30:], 'screenshot': t.last_shot, 'out': str(t.out),
                         'untried': len(t.untried()), 'limit': t.limit(),
                         'problems': [{'kind': p['kind'], 'title': p['title'], 'times': p['times']}
                                      for p in t.problems]}
        try:
            background.write(self.folder / 'live.json',
                             {'pid': os.getpid(), 'phase': phase, 'error': self.error, **self.seen})
        except OSError:
            pass

    def begin(self) -> None:
        """The run the app asked for: once. `spec.json` may hold the test account, so it does not stay."""
        if self.started:
            return
        self.started = True
        from qa_core import Stopped, background
        from qa_core import tester as module
        spec = background.read(self.folder / 'spec.json')
        (self.folder / 'spec.json').unlink(missing_ok=True)
        self.live('building')
        try:
            account = spec.get('account') or None
            made, other = module.start(spec['project'], spec['request'], spec.get('commit') or 'HEAD',
                                       spec.get('asked') is True, spec.get('allow_network') is True,
                                       tuple(account) if account else None)
        except Stopped:
            raise  # stopped while building: nothing is left, and the server leaves
        except Exception as e:
            self.error = f'the run did not start: {e}'[:600]
            return
        if not made:
            self.error = f'the run did not start: something has to be asked again. {other}'[:600]
            return
        if 'allow' in spec and (list(made.allow), dict(made.questions)) != (spec['allow'], spec['questions']):
            other()
            self.error = 'the run did not start: the buttons qa.toml allows are not the ones you agreed to'
            return
        self.tester, self.close = made, other
        self.live('running')

    def end(self, why: str) -> str:
        if not self.tester:
            return NONE
        tester, close, self.tester, self.close = self.tester, self.close, None, None
        try:
            report = str(tester.report(why))
        except OSError as e:
            report = f'not written: {e}'
        problems = close()
        left = '\n'.join(problems) if problems else 'The simulator is deleted.'
        return f'Ended ({why}). {tester.steps} steps. Report: {report}\n{left}'

    def idle(self):
        from qa_core import tester as module
        if self.tester and self.tester.clock() - self.tester.touched >= module.IDLE:
            self.end('left idle')

    def call(self, name: str, a: dict) -> list:
        from qa_core import purchase
        from qa_core import tester as module

        def kept(value):  # the report is written as things are found: a session that is killed leaves it behind
            try:
                self.tester.report('not finished')
            except OSError:
                pass
            return text(value)

        def text(value):
            return [{'type': 'text', 'text': value}]

        if self.folder:
            if name not in [t['name'] for t in GUARD]:
                raise ValueError(f'no such tool: {name}')
            if self.over:
                return text('the run has ended: answer DONE')
            self.begin()
            if self.error:
                return text(self.error)
        if name == 'start':
            if self.tester:
                return text('a tester run is going already: stop it first')
            account = (a.get('account_email'), a.get('account_password'))
            made, other = module.start(a['project'], a['request'], a.get('commit') or 'HEAD', a.get('asked') is True,
                                       a.get('allow_network') is True, account if all(account) else None)
            if not made:
                return text(f'Ask the user first, then call start again with their yes: {other}')
            self.tester, self.close = made, other
            return text(f'Started. The app is launched in a new simulator. Limits: {module.STEPS} steps or '
                        f'{module.SECONDS // 60} minutes. Screenshots and the report go to {made.out}'
                        + (f'\nAllowed by qa.toml, by exact name: {", ".join(module.labelled(made.allow, made.questions))}'
                           if made.allow else '')
                        + (f'\nIn qa.toml and ignored, never allowed: {", ".join(made.ignored)}' if made.ignored else ''))
        if name == 'stop':
            return text(self.end(str(a.get('why') or 'stopped')[:100]))
        if not self.tester:
            return text(NONE)
        try:
            if name == 'progress':
                return text(self.tester.progress())
            if name == 'problem':
                return kept(self.tester.problem(a.get('kind'), a.get('title') or '', a.get('detail') or '',
                                                a.get('seen')))
            if name == 'confirm':
                return kept(self.tester.confirm(a.get('problem'), a.get('happened') is True))
            if name == 'again':
                words, picture = self.tester.again(a.get('problem'))
                return text(words) if picture is None else _seen(words, picture)
            if name == 'look':
                return _seen(*self.tester.look())
            if name == 'act':
                return text(self.tester.act(**{k: v for k, v in a.items() if k in
                                               ('action', 'element', 'label', 'x', 'y', 'text', 'direction', 'value')}))
        except purchase.SheetUp as e:
            return text(self.end(str(e)))
        raise ValueError(f'no such tool: {name}')

    def handle(self, msg: dict):
        method, msg_id = msg.get('method'), msg.get('id')
        if msg_id is None:
            return None
        if method == 'initialize':
            result = {'protocolVersion': PROTOCOL, 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'foundry-tester', 'version': '1.0.0'}}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': GUARD if self.folder else TOOLS}
        elif method == 'tools/call':
            params = msg.get('params') or {}
            from qa_core import Stopped
            try:
                if OLD_PYTHON:
                    raise RuntimeError('the tester needs Python 3.11 or newer as `python3`')
                result = {'content': self.call(params.get('name'), params.get('arguments') or {})}
            except Stopped:
                raise  # a signal: the run is ended and the report written, on the way out
            except Exception as e:
                result = {'content': [{'type': 'text', 'text': f'could not: {e}'}], 'isError': True}
            self.live('running' if self.tester else 'ended')
        else:
            return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': -32601, 'message': 'no such method'}}
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': result}


def main():
    out = os.fdopen(os.dup(1), 'w', encoding='utf-8')
    os.dup2(2, 1)  # nothing else may write into the protocol
    from qa_core import Stopped
    server, buffer = Server(os.environ.get('FOUNDRY_TESTER_RUN')), b''
    server.live('starting')
    try:
        while True:
            if b'\n' not in buffer:
                if not select.select([0], [], [], 5)[0]:
                    server.idle()
                    continue
                chunk = os.read(0, 65536)
                if not chunk:
                    break
                buffer += chunk
                continue
            line, buffer = buffer.split(b'\n', 1)
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            answer = server.handle(msg) if isinstance(msg, dict) else None
            if answer is not None:
                out.write(json.dumps(answer, ensure_ascii=False) + '\n')
                out.flush()
            server.idle()
    except (Stopped, KeyboardInterrupt):
        pass
    finally:
        why = 'the session ended'
        if server.folder:
            why = 'stopped from the app' if (server.folder / 'stop').exists() else 'finished'
        server.end(why)
        server.live('ended')


if __name__ == '__main__':
    main()
