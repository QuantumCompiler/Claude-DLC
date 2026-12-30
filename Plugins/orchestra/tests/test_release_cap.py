"""A budget per release with Autonomous Mode off: where its count starts, the Conductor's starts and the notices."""

import json
import time
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from test_autonomous import approvals, gates, git, notices
from test_release_budget import BudgetCase, START
from orchestra_core import nest, release_budget

KEY = "gates.budget.release_cap_usd"


class CapCase(BudgetCase):
    def cap(self, dollars, scope="user"):
        self.save(scope, **{KEY: str(dollars)})

    def shown(self, cap=0):
        return release_budget.shown(self.data, self.repo, cap)

    def kinds(self, kind):
        return [e for e in approvals.read(self.data) if e.get("kind") == kind]


class SetAt(CapCase):
    def test_a_project_with_old_costs_and_a_new_cap_does_not_stop(self):
        self.spend("old", 900, after=-3600)
        self.cap(100)
        self.assertEqual(self.start().action, "allow")
        self.assertEqual(Decimal(self.shown(100)["total_usd"]), Decimal(0))

    def test_what_is_spent_after_the_cap_counts(self):
        self.cap(10)
        self.spend("lead", 12)
        decision = self.start()
        self.assertEqual(decision.action, "ask")
        self.assertNotIn("release start", decision.reason)

    def test_the_count_starts_when_the_cap_was_first_set(self):
        self.cap(100)
        since = self.shown(100)["since"]
        self.spend("lead", 12)
        for dollars in (200, 0, 10):
            self.cap(dollars)
        self.assertEqual(self.shown(10)["since"], since)
        self.assertEqual(Decimal(self.shown(10)["total_usd"]), Decimal(12))
        self.assertEqual(self.start().action, "ask")

    def test_a_cap_with_no_time_on_record_counts_from_when_it_is_first_seen(self):
        self.spend("old", 900, after=-3600)
        (self.data / "settings.json").write_text(json.dumps(
            {**json.loads((self.data / "settings.json").read_text()), KEY: 100}))  # as an older version left it
        self.assertEqual(self.start().action, "allow")
        self.assertEqual([e["scope"] for e in self.kinds("release_cap")], ["seen"])
        self.assertEqual(self.start().action, "allow")
        self.assertEqual(len(self.kinds("release_cap")), 1)

    def test_before_a_cap_nothing_is_counted_or_recorded(self):
        self.spend("old", 900, after=-3600)
        self.assertEqual((self.shown()["since"], self.shown()["total_usd"]), ("", None))
        self.assertEqual(self.kinds("release_cap"), [])

    def test_an_unreadable_cost_is_at_the_limit(self):
        self.cap(100)
        self.path("lead").write_text("nonsense\n")
        found = self.shown(100)
        self.assertEqual((found["total_usd"], found["unread"]), (None, 1))
        self.assertEqual(self.start().action, "ask")


