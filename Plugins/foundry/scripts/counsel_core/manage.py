"""Editing and deleting review skills and routines, from Routines & Skills.

Where the one in use comes from decides what editing and deleting mean:
- yours (<data>/skills, <data>/routines): edited in place; deleted by moving it to <data>/trash/.
- store (<data>/store/...): edited in place, keeping its store keys (the Store then shows it as edited and
  asks before an update replaces your edits); deleted with the store's own remove.

Every save passes the same checks as Create and the store, and is refused if the file changed since it was
opened (`sha`), so two tabs can't overwrite each other."""
import json
import os
import shutil
import time
from pathlib import Path

from . import LEVELS, catalog, paths, routines, store, validate


def _sha(f: Path) -> str:
    return store.sha256(f.read_bytes())


def _atomic(f: Path, text: str):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.tmp')
    tmp.write_text(text)
    tmp.replace(f)


def _trash(f: Path) -> Path:
    """Moves a file into <data>/trash/<time>/, never deleting it outright."""
    d = paths.local_dir('trash') / time.strftime('%Y%m%d-%H%M%S')
    d.mkdir(parents=True, exist_ok=True)
    target = d / f.name
    shutil.move(str(f), str(target))
    return target


def _routines_naming(skill: str, but: str | None = None) -> list:
    out = []
    for n in routines.names():
        if n == but:
            continue
        try:
            r = routines.load(n)
        except ValueError:
            continue
        if isinstance(r['skills'], list) and skill in r['skills']:
            out.append(n)
    return out


def _yours(kind: str, name: str) -> Path:
    return paths.local_dir('skills' if kind == 'skill' else 'routines') / f"{name}{'.md' if kind == 'skill' else '.toml'}"


def _store_file(kind: str, name: str) -> Path:
    return store.install_dir(kind) / f"{name}{store.KINDS[kind]['ext']}"


def where(kind: str, name: str) -> dict:
    """What can be done to the one in use under this name: {source, path, sha, text, delete_means}."""
    if kind == 'skill':
        s = catalog.skills().get(name)
        if s is None:
            raise ValueError(f'no review skill named {name!r}')
        f, source = Path(s['path']), s['source']
    else:
        source = routines.source(name)
        if source is None:
            raise ValueError(f"no routine named {name!r}")
        f = routines._files()[name]
    means = {'local': 'moves it to the trash folder', 'store': 'removes it, as the Store does (install it again any time)',
             'project': 'is a file in the project: change it there'}[source]
    used_by = [r.stem for r in _routine_files() if _with_skills(r.read_text(), name, list) is not None] if kind == 'skill' else []
    return {'kind': kind, 'name': name, 'source': source, 'path': str(f), 'sha': _sha(f), 'text': f.read_text(),
            'delete_means': means, 'used_by': used_by}


def _target(kind: str, name: str, sha: str | None) -> tuple:
    """(file to write, its source, the current text) for saving, refusing a stale sha."""
    w = where(kind, name)
    if w['source'] == 'project':
        raise ValueError(f"{name} is the project's own (.claude/foundry): change the file there, in the project")
    if sha is not None and sha != w['sha']:
        raise ValueError('it changed since you opened it (another tab, or an edit by hand); reload to see it, then edit again')
    return Path(w['path']), w['source'], w['text']


