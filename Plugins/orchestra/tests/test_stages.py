"""Stage packs (orchestra_core/stages.py): the engine runs another plugin's agents and prompts, here a made-up one."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import stages  # noqa: E402


class StagePacks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base / "toy"
        (self.root / "prompts").mkdir(parents=True)
        (self.root / "prompts" / "inventory.md").write_text("look at $source for $what\n")
        (self.root / "persona.json").write_text(json.dumps({"jobs": {"build": "build.json"}}))
        self.pack = {"agents": {"inventory": "look", "draft": "write", "step_up": "write-more", "review": "judge"},
                     "prompts": "prompts"}
        self.save()
        config = base / "config"
        (config / "plugins").mkdir(parents=True)
        (config / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"plugins": {"toy@here": [{"installPath": str(self.root)}]}}))
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config)})
        env.start()
        self.addCleanup(env.stop)

    def save(self):
        (self.root / "build.json").write_text(json.dumps(self.pack))

    def test_agents_and_templates_are_the_plugins(self):
        stage = stages.load("toy:build")
        self.assertEqual(stage["agents"]["step_up"], "toy:write-more")
        self.assertEqual(stages.fill(stage, "inventory", source="a", what="b"), "look at a for b")
        self.assertEqual(pb.agent_for({"stage_pack": stage}, "review"), "toy:judge")

    def test_what_is_wrong_is_said(self):
        with self.assertRaisesRegex(stages.StageError, "unknown slot"):
            stages.fill(stages.load("toy:build"), "inventory", source="a")
        self.pack["prompts"] = "../.."
        self.save()
        with self.assertRaisesRegex(stages.StageError, "inside the plugin"):
            stages.load("toy:build")
        with self.assertRaisesRegex(stages.StageError, "not installed"):
            stages.load("nobody:build")


if __name__ == "__main__":
    unittest.main()
