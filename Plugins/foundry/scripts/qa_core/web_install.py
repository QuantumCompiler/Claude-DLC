"""Playwright for web QA: a pinned version and its headless browser, in Foundry's data folder. Installed only after the
user's yes (`web install --yes`), never globally and never by another command."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from . import QaError, proc, record

VERSION = '1.66.1'
REGISTRY = 'https://registry.npmjs.org/'
BROWSER = 'chromium-headless-shell'
ASSETS = Path(__file__).resolve().parents[2] / 'assets' / 'qa-web'
NPM = ('ci', '--ignore-scripts', '--no-audit', '--no-fund')
CLI = ('node_modules/playwright/cli.js', 'install', '--only-shell', 'chromium')
QA = Path(__file__).resolve().parents[1] / 'qa.py'


def folder() -> Path:
    return record.qa_dir() / 'web'


def browsers() -> Path:
    return folder() / 'browsers'


def command() -> str:
    return f'python3 {shlex.quote(str(QA))} web install'


def env() -> dict:
    """Without what would steer npm or Playwright to another place or host."""
    kept = {k: v for k, v in proc.tool_env().items()
            if not k.lower().startswith(('playwright_', 'npm_config_registry', 'npm_config_global', 'node_options'))}
    return kept | {'PLAYWRIGHT_BROWSERS_PATH': str(browsers())}


def plan() -> dict:
    """What `--yes` would do."""
    return {'status': 'ask',
            'line': f'Install Playwright {VERSION} from the official npm registry and its headless Chromium shell '
                    f'(a download of a few hundred MB) into {folder()}? Nothing is installed globally.',
            'package': f'playwright {VERSION}', 'registry': REGISTRY, 'browser': 'Chromium headless shell',
            'folder': str(folder()), 'commands': [' '.join(('npm', *NPM)), ' '.join(('node', *CLI))],
            'note': 'A copy of exactly the needed browser in ~/Library/Caches/ms-playwright is used instead of a '
                    'download.', 'install': command() + ' --yes'}


def _version(package: str) -> str | None:
    try:
        return json.loads((folder() / 'node_modules' / package / 'package.json').read_text('utf-8'))['version']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def revision() -> str | None:
    try:
        data = json.loads((folder() / 'node_modules' / 'playwright-core' / 'browsers.json').read_text('utf-8'))
        found = next(str(b['revision']) for b in data['browsers'] if b['name'] == BROWSER)
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return None
    return found if re.fullmatch(r'\d+', found) else None


def _browser_name(rev: str) -> str:
    return f'{BROWSER.replace("-", "_")}-{rev}'


def problem() -> str | None:
    """Why web QA cannot run, or None."""
    why = None
    if shutil.which('node') is None:
        why = 'Node.js (20 or later) was not found'
    else:
        for package in ('playwright', 'playwright-core'):
            have = _version(package)
            if have != VERSION:
                why = f'Playwright is not installed' if have is None else f'{package} is {have}, not {VERSION}'
                break
        if not why:
            rev = revision()
            if not rev or not (browsers() / _browser_name(rev) / 'INSTALLATION_COMPLETE').is_file():
                why = "Playwright's headless browser is not installed"
    return f'{why}. With the user\'s yes, install it with `{command()}`' if why else None


def _run(argv: list, what: str) -> None:
    try:
        done = proc.run(argv, cwd=folder(), env=env() | {'npm_config_registry': REGISTRY,
                                                         'npm_config_global': 'false'}, timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        raise QaError(f'{what} could not be run: {e}') from None
    if done.returncode:
        raise QaError(f'{what} failed: {(done.stderr or done.stdout).strip()[-600:]}')


def install() -> dict:
    """Only after the user's yes."""
    node, npm = shutil.which('node'), shutil.which('npm')
    if not node or not npm:
        raise QaError('Node.js (20 or later) with npm is needed, and was not found')
    record.private_dir(folder())
    for name in ('package.json', 'package-lock.json'):
        shutil.copyfile(ASSETS / name, folder() / name)
    _run([npm, *NPM], 'npm ci')
    rev = revision()
    if not rev:
        raise QaError(f'the installed Playwright does not say which {BROWSER} it needs')
    record.private_dir(browsers())
    cached = Path.home() / 'Library' / 'Caches' / 'ms-playwright' / _browser_name(rev)
    target = browsers() / _browser_name(rev)
    copied = False
    if not (target / 'INSTALLATION_COMPLETE').is_file():
        if not cached.is_symlink() and (cached / 'INSTALLATION_COMPLETE').is_file():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(cached, target, symlinks=True)  # links inside it stay links within the folder
            copied = True
        else:
            _run([node, *CLI], 'the browser download')
    why = problem()
    if why:
        raise QaError(why)
    return {'status': 'ok', 'version': VERSION, 'folder': str(folder()), 'browser': _browser_name(rev),
            'copied_from_cache': copied}
