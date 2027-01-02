"""A tester run with no session, as the app starts it: this process starts Claude Code headless with no tools but the
guard's five (`tester_server.py`, which holds the simulator), gives it the words a session would, and ends the run when
it is done, on the stop file, or at a limit.

Claude gets no built-in tool, no settings, no other server and no skill, runs in an empty folder and is never asked for
a permission: what is not one of the five is denied. The user has already answered what a run asks (`spec.json`).

The folder it works in holds `spec.json` (what to run; the server reads it once and deletes it), `live.json` (the
server's: what the run is doing), `end.json` (how this process ended) and `stop` (made by the app)."""
from __future__ import annotations

import contextlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import Stopped, proc, record, tester

SCRIPTS = Path(__file__).resolve().parent.parent
AGENT = SCRIPTS.parent / 'agents' / 'tester.md'
TOOLS = ('look', 'act', 'problem', 'again', 'confirm')
MODEL = 'sonnet'  # the agent's, in agents/tester.md
TURNS = 40  # messages sent to Claude at most
NUDGES = 6  # "go on" while it checks
MOST_SECONDS = tester.SECONDS + tester.CHECK_SECONDS + 45 * 60  # the build and the waiting included
GRACE = 150  # seconds for the server to write its report and delete the simulator
POLL = 1.0


def read(file: Path) -> dict:
    try:
        data = json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def write(file: Path, data: dict) -> None:
    """Whole or not at all, readable by you alone."""
    temporary = file.with_name(f'{file.name}.{os.getpid()}.tmp')
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as out:
        json.dump(data, out)
    os.replace(temporary, file)


def instructions() -> str:
    """The testing agent's instructions: agents/tester.md without its front matter."""
    text = AGENT.read_text(encoding='utf-8')
    return text.split('---\n', 2)[2].strip() if text.startswith('---\n') else text


def command(binary: str, folder: Path, data: Path, budget: float) -> tuple:
    """`(argv, env)` of the headless Claude. Everything it may use is said here."""
    server = {'command': sys.executable, 'args': [str(SCRIPTS / 'tester_server.py')],
              'env': {'FOUNDRY_TESTER_RUN': str(folder), 'CLAUDE_PLUGIN_DATA': str(data)}}
    argv = [binary, '-p', '--model', MODEL, '--tools', '', '--setting-sources', '', '--strict-mcp-config',
            '--mcp-config', json.dumps({'mcpServers': {'tester': server}}),
            '--allowedTools', ','.join(f'mcp__tester__{t}' for t in TOOLS), '--permission-mode', 'dontAsk',
            '--disable-slash-commands', '--no-session-persistence', '--system-prompt', instructions(),
            '--max-budget-usd', str(budget), '--input-format', 'stream-json', '--output-format', 'stream-json',
            '--verbose']
    env = {k: v for k, v in proc.tool_env().items()
           if not k.startswith(('CLAUDE', 'ANTHROPIC')) or k == 'CLAUDE_CONFIG_DIR'}
    # the first look builds the app: a tool call may take as long as a build
    return argv, env | {'MCP_TOOL_TIMEOUT': str(45 * 60 * 1000), 'CLAUDE_CODE_DISABLE_AUTO_MEMORY': '1'}


class Talk:
    """What to say next, from the answer just given and what the run holds. The steps of skills/run/references/tester.md."""

    def __init__(self, request: str):
        self.request, self.checking, self.nudged, self.nudges, self.turns = request, False, False, 0, 1

    def next(self, answer: str, live: dict) -> str | None:
        """The next message, or None when the run is done."""
        self.turns += 1
        if self.turns > TURNS or live.get('error') or live.get('phase') == 'ended':
            return None
        words = re.findall(r'\b(?:MORE|DONE|CHECKED)\b', answer)
        last = words[-1] if words else None
        problems = [p for p in live.get('problems') or [] if p.get('kind') != 'untried']
        if self.checking:
            if last == 'CHECKED' or all(len(p.get('times') or []) >= tester.TIMES for p in problems):
                return None
            self.nudges += 1
            return 'go on' if self.nudges <= NUDGES else None
        if not live.get('limit'):
            if last == 'MORE':
                return 'go on'
            if (not self.nudged and live.get('untried') and self.request.strip().lower() == 'test it'):
                self.nudged = True
                return 'go on: there are controls not tried'
        if not problems:
            return None
        self.checking = True
        return 'check your problems'


def _message(text: str) -> str:
    return json.dumps({'type': 'user', 'message': {'role': 'user', 'content': text}}) + '\n'


def _alive(pid) -> bool:
    try:
        os.kill(pid, 0)
    except (OSError, TypeError):
        return False
    return True


def _wait_ended(folder: Path, grace: float) -> None:
    """Until the server has written its report and left."""
    end = time.monotonic() + grace
    while time.monotonic() < end:
        live = read(folder / 'live.json')
        if live.get('phase') == 'ended' or not _alive(live.get('pid')):
            return
        time.sleep(0.5)


