"""Tests for model_names.py (over cases.json) and for the copies sync.py writes."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import model_names  # noqa: E402
import sync  # noqa: E402

COPIES = ("Plugins/orchestra/scripts/orchestra_core", "Plugins/foundry/scripts/counsel_core", "Plugins/compass/scripts")


def run(*argv):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return sync.main(list(argv))


class ModelNamesTest(unittest.TestCase):
    def test_cases(self):
        for value, name in json.loads((HERE / "cases.json").read_text()):
            with self.subTest(value=value):
                self.assertEqual(model_names.model_name(value), name)

    def test_model_with_id(self):
        both = model_names.model_with_id
        self.assertEqual(both("claude-sonnet-5-6"), "Sonnet 5.6 (claude-sonnet-5-6)")
        for value in ("sonnet", "opus[1m]", "inherit", "<synthetic>", "", None):
            self.assertEqual(both(value), value)


class SyncTest(unittest.TestCase):
    def test_write_then_check(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(run(folder, "--check"), 1)  # missing
            self.assertEqual(run(folder), 0)
            self.assertEqual(run(folder, "--check"), 0)
            copy = Path(folder) / "model_names.py"
            copy.write_text(copy.read_text() + "# edited\n")
            self.assertEqual(run(folder, "--check"), 1)

    def test_usage(self):
        self.assertEqual(run(), 2)

    def test_plugin_copies_are_current(self):
        for folder in COPIES:
            with self.subTest(folder=folder):
                self.assertEqual(run(str(HERE.parents[1] / folder), "--check"), 0)


if __name__ == "__main__":
    unittest.main()
