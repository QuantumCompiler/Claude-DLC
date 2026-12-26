"""People see a model's name ("Opus 5.5"), never a raw id.

Two checks. The first runs the functions that print text for people, with fixture ids: an id may appear only in
parentheses right after its name, for text where someone must type or copy it.

The second reads the app's source (app/src). To satisfy it:
- label an option built from a list of model ids with `label: modelName(m)`, never `label: m`;
- never strip "claude-" by hand: use `modelName` (app/src/views/costsView.ts re-exports Ink's);
- in a .tsx file, a line that reads `by_model_usd` or `tokens_by_model_kind` passes it through `modelName`,
  `byModelName` or `kindsByModelName` on that line (`Object.values`, which drops the ids, is fine too).
"""

import contextlib
import io
import re
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestra  # noqa: E402
from orchestra_core import conduct, ledger, packs, runner  # noqa: E402
from orchestra_core import digest as dg  # noqa: E402
from orchestra_core.model_names import model_name  # noqa: E402

RAW_ID = re.compile(r"claude-[a-z]+-[0-9][a-z0-9-]*")

ID_LABEL = re.compile(r"(?:models|MODELS|ids|IDS)\b[^\n]*?\.map\(\s*\(?\s*(\w+)\b[^\n]*?\blabel:\s*\1\b(?!\s*[.(\[])")
STRIPPED = re.compile(r"replace\(\s*/\^claude-/")
MODEL_MAP = re.compile(r"\b(?:by_model_usd|tokens_by_model_kind)\b")
NAMED = re.compile(r"\b(?:modelName|byModelName|kindsByModelName)\(|\bObject\.values\(|\bby_model_usd: \{\}")


class PrintedTextTest(unittest.TestCase):
    def assertNamed(self, text):
        for m in RAW_ID.finditer(text):
            before, after = text[:m.start()], text[m.end():]
            self.assertTrue(before.endswith(f"{model_name(m[0])} (") and after.startswith(")"),
                            f"raw model id {m[0]} in: {text}")

    def test_cost_breakdown_shows_names_and_merges_them(self):
        ids = ["claude-opus-5-5", "claude-haiku-4-5", "claude-haiku-4-5-20251001"]
        b = ledger.Breakdown(
            total=Decimal(5), calls=3, by_model=dict(zip(ids, (Decimal(3), Decimal(1), Decimal(1)))),
            by_agent={"main": {"models": {ids[0]}, "cost": Decimal(3)},
                      "foundry:inventory": {"models": set(ids[1:]), "cost": Decimal(2)}},
            by_kind={"input": Decimal(5)}, tokens_by_kind={"input": 10})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            orchestra._print_breakdown(b)
        text = out.getvalue()
        self.assertNamed(text)
        by_model = text.split("By agent:")[0]
        self.assertEqual(by_model.count("Haiku 4.5"), 1)
        self.assertIn("$2.00", by_model)

    def test_ledger_unknown_model_error(self):
        with self.assertRaises(ledger.LedgerError) as caught:
            ledger.model_rates(ledger.load_rates(), "claude-nimbus-9")
        self.assertNamed(str(caught.exception))
        self.assertIn("Nimbus 9 (claude-nimbus-9)", str(caught.exception))

    def test_conduct_lines(self):
        routine = {"name": "r", "unit": "release", "conductor_model": "claude-sonnet-5-5"}
        for session in ("claude-opus-5-5", "claude-sonnet-5-5", None):
            with self.subTest(session=session):
                self.assertNamed("\n".join(conduct.routine_lines(routine, "", session)))

    def test_digest_model_setting_error(self):
        with self.assertRaises(dg.DigestRequestError) as caught:
            dg.model_override("reader", "claude-opus-5-5")
        self.assertNamed(str(caught.exception))

    def test_pack_estimate_note(self):
        priced = {"usd": Decimal(1), "estimated_usd": Decimal(1), "estimated": ["s1"], "unknown": []}
        with mock.patch.object(runner, "price_sessions", return_value=priced), \
                mock.patch.object(runner, "unpriced_models", return_value=["claude-nimbus-9"]):
            note = packs.cost_report({"sessions": [{"session": "s1"}]})["cost_note"]
        self.assertNamed(note)
        self.assertIn("Nimbus 9 (claude-nimbus-9)", note)


class AppSourceTest(unittest.TestCase):
    def test_no_model_id_is_rendered_directly(self):
        sources = sorted((ROOT / "app" / "src").rglob("*.ts*"))
        self.assertTrue(sources, "no app sources found: the search is broken")
        found = []
        for path in sources:
            for n, line in enumerate(path.read_text().splitlines(), 1):
                raw_map = path.suffix == ".tsx" and MODEL_MAP.search(line) and not NAMED.search(line)
                if ID_LABEL.search(line) or STRIPPED.search(line) or raw_map:
                    found.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()}")
        self.assertEqual(found, [], "a model id would be shown raw: see this file's docstring")

    def test_the_check_sees_each_mistake(self):
        self.assertTrue(ID_LABEL.search("options={models.map(m => ({ value: m, label: m }))}"))
        self.assertFalse(ID_LABEL.search("options={models.map(m => ({ value: m, label: modelName(m) }))}"))
        self.assertTrue(STRIPPED.search("id.replace(/^claude-/, '')"))


if __name__ == "__main__":
    unittest.main()
