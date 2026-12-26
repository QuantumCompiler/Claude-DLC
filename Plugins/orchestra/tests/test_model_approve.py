"""Approving a proposed model: nothing changes without the person's yes. No test touches the network or runs a real
claude."""

import contextlib
import io
import json
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_discovery import CONFIG, NEW, NOW, OVERVIEW, PRICING, Base, pages  # noqa: E402  (it sets the script path)

import orchestra  # noqa: E402
from orchestra_core import approvals, approve, discovery, gates, ledger, models  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

OLD = "claude-sonnet-1-0"
INSTALLED_VERSION = approve.installed_version  # the real one, where a test below has it replaced

from orchestra_core import provenance  # noqa: E402

provenance.refusal = lambda how: None  # a test is not the user's session; test_provenance covers the check



class ApproveBase(Base):
    def setUp(self):
        super().setUp()
        (self.data / "models.json").write_text(json.dumps({"approved": {"sonnet": OLD}, "mine": 1}))
        discovery.check(self.data, pages(), NOW)
        patch = mock.patch.object(approve, "installed_version", return_value="3.0.5")
        self.installed = patch.start()
        self.addCleanup(patch.stop)

    def sonnet(self):
        return next((p for p in discovery.proposals(self.data) if p["family"] == "sonnet"), None)

    def yes(self, model=NEW):
        return approve.approve(self.data, None, "sonnet", model, {})


