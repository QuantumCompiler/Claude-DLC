"""The review skills: the store's installed ones in <data>/store/skills/, yours in <data>/skills/ and the project's own
in <project>/.claude/foundry/skills/. The plugin ships none. When names meet, the project's win, then yours (the
Store marks its one shadowed)."""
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
        'local': source == 'local',
        'source': source,
    }


def skill_dirs() -> list:
    """(folder, source), lowest precedence first: each one overrides the ones before it."""
    out = [(paths.local_dir('store') / 'skills', 'store'), (paths.local_dir('skills'), 'local')]
    mine = paths.project_dir('skills')
    return out + [(mine, 'project')] if mine is not None else out


def skills() -> dict:
    """Every installed review skill, yours replacing a store one of the same name. There is no on/off: a
    skill runs when a routine names it, or names "all"; an old `enabled:` line in a file is ignored."""
    out = {}
    for d, source in skill_dirs():
        if d.is_dir():
            for f in sorted(d.glob('*.md')):
                s = _read(f, source)
                out[s['name']] = s
    return out


def pool(routine: dict) -> list:
    """The skills a routine may use: every installed one for "all", else the named ones."""
    known = skills()
    if routine['skills'] == 'all':
        return list(known.values())
    missing = [n for n in routine['skills'] if n not in known]
    if missing:
        raise ValueError(f"routine {routine['name']!r} names review skills that aren't installed: {', '.join(missing)}; "
                         "install them from the Store (/foundry:create store), or edit the routine")
    return [known[n] for n in routine['skills']]
