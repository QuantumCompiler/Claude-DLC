"""The app's Autonomous page (orchestra_core/autonomous_page.py and page_server.py's routes): ticket 134."""

import http.client
import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import page_server  # noqa: E402
from orchestra_core import approvals, aside, autonomous, autonomous_page, phone, stop_all  # noqa: E402
from test_autonomous import Case  # noqa: E402

TOKEN = "t" * 24


class PageCase(Case):
    def setUp(self):
        super().setUp()
        self.hub = self.base / "hub"
        patch = mock.patch.dict(os.environ, {"CLAUDE_HUB_DIR": str(self.hub),
                                             "CLAUDE_CONFIG_DIR": str(self.base / "config")})
        patch.start()
        self.addCleanup(patch.stop)
        self.key = autonomous._who(self.repo)[0]
        self.register(self.repo, "repo")

    def register(self, repo, name):
        folder = autonomous_page.pkey.hub_root(self.data) / "projects" / autonomous._who(repo)[0]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "orchestra.json").write_text(json.dumps(
            {"plugin": "orchestra", "project": {"name": name, "paths": [str(repo)]}, "last_used": "2026-01-01"}))

    def turn_on(self, stops=autonomous.STOPS, project=None):
        autonomous._write(self.data, project or self.repo, autonomous.State(on=True, stops=stops), "terminal", "")

    def add_choice(self, chosen="a list", ticket="101"):
        return autonomous.add_choice(self.data, self.repo,
                                     {"chosen": chosen, "others": ["a database"], "why": "small", "ticket": ticket}, {})

    def page(self, remote=False):
        return autonomous_page.page(self.data, remote)

    def row(self, page, key=None):
        return next(p for p in page["projects"] if p["key"] == (key or self.key))


