"""The app's tabs: Home first, then by label, and each section opens on the same page as before. Read from the source."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app" / "src" / "App.tsx").read_text(encoding="utf-8")

ENTRY = re.compile(r"\{ id: '([^']*)', label: '([^']*)'")


def block(name: str) -> str:
    """The text of `const <name>: ... = [ ... ]` or `= { ... }`, up to the closing bracket at the line's start."""
    found = re.search(rf"^const {name}\b[^\n]*= [\[{{]\n(.*?)^[\]}}]$", APP, re.M | re.S)
    assert found, f"{name} is not in App.tsx"
    return found.group(1)


def entries(text: str) -> list:
    """[(id, label)] of the list's lines; fails when an entry is written in a way this cannot read."""
    found = ENTRY.findall(text)
    assert len(found) == text.count("id:"), f"an entry cannot be read: {text}"
    return found


def pages() -> dict:
    lines = re.findall(r"^  (\w+): \[(.*)\],$", block("PAGES"), re.M)
    assert len(lines) == len(block("PAGES").strip().splitlines()), "a section of PAGES cannot be read"
    return {section: entries(text) for section, text in lines}


def in_order(labels: list) -> list:
    return sorted(labels, key=lambda label: (label != "Home", label.casefold()))


class TabOrderTest(unittest.TestCase):
    def test_main_tabs_are_in_order(self):
        labels = [label for _, label in entries(block("NAV"))]
        self.assertEqual(labels[0], "Home")
        self.assertEqual(labels, in_order(labels))

    def test_the_hub_lists_the_same_tabs_in_the_same_order(self):
        nav = json.loads((ROOT / "persona.json").read_text(encoding="utf-8"))["app"]["nav"]
        self.assertEqual([(n["route"], n["label"]) for n in nav], entries(block("NAV")))

    def test_pages_of_each_section_are_in_order(self):
        for section, listed in pages().items():
            labels = [label for _, label in listed]
            self.assertEqual(labels, in_order(labels), section)

    def test_each_section_opens_on_the_same_page(self):
        opens_on = {section: [label for ident, label in listed if ident == ""] for section, listed in pages().items()}
        self.assertEqual(opens_on, {"implement": ["Runs"], "reviews": ["Reviews"], "settings": ["General"]})
        # an address that names no page gets '', never the first of the list
        self.assertIn("const page = pages?.some(p => p.id === route.rest[0]) ? route.rest[0]! : ''", APP)
        self.assertIn("view === 'implement' && page === '' && <Builds", APP)
        self.assertIn("view === 'reviews' && page === '' && <Reviews", APP)
        self.assertNotRegex(APP, r"(NAV|PAGES|pages|items)(\.\w+|\[\w+\])?\[0\]")


if __name__ == "__main__":
    unittest.main()
