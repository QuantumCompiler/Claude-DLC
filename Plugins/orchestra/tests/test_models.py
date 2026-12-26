"""The registry (orchestra_core/models.py): approved ids, what an agent runs on, and the check after it stops."""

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
from orchestra_core import models, settings as cfg  # noqa: E402

SHIPPED = models.shipped()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.data = self.tmp / "plugins" / "data" / "orchestra-x"
        self.data.mkdir(parents=True)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in list(os.environ):
            if key.startswith("ANTHROPIC_DEFAULT_") or key in ("CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "CLAUDE_HUB_DIR"):
                del os.environ[key]

    def stored(self):
        return json.loads((self.data / "models.json").read_text())


class Approved(Case):
    def test_seeded_once_with_a_hub_copy(self):
        self.assertEqual(models.approved(self.data), SHIPPED)
        self.assertEqual(self.stored()["approved"], SHIPPED)
        self.assertEqual(json.loads((self.tmp / "hub" / "models.json").read_text()), {"approved": SHIPPED})

    def test_a_stored_value_stays_and_other_keys_are_kept(self):
        (self.data / "models.json").write_text('{"note": 1, "approved": {"sonnet": "claude-sonnet-9-1"}}')
        self.assertEqual(models.approved(self.data)["sonnet"], "claude-sonnet-9-1")
        self.assertEqual(self.stored()["note"], 1)
        self.assertEqual(self.stored()["approved"], {**SHIPPED, "sonnet": "claude-sonnet-9-1"})

    def test_a_broken_file_is_reported_and_left(self):
        (self.data / "models.json").write_text("{not json")
        problems: list = []
        self.assertEqual(models.approved(self.data, problems), SHIPPED)
        self.assertEqual(len(problems), 1)
        self.assertEqual((self.data / "models.json").read_text(), "{not json")

    def test_no_data_folder_writes_nothing(self):
        self.assertEqual(models.approved(None), SHIPPED)
        self.assertEqual(list(self.data.iterdir()), [])


class Resolve(Case):
    def test_family_full_id_and_environment(self):
        self.assertEqual(models.resolve("opus", self.data, {}), SHIPPED["opus"])
        self.assertEqual(models.resolve("sonnet[1m]", self.data, {}), SHIPPED["sonnet"] + "[1m]")
        for value in ("claude-opus-9-1", "inherit", None):
            self.assertEqual(models.resolve(value, self.data, {}), value)
        self.assertEqual(models.resolve("opus", self.data, {"ANTHROPIC_DEFAULT_OPUS_MODEL": "x"}), "opus")
        self.assertEqual(models.resolve("opus", self.data, {"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "x"}), "opus")

    def test_for_agent(self):
        def of(agent, call=None, env=None):
            return models.for_agent(agent, call, self.data, None, env or {})

        self.assertEqual(of("foundry:draft"), {"model": SHIPPED["sonnet"], "wanted": "sonnet", "pinned": False})
        self.assertEqual(of("foundry:draft", "claude-opus-9-1"),
                         {"model": "claude-opus-9-1", "wanted": "claude-opus-9-1", "pinned": True})
        self.assertIsNone(of("foundry:review")["model"])  # inherit
        self.assertIsNone(of("other:draft")["model"])
        self.assertIsNone(of("foundry:draft", env={"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "x"})["model"])
        (self.data / "settings.json").write_text('{"digest.reader_model": "claude-opus-9-1"}')
        self.assertEqual(of("foundry:digest")["model"], "claude-opus-9-1")
        self.assertEqual(of("foundry:digest-deep")["model"], SHIPPED["sonnet"])

    def test_same(self):
        self.assertTrue(models.same("claude-haiku-9-1", "claude-haiku-9-1-20991001"))
        self.assertTrue(models.same("opus", "claude-opus-9-1"))
        self.assertFalse(models.same("claude-opus-9-1", "claude-opus-9-2"))


class Options(Case):
    def test_model_rows_offer_families_then_priced_ids(self):
        rows = {r["key"]: r for r in cfg.describe(self.data, None, environ={})["settings"]}
        options = rows["digest.reader_model"]["options"]
        self.assertEqual([o["value"] for o in options[:4]], list(models.FAMILIES))
        self.assertTrue(options[1]["label"].startswith("Sonnet: approved ("))
        self.assertIn(SHIPPED["opus"], [o["value"] for o in options])
        self.assertEqual(rows["playbook.counsel_model"]["options"][0]["value"], "")
        self.assertNotIn("options", rows["digest.enabled"])


class NotApplied(Case):
    """hook.py subagent-stop, end to end."""

    def stop(self, agent, ran, asked=None, found=True):
        session = self.tmp / "s1"
        (session / "subagents").mkdir(parents=True, exist_ok=True)
        transcript = session / "subagents" / "agent-a.jsonl"
        usage = {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        transcript.write_text(json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                                          "message": {"id": "m1", "model": ran, "usage": usage}}) + "\n")
        transcript.with_suffix(".meta.json").write_text(json.dumps({"agentType": agent, "toolUseId": "t1"}))
        main = self.tmp / "s1.jsonl"
        call = {"type": "tool_use", "id": "t1", "name": "Agent", "input": {"model": asked} if asked else {}}
        main.write_text(json.dumps({"type": "assistant", "message": {"content": [call]}}) + "\n" if found else "")
        payload = {"session_id": "s1", "agent_type": agent, "agent_transcript_path": str(transcript),
                   "transcript_path": str(main), "cwd": str(self.tmp)}
        env = {**os.environ, "CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_PROJECT_DIR": str(self.tmp)}
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "hook.py"), "subagent-stop"],
                             input=json.dumps(payload), capture_output=True, text=True, env=env)
        return json.loads(out.stdout).get("systemMessage") if out.stdout.strip() else None

    def test_another_version_is_said_by_name_and_logged(self):
        said = self.stop("charter:draft", "claude-sonnet-4-5")
        self.assertIn("charter:draft ran on Sonnet 4.5", said)
        self.assertNotIn("claude-", said)
        events = [json.loads(line) for line in (self.data / "events.jsonl").read_text().splitlines()]
        self.assertEqual([(e["part"], e["action"]) for e in events], [("models", "not_applied")])

    def test_the_approved_model_and_a_calls_own_model_are_quiet(self):
        self.assertIsNone(self.stop("charter:draft", SHIPPED["sonnet"] + "-20991001"))
        self.assertIsNone(self.stop("charter:review", "claude-opus-4-5"))  # inherit
        # not a playbook stage, so the model its call asked for counts
        self.assertIsNone(self.stop("foundry:counsel-hunter", SHIPPED["opus"], asked="opus"))
        self.assertIsNone(self.stop("foundry:counsel-hunter", SHIPPED["opus"], found=False))
        self.assertIsNotNone(self.stop("foundry:counsel-hunter", SHIPPED["opus"]))

    def test_a_stage_calls_own_model_does_not_count(self):
        # Orchestra's hook drops it before the stage starts
        self.assertIsNotNone(self.stop("charter:draft", SHIPPED["opus"], asked="opus"))


class UnknownAgentFileTests(unittest.TestCase):
    def test_an_agent_whose_file_cannot_be_read_is_an_error_not_silence(self):
        with self.assertRaises(models.ModelError):
            models.for_agent("foundry:no-such-agent", None, None, None, {})


if __name__ == "__main__":
    unittest.main()