def save_skill(name: str, text: str, sha: str | None = None, new_name: str | None = None) -> dict:
    """Saves a skill's whole file. With new_name, it is renamed first (see rename), once the text is known to pass its checks."""
    if new_name and new_name != name:
        text = '\n'.join(f'name: {new_name}' if ln.split(':', 1)[0].strip() == 'name' and i < 40 else ln
                          for i, ln in enumerate(text.replace('\r\n', '\n').split('\n')))
        bad = validate.skill_file(text if text.endswith('\n') else text + '\n')
        if bad:
            raise ValueError('; '.join(bad))
        moved = rename('skill', name, new_name, sha)
        sha, name = moved['sha'], new_name
    else:
        moved = {}
    f, source, old = _target('skill', name, sha)
    text = text.replace('\r\n', '\n')
    if not text.endswith('\n'):
        text += '\n'
    problems = validate.skill_file(text)
    meta = catalog.frontmatter(text)
    if meta.get('name') and meta['name'] != name:
        problems.append(f"its name ({meta['name']}) must stay {name}; to use another name, make a new skill")
    if source == 'store':
        problems += [f'store key {p}' for p in validate.store_meta(store.KINDS['skill']['meta'](text))]
    if problems:
        raise ValueError('; '.join(problems))
    _atomic(f, text)
    return where('skill', name) | {'saved': str(f), 'was': source,
                                   'routines_updated': moved.get('routines_updated', []), 'from': moved.get('from')}


def routine_text(r: dict, keep: dict | None = None) -> str:
    """A routine file from the form's values, with a store routine's keys kept."""
    from . import create
    out = create.routine_toml({'name': r.get('title') or r['name'], 'title': r.get('title') or r['name'],
                               'skills': r['skills'], 'hunter': r['hunter'], 'min_level': r['min_level'],
                               'notes': r.get('notes') or '', 'attach': r.get('attach') or []})
    for k, v in (keep or {}).items():
        out += f'{k} = {json.dumps(v)}\n'
    return out


def _check_routine_form(form: dict):
    problems = []
    skills = form.get('skills')
    if skills != 'all':
        if not (isinstance(skills, list) and skills and all(isinstance(s, str) for s in skills)):
            problems.append('pick at least one skill, or every installed skill')
        else:
            unknown = [s for s in skills if s not in catalog.skills()]
            if unknown:
                problems.append(f"no review skill named {', '.join(unknown)}")
    if not isinstance(form.get('hunter'), bool):
        problems.append('hunter must be true or false')
    if form.get('min_level') not in LEVELS:
        problems.append(f"the minimum level must be one of {', '.join(LEVELS)}")
    if not isinstance(form.get('title', ''), str) or '\n' in str(form.get('title', '')):
        problems.append('the title must be one line of text')
    if not isinstance(form.get('notes', ''), str):
        problems.append('the notes must be text')
    if problems:
        raise ValueError('; '.join(problems))
    from . import attach
    form['attach'] = [a['path'] for a in attach.items(form.get('attach') or [])]


def new_routine(name: str, form: dict) -> dict:
    """Makes a routine of yours from the form (title, skills, hunter, min_level, notes, attach); never replaces one."""
    if not validate.NAME.match(name or ''):
        raise ValueError('give it a name: letters, digits and dashes, starting with a letter or digit, such as UI-checks')
    every = set(routines._files())
    d = store.install_dir('routine')
    if d.is_dir():
        every |= {f.stem for f in d.glob('*.toml')}
    hit = validate.clash(name, every)
    if hit:
        raise ValueError(f'{hit} is already the name of a routine; pick another' if hit == name else
                         f'{hit} is already the name of a routine, and names that differ only in capitals would be the same file; pick another')
    _check_routine_form(form)
    text = routine_text(dict(form, name=name))
    bad = validate.routine_file(text)
    if bad:
        raise ValueError('; '.join(bad))
    f = _yours('routine', name)
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        with f.open('x') as fh:  # never replaces a file that appeared meanwhile
            fh.write(text)
    except FileExistsError:
        raise ValueError(f'{name} is already the name of a routine; pick another')
    return where('routine', name) | {'saved': str(f)}


