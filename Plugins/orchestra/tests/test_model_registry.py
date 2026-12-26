"""A current model version is written in one place, config/models.json: nothing else in the plugins names one."""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
PLUGINS = ROOT.parent
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import ledger, models  # noqa: E402

VERSION = re.compile(r"claude-(?:haiku|sonnet|opus|fable|mythos)-[0-9]|\b(?:haiku|sonnet|opus|fable|mythos)[ -][0-9]",
                     re.IGNORECASE)

# Changelogs and the dated documents under docs/ are in none of these, so they may name versions.
SCANNED = [f"Plugins/*/{name}" for name in ("agents", "packs", "scripts", "src", "hooks", "config", "skills",
                                            "assets", "app/src", ".claude-plugin")] \
    + ["Shared", "Ink/react/src", "Ink/mod"]
SCANNED_FILES = ["Plugins/*/README.md"]
SKIPPED_FOLDERS = {"node_modules", "__pycache__", "dist", "vendor"}

# Why each of these may name a version.
ALLOWED_PATHS = {
    "Plugins/orchestra/config/models.json": "the registry itself",
    "Plugins/orchestra/config/rates.json": "prices are listed by model id",
    "Shared/models/README.md": "shows what the formatter turns into what",
}
ALLOWED_NAMES = {
    "model_names.py": "the formatter's examples, and its copies",
    "models.ts": "the formatter in TypeScript",
    "cases.json": "the formatter's test cases",
}


def allowed(path: Path) -> bool:
    return (path.relative_to(REPO).as_posix() in ALLOWED_PATHS or path.name in ALLOWED_NAMES
            or path.name.startswith("test_"))


def scanned() -> list[Path]:
    files = [p for pattern in SCANNED_FILES for p in REPO.glob(pattern)]
    for pattern in SCANNED:
        for folder in REPO.glob(pattern):
            files += [p for p in folder.rglob("*")
                      if p.is_file() and not SKIPPED_FOLDERS & set(p.relative_to(REPO).parts)]
    return files


class RegistryTest(unittest.TestCase):
    def test_no_version_outside_the_registry(self):
        files = scanned()
        for name in ("config/models.json", "README.md", ".claude-plugin/plugin.json"):
            self.assertIn(ROOT / name, files, "the search is broken")
        found = []
        for path in files:
            if allowed(path):
                continue
            for n, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
                if VERSION.search(line):
                    found.append(f"{path.relative_to(REPO)}:{n}: {line.strip()[:120]}")
        self.assertEqual(found, [], "name the family; a version belongs in orchestra/config/models.json")

    def test_the_pattern_catches_names_typed_by_hand(self):
        for text in ("inventory (Haiku 5.5), brief, draft (Sonnet 5.5)", "sonnet 5.5", "Sonnet-5", "claude-opus-5"):
            self.assertTrue(VERSION.search(text), text)
        for text in ("the Sonnet family", "claude-{family}"):
            self.assertIsNone(VERSION.search(text), text)

    def test_every_registry_id_has_a_price(self):
        rates = ledger.load_rates()
        shipped = models.shipped()
        self.assertEqual(sorted(shipped), sorted(models.FAMILIES))
        self.assertEqual([i for i in shipped.values() if not ledger.is_known_model(rates, i)], [])
        self.assertIn("_about", json.loads(models.SHIPPED_FILE.read_text()))

    def test_every_agent_names_a_family_or_inherit(self):
        agents = [p for plugin in models.PLUGINS for p in (PLUGINS / plugin / "agents").glob("*.md")]
        self.assertTrue(agents, "no agent files found: the search is broken")
        wrong = []
        for path in agents:
            m = re.search(r"^model:\s*(\S+)", path.read_text().split("---\n")[1], re.M)
            if not m or m[1] not in (*models.FAMILIES, "inherit"):
                wrong.append(f"{path.relative_to(PLUGINS)}: {m[1] if m else 'no model line'}")
        self.assertEqual(wrong, [])


if __name__ == "__main__":
    unittest.main()
