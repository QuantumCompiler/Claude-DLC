"""A real `qa.py smoke` stopped or killed at several points leaves nothing behind."""
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fixtures'))

from qa_stubs import QaCase  # noqa: E402
from support import ROOT  # noqa: E402
from qa_core import smoke  # noqa: E402

QA = ROOT / 'scripts' / 'qa.py'
# the stand-in that hangs -> where the run then is
POINTS = ('build', 'create', 'boot', 'screenshot')


class StopTest(QaCase):
    def start(self, watchdog=True, **switches):
        self.stubs.switch(**switches)
        self.stubs.change(hanging=None)
        env = dict(os.environ)
        if watchdog:
            env.pop('FOUNDRY_QA_NO_WATCHDOG')
        child = subprocess.Popen([sys.executable, str(QA), 'smoke', '--project', str(self.project)], env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: child.poll() is None and child.kill())
        self.wait_until(lambda: self.stubs.state()['hanging'] or child.poll() is not None)
        self.assertIsNone(child.poll(), 'the run ended before the point was reached')
        return child

    def wait_until(self, done, seconds=40):
        deadline = time.monotonic() + seconds
        while not done():
            if time.monotonic() >= deadline:
                self.fail(f'waited too long; left: {self.left_over()}')
            time.sleep(0.1)

    @staticmethod
    def running(pid) -> bool:
        done = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True)
        state = done.stdout.strip()
        return bool(state) and not state.startswith('Z')  # a zombie is dead, only not yet collected

    def assert_build_killed(self, pids):
        self.assertEqual(len(pids), 2, 'the build and its child')
        self.wait_until(lambda: not any(map(self.running, pids)), seconds=20)

    def stop(self, number):
        for point in POINTS:
            with self.subTest(point=point):
                seen = len(self.stubs.state()['hung'])
                child = self.start(hang=point)
                hung = self.stubs.state()['hung'][seen:]
                child.send_signal(number)
                code = child.wait(timeout=60)
                self.assertEqual(code, -signal.SIGKILL if number == signal.SIGKILL else 130)
                if point == 'build':
                    self.assert_build_killed(hung)
                self.wait_until(lambda: not self.left_over())
                self.assert_users_untouched()

    def test_sigterm(self):
        self.stop(signal.SIGTERM)

    def test_sigint(self):
        self.stop(signal.SIGINT)

    def test_sigkill(self):
        self.stop(signal.SIGKILL)

    def test_killed_before_the_simulator_appears(self):
        child = self.start(create_late=2)
        child.kill()
        child.wait(timeout=60)
        self.wait_until(lambda: self.stubs.state()['created'] and not self.left_over())

    def test_without_a_watchdog_the_next_run_cleans(self):
        for point in ('build', 'boot'):
            with self.subTest(point=point):
                seen = len(self.stubs.state()['hung'])
                child = self.start(watchdog=False, hang=point)
                hung = self.stubs.state()['hung'][seen:]
                child.kill()
                child.wait(timeout=60)
                self.assertTrue(self.left_over())
                if point == 'build':
                    self.assertTrue(all(map(self.running, hung)), 'nothing has cleaned yet')
                self.stubs.switch()
                result = smoke.run(self.project)
                self.assertEqual(result['status'], 'ok', result['reason'])
                self.assertEqual(self.left_over(), [])
                if point == 'build':
                    self.assert_build_killed(hung)
                self.assert_users_untouched()


if __name__ == '__main__':
    unittest.main()
