"""Autonomous Mode (orchestra_core/autonomous.py): the nine criteria of ticket 128."""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import confirm_yes  # noqa: E402
import orchestra  # noqa: E402
from orchestra_core import approvals, autonomous, gates, mr, notices, provenance  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

SESSION_VARS = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID")
MODES = {stop: f"gates.{autonomous.STOP_GATES[stop][0]}.mode" for stop in autonomous.STOPS}


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                    "-c", "core.hooksPath=/dev/null", "-C", str(folder), *args], check=True, capture_output=True)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(os.path.realpath(self.tmp.name))
        self.data = self.base / "data"
        self.data.mkdir()
        self.repo = self.make_repo("repo")
        for patch in (mock.patch.dict(os.environ, {"ORCHESTRA": "", "ORCHESTRA_GATES": "", "CLAUDE_HUB_DIR": "",
                                                  "ORCHESTRA_TAILSCALE": "off"}),
                      mock.patch.dict(notices.found, clear=True),
                      mock.patch.object(provenance, "refusal", lambda how: None),
                      confirm_yes.yes()):
            patch.start()
            self.addCleanup(patch.stop)
        self.save(**{"gates.resource.machine_dir": str(self.base / "machine")})

    def make_repo(self, name):
        repo = self.base / name
        repo.mkdir()
        (repo / "a.txt").write_text("a\n")
        git(repo, "init", "-q", "-b", "main")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "start")
        return repo

    def save(self, scope="user", **values):
        cfg.save(self.data, self.repo, scope, values, [])

    def command(self, *args, agent=False, project=None, tty=True):
        """One `orchestra.py autonomous` call, from the user's terminal, or (agent) inside a Claude session. `tty`:
        whether it has a terminal to type in."""
        out = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(out), \
                mock.patch.object(autonomous, "_has_tty", lambda: tty):
            for name in SESSION_VARS:
                os.environ.pop(name, None)
            if agent:
                os.environ.update({"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s1"})
            code = orchestra.main(["--data", str(self.data), "--project", str(project or self.repo), "autonomous",
                                   *args])
        return code, out.getvalue()

    def terminal(self, *args, project=None):
        code, out = self.command(*args, project=project)
        self.assertEqual(code, 0, out)
        return out

    def asked(self, *args, project=None):
        """An agent's call that must change nothing and ask: (the gate call id, what it printed)."""
        before = self.state(project)
        code, out = self.command(*args, agent=True, project=project)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.state(project), before)
        return re.search(r"gate call ([0-9a-f]{10})", out).group(1), out

    def state(self, project=None):
        return autonomous.state(self.data, project or self.repo)

    def values(self, project=None):
        return cfg.load(self.data, project or self.repo)["values"]

    def ctx(self, project=None):
        folder = project or self.repo
        loaded = cfg.load(self.data, folder)
        return SimpleNamespace(settings=loaded["values"], sources=loaded["sources"], data_dir=self.data,
                               project=folder, session="s1", nested=False, payload={"cwd": str(folder)})

    def gate(self, name, command, project=None):
        event = {"tool": "Bash", "input": {"command": command}}
        return gates.evaluate(name, event, self.ctx(project)).action

    def say_yes(self, ident):
        self.assertEqual(gates.approval_from_prompt(f"approve {ident}", self.ctx()), ident)

    def entries(self):
        return [e for e in approvals.read(self.data) if e.get("kind") == "autonomous"]

    def files(self):
        """The bytes of both settings files (None when there is none)."""
        paths = (self.data / "settings.json", self.repo / ".claude" / "orchestra.json")
        return [p.read_bytes() if p.exists() else None for p in paths]


