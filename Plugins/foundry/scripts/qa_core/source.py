"""The code under test: a clone of the commit in the run's work folder, its build and the app that comes out.
The user's project is only read."""
from __future__ import annotations

import glob
import json
import platform
import plistlib
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from . import QaError, Stopped, proc

NO_HOOKS = ['-c', 'core.hooksPath=/dev/null']
BUNDLE_ID = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*')
FLUTTER = '''this is a Flutter project: add its build commands to .claude/foundry/qa.toml:

[build]
commands = [
  ["flutter", "--no-version-check", "pub", "get", "--offline"],
  ["flutter", "--no-version-check", "build", "ios", "--simulator", "--config-only", "--debug", "--no-codesign"],
  ["xcodebuild", "-workspace", "ios/Runner.xcworkspace", "-scheme", "Runner", "-sdk", "iphonesimulator",
   "-destination", "generic/platform=iOS Simulator", "-derivedDataPath", "{derived}", "ARCHS=arm64",
   "ONLY_ACTIVE_ARCH=NO", "CODE_SIGNING_ALLOWED=NO", "build"],
]
app = "{derived}/Build/Products/Debug-iphonesimulator/Runner.app"
env = { PUB_CACHE = "~/.pub-cache" }
'''


def _git(*args, timeout: float = 600, on_start=None) -> str:
    done = proc.run(['git', *args], timeout=timeout, on_start=on_start)
    if done.returncode:
        raise QaError(f'git failed: {done.stderr.strip()[-500:]}')
    return done.stdout.strip()


def toplevel(project) -> Path:
    return Path(_git('-C', str(project), 'rev-parse', '--show-toplevel'))


def common_dir(project) -> Path:
    """The repository's git folder, the same for all its worktrees."""
    return (Path(project) / _git('-C', str(project), 'rev-parse', '--git-common-dir')).resolve()


def resolve(project, rev: str) -> str:
    return _git('-C', str(project), 'rev-parse', '--verify', '--end-of-options', f'{rev}^{{commit}}')


def clone(project, sha: str, dest, on_start=None) -> None:
    """The commit alone: no untracked files, no submodules, no hooks."""
    _git(*NO_HOOKS, '-c', 'core.fsmonitor=false', 'clone', '-q', '--no-hardlinks', '--no-checkout', '--',
         str(project), str(dest), on_start=on_start)
    _git('-C', str(dest), *NO_HOOKS, 'checkout', '-q', '--detach', sha, on_start=on_start)


def _call(argv, src, env, on_start, timeout: float) -> subprocess.CompletedProcess:
    try:
        return proc.run(argv, cwd=src, env=env, timeout=max(timeout, 1), on_start=on_start)
    except subprocess.TimeoutExpired:
        raise QaError('the build took longer than the limit (`limits.build_seconds`)') from None
    except OSError as e:
        raise QaError(f'{argv[0]} could not be run: {e}') from None


def _tail(done) -> str:
    return '\n'.join((done.stdout + done.stderr).splitlines()[-30:])


def _container(cfg, src: Path) -> list:
    """The `-workspace X` or `-project X` to build."""
    if cfg.workspace:
        return ['-workspace', str(src / cfg.workspace)]
    if cfg.project:
        return ['-project', str(src / cfg.project)]
    for folder in (src, src / 'ios'):
        for pattern, flag in (('*.xcworkspace', '-workspace'), ('*.xcodeproj', '-project')):
            found = sorted(folder.glob(pattern))
            if len(found) > 1:
                raise QaError(f'there is more than one {pattern}: name `{flag[1:]}` in qa.toml')
            if found:
                return [flag, str(found[0])]
    raise QaError('no Xcode workspace or project found: name one, or `build.commands`, in qa.toml')


def _listing(container: list, src, env, on_start, timeout: float) -> dict:
    """What `xcodebuild -list` says: `schemes`, and `targets` for a project."""
    done = _call(['xcodebuild', '-list', '-json', *container], src, env, on_start, timeout)
    if done.returncode:
        raise QaError(f'`xcodebuild -list` failed:\n{_tail(done)}')
    try:
        data = json.loads(done.stdout[done.stdout.index('{'):])
        return data.get('project') or data.get('workspace') or {}
    except (ValueError, AttributeError):
        raise QaError('`xcodebuild -list` did not answer with JSON') from None


def plain(cfg, src: Path, env: dict, on_start=None) -> tuple:
    """`(container arguments, scheme)` for the plain xcodebuild path."""
    container = _container(cfg, src)
    if cfg.scheme:
        return container, cfg.scheme
    schemes = _listing(container, src, env, on_start, cfg.build_seconds).get('schemes') or []
    if len(schemes) != 1:
        raise QaError(f'name `scheme` in qa.toml (found: {", ".join(schemes) or "none"})')
    return container, schemes[0]


