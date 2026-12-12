"""Local defaults, from <data>/settings.toml over the built-in ones."""
import tomllib

from . import MODES, OUTPUTS, paths

DEFAULTS = {
    'mode': 'self',
    'routine': 'default',
    'output': 'session',
    'gitlab_hosts': [],
    'hunter_model': 'sonnet',
    'reviewer_model': 'inherit',
}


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
    return s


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