class Storage(Case):  # criteria 1 and 2
    def test_kept_in_the_data_folder_and_never_in_the_project(self):
        before = sorted(str(p) for p in self.repo.rglob("*") if ".git" not in p.parts)
        self.terminal("on")
        self.assertEqual(sorted(str(p) for p in self.repo.rglob("*") if ".git" not in p.parts), before)
        self.assertEqual(len(self.entries()), 1)
        self.assertTrue((self.data / "approvals" / "log.jsonl").is_file())

    def test_off_until_turned_on_and_a_new_project_is_off(self):
        self.assertFalse(self.state().on)
        self.assertEqual(self.values()["gates.budget.mode"], "warn")
        self.terminal("on")
        other = self.make_repo("other")
        self.assertEqual(self.state(other), autonomous.State())
        self.assertEqual(self.values(other), cfg.load(self.data, other, overlaid=False)["values"])

    def test_a_worktree_shares_the_mode(self):
        tree = self.repo / ".claude" / "worktrees" / "w"
        git(self.repo, "worktree", "add", "-q", "-b", "w", str(tree))
        self.assertEqual(self.gate("destructive", "git reset --hard", tree), "allow")  # the saved worktree allowance
        self.terminal("on")
        self.assertEqual(self.state(tree), self.state())
        self.assertEqual(self.gate("destructive", "git reset --hard", tree), "ask")

    def test_another_clone_of_the_project_is_only_held_more_tightly(self):
        clone = self.base / "clone"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(clone)], check=True, capture_output=True)
        self.terminal("on", "--stops", "spending")
        self.assertFalse(self.state(clone).lower)
        self.assertEqual(self.values(clone)["gates.destructive.mode"], "ask")
        self.asked("on", "--stops", "spending", "--limit", "60", project=clone)


class Stops(Case):  # criterion 3
    def test_all_four_ticked_at_first_and_each_can_change_down_to_none(self):
        self.terminal("on")
        self.assertEqual((self.state().stops, self.state().limit_usd), (autonomous.STOPS, 50))
        for stop in autonomous.STOPS:
            self.terminal("untick", stop)
        self.assertEqual((self.state().on, self.state().stops), (True, ()))
        self.terminal("tick", "merging")
        self.assertEqual(self.state().stops, ("merging",))

    def test_the_choice_is_per_project(self):
        other = self.make_repo("other")
        self.terminal("on")
        self.terminal("on", "--stops", "none", project=other)
        self.assertEqual(self.state().stops, autonomous.STOPS)
        self.assertEqual(self.state(other).stops, ())

    def test_an_unknown_stop_or_limit_changes_nothing(self):
        self.terminal("on")
        for args in (("untick", "everything"), ("limit", "0"), ("limit", "lots")):
            code, out = self.command(*args)
            self.assertEqual(code, 1, out)
        self.assertEqual(len(self.entries()), 1)


class OnlyTheUser(Case):  # criterion 4
    def test_an_agent_cannot_turn_it_on(self):
        ident, _ = self.asked("on")
        self.assertFalse(self.state().on)
        self.assertEqual(self.asked("on")[0], ident)  # asking again is the same question

    def test_an_agent_cannot_untick_a_stop(self):
        self.terminal("on")
        self.asked("untick", "irreversible")

    def test_an_agent_cannot_raise_the_limit(self):
        self.terminal("on")
        self.asked("limit", "500")

    def test_a_command_under_claude_without_the_session_variables_still_asks(self):
        with mock.patch.object(provenance, "refusal", lambda how: provenance.from_terminal([(9, "claude")])):
            code, out = self.command("on")
        self.assertEqual(code, 1, out)
        self.assertFalse(self.state().on)

    def test_a_command_with_no_tty_still_asks(self):
        code, out = self.command("on", tty=False)
        self.assertEqual(code, 1, out)
        self.assertIn("gate call", out)
        self.assertFalse(self.state().on)
        self.assertEqual(self.entries(), [])

    def test_the_users_message_applies_it_once(self):
        ident, _ = self.asked("on")
        self.say_yes(ident)
        code, out = self.command("on", agent=True)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.state().on, self.entries()[-1]["how"]), (True, "message"))
        self.terminal("off")
        self.asked("on")  # the same yes does not turn it on again

    def test_the_users_answer_to_a_question_applies_it(self):
        ident, _ = self.asked("on")
        question = f"Turn Autonomous Mode on? gate call {ident}"
        tool_input = {"questions": [{"question": question, "options": [{"label": "Approve once"}]}]}
        answered = {"answers": {question: "Approve once"}}
        self.assertEqual(gates.approval_from_question(tool_input, answered, self.ctx()), ident)
        code, out = self.command("on", agent=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.entries()[-1]["how"], "question")

    def test_a_yes_covers_only_what_was_shown(self):
        ident, _ = self.asked("on", "--stops", "spending,irreversible,outward")
        self.say_yes(ident)
        self.asked("on", "--stops", "none")

    def test_what_tightens_needs_no_yes(self):
        self.terminal("on", "--stops", "spending")
        for args in (("tick", "merging"), ("limit", "10")):
            code, out = self.command(*args, agent=True)
            self.assertEqual(code, 0, out)

    def test_turning_off_always_needs_a_yes(self):
        self.save(**{"gates.destructive.allow_in_worktree": "false", "gates.budget.mode": "ask"})
        for stops in ("spending,irreversible,outward,merging", "spending", "none"):
            with self.subTest(stops):
                self.terminal("on", "--stops", stops)
                ident, _ = self.asked("off")
                self.say_yes(ident)
                code, out = self.command("off", agent=True)
                self.assertEqual(code, 0, out)
                self.assertFalse(self.state().on)

    def test_turning_off_what_is_already_off_asks_nothing(self):
        code, out = self.command("off", agent=True)
        self.assertEqual(code, 0, out)


