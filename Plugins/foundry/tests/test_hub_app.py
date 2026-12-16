"""What persona.json declares for the Orchestra hub."""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class HubAppTest(unittest.TestCase):
    def test_the_declared_app_is_there(self):
        app = json.loads((ROOT / 'persona.json').read_text())['app']
        self.assertTrue((ROOT / app['dist'] / 'index.html').is_file())
        self.assertTrue((ROOT / app['server'][0]).is_file())
        page = (ROOT / 'app' / 'src' / 'App.tsx').read_text()
        for entry in app['nav']:
            self.assertIn(f"'{entry['route']}'", page)


if __name__ == '__main__':
    unittest.main()