def end_orphan(folder: Path) -> None:
    """A tester server still running after its runner died is ended, so its simulator goes with it. The process is
    looked at first: its number may have been given to another one since."""
    live = read(folder / 'live.json')
    pid = live.get('pid')
    if live.get('phase') == 'ended' or type(pid) is not int or pid <= 1:
        return
    try:
        done = proc.run(['ps', '-o', 'command=', '-p', str(pid)], timeout=10)
    except (OSError, subprocess.SubprocessError):
        return
    if 'tester_server.py' in str(done.stdout):
        _signal_server(folder, signal.SIGTERM)
        _wait_ended(folder, GRACE)


def _signal_server(folder: Path, number: int) -> None:
    pid = read(folder / 'live.json').get('pid')
    if type(pid) is int and pid > 1:
        try:
            os.kill(pid, number)
        except OSError:
            pass


def run(folder, data, binary=None, grace: float = GRACE, clock=time.monotonic) -> dict:
    """One run from `folder/spec.json`. Returns what is also written to `end.json`."""
    folder = Path(folder)
    spec = read(folder / 'spec.json')
    end = {'status': 'could not run', 'reason': None}
    child = None

    def stopped(number, frame):
        raise Stopped(signal.Signals(number).name)

    # a shutdown or a sign-out must still end the run and remove spec.json
    caught = ({s: signal.signal(s, stopped) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
              if threading.current_thread() is threading.main_thread() else {})
    try:
        binary = os.environ.get('FOUNDRY_QA_CLAUDE_BIN') or binary or shutil.which('claude')
        if not binary:
            end['reason'] = 'Claude Code (`claude`) was not found'
            return end
        argv, env = command(binary, folder, Path(data), float(spec.get('budget') or 5))
        talk = Talk(str(spec.get('request') or ''))
        deadline = clock() + MOST_SECONDS
        with tempfile.TemporaryDirectory() as empty, open(folder / 'claude.err', 'wb') as errors:
            os.chmod(errors.name, 0o600)
            child = subprocess.Popen(argv, cwd=empty, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=errors, start_new_session=True)
            end = _converse(folder, child, talk, str(spec.get('request') or ''), deadline, grace, clock)
    except Stopped as e:
        end = {'status': 'stopped', 'reason': f'the run was ended by {e}'}
    except (OSError, ValueError) as e:
        end = {'status': 'could not run', 'reason': str(e)}
    finally:
        for s in caught:
            signal.signal(s, signal.SIG_IGN)  # a second one must not cut the cleaning short
        if child and child.poll() is None:
            _signal_server(folder, signal.SIGTERM)
            _wait_ended(folder, grace)
            _kill(child)
        for pipe in (child.stdin, child.stdout) if child else ():
            with contextlib.suppress(OSError):  # it has gone, with words for it still unsent
                pipe.close()
        (folder / 'spec.json').unlink(missing_ok=True)  # it may hold the test account
        record.sweep()  # a simulator whose run died is deleted
        write(folder / 'end.json', end)
        for s, old in caught.items():
            signal.signal(s, old)
    return end


def _kill(child) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except OSError:
        pass
    child.wait()


def _converse(folder: Path, child, talk: Talk, request: str, deadline: float, grace: float, clock) -> dict:
    def send(text) -> None:
        child.stdin.write(_message(text).encode())
        child.stdin.flush()

    send(request)
    buffer, why = b'', None
    while True:
        if (folder / 'stop').exists() or clock() >= deadline:
            stopped = (folder / 'stop').exists()
            _signal_server(folder, signal.SIGTERM)  # it deletes its simulator and writes the report
            _wait_ended(folder, grace)
            _kill(child)
            return {'status': 'stopped', 'reason': None if stopped else 'the run took too long'}
        if not select.select([child.stdout], [], [], POLL)[0]:
            continue
        chunk = os.read(child.stdout.fileno(), 1 << 20)
        if not chunk:
            break
        buffer += chunk
        *lines, buffer = buffer.split(b'\n')
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get('type') != 'result':
                continue
            if event.get('is_error'):
                why = ('the run reached its spending limit' if event.get('subtype') == 'error_max_budget_usd'
                       else f'Claude answered with an error: {str(event.get("result") or event.get("subtype"))[:300]}')
                say = None
            else:
                say = talk.next(str(event.get('result') or ''), read(folder / 'live.json'))
            if say is None:
                # the server writes the report and deletes the simulator before Claude leaves, which would cut it short
                _signal_server(folder, signal.SIGTERM)
                _wait_ended(folder, grace)
                child.stdin.close()
            else:
                send(say)
        if child.stdin.closed:
            break
    try:
        child.wait(grace)
    except subprocess.TimeoutExpired:
        _signal_server(folder, signal.SIGTERM)
    _wait_ended(folder, grace)
    live = read(folder / 'live.json')
    # `out` is there only once the app was built and launched: without it nothing was tried
    why = why or live.get('error') or (None if live.get('out') else 'the tester never started: see claude.err')
    return {'status': 'could not run' if why and not live.get('steps') else 'ended', 'reason': why}
