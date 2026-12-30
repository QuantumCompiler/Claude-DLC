"""The browser as a device, with what the verdicts and the driver use of AXe (`describe`, `tap`, `type`, `swipe`,
`screenshot`), and `WebRun`, which stands where a simulator run stands, so `observe` judges a page unchanged."""
from __future__ import annotations

import json
import os
import queue
import shutil
import signal
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

from . import QaError, purchase, sim, web_install

DRIVER = Path(__file__).resolve().parent / 'web_driver.js'
WAIT = 60  # seconds an answer of the browser may take


class Browser:
    def __init__(self, origin: str, argv: list | None = None):
        self.origin, self.number = origin, 0
        self.notes, self.errors = set(), set()  # what a fail may not stand on; what the page threw
        node = shutil.which('node')
        if argv is None:
            if not node:
                raise QaError(web_install.problem() or 'Node.js was not found')
            argv = [node, str(DRIVER), str(web_install.folder() / 'node_modules' / 'playwright')]
        try:
            self.child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, env=web_install.env(), encoding='utf-8',
                                          errors='replace', start_new_session=True)
        except OSError as e:
            raise QaError(f'the browser driver could not be started: {e}') from None
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.child.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _call(self, cmd: str, **args):
        self.number += 1
        try:
            self.child.stdin.write(json.dumps({'id': self.number, 'cmd': cmd, **args}) + '\n')
            self.child.stdin.flush()
            while True:
                line = self.lines.get(timeout=WAIT)
                if line is None:
                    raise QaError('the browser driver ended')
                answer = json.loads(line)
                if answer.get('id') == self.number:
                    break
        except queue.Empty:
            raise QaError(f'the browser did not answer to `{cmd}`') from None
        except (OSError, ValueError, AttributeError) as e:
            raise QaError(f'the browser driver failed: {e}') from None
        if not answer.get('ok'):
            raise QaError(f'the browser failed to {cmd}: {answer.get("error")}')
        return answer.get('result')

    def open(self):
        """A new browser with an empty profile, on the first page."""
        self._call('open', url=self.origin + '/')

    def close(self):
        self._call('close')

    def alive(self) -> bool:
        return self._call('alive') is True

    def describe(self, point=None):
        found = self._call('describe', point=list(point) if point else None)
        self.notes.update(found.get('notes') or [])
        self.errors.update(found.get('errors') or [])
        return found['tree']

    def tap(self, x=None, y=None):
        self._call('tap', x=x, y=y)

    def type(self, text: str):
        self._call('type', text=text)

    def swipe(self, x1, y1, x2, y2):
        self._call('swipe', x1=x1, y1=y1, x2=x2, y2=y2)

    def screenshot(self, path):
        self._call('screenshot', path=str(Path(path).absolute()))

    def stop(self):
        try:
            self.child.stdin.close()  # the driver closes its browser and ends
            self.child.wait(timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
        if self.child.poll() is None:
            try:
                os.killpg(self.child.pid, signal.SIGKILL)
            except OSError:
                pass
            self.child.wait()
        self.child.stdout.close()


class WebRun:
    """What `observe` needs of a run."""
    _rebooted = False

    def __init__(self, device, out: Path, wait_seconds: float):
        # a folder of pages has no qa.toml, so nothing is allowed
        self.taps = device.taps = purchase.Taps()
        self.device, self.out,self.cfg = device, Path(out), SimpleNamespace(wait_seconds=wait_seconds,
                                                                             launch_args=[], launch_env={})

    def axe(self):
        return self.device

    def on_device(self, what, *args):
        if what is sim.launch:
            return self.device.open()
        if what is sim.terminate:
            return self.device.close()
        if what is sim.alive:
            return self.device.alive()
        raise QaError('web QA has no simulator')
