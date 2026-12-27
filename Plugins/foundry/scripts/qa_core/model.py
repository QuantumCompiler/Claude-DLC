"""The one place a model is called: Claude Code headless with no tools at all, under a dollar limit, and the run's
budget. An answer is data: nothing here acts on it."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from decimal import Decimal, InvalidOperation
from typing import NamedTuple

from . import proc

MAX_OUTPUT_TOKENS = 8000  # bounds how far the last request can pass the limit
RESERVE = Decimal('0.50')


class Answer(NamedTuple):
    text: str | None
    cost: Decimal | None  # None: not known
    error: str | None


def _env() -> dict:
    """Without the session this runs in: its settings and keys are not this call's."""
    env = {k: v for k, v in proc.tool_env().items()
           if not k.startswith(('CLAUDE', 'ANTHROPIC')) or k == 'CLAUDE_CONFIG_DIR'}
    return env | {'CLAUDE_CODE_MAX_OUTPUT_TOKENS': str(MAX_OUTPUT_TOKENS)}


def _result(out: str) -> dict | None:
    """The last `result` line of a stream-json answer."""
    for line in reversed(out.splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get('type') == 'result':
            return data
    return None


def _cost(value) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        cost = Decimal(str(value))
    except InvalidOperation:
        return None
    return cost if cost.is_finite() and cost >= 0 else None


def call(system: str, content: list, limit: Decimal, *, model: str, binary=None, timeout: float = 300) -> Answer:
    """One question, one answer. Only Stopped is raised."""
    binary = os.environ.get('FOUNDRY_QA_CLAUDE_BIN') or binary or shutil.which('claude')
    if not binary:
        return Answer(None, None, 'Claude Code (`claude`) was not found')
    argv = [binary, '-p', '--model', model, '--effort', 'low', '--tools', '', '--setting-sources', '',
            '--strict-mcp-config', '--no-session-persistence', '--system-prompt', system,
            '--max-budget-usd', str(limit), '--input-format', 'stream-json', '--output-format', 'stream-json',
            '--verbose']
    message = json.dumps({'type': 'user', 'message': {'role': 'user', 'content': content}}) + '\n'
    try:
        with tempfile.TemporaryDirectory() as empty:
            done = proc.run(argv, input=message, cwd=empty, env=_env(), timeout=timeout)
    except subprocess.TimeoutExpired:
        return Answer(None, None, 'the model did not answer in time')
    except OSError as e:
        return Answer(None, None, f'Claude Code could not be run: {e}')
    result = _result(done.stdout)
    if result is None:
        return Answer(None, None, f'the model gave no result: {done.stderr.strip()[-300:]}')
    cost, text = _cost(result.get('total_cost_usd')), result.get('result')
    if result.get('subtype') == 'error_max_budget_usd':
        return Answer(None, cost, 'the call reached its limit')
    if result.get('is_error') or done.returncode:
        return Answer(None, cost, f'the model call failed: {str(text or result.get("subtype"))[:300]}')
    if not isinstance(text, str) or not text.strip():
        return Answer(None, cost, 'the model answered nothing')
    return Answer(text, cost, None)


def answer_json(text) -> dict | list | None:
    """The first JSON value in an answer, fenced or not; None when there is none."""
    if not isinstance(text, str):
        return None
    starts = [i for i in (text.find('{'), text.find('[')) if i >= 0]
    if not starts:
        return None
    try:
        return json.JSONDecoder().raw_decode(text, min(starts))[0]
    except (ValueError, RecursionError):
        return None


class Budget:
    """The run's cap. A call starts only when what is left, less the reserve, covers the call's own limit."""

    def __init__(self, cap: Decimal, reserve: Decimal = RESERVE):
        self.cap, self.reserve = Decimal(cap), Decimal(reserve)
        self.spent, self.calls = Decimal(0), []
        self.unknown = self.refused = False

    def spend(self, stage: str, limit: Decimal, call) -> Answer | None:
        """`call(limit)`, or None when it may not start. Calls run one at a time."""
        if self.unknown or self.cap - self.reserve - self.spent < limit:
            self.refused = True
            return None
        try:
            answer = call(limit)
        except BaseException:
            self._record(stage, limit, None, 'the call was cut short')
            raise
        self._record(stage, limit, answer.cost, answer.error)
        return answer

    def _record(self, stage, limit, cost, error) -> None:
        # an unknown cost is never free: it counts as the limit and no later call starts
        self.spent += limit if cost is None else cost
        self.unknown = self.unknown or cost is None
        self.calls.append({'stage': stage, 'limit': limit, 'cost': cost,
                           'over': None if cost is None else max(Decimal(0), cost - limit), 'error': error})

    def summary(self) -> dict:
        def number(value):
            return None if value is None else round(float(value), 4)

        return {'cap': number(self.cap), 'reserve': number(self.reserve), 'spent': number(self.spent),
                'calls': [c | {k: number(c[k]) for k in ('limit', 'cost', 'over')} for c in self.calls],
                'unknown_cost': self.unknown, 'stopped_at_cap': self.refused}
