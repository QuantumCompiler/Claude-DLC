"""The replay file of a ticket: what a good run did and expected, to be run again with no model. It is kept in Foundry's
data folder, never in the project.

A good run is one that went to its end with no failed criterion and at least one that can be saved. Only a criterion
that passed, with no step by position, is saved; every other one is named in `left_out`, so a replay cannot pass it.
Any other run leaves an earlier file as it is."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from pathlib import Path

from . import record, source, verdict

FORMAT, VERSION = 'foundry-qa-replay', 1
KEYS = ('id', 'text', 'go', 'start', 'action', 'screen', 'expect')  # what `observe.criterion` needs to do it again
BY_POSITION = 'a step can only be done by position'


def digest(value) -> str:
    """The SHA-256 of a JSON value, however it was laid out."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(text.encode('utf-8', 'surrogatepass')).hexdigest()


def _ticket_key(root: Path, ticket: Path) -> str:
    """The number of a ticket of the project's queue, else a name made from where the file is. The same in every
    worktree of the project."""
    ticket = ticket.resolve()
    inside = ticket.relative_to(root) if ticket.is_relative_to(root) else ticket
    if inside.parent.as_posix() in ('docs/queue/tickets', 'tickets') and re.fullmatch(r'[0-9]+', inside.stem):
        return str(int(inside.stem))
    stem = re.sub(r'[^A-Za-z0-9_-]', '-', inside.stem)[:40]
    return f'{stem}-{digest(inside.as_posix())[:12]}'


def file_for(root, ticket) -> Path:
    """Where the replay file of this project's ticket is. `ticket` is the ticket's file."""
    root = Path(root).resolve()
    project = digest(str(source.common_dir(root)))[:16]
    return record.qa_dir() / 'replays' / project / f'{_ticket_key(root, Path(ticket))}.json'


def _by_position(plan) -> bool:
    for name in ('go', 'action'):
        steps = (plan or {}).get(name)
        if isinstance(steps, list) and any(isinstance(s, dict) and 'tap_at' in s for s in steps):
            return True
    return False


def _write(file: Path, data: dict) -> None:
    """A file only you can read, whole or not at all."""
    record.private_dir(file.parent.parent)
    record.private_dir(file.parent)
    temporary = file.with_name(f'{file.name}.{secrets.token_hex(4)}.tmp')
    try:
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        os.replace(temporary, file)
    finally:
        temporary.unlink(missing_ok=True)


def save(result: dict, root, ticket, words: list, bundle: str | None, planned: dict, ran: dict) -> dict:
    """Writes the replay file of a run when it is a good one. `planned` and `ran` are the plans by criterion id: as the
    planner wrote them, and as they were run. Returns `{file, saved, left_out, why}`; `file` is None when nothing was
    written, and `why` then says why."""
    saved, left_out = [], []
    for entry in result['criteria']:
        plan = ran.get(entry['id'])
        if _by_position(plan) or _by_position(planned.get(entry['id'])):
            why = BY_POSITION
        elif entry['verdict'] != verdict.PASS:
            why = f'its verdict was {entry["verdict"]}'
        elif not plan:
            why = 'there is no plan of it to run again'
        else:
            saved.append({k: plan[k] for k in KEYS if k in plan} | {'id': entry['id'], 'text': entry['text']})
            continue
        left_out.append({'id': entry['id'], 'text': entry['text'], 'reason': why})

    out = {'file': None, 'saved': [], 'left_out': [{k: e[k] for k in ('id', 'reason')} for e in left_out],
           'why': None}
    if result['reason']:
        out['why'] = 'the run did not go to its end'
    elif any(entry['verdict'] == verdict.FAIL for entry in result['criteria']):
        out['why'] = 'a criterion failed'
    elif not saved:
        out['why'] = 'no criterion can be saved'
    elif not bundle:
        out['why'] = 'the app is not known'
    if out['why']:
        return out

    data = {'format': FORMAT, 'version': VERSION, 'bundle_id': bundle, 'commit': result['commit'],
            'criteria_sha256': digest(words), 'criteria': saved, 'left_out': left_out}
    data['sha256'] = digest(data)  # of all the rest: a file that was changed or damaged does not match
    file = file_for(root, ticket)
    _write(file, data)
    return out | {'file': str(file), 'saved': [e['id'] for e in saved]}
