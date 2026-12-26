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
from orchestra_core import approve, discovery, gates, ledger, models  # noqa: E402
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
        self.assertEqual(approve.undo(self.data, "sonnet"), NEW)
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


class GateTest(Base):
    COMMAND = f'python3 "/p/scripts/orchestra.py" --data "/d" models approve sonnet {NEW}'

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {"ORCHESTRA_MACHINE_DIR": str(self.data / "machine")})
        patch.start()
        self.addCleanup(patch.stop)

    def ctx(self, mode):
        settings = {**cfg.load_defaults(), **{f"gates.{g}.mode": mode for g in gates.BUILT}}
        return SimpleNamespace(settings=settings, data_dir=self.data, project=self.data, session="s1", nested=False)

    def check(self, command, mode="off"):
        return gates.check({"tool": "Bash", "input": {"command": command}}, self.ctx(mode))

    def test_an_agents_approve_and_undo_ask_whatever_the_modes(self):
        for command in (self.COMMAND, "cd x && python3 orchestra.py models undo sonnet",
                        "python3 orchestra.py --data d \\\n models approve sonnet x"):
            for mode in ("off", "warn"):
                self.assertEqual(self.check(command, mode).action, "ask", (command, mode))

    def test_a_yes_lets_it_through_once(self):
        first = self.check(self.COMMAND)
        gates.approval_from_prompt(f"approve {first.id} run", self.ctx("off"))
        self.assertEqual(self.check(self.COMMAND).action, "allow")
        self.assertEqual(self.check(self.COMMAND).action, "ask")

    def test_other_commands_and_documents_pass(self):
        for command in ("python3 orchestra.py models status", "python3 orchestra.py models dismiss sonnet x",
                        "grep -n 'models approve' scripts/orchestra.py",
                        "cat > docs/note.md <<'EOF'\nRun orchestra.py models approve sonnet x.\nEOF"):
            self.assertEqual(self.check(command).action, "allow", command)


if __name__ == "__main__":
    unittest.main()
