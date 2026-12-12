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
