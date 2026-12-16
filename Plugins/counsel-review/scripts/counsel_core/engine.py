"""Starting a review on Orchestra's job-pack engine (packs/review.json; see docs/job-packs-design.md).

Every caller starts a review here: the review skill (counsel.py pack-start), the app (page_server), automatic
reviews and the MCP server. The engine is found through `<hub>/engine.json`, which Orchestra writes at each
session start."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import paths

PACK = 'counsel-review:review'
POLL = 2  # seconds between looks at a run

NOT_FOUND = ('Orchestra runs Counsel Review’s reviews, and its engine was not found: enable the orchestra plugin '
             '(`claude plugin enable orchestra@orchestra-local`, or scripts/install.sh --plugins) and restart '
             'Claude Code once.')
OFF = ('Orchestra runs Counsel Review’s reviews, and it is off: turn its `enabled` setting on '
       '(/orchestra:create settings) and unset ORCHESTRA=off.')


class EngineError(ValueError):
    pass


def hub() -> Path:
    env = os.environ.get('CLAUDE_HUB_DIR')
    if env:
        return Path(env)
    return Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude') / 'hub'


def find() -> tuple[str, str]:
    """(orchestra.py, its data folder), from engine.json."""
    try:
        record = json.loads((hub() / 'engine.json').read_text())
        script, data = record['script'], record['data']
    except (OSError, ValueError, KeyError, TypeError):
        raise EngineError(NOT_FOUND) from None
    if not Path(script).is_file():
        raise EngineError(NOT_FOUND)
    return script, data


def _call(args: list, env: dict | None, timeout: float) -> dict:
    script, data = find()
    try:
        p = subprocess.run([sys.executable, script, '--data', data, *args], capture_output=True, text=True,
                           env=env, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise EngineError(f'Orchestra’s engine did not answer: {e}') from None
    try:
        out = json.loads(p.stdout)
    except ValueError:
        raise EngineError('Orchestra’s engine failed: ' + (p.stderr or p.stdout).strip()[-600:]) from None
    if out.get('error') and 'status' not in out:  # a command that was refused, not a run that failed
        raise EngineError(OFF if 'Orchestra is off' in out['error'] else out['error'])
    return out


def want(mode: str | None, repo=None, context=(), **more) -> dict:
    """The pack's input. Its scripts run in an empty folder, so every path is made absolute here."""
    absolute = lambda p: os.path.abspath(os.path.expanduser(str(p)))  # noqa: E731
    out = {'mode': mode, 'repo': absolute(repo or '.'), 'context': [absolute(c) for c in context or ()], **more}
    return {k: v for k, v in out.items() if v not in (None, '', False, [])}


def start(inputs: dict, session: str | None = None, env: dict | None = None) -> str:
    """Starts a review and returns the engine's run id at once. env: the environment of a caller that is not
    inside a Claude Code session."""
    find()  # before the input file is written
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump(inputs, f)
    try:
        args = ['pack-start', '--pack', PACK, '--input', f.name]
        if session:
            args += ['--session', session]
        return _call(args, env, 60)['run_id']
    finally:
        os.unlink(f.name)


def _reason_file(run: str) -> Path:
    return paths.local_dir('engine-errors') / Path(run).name


def keep_reason(run: str, why: str) -> None:
    """A step of this run failed: what to tell whoever waits for it. The engine only says which step did."""
    f = _reason_file(run)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(why)
    for old in sorted(f.parent.iterdir())[:-20]:
        old.unlink(missing_ok=True)


def reason(run: str) -> str | None:
    try:
        return _reason_file(run).read_text() or None
    except OSError:
        return None


def wait(run: str, wait_s: float = 0) -> dict:
    """The run as it is after at most wait_s seconds: status, result (run_id is the review's, once prepared),
    error, agents and cost."""
    out = _call(['pack-wait', '--run', run, '--wait', str(wait_s)], None, wait_s + 60)
    if out.get('status') == 'fail':
        out['error'] = reason(run) or out.get('error')
    return out


def stop(run: str) -> dict:
    return _call(['pack-stop', '--run', run], None, 200)


def review_id(out: dict) -> str | None:
    return (out.get('result') or {}).get('run_id')


def begin(inputs: dict, session: str | None = None, env: dict | None = None,
          wait_s: float = 120) -> tuple[str, dict]:
    """Starts a review and waits (at most wait_s) until it has a review run, or is over. Returns (engine run id,
    the last look at it)."""
    run = start(inputs, session, env)
    end = time.monotonic() + wait_s
    while True:
        out = wait(run)
        prepared = review_id(out) and not (out.get('result') or {}).get('empty')  # an empty one is about to end
        if out['status'] != 'running' or prepared or time.monotonic() >= end:
            return run, out
        time.sleep(POLL)


def review(inputs: dict, session: str | None = None, env: dict | None = None, timeout: float = 3600) -> dict:
    """A whole review, waited for; one that runs past `timeout` is stopped."""
    run = start(inputs, session, env)
    end = time.monotonic() + timeout
    try:
        while True:
            out = wait(run, min(30, max(0, end - time.monotonic())))
            if out['status'] != 'running':
                return out
            if time.monotonic() >= end:
                stop(run)
                return wait(run) | {'error': f'the review took longer than {int(timeout / 60)} minutes and was stopped'}
    except Exception:  # nobody is left to follow it
        try:
            stop(run)
        except EngineError:
            pass
        raise
