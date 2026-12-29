"""The desktop app's servers list, <project>/.claude/launch.json, written from the plugins' app declarations.

Orchestra's two entries (Hub and Orchestra), then one per registered plugin whose app says how to preview it:

    "app": {..., "preview": {"run": ["scripts/page_server.py", "--preview", "{port}"], "port": 47822,
                             "needs": "{project}/some/file"}}

run[0] is a script inside that plugin; {port}, {project} and {data} (the plugin's data folder) are filled in; with
"needs", the entry is written only where that file exists. Entries Orchestra writes carry "managedBy": "orchestra".
Every other entry is the person's own and is kept, even under the same name, unless `adopt` says to take it over.
The file is never written through a link or over a tracked file, and git is told to ignore it. Standard library only.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from . import hub, packs

OWNER = 'orchestra'
HUB_PORT, OWN_PORT = 47820, 47821
RESERVED = {47823, 47830, 47831, 47832}  # Foundry's own app; the lasting addresses: Orchestra, Atelier, Compass


class ServersError(Exception):
    pass


def _entry(name: str, script: Path, args: list[str], port: int) -> dict:
    return {'name': name, 'runtimeExecutable': 'python3', 'runtimeArgs': [str(script), *args], 'port': port,
            'managedBy': OWNER}


def _declared(app: dict, project: Path) -> tuple[Path, list[str], int] | str | None:
    """(script, args with {port} left in, port) of the app's preview; why not, as text; None: not for this project."""
    preview = app.get('preview')
    if not isinstance(preview, dict):
        return 'declares no preview'
    run, port = preview.get('run'), preview.get('port')
    if not (isinstance(run, list) and run and all(isinstance(a, str) for a in run)
            and type(port) is int and 1024 <= port < 65536):
        return 'has a preview that cannot be read'
    script = (app['root'] / run[0]).resolve()
    if not script.is_relative_to(app['root']) or not script.is_file():
        return 'has a preview whose script is not in the plugin'

    def fill(text: str) -> str:
        return text.replace('{project}', str(project)).replace('{data}', str(app['data']))
    needs = preview.get('needs')
    if isinstance(needs, str) and not Path(fill(needs)).is_file():
        return None
    return script, [fill(a) for a in run[1:]], port


def _free(port: int, taken: set[int]) -> int:
    while port in taken:
        port += 1
    return port


def wanted(project: Path, data: Path, taken: set[int], names: set[str]) -> tuple[list[dict], list[str]]:
    """The entries Orchestra would write (none under one of `names`, or on a `taken` port), and what it left out."""
    script = packs.PLUGIN_ROOT / 'scripts' / 'page_server.py'
    own = ['--data', str(data), '--project', str(project), '--preview', '{port}']
    found = [('Hub', script, [*own, '--plugins'], HUB_PORT), ('Orchestra', script, own, OWN_PORT)]
    notes = []
    for app in hub.apps():
        if app.get('page'):  # Orchestra draws it: there is nothing of its own to preview
            continue
        got = _declared(app, project)
        if isinstance(got, str):
            notes.append(f"{app['title']} {got}.")
        elif got:
            title = app['title']
            if title in {f[0] for f in found}:
                title = f"{title} ({app['id']})"
            found.append((title, *got))
    out, used = [], set(taken) | RESERVED
    for name, run, args, port in found:
        if name in names:
            notes.append(f'{name}: kept your own entry of that name.')
            continue
        port = _free(port, used)
        used.add(port)
        out.append(_entry(name, run, [str(port) if a == '{port}' else a for a in args], port))
    return out, notes


def _git(folder: Path, *args: str) -> subprocess.CompletedProcess | None:
    # a checkout's own config must not make these two questions run anything
    argv = ['git', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null', '-C', str(folder), *args]
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None


def _ignore(project: Path) -> str:
    """Keeps .claude/launch.json out of git through .git/info/exclude, when nothing ignores it yet."""
    inside = _git(project, 'rev-parse', '--show-prefix', '--git-path', 'info/exclude')
    if inside is None or inside.returncode:
        return ''
    ignored = _git(project, 'check-ignore', '-q', '.claude/launch.json')
    if ignored is None or ignored.returncode == 0:
        return ''
    prefix, exclude = (inside.stdout.split('\n') + ['', ''])[:2]
    path = Path(exclude) if os.path.isabs(exclude) else project / exclude
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text() if path.is_file() else ''
        with open(path, 'a') as f:
            f.write(('' if not old or old.endswith('\n') else '\n') + f'/{prefix}.claude/launch.json\n')
    except OSError as exc:
        return f'Could not add it to git\'s exclude file: {exc}.'
    return 'Added it to .git/info/exclude.'


def _read(path: Path) -> dict:
    try:
        text = path.read_text()
    except FileNotFoundError:
        return {'version': '0.0.1', 'configurations': []}
    except (OSError, UnicodeDecodeError) as exc:
        raise ServersError(f'{path} cannot be read: {exc}') from None
    try:
        value = json.loads(text)
        if not isinstance(value, dict) or not isinstance(value.get('configurations', []), list):
            raise ValueError('not a servers list')
    except ValueError as exc:
        raise ServersError(f'{path} is not a servers list, so it is left as it is: {exc}') from None
    return value


def _ours(entry) -> bool:
    return isinstance(entry, dict) and entry.get('managedBy') == OWNER


def write(project: Path, data: Path, adopt: bool = False, refresh: bool = False) -> dict:
    """Writes the list. `adopt`: also replace hand-made entries that carry one of our names. `refresh`: only bring a
    list Orchestra already has entries in up to date. Returns {path, changed, entries, kept, notes}."""
    project = project.resolve()
    folder = project / '.claude'
    path = folder / 'launch.json'
    result = {'path': str(path), 'changed': False, 'entries': [], 'kept': [], 'notes': []}
    if folder.is_symlink() or path.is_symlink():
        raise ServersError(f'{path} goes through a link, so it is not written.')
    old = _read(path)
    entries = old.get('configurations', [])
    if refresh and not any(map(_ours, entries)):
        return result
    tracked = _git(project, 'ls-files', '--error-unmatch', '.claude/launch.json')
    if tracked is not None and tracked.returncode == 0:
        raise ServersError(f'{path} is tracked by git, so it is not written: the entries hold this computer\'s paths.')
    kept = [e for e in entries if not _ours(e)]
    names = {e.get('name') for e in kept if isinstance(e, dict)}
    if adopt:  # only the names we are about to write
        ours = {e['name'] for e in wanted(project, data, set(), set())[0]}
        kept = [e for e in kept if not (isinstance(e, dict) and e.get('name') in ours)]
        names = {e.get('name') for e in kept if isinstance(e, dict)}
    ports = {e['port'] for e in kept if isinstance(e, dict) and type(e.get('port')) is int}
    ours, notes = wanted(project, data, ports, names)
    new = {**old, 'version': old.get('version', '0.0.1'), 'configurations': [*ours, *kept]}
    result.update(entries=[e['name'] for e in ours], kept=[str(e.get('name')) for e in kept if isinstance(e, dict)],
                  notes=notes)
    if new != old:
        folder.mkdir(exist_ok=True)
        temp = folder / f'launch.json.{os.getpid()}'
        temp.write_text(json.dumps(new, indent=2) + '\n')
        os.replace(temp, path)
        result['changed'] = True
    ignored = _ignore(project)
    if ignored:
        result['notes'].append(ignored)
    return result