def save_routine(name: str, form: dict, sha: str | None = None, new_name: str | None = None) -> dict:
    """Saves a routine from the form: title, skills ("all" or names), hunter, min_level, notes. With new_name,
    it is renamed first (see rename)."""
    if new_name and new_name != name:
        _check_routine_form(form)
        moved = rename('routine', name, new_name, sha)
        sha, name = moved['sha'], new_name
    else:
        moved = {}
    f, source, old = _target('routine', name, sha)
    _check_routine_form(form)
    keep = None
    if source == 'store':
        import tomllib
        raw = tomllib.loads(old)
        keep = {k: raw[k] for k in ('version', 'author', 'min-plugin') if k in raw}
    text = routine_text(dict(form, name=name), keep)
    bad = validate.routine_file(text)
    if bad:
        raise ValueError('; '.join(bad))
    _atomic(f, text)
    return where('routine', name) | {'saved': str(f), 'was': source, 'from': moved.get('from'),
                                     'settings_updated': moved.get('settings_updated', [])}


def delete(kind: str, name: str, sha: str | None = None) -> dict:
    """Deletes the one in use under this name: yours to the trash, a store one through the store. A skill is
    first taken out of every routine that names it (yours and the store's),
    all or nothing; refused only when it is a routine's one skill. The default routine can't be deleted."""
    from . import settings
    w = where(kind, name)
    if w['source'] == 'project':
        raise ValueError(f"{name} is the project's own (.claude/foundry): delete the file there, in the project")
    if sha is not None and sha != w['sha']:
        raise ValueError('it changed since you opened it; reload to see it first')
    if kind == 'routine' and settings.load()['routine'] == name:
        raise ValueError(f'{name} is the default routine; pick another as the default in Routines & Skills first')
    writes, alone = [], []
    if kind == 'skill':
        for f in _routine_files():
            t = _with_skills(f.read_text(), name, lambda skills: [x for x in skills if x != name])
            if t is None:
                continue
            import tomllib
            if not tomllib.loads(t).get('skills'):
                alone.append(f.stem)
            writes.append((f, t))
    if alone:
        raise ValueError(f"{name} is the only skill {', '.join(alone)} {'runs' if len(alone) == 1 else 'run'}; give "
                         f"{'it' if len(alone) == 1 else 'them'} another skill, or delete {'that routine' if len(alone) == 1 else 'those routines'}, first")
    keep = {f: f.read_text() for f, _ in writes}
    try:
        for f, t in writes:
            _atomic(f, t)
        if w['source'] == 'store':
            gone = store.remove(kind, name, force=True)['removed']
            moved = None
        else:
            moved, gone = _trash(Path(w['path'])), [f'{kind}/{name}']
    except Exception:
        for f, t in keep.items():
            _atomic(f, t)
        raise
    users = [f.stem for f, _ in writes]
    how = 'removed from the store installs' if moved is None else 'moved to the trash folder'
    if users:
        how += f"; taken out of {', '.join(users)}"
    return {'deleted': f'{kind}/{name}', 'how': how, 'removed': gone, 'trash': str(moved) if moved else None,
            'taken_out_of': users}


# ---------------------------------------------------------------------------------------------------------------
# Renaming. Everything that uses the name follows it: the routines that name a skill (yours and the store's
# installed ones), Settings' default routine and its skills that are off, and, through renames.json, past
# reviews (Run again) and anything still typed with the old name.

def _routine_files() -> list:
    out = []
    for d in (paths.local_dir('routines'), store.install_dir('routine')):
        if d.is_dir():
            out += sorted(d.glob('*.toml'))
    return out


def _with_skill_renamed(text: str, old: str, new: str) -> str | None:
    """The routine's text with `old` replaced by `new` in its skills list, or None when it doesn't name it."""
    return _with_skills(text, old, lambda skills: [new if s == old else s for s in skills])


def _with_skills(text: str, name: str, change) -> str | None:
    """The routine's text with its skills list replaced by change(list), or None when it doesn't name `name`."""
    import re
    import tomllib
    skills = tomllib.loads(text).get('skills')
    if not (isinstance(skills, list) and name in skills):
        return None
    return _set_skills(text, change(skills), name)


