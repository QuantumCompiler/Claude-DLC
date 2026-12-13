"""The review skills: built-in ones in review-skills/, yours in <data>/skills/ and the store's in <data>/store/skills/.
When names meet, yours win over a built-in, and a built-in over a store skill (the store marks that one shadowed)."""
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


def _read(f: Path, source: str) -> dict:
    meta = frontmatter(f.read_text())
    return {
        'name': meta.get('name', f.stem),
        'path': str(f),
        'applies': meta.get('applies', ''),
        'enabled': meta.get('enabled', 'true').lower() != 'false',
        'local': source == 'local',
        'source': source,
    }


def skill_dirs() -> list:
    """(folder, source), lowest precedence first: each one overrides the ones before it."""
    return [(paths.local_dir('store') / 'skills', 'store'), (paths.builtin_skills_dir(), 'builtin'),
            (paths.local_dir('skills'), 'local')]


def skills(apply_off: bool = True) -> dict:
    """Every review skill, a local one replacing a built-in of the same name. `enabled` is its file's own
    switch and, with apply_off, the skills_off setting; `file_enabled` is the file's switch alone."""
    from . import renames
    out, hide = {}, renames.hidden('skill')
    for d, source in skill_dirs():
        if d.is_dir():
            for f in sorted(d.glob('*.md')):
                if source == 'builtin' and f.stem in hide:  # renamed away: yours under the new name stands in
                    continue
                s = _read(f, source)
                s['file_enabled'] = s['enabled']
                out[s['name']] = s
    if apply_off:
        from . import settings
        off = set(settings.load()['skills_off'])
        for s in out.values():
            s['enabled'] = s['file_enabled'] and s['name'] not in off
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
