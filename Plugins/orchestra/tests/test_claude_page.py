"""The page of Orchestra for the Claude app (orchestra_core/claude_page.py): only allowed fields, escaped, with no
projects, unchanged data, and no record written by building it."""

import contextlib
import io
import json
import os
import shutil
import unittest
from datetime import datetime, timezone
from unittest import mock

from test_autonomous import Case, git

import orchestra  # noqa: E402  (test_autonomous puts the scripts on the path)
from orchestra_core import aside, claude_page, project_key  # noqa: E402

FIRST = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 1, 3, 9, 0, tzinfo=timezone.utc)
PRIVATE = ("/Users/someone/work", "someone@example.com", "192.168.1.20", "482913", "ghp_abcdefgh12345678",
           "src/app/main.py", "https://example.com/x")


class Page(Case):
    def setUp(self):
        super().setUp()
        self.hub = self.base / "hub"
        env = mock.patch.dict(os.environ, {"CLAUDE_HUB_DIR": str(self.hub),
                                           "CLAUDE_CONFIG_DIR": str(self.base / "config")})
        env.start()
        self.addCleanup(env.stop)
        self.out = self.base / "page.html"

    def register(self):
        self.info = project_key.identify(self.repo)
        project_key.register(self.hub, "orchestra", self.info)

    def record(self, folder):
        info = project_key.identify(folder)
        project_key.register(self.hub, "orchestra", info)
        return info

    def jobs(self, *jobs, info=None):
        path = self.data / "leads" / (info or self.info)["key"] / "foundry" / "jobs.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps({"batch": 1, "drafters": [], **job}) + "\n" for job in jobs))

    def build(self, now=FIRST):
        changed = claude_page.build(self.data, self.out, now)
        return changed, self.out.read_text(encoding="utf-8")

    def files(self):
        return {str(path): path.read_bytes() for root in (self.data, self.hub)
                for path in root.rglob("*") if path.is_file()}

    def test_only_the_allowed_fields(self):
        self.register()
        self.jobs({"id": "a", "state": "running", "name": "Tab bar", "task": "secret task words",
                   "check": "secret-command --flag"},
                  {"id": "b", "state": "todo", "name": "Search"},
                  {"id": "c", "state": "done", "name": "Sign out", "done_at": 1000})
        aside._append(self.data, self.repo, {"ticket": "7", "reason": "waits", "needs": "secret need words",
                                             "session": "secret-session"})
        page = claude_page.collect(self.data)
        self.assertEqual(set(page), {"stopped", "projects", "projects_more", "projects_quiet", "plugins"})
        [project] = page["projects"]
        self.assertEqual(set(project), {"name", "autonomous", "spending", "gates", "atlas", "now", "now_more",
                                        "waiting", "waiting_more", "finished", "unreadable"})
        self.assertEqual(set(project["spending"]), {"limit", "spent", "release", "over"})
        for rows, keys in ((project["now"], {"name", "plugin", "doing"}), (project["waiting"], {"name", "note"}),
                           (project["finished"], {"name"}), (project["gates"], {"name", "state"}),
                           (page["plugins"], {"name", "version", "on"})):
            self.assertTrue(rows)
            for row in rows:
                self.assertEqual(set(row), keys)
        _, text = self.build()
        for words in ("Tab bar", "Search", "Sign out", "ticket 7"):
            self.assertIn(words, text)
        for words in ("secret", str(self.base), self.info["key"]):
            self.assertNotIn(words, text)

    def test_a_name_that_looks_private_is_replaced(self):
        for value in PRIVATE:
            self.assertEqual(claude_page.clean(f"fix {value}", "unnamed job"), "unnamed job", value)
        self.assertEqual(claude_page.clean("Add the tab bar", "unnamed job"), "Add the tab bar")
        self.assertEqual(len(claude_page.clean("word " * 40, "x")), claude_page.NAME_MOST)
        self.register()
        self.jobs(*({"id": str(n), "state": "todo", "name": value} for n, value in enumerate(PRIVATE)))
        _, text = self.build()
        for value in PRIVATE:
            self.assertNotIn(value, text)
        self.assertIn("unnamed job", text)

    def test_every_value_is_escaped(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": '<img onerror=y> "&'})
        _, text = self.build()
        self.assertNotIn("<img", text)
        self.assertIn("&lt;img onerror=y&gt; &quot;&amp;", text)

    def test_no_projects(self):
        changed, text = self.build()
        self.assertTrue(changed)
        self.assertTrue(text.startswith("<!DOCTYPE html>"))
        self.assertIn("html{-webkit-text-size-adjust:100%;text-size-adjust:100%}", text)
        self.assertIn("No projects are recorded yet.", text)
        self.assertNotIn("://", text)

    def test_only_the_time_changes_for_unchanged_data(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": "Search"})
        self.assertTrue(self.build(FIRST)[0])
        changed, text = self.build(LATER)
        self.assertFalse(changed)
        self.assertIn("2026-01-03T09:00:00Z", text)
        self.jobs({"id": "a", "state": "todo", "name": "Filters"})
        self.assertTrue(self.build(LATER)[0])

    def test_building_writes_no_record(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": "Search"})
        self.save(**{"gates.budget.release_cap_usd": "5"})
        before = self.files()
        self.build()
        self.assertEqual(self.files(), before)
        self.assertEqual(claude_page.collect(self.data)["projects"][0]["spending"]["limit"], "$5")

    def test_the_atlas_link_is_a_claude_address_only(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": "Search"})
        config = self.repo / ".claude" / "charter" / "atlas.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"artifact": {"url": "https://claude.ai/artifact/abcdefgh12345678"}}))
        self.assertIn('href="https://claude.ai/artifact/abcdefgh12345678"', self.build()[1])
        config.write_text(json.dumps({"artifact": {"url": "https://example.com/abcdefgh12345678"}}))
        self.assertNotIn("<a href", self.build()[1])

    def test_a_version_is_the_installed_copys(self):
        beside, installed = self.base / "beside" / "sample", self.base / "installed" / "sample"
        for folder, version in ((beside, "1.0.0"), (installed, "2.0.0")):
            (folder / ".claude-plugin").mkdir(parents=True)
            (folder / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": version}))
        entries = [("local", {"version": "1.5.0", "installPath": str(installed)})]
        with mock.patch.object(claude_page.hub, "_installed_names", lambda: {"sample"}), \
                mock.patch.object(claude_page.hub, "_names", set), \
                mock.patch.object(claude_page.packs, "find_plugin", lambda name: {"root": beside}), \
                mock.patch.object(claude_page.packs, "_installed_entries", lambda name: entries):
            self.assertEqual([p["version"] for p in claude_page._plugins()], ["2.0.0", "2.0.0"])
            (installed / ".claude-plugin" / "plugin.json").unlink()
            self.assertEqual(claude_page._plugins()[1]["version"], "1.5.0")
            entries.clear()
            self.assertEqual(claude_page._plugins()[1]["version"], "1.0.0")

    def test_an_accepted_job_still_worked_on_shows_once(self):
        self.register()
        self.jobs({"id": "a", "state": "done", "name": "Search", "done_at": 2},
                  {"id": "b", "state": "done", "name": "Sign out", "done_at": 1})
        live = {"state": "ok", "leads": True, "jobs": [{"plugin": "foundry", "name": "Search", "doing": "checking"}]}
        with mock.patch.object(claude_page.nest_tree, "live", lambda *a: live):
            [project] = claude_page.collect(self.data)["projects"]
        self.assertEqual([row["name"] for row in project["now"]], ["Search"])
        self.assertEqual([row["name"] for row in project["finished"]], ["Sign out"])

    def test_with_no_limit_the_spending_is_shown_as_an_estimate(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": "Search"})
        found = {"release": None, "since": "", "problem": "", "total_usd": "12.40"}
        with mock.patch.object(claude_page.release_budget, "figures", lambda *a, **k: found):
            self.assertIn("Spent: about $12, an estimate and not a bill. No limit.", self.build()[1])

    def test_a_project_with_no_folder_left_is_left_out(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": "Search"})
        gone = self.make_repo("gone")
        self.jobs({"id": "a", "state": "todo", "name": "Search"}, info=self.record(gone))
        self.assertEqual(len(claude_page.collect(self.data)["projects"]), 2)
        shutil.rmtree(gone)
        self.assertEqual([p["name"] for p in claude_page.collect(self.data)["projects"]], ["repo"])

    def test_only_gates_that_are_not_off_are_listed(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": "Search"})
        page = claude_page.collect(self.data)
        gate =lambda name, state: {"name": name, "state": state}
        page["projects"][0]["gates"] = [gate("Budget", "Ask"), gate("Scope", "Off"), gate("Config", "Off")]
        text = claude_page.render(page, FIRST)
        self.assertIn("Budget: Ask", text)
        self.assertIn("2 others off", text)
        self.assertNotIn("Scope", text)
        page["projects"][0]["gates"] = [gate("Scope", "Off")]
        self.assertIn("All gates are off.", claude_page.render(page, FIRST))

    def test_a_bare_ticket_number_says_it_is_a_ticket(self):
        self.register()
        self.jobs({"id": "48", "state": "todo"}, {"id": "a", "state": "done", "name": "49", "done_at": 1},
                  {"id": "50", "state": "running"})
        [project] = claude_page.collect(self.data)["projects"]
        self.assertEqual([row["name"] for row in project["now"]], ["ticket 50"])
        self.assertEqual([row["name"] for row in project["waiting"]], ["ticket 48"])
        self.assertEqual([row["name"] for row in project["finished"]], ["ticket 49"])

    def test_over_the_limit_is_said_only_when_the_cost_is_known(self):
        self.register()
        self.save(**{"gates.budget.release_cap_usd": "5"})
        for total, said in (("6", True), ("5", True), ("4", False), (None, False)):
            found = {"release": None, "since": "2026-01-01T00:00:00Z", "problem": "", "total_usd": total}
            with mock.patch.object(claude_page.release_budget, "figures", lambda *a, **k: found):
                self.assertEqual("Over the limit" in self.build()[1], said, total)

    def test_a_folder_of_projects_is_left_out_but_not_for_its_own_worktrees(self):
        self.register()
        self.jobs({"id": "a", "state": "todo", "name": "Search"})
        tree = self.repo / "trees" / "one"
        git(self.repo, "worktree", "add", "-q", "-b", "one", str(tree))
        self.record(tree)
        self.assertEqual([p["name"] for p in claude_page.collect(self.data)["projects"]], ["repo"])
        parent = self.record(self.base)  # holds the repository
        self.jobs({"id": "a", "state": "todo", "name": "Search"}, info=parent)
        page = claude_page.collect(self.data)
        self.assertEqual([p["name"] for p in page["projects"]], ["repo"])
        self.assertEqual(page["projects_quiet"], 0)

    def test_quiet_projects_are_counted_not_listed(self):
        self.register()
        self.assertIn("1 quiet project not shown", self.build()[1])
        self.record(self.make_repo("second"))
        _, text = self.build()
        self.assertIn("2 quiet projects not shown", text)
        self.assertNotIn("No projects are recorded yet.", text)

    def test_a_project_that_has_spent_is_not_quiet(self):
        self.register()
        self.save(**{"gates.budget.release_cap_usd": "5"})
        for total, shown in (("0", 0), ("0.2", 1), (None, 1)):
            found = {"release": None, "since": "2026-01-01T00:00:00Z", "problem": "", "total_usd": total}
            with mock.patch.object(claude_page.release_budget, "figures", lambda *a, **k: found):
                self.assertEqual(len(claude_page.collect(self.data)["projects"]), shown, total)

    def test_folder_names_as_written_and_work_now_comes_first(self):
        for name, state in (("beta", "todo"), ("Alpha-App", "todo"), ("zeta", "running")):
            info = self.record(self.make_repo(name))
            self.jobs({"id": "a", "state": state, "name": "Search"}, info=info)
        self.assertEqual([p["name"] for p in claude_page.collect(self.data)["projects"]],
                         ["zeta", "Alpha-App", "beta"])

    def test_a_ticket_number_shows_the_tickets_title(self):
        self.register()
        tickets = self.repo / "docs" / "queue" / "tickets"
        tickets.mkdir(parents=True)
        for number, title in (("048", '"Add a tab bar"'), ("49", "Sign out"), ("50", "Fix /Users/someone/work")):
            (tickets / f"{number}.md").write_text(f"---\nnumber: {number}\ntitle: {title}\n---\nbody\n")
        self.jobs({"id": "48", "state": "running"}, {"id": "a", "state": "done", "ticket": "49", "done_at": 1},
                  {"id": "50", "state": "todo"})
        aside._append(self.data, self.repo, {"ticket": "49", "reason": "waits"})
        before = self.files()
        [project] = claude_page.collect(self.data)["projects"]
        self.assertEqual([row["name"] for row in project["now"]], ["Add a tab bar"])
        self.assertEqual([row["name"] for row in project["waiting"]], ["Sign out", "ticket 50"])
        self.assertEqual([row["name"] for row in project["finished"]], ["Sign out"])
        self.assertEqual(self.files(), before)

    def test_the_command_says_whether_to_publish(self):
        for expected in ("changed, publish it", "nothing but the time changed"):
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = orchestra.main(["--data", str(self.data), "claude-page", "build", "--out", str(self.out)])
            self.assertEqual(code, 0)
            self.assertIn(expected, said.getvalue())


if __name__ == "__main__":
    unittest.main()
