"""A stage pack's max_usd caps a build of it, and --max-usd raises it for one run."""

import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
from orchestra_core import packs, playbook, stages  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402
from test_build import RULES, SETTINGS, make_repo  # noqa: E402


class StagePackCapTest(unittest.TestCase):
    def test_ateliers_design_pack_is_capped_at_two_dollars(self):
        self.assertEqual(stages.load("atelier:design")["max_usd"], "2")

    def test_a_pack_without_a_cap_has_none(self):
        self.assertIsNone(stages.load("charter:write")["max_usd"])

    def test_a_run_takes_the_flag_else_the_lower_of_the_pack_and_the_user(self):
        # (the user's playbook.max_usd, the budget gate's mode and cap_usd, --max-usd) -> a build's cap, pack cap 2
        cases = [
            ((0, "off", 0, None), "2"),     # only the pack
            ((10, "off", 0, None), "2"),    # the pack is lower
            ((1, "off", 0, None), "1"),     # the user is lower: the pack never raises it
            ((2, "off", 0, None), "2"),
            ((0, "enforce", 1, None), "1"),  # the gate's cap is the user's limit when playbook.max_usd is 0
            ((0, "ask", 9, None), "2"),
            ((0, "warn", 1, None), "2"),    # warn only warns
            ((10, "enforce", 1, None), "2"),  # playbook.max_usd outranks the gate's cap, as before
            ((1, "off", 0, "5"), "5"),      # the flag raises one run
            ((10, "off", 0, "0.5"), "0.5"),
            ((1, "off", 0, "0"), None),     # 0 removes the pack's and the playbook's limits
            ((0, "enforce", 7, "0"), "7"),  # but not the budget gate's
            ((0, "enforce", 1, "5"), "5"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo, data = make_repo(base), base / "data"
            data.mkdir()
            (base / "rules.md").write_text(RULES)
            for (user, mode, gate, flag), want in cases:
                values = {**SETTINGS, "playbook.max_usd": user, "gates.budget.mode": mode, "gates.budget.cap_usd": gate}
                argv = ["--pack", "atelier:design", "--rules", str(base / "rules.md")]
                argv += ["--max-usd", flag] if flag is not None else []
                with self.subTest(user=user, mode=mode, gate=gate, flag=flag):
                    self.assertEqual(playbook.start_build(data, "s1", repo, argv, values)["max_usd"], want)
                    # a job pack run ranks them the same way
                    with mock.patch.object(cfg, "load", return_value={"values": values}):
                        self.assertEqual(packs.run_cap(data, 2, flag, repo), want)

    def test_a_pack_with_no_cap_leaves_the_users_limit(self):
        self.assertEqual(playbook.default_cap(None, {"playbook.max_usd": 10}), "10")
        self.assertIsNone(playbook.default_cap(None, {"playbook.max_usd": 0}))


if __name__ == "__main__":
    unittest.main()
