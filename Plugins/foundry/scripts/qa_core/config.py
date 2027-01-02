"""`<project>/.claude/foundry/qa.toml`, read from the user's working copy and never from the commit under test:
it names commands that run."""
from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import QaError

HIDDEN = '…'  # stands for a value that is not shown: it may be a secret
# what a launch argument has to look like to be a name and not a value
ARG_NAME = re.compile(r'--?[A-Za-z][A-Za-z0-9_.-]*')


def split_args(args) -> list:
    """Each launch argument as `(shown, value)`: `-Name` is a name, `--name=value` a name and a value, anything else a
    value alone. `value` is None where the argument has none."""
    out = []
    for arg in args:
        name, equals, value = arg.partition('=')
        if ARG_NAME.fullmatch(name):
            out.append((name + equals, value if equals else None))
        else:
            out.append(('', arg))
    return out


def shown_args(args) -> list:
    """The launch arguments with their names only."""
    return [shown + ('' if value is None else HIDDEN) for shown, value in split_args(args)]


def without_values(text: str, args, env: dict | None) -> str:
    """`text` with every launch value in it hidden. A value under 4 characters is left: it would hit ordinary words."""
    values = [value for _, value in split_args(args) if value is not None] + list((env or {}).values())
    for value in sorted(values, key=len, reverse=True):
        if len(value) >= 4:
            text = text.replace(value, HIDDEN)
    return text


@dataclass
class Config:
    scheme: str | None = None
    bundle_id: str | None = None
    project: str | None = None
    workspace: str | None = None
    configuration: str = 'Debug'
    device: str | None = None
    runtime: str | None = None
    commands: list = field(default_factory=list)
    app: str | None = None
    build_env: dict = field(default_factory=dict)
    launch_args: list = field(default_factory=list)
    launch_env: dict = field(default_factory=dict)
    build_seconds: float = 1800
    load_wait_seconds: float = 900
    wait_seconds: float = 10
    test_seconds: float = 180  # for each saved test of `tests run all`
    test_data: str | None = None  # what the test setup is, for an app that uses the network
    max_usd: float = 5
    max_steps: int = 25
    sweep: bool = True  # revisit the screens on other sizes and appearances
    allow_taps: list = field(default_factory=list)  # buttons, by their whole label, tapped though they look like buying
    allow_questions: dict = field(default_factory=dict)  # the tester only: allowed label -> the one question it answers
    tests_folder: str = 'qa-tests'  # where `tests save` puts the saved tests in the project
    tests_in_build: bool = False  # the build's QA step also runs the saved tests (read by Orchestra)


def _flag(key, value):
    if not isinstance(value, bool):
        raise QaError(f'qa.toml: `{key}` must be true or false')
    return value


def _text(key, value):
    if not isinstance(value, str) or not value:
        raise QaError(f'qa.toml: `{key}` must be a non-empty string')
    return value


def _relative(key, value):
    path = Path(_text(key, value))
    if path.is_absolute() or '..' in path.parts:
        raise QaError(f'qa.toml: `{key}` must be a path inside the project')
    return value


def _app(key, value):
    # inside the clone, or inside the build output, which `{derived}/` names
    _relative(key, _text(key, value).removeprefix('{derived}/'))
    return value


def _strings(key, value):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise QaError(f'qa.toml: `{key}` must be a list of strings')
    return value


def _commands(key, value):
    if not isinstance(value, list) or not all(isinstance(c, list) and c and all(isinstance(a, str) for a in c)
                                              for c in value):
        raise QaError(f'qa.toml: `{key}` must be a list of commands, each a list of strings')
    return value


def _env(key, value):
    if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
        raise QaError(f'qa.toml: `{key}` must be a table of strings')
    return value


def _home_env(key, value):
    # a leading ~ is the user's real home, so a tool cache can be named although the build has a home of its own
    return {k: os.path.expanduser(v) if v == '~' or v.startswith('~/') else v for k, v in _env(key, value).items()}


def _number(key, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise QaError(f'qa.toml: `{key}` must be a number above 0')
    return value


def _count(key, value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise QaError(f'qa.toml: `{key}` must be a whole number above 0')
    return value


# table -> key -> (field of Config, check)
KEYS = {
    '': {'scheme': ('scheme', _text), 'bundle_id': ('bundle_id', _text), 'project': ('project', _relative),
         'workspace': ('workspace', _relative), 'configuration': ('configuration', _text), 'sweep': ('sweep', _flag)},
    'simulator': {'device': ('device', _text), 'runtime': ('runtime', _text)},
    'build': {'commands': ('commands', _commands), 'app': ('app', _app), 'env': ('build_env', _home_env)},
    'launch': {'args': ('launch_args', _strings), 'env': ('launch_env', _env), 'test_data': ('test_data', _text)},
    'taps': {'allow': ('allow_taps', _strings), 'questions': ('allow_questions', _env)},
    'tests': {'folder': ('tests_folder', _relative), 'in_build': ('tests_in_build', _flag)},
    'limits': {k: (k, _number) for k in ('build_seconds', 'load_wait_seconds', 'wait_seconds', 'test_seconds',
                                        'max_usd')}
              | {'max_steps': ('max_steps', _count)},
}


def load(project_dir, file=None) -> Config:
    """The project's QA settings; the defaults when it has none. A file named by hand must exist."""
    path = Path(file) if file else Path(project_dir) / '.claude' / 'foundry' / 'qa.toml'
    cfg = Config()
    if not file and not path.exists():
        return cfg
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise QaError(f'{path} could not be read: {e}') from None
    for name, value in data.items():
        if name in KEYS and name:
            if not isinstance(value, dict):
                raise QaError(f'qa.toml: `{name}` must be a table')
            for key, v in value.items():
                _set(cfg, name, key, v)
        else:
            _set(cfg, '', name, value)
    if cfg.commands and not cfg.app:
        raise QaError('qa.toml: `build.app` is required with `build.commands`')
    if cfg.project and cfg.workspace:
        raise QaError('qa.toml: name `project` or `workspace`, not both')
    return cfg


def _set(cfg: Config, table: str, key: str, value) -> None:
    full = f'{table}.{key}' if table else key
    if key not in KEYS[table]:
        raise QaError(f'qa.toml: unknown key `{full}`')
    attr, check = KEYS[table][key]
    setattr(cfg, attr, check(full, value))
