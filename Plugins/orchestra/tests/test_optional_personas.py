"""`optional_personas` in a persona.json: `routines check` keeps quiet about a plugin that is off or missing, and
running still says what to turn on."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import flows, personas, routines, settings as cfg  # noqa: E402

FLOW = 'kind = "flow"\n[[step]]\nid = "s"\n{}\n'
ITEM = 'check = ["true"]\n'
CONDUCT = 'kind = "conduct"\nunit = "item"\npersona = "{0}"\nbuild_routine = "{0}:item"\n'
NAMES = ("flow", "pack", "item", "conduct", "gated")


class OptionalPersonas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.beside = base / "plugins"
        (self.beside / "orchestra").mkdir(parents=True)
        self.data = base / "data"
        self.project = base / "project"
        self.data.mkdir()
        self.project.mkdir()
        for patch in (mock.patch.object(personas, "PLUGIN_ROOT", self.beside / "orchestra"),
                      mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(base / "config")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.meta("a", optional_personas=["b", "ghost"])
        self.meta("b")
        self.routine("b", "item", ITEM)
        self.switch(["a"])

    @staticmethod
    def write(path: Path, text: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def meta(self, pid, **keys):
        keys["activities"] = {n: {"word": "Testing"} for n in NAMES}
        self.write(self.beside / pid / "persona.json", json.dumps(keys))

    def routine(self, pid, name, text):
        self.write(self.beside / pid / "routines" / f"{name}.toml", text)

    def switch(self, ids):
        self.write(self.data / "settings.json", json.dumps({"personas.enabled": ids}))

    def check(self, name=None):
        return routines.check(self.project, self.data, name)

    def graph(self, name):
        return flows.graph(name, self.project, self.data, cfg.load_defaults())

    def test_a_flow_that_runs_the_other_plugin(self):
        self.routine("a", "flow", FLOW.format('run = "b:item"'))
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check("a:flow"), [])
        with self.assertRaisesRegex(flows.FlowError, "add 'b' to the setting personas.enabled"):
            self.graph("a:flow")
        subprocess.run(["git", "init", "-q", str(self.project)], check=True, capture_output=True)
        with self.assertRaisesRegex(flows.FlowError, "switched off"):
            flows.create(self.data, self.project, "sess", "a:flow", {}, cfg.load_defaults())

    def test_a_flow_with_a_pack_of_the_other_plugin(self):
        self.routine("a", "pack", FLOW.format('pack = "b:write"'))
        self.assertEqual(self.check(), [])
        with self.assertRaisesRegex(flows.FlowError, "switched off"):
            self.graph("a:pack")
        self.switch(["a", "b"])  # on: reported as before
        self.assertTrue(any("has no job" in p for p in self.check()))

    def test_a_plugin_that_is_not_installed(self):
        self.routine("a", "flow", FLOW.format('run = "ghost:item"'))
        self.routine("a", "pack", FLOW.format('pack = "ghost:write"'))
        self.assertEqual(self.check(), [])
        for name in ("a:flow", "a:pack"):
            with self.assertRaisesRegex(flows.FlowError, "no plugin ghost"):
                self.graph(name)

    def test_quiet_only_while_the_named_plugin_is_off(self):
        self.routine("a", "flow", FLOW.format('run = "b:nope"'))
        self.assertEqual(self.check(), [])
        self.switch(["a", "b"])
        self.assertTrue(any("No routine 'b:nope'" in p for p in self.check()))

    def test_other_plugins_are_reported_as_before(self):
        self.meta("c")
        self.routine("a", "flow", FLOW.format('run = "c:item"'))
        self.routine("c", "item", ITEM)
        self.assertTrue(any("add 'c'" in p for p in self.check()))
        # a plugin that names nothing, and the project's own flow
        self.routine("a", "flow", FLOW.format('run = "a:item"'))
        self.routine("a", "item", ITEM)
        self.routine("c", "flow", FLOW.format('run = "b:item"'))
        self.switch(["a", "c"])
        self.assertTrue(any("add 'b'" in p for p in self.check()))
        self.write(self.project / ".claude" / "orchestra" / "routines" / "mine.toml", FLOW.format('run = "b:item"'))
        self.assertTrue(any("add 'b'" in p for p in self.check("mine")))

    def test_an_alias(self):
        self.meta("a", optional_personas=["b"], aliases={"a:old": "b:item"})
        self.assertEqual(self.check(), [])
        with self.assertRaisesRegex(routines.RoutineError, "now called 'b:item'.*add 'b'"):
            routines.load("a:old", self.project, self.data)
        self.assertIn("add 'b'", self.check("a:old")[0])  # asked for by name, as running it would say

    def test_a_conduct_routine(self):
        self.routine("a", "conduct", CONDUCT.format("b"))
        self.assertEqual(self.check(), [])
        with self.assertRaisesRegex(routines.RoutineError, "add 'b'"):
            routines.load("a:conduct", self.project, self.data)

    def test_a_gate_is_never_optional(self):
        self.routine("a", "gated", ITEM + 'review_gate = "ghost ui-review"\n')
        self.assertTrue(any("Review gate 'ghost ui-review'" in p for p in self.check()))

    def test_a_wrong_value_is_ignored(self):
        self.routine("a", "flow", FLOW.format('run = "b:item"'))
        for value in ("b", {"b": True}, 3, True, None, [], [["b"]], [1, None, {}]):
            self.meta("a", optional_personas=value)
            self.assertTrue(any("add 'b'" in p for p in self.check()), value)
        for text in ("{not json", "[]", '"b"'):
            self.write(self.beside / "a" / "persona.json", text)
            self.assertTrue(any("add 'b'" in p for p in self.check()), text)


if __name__ == "__main__":
    unittest.main()