def _set_skills(text: str, want: list, name: str = '') -> str:
    """The routine's text with its skills list replaced by `want`, every other line kept as it is."""
    import re
    import tomllib
    line = 'skills = ' + json.dumps(want) + '\n'
    lines, done, skip = [], False, False
    for ln in text.splitlines(True):
        if skip:  # the rest of a list that spans lines
            if ']' in ln:
                skip = False
            continue
        if not done and re.match(r'\s*skills\s*=', ln):
            done = True
            if '[' in ln and ']' not in ln:
                skip = True
            lines.append(line)
            continue
        lines.append(ln)
    out = ''.join(lines)
    if tomllib.loads(out).get('skills') != want:
        raise ValueError(f'could not rewrite the skills list in a routine{" that names " + name if name else ""}; change it by hand first')
    return out


# ---------------------------------------------------------------------------------------------------------------
# Several skills at once, from the Review skills list.

def _routine_skills(routine: str):
    import tomllib
    w = where('routine', routine)
    return w, tomllib.loads(w['text']).get('skills')


def add_to_routine(routine: str, names: list) -> dict:
    """Adds the skills to a routine's list (ones it has already are left as they are)."""
    w, skills = _routine_skills(routine)
    if skills == 'all':
        raise ValueError(f'{routine} already runs every installed skill')
    known = catalog.skills()
    missing = [n for n in names if n not in known]
    if missing:
        raise ValueError(f"no review skill named {', '.join(missing)}")
    added = [n for n in dict.fromkeys(names) if n not in skills]
    if added:
        _atomic(Path(w['path']), _set_skills(w['text'], skills + added))
    return {'routine': routine, 'added': added, 'had': [n for n in names if n in skills]}


def take_out_of_routine(routine: str, names: list) -> dict:
    """Takes the skills out of a routine's list; refused if that would leave it none."""
    w, skills = _routine_skills(routine)
    if skills == 'all':
        raise ValueError(f'{routine} runs every installed skill; edit it to pick its skills first')
    left = [s for s in skills if s not in names]
    if not left:
        raise ValueError(f'that would leave {routine} with no skill; keep at least one, or delete the routine')
    gone = [s for s in skills if s in names]
    if gone:
        _atomic(Path(w['path']), _set_skills(w['text'], left))
    return {'routine': routine, 'taken_out': gone}


def delete_skills(names: list) -> dict:
    """Deletes each skill as Delete does (taken out of its routines first), after checking that no routine
    would be left with none of its skills."""
    import tomllib
    names = list(dict.fromkeys(names))
    for n in names:
        where('skill', n)  # raises, naming it, when there is no such skill
    alone = []
    for f in _routine_files():
        skills = tomllib.loads(f.read_text()).get('skills')
        if isinstance(skills, list) and skills and all(s in names for s in skills):
            alone.append(f.stem)
    if alone:
        raise ValueError(f"that would leave {', '.join(alone)} with no skill; keep one of {'its' if len(alone) == 1 else 'their'} "
                         f"skills, or delete {'that routine' if len(alone) == 1 else 'those routines'}, first")
    done, taken = [], set()
    for n in names:
        try:
            out = delete('skill', n)
        except ValueError as e:
            raise ValueError((f"deleted {', '.join(done)}; " if done else '') + f'{n}: {e}')
        done.append(n)
        taken |= set(out['taken_out_of'])
    return {'deleted': done, 'taken_out_of': sorted(taken)}


