"""A run's start line names the model of the agent each stage really starts."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestra  # noqa: E402
from orchestra_core import models, playbook, runner  # noqa: E402
from orchestra_core.model_names import model_name  # noqa: E402

FORCE = "CLAUDE_CODE_SUBAGENT_MODEL_FORCE"
# What the agent files of the run's stage pack ask for (None: inherit, or no model).
AGENTS = {"toy:reader": "haiku", "toy:writer": "sonnet"}


def approved(family: str) -> str:
    return model_name(models.shipped()[family])


class StageModelTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("ANTHROPIC_DEFAULT_") and k not in (FORCE, "CLAUDE_HUB_DIR", "ORCHESTRA")}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def named(self, model, one_turn=False) -> str:
        with mock.patch.object(runner, "agent_spec", return_value={"model": model}):
            return orchestra._stage_model("toy:reader", self.data, one_turn)

    def test_a_family_is_its_approved_model(self):
        self.assertEqual(self.named("haiku"), approved("haiku"))

    def test_a_family_the_person_maps_is_the_mapped_model(self):
        os.environ["ANTHROPIC_DEFAULT_SONNET_MODEL"] = "claude-sonnet-9-1"
        self.assertEqual(self.named("sonnet"), "Sonnet 9.1")
        self.assertEqual(self.named("sonnet[1m]"), "Sonnet 9.1")
        self.assertEqual(self.named("haiku"), approved("haiku"))

    def test_an_exact_id_is_its_name(self):
        self.assertEqual(self.named("claude-opus-9-2"), "Opus 9.2")

    def test_no_model_is_the_sessions(self):
        self.assertEqual(self.named(None), "this session's model")

    def test_an_unreadable_agent_file(self):
        with mock.patch.object(runner, "agent_spec", side_effect=runner.RunnerError("no agent file")):
            self.assertEqual(orchestra._stage_model("toy:reader", self.data, False), "model not known")

    def test_a_forced_subagent_model_applies_to_subagents_only(self):
        os.environ[FORCE] = "claude-opus-9-2"
        self.assertEqual(self.named("haiku"), "Opus 9.2")
        # A one-turn stage is its own session, started with what models.resolve leaves: the family.
        self.assertEqual(self.named("haiku", one_turn=True), "Haiku")

    def start(self, command, claude: str | None) -> str:
        """What a start command prints, for a run whose stage pack names agents of its own."""
        state = {
            "rules": {"title": "Toy", "check_commands": ["true"]}, "rules_path": "rules.md", "source": "a",
            "target": "b", "max_rounds": 2, "project": str(self.data), "base_commit": "0" * 40, "area": [],
            "area_new": [], "dirty_at_start": [], "next": {"mode": "inventory"}, "check_timeout_s": 60,
            "stage_pack": {"agents": {"inventory": "toy:reader", "draft": "toy:writer"}},
        }
        args = SimpleNamespace(data=str(self.data), project=str(self.data), session="s", rest=[])

        @contextlib.contextmanager
        def update(data_dir, session):
            yield {"data": state}

        out = io.StringIO()
        with mock.patch.object(playbook, "start", return_value=state), \
                mock.patch.object(playbook, "start_build", return_value=state), \
                mock.patch.object(playbook, "routine_lines", return_value=[]), \
                mock.patch.object(playbook, "instruction", return_value=""), \
                mock.patch.object(playbook, "update", update), \
                mock.patch.object(runner, "agent_spec", side_effect=lambda a: {"model": AGENTS[a]}), \
                mock.patch.object(runner, "claude_bin", return_value=claude), \
                mock.patch.object(runner, "caller_model", return_value=None), \
                mock.patch.object(runner, "launch"), \
                mock.patch.object(runner, "wait_instruction", return_value=""), \
                contextlib.redirect_stdout(out):
            self.assertEqual(command(args), 0)
        return out.getvalue()

    def test_both_start_lines_name_the_models_of_the_packs_agents(self):
        line = f"inventory ({approved('haiku')}), brief, draft ({approved('sonnet')}), check"
        for command, claude in ((orchestra.cmd_playbook_start, None), (orchestra.cmd_build_start, None),
                                (orchestra.cmd_build_start, "claude")):
            self.assertIn(line, self.start(command, claude))


if __name__ == "__main__":
    unittest.main()
