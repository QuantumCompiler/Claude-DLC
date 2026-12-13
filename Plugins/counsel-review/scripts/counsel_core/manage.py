"""Editing and deleting review skills and routines, from Routines & Skills.

Where the one in use comes from decides what editing and deleting mean:
- yours (<data>/skills, <data>/routines): edited in place; deleted by moving it to <data>/trash/.
- built-in (the plugin's own): never changed. Editing saves your version under the same name, which is used
  instead of the built-in; deleting your version brings the built-in back. A built-in itself can't be deleted.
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


def _builtin(kind: str, name: str) -> Path:
    d = paths.builtin_skills_dir() if kind == 'skill' else paths.builtin_routines_dir()
    return d / f"{name}{'.md' if kind == 'skill' else '.toml'}"


def _yours(kind: str, name: str) -> Path:
    return paths.local_dir('skills' if kind == 'skill' else 'routines') / f"{name}{'.md' if kind == 'skill' else '.toml'}"


def _store_file(kind: str, name: str) -> Path:
    return store.install_dir(kind) / f"{name}{store.KINDS[kind]['ext']}"


def where(kind: str, name: str) -> dict:
    """What can be done to the one in use under this name: {source, path, sha, overrides_builtin,
    can_edit, can_delete, delete_means}."""
    if kind == 'skill':
        s = catalog.skills(apply_off=False).get(name)
        if s is None:
            raise ValueError(f'no review skill named {name!r}')
        f, source = Path(s['path']), s['source']
    else:
        source = routines.source(name)
        if source is None:
            raise ValueError(f"no routine named {name!r}")
        f = routines._files()[name]
    from . import renames
    over = source == 'local' and _builtin(kind, name).exists()
    stands_in = next((b for b, v in renames.hidden(kind).items() if v == name), None) if source == 'local' else None
    means = {'local': 'restores the built-in' if over else
             f'moves it to the trash folder and brings back the built-in {stands_in}' if stands_in else 'moves it to the trash folder',
             'store': 'removes it, as the Store does', 'builtin': None}[source]
    return {'kind': kind, 'name': name, 'source': source, 'path': str(f), 'sha': _sha(f), 'text': f.read_text(),
            'overrides_builtin': over, 'stands_in_for': stands_in, 'can_edit': True, 'can_delete': source != 'builtin', 'delete_means': means}


def _target(kind: str, name: str, sha: str | None) -> tuple:
    """(file to write, its source, the current text or None) for saving, refusing a stale sha."""
    w = where(kind, name)
    if sha is not None and sha != w['sha']:
        raise ValueError('it changed since you opened it (another tab, or an edit by hand); reload to see it, then edit again')
    if w['source'] == 'builtin':
        return _yours(kind, name), 'builtin', w['text']
    return Path(w['path']), w['source'], w['text']


def save_skill(name: str, text: str, sha: str | None = None, new_name: str | None = None) -> dict:
    """Saves a skill's whole file. A built-in becomes your version under the same name. With new_name, it is
    renamed first (see rename), once the text is known to pass its checks."""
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
                               'notes': r.get('notes') or ''})
    for k, v in (keep or {}).items():
        out += f'{k} = {json.dumps(v)}\n'
    return out


def _check_routine_form(form: dict):
    problems = []
    skills = form.get('skills')
    if skills != 'all':
        if not (isinstance(skills, list) and skills and all(isinstance(s, str) for s in skills)):
            problems.append('pick at least one skill, or every skill that is on')
        else:
            unknown = [s for s in skills if s not in catalog.skills(apply_off=False)]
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


def delete(kind: str, name: str, sha: str | None = None, force: bool = False) -> dict:
    """Deletes the one in use under this name: yours to the trash (the built-in comes back if there is one),
    a store one through the store. Refused for built-ins, for a skill a routine still names (unless force),
    and for the routine Settings uses by default."""
    w = where(kind, name)
    if sha is not None and sha != w['sha']:
        raise ValueError('it changed since you opened it; reload to see it first')
    if w['source'] == 'builtin':
        raise ValueError(f"{name} is built in and can’t be deleted" + ('; turn it off with its switch in Routines & Skills instead' if kind == 'skill' else ''))
    if kind == 'routine' and not w['overrides_builtin'] and not w['stands_in_for']:
        from . import settings
        if settings.load()['routine'] == name:
            raise ValueError(f'{name} is the default routine; pick another as the default in Routines & Skills first')
    if kind == 'skill' and not w['overrides_builtin'] and not w['stands_in_for'] and not force:
        users = _routines_naming(name)
        if users:
            raise ValueError(f"{', '.join(users)} {'uses' if len(users) == 1 else 'use'} it; take it out of "
                             f"{'that routine' if len(users) == 1 else 'those routines'} first, or delete it anyway")
    if w['stands_in_for']:
        # Renamed back first (everything that uses it follows), then yours under the built-in's name goes.
        b = w['stands_in_for']
        rename(kind, name, b, sha=w['sha'])
        moved = _trash(_yours(kind, b))
        return {'deleted': f'{kind}/{name}', 'how': f'the built-in {b} is back, and everything that used {name} uses it',
                'trash': str(moved)}
    if w['source'] == 'store':
        out = store.remove(kind, name, force=True)
        return {'deleted': f'{kind}/{name}', 'how': 'removed from the store installs', 'removed': out['removed']}
    moved = _trash(Path(w['path']))
    return {'deleted': f'{kind}/{name}', 'how': 'the built-in is used again' if w['overrides_builtin'] else 'moved to the trash folder',
            'trash': str(moved)}



# ---------------------------------------------------------------------------------------------------------------
# Renaming. Everything that uses the name follows it: the routines that name a skill (yours and the store's
# installed ones), Settings' default routine and its skills that are off, and, through renames.json, past
# reviews (Run again) and anything still typed with the old name. Built-ins keep their names.

def _routine_files() -> list:
    out = []
    for d in (paths.local_dir('routines'), store.install_dir('routine')):
        if d.is_dir():
            out += sorted(d.glob('*.toml'))
    return out


def _with_skill_renamed(text: str, old: str, new: str) -> str | None:
    """The routine's text with `old` replaced by `new` in its skills list, or None when it doesn't name it."""
    import re
    import tomllib
    skills = tomllib.loads(text).get('skills')
    if not (isinstance(skills, list) and old in skills):
        return None
    line = 'skills = ' + json.dumps([new if s == old else s for s in skills]) + '\n'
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
    if tomllib.loads(out).get('skills') != [new if s == old else s for s in skills]:
        raise ValueError(f'could not rewrite the skills list in a routine that names {old}; change it by hand first')
    return out


def rename(kind: str, name: str, new: str, sha: str | None = None) -> dict:
    """Renames one, and points everything that used the old name at the new one, all or nothing. A store one
    becomes yours (the Store no longer updates it). A built-in (or your version of one) is saved as yours under
    the new name and the built-in is hidden; deleting yours, or renaming it back, brings the built-in back."""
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
    hid = renames.hidden(kind)
    back = hid.get(new) == name  # renaming the stand-in back to the built-in's own name
    ext = '.md' if kind == 'skill' else '.toml'
    every = set(catalog.skills(apply_off=False) if kind == 'skill' else routines._files())
    for d in (_builtin(kind, 'x').parent, store.install_dir(kind)):  # hidden built-ins and shadowed store ones too
        if d.is_dir():
            every |= {f.stem for f in d.glob('*' + ext)}
    every.discard(name)
    if back:
        every.discard(new)
    hit = validate.clash(new, every)
    if hit:
        b = validate.clash(new, hid)
        why = f' (a built-in, renamed to {hid[b]})' if b and not back else ''
        raise ValueError(f'{hit} is already the name of a {label}{why}; pick another' if hit == new else
                         f'{hit} is already the name of a {label}{why}, and names that differ only in capitals would be the same file; pick another')
    from_builtin = w['source'] == 'builtin' or w['overrides_builtin']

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
    if kind == 'skill' and name in s['skills_off']:
        sets['skills_off'] = ', '.join(new if n == name else n for n in s['skills_off'])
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
        if w['source'] != 'builtin' and not case_only:  # the plugin's own file is never touched; it is hidden instead
            old_f.unlink()
        if from_builtin:
            renames.hide(kind, name, new)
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
        if w['source'] != 'builtin' and not old_f.exists():
            _atomic(old_f, w['text'])
        if lk != lk_before:
            store._save_lock(lk_before)
        raise
    out = where(kind, new)
    return out | {'renamed': True, 'from': name, 'routines_updated': users, 'settings_updated': sorted(sets),
                  'left_store': w['source'] == 'store', 'hid_builtin': name if from_builtin else None,
                  'restored_builtin': new if back else None}
