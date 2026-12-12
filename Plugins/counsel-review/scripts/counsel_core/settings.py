"""Local defaults, from <data>/settings.toml over the built-in ones."""
import json
import re
import tomllib

from . import MODES, OUTPUTS, paths

DEFAULTS = {
    'mode': 'self',
    'routine': 'default',
    'output': 'session',
    'gitlab_hosts': [],
    'hunter_model': 'sonnet',
    'reviewer_model': 'inherit',
    'skills_off': [],
}

# The Agent tool's model choices; inherit means the session's own model.
MODELS = ('inherit', 'haiku', 'sonnet', 'opus', 'fable')
# The settings the settings pane shows, in its order; skills_off is drawn as one switch per skill.
PANE_KEYS = ('mode', 'routine', 'output', 'hunter_model', 'reviewer_model', 'gitlab_hosts')
_HOST = re.compile(r'^[A-Za-z0-9.-]+(:[0-9]+)?$')


def load() -> dict:
    s = dict(DEFAULTS)
    f = paths.data_dir() / 'settings.toml'
    if f.exists():
        with f.open('rb') as fh:
            local = tomllib.load(fh)
        s.update({k.replace('-', '_'): v for k, v in local.items()})
    if s['mode'] not in MODES:
        raise ValueError(f"settings.toml: mode must be one of {', '.join(MODES)}, not {s['mode']!r}")
    if s['output'] not in OUTPUTS:
        raise ValueError(f"settings.toml: output must be one of {', '.join(OUTPUTS)}, not {s['output']!r}")
    if not isinstance(s['gitlab_hosts'], list):
        raise ValueError('settings.toml: gitlab_hosts must be a list of host names')
    for key in ('hunter_model', 'reviewer_model'):
        if s[key] not in MODELS:
            raise ValueError(f"settings.toml: {key} must be one of {', '.join(MODELS)}, not {s[key]!r}")
    if not isinstance(s['skills_off'], list) or not all(isinstance(n, str) for n in s['skills_off']):
        raise ValueError('settings.toml: skills_off must be a list of review skill names')
    return s


def _file():
    return paths.data_dir() / 'settings.toml'


def _set_keys() -> set:
    f = _file()
    if not f.exists():
        return set()
    with f.open('rb') as fh:
        return {k.replace('-', '_') for k in tomllib.load(fh)}


def _options(key: str) -> list | None:
    from . import routines
    if key == 'mode':
        return list(MODES)
    if key == 'output':
        return list(OUTPUTS)
    if key in ('hunter_model', 'reviewer_model'):
        return list(MODELS)
    if key == 'routine':
        return routines.names()
    return None


def describe() -> dict:
    """Every setting the pane shows, with its value, default, whether the file sets it and its choices; and each review skill."""
    from . import catalog
    s = load()
    set_keys = _set_keys()
    rows = []
    for key in PANE_KEYS:
        options = _options(key)
        rows.append({'key': key, 'kind': 'list' if options is None else 'choice', 'value': s[key],
                     'default': DEFAULTS[key], 'set': key in set_keys, 'options': options})
    skills = [{'name': k['name'], 'applies': k['applies'], 'local': k['local'],
               'file_enabled': k['file_enabled'], 'on': k['enabled']} for k in catalog.skills().values()]
    return {'file': str(_file()), 'settings': rows, 'skills': skills,
            'skills_off_set': 'skills_off' in set_keys}


def _parse(key: str, text: str):
    from . import catalog, routines
    if key not in DEFAULTS:
        raise ValueError(f'{key} is not a counsel-review setting')
    raw = text.strip()
    if isinstance(DEFAULTS[key], list):
        items = [part.strip() for part in raw.split(',') if part.strip()]
        if key == 'gitlab_hosts':
            bad = [h for h in items if not _HOST.match(h)]
            if bad:
                raise ValueError(f"gitlab_hosts takes host names such as git.example.com, not {', '.join(bad)}")
        if key == 'skills_off':
            known = catalog.skills(apply_off=False)
            unknown = [n for n in items if n not in known]
            if unknown:
                raise ValueError(f"skills_off names unknown review skills: {', '.join(unknown)}")
        return items
    if key == 'routine':
        routines.load(raw)  # raises, naming it, when there is no such routine
        return raw
    options = _options(key) or []
    if raw not in options:
        raise ValueError(f"{key} must be one of {', '.join(options)}, not {raw!r}")
    return raw


def save(values: dict, resets: list) -> dict:
    """Writes typed values to settings.toml and drops the reset keys, all or nothing; other lines are kept."""
    parsed = {key: _parse(key, text) for key, text in values.items()}
    for key in resets:
        if key not in DEFAULTS:
            raise ValueError(f'{key} is not a counsel-review setting')
    f = _file()
    lines = f.read_text().split('\n') if f.exists() else []
    if lines and lines[-1] == '':
        lines.pop()

    def key_of(line: str) -> str:
        return line.split('=', 1)[0].strip().replace('-', '_') if '=' in line and not line.lstrip().startswith('#') else ''

    gone = set(resets) | set(parsed)
    kept = [line for line in lines if key_of(line) not in gone or key_of(line) in parsed]
    out, written = [], set()
    for line in kept:
        k = key_of(line)
        if k in parsed:
            if k not in written:
                out.append(f'{k} = {json.dumps(parsed[k])}')
                written.add(k)
            continue
        out.append(line)
    out += [f'{k} = {json.dumps(v)}' for k, v in parsed.items() if k not in written]
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + '.tmp')
    tmp.write_text('\n'.join(out) + '\n' if out else '')
    tmp.replace(f)
    return describe()


def save_defaults(mode=None, routine=None, output=None) -> dict:
    """Writes the given defaults to settings.toml, changing only their own lines."""
    from . import routines
    new = {k: v for k, v in (('mode', mode), ('routine', routine), ('output', output)) if v is not None}
    if 'mode' in new and new['mode'] not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}, not {new['mode']!r}")
    if 'output' in new and new['output'] not in OUTPUTS:
        raise ValueError(f"output must be one of {', '.join(OUTPUTS)}, not {new['output']!r}")
    if 'routine' in new:
        routines.load(new['routine'])  # raises, naming it, when there is no such routine
    f = paths.data_dir() / 'settings.toml'
    lines = f.read_text().split('\n') if f.exists() else []
    if lines and lines[-1] == '':
        lines.pop()
    for key, value in new.items():
        text = f'{key} = "{value}"'
        at = [i for i, line in enumerate(lines) if line.split('=', 1)[0].strip() == key]
        if at:
            lines[at[0]] = text
        else:
            lines.append(text)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('\n'.join(lines) + '\n')
    return load()