def rename(kind: str, name: str, new: str, sha: str | None = None) -> dict:
    """Renames one, and points everything that used the old name at the new one, all or nothing. A store one
    becomes yours (the Store no longer updates it)."""
    import tomllib
    from . import renames, settings
    w = where(kind, name)
    if sha is not None and sha != w['sha']:
        raise ValueError('it changed since you opened it; reload to see it first')
    if new == name:
        return w | {'renamed': False}
    if not validate.NAME.match(new or ''):
        raise ValueError('a name is letters, digits and dashes, starting with a letter or digit, such as UI-checks')
    label = 'review skill' if kind == 'skill' else 'routine'
    ext = '.md' if kind == 'skill' else '.toml'
    every = set(catalog.skills() if kind == 'skill' else routines._files())
    d = store.install_dir(kind)  # store ones shadowed by yours too
    if d.is_dir():
        every |= {f.stem for f in d.glob('*' + ext)}
    every.discard(name)
    hit = validate.clash(new, every)
    if hit:
        raise ValueError(f'{hit} is already the name of a {label}; pick another' if hit == new else
                         f'{hit} is already the name of a {label}, and names that differ only in capitals would be the same file; pick another')

    old_f = Path(w['path'])
    new_f = _yours(kind, new)
    if kind == 'skill':
        lines, fence = [], 0
        for ln in w['text'].splitlines(True):
            if ln.strip() == '---':
                fence += 1
            elif fence == 1 and ln.split(':', 1)[0].strip() == 'name':
                ln = f'name: {new}\n'
            elif fence == 1 and w['source'] == 'store' and ln.split(':', 1)[0].strip() in ('version', 'author', 'min-plugin'):
                continue
            lines.append(ln)
        text = ''.join(lines)
        problems = validate.skill_file(text)
    else:
        import re
        text = ''.join((f'name = {json.dumps(new)}\n' if re.match(r'\s*name\s*=\s*' + re.escape(json.dumps(name)) + r'\s*$', ln) else ln)
                       for ln in w['text'].splitlines(True)
                       if not (w['source'] == 'store' and re.match(r'\s*(version|author|min-plugin)\s*=', ln)))
        problems = validate.routine_file(text)
    if problems:
        raise ValueError(f'{name} doesn’t pass its checks, so it can’t be renamed until it’s fixed: ' + '; '.join(problems))

    # Everything to write, worked out before anything is written.
    writes = [(new_f, text)]
    users = []
    if kind == 'skill':
        for f in _routine_files():
            t = _with_skill_renamed(f.read_text(), name, new)
            if t is not None:
                writes.append((f, t))
                users.append(f.stem)
    s = settings.load()
    sets = {}
    if kind == 'routine' and s['routine'] == name:
        sets['routine'] = new
    lk = store.lock()
    lk_before = json.loads(json.dumps(lk))
    if w['source'] == 'store':
        k = store.key(kind, name)
        lk['items'].pop(k, None)
        for entry in lk['items'].values():
            if entry.get('with') == k:
                entry['with'] = None

    # Write, keeping every old text to put back if any step fails.
    sfile = paths.data_dir() / 'settings.toml'
    case_only = new_f.parent == old_f.parent and new.lower() == name.lower()
    keep = {f: (f.read_text() if f.exists() else None) for f, _ in writes if not (case_only and f == new_f)}
    for f in (sfile, renames._file()):
        keep[f] = f.read_text() if f.exists() else None
    try:
        for f, t in writes:
            if f == new_f and case_only:  # UI-Checks over ui-checks is the same file on macOS: rename it in place
                _atomic(old_f, t)
                os.replace(old_f, new_f)
            else:
                _atomic(f, t)
        if sets:
            settings.save(sets, [])
        if lk != lk_before:
            store._save_lock(lk)
        if not case_only:
            old_f.unlink()
        renames.record(kind, name, new)
    except Exception:
        if case_only:  # back to the old name and text (exists() can't tell the two apart on macOS)
            if new_f.name in os.listdir(new_f.parent):
                os.replace(new_f, old_f)
            _atomic(old_f, w['text'])
        for f, t in keep.items():
            if t is None:
                f.unlink(missing_ok=True)
            else:
                _atomic(f, t)
        if not old_f.exists():
            _atomic(old_f, w['text'])
        if lk != lk_before:
            store._save_lock(lk_before)
        raise
    out = where(kind, new)
    return out | {'renamed': True, 'from': name, 'routines_updated': users, 'settings_updated': sorted(sets),
                  'left_store': w['source'] == 'store'}