class ConductorStarts(CapCase):
    LIST = "# Releases\n\n## One\n\nstate: {one}\n\n## Two\n\n## Three\n\nstate: open\n"

    def queue(self, ticket, release, one="open", text=None):
        """Commit releases.md (release One in state `one`) and a ticket of `release`."""
        folder = self.repo / "docs" / "queue"
        (folder / "tickets").mkdir(parents=True, exist_ok=True)
        (folder / "releases.md").write_text(text or self.LIST.format(one=one))
        (folder / "tickets" / f"{ticket}.md").write_text(f"---\nnumber: {ticket}\nrelease: {release}\n---\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "queue", "--allow-empty")

    def begin(self, ticket, later=0):
        """What the Conductor's job of `ticket` says, recorded `later` seconds from now."""
        real = time.gmtime
        with mock.patch("time.gmtime", lambda *a: real(*a) if a else real(time.time() + later)):
            return release_budget.conductor_release(self.data, self.repo, str(ticket))

    def test_the_first_release_on_record_names_the_count_and_leaves_its_start(self):
        self.cap(100)
        self.spend("lead", 12)
        since = self.shown(100)["since"]
        self.queue(1, "One")
        self.assertIn("counts from when the cap was set", self.begin(1, later=30))
        found = self.shown(100)
        self.assertEqual((found["release"], found["since"], Decimal(found["total_usd"])), ("One", since, Decimal(12)))

    def test_while_the_release_before_is_open_the_count_goes_on(self):
        self.queue(1, "One")
        self.begin(1)
        self.queue(2, "Two")
        self.assertIn("'One' is still open", self.begin(2))
        self.assertEqual([e["name"] for e in self.kinds("release")], ["One"])

    def test_the_count_moves_when_the_release_before_is_finished(self):
        self.cap(100)
        self.queue(1, "One")
        self.begin(1)
        self.spend("lead", 12)
        self.queue(2, "Two", one="shipped")
        self.assertIn("'Two' started", self.begin(2, later=30))
        self.spend("lead", 3, after=40)
        found = self.shown(100)
        self.assertEqual((found["release"], Decimal(found["total_usd"])), ("Two", Decimal(3)))

    def test_a_release_no_longer_listed_is_finished(self):
        self.queue(1, "One")
        self.begin(1)
        self.queue(2, "Two", text="# Releases\n\n## Two\n")
        self.assertIn("'Two' started", self.begin(2))

    def test_the_same_release_never_starts_twice(self):
        self.queue(1, "One")
        self.begin(1)
        self.queue(2, "Two", one="shipped")
        self.begin(2)
        self.queue(3, "one")
        self.assertEqual(self.begin(3), "")
        self.assertEqual([e["name"] for e in self.kinds("release")], ["One", "Two"])

    def test_the_users_own_start_moves_the_count(self):
        self.cap(100)
        self.queue(1, "One")
        self.begin(1)
        self.on()
        self.terminal("release", "start", "--name", "mine")
        self.assertEqual(release_budget.capped(self.data, self.repo)[0], "mine")

    def test_the_list_is_read_from_the_default_branch(self):
        self.queue(1, "Next")
        (self.repo / "docs" / "queue" / "releases.md").write_text("## Next\n")  # a draft, not on main yet
        self.assertIn("no start recorded", self.begin(1))
        self.assertEqual(self.kinds("release"), [])

    def test_a_shipped_release_is_never_a_new_one(self):
        self.queue(1, "One", one="shipped")
        self.assertIn("is shipped, not open", self.begin(1))
        self.assertEqual(self.kinds("release"), [])

    def test_a_job_whose_release_cannot_be_told_says_nothing(self):
        self.assertEqual(self.begin(9), "")

    def test_autonomous_modes_count_follows_only_the_users_starts(self):
        self.queue(1, "One")
        self.on("--limit", "10")
        self.spend("lead", 12)
        self.begin(1)
        self.queue(2, "Two", one="shipped")
        self.begin(2, later=30)
        self.assertEqual(self.total(), Decimal(12))

    def test_adding_jobs_records_their_release_once(self):
        self.queue(1, "One")
        one = nest.Nest(SimpleNamespace(), self.data, self.values(), self.repo)
        self.assertEqual(one._new_releases([{"id": "a", "ticket": "1"}, {"id": "b", "ticket": "1"}]),
                         ["release 'One' is on record: its budget per release counts from when the cap was set"])


class CapCommand(CapCase):
    """Changing the budget per release through the command line asks first."""

    def call(self, command):
        return gates.check({"tool": "Bash", "input": {"command": command}}, self.ctx())

    def settings(self, rest):
        return self.call(f'python3 "/plugin/scripts/orchestra.py" --data d --project p settings {rest}')

    def test_set_and_reset_ask(self):
        for rest in (f"--set {KEY}=100", f"--scope project --set={KEY}=5", f"--reset {KEY}"):
            decision = self.settings(rest)
            self.assertEqual((decision.action, decision.gate), ("ask", "config"), rest)

    def test_reading_and_other_settings_do_not(self):
        for rest in ("--text", "--set gates.pr.mode=ask", "--reset gates.pr.mode"):
            self.assertEqual(self.settings(rest).action, "allow", rest)
        for command in (f"grep {KEY} notes.md", f'git commit -m "settings --set {KEY}=1"'):
            self.assertEqual(self.call(command).action, "allow", command)

    def test_it_asks_with_the_config_gate_off(self):
        self.save(**{"gates.config.mode": "off"})
        self.assertEqual(self.settings(f"--set {KEY}=100").action, "ask")

    def test_one_yes_lets_it_through_once(self):
        first = self.settings(f"--set {KEY}=100")
        self.say_yes(first.id)
        self.assertEqual(self.settings(f"--set {KEY}=100").action, "allow")
        self.assertEqual(self.settings(f"--set {KEY}=100").action, "ask")


class CapProjectFile(CapCase):
    """A write to a project's settings file that holds or names the budget per release asks first."""

    def file(self, **values):
        path = self.repo / ".claude" / "orchestra.json"
        path.parent.mkdir(exist_ok=True)
        if values:
            path.write_text(json.dumps({f"gates.{k}": v for k, v in values.items()}))
        return path

    def call(self, tool, **given):
        return gates.check({"tool": tool, "input": given}, self.ctx())

    def test_a_file_that_holds_it_asks(self):
        path = self.file(**{"budget.release_cap_usd": 5})
        for tool, given in (("Edit", {"file_path": str(path), "old_string": "5", "new_string": "6"}),
                            ("Write", {"file_path": str(path), "content": "{}"}),
                            ("Bash", {"command": "echo '{}' > .claude/orchestra.json"})):
            decision = self.call(tool, **given)
            self.assertEqual((decision.action, decision.gate), ("ask", "config"), tool)

    def test_new_content_that_names_it_asks(self):
        path = self.file()
        text = json.dumps({KEY: 5})
        for tool, given in (("Write", {"file_path": str(path), "content": text}),
                            ("Bash", {"command": f"echo '{text}' > .claude/orchestra.json"})):
            self.assertEqual(self.call(tool, **given).action, "ask", tool)

    def test_other_writes_to_the_file_are_untouched(self):
        path = self.file(**{"pr.mode": "ask"})
        decision = self.call("Edit", file_path=str(path), old_string="ask", new_string="enforce")
        self.assertEqual(decision.action, "allow")
        self.assertEqual(self.call("Bash", command="echo '{}' > .claude/orchestra.json").action, "allow")

    def test_one_yes_with_the_config_gate_off(self):
        self.save(**{"gates.config.mode": "off"})
        given = {"file_path": str(self.file(**{"budget.release_cap_usd": 5})), "content": "{}"}
        first = self.call("Write", **given)
        self.assertEqual(first.action, "ask")
        self.say_yes(first.id)
        self.assertEqual(self.call("Write", **given).action, "allow")
        self.assertEqual(self.call("Write", **given).action, "ask")


class Notices(CapCase):
    def told(self):
        found = [text for key, text in notices.found.items() if key.startswith("release-budget:")]
        notices.found.clear()
        return found

    def test_one_at_70_and_one_at_90_and_no_stop(self):
        self.cap(100)
        self.spend("lead", 50)
        self.assertEqual((self.start().action, self.told()), ("allow", []))
        self.spend("lead", 25)
        self.assertEqual(self.start().action, "allow")
        self.assertIn("70%", self.told()[0])
        self.assertEqual((self.start().action, self.told()), ("allow", []))
        self.spend("lead", 20)
        self.assertEqual(self.start().action, "allow")
        self.assertIn("90%", self.told()[0])
        self.cap(101)
        self.assertEqual((self.start().action, self.told()), ("allow", []))

    def test_a_command_s_check_uses_none_up(self):
        self.cap(100)
        self.spend("lead", 75)
        self.assertEqual(gates.release_stop(self.data, self.repo, self.values(), "a new ticket"), "")
        self.assertEqual(self.told(), [])
        self.start()
        self.assertEqual(len(self.told()), 1)


if __name__ == "__main__":
    unittest.main()
