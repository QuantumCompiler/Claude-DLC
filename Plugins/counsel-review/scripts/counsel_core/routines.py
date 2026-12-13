"""Review routines: the built-in default, yours in <data>/routines/*.toml and the store's in <data>/store/routines/.
When names meet, yours win over a built-in, and a built-in over a store routine."""
import tomllib
from pathlib import Path

from . import paths, validate


def _files() -> dict:
    from . import renames
    found, hide, builtin = {}, renames.hidden('routine'), paths.builtin_routines_dir()
    for d in (paths.local_dir('store') / 'routines', builtin, paths.local_dir('routines')):
        if d.is_dir():
            for f in d.glob('*.toml'):
                if d == builtin and f.stem in hide:  # renamed away: yours under the new name stands in
                    continue
                found[f.stem] = f
    return found


def names() -> list:
    """`default` first, then yours, most recently changed first, then the store's installed ones by name."""
    local_dir = paths.local_dir('routines')
    local = sorted(local_dir.glob('*.toml'), key=lambda f: f.stat().st_mtime, reverse=True) if local_dir.is_dir() else []
    files = _files()
    out = ['default'] if 'default' in files else []
    out += [f.stem for f in local if f.stem != 'default']
    store_dir = paths.local_dir('store') / 'routines'
    taken = set(out) | {f.stem for f in paths.builtin_routines_dir().glob('*.toml') if f.stem in files}
    out += sorted(f.stem for f in store_dir.glob('*.toml') if f.stem not in taken) if store_dir.is_dir() else []
    return out


def source(name: str) -> str | None:
    """Where the routine in use under this name comes from: builtin, local or store."""
    f = _files().get(name)
    if f is None:
        return None
    if f.parent == paths.local_dir('routines'):
        return 'local'
    return 'store' if f.parent == paths.local_dir('store') / 'routines' else 'builtin'


def load(name: str) -> dict:
    from . import renames
    files = _files()
    f = files.get(renames.follow('routine', name, files.__contains__))
    if f is None:
        raise ValueError(f"no routine named {name!r}; known: {', '.join(names())}")
    return parse(f)


def parse(f: Path) -> dict:
    with f.open('rb') as fh:
        raw = tomllib.load(fh)
    r = {
        # A routine is named by its file: that is what --routine and every later lookup use.
        'name': f.stem,
        'title': raw.get('name', f.stem),
        'skills': raw.get('skills', 'all'),
        'hunter': raw.get('hunter', True),
        'min_level': raw.get('min-level', raw.get('min_level', 'low')),
        'notes': raw.get('notes', ''),
        'path': str(f),
    }
    problems = validate.routine_raw(raw)
    if problems:
        raise ValueError(f'{f.name}: {problems[0]}')
    return r
