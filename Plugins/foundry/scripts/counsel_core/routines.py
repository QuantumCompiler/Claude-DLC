"""Review routines: the store's installed ones in <data>/store/routines/, yours in <data>/routines/*.toml and the
project's own in <project>/.claude/foundry/routines/. The plugin ships none. When names meet, the project's win, then
yours, then the store's."""
import tomllib
from pathlib import Path

from . import paths, validate


def _files() -> dict:
    found = {}
    for d in (paths.local_dir('store') / 'routines', paths.local_dir('routines'), paths.project_dir('routines')):
        if d is not None and d.is_dir():
            for f in d.glob('*.toml'):
                found[f.stem] = f
    return found


def names() -> list:
    """`default` first (when there is one), then yours, most recently changed first, then the store's installed
    ones by name."""
    local_dir = paths.local_dir('routines')
    local = sorted(local_dir.glob('*.toml'), key=lambda f: f.stat().st_mtime, reverse=True) if local_dir.is_dir() else []
    files = _files()
    pdir = paths.project_dir('routines')
    mine = sorted(pdir.glob('*.toml'), key=lambda f: f.stem) if pdir is not None else []
    out = ['default'] if 'default' in files else []
    out += [f.stem for f in mine if f.stem != 'default']
    out += [f.stem for f in local if f.stem != 'default' and f.stem not in out]
    store_dir = paths.local_dir('store') / 'routines'
    taken = set(out)
    out += sorted(f.stem for f in store_dir.glob('*.toml') if f.stem not in taken) if store_dir.is_dir() else []
    return out


def source(name: str) -> str | None:
    """Where the routine in use under this name comes from: project, local or store."""
    f = _files().get(name)
    if f is None:
        return None
    if f.parent == paths.project_dir('routines'):
        return 'project'
    if f.parent == paths.local_dir('routines'):
        return 'local'
    return 'store'


def load(name: str) -> dict:
    from . import renames
    files = _files()
    f = files.get(renames.follow('routine', name, files.__contains__))
    if f is None:
        known = names()
        raise ValueError(f"no routine named {name!r}; " + (f"known: {', '.join(known)}" if known else
                         'none is installed yet: install the default routine from the Store (/foundry:create store)'))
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
        # Folders and files every review with this routine reads, like a team's spec; full paths on this computer.
        'attach': raw.get('attach', []),
        'path': str(f),
    }
    problems = validate.routine_raw(raw)
    if problems:
        raise ValueError(f'{f.name}: {problems[0]}')
    return r
