"""Project identity: events, run states and records carry the project's key; the registry file holds counts only.

Everything is written in temporary folders. CLAUDE_HUB_DIR is set to one of them, so nothing reaches ~/.claude/hub.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from orchestra_core import digest, playbook, project_key  # noqa: E402

SETTINGS = {"playbook.max_fix_rounds": 2, "playbook.max_reviews": 1}
RULES = "# A job\n\n## Job\nDo it.\n\n## Check\n```\ntrue\n```\n"


def make_repo(root: Path, remote: str = "https://github.com/o/proj.git") -> Path:
    (root / ".git").mkdir(parents=True)
    (root / ".git" / "config").write_text(f'[remote "origin"]\n\turl = {remote}\n')
    return root


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = make_repo(self.tmp / "proj")
        self.data = self.tmp / "data"
        self.data.mkdir()
        self.hub = self.tmp / "hub"
        env = mock.patch.dict(os.environ, {"CLAUDE_HUB_DIR": str(self.hub)})
        env.start()
        self.addCleanup(env.stop)
        digest._identities.clear()
        self.key = project_key.identify(self.repo)["key"]

    def events(self):
        return [json.loads(line) for line in (self.data / "events.jsonl").read_text().splitlines()]

    def registry(self):
        return json.loads((self.hub / "projects" / self.key / "orchestra.json").read_text())


class Events(Base):
    def test_event_with_a_project_carries_the_key(self):
        digest.log_event(self.data, {"session": "s", "project": str(self.repo), "part": "digest"})
        self.assertEqual(self.events()[0]["project_key"], self.key)
        self.assertEqual(self.events()[0]["project"], str(self.repo))

    def test_event_without_a_project_has_no_key(self):
        digest.log_event(self.data, {"session": "s", "project": "", "part": "digest"})
        digest.log_event(self.data, {"session": "s", "part": "digest"})
        self.assertTrue(all("project_key" not in e for e in self.events()))
        self.assertFalse(self.hub.exists())

    def test_first_event_writes_the_registry_without_counts(self):
        digest.log_event(self.data, {"session": "s", "project": str(self.repo)})
        reg = self.registry()
        self.assertEqual(reg["plugin"], "orchestra")
        self.assertEqual(reg["route"], "runs")
        self.assertEqual(reg["summary"], [])
        self.assertEqual(reg["project"]["key"], self.key)
        self.assertEqual(reg["project"]["paths"], [str(self.repo)])

    def test_a_failing_identity_does_not_fail_the_event(self):
        with mock.patch.object(digest.pkey, "identify", side_effect=RuntimeError("boom")):
            digest.log_event(self.data, {"session": "s", "project": str(self.repo)})
        self.assertNotIn("project_key", self.events()[0])

    def test_nothing_is_written_for_a_temporary_data_folder_without_a_hub(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_HUB_DIR")
            digest.log_event(self.data, {"session": "s", "project": str(self.repo)})
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["data", "proj"])
        self.assertEqual([p.name for p in self.data.iterdir()], ["events.jsonl"])

    def test_hub_follows_a_plugin_data_folder(self):
        data = self.tmp / "cfg" / "plugins" / "data" / "orchestra-orchestra-local"
        data.mkdir(parents=True)
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_HUB_DIR")
            digest.log_event(data, {"session": "s", "project": str(self.repo)})
        self.assertTrue((self.tmp / "cfg" / "hub" / "projects" / self.key / "orchestra.json").is_file())


class States(Base):
    def test_port_state_carries_the_key_and_registers_counts(self):
        (self.repo / "rules.md").write_text(RULES)
        (self.repo / "src.txt").write_text("x")
        state = playbook.start(self.data, "s1", self.repo, ["src.txt", "out.txt", "--rules", "rules.md"], SETTINGS)
        self.assertEqual(state["project_key"], self.key)
        self.assertEqual(playbook.load(self.data, "s1")["project_key"], self.key)
        self.assertEqual(self.registry()["summary"],
                         [{"label": "runs", "value": 1}, {"label": "measured runs", "value": 0}])

    def test_counts_cover_every_run_folder_and_record_with_the_key(self):
        # two runs of one session: the state file holds only the second, both run folders name the key
        for session, run, key in (("a", "r1", self.key), ("a", "r2", self.key), ("b", "r1", "other-123456")):
            folder = self.data / "playbook" / session / run
            folder.mkdir(parents=True)
            (folder / "project_key").write_text(key + "\n")
        (self.data / "runs" / "t").mkdir(parents=True)
        (self.data / "runs" / "t" / "one.json").write_text(json.dumps({"project_key": self.key}))
        (self.data / "runs" / "t" / "two.json").write_text(json.dumps({"project_key": "other-123456"}))
        (self.data / "runs" / "t" / "three.json").write_text("{damaged")
        self.assertEqual(digest.registry_summary(self.data, self.key),
                         [{"label": "runs", "value": 2}, {"label": "measured runs", "value": 1}])

    def test_a_finished_event_refreshes_the_counts(self):
        (self.repo / "rules.md").write_text(RULES)
        (self.repo / "src.txt").write_text("x")
        playbook.start(self.data, "s1", self.repo, ["src.txt", "out.txt", "--rules", "rules.md"], SETTINGS)
        (self.data / "runs" / "t").mkdir(parents=True)
        (self.data / "runs" / "t" / "one.json").write_text(json.dumps({"project_key": self.key}))
        digest.log_event(self.data, {"session": "s1", "part": "playbook", "action": "finished", "outcome": "x"})
        self.assertEqual(self.registry()["summary"][1], {"label": "measured runs", "value": 1})

    def test_registry_holds_counts_only(self):
        (self.repo / "rules.md").write_text(RULES.replace("Do it.", "SECRET JOB TEXT"))
        (self.repo / "src.txt").write_text("x")
        playbook.start(self.data, "s1", self.repo, ["src.txt", "out.txt", "--rules", "rules.md"], SETTINGS)
        text = (self.hub / "projects" / self.key / "orchestra.json").read_text()
        self.assertNotIn("SECRET", text)
        self.assertNotIn("rules.md", text)


if __name__ == "__main__":
    unittest.main()
