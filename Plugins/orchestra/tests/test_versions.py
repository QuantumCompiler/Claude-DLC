"""Every plugin of this repository names one version: its marketplace.json carries the one in its plugin.json."""

import json
import unittest
from pathlib import Path

PLUGINS = Path(__file__).resolve().parents[2]  # Plugins/


def manifests() -> list:
    """(plugin folder, its plugin.json, its marketplace.json) of each sibling plugin that has both."""
    found = []
    for folder in sorted(PLUGINS.glob("*")):
        plugin = folder / ".claude-plugin" / "plugin.json"
        market = folder / ".claude-plugin" / "marketplace.json"
        if plugin.is_file() and market.is_file():
            found.append((folder, plugin, market))
    return found


class VersionTest(unittest.TestCase):
    def test_marketplace_carries_the_plugins_version(self):
        found = manifests()
        if PLUGINS.name != "Plugins" or len(found) < 2:
            self.skipTest("the sibling plugins are not here")
        for folder, plugin, market in found:
            with self.subTest(folder.name):
                made = json.loads(plugin.read_text(encoding="utf-8"))
                listed = [entry for entry in json.loads(market.read_text(encoding="utf-8"))["plugins"]
                          if entry["name"] == made["name"]]
                self.assertEqual([entry.get("version") for entry in listed], [made["version"]])


if __name__ == "__main__":
    unittest.main()
