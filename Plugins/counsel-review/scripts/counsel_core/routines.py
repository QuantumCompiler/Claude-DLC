"""Review routines: the built-in default and the local ones in <data>/routines/*.toml."""
import tomllib
from pathlib import Path

from . import LEVELS, paths


def _files() -> dict:
    found = {}
    for d in (paths.builtin_routines_dir(), paths.local_dir('routines')):
        if d.is_dir():
            for f in d.glob('*.toml'):
                found[f.stem] = f
    return found


def names() -> list:
    """`default` first, then local routines, most recently changed first."""
    local_dir = paths.local_dir('routines')
    local = sorted(local_dir.glob('*.toml'), key=lambda f: f.stat().st_mtime, reverse=True) if local_dir.is_dir() else []
    out = ['default']
    out += [f.stem for f in local if f.stem != 'default']
    return out


def load(name: str) -> dict:
    f = _files().get(name)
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
    if r['skills'] != 'all' and not (isinstance(r['skills'], list) and all(isinstance(s, str) for s in r['skills'])):
        raise ValueError(f'{f.name}: skills must be "all" or a list of skill names')
    if r['min_level'] not in LEVELS:
        raise ValueError(f"{f.name}: min-level must be one of {', '.join(LEVELS)}")
    if not isinstance(r['hunter'], bool):
        raise ValueError(f'{f.name}: hunter must be true or false')
    return r
