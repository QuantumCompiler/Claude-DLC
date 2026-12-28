"""Activity words: each persona declares its own in `persona.json` (personas.words, titles, routines.check)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import drafter, personas, routines, titles  # noqa: E402


class Shipped(unittest.TestCase):
    def test_the_built_in_words_are_declared_the_same(self):
        for pid, table in titles.WORDS.items():
            if not (ROOT.parent / pid / "persona.json").is_file():
                continue
            declared = personas.words(pid)
            for activity, word in table.items():
                with self.subTest(activity=f"{pid}:{activity}"):
                    self.assertEqual(declared.get(activity), word)


class Installed(unittest.TestCase):
    """A made-up plugin that is only installed: Orchestra has never heard of it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "plugins" / "orchestra").mkdir(parents=True)
        self.plugin, self.data, self.project = base / "cache" / "gardener", base / "data", base / "project"
        for folder in (self.plugin, self.data, self.project):
            folder.mkdir(parents=True)
        config = base / "config"
        (config / "plugins").mkdir(parents=True)
        (config / "plugins" / "installed_plugins.json").write_text(json.dumps(
            {"version": 2, "plugins": {"gardener@market": [{"installPath": str(self.plugin)}]}}))
        for patch in (mock.patch.object(personas, "PLUGIN_ROOT", base / "plugins" / "orchestra"),
                      mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config)})):
            patch.start()
            self.addCleanup(patch.stop)
        (self.data / "settings.json").write_text(json.dumps({"personas.enabled": ["gardener"]}))
        self.declare({"prune": {"word": "Pruning", "tools": ["WebSearch"]}})

    def declare(self, activities=None, **more):
        meta = {"id": "gardener", "title": "Gardener", **more}
        if activities is not None:
            meta["activities"] = activities
        (self.plugin / "persona.json").write_text(json.dumps(meta))

    def test_title_words_and_tools(self):
        self.assertEqual(titles.lead("gardener"), "Gardener Lead")
        self.assertEqual(titles.drafter("gardener", "7", "prune"), "Gardener Drafter - 7 Pruning")
        self.assertEqual(drafter.activity_tools("gardener:prune"), ["WebSearch"])
        self.assertIn("gardener:prune", titles.known())

    def test_a_plugin_that_declares_words_gets_no_built_in_one(self):
        with mock.patch.dict(titles.WORDS, {"gardener": {"test": "Testing"}}):
            with self.assertRaisesRegex(titles.TitleError, "gardener:prune"):
                titles.activity_word("gardener", "test")

    def test_an_installed_plugin_takes_a_common_word_it_does_not_list(self):
        self.assertEqual(titles.activity_word("gardener", "fix"), "Fixing")
        self.assertEqual(drafter.activity_tools("gardener:fix"), [])
        with self.assertRaises(titles.TitleError):
            titles.activity_word("gardner", "fix")  # a typo names no plugin

    def test_the_built_in_words_serve_a_plugin_that_declares_none(self):
        with mock.patch.dict(titles.WORDS, {"gardener": {"fix": "Fixing"}}):
            for activities in (None, {}, {"prune": {"tools": ["WebSearch"]}}):
                self.declare(activities)
                self.assertEqual(titles.activity_word("gardener", "fix"), "Fixing")
                self.assertIn("gardener:fix", titles.known())

    def test_what_counts_as_a_word(self):
        for word, usable in (("Pruning", True), ("Re-potting", True), ("a" * 20, True), ("a" * 21, False),
                             ("Two words", False), ("", False), ("-", False), ("R2", False), (3, False)):
            self.declare({"prune": {"word": word}})
            self.assertEqual("prune" in personas.words("gardener"), usable, word)

    def test_check_names_every_job_and_routine_without_a_word(self):
        (self.plugin / "routines").mkdir()
        (self.plugin / "routines" / "weed.toml").write_text('check = ["true"]\n')
        for activities in (None, {"prune": {"word": "Two words"}}):
            self.declare(activities, jobs={"prune": "packs/prune.json"}, routines={"water": "Waters"})
            out = routines.check(self.project, self.data)
            self.assertEqual(len(out), 3, out)
            for name in ("prune", "water", "weed"):
                self.assertTrue(any(f"Persona 'gardener': {name!r}" in p for p in out), out)
        one = routines.check(self.project, self.data, "gardener:weed")
        self.assertEqual(len(one), 1, one)
        self.assertIn("'weed'", one[0])
        self.declare({n: {"word": "Pruning"} for n in ("prune", "water", "weed")},
                     jobs={"prune": "packs/prune.json"}, routines={"water": "Waters"})
        self.assertEqual(routines.check(self.project, self.data), [])


if __name__ == "__main__":
    unittest.main()
