"""Old names of renamed routines and skills, so what was saved under an old name still finds the new one:
a past review's Run again, `--routine <old>`, a skill picked by hand last time. Kept in <data>/renamed.json
as {"routine": {"old": "new"}, "skill": {...}}. An old name is only followed when nothing has that name now."""
import json

from . import paths


def _file():
    return paths.data_dir() / 'renamed.json'


def _read() -> dict:
    try:
        d = json.loads(_file().read_text())
    except (OSError, ValueError):
        d = {}
    return {'routine': dict(d.get('routine') or {}), 'skill': dict(d.get('skill') or {})}


def load() -> dict:
    return _read()


def _write(d: dict):
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.tmp')
    tmp.write_text(json.dumps(d, indent=2, sort_keys=True) + '\n')
    tmp.replace(f)


def record(kind: str, old: str, new: str):
    d = _read()
    m = d[kind]
    for k, v in list(m.items()):  # a → old becomes a → new, so chains stay one step
        if v == old:
            m[k] = new
    m[old] = new
    m.pop(new, None)  # the new name is real now; never send it elsewhere
    _write(d)


def follow(kind: str, name: str, exists) -> str:
    """name, or what it was renamed to when nothing has that name now."""
    if not name or exists(name):
        return name
    return load()[kind].get(name, name)
