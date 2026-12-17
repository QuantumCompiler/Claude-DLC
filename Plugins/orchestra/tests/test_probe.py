import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts' / 'orchestra.py'


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.data = Path(self._tmp.name) / 'data'
        self.data.mkdir()
        self.log = self.data / 'phone-probe.log'

    def probe(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), '--data', str(self.data), 'probe', *args],
                              capture_output=True, text=True, timeout=30)

    def test_appends_a_timestamped_line(self):
        ran = self.probe('--line', 'asked by AbovePrompt surface=mobile')
        self.assertEqual(ran.returncode, 0)
        ran = self.probe('--line', 'asked by openButton surface=terminal')
        self.assertEqual(ran.returncode, 0)
        lines = self.log.read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ asked by AbovePrompt surface=mobile$')
        self.assertTrue(lines[1].endswith('asked by openButton surface=terminal'))

    def test_does_nothing_with_the_off_file(self):
        (self.data / 'phone-probe.off').write_text('')
        ran = self.probe('--line', 'asked by AbovePrompt surface=mobile')
        self.assertEqual(ran.returncode, 0)
        self.assertFalse(self.log.exists())

    def test_read_prints_the_last_forty_lines(self):
        self.log.write_text(''.join(f'line {n}\n' for n in range(100)), encoding='utf-8')
        ran = self.probe('--read')
        self.assertEqual(ran.returncode, 0)
        lines = ran.stdout.splitlines()
        self.assertEqual(len(lines), 40)
        self.assertEqual(lines[0], 'line 60')
        self.assertEqual(lines[-1], 'line 99')

    def test_never_fails(self):
        self.assertEqual(self.probe('--read').returncode, 0)  # no log yet
        self.assertEqual(self.probe().returncode, 0)  # nothing asked
        blocked = Path(self._tmp.name) / 'file'
        blocked.write_text('not a folder')
        ran = subprocess.run([sys.executable, str(SCRIPT), '--data', str(blocked / 'x'), 'probe', '--line', 'a'],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(ran.returncode, 0)


if __name__ == '__main__':
    unittest.main()
