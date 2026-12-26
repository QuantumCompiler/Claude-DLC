"""Every model a plugin names has a price in rates.json, so a run on it is priced and not only estimated."""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGINS = ROOT.parent
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import ledger  # noqa: E402

FULL_ID = re.compile(r"claude-[a-z]+-[0-9][0-9-]*[0-9]|claude-[a-z]+-[0-9]")


def named_models() -> dict[str, list[str]]:
    """{model id: [where it is named]} across the model registry, agents' front matter, packs and Orchestra's default
    settings. Family names and `inherit` are left out: a family's id is the registry's."""
    found: dict[str, list[str]] = {}

    def add(value, where):
        if isinstance(value, str) and FULL_ID.fullmatch(value):
            found.setdefault(value, []).append(where)

    for agent in PLUGINS.glob("*/agents/*.md"):
        match = re.search(r"^model:\s*(\S+)", agent.read_text().split("---\n")[1], re.M)
        if match:
            add(match[1], str(agent.relative_to(PLUGINS)))

    def walk(node, where):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("model", "default_model"):
                    add(value, where)
                walk(value, where)
        elif isinstance(node, list):
            for value in node:
                walk(value, where)

    for family, model in json.loads((ROOT / "config" / "models.json").read_text())["families"].items():
        add(model, f"orchestra/config/models.json {family}")
    for pack in PLUGINS.glob("*/packs/*.json"):
        walk(json.loads(pack.read_text()), str(pack.relative_to(PLUGINS)))
    for key, spec in json.loads((ROOT / "config" / "settings.default.json").read_text()).items():
        if isinstance(spec, dict):
            add(spec.get("default"), f"orchestra/config/settings.default.json {key}")
    return found


class ModelPricesTest(unittest.TestCase):
    def test_every_named_model_has_a_price(self):
        rates = ledger.load_rates()
        found = named_models()
        self.assertTrue(found, "no model ids found: the search is broken")
        missing = {model: where for model, where in found.items() if not ledger.is_known_model(rates, model)}
        self.assertEqual(missing, {}, "add their prices to config/rates.json from the pricing page")

    def test_a_registry_model_is_seen(self):
        self.assertIn("claude-opus-5-6", named_models())


if __name__ == "__main__":
    unittest.main()
