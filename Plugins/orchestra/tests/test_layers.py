import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import layers  # noqa: E402


class OverlayValues(unittest.TestCase):
    def test_project_beats_user_beats_default(self):
        values, sources, refused = layers.overlay_values(
            {"a": 1, "b": 1, "c": 1},
            [("user", {"a": 2, "b": 2}, "user (u)"), ("project", {"b": 3}, "project (p)")])
        self.assertEqual(values, {"a": 2, "b": 3, "c": 1})
        self.assertEqual(sources, {"a": "user (u)", "b": "project (p)", "c": "default"})
        self.assertEqual(refused, [])

    def test_refused_value_is_reported_and_not_applied(self):
        values, sources, refused = layers.overlay_values(
            {"a": 1}, [("project", {"a": 0}, "project (p)")], accept=lambda s, k, v, cur: v >= cur[k])
        self.assertEqual(values["a"], 1)
        self.assertEqual(sources["a"], "default")
        self.assertEqual(refused, ["a"])


class OverlayEntries(unittest.TestCase):
    def test_override_replaces_and_empty_text_switches_off(self):
        g = [{"id": "g1", "text": "x"}, {"id": "g2", "text": "y"}, {"id": "g3", "text": "z"}]
        p = [{"id": "p1", "text": "x2", "overrides": "g1"}, {"id": "p2", "text": "", "overrides": "g2"}]
        merged, applied = layers.overlay_entries(g, p)
        self.assertEqual([e["id"] for e in merged], ["g3", "p1"])
        self.assertTrue(applied)

    def test_nothing_to_apply(self):
        merged, applied = layers.overlay_entries([{"id": "g1", "text": "x"}], [])
        self.assertEqual(len(merged), 1)
        self.assertFalse(applied)


class Keys(unittest.TestCase):
    def test_valid_key(self):
        self.assertTrue(layers.valid_key("my-project.1"))
        for bad in (None, "", "../x", "a/b", ".hidden"):
            self.assertFalse(layers.valid_key(bad))


if __name__ == "__main__":
    unittest.main()
