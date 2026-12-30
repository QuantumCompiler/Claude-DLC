"""The smoke run: build a commit, launch it in a new simulator, and say whether it stays up and what it shows."""
from __future__ import annotations

import glob
import json
import os
import secrets
import subprocess
import time
from pathlib import Path

from . import QaError, Stopped, axe, checkapp, config, load, proc, purchase, record, sim, source
from .run import Run

NO_EFFECT = "the tap on Foundry's check app had no effect"
POLL = 0.25


def run(project, commit: str = 'HEAD', config_file=None, out=None) -> dict:
    """The result of one run. Every error becomes `could not check` with a reason; only Stopped is raised."""
    started = time.monotonic()
    result = {'run': None, 'commit': None, 'status': 'could not check', 'driver': None, 'can_tap': False,
              'reason': None, 'axe': None, 'simulator': None, 'bundle_id': None, 'running': None, 'screen': [],
              'screenshots': [], 'ui_tests': None, 'crash_report': None, 'problems': [], 'seconds': 0,
              'report': None}
    one = None
    try:
        result['axe'] = axe.state()
        root = source.toplevel(Path(project).resolve())
        cfg = config.load(root, config_file)
        result['commit'] = source.resolve(root, commit)
        one = Run(root, result['commit'], cfg, out)
        with one:
            result['run'] = one.id
            _steps(one, result)
    except Stopped:
        raise
    except purchase.SheetUp as e:
        result['status'], result['reason'] = 'could not check', str(e)
    except Exception as e:  # whatever went wrong, the answer is that nothing was checked
        result['status'] = 'could not check'
        result['reason'] = str(e) or type(e).__name__
    if one:
        result['problems'] = one.problems
    result['seconds'] = round(time.monotonic() - started, 1)
    report(result, one.out if one and one.out else out)
    return result


