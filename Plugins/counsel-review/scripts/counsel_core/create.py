"""New review skills and routines from a draft, as /counsel-review:create builds them.

A draft is {"skills": [<new skill>...], "routine": <new routine> | null}. Nothing is written until
every part of it checks out, and nothing already there is ever replaced.
"""
import json

from . import LEVELS, catalog, paths, routines, validate

NAME = validate.NAME
SKILL_TEXT = ('name', 'title', 'applies', 'summary')
LEVEL_WORD = {'critical': 'Critical', 'medium': 'Medium', 'low': 'Low'}


def _text(v) -> bool:
    return isinstance(v, str) and v.strip() != ''


def _texts(v) -> bool:
    return isinstance(v, list) and len(v) > 0 and all(_text(x) for x in v)


def _skill_problems(s, taken: set) -> list:
    if not isinstance(s, dict):
        return ['each new skill must be an object']
    name = s.get('name', '')
    where = f'skill {name!r}'
    out = []
    if not (isinstance(name, str) and NAME.match(name)):
        out.append(f'{where}: a name is letters, digits and dashes, starting with a letter or digit, such as api-contracts')
    elif validate.clash(name, taken):
        out.append(f"{where}: a review skill named {validate.clash(name, taken)} already exists; pick another name")
    out += [f'{where}: {k} is missing' for k in SKILL_TEXT[1:] if not _text(s.get(k))]
    if isinstance(s.get('applies'), str) and '\n' in s['applies']:
        out.append(f'{where}: applies must be one line')
    if not _texts(s.get('investigate')):
        out.append(f'{where}: investigate needs at least one step')
    levels = s.get('levels')
    if not (isinstance(levels, dict) and all(_text(levels.get(k)) for k in LEVELS)):
        out.append(f'{where}: levels needs critical, medium and low')
    if 'not_a_finding' in s and not (isinstance(s['not_a_finding'], list) and all(_text(x) for x in s['not_a_finding'])):
        out.append(f'{where}: not_a_finding must be a list of lines')
    ex = s.get('example')
    if not (isinstance(ex, dict) and ex.get('level') in LEVELS and _text(ex.get('title')) and _text(ex.get('blurb'))):
        out.append(f'{where}: example needs a finding with level (critical, medium or low), title and blurb')
    return out


def _routine_problems(r, known_skills: set) -> list:
    if not isinstance(r, dict):
        return ['the routine must be an object']
    name = r.get('name', '')
    where = f'routine {name!r}'
    out = []
    if not (isinstance(name, str) and NAME.match(name)):
        out.append(f'{where}: a name is letters, digits and dashes, starting with a letter or digit, such as api-release')
    elif validate.clash(name, routines.names()):
        out.append(f"{where}: a routine named {validate.clash(name, routines.names())} already exists; pick another name")
    skills = r.get('skills')
    if skills != 'all':
        if not (isinstance(skills, list) and skills and all(isinstance(x, str) for x in skills)):
            out.append(f'{where}: skills must be "all" or a list of skill names')
        else:
            unknown = [x for x in skills if x not in known_skills]
            if unknown:
                out.append(f"{where}: no review skill named {', '.join(unknown)} (existing or in this draft)")
    if not isinstance(r.get('hunter'), bool):
        out.append(f'{where}: hunter must be true or false')
    if r.get('min_level') not in LEVELS:
        out.append(f"{where}: min_level must be one of {', '.join(LEVELS)}")
    for k in ('title', 'notes'):
        if k in r and not isinstance(r[k], str):
            out.append(f'{where}: {k} must be text')
    return out


def check(draft) -> list:
    """Every problem with the draft, in words the person can act on; [] when it can be saved."""
    if not isinstance(draft, dict):
        return ['the draft must be an object with skills and routine']
    new = draft.get('skills') or []
    rout = draft.get('routine')
    if not isinstance(new, list):
        return ['skills must be a list']
    if not new and rout is None:
        return ['the draft has no skill and no routine']
    existing = set(catalog.skills())
    out, names = [], set()
    for s in new:
        out += _skill_problems(s, existing | names)
        if isinstance(s, dict) and isinstance(s.get('name'), str):
            names.add(s['name'])
    if rout is not None:
        out += _routine_problems(rout, existing | names)
    return out


def skill_markdown(s: dict) -> str:
    """A review skill file in the store skills' shape."""
    lines = ['---', f"name: {s['name']}", f"applies: {s['applies'].strip()}", '---',
             f"# {s['title'].strip()}", '', s['summary'].strip(), '', '## Investigate', '']
    lines += [f'- {x.strip()}' for x in s['investigate']]
    lines += ['', '## Levels', '']
    lines += [f"- **{LEVEL_WORD[k]}**: {s['levels'][k].strip()}" for k in LEVELS]
    lines += ['', '## Not a finding', '']
    lines += [f'- {x.strip()}' for x in s.get('not_a_finding') or ['Anything another review skill owns better.']]
    lines += ['', '## Example', '', '```json', json.dumps(s['example'], indent=2, ensure_ascii=False), '```', '']
    return '\n'.join(lines)


def routine_toml(r: dict) -> str:
    skills = '"all"' if r['skills'] == 'all' else json.dumps(r['skills'])
    lines = [f"name = {json.dumps(r.get('title') or r['name'])}", f'skills = {skills}',
             f"hunter = {'true' if r['hunter'] else 'false'}", f"min-level = {json.dumps(r['min_level'])}"]
    if r.get('notes'):
        lines.append(f"notes = {json.dumps(r['notes'])}")
    if r.get('attach'):
        lines.append(f"attach = {json.dumps(r['attach'])}")
    return '\n'.join(lines) + '\n'


def save(draft) -> dict:
    """Writes the draft's skills and routine, all or nothing; raises ValueError with every problem."""
    problems = check(draft)
    if problems:
        raise ValueError('; '.join(problems))
    files = [(paths.local_dir('skills') / f"{s['name']}.md", skill_markdown(s)) for s in draft.get('skills') or []]
    for f, text in files:  # a skill made here is always one the store would take as it is
        bad = validate.skill_file(text)
        if bad:
            raise ValueError(f'skill {f.stem!r}: ' + '; '.join(bad))
    if draft.get('routine') is not None:
        r = draft['routine']
        files.append((paths.local_dir('routines') / f"{r['name']}.toml", routine_toml(r)))
    for f, _ in files:
        if f.exists():
            raise ValueError(f'{f} already exists')
    written = []
    try:
        for f, text in files:
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open('x') as fh:  # never replaces a file that appeared meanwhile
                fh.write(text)
            written.append(f)
    except Exception:
        for f in written:
            f.unlink(missing_ok=True)
        raise
    return {'written': [str(f) for f in written]}


def show_skill(name: str) -> dict:
    s = catalog.skills().get(name)
    if s is None:
        raise ValueError(f'no review skill named {name!r}')
    from pathlib import Path
    return {'name': name, 'local': s['local'], 'source': s['source'], 'text': Path(s['path']).read_text()}
