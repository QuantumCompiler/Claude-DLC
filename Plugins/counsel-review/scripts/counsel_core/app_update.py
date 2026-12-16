"""Settings' Check for updates: the installed counsel-review plugin brought up to date, the way
`claude plugin marketplace update` and `claude plugin update` do it, and where the app's server should run
from afterwards. Standard library only."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

NAME = 'counsel-review'
ROOT = Path(__file__).resolve().parent.parent.parent  # the copy of the plugin this code runs from
UPDATED = re.compile(r'updated from (\S+?) to (\S+?)(?: |$)', re.M)
LATEST = re.compile(r'already at the latest version \((\S+?)\)')
FOLDER = re.compile(r'is read from its folder, (.+?): nothing to update')


def _config_dir() -> Path:
    return Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')


def installed() -> dict | None:
    """The installed plugin: {id, marketplace, path, version}, or None when counsel-review isn't installed."""
    f = _config_dir() / 'plugins' / 'installed_plugins.json'
    try:
        data = json.loads(f.read_text())
    except (OSError, ValueError):
        return None
    plugins = data.get('plugins', data) if isinstance(data, dict) else {}
    for key, entries in plugins.items():
        if key.split('@')[0] == NAME and isinstance(entries, list) and entries:
            e = entries[0]
            return {'id': key, 'marketplace': key.split('@', 1)[1] if '@' in key else '',
                    'path': e.get('installPath'), 'version': e.get('version')}
    return None


def version(root: Path = ROOT) -> str | None:
    try:
        return json.loads((root / '.claude-plugin' / 'plugin.json').read_text()).get('version')
    except (OSError, ValueError):
        return None


def _claude() -> str:
    for c in (shutil.which('claude'), str(Path.home() / '.local' / 'bin' / 'claude'),
              '/opt/homebrew/bin/claude', '/usr/local/bin/claude'):
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return c
    raise ValueError('Claude Code’s claude command wasn’t found on this computer, so nothing was updated')


def _run(cmd: list, timeout: float = 180) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(Path.home()))
    except subprocess.TimeoutExpired:
        return 124, f'{" ".join(cmd[1:3])} took longer than {int(timeout)} s'
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def update(run=_run) -> dict:
    """Refreshes the plugin's marketplace, then updates the plugin. {updated, from, to, folder?}; raises
    ValueError with the command's own words when it fails."""
    inst = installed()
    if inst is None:
        raise ValueError('Counsel Review isn’t installed as a Claude Code plugin here, so there is nothing to '
                         f'update; it runs from {ROOT}')
    exe = _claude()
    if inst['marketplace']:
        code, out = run([exe, 'plugin', 'marketplace', 'update', inst['marketplace']])
        if code != 0:
            raise ValueError('the marketplace could not be refreshed: ' + _last(out))
    code, out = run([exe, 'plugin', 'update', inst['id']])
    m = UPDATED.search(out)
    if m:
        return {'updated': True, 'from': m.group(1), 'to': m.group(2)}
    m = LATEST.search(out)
    if m:
        f = FOLDER.search(out)
        return {'updated': False, 'from': m.group(1), 'to': m.group(1)} | ({'folder': f.group(1)} if f else {})
    raise ValueError('the update did not finish: ' + _last(out) if code else 'the update said: ' + _last(out))


def server_script() -> Path:
    """Where the app's server should run from now: the newest installed copy when this one is an installed
    copy (they sit side by side in the plugin cache, one folder per version); otherwise (a working copy)
    this one, whose files are already the newest."""
    inst = installed()
    here = ROOT / 'scripts' / 'page_server.py'
    if not inst or not inst.get('path'):
        return here
    new = Path(inst['path'])
    if new.resolve() != ROOT and new.parent.resolve() == ROOT.parent and (new / 'scripts' / 'page_server.py').is_file():
        return new / 'scripts' / 'page_server.py'
    return here


def _last(out: str) -> str:
    lines = [x.strip() for x in out.splitlines() if x.strip()]
    return lines[-1] if lines else 'no output'