class AnswerTest(ApproveBase):
    def test_looking_changes_no_approval(self):
        before = models.approved(self.data)
        discovery.status(self.data, None, {})
        discovery.notice(discovery.proposals(self.data))
        discovery.check(self.data, pages(), NOW + 1)
        self.assertEqual(self.held()["approved"], before)
        self.assertNotIn("previous", self.held())

    def test_one_family_is_moved_and_the_hub_copy_follows(self):
        before = models.approved(self.data)
        with mock.patch.object(models, "_copy_to_hub") as copy:
            self.yes()
        self.assertEqual(self.held()["approved"], {**before, "sonnet": NEW})
        self.assertEqual(copy.call_args[0][1], {**before, "sonnet": NEW})
        self.assertEqual(self.held()["previous"]["sonnet"]["model"], OLD)
        self.assertEqual(self.held()["mine"], 1)

    def test_a_wrong_or_stale_model_or_family_is_refused(self):
        models.approved(self.data)  # the first read of any kind records the families not held yet
        held = self.held()
        for family, model in (("sonnet", OLD), ("sonnet", "claude-sonnet-9-0"), ("none", NEW)):
            with self.assertRaises(approve.Refused):
                approve.approve(self.data, None, family, model, {})
        self.assertEqual(self.held(), held)

    def test_too_old_is_refused_and_unreadable_is_not(self):
        self.installed.return_value = "3.0.4"
        with self.assertRaises(approve.Refused):
            self.yes()
        self.assertEqual(self.held()["approved"]["sonnet"], OLD)
        self.installed.return_value = None
        self.yes()
        self.assertEqual(self.held()["approved"]["sonnet"], NEW)

    def test_dismissed_is_offered_again_only_when_something_changes(self):
        approve.dismiss(self.data, "sonnet", NEW)
        self.assertIsNone(self.sonnet())
        self.assertEqual(self.held()["approved"]["sonnet"], OLD)
        discovery.check(self.data, pages(), NOW + 1)
        self.assertIsNone(self.sonnet())
        newer = [t.replace("Sonnet 9.1", "Sonnet 9.2").replace("sonnet-9-1", "sonnet-9-2")
                 for t in (OVERVIEW, PRICING, CONFIG)]
        for n, changed in enumerate((pages(pricing=PRICING.replace("$15 / MTok", "$16 / MTok")),
                                     pages(config=CONFIG.replace("v3.0.5", "v3.0.6")), pages(*newer))):
            with self.subTest(n):
                discovery.check(self.data, changed, NOW + 2 + n)
                self.assertIsNotNone(self.sonnet())

    def test_undo_goes_back_one_step_and_both_keep_their_price(self):
        self.yes()
        later = [t.replace("Sonnet 9.1", "Sonnet 9.2").replace("sonnet-9-1", "sonnet-9-2")
                 for t in (OVERVIEW, PRICING, CONFIG)]
        discovery.check(self.data, pages(*later), NOW + 1)
        self.yes("claude-sonnet-9-2")
        discovery.check(self.data, pages(*later), NOW + 2)
        self.assertEqual(approve.undo(self.data, "sonnet", environ={}), NEW)
        self.assertEqual(self.held()["approved"]["sonnet"], NEW)
        rates = ledger.load_rates()
        self.assertEqual(Decimal(str(rates["models"][NEW]["input"])), Decimal(3))
        with self.assertRaises(approve.Refused):
            approve.undo(self.data, "sonnet")

    def test_the_oldest_claude_that_can_be_read_counts(self):
        app, headless = self.data / "app", self.data / "headless"
        app.write_text("")
        headless.write_text("")
        said = {str(app): "3.0.10 (Claude Code)", str(headless): "3.0.9 (Claude Code)"}

        def run(command, **_):
            return SimpleNamespace(returncode=0, stdout=said[command[0]])

        with mock.patch.object(approve.runner, "claude_bin", return_value=str(headless)):
            environ = {"CLAUDE_CODE_EXECPATH": str(app)}
            self.assertEqual(INSTALLED_VERSION(environ, run), "3.0.9")
            said[str(headless)] = "no version"
            self.assertEqual(INSTALLED_VERSION(environ, run), "3.0.10")
        self.assertEqual(approve.compare("3.0.9", None)["ok"], None)

    def test_pins_are_listed_and_left_alone(self):
        settings = self.data / "settings.json"
        settings.write_text(json.dumps({"digest.reader_model": OLD}))
        (self.data / "routines").mkdir()
        (self.data / "routines" / "lead.toml").write_text(
            f'kind = "conduct"\nunit = "ticket"\nconductor_model = "{OLD}"\n')
        environ = {"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "claude-opus-1-1"}
        found = discovery.status(self.data, None, environ)["proposals"]
        pins = next(p for p in found if p["family"] == "sonnet")["pins"]
        self.assertEqual([p["model"] for p in pins], [OLD, OLD, "claude-opus-1-1"])
        self.yes()
        self.assertEqual(json.loads(settings.read_text()), {"digest.reader_model": OLD})

    def test_the_command(self):
        for name in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID"):  # the user's own terminal has neither
            patch = mock.patch.dict(os.environ)
            patch.start()
            self.addCleanup(patch.stop)
            os.environ.pop(name, None)
        def run(*words):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = orchestra.main(["--data", str(self.data), "--project", str(self.data), "models", *words])
            return code, out.getvalue(), err.getvalue()

        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": ""}):
            self.assertIn(f"models approve sonnet {NEW}", run("status")[1])
            code, _, err = run("approve", "sonnet", OLD)
            self.assertEqual((code, len(err.splitlines())), (1, 1))
            self.assertEqual(run("approve", "sonnet", NEW)[0], 0)
            self.assertIn("models undo sonnet", run("status")[1])
            self.assertEqual(run("undo", "sonnet")[0], 0)
            self.assertEqual(run("undo")[0], 2)


class WhoseYesTest(ApproveBase):
    """From a session, the model moves only on a yes Orchestra recorded from the user, however the call is made."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.dict(os.environ, {"ORCHESTRA_MACHINE_DIR": str(self.data / "machine"),
                                                   "CLAUDE_CODE_SESSION_ID": "s1"}),
                      mock.patch.object(provenance, "refusal", lambda how: "from inside a Claude session"
                                        if how == "terminal" else None)):
            patch.start()
            self.addCleanup(patch.stop)

    def ctx(self):
        return SimpleNamespace(settings=cfg.load_defaults(), data_dir=self.data, project=self.data, session="s1",
                               nested=False)

    def yes(self, model=NEW):
        return approve.approve(self.data, None, "sonnet", model, os.environ)

    def ident(self):
        with self.assertRaises(approve.Refused) as caught:
            self.yes()
        self.assertEqual(self.held()["approved"]["sonnet"], OLD)
        return str(caught.exception).split("gate call ")[1][:10]

    def test_without_a_yes_nothing_moves_and_one_yes_moves_it_once(self):
        gates.approval_from_prompt(f"approve {self.ident()} run", self.ctx())
        self.yes()
        self.assertEqual(self.held()["approved"]["sonnet"], NEW)
        listed = approvals.listing(self.data)
        self.assertFalse(listed["approvals"][0]["open"])
        self.assertIn("model sonnet", listed["events"][0]["text"])
        self.assertIn("model sonnet", approvals.untold_settings(self.data)[0])
        with self.assertRaises(approve.Refused):  # undo is another change, with its own yes
            approve.undo(self.data, "sonnet")
        self.assertEqual(self.held()["approved"]["sonnet"], NEW)

    def test_a_detached_command_from_a_session_is_not_the_users_terminal(self):
        with mock.patch.object(provenance, "refusal", lambda how: None):
            self.ident()

    def test_the_apps_click_counts_only_from_an_app_no_command_started(self):
        with self.assertRaises(approve.Refused):
            approve.approve(self.data, None, "sonnet", NEW, {}, app="started by a command")
        self.assertEqual(self.held()["approved"]["sonnet"], OLD)
        approve.approve(self.data, None, "sonnet", NEW, {}, app="")
        self.assertEqual(self.held()["approved"]["sonnet"], NEW)

    def test_the_file_of_approved_models_is_not_written_by_a_tool(self):
        event = {"tool": "Write", "input": {"file_path": str(self.data / "models.json")}}
        self.assertEqual(gates.check(event, self.ctx()).action, "deny")


if __name__ == "__main__":
    unittest.main()