class Summary(Case):  # criterion 5
    def test_the_question_shows_what_runs_and_what_asks(self):
        _, out = self.asked("on", "--stops", "irreversible")
        self.assertIn("Runs without asking:", out)
        self.assertIn("Still asks, or is blocked:", out)
        self.assertIn("leaves your control (Outward gate): runs and is logged", out)
        self.assertIn("can't be undone (Destructive gate): asks", out)

    def test_with_no_stop_ticked_it_says_so_plainly(self):
        out = self.terminal("plan", "--stops", "none")
        self.assertIn("No stop is ticked", out)
        self.assertIn("Nothing was changed.", out)
        self.assertFalse(self.state().on)


class Record(Case):  # criterion 6
    def test_every_change_is_written(self):
        for args in (("on",), ("untick", "spending"), ("tick", "spending"), ("limit", "80"), ("off",)):
            self.terminal(*args)
        self.assertEqual([(e["on"], len(e["stops"]), e["limit"]) for e in self.entries()],
                         [(True, 4, 50), (True, 3, 50), (True, 4, 50), (True, 4, 80), (False, 4, 80)])
        self.assertEqual(sum("Autonomous Mode" in e["text"] for e in approvals.listing(self.data)["events"]), 5)


class OverTheGates(Case):  # criterion 7
    def setUp(self):
        super().setUp()
        self.save(**{"gates.budget.mode": "enforce", "gates.outward.mode": "off"})
        self.save("project", **{"gates.destructive.mode": "enforce"})
        (self.repo / ".claude").mkdir(exist_ok=True)

    def test_settings_files_are_byte_for_byte_unchanged(self):
        before = self.files()
        saved = cfg.describe(self.data, self.repo)
        for args in (("on",), ("untick", "outward"), ("untick", "irreversible"), ("tick", "irreversible"),
                     ("limit", "70")):
            self.terminal(*args)
            self.assertEqual(self.files(), before)
            self.assertEqual(cfg.describe(self.data, self.repo), saved)  # the settings page shows the saved values
        self.terminal("off")
        self.assertEqual(self.files(), before)

    def test_a_ticked_stop_holds_at_least_ask_and_block_stays(self):
        self.terminal("on")
        values = self.values()
        self.assertEqual([values[MODES[s]] for s in autonomous.STOPS], ["enforce", "enforce", "ask", "ask"])
        self.assertEqual(cfg.load(self.data, self.repo)["sources"]["gates.outward.mode"], "autonomous mode")

    def test_an_unticked_stop_lowers_ask_only(self):
        self.save(**{"gates.outward.mode": "ask"})
        self.terminal("on", "--stops", "none")
        values = self.values()
        self.assertEqual([values[MODES[s]] for s in autonomous.STOPS], ["enforce", "enforce", "warn", "ask"])
        self.assertEqual(self.gate("outward", "npm publish"), "warn")

    def test_outward_follows_its_own_stop_alone(self):
        self.save(**{"gates.outward.mode": "ask"})
        for stops, mode in (("merging", "warn"), ("outward", "ask"), ("none", "warn")):
            self.terminal("on", "--stops", "none")
            if stops != "none":
                self.terminal("tick", stops)
            self.assertEqual(self.values()["gates.outward.mode"], mode, stops)

    def test_a_denied_category_stays_blocked_when_outward_is_lowered(self):
        self.save(**{"gates.outward.mode": "ask", "gates.outward.publish": "deny"})
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.gate("outward", "npm publish"), "deny")

    def test_overlay_leaves_what_it_was_given(self):
        values = cfg.load(self.data, self.repo, overlaid=False)["values"]
        copy = json.loads(json.dumps(values))
        autonomous.overlay(values, autonomous.State(on=True, stops=autonomous.STOPS))
        self.assertEqual(values, copy)


