"""The review skills: built-in ones in review-skills/, local ones in <data>/skills/ (a local one overrides a built-in of the same name)."""
from pathlib import Path

from . import paths


def frontmatter(text: str) -> dict:
    """`key: value` lines between the opening `---` fences; no YAML library."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        return {}
    meta = {}
    for line in lines[1:]:
        if line.strip() == '---':
            break
        if ':' in line:
            k, v = line.split(':', 1)
            meta[k.strip()] = v.strip()
    return meta


def _read(f: Path, local: bool) -> dict:
    meta = frontmatter(f.read_text())
    return {
        'name': meta.get('name', f.stem),
        'path': str(f),
        'applies': meta.get('applies', ''),
        'enabled': meta.get('enabled', 'true').lower() != 'false',
        'local': local,
    }


def skills() -> dict:
    out = {}
    for d, local in ((paths.builtin_skills_dir(), False), (paths.local_dir('skills'), True)):
        if d.is_dir():
            for f in sorted(d.glob('*.md')):
                s = _read(f, local)
                out[s['name']] = s
    return out


def pool(routine: dict) -> list:
    """The skills a routine may use: every enabled one for "all", else the named ones (enabled or not)."""
    known = skills()
    if routine['skills'] == 'all':
        return [s for s in known.values() if s['enabled']]
    missing = [n for n in routine['skills'] if n not in known]
    if missing:
        raise ValueError(f"routine {routine['name']!r} names unknown skills: {', '.join(missing)}")
    return [known[n] for n in routine['skills']]
