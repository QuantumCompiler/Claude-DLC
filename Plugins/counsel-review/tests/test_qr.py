import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from counsel_core import qr  # noqa: E402


class QrTest(unittest.TestCase):
    """The encoder's output was read back by a real QR reader (the browser's BarcodeDetector) for versions 1
    to 9; these pin what can be checked without one."""

    def test_size_grows_with_the_text(self):
        for text, version in (('hi', 1), ('x' * 14, 1), ('x' * 15, 2), ('http://192.168.68.71:8378/join?k=' + 'a' * 24, 4),
                              ('x' * 180, 9)):
            rows = qr.encode(text)
            self.assertEqual(len(rows), version * 4 + 17, text)
            self.assertTrue(all(len(r) == len(rows) and set(r) <= {'0', '1'} for r in rows))

    def test_finder_patterns_and_timing(self):
        rows = qr.encode('hello')
        n = len(rows)
        finder = ['1111111', '1000001', '1011101', '1011101', '1011101', '1000001', '1111111']
        for y in range(7):
            self.assertEqual(rows[y][:7], finder[y])
            self.assertEqual(rows[y][n - 7:], finder[y])
            self.assertEqual(rows[n - 7 + y][:7], finder[y])
        self.assertEqual(rows[6][8:n - 8], ''.join('1' if i % 2 == 0 else '0' for i in range(8, n - 8)))
        self.assertEqual(rows[n - 8][8], '1')  # the dark module

    def test_too_long_says_so(self):
        with self.assertRaisesRegex(ValueError, 'too long'):
            qr.encode('x' * 300)


if __name__ == '__main__':
    unittest.main()
