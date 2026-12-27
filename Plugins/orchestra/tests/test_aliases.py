"""Persona aliases: `persona.json` `aliases` maps an old routine name to a new one (personas.aliases, routines.load/check)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import flows, personas, playbook, routines, settings as cfg  # noqa: E402

ROUTINE = 'description = "Made up."\ncheck = ["true"]\n'
FLOW = 'kind = "flow"\n[[step]]\nid = "t"\nrun = "{}"\n'


class Aliases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.beside = base / "plugins"
        (self.beside / "orchestra").mkdir(parents=True)
        self.data, self.project = base / "data", base / "project"
        self.data.mkdir()
        self.project.mkdir()
        for patch in (mock.patch.object(personas, "PLUGIN_ROOT", self.beside / "orchestra"),
                      mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(base / "config")})):
            patch.start()
            self.addCleanup(patch.stop)
        # fixture personas: "newco" (the new home, declares the alias) and "oldco" (the old one)
        self.persona("newco", {"aliases": {"oldco:spec": "newco:spec"}}, ["spec", "other"])
        self.persona("oldco", {}, ["keep"])
        self.switch(["newco", "oldco"])

    def persona(self, pid, extra, routine_names):
        root = self.beside / pid
        (root / "routines").mkdir(parents=True, exist_ok=True)
        words = {n: {"word": "Testing"} for n in [*routine_names, "flow"]}
        (root / "persona.json").write_text(json.dumps({"id": pid, "activities": words, **extra}))
        for n in routine_names:
            (root / "routines" / f"{n}.toml").write_text(ROUTINE)

    def switch(self, ids):
        (self.data / "settings.json").write_text(json.dumps({"personas.enabled": ids}))

    def load(self, name, **kw):
        return routines.load(name, self.project, self.data, **kw)

    def test_an_aliased_name_runs_the_new_routine_and_says_so(self):
        r = self.load("oldco:spec")
        self.assertEqual(r["name"], "newco:spec")
        self.assertEqual(r["source"], "newco")
        self.assertEqual(r["alias"], {"from": "oldco:spec", "to": "newco:spec"})
        self.assertIn("oldco:spec is now called newco:spec", r["notice"])
        self.assertNotIn("notice", self.load("newco:spec"))

    def test_the_run_notice_names_the_new_routine(self):
        self.assertIn("newco:spec", playbook.routine_lines({"routine": {
            "name": "newco:spec", "source": "newco", "skills": [], "notice": self.load("oldco:spec")["notice"]}})[1])

    def test_a_routine_that_still_has_the_old_name_wins(self):
        self.persona("oldco", {}, ["keep", "spec"])
        r = self.load("oldco:spec")
        self.assertEqual((r["name"], r["source"]), ("oldco:spec", "oldco"))
        self.assertNotIn("alias", r)

    def test_a_target_persona_that_is_switched_off_fails_naming_it_and_what_to_enable(self):
        self.switch(["oldco"])
        with self.assertRaises(routines.RoutineError) as ctx:
            self.load("oldco:spec")
        msg = str(ctx.exception)
        self.assertIn("newco", msg)
        self.assertIn("personas.enabled", msg)
        self.assertIn("now called 'newco:spec'", msg)

    def test_a_target_persona_that_is_not_installed_fails_naming_it(self):
        self.persona("oldco", {"aliases": {"oldco:gone": "ghost:gone"}}, ["keep"])
        with self.assertRaisesRegex(routines.RoutineError, "no plugin ghost"):
            self.load("oldco:gone")

    def test_a_missing_target_routine_fails(self):
        self.persona("oldco", {"aliases": {"oldco:lost": "newco:nothing"}}, ["keep"])
        with self.assertRaisesRegex(routines.RoutineError, "No routine 'newco:nothing'"):
            self.load("oldco:lost")

    def test_a_flow_that_runs_an_aliased_name_runs_the_new_routine(self):
        (self.beside / "oldco" / "routines" / "flow.toml").write_text(FLOW.format("oldco:spec"))
        table = flows.graph("oldco:flow", self.project, self.data, cfg.load_defaults())
        self.assertEqual(table["oldco:spec"]["name"], "newco:spec")
        self.assertIn("newco:spec", table["oldco:spec"]["notice"])

    def test_check_passes_a_good_alias(self):
        self.assertEqual(routines.check(self.project, self.data), [])
        self.assertEqual(routines.check(self.project, self.data, "oldco:spec"), [])

    def test_check_reports_a_bad_alias(self):
        self.persona("newco", {"aliases": {"oldco:spec": "newco:spec", "bad": "newco:other",
                                           "oldco:self": "oldco:self", "oldco:nope": "newco:missing"}}, ["spec", "other"])
        out = "\n".join(routines.check(self.project, self.data))
        self.assertIn("alias 'bad'", out)
        self.assertIn("points at itself", out)
        self.assertIn("'oldco:nope' to 'newco:missing'", out)
        self.assertNotIn("oldco:spec'", out.replace("'oldco:self'", ""))

    def test_check_reports_a_chain_and_a_loop(self):
        self.persona("newco", {"aliases": {"oldco:a": "newco:b", "newco:b": "newco:spec"}}, ["spec"])
        out = "\n".join(routines.check(self.project, self.data))
        self.assertIn("is a chain", out)
        self.persona("newco", {"aliases": {"oldco:a": "newco:b", "newco:b": "oldco:a"}}, ["spec"])
        out = "\n".join(routines.check(self.project, self.data))
        self.assertIn("is a loop", out)
        with self.assertRaises(routines.RoutineError):  # followed once, never forever
            self.load("oldco:a")

    def test_check_reports_two_personas_claiming_the_same_old_name(self):
        self.persona("oldco", {"aliases": {"oldco:spec": "oldco:keep"}}, ["keep"])
        out = "\n".join(routines.check(self.project, self.data))
        self.assertIn("claimed by more than one persona (newco, oldco)", out)
        with self.assertRaisesRegex(routines.RoutineError, "No routine 'oldco:spec'"):
            self.load("oldco:spec")  # an ambiguous alias is not followed

    def test_check_reports_an_alias_to_a_persona_that_is_switched_off(self):
        self.switch(["newco"])
        self.persona("newco", {"aliases": {"oldco:spec": "offco:spec"}}, ["spec"])
        self.persona("offco", {}, ["spec"])
        out = "\n".join(routines.check(self.project, self.data))
        self.assertIn("offco is switched off", out)

    def test_aliases_must_be_a_table_of_persona_routine_names(self):
        self.persona("newco", {"aliases": ["x"]}, ["spec"])
        self.assertIn("must be a table", "\n".join(routines.check(self.project, self.data)))
        self.persona("newco", {"aliases": {"plain": "newco:spec"}}, ["spec"])
        self.assertIn("must be <persona>:<routine>", "\n".join(routines.check(self.project, self.data)))


if __name__ == "__main__":
    unittest.main()
