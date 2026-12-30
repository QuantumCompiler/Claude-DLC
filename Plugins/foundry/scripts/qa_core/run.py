"""One run: its record, work folder, watchdog and simulator, all removed however it ends."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import QaError, Stopped, axe, load, proc, purchase, record, sim

SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
CLI = Path(__file__).resolve().parent.parent / 'qa.py'


class Run:
    """A context manager. A run has one simulator at a time, and touches no other."""

    def __init__(self, project, commit: str, cfg, out=None):
        self.project, self.commit, self.cfg = Path(project), commit, cfg
        self.out = Path(out).absolute() if out else None
        self.id = self.work = self.record = self.device = None
        self.problems = []
        self.taps = purchase.Taps(getattr(cfg, 'allow_taps', ()))  # what was not tapped, for the report
        self._lock = self._watchdog = None
        self._handlers = {}
        self._closing = self._rebooted = False

    def __enter__(self):
        self._catch_signals()
        try:
            self.problems += [p for left in record.sweep() for p in left['problems']]
            self.record, self._lock = record.new()
            self.id, self.work = self.record['run'], Path(self.record['work'])
            if os.environ.get('FOUNDRY_QA_NO_WATCHDOG') != '1':
                self._watchdog = proc.watcher([sys.executable, CLI, '_watch', self.id])
            self._make_work()
            if self.out is None:
                record.private_dir(record.qa_dir() / 'reports')
                self.out = record.qa_dir() / 'reports' / self.id
            if not self.out.exists():
                record.private_dir(self.out)
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise
        return self

    def __exit__(self, *exc):
        self._closing = True  # a second signal must not cut the cleaning short
        for s in self._handlers:
            signal.signal(s, signal.SIG_IGN)
        try:
            if self.record is not None:
                self.problems += record.remove(self.record)
        finally:
            if self._lock is not None:
                os.close(self._lock)
                self._lock = None
            self._end_watchdog()
            for s, old in self._handlers.items():
                signal.signal(s, old)
            self._handlers = {}
        return False

    def _catch_signals(self):
        if threading.current_thread() is not threading.main_thread():
            return

        def stop(number, frame):
            if not self._closing:
                self._closing = True
                raise Stopped(signal.Signals(number).name)

        for s in SIGNALS:
            self._handlers[s] = signal.signal(s, stop)

    def _make_work(self):
        root = self.work.parent
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or root.stat().st_uid != os.getuid():
            raise QaError(f'{root} is not a folder of yours')
        for folder in (self.work, self.work / 'home', self.work / 'tmp'):
            folder.mkdir(mode=0o700)

    def _end_watchdog(self):
        if self._watchdog is None:
            return
        self._watchdog.stdin.close()
        if record.read(self.id) is None:  # nothing left: it ends at once
            try:
                self._watchdog.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        self._watchdog = None

    def on_start(self, group: int):
        """Records a build's process group."""
        self.record['groups'].append(group)
        record.write(self.record)

    @property
    def udid(self) -> str | None:
        return (self.record.get('sim') or {}).get('udid')

    def owns(self, udid: str) -> bool:
        return bool(udid) and udid == self.udid

    def make_simulator(self, device: str | None = None, runtime: str | None = None) -> tuple:
        """Waits for room, then creates and boots this run's simulator, of the settings' device type and runtime unless
        both are given. Returns `(device type, runtime)`."""
        if self.record['sim']:
            raise QaError('this run already has a simulator')
        load.wait_for_room(self.cfg.load_wait_seconds)
        if not (device and runtime):
            device, runtime = sim.pick(self.cfg.device, self.cfg.runtime)
        self.device = device
        name = record.sim_name(self.id)
        # written down before it exists, so a run that dies while creating it can still be cleaned
        self.record['sim'] = {'name': name, 'udid': None, 'before': [d['udid'] for d in sim.devices()],
                              'planned': time.time()}
        record.write(self.record)
        try:
            udid = sim.create(name, device, runtime)
            if udid in self.record['sim']['before']:
                raise QaError('`simctl create` answered with a simulator that already existed')
        except QaError:
            self.record['sim']['planned'] = 0  # simctl answered: nothing is still in the making
            record.write(self.record)
            raise
        self.record['sim']['udid'] = udid
        record.write(self.record)
        self._rebooted = False
        sim.boot(udid)
        return device, runtime

    def ensure_booted(self):
        """Boots the simulator once more when it has gone down; a second time ends the run."""
        if not self.udid:
            raise QaError('this run has no simulator')
        if sim.booted(self.udid):
            return
        if self._rebooted:
            raise QaError('the simulator went away')
        self._rebooted = True
        try:
            sim.boot(self.udid)
        except QaError:
            raise QaError('the simulator went away') from None
        if not sim.booted(self.udid):
            raise QaError('the simulator went away')

    def on_device(self, action, *args):
        """A `sim` function on this run's simulator."""
        self.ensure_booted()
        return action(self.udid, *args)

    def axe(self) -> axe.Axe:
        if not self.udid:
            raise QaError('this run has no simulator')
        driver = axe.Axe(self.udid, self.owns, before=self.ensure_booted)
        driver.taps = self.taps
        return driver

    def release_simulator(self):
        """Deletes the simulator as soon as the last step is done. One that will not go is left to `__exit__`."""
        if not record.remove_simulator(self.record):
            self.record['sim'] = None
            record.write(self.record)