class Data(PageCase):
    def test_with_no_project_recorded_the_list_is_empty_and_a_stop_still_shows(self):
        (autonomous_page.pkey.hub_root(self.data) / "projects" / self.key / "orchestra.json").unlink()
        page = self.page()
        self.assertEqual(page["projects"], [])
        self.assertFalse(page["stopped"]["stopped"])
        stop_all.stop(self.data, how="app")
        page = self.page()
        self.assertEqual(page["projects"], [])
        self.assertTrue(page["stopped"]["stopped"])
        self.assertTrue(page["stopped"]["resume"]["send"])

    def test_empty_lists_the_project_off_with_the_confirmation_and_the_words(self):
        page = self.page()
        self.assertEqual((page["waiting"], page["choices"], page["stopped"]["stopped"]), ([], [], False))
        row = self.row(page)
        self.assertFalse(row["on"])
        self.assertIsNone(row["release"])
        self.assertEqual(row["turn_on"]["stops"], list(autonomous.STOPS))
        self.assertIn("Autonomous Mode on.", row["turn_on"]["summary"])
        self.assertEqual(row["turn_on"]["send"], autonomous_page.TURN_ON)
        self.assertIn("autonomous on", row["turn_on"]["command"])

    def test_reading_the_page_records_no_yes_and_turns_nothing_on(self):
        before = approvals.read(self.data)
        self.page()
        self.assertEqual(approvals.read(self.data), before)
        self.assertFalse(self.state().on)

    def test_a_project_in_the_mode_shows_stops_limit_and_release(self):
        self.turn_on(("irreversible", "merging"))
        row = self.row(self.page())
        self.assertEqual((row["on"], row["stops"], row["limit_usd"]), (True, ["irreversible", "merging"], 50))
        self.assertEqual(sorted(row["release"]), sorted(
            ["release", "since", "ticked", "limit_usd", "total_usd", "counted_usd", "at_limit", "problem", "not_counted"]))
        self.assertIsNone(row["turn_on"])
        self.assertEqual(row["off"]["send"], autonomous_page.TURN_OFF)

    def test_what_waits_for_the_user_is_named_by_its_project(self):
        self.turn_on()
        aside.add(self.data, self.repo, {"ticket": "7", "reason": "merge-waits", "needs": "merge it", "pr": "3"}, {})
        [one] = self.page()["waiting"]
        self.assertEqual((one["key"], one["name"], one["ticket"], one["needs"], one["pr"]),
                         (self.key, "repo", "7", "merge it", "3"))
        self.assertEqual(one["reason_words"], aside.REASONS["merge-waits"])

    def test_choices_are_newest_first_with_the_words_that_reverse_them(self):
        self.turn_on()
        self.add_choice()
        [one] = self.page()["choices"]
        self.assertEqual((one["name"], one["chosen"], one["unread"]), ("repo", "a list", True))
        self.assertEqual(len(one["reverse"]), 1)
        self.assertIn("ticket 101", one["reverse"][0])
        self.assertIn("a database", one["reverse"][0])

    def test_one_choice_is_marked_read_and_the_others_stay_unread(self):
        self.turn_on()
        self.add_choice("a list", "1")
        self.add_choice("a tree", "2")
        first = next(c for c in self.page()["choices"] if c["ticket"] == "1")
        self.assertTrue(autonomous_page.mark_read(self.data, self.key, first["id"]))
        self.assertEqual({c["ticket"]: c["unread"] for c in self.page()["choices"]}, {"1": False, "2": True})
        self.assertEqual([c["ticket"] for c in autonomous.unread_choices(self.data, self.repo)], ["2"])

    def test_an_unknown_choice_or_project_is_not_marked(self):
        self.turn_on()
        self.add_choice()
        self.assertFalse(autonomous_page.mark_read(self.data, self.key, "nope"))
        self.assertFalse(autonomous_page.mark_read(self.data, "nope", self.page()["choices"][0]["id"]))
        self.assertTrue(self.page()["choices"][0]["unread"])

    def test_stopped_shows_the_words_and_the_command_that_resume(self):
        self.turn_on()
        stop_all.stop(self.data, how="app")
        stopped = self.page()["stopped"]
        self.assertEqual((stopped["stopped"], stopped["how"]), (True, "app"))
        self.assertEqual(stopped["resume"]["send"], f"approve {stop_all.ident(self.data)}")
        self.assertTrue(stopped["resume"]["command"].endswith("autonomous resume"))

    def test_the_phone_is_given_nothing_to_send_or_run(self):
        other = self.make_repo("other")
        self.register(other, "other")
        self.turn_on()
        stop_all.stop(self.data, how="app")
        page = self.page(remote=True)
        self.assertTrue(page["remote"])
        self.assertNotIn("resume", page["stopped"])
        self.assertIsNone(self.row(page)["off"])
        off = self.row(page, autonomous._who(other)[0])
        self.assertNotIn("send", off["turn_on"])
        self.assertNotIn("command", off["turn_on"])

    def test_the_hub_rows_mark_only_projects_in_the_mode(self):
        rows = [{"key": self.key, "paths": [str(self.repo)]}]
        self.assertEqual(autonomous_page.marked(self.data, rows), rows)
        self.turn_on(("outward",))
        [row] = autonomous_page.marked(self.data, rows)
        self.assertEqual((row["autonomous"], row["waiting"]), (["outward"], 0))

    def test_the_gates_of_a_project(self):
        self.assertEqual(autonomous_page.gates(self.data, self.repo), {"on": False})
        self.assertEqual(autonomous_page.gates(self.data, None), {"on": False})
        self.save(**{"gates.mr.mode": "enforce", "gates.destructive.mode": "ask", "gates.outward.mode": "ask"})
        self.turn_on(("irreversible", "merging"))
        found = autonomous_page.gates(self.data, self.repo)
        rows = {g["gate"]: g for g in found["gates"]}
        self.assertEqual((rows["destructive"]["stop"], rows["destructive"]["ticked"], rows["destructive"]["now"]),
                         ("irreversible", True, "ask"))
        self.assertEqual((rows["mr"]["now"], rows["mr"]["saved"]), ("enforce", "enforce"))
        self.assertIn("stricter", rows["mr"]["note"])
        self.assertEqual((rows["outward"]["saved"], rows["outward"]["now"], rows["outward"]["ticked"]),
                         ("ask", "warn", False))
        self.assertEqual(rows["config"]["stop"], "")
        self.assertIn("No stop covers it", rows["config"]["note"])
        self.assertIn("Recommended", rows["question"]["note"])


