"""python3 -m unittest discover -s Ink/templates/mcp-server/tests"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from example_core import settings  # noqa: E402


class Layering(unittest.TestCase):
    def test_default_then_global_then_project(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as project:
            os.environ['EXAMPLE_HOME'] = home
            self.addCleanup(os.environ.pop, 'EXAMPLE_HOME', None)
            Path(home, 'settings.json').write_text(json.dumps({'greeting': 'hi', 'max_results': 5, 'typo': 1}))
            Path(project, '.example').mkdir()
            Path(project, '.example', 'settings.json').write_text(json.dumps({'max_results': 7}))
            values, sources = settings.load(project)
        self.assertEqual(values, {'greeting': 'hi', 'max_results': 7})
        self.assertEqual(sources, {'greeting': 'global', 'max_results': 'project'})

    def test_defaults_alone(self):
        with tempfile.TemporaryDirectory() as home:
            os.environ['EXAMPLE_HOME'] = home
            self.addCleanup(os.environ.pop, 'EXAMPLE_HOME', None)
            values, sources = settings.load()
        self.assertEqual(values['greeting'], 'hello')
        self.assertEqual(set(sources.values()), {'default'})


if __name__ == '__main__':
    unittest.main()
