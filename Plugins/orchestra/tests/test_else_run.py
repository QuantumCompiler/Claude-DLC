"""A flow step's `else_run`: used when `run`'s routine cannot be loaded (persona not installed or off)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import test_aliases  # noqa: E402
from orchestra_core import flows, routines  # noqa: E402

STEP = 'kind = "flow"\n[[step]]\nid = "t"\nrun = "newco:other"\nelse_run = "oldco:keep"\n'


class ElseRun(test_aliases.Aliases):
    def chosen(self):
        self.persona("oldco", {}, ["keep", "flow"])
        (self.beside / "oldco" / "routines" / "flow.toml").write_text(STEP)
        table = flows.graph("oldco:flow", self.project, self.data, {"flows.max_depth": 5})
        return table["oldco:flow"]["step"][0]["run"], table

    def test_run_is_used_when_its_persona_is_on(self):
        self.assertEqual(self.chosen()[0], "newco:other")

    def test_else_run_is_used_when_its_persona_is_off(self):
        self.switch(["oldco"])
        self.assertEqual(self.chosen()[0], "oldco:keep")

    def test_else_run_is_used_when_its_persona_is_not_installed(self):
        import shutil
        shutil.rmtree(self.beside / "newco")
        self.assertEqual(self.chosen()[0], "oldco:keep")

    def test_else_run_alone_is_refused(self):
        with self.assertRaisesRegex(routines.RoutineError, "only with run"):
            routines.parse_routine('name = "f"\nkind = "flow"\n[[step]]\nid = "a"\ncheck = ["true"]\nelse_run = "x:y"\n')


if __name__ == "__main__":
    unittest.main()