def build(cfg, src, derived, env: dict, on_start=None):
    """Builds the clone. Returns `(container, scheme)` after a plain xcodebuild, else None."""
    src, derived = Path(src), Path(derived)
    how = None
    if cfg.commands:
        commands = [[a.replace('{source}', str(src)).replace('{derived}', str(derived)) for a in c]
                    for c in cfg.commands]
    else:
        if (src / 'pubspec.yaml').exists():
            raise QaError(FLUTTER)
        how = plain(cfg, src, env, on_start)
        commands = [['xcodebuild', *how[0], '-scheme', how[1], '-configuration', cfg.configuration,
                     '-sdk', 'iphonesimulator', '-destination', 'generic/platform=iOS Simulator',
                     '-derivedDataPath', str(derived), f'ARCHS={platform.machine()}', 'ONLY_ACTIVE_ARCH=NO', 'build']]
    deadline = time.monotonic() + cfg.build_seconds
    for command in commands:
        done = _call(command, src, env, on_start, deadline - time.monotonic())
        if done.returncode:
            raise QaError(f'the build failed ({command[0]}):\n{_tail(done)}')
    return how


def ui_targets(how: tuple, src, env: dict, on_start, timeout: float) -> list:
    """The scheme's test targets ending `UITests`: from its shared scheme file, else the project's targets."""
    container, scheme = how
    found, filed = set(), False
    for f in Path(src).glob(f'**/*.xcodeproj/xcshareddata/xcschemes/{glob.escape(scheme)}.xcscheme'):
        try:
            tree = ET.parse(f)
        except (OSError, ET.ParseError):
            continue
        filed = True
        found |= {b.get('BlueprintName', '') for b in tree.iterfind('.//TestableReference/BuildableReference')}
    if not filed:
        found = set(_listing(container, src, env, on_start, timeout).get('targets') or [])
    return sorted(t for t in found if t.endswith('UITests'))


def ui_test(how: tuple, cfg, src, derived, udid: str, env: dict, on_start=None) -> str:
    """The project's own XCUITests on the run's simulator: `passed`, `failed` or `none`."""
    targets = ui_targets(how, src, env, on_start, cfg.build_seconds)
    if not targets:
        return 'none'
    done = _call(['xcodebuild', 'test', *how[0], '-scheme', how[1], '-configuration', cfg.configuration,
                  '-derivedDataPath', str(derived), '-destination', f'platform=iOS Simulator,id={udid}',
                  '-parallel-testing-enabled', 'NO', '-disable-concurrent-destination-testing',
                  *[f'-only-testing:{t}' for t in targets]], src, env, on_start, cfg.build_seconds)
    return 'failed' if done.returncode else 'passed'


def _info(app: Path, work: Path) -> dict:
    """An app's Info.plist; the app and the plist must both be inside the work folder, links followed."""
    for path in (app, app / 'Info.plist'):
        if not path.resolve().is_relative_to(work):
            raise QaError(f'the built app {app.name} leads outside the work folder')
    try:
        with open(app / 'Info.plist', 'rb') as f:
            info = plistlib.load(f)
    except Stopped:
        raise
    except Exception as e:  # plistlib raises many kinds on a bad file
        raise QaError(f'the built app {app.name} has no readable Info.plist: {e}') from None
    return info if isinstance(info, dict) else {}


def product(cfg, src, derived) -> tuple:
    """`(path, bundle id, executable name)` of the built app."""
    src, derived = Path(src), Path(derived)
    work = src.parent.resolve()
    if cfg.app:
        app = derived / cfg.app.removeprefix('{derived}/') if cfg.app.startswith('{derived}/') else src / cfg.app
        if not app.is_dir():
            raise QaError(f'the build made no app at {cfg.app}')
    else:
        apps = sorted((derived / 'Build' / 'Products' / f'{cfg.configuration}-iphonesimulator').glob('*.app'))
        if cfg.bundle_id:
            apps = [a for a in apps if _info(a, work).get('CFBundleIdentifier') == cfg.bundle_id]
        else:
            apps = [a for a in apps if not a.name.endswith('-Runner.app')]
        if len(apps) != 1:
            raise QaError(f'the build made {len(apps)} apps that fit: name `bundle_id` or `build.app` in qa.toml')
        app = apps[0]
    info = _info(app, work)
    bundle, executable = info.get('CFBundleIdentifier'), info.get('CFBundleExecutable')
    if not isinstance(bundle, str) or not BUNDLE_ID.fullmatch(bundle):
        raise QaError('the built app has no usable bundle id')
    if cfg.bundle_id and bundle != cfg.bundle_id:
        raise QaError(f'the built app is {bundle}, not {cfg.bundle_id}')
    if not isinstance(executable, str) or not executable or '/' in executable:
        raise QaError('the built app names no executable')
    return app.resolve(), bundle, executable
