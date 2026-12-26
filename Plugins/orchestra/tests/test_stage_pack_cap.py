"""A stage pack's max_usd caps a build of it, and --max-usd raises it for one run."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from orchestra_core import playbook, stages  # noqa: E402
from test_build import RULES, SETTINGS, make_repo  # noqa: E402


class StagePackCapTest(unittest.TestCase):
    def test_ateliers_design_pack_is_capped_at_two_dollars(self):
        self.assertEqual(stages.load("atelier:design")["max_usd"], "2")

    def test_a_pack_without_a_cap_has_none(self):
        self.assertIsNone(stages.load("charter:write")["max_usd"])

    def test_a_build_takes_the_flag_then_the_pack_then_the_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo, data = make_repo(base), base / "data"
            data.mkdir()
            (base / "rules.md").write_text(RULES)

            def cap(*extra, pack="atelier:design"):
                argv = ["--pack", pack, "--rules", str(base / "rules.md"), *extra]
                return playbook.start_build(data, "s1", repo, argv, {**SETTINGS, "playbook.max_usd": 10})["max_usd"]

            self.assertEqual(cap(), "2")
            self.assertEqual(cap("--max-usd", "5"), "5")
            self.assertIsNone(cap("--max-usd", "0"))
            self.assertEqual(cap(pack="charter:write"), "10")


if __name__ == "__main__":
    unittest.main()
