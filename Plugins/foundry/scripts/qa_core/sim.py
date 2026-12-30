"""`xcrun simctl`, as far as QA uses it."""
from __future__ import annotations

import json
import re
import subprocess

from . import QaError, config, proc

UDID = re.compile(r'[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}')


def _ctl(*args, timeout: float = 120, env: dict | None = None) -> str:
    try:
        done = proc.run(['xcrun', 'simctl', *args], timeout=timeout, env=env)
    except OSError as e:
        raise QaError(f'xcrun could not be run: {e}') from None
    if done.returncode:
        raise QaError(f'`simctl {args[0]}` failed: {(done.stderr or done.stdout).strip()[-500:]}')
    return done.stdout


def _json(*args) -> dict:
    try:
        return json.loads(_ctl(*args))
    except ValueError:
        raise QaError(f'`simctl {" ".join(args)}` did not answer with JSON') from None


def _version(text) -> tuple:
    return tuple(int(n) for n in re.findall(r'\d+', str(text)))


def _runtimes(wanted: str | None) -> list:
    """The available iOS runtimes, newest first, or only `wanted`."""
    runtimes = [r for r in _json('list', 'runtimes', '-j').get('runtimes', [])
                if r.get('platform') == 'iOS' and r.get('isAvailable')]
    if wanted:
        runtimes = [r for r in runtimes if r.get('identifier') == wanted]
        if not runtimes:
            raise QaError(f'the runtime {wanted} is not installed')
    return sorted(runtimes, key=lambda r: _version(r.get('version')), reverse=True)


def _phones(runtime: dict) -> list:
    return [t for t in runtime.get('supportedDeviceTypes', []) if t.get('productFamily') == 'iPhone']


def pick_duo(wanted_runtime: str | None = None) -> tuple:
    """`(device type, runtime)` of an iPhone Duo, on the newest runtime that has one."""
    for runtime in _runtimes(wanted_runtime):
        for t in _phones(runtime):
            if 'Duo' in t.get('name', ''):
                return t['identifier'], runtime['identifier']
    raise QaError('no iOS simulator runtime with an iPhone Duo is installed')


def pick(wanted_type: str | None = None, wanted_runtime: str | None = None) -> tuple:
    """`(device type, runtime)` identifiers: the newest available iOS runtime and an iPhone of it."""
    for runtime in _runtimes(wanted_runtime):
        phones = _phones(runtime)
        if wanted_type:
            if any(t['identifier'] == wanted_type for t in phones):
                return wanted_type, runtime['identifier']
            continue
        if not phones:
            continue
        plain = [t for t in phones if re.fullmatch(r'iPhone \d+', t.get('name', ''))]
        if plain:
            return max(plain, key=lambda t: _version(t['name']))['identifier'], runtime['identifier']
        for t in phones:
            if 'Duo' not in t.get('name', ''):
                return t['identifier'], runtime['identifier']
    if wanted_type:
        raise QaError(f'the device type {wanted_type} is not available')
    raise QaError('no iOS simulator runtime with an iPhone is installed')


def devices() -> list:
    """Every simulator on this Mac: `{udid, name, state}`."""
    return [d for group in _json('list', 'devices', '-j').get('devices', {}).values() for d in group]


def create(name: str, device_type: str, runtime: str) -> str:
    udid = _ctl('create', name, device_type, runtime).strip()
    if not UDID.fullmatch(udid):
        raise QaError('`simctl create` did not answer with a device id')
    return udid


def boot(udid: str) -> None:
    _ctl('boot', udid, timeout=300)
    _ctl('bootstatus', udid, '-b', timeout=300)


def booted(udid: str) -> bool:
    return any(d.get('udid') == udid and d.get('state') == 'Booted' for d in devices())


def install(udid: str, app) -> None:
    _ctl('install', udid, str(app), timeout=300)


def uninstall(udid: str, bundle: str) -> None:
    _ctl('uninstall', udid, bundle, timeout=300)


def reset_keychain(udid: str) -> None:
    _ctl('keychain', udid, 'reset')


def reset_privacy(udid: str, bundle: str) -> None:
    _ctl('privacy', udid, 'reset', 'all', bundle)


def launch(udid: str, bundle: str, args=(), env: dict | None = None) -> int:
    """Launches the app and returns its pid. `env` reaches the app only as SIMCTL_CHILD_ variables."""
    mine = proc.tool_env() | {f'SIMCTL_CHILD_{k}': v for k, v in (env or {}).items()}
    try:
        out = _ctl('launch', udid, bundle, *args, env=mine)
    except subprocess.TimeoutExpired:
        # its own text is the whole command line, and a launch argument may be a secret
        raise QaError('`simctl launch` did not answer') from None
    except QaError as e:
        raise QaError(config.without_values(str(e), args, env)) from None
    m = re.search(rf'^{re.escape(bundle)}: (\d+)', out, re.M)
    if not m:
        raise QaError(f'`simctl launch` gave no process id for {bundle}')
    return int(m.group(1))


def terminate(udid: str, bundle: str) -> None:
    _ctl('terminate', udid, bundle)


def alive(udid: str, bundle: str) -> bool:
    for line in _ctl('spawn', udid, 'launchctl', 'list').splitlines():
        parts = line.split()
        if parts and parts[0].isdigit() and f'UIKitApplication:{bundle}[' in line:
            return True
    return False


def screenshot(udid: str, path) -> None:
    _ctl('io', udid, 'screenshot', str(path))


def appearance(udid: str, mode: str) -> None:
    if mode not in ('light', 'dark'):
        raise QaError(f'unknown appearance {mode}')
    _ctl('ui', udid, 'appearance', mode)


def appearance_now(udid: str) -> str:
    return _ctl('ui', udid, 'appearance').strip()


def content_size(udid: str, category: str) -> None:
    """The text size, as `simctl ui` names it (`large` is the default)."""
    _ctl('ui', udid, 'content_size', category)


def content_size_now(udid: str) -> str:
    return _ctl('ui', udid, 'content_size').strip()


def shutdown(udid: str) -> None:
    """Errors are ignored: a simulator that is not booted cannot be shut down, and `delete` follows."""
    try:
        _ctl('shutdown', udid)
    except (QaError, subprocess.SubprocessError):
        pass


def delete(udid: str) -> None:
    _ctl('delete', udid)