class Merging(Case):  # criterion 7, the merge rules
    INFO = {"what": "gh pr merge 5", "target": "main"}

    def decide(self, ci="green"):
        loaded = cfg.load(self.data, self.repo)
        with mock.patch.object(mr, "ci_state", lambda *a, **k: (ci, "checked")):
            return mr.decide(self.INFO, loaded["values"], self.repo, loaded["sources"])

    def setUp(self):
        super().setUp()
        self.save(**{"gates.mr.block_on_critical": "false"})

    def test_unticked_merging_runs_once_its_checks_pass(self):
        self.assertEqual(self.decide()["action"], "ask")  # who may merge: the user
        self.terminal("on", "--stops", "none")
        verdict = self.decide()
        self.assertEqual((verdict["action"], verdict["lifted"]), ("allow", True))

    def test_unticked_merging_still_asks_when_a_check_is_not_met(self):
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.decide("failing")["action"], "ask")
        self.save(**{"gates.mr.device_checks_required": "tried on a phone"})
        self.assertEqual(self.decide()["action"], "ask")

    def test_the_lifted_merge_is_logged_as_a_warning(self):
        self.terminal("on", "--stops", "none")
        with mock.patch.object(mr, "ci_state", lambda *a, **k: ("green", "checked")):
            self.assertEqual(self.gate("mr", "gh pr merge 5"), "warn")

    def test_a_blocked_merging_gate_stays_blocked(self):
        self.save(**{"gates.mr.mode": "enforce"})
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.gate("mr", "gh pr merge 5"), "deny")

    def test_ticked_merging_waits_for_the_user_even_where_a_session_may_merge(self):
        self.save(**{"gates.mr.who": mr.SESSION})
        self.assertEqual(self.decide()["action"], "allow")
        self.terminal("on")
        self.assertEqual(self.decide()["action"], "ask")


class TurnedOff(Case):  # criterion 8
    def test_the_saved_gates_decide_again_from_the_next_action(self):
        saved = self.values()
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.gate("destructive", "git reset --hard"), "warn")
        out = self.terminal("off")
        self.assertIn("Nothing new starts by itself", out)
        self.assertEqual(self.values(), saved)
        self.assertEqual(self.gate("destructive", "git reset --hard"), "ask")


class Protection(Case):  # criterion 9
    def test_the_record_stays_protected_with_nothing_ticked(self):
        self.terminal("on", "--stops", "none")
        log = self.data / "approvals" / "log.jsonl"
        for event in ({"tool": "Write", "input": {"file_path": str(log), "content": ""}},
                      {"tool": "Bash", "input": {"command": f"echo x >> {log}"}}):
            self.assertEqual(gates.check(event, self.ctx()).action, "deny")

    def test_orchestras_settings_are_still_asked_about(self):
        self.terminal("on", "--stops", "none")
        event = {"tool": "Write", "input": {"file_path": str(self.data / "settings.json"), "content": "{}"}}
        self.assertEqual(gates.check(event, self.ctx()).action, "ask")

    def test_a_record_that_cannot_be_trusted_lowers_nothing(self):
        self.save(**{"gates.budget.mode": "ask"})
        self.terminal("on", "--stops", "none")
        log = self.data / "approvals" / "log.jsonl"
        log.write_text(log.read_text() + "not a line of the record\n")
        for _ in range(2):  # before and after Orchestra sets the broken file aside
            mode = self.state()
            self.assertEqual((mode.trusted, mode.lower, mode.stops), (False, False, autonomous.STOPS))
            self.assertEqual(self.values()["gates.budget.mode"], "ask")
            approvals.read(self.data)
        self.asked("on", "--stops", "none")
        self.terminal("on")
        self.assertTrue(self.state().trusted)


if __name__ == "__main__":
    unittest.main()
