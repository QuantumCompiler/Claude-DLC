"""Old names of renamed routines and skills, so what was saved under an old name still finds the new one:
a past review's Run again, `--routine <old>`, a skill picked by hand last time. Kept in <data>/renamed.json
as {"routine": {"old": "new"}, "skill": {...}}. An old name is only followed when nothing has that name now.

A renamed built-in is copied to yours under the new name and hidden under its own: "hidden" maps the
built-in's name to the name of yours that took its place, {"routine": {"default": "standard"}, ...}.
Deleting that one brings the built-in back."""
import json

from . import paths


def _file():
    return paths.data_dir() / 'renamed.json'


def _read() -> dict:
    try:
        d = json.loads(_file().read_text())
    except (OSError, ValueError):
        d = {}
    hidden = d.get('hidden') or {}
    return {'routine': dict(d.get('routine') or {}), 'skill': dict(d.get('skill') or {}),
            'hidden': {k: dict(hidden.get(k) or {}) for k in ('routine', 'skill')}}


def load() -> dict:
    d = _read()
    return {k: d[k] for k in ('routine', 'skill')}


def hidden(kind: str) -> dict:
    """{built-in name: the name of yours in its place} for the built-ins renamed away."""
    return _read()['hidden'][kind]


def _write(d: dict):
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.tmp')
    tmp.write_text(json.dumps(d, indent=2, sort_keys=True) + '\n')
    tmp.replace(f)


def hide(kind: str, builtin: str, new: str):
    d = _read()
    d['hidden'][kind][builtin] = new
    _write(d)


def unhide(kind: str, builtin: str):
    d = _read()
    d['hidden'][kind].pop(builtin, None)
    _write(d)


def record(kind: str, old: str, new: str):
    d = _read()
    for b, v in list(d['hidden'][kind].items()):  # a built-in hidden behind `old` is now behind `new`
        if v == old:
            d['hidden'][kind][b] = new
    m = d[kind]
    for k, v in list(m.items()):  # a → old becomes a → new, so chains stay one step
        if v == old:
            m[k] = new
    m[old] = new
    m.pop(new, None)  # the new name is real now; never send it elsewhere
    d['hidden'][kind].pop(new, None)  # renamed back to a built-in's name: that built-in is no longer hidden
    _write(d)


def follow(kind: str, name: str, exists) -> str:
    """name, or what it was renamed to when nothing has that name now."""
    if not name or exists(name):
        return name
    return load()[kind].get(name, name)
