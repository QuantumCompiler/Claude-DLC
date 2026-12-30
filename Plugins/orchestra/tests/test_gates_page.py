"""The app's Gates page: its lists against the settings, and the facts its lines state against the gates' code."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import gates  # noqa: E402

PAGE = (ROOT / "app" / "src" / "views" / "Gates.tsx").read_text()
DEFAULTS = json.loads((ROOT / "config" / "settings.default.json").read_text())["settings"]


def block(start: str) -> str:
    """The page's source from the line that starts a constant to the line that closes it."""
    found = re.search(rf"^const {start}\b.*?^[\]}}]$", PAGE, re.M | re.S)
    assert found, start
    return found.group(0)


def settings_lists() -> dict:
    out = {}
    for gate, common, rare in re.findall(r"^  (\w+): \{ common: \[(.*?)\], rare: \[(.*?)\] \},$", block("SETTINGS"), re.M):
        out[gate] = (re.findall(r"'(\w+)'", common), re.findall(r"'(\w+)'", rare))
    return out


def gate_keys() -> dict:
    """{gate: its settings by the last part of the key, the mode and the resource caps left out}."""
    out: dict = {}
    for key in DEFAULTS:
        parts = key.split(".")
        if parts[0] == "gates" and len(parts) == 3 and parts[2] != "mode":
            out.setdefault(parts[1], set()).add(parts[2])
    return out


class PageListsTest(unittest.TestCase):
    def test_every_gate_has_one_row_in_one_group(self):
        ids = re.findall(r"^    id: '(\w+)'", block("GATES"), re.M)
        self.assertEqual(sorted(ids), sorted(gates.KNOWN))
        grouped = [g for names in re.findall(r"gates: \[(.*?)\]", block("GROUPS")) for g in re.findall(r"'(\w+)'", names)]
        front = re.findall(r"'(\w+)'", re.search(r"^const FRONT = \[(.*?)\]$", PAGE, re.M).group(1))
        self.assertEqual(sorted(front + grouped), sorted(gates.KNOWN))

    def test_every_setting_is_placed_once(self):
        lists, keys = settings_lists(), gate_keys()
        self.assertEqual(set(lists), set(keys))
        for gate, names in keys.items():
            common, rare = lists[gate]
            self.assertEqual(sorted(common + rare), sorted(names), gate)

    def test_every_setting_has_a_plain_name(self):
        labelled = set(re.findall(r"'(gates\.[\w.]+)':", block("LABELS")))
        wanted = {k for k in DEFAULTS if k.startswith("gates.") and k.count(".") >= 2 and not k.endswith(".mode")}
        self.assertEqual(wanted - labelled, set())

    def test_the_shown_names_change_no_stored_value(self):
        self.assertIn("off: 'Off', warn: 'Warn', ask: 'Ask', enforce: 'Block'", PAGE)
        self.assertIn("['off', 'warn', 'ask', 'enforce']", PAGE)
        for shown in ("'Merge'","'Heavy work'", "'Questions'"):
            self.assertIn(f"name: {shown}", PAGE)


class PageFactsTest(unittest.TestCase):
    """What a row says a mode does, checked against the gate that decides it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def decide(self, gate: str, event: dict, mode: str, **more):
        settings = {k: v["default"] for k, v in DEFAULTS.items()}
        settings[f"gates.{gate}.mode"] = mode
        settings.update(more)
        ctx = SimpleNamespace(settings=settings, data_dir=self.base, project=self.base, session="s", nested=False)
        return gates.evaluate(gate, event, ctx).action

    def test_questions_never_stops_a_tool(self):
        event = {"tool": "Bash", "input": {"command": "git reset --hard"}}
        for mode in ("off", "warn", "ask", "enforce"):
            self.assertEqual(self.decide("question", event, mode), "allow", mode)

    def test_off_and_warn_stop_nothing(self):
        for gate, event in (("destructive", {"tool": "Bash", "input": {"command": "git reset --hard"}}),
                            ("config", {"tool": "Edit", "input": {"file_path": "CLAUDE.md"}}),
                            ("outward", {"tool": "Bash", "input": {"command": "npm publish"}})):
            found = [self.decide(gate, event, mode) for mode in ("off", "warn", "ask", "enforce")]
            self.assertEqual(found, ["allow", "warn", "ask", "deny"], gate)

    def test_outward_block_still_allows_what_a_choice_allows(self):
        event = {"tool": "Bash", "input": {"command": "npm publish"}}
        self.assertEqual(self.decide("outward", event, "enforce", **{"gates.outward.publish": "allow"}), "allow")

    def test_destructive_in_a_worktree(self):
        (self.base / ".git").write_text("gitdir: elsewhere\n")
        event = {"tool": "Bash", "input": {"command": "git reset --hard"}}
        self.assertEqual(self.decide("destructive", event, "enforce"), "allow")


if __name__ == "__main__":
    unittest.main()