class Routes(PageCase):
    def serve(self, hosts=None, preview=False):
        port = [0]
        options = {"attempts": phone.Attempts()} if hosts else {}
        handler = page_server.make_handler(TOKEN, "<!doctype html>", port, self.data, self.repo, [0.0], hosts,
                                           preview=preview, **options)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        port[0] = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return port[0]

    def call(self, port, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        sent = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json", "X-Token": TOKEN}
        sent.update(headers or {})
        connection.request(method, path, body=None if body is None else json.dumps(body), headers=sent)
        answer = connection.getresponse()
        data = answer.read()
        connection.close()
        return answer.status, json.loads(data)

    def test_the_page_and_the_gates_are_read(self):
        port = self.serve()
        self.turn_on()
        status, page = self.call(port, "GET", "/api/autonomous")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(page), ["choices", "phone_stop", "projects", "remote", "stopped", "waiting"])
        status, gates = self.call(port, "GET", "/api/autonomous/gates")
        self.assertEqual((status, gates["on"]), (200, True))
        status, gates = self.call(port, "GET", f"/api/autonomous/gates?project={self.key}")
        self.assertEqual((status, gates["on"]), (200, True))
        status, gates = self.call(port, "GET", "/api/autonomous/gates?project=unknown")
        self.assertEqual(status, 200)

    def test_the_hub_route_marks_the_project(self):
        port = self.serve()
        self.turn_on(("merging",))
        status, hub = self.call(port, "GET", "/api/hub")
        self.assertEqual(status, 200)
        self.assertEqual(next(p for p in hub["projects"] if p["key"] == self.key)["autonomous"], ["merging"])

    def test_stop_everything_stops(self):
        port = self.serve()
        self.turn_on()
        status, page = self.call(port, "POST", "/api/autonomous/stop", {})
        self.assertEqual((status, page["stopped"]["stopped"], page["stopped"]["how"]), (200, True, "app"))
        self.assertTrue(stop_all.state(self.data)["stopped"])

    def test_there_is_no_route_that_resumes_or_turns_the_mode_on(self):
        port = self.serve()
        for path in ("/api/autonomous/resume", "/api/autonomous/on", "/api/autonomous"):
            status, _ = self.call(port, "POST", path, {})
            self.assertEqual(status, 404, path)
        self.assertFalse(self.state().on)

    def test_a_choice_is_marked_read(self):
        port = self.serve()
        self.turn_on()
        self.add_choice()
        choice = self.page()["choices"][0]["id"]
        status, page = self.call(port, "POST", "/api/autonomous/read", {"key": self.key, "choice": choice})
        self.assertEqual((status, page["choices"][0]["unread"]), (200, False))
        for body in ({}, [], {"key": self.key}, {"key": self.key, "choice": "nope"}, {"key": 1, "choice": 2}):
            self.assertEqual(self.call(port, "POST", "/api/autonomous/read", body)[0], 400, body)

    def test_writes_need_the_token_and_the_local_host(self):
        port = self.serve()
        for path in ("/api/autonomous/stop", "/api/autonomous/read"):
            self.assertEqual(self.call(port, "POST", path, {}, {"X-Token": "wrong"})[0], 403, path)
            self.assertEqual(self.call(port, "POST", path, {}, {"Host": "evil.example:80"})[0], 403, path)
        self.assertFalse(stop_all.state(self.data)["stopped"])

    def test_a_preview_marks_no_choice_read(self):
        port = self.serve(preview=True)
        self.turn_on()
        self.add_choice()
        body = {"key": self.key, "choice": self.page()["choices"][0]["id"]}
        self.assertEqual(self.call(port, "POST", "/api/autonomous/read", body)[0], 403)
        self.assertTrue(self.page()["choices"][0]["unread"])

    def test_the_phone_only_looks(self):
        port = self.serve(hosts=["phone.test"])
        self.turn_on()
        self.add_choice()
        choice = self.page()["choices"][0]["id"]
        headers = {"Host": f"phone.test:{port}", "Cookie": f"orchestra={phone.secret(self.data)['cookie']}",
                   "X-Token": phone.page_key(self.data)}
        status, page = self.call(port, "GET", "/api/autonomous", headers=headers)
        self.assertEqual((status, page["remote"]), (200, True))
        self.assertEqual(self.call(port, "POST", "/api/autonomous/stop", {}, headers)[0], 403)
        self.assertEqual(self.call(port, "POST", "/api/autonomous/read",
                                   {"key": self.key, "choice": choice}, headers)[0], 403)
        self.assertFalse(stop_all.state(self.data)["stopped"])
        self.assertTrue(self.page()["choices"][0]["unread"])


if __name__ == "__main__":
    unittest.main()
