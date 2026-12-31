"""Which changed files no reviewer read, so that no review reads as complete when it was not.

A file is read when a skill that was run was given it in plan.json and that reviewer finished (it wrote its findings
file). The hunter says why it left files out (plan.json's `left_out`), but code never trusts the plan to be complete:
any other changed file is unread too. Standard library only."""
from __future__ import annotations

import json
import re
from pathlib import Path

NOBODY = 'the hunter gave it to no reviewer'
NO_REASON = 'the hunter left it out and gave no reason'
WHY_MAX = 200       # characters of a reason shown
FOLD_OVER = 10      # a posted list longer than this is folded


def _json(f: Path):
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError, RecursionError):
        return None


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _paths(entry) -> list:
    """The file paths of one plan entry, as change.json writes them."""
    files = entry.get('files') if isinstance(entry, dict) else None
    return [p.removeprefix('./') for p in _list(files) if isinstance(p, str)]


def _finished(run_dir: Path, skill: str) -> bool:
    if '/' in skill or skill.startswith('.'):
        return False
    data = _json(run_dir / 'findings' / f'{skill}.json')
    return isinstance(data.get('findings') if isinstance(data, dict) else data, list)


def compute(run_dir) -> list | None:
    """[{"path", "why"}] for every changed file no reviewer read, in change.json's order; None when the run has no
    change or plan to tell from."""
    run_dir = Path(run_dir)
    change, plan = _json(run_dir / 'change.json'), _json(run_dir / 'plan.json')
    if not isinstance(change, dict) or not isinstance(plan, dict):
        return None
    job = _json(run_dir / 'pack.json')  # the engine's runs: only a skill of the pool is run
    pool = {p['name'] for p in _list(job.get('pool'))} if isinstance(job, dict) else None
    given: dict = {}
    for entry in _list(plan.get('run')):
        skill = entry.get('skill') if isinstance(entry, dict) else None
        if isinstance(skill, str) and (pool is None or skill in pool):
            for p in _paths(entry):
                given.setdefault(p, {})[skill] = True
    left: dict = {}
    for entry in _list(plan.get('left_out')):
        why = entry.get('why') if isinstance(entry, dict) else None
        why = why.strip() if isinstance(why, str) else ''
        for p in _paths(entry):
            left.setdefault(p, why or NO_REASON)
    finished: dict = {}
    out = []
    for f in _list(change.get('files')):
        path = f['path']
        skills = list(given.get(path, ()))
        for s in skills:
            if s not in finished:
                finished[s] = _finished(run_dir, s)
        if any(finished[s] for s in skills):
            continue
        if skills:
            why = ('the reviewer given it did not finish' if len(skills) == 1
                   else 'none of the reviewers given it finished') + f" ({', '.join(skills)})"
        else:
            why = left.get(path, NOBODY)
        out.append({'path': path, 'why': why})
    return out


def of(run_dir) -> list:
    """The unread files of a checked review: as the check recorded them, else worked out now for a review from
    before it did. [] for a review that is not checked yet or has nothing to tell from."""
    run_dir = Path(run_dir)
    found = _json(run_dir / 'findings.json')
    if not isinstance(found, dict):
        return []
    if isinstance(found.get('unread'), list):
        return [x for x in found['unread'] if isinstance(x, dict) and isinstance(x.get('path'), str)]
    if not (run_dir / 'findings').is_dir():
        return []
    return compute(run_dir) or []


def total(run_dir) -> int:
    change = _json(Path(run_dir) / 'change.json')
    return len(_list(change.get('files'))) if isinstance(change, dict) else 0


def headline(n: int, of_all: int) -> str:
    return (f"{n} of {of_all} changed file{'' if of_all == 1 else 's'} "
            f"{'was' if n == 1 else 'were'} not read by any reviewer")


def _visible(text: str) -> str:
    """Line breaks, control and direction characters written out, so a name can't change what is around it."""
    return ''.join(c if c.isprintable() else c.encode('unicode_escape').decode() for c in text)


def code(text: str) -> str:
    """A file name as a Markdown code span, whatever it holds."""
    shown = _visible(text)
    fence = '`' * (max((len(t) for t in re.findall(r'`+', shown)), default=0) + 1)
    pad = ' ' if shown.startswith(('`', ' ')) or shown.endswith(('`', ' ')) else ''
    return f'{fence}{pad}{shown}{pad}{fence}'


def plain(text: str) -> str:
    """A reason (the hunter's words) as text that makes no markup, link or mention."""
    text = _visible(' '.join(text.split()))
    if len(text) > WHY_MAX:
        text = text[:WHY_MAX].rstrip() + '…'
    return re.sub(r'([\\`*_\[\]<>#|~!&])', r'\\\1', text).replace('@', '@\u200b')


def _names(unread: list, budget: int | None) -> str:
    """The names under their reasons; past `budget` characters, the rest are counted."""
    groups: dict = {}
    for x in unread:
        groups.setdefault(str(x.get('why') or NOBODY), []).append(x['path'])
    out, used, shown = [], 0, 0
    for why, names in groups.items():
        head = f'\n**{plain(why)}** ({len(names)}):\n\n'
        for name in names:
            line = f'{head}- {code(name)}\n'
            if budget is not None and used + len(line) > budget:
                rest = len(unread) - shown
                out.append(f"\n_{rest} more file name{' is' if rest == 1 else 's are'} not shown: the list is too "
                           'long for this comment._\n')
                return ''.join(out).strip('\n')
            out.append(line)
            used += len(line)
            shown += 1
            head = ''
    return ''.join(out).strip('\n')


def section(unread: list, of_all: int, fold: bool = False, budget: int | None = None) -> str:
    """The Markdown that says what was not read; '' when everything was. fold: a long list is folded (a PR/MR
    comment). budget: the most characters it may take; the count is always there, even past it."""
    if not unread:
        return ''
    n = len(unread)
    lead = f"**{headline(n, of_all)}.** This review says nothing about {'it' if n == 1 else 'them'}."
    body = _names(unread, None if budget is None else budget - len(lead) - 200)
    if fold and n > FOLD_OVER:
        body = f'<details>\n<summary>{n} file names</summary>\n\n{body}\n\n</details>'
    return f'{lead}\n\n{body}'
