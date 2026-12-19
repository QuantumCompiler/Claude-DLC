"""Flavor: the store, resolving, the digest, suggestions, the session-start hook and the settings."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import flavor as fl  # noqa: E402
from orchestra_core import project_key  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.data = self.base / "data"
        self.data.mkdir()

    def tearDown(self):
        self.tmp.cleanup()


class StoreTest(Base):
    def test_add_writes_a_private_file_with_the_entry_shape(self):
        e = fl.add(self.data, "global", "UI", "Compact density.", "rule", evidence="said so")
        self.assertTrue(e["id"].startswith("f-"))
        self.assertEqual((e["category"], e["strength"], e["overrides"], e["source"]), ("ui", "rule", None, "manual"))
        path = self.data / "flavor" / "global.json"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(json.loads(path.read_text())["entries"][0]["text"], "Compact density.")
        self.assertEqual(list((self.data / "flavor").glob("*.tmp")), [])

    def test_strength_defaults_to_lean(self):
        self.assertEqual(fl.add(self.data, "global", "process", "Small PRs.")["strength"], "lean")

    def test_long_or_empty_text_is_refused(self):
        with self.assertRaises(fl.FlavorError):
            fl.add(self.data, "global", "ui", "x" * 401)
        with self.assertRaises(fl.FlavorError):
            fl.add(self.data, "global", "ui", "  ")
        fl.add(self.data, "global", "ui", "x" * 400)

    def test_edit_and_remove(self):
        e = fl.add(self.data, "global", "ui", "Old.")
        fl.edit(self.data, "global", e["id"], text="New.", strength="rule")
        self.assertEqual(fl.entries(self.data)[0]["text"], "New.")
        self.assertEqual(fl.entries(self.data)[0]["strength"], "rule")
        fl.remove(self.data, "global", e["id"])
        self.assertEqual(fl.entries(self.data), [])
        with self.assertRaises(fl.FlavorError):
            fl.remove(self.data, "global", e["id"])

    def test_project_file_is_named_by_key(self):
        fl.add(self.data, "proj-1234", "ui", "Here only.")
        self.assertTrue((self.data / "flavor" / "projects" / "proj-1234.json").exists())
        with self.assertRaises(fl.FlavorError):
            fl.add(self.data, "../x", "ui", "No.")


class ResolveTest(Base):
    def test_project_adds_overrides_and_switches_off(self):
        a = fl.add(self.data, "global", "ui", "Global ui.")
        b = fl.add(self.data, "global", "process", "Global process.")
        c = fl.add(self.data, "global", "architecture", "Global arch.")
        fl.add(self.data, "p1", "ui", "Project ui.", overrides=a["id"])
        fl.add(self.data, "p1", "process", "", overrides=b["id"])
        fl.add(self.data, "p1", "code-style", "Project style.")
        texts = [e["text"] for e in fl.resolve(self.data, "p1")]
        self.assertEqual(texts, ["Project ui.", "Global arch.", "Project style."])
        self.assertEqual([e["text"] for e in fl.resolve(self.data, "other")],
                         ["Global ui.", "Global arch.", "Global process."])
        self.assertEqual(c["category"], "architecture")

    def test_category_order_puts_others_last(self):
        for cat in ("zeta", "process", "code-style", "architecture", "ui"):
            fl.add(self.data, "global", cat, f"{cat} text.")
        self.assertEqual([e["category"] for e in fl.resolve(self.data)],
                         ["ui", "architecture", "code-style", "process", "zeta"])

    def test_override_of_a_missing_global_is_refused(self):
        with self.assertRaises(fl.FlavorError):
            fl.add(self.data, "p1", "ui", "x", overrides="f-none")


class DigestTest(Base):
    def test_empty_is_empty_string(self):
        self.assertEqual(fl.digest(self.data, "p1"), "")

    def test_digest_lists_by_category_and_asks_for_suggestions(self):
        fl.add(self.data, "global", "ui", "Compact.", "rule")
        fl.add(self.data, "global", "architecture", "Small modules.")
        text = fl.digest(self.data, None)
        self.assertIn("UI: [rule] Compact.", text)
        self.assertIn("Architecture: [lean] Small modules.", text)
        self.assertLess(text.index("UI:"), text.index("Architecture:"))
        self.assertIn("flavor suggest", text)
        self.assertNotIn("flavor suggest", fl.digest(self.data, None, suggest_from_session=False))

    def test_cap_keeps_rules_then_newest_leans_and_counts_the_rest(self):
        fl.add(self.data, "global", "ui", "Rule one.", "rule")
        for i in range(30):
            fl.add(self.data, "global", "process", f"Lean number {i} " + "word " * 10)
        text = fl.digest(self.data, None, max_chars=600, suggest_from_session=False)
        self.assertLessEqual(len(text), 600)
        self.assertIn("Rule one.", text)
        self.assertRegex(text, r"\(\d+ more left out")

    def test_project_overrides_note(self):
        fl.add(self.data, "global", "ui", "G.")
        fl.add(self.data, "p1", "ui", "P.")
        self.assertIn("(Project overrides applied.)", fl.digest(self.data, "p1"))
        self.assertNotIn("Project overrides", fl.digest(self.data, "p2"))


class SuggestionTest(Base):
    def test_repeat_raises_count(self):
        s, outcome = fl.suggest(self.data, "global", "ui", "Use soft surfaces.")
        self.assertEqual((outcome, s["count"], s["status"], s["scope"]), ("added", 1, "pending", "global"))
        s, outcome = fl.suggest(self.data, "global", "ui", "use  soft surfaces.")
        self.assertEqual((outcome, s["count"]), ("counted", 2))
        self.assertEqual(len(fl.suggestions(self.data)), 1)

    def test_accept_moves_it_into_entries(self):
        s, _ = fl.suggest(self.data, "p1", "ui", "Flat.")
        e = fl.accept(self.data, s["id"], strength="rule")
        self.assertEqual(fl.suggestions(self.data), [])
        self.assertEqual(fl.entries(self.data, "p1")[0]["id"], e["id"])
        self.assertEqual(e["strength"], "rule")
        with self.assertRaises(fl.FlavorError):
            fl.accept(self.data, s["id"])

    def test_dismissed_is_kept_and_not_suggested_again(self):
        s, _ = fl.suggest(self.data, "global", "ui", "No gradients.")
        fl.dismiss(self.data, s["id"])
        again, outcome = fl.suggest(self.data, "global", "ui", "No gradients.")
        self.assertEqual((outcome, again["status"]), ("dismissed", "dismissed"))
        self.assertEqual(fl.suggestions(self.data, status="pending"), [])
        self.assertEqual(len(fl.suggestions(self.data)), 1)


class CliAndHookTest(Base):
    def setUp(self):
        super().setUp()
        self.project = self.base / "proj"
        self.project.mkdir()
        self.env = {k: v for k, v in os.environ.items() if k != "ORCHESTRA"}
        self.env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_PROJECT_DIR=str(self.project))
        self.key = project_key.identify(self.project.resolve())["key"]

    def cli(self, *argv):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "orchestra.py"), *argv],
                              capture_output=True, text=True, env=self.env)

    def hook(self):
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), "session-start"],
                             input=json.dumps({"session_id": "s1", "cwd": str(self.project)}),
                             capture_output=True, text=True, env=self.env)
        self.assertFalse((self.data / "hook-errors.log").exists())
        return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None

    def test_commands_round_trip(self):
        r = self.cli("flavor", "add", "--category", "ui", "--text", "Compact.", "--strength", "rule")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.cli("flavor", "add", "--category", "ui", "--text", "x" * 401).returncode, 1)
        listed = json.loads(self.cli("flavor", "list", "--json").stdout)
        self.assertEqual(listed["entries"][0]["text"], "Compact.")
        self.assertEqual(self.cli("flavor", "suggest", "--category", "process", "--text", "Small PRs.",
                                  "--project").returncode, 0)
        pending = json.loads(self.cli("flavor", "list", "--project", "--json").stdout)
        self.assertEqual(pending["scope"], self.key)
        sid = pending["suggestions"][0]["id"]
        self.assertEqual(self.cli("flavor", "accept", sid).returncode, 0)
        preview = json.loads(self.cli("flavor", "preview", "--project", "--json").stdout)
        self.assertIn("Small PRs.", preview["digest"])
        self.assertIn("Compact.", preview["digest"])
        self.assertEqual(preview["chars"], len(preview["digest"]))
        self.cli("flavor", "suggest", "--category", "ui", "--text", "No gradients.")
        sid = json.loads(self.cli("flavor", "list", "--json").stdout)["suggestions"][0]["id"]
        self.assertEqual(self.cli("flavor", "dismiss", sid).returncode, 0)
        self.assertIn("dismissed", self.cli("flavor", "suggest", "--category", "ui", "--text", "No gradients.").stdout)

    def test_hook_prints_the_digest_only_when_enabled_and_not_empty(self):
        self.assertIsNone(self.hook())
        fl.add(self.data, "global", "ui", "Compact.", "rule")
        out = self.hook()
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("Compact.", out["additionalContext"])
        (self.data / "settings.json").write_text(json.dumps({"flavor.enabled": False}))
        self.assertIsNone(self.hook())
        self.assertEqual(self.cli("flavor", "suggest", "--category", "ui", "--text", "Nope.").returncode, 1)

    def test_hook_survives_a_damaged_store(self):
        (self.data / "flavor").mkdir()
        (self.data / "flavor" / "global.json").write_text("{not json")
        self.assertIsNone(self.hook())


class SettingsTest(Base):
    def test_flavor_settings_and_their_kinds(self):
        values = cfg.load(self.data)["values"]
        self.assertIs(values["flavor.enabled"], True)
        self.assertEqual(values["flavor.max_chars"], 1500)
        self.assertIs(values["flavor.suggest_from_session"], True)
        defaults = cfg.load_defaults()
        self.assertEqual(cfg.kind(defaults["flavor.enabled"]), "bool")
        self.assertEqual(cfg.kind(defaults["flavor.max_chars"]), "int")
        self.assertEqual(cfg.kind(defaults["flavor.suggest_from_session"]), "bool")


if __name__ == "__main__":
    unittest.main()
