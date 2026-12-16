import json, pathlib, re, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFESTS = ROOT / '.claude-plugin'


def load(name):
    return json.loads((MANIFESTS / name).read_text())


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.plugin = load('plugin.json')
        self.market = load('marketplace.json')

    def test_names_agree(self):
        self.assertEqual(self.plugin['name'], 'project-atlas')
        self.assertEqual(self.market['plugins'][0]['name'], self.plugin['name'])
        self.assertEqual(self.market['name'], 'project-atlas-local')

    def test_versions_agree(self):
        self.assertEqual(self.market['plugins'][0]['version'], self.plugin['version'])

    def test_version_is_semantic(self):
        self.assertRegex(self.plugin['version'], r'^\d+\.\d+\.\d+$')

    def test_no_types(self):
        self.assertNotIn('types', self.plugin)


if __name__ == '__main__':
    unittest.main()
