"""Where a yes may come from, and the record of yeses. Only the functions are called; nothing is run."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import confirm_yes  # noqa: E402
from orchestra_core import approvals, gates, notices, provenance  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

APP = [(20, "claude"), (10, "disclaimer"), (5, "Claude")]
ATTENDED = {"CLAUDE_CODE_SESSION_ATTENDED": "1", "CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "CLAUDE_PID": "20"}


class Origin(unittest.TestCase):
    def test_the_users_sessions_count(self):
        for above, env in ((APP, ATTENDED),
                           ([(20, "claude"), (9, "zsh"), (8, "login")], {"CLAUDE_CODE_ENTRYPOINT": "cli"}),
                           ([(20, "node"), (9, "zsh")], {"CLAUDE_PID": "20"})):
            self.assertIsNone(provenance.from_hook(above, env), above)
        self.assertIsNone(provenance.from_terminal([(9, "zsh"), (8, "login"), (7, "Terminal")]))

    def test_others_do_not(self):
        for above, env in (([], ATTENDED),
                           ([(30, "zsh"), *APP], ATTENDED),
                           ([(30, "claude"), (29, "zsh"), *APP], ATTENDED),
                           (APP, {**ATTENDED, "CLAUDE_CODE_SESSION_ATTENDED": "0"}),
                           (APP, {**ATTENDED, "CLAUDE_CODE_ENTRYPOINT": "sdk-cli"})):
            self.assertIsNotNone(provenance.from_hook(above, env), (above, env))
        self.assertIsNotNone(provenance.from_terminal([(30, "zsh"), *APP]))


class Store(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.data, self.project = root / "data", root / "project"
        self.data.mkdir()
        self.project.mkdir()
        keep = provenance.refusal
        self.addCleanup(setattr, provenance, "refusal", keep)
        provenance.refusal = lambda how: None
        notices.found.clear()
        self.addCleanup(notices.found.clear)

    def ctx(self):
        return SimpleNamespace(settings=cfg.load_defaults(), data_dir=self.data, project=self.project, session="s1",
                               nested=False, payload={"cwd": str(self.project)})

    def said(self):
        return " ".join(notices.found.values())

    def test_an_untraced_yes_is_not_recorded(self):
        provenance.refusal = lambda how: "no"
        self.assertFalse(gates.approve(self.data, "0123456789"))
        self.assertFalse(gates.take_approval(self.ctx(), "0123456789"))
        self.assertIn("did not record", self.said())

    def test_each_record_and_use_is_said(self):
        gates.approve(self.data, "0123456789", how="message")
        self.assertIn("recorded your yes", self.said())
        notices.found.clear()
        self.assertTrue(gates.take_approval(self.ctx(), "0123456789"))
        self.assertIn("allowed gate call 0123456789", self.said())
        self.assertFalse(gates.take_approval(self.ctx(), "0123456789"))

    def test_a_withdrawn_yes_is_gone(self):
        gates.approve(self.data, "0123456789", "run")
        self.assertTrue(approvals.withdraw(self.data, approvals.open_grants(approvals.read(self.data))[0]["n"]))
        self.assertFalse(gates.take_approval(self.ctx(), "0123456789"))

    def test_a_changed_record_lapses_every_open_yes_and_is_said(self):
        gates.approve(self.data, "0123456789", "project")
        path = approvals.folder(self.data) / "log.jsonl"
        path.write_text(path.read_text().replace("project", "run"))
        notices.found.clear()
        self.assertFalse(gates.take_approval(self.ctx(), "0123456789"))
        self.assertIn("has lapsed", self.said())
        gates.approve(self.data, "0123456789")  # a new yes works
        self.assertTrue(gates.take_approval(self.ctx(), "0123456789"))

    def test_an_old_state_file_approves_nothing(self):
        (self.data / "gates").mkdir()
        (self.data / "gates" / ("state" + ".json")).write_text(json.dumps(
            {"approvals": [{"id": "0123456789", "scope": "run", "session": ""}], "counts": {}}))
        self.assertFalse(gates.take_approval(self.ctx(), "0123456789"))

    def test_a_gate_setting_changed_through_orchestra_is_told_once(self):
        with confirm_yes.yes():
            cfg.save(self.data, None, "user", {"gates.mr.mode": "off"}, [])
        self.assertIn("gates.mr.mode", " ".join(approvals.untold_settings(self.data)))
        self.assertEqual(approvals.untold_settings(self.data), [])

    def test_writes_are_judged_by_where_they_lead(self):
        ctx = self.ctx()
        store = approvals.folder(self.data)
        store.mkdir()
        (self.data / "gates").mkdir()
        (self.project / "link").symlink_to(store)

        def write(path):
            return gates.check({"tool": "Write", "input": {"file_path": str(path), "content": "x"}}, ctx)

        def bash(command):
            return gates.check({"tool": "Bash", "input": {"command": command}}, ctx)

        for path in (store / "x", self.project / "link" / "x", self.data / "gates" / "." / "other"):
            self.assertEqual(write(path).action, "deny", path)
        for command in (f"cd {self.data} && echo x > {store.name}/x", f"echo x > {self.project}/link/x",
                        f"rm {self.data}/gates/other"):
            self.assertEqual(bash(command).action, "deny", command)
        settings = self.data / "settings.json"
        for path in (settings, Path(gates.__file__)):
            self.assertEqual(write(path).action, "ask", path)
        gates.approve(self.data, write(settings).id)
        self.assertEqual(write(settings).action, "allow")
        self.assertEqual(bash(f"ls {store} {self.data}/gates").action, "allow")


if __name__ == "__main__":
    unittest.main()