def write_json(file: Path, data) -> None:
    """A file only you can read."""
    with open(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
        os.chmod(file, 0o600)
        json.dump(data, f, indent=2)


def report(result: dict, out) -> None:
    """Writes `result.json` into `out`, or into a folder of the run's own."""
    try:
        if out is None:
            record.private_dir(record.qa_dir() / 'reports')
            out = record.qa_dir() / 'reports' / (result['run'] or secrets.token_hex(8))
        out = Path(out).absolute()
        if not out.exists():
            record.private_dir(out)
        file = out / 'result.json'
        result['report'] = str(file)
        write_json(file, result)
    except OSError as e:
        result['report'] = None
        result['problems'] = result['problems'] + [f'the report could not be written: {e}']


def why_not(state: dict) -> str | None:
    """Why AXe cannot be used, or None when it can."""
    if state['state'] == 'ok':
        return None
    if state['state'] == 'missing':
        return f'AXe is not installed (install it with `{state["install"]}`)'
    return f'AXe is {state["state"]} ({state["version"] or "no version"}); QA uses 2.3 up to, not including, 3.0'


def prepare(one: Run, usable: bool) -> dict:
    """Clones and builds the commit, and the check app when AXe is usable. No simulator yet."""
    cfg, work = one.cfg, one.work
    load.wait_for_room(cfg.load_wait_seconds)
    src, derived = work / 'src', work / 'derived'
    source.clone(one.project, one.commit, src, on_start=one.on_start)
    env = proc.build_env(work / 'home', work / 'tmp', cfg.build_env)
    how = source.build(cfg, src, derived, env, on_start=one.on_start)
    app, bundle, executable = source.product(cfg, src, derived)
    check = checkapp.build(work / 'check', on_start=one.on_start) if usable else None
    return {'src': src, 'derived': derived, 'env': env, 'how': how, 'app': app, 'bundle': bundle,
            'executable': executable, 'check': check}


def _steps(one: Run, result: dict) -> None:
    cfg = one.cfg
    result['reason'] = why_not(result['axe'])
    usable = result['reason'] is None

    # the build comes before any simulator exists
    built = prepare(one, usable)
    src, derived, env, how = (built[k] for k in ('src', 'derived', 'env', 'how'))
    app, bundle, executable = built['app'], built['bundle'], built['executable']
    result['bundle_id'] = bundle

    device, runtime = one.make_simulator()
    result['simulator'] = {'device': device, 'runtime': runtime}
    if usable and not check_tap(one, built['check']):
        usable, result['reason'] = False, NO_EFFECT
    result['driver'], result['can_tap'] = ('axe' if usable else 'simctl'), usable

    one.on_device(sim.install, app)
    launched = time.time()
    one.on_device(sim.launch, bundle, cfg.launch_args, cfg.launch_env)
    rebooted = one._rebooted  # a reboot from here on ends the app under test
    screen = _settle(one, bundle, usable)
    running = one.on_device(sim.alive, bundle)
    if running and usable:
        result['screen'] = screen
        shot = one.out / 'screen.png'
        one.axe().screenshot(shot)
        result['screenshots'].append(_kept(shot))
    elif running:
        for mode in ('light', 'dark'):
            one.on_device(sim.appearance, mode)
            shot = one.out / f'{mode}.png'
            one.on_device(sim.screenshot, shot)
            result['screenshots'].append(_kept(shot))
        one.on_device(sim.appearance, 'light')
    # before any XCUITest: that installs and ends the app itself
    running = running and one.on_device(sim.alive, bundle)
    # a simulator that went down takes the app with it, which says nothing about the app
    one.ensure_booted()
    if one._rebooted and not rebooted:
        raise QaError('the simulator went away')
    result['running'] = running
    if running and not usable and how:
        one.ensure_booted()
        result['ui_tests'] = source.ui_test(how, cfg, src, derived, one.udid, env, on_start=one.on_start)

    if not running:
        result['status'] = 'crashed'
        result['crash_report'] = _crash_report(executable, launched)
    else:
        result['status'] = 'failed' if result['ui_tests'] == 'failed' else 'ok'
    one.release_simulator()


def check_tap(one: Run, app) -> bool:
    """Whether a tap through AXe has an effect here, tried on Foundry's own app and never on the one under test."""
    one.on_device(sim.install, app)
    one.on_device(sim.launch, checkapp.BUNDLE_ID)
    try:
        driver = one.axe()
        driver.doctor()
        seen = _shows(driver, checkapp.READY, one.cfg.wait_seconds)
        if not seen:
            return False
        buttons = [i for i, e in enumerate(seen) if e['label'] == checkapp.BUTTON]
        if buttons and purchase.tap(driver, seen, buttons[:1], label=checkapp.BUTTON):
            return False
        if not buttons:
            driver.tap(label=checkapp.BUTTON)  # Foundry's own app and a fixed label: AXe finds it or fails
        return bool(_shows(driver, checkapp.TAPPED, one.cfg.wait_seconds))
    except (QaError, OSError, subprocess.SubprocessError):
        return False
    finally:
        try:
            one.on_device(sim.terminate, checkapp.BUNDLE_ID)
        except (QaError, OSError, subprocess.SubprocessError):
            pass  # an app that is gone already needs no ending


def _shows(driver, label: str, seconds: float) -> list | None:
    """The screen once an element of this label is on it, or None when the wait is over."""
    deadline = time.monotonic() + seconds
    while True:
        seen = axe.elements(driver.describe())
        if axe.find(seen, label=label):
            return seen
        if time.monotonic() >= deadline:
            return None
        time.sleep(POLL)


def _settle(one: Run, bundle: str, usable: bool) -> list:
    """Waits for the app to come up: a few seconds, and with AXe then until two reads agree. Ends early if it dies.
    Returns the last screen read."""
    started = time.monotonic()
    least = started + min(one.cfg.wait_seconds, 3)  # a splash screen holds still too, and may crash after
    deadline = started + one.cfg.wait_seconds if usable else least
    screen = []
    while one.on_device(sim.alive, bundle):
        if usable:
            seen = axe.elements(one.axe().describe())
            if seen and seen == screen and time.monotonic() >= least:
                break
            screen = seen
        if time.monotonic() >= deadline:
            break
        time.sleep(POLL)
    return screen


def _kept(shot: Path) -> str:
    if not shot.is_file():
        raise QaError(f'no screenshot was written to {shot.name}')
    os.chmod(shot, 0o600)
    return str(shot)


def _crash_report(executable: str, since: float) -> str | None:
    folder = Path.home() / 'Library' / 'Logs' / 'DiagnosticReports'
    found = []
    for f in folder.glob(f'{glob.escape(executable)}-*.ips'):
        try:
            when = f.stat().st_mtime
        except OSError:
            continue
        if when >= since - 1:  # file times are coarser than the clock
            found.append((when, f.name))
    return max(found)[1] if found else None
