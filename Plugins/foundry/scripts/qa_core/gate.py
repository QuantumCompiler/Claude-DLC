"""Orchestra's resource gate and model registry, asked through its command line. The gate only ever makes a run
stricter: without it, the runner still waits for room by itself."""
from __future__ import annotations

import json
import subprocess
import sys
from contextlib import contextmanager

from counsel_core import engine

from . import QaError, proc

FAMILY = 'sonnet'


def _engine(args: list, project=None, timeout: float = 60) -> dict | None:
    """Orchestra's JSON answer; None when it is absent or does not know the command."""
    try:
        script, data = engine.find()
    except engine.EngineError:
        return None
    where = ['--project', str(project)] if project else []
    try:
        done = proc.run([sys.executable, script, '--data', data, *where, *args], timeout=timeout)
        out = json.loads(done.stdout)
    except (OSError, ValueError):
        return None
    return out if isinstance(out, dict) else None


def model_id(project=None) -> str:
    """The id Orchestra's registry gives the family, else the family's alias."""
    try:
        out = _engine(['model-for', '--agent', 'foundry:qa', '--model', FAMILY], project)
    except subprocess.SubprocessError:
        out = None
    found = (out or {}).get('model')
    return found if isinstance(found, str) and found else FAMILY


@contextmanager
def slot(owner: str, pid: int, wait_seconds: float, project=None):
    """Holds a simulator slot of Orchestra's gate while inside. Yields what was done, for the report."""
    try:
        out = _engine(['slot', 'acquire', '--class', 'simulator', '--owner', owner, '--pid', str(pid),
                       '--wait', str(wait_seconds)], project, timeout=wait_seconds + 60)
    except subprocess.TimeoutExpired:
        raise QaError('Orchestra\'s resource gate: it did not answer') from None
    lease = (out or {}).get('lease')
    if out is not None and not lease and out.get('off') is not True:
        raise QaError(f'Orchestra\'s resource gate: {out.get("reason") or out.get("error") or "refused"}')
    try:
        yield ('a slot was held' if lease else 'off' if out is not None
               else 'not asked: no Orchestra, or one without `slot`')
    finally:
        if lease:
            try:
                _engine(['slot', 'release', '--id', str(lease)], project)
            except subprocess.SubprocessError:
                pass  # the slot is freed when this process ends
