"""The app's pages: Home first, then in alphabetical order of the label shown."""
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / 'app' / 'src' / 'App.tsx'


class NavOrderTest(unittest.TestCase):
    def test_home_first_then_by_label(self):
        block = re.search(r'^const NAV: NavItem\[\] = \[\n(.*?)^\]', APP.read_text(), re.M | re.S)
        self.assertIsNotNone(block, 'NAV is not where this test looks for it')
        entries = [line for line in block[1].splitlines() if line.strip() and not line.strip().startswith('//')]
        labels = re.findall(r'''\blabel: ['"]([^'"]+)['"]''', block[1])
        self.assertEqual(len(labels), len(entries), 'one entry a line, each with a plain label')
        self.assertEqual(labels[0], 'Home')
        self.assertEqual(labels[1:], sorted(labels[1:], key=str.lower))


if __name__ == '__main__':
    unittest.main()
