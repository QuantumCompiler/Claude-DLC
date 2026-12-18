"""What a persona's app reads and writes of the engine: orchestra_core/appdata.py."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import appdata, routines  # noqa: E402

ROUTINE = 'name = "item"\nkind = "build"\nskills = ["style"]\ncheck = ["true"]\n'
SKILL = "---\nname: style\napplies: house style\n---\n# Style\n## Rules\nKeep it plain.\n"
RULES = "# Item\n## Job\nDo it.\n## Files\na.py\n## Check\ntrue\n"


class AppData(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.project = Path(tmp.name) / "project"
        self.data.mkdir()
        self.project.mkdir()

    def save(self, kind, name, text):
        return appdata.save(self.data, self.project, kind, {"name": name, "text": text})

    def test_what_is_saved_is_listed_and_the_engine_reads_it(self):
        self.assertIn("path", self.save("build-skill", "style", SKILL))
        self.assertIn("path", self.save("build-routine", "item", ROUTINE))
        self.assertIn("path", self.save("rules", "item", RULES))
        got = appdata.library(self.data, self.project)
        self.assertEqual([(x["name"], x["source"], x["problem"]) for x in got["routines"]], [("item", "yours", "")])
        self.assertEqual(got["skills"][0]["description"], "house style")
        self.assertEqual(got["rules"][0]["title"], "Item")
        self.assertEqual(routines.load("item", self.project, self.data, kind="build")["skills"], ["style"])

    def test_a_draft_with_a_problem_is_not_saved(self):
        for kind, name, text, why in (
                ("build-routine", "item", ROUTINE, "no implementation skill named style"),
                ("build-routine", "x", 'name = "x"\n', "needs a check"),
                ("build-skill", "other", SKILL, "must be the draft's name"),
                ("rules", "r", "# R\n## Job\nDo it.\n", "## Files"),
                ("rules", "../r", RULES, "needs a name")):
            with self.subTest(kind=kind, why=why):
                self.assertIn(why, "; ".join(appdata.check(self.data, self.project, kind, {"name": name, "text": text})["problems"]))
                self.assertIn("error", self.save(kind, name, text))
        self.assertEqual(list(self.data.rglob("*.*")), [])

    def test_one_build_routine_is_the_default(self):
        self.save("build-skill", "style", SKILL)
        self.save("build-routine", "item", ROUTINE)
        self.assertEqual(appdata.library(self.data, self.project)["default"], "")
        self.assertEqual(appdata.set_default(self.data, self.project, "item"), {"default": "item"})
        self.assertIn("error", appdata.set_default(self.data, self.project, "nope"))
        self.assertEqual(appdata.library(self.data, self.project)["default"], "item")
        self.assertEqual(appdata.set_default(self.data, self.project, ""), {"default": ""})

    def test_the_old_names_still_read_and_the_default_key_moves(self):
        r = routines.parse_routine('name = "a"\nkind = "implementation"\ncheck = ["true"]\n')
        self.assertEqual(r["kind"], "build")  # the engine's own word; "build" in a file is read the same
        c = routines.parse_routine('name = "c"\nkind = "conduct"\nunit = "item"\nimplementation_routine = "a"\n'
                                   '[[units]]\nname = "u"\nimplementation_routine = "a"\n')
        self.assertEqual(c["build_routine"], "a")
        self.assertEqual(c["units"][0]["build_routine"], "a")
        (self.data / "app-defaults.json").write_text('{"build_routine": "item"}\n')
        self.assertEqual(appdata.default_routine(self.data, None), "item")
        self.assertEqual(json.loads((self.data / "app-defaults.json").read_text()), {"implementation_routine": "item"})
        (self.project / ".claude" / "orchestra").mkdir(parents=True)
        (self.project / ".claude" / "orchestra" / "defaults.json").write_text('{"build_routine": "p"}')
        self.assertEqual(appdata.project_default(self.project), "p")

    def test_nothing_is_written_over(self):
        self.save("rules", "item", RULES)
        self.assertIn("already", self.save("rules", "item", RULES.replace("Do it", "Do another"))["error"])
        self.assertIn("Do it", (self.data / "rules" / "item.md").read_text())

    def test_a_run_is_running_only_while_its_state_is_fresh(self):
        state = {"rules": {"title": "Item"}, "kind": "build", "run_id": "r1", "started": "2026-12-16T00:00:00Z",
                 "project": str(self.project), "done": False}
        folder = self.data / "playbook"
        folder.mkdir()
        (folder / "s1.json").write_text(json.dumps(state))
        self.assertTrue(appdata.runs(self.data)["runs"][0]["running"])
        old = time.time() - appdata.RUNNING_S - 60
        os.utime(folder / "s1.json", (old, old))
        self.assertFalse(appdata.runs(self.data)["runs"][0]["running"])
        self.assertEqual(appdata.run(self.data, "s1", "r1")["run"]["title"], "Item")
        self.assertIn("error", appdata.run(self.data, "s1", "nope"))

    def test_the_command_prints_one_object(self):
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "orchestra.py"), "--data", str(self.data), "app-data",
                            "runs"], capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(p.stdout), {"runs": []}, p.stderr)


if __name__ == "__main__":
    unittest.main()
