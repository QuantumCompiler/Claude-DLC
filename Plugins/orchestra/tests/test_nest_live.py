"""What is being worked on now (orchestra_core/nest_tree.live and /api/nest/live), over made-up records and
transcripts whose file times are set."""

import http.client
import json
import os
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from test_nest import NestCase  # puts scripts/ on sys.path
import page_server
from orchestra_core import nest_tree, phone, project_key

NOW = time.time()
RECENT, QUIET, LONG = 10, nest_tree.ACTIVE_SECONDS + 60, nest_tree.QUIET_SECONDS + 60
STARTED = "2026-01-01T10:00:00+00:00"
APP_ID = "local_" + "a" * 36


class LiveCase(NestCase):
    def setUp(self):
        super().setUp()
        self.config = self.base / "config"
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        patch.start()
        self.addCleanup(patch.stop)
        self.key = project_key.identify(self.repo)["key"]

    def transcript(self, session, age, sub=False):
        path = self.config / "projects" / "p" / f"{session}.jsonl"
        if sub:
            path = self.config / "projects" / "p" / session / "subagents" / "agent-1.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not read\n")
        os.utime(path, (NOW - age, NOW - age))

    def records(self, *jobs, plugin="foundry"):
        folder = self.data / "leads" / self.key / plugin
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "jobs.jsonl").write_text("".join(json.dumps(job) + "\n" for job in jobs))
        return folder / "jobs.jsonl"

    def record(self, job="j1", state="running", drafter="open", lead="lead", **more):
        """One line of a jobs file (NestCase.job is the command's arguments)."""
        drafters = [] if drafter is None else [{"id": f"{job}-d1", "state": drafter, "cli": f"{job}-drafter",
                                                 "session": "local_x", "since": STARTED, "title": "A title"}]
        return {"id": job, "state": state, "batch": 1, "lead_cli": lead, "task": "secret task text",
                "drafters": drafters, **more}

    def live(self):
        return nest_tree.live(self.data, self.key, now=NOW)

    def doing(self):
        return [(row["name"], row["doing"]) for row in self.live()["jobs"]]


class LiveTest(LiveCase):
    def test_no_lead(self):
        self.assertEqual(self.live(), {"state": "ok", "leads": False, "jobs": []})

    def test_a_running_job_with_a_ticket_and_one_without(self):
        self.records(self.record("j1", ticket="127"), self.record("fix-tab-bar", lead="lead"),
                     self.record("j3", name="Tidy the docs"))
        for session in ("j1-drafter", "fix-tab-bar-drafter", "j3-drafter"):
            self.transcript(session, RECENT)
        self.transcript("lead", QUIET)
        rows = self.live()["jobs"]
        self.assertEqual(rows[0], {"plugin": "foundry", "name": "ticket 127", "ticket": "127", "doing": "writing",
                                   "since": STARTED})
        self.assertEqual([(r["name"], r["ticket"]) for r in rows[1:]], [("fix tab bar", None), ("Tidy the docs", None)])
        self.assertNotIn("secret", json.dumps(rows))

    def test_a_name_that_is_the_jobs_id_reads_as_no_name(self):
        self.records(self.record("fix-tab-bar", name="fix-tab-bar"), self.record("j2", name="j2", ticket="127"))
        self.assertEqual([row["name"] for row in self.live()["jobs"]], ["fix tab bar", "ticket 127"])

    def test_with_no_transcript_it_is_unknown_only_while_the_jobs_file_is_fresh(self):
        path = self.records(self.record())
        self.assertEqual(self.doing(), [("j1", "unknown")])
        os.utime(path, (NOW - LONG, NOW - LONG))
        self.assertEqual(self.doing(), [])

    def test_a_long_quiet_transcript_drops_the_job_though_the_other_is_missing(self):
        self.records(self.record())
        for session, other in (("lead", "j1-drafter"), ("j1-drafter", "lead")):
            with self.subTest(session):
                self.transcript(session, QUIET)
                self.assertEqual(self.doing(), [("j1", "unknown")])
                self.transcript(session, LONG)
                self.assertEqual(self.doing(), [])
                (self.config / "projects" / "p" / f"{session}.jsonl").unlink()
                self.assertFalse((self.config / "projects" / "p" / f"{other}.jsonl").exists())

    def test_checking_waiting_and_unknown(self):
        self.records(self.record())
        self.assertEqual(self.doing(), [("j1", "unknown")])
        self.transcript("lead", RECENT)
        self.transcript("j1-drafter", QUIET)
        self.assertEqual(self.doing(), [("j1", "checking")])
        self.transcript("lead", QUIET)
        self.assertEqual(self.doing(), [("j1", "waiting")])
        self.transcript("lead", QUIET, sub=True)
        self.transcript("lead", LONG)
        self.transcript("j1-drafter", LONG)
        self.assertEqual(self.doing(), [("j1", "waiting")])  # its sub-agent wrote more recently

    def test_a_stopped_or_long_quiet_job_is_not_listed(self):
        self.records(self.record("j1"), self.record("j2", state="stopped"))
        for session in ("lead", "j1-drafter", "j2-drafter"):
            self.transcript(session, LONG)
        self.assertEqual(self.doing(), [])
        self.transcript("lead", RECENT)
        self.records(self.record("j2", state="stopped"))
        self.assertEqual(self.doing(), [])

    def test_a_done_job_is_not_listed_though_its_lead_is_active(self):
        self.records(self.record("j1", state="done", drafter="accepted", pr="12"))
        self.transcript("lead", RECENT)
        self.assertEqual(self.doing(), [])
        earlier = self.record("j2", state="todo", drafter="dropped")
        earlier["drafters"][0]["since"] = "2026-01-01T09:00:00+00:00"
        self.records(self.record("j1", state="done", drafter="accepted"), earlier)  # the latest work is done
        self.assertEqual(self.doing(), [])

    def test_a_lead_with_no_open_drafter_is_checking_its_last_job_while_active(self):
        first = self.record("j1", state="todo", drafter="dropped")
        second = self.record("j2", state="todo", drafter="dropped")
        second["drafters"][0]["since"] = "2026-01-01T09:00:00+00:00"
        self.records(first, second, self.record("j3", state="todo", drafter=None, lead=None))
        self.transcript("lead", RECENT)
        self.assertEqual(self.doing(), [("j1", "checking")])  # the latest start, not the last line
        self.assertEqual(self.live()["jobs"][0]["since"], STARTED)
        self.transcript("lead", QUIET)
        self.assertEqual(self.doing(), [])
        self.assertTrue(self.live()["leads"])

    def test_no_start_recorded_leaves_it_out(self):
        job = self.record()
        del job["drafters"][0]["since"]
        self.records(job)
        self.assertIsNone(self.live()["jobs"][0]["since"])

    def test_only_the_latest_batch_and_every_plugin(self):
        self.records(self.record("old"), {**self.record("new"), "batch": 2})
        self.records(self.record("other", lead="lead2"), plugin="charter")
        self.assertEqual([(r["plugin"], r["name"]) for r in self.live()["jobs"]],
                         [("charter", "other"), ("foundry", "new")])

    def test_a_lead_the_app_deleted_is_not_listed(self):
        folder = self.base / "app" / "claude-code-sessions" / "a" / "b"
        folder.mkdir(parents=True)
        (folder / ("deleted_" + "a" * 36)).write_text("")
        self.records({**self.record(lead=None), "lead": APP_ID})
        self.assertEqual(self.doing(), [])

    def test_unreadable_data_is_said_and_never_reads_as_nobody(self):
        self.records().write_text("not json\n")
        self.assertEqual(self.live(), {"state": "unreadable", "leads": False, "jobs": []})
        self.records(self.record(), plugin="charter")
        found = self.live()
        self.assertEqual((found["state"], len(found["jobs"])), ("unreadable", 1))

    def test_nest_records_the_start(self):
        self.settings(enabled="on")
        self.brief("j1")
        self.prepared()
        self.assertIn("since", json.loads(self.jobs_file().read_text())["drafters"][0])


class LiveRouteTest(LiveCase):
    def setUp(self):
        super().setUp()
        self.hub = self.base / "hub"
        folder = self.hub / "projects" / self.key
        folder.mkdir(parents=True)
        (folder / "orchestra.json").write_text(json.dumps({
            "project": {"name": "Demo", "paths": [str(self.repo)]}, "plugin": "orchestra", "last_used": "2026-01-01"}))
        (self.repo / ".claude" / "charter").mkdir(parents=True)
        (self.repo / ".claude" / "charter" / "atlas.json").write_text('{"out": "atlas"}')
        (self.repo / "atlas" / "tickets").mkdir(parents=True)
        (self.repo / "atlas" / "index.html").write_text("<html></html>")
        (self.repo / "atlas" / "tickets" / "search.json").write_text(json.dumps(
            [{"a": "issue-127", "k": "#127", "t": "Live list", "s": "prog"},
             {"k": "#5", "t": "No anchor", "s": "prog"},
             {"a": 6, "k": "#6", "t": "Odd anchor", "s": "prog"},
             {"a": "issue-1", "k": "#1", "t": "Done", "s": "done"}]))
        patches = [mock.patch.dict(os.environ, {"CLAUDE_HUB_DIR": str(self.hub)}),
                   mock.patch("orchestra_core.project_key.throwaway", return_value=False)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def get(self, path, *extra, cookie=False):
        port_box = [0]
        server = ThreadingHTTPServer(("127.0.0.1", 0), page_server.make_handler(
            "tok", "", port_box, self.data, None, [0.0], *extra))
        server.daemon_threads = True
        port_box[0] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            headers = {"Host": f"127.0.0.1:{port_box[0]}", "X-Token": "tok"}
            if cookie:  # signed in as the phone, with its own key
                headers["Cookie"] = f"orchestra={phone.secret(self.data)['cookie']}"
                headers["X-Token"] = phone.page_key(self.data)
            conn = http.client.HTTPConnection("127.0.0.1", port_box[0], timeout=20)
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            out = response.status, json.loads(response.read())
            conn.close()
            return out
        finally:
            server.shutdown()
            server.server_close()

    def test_flagged_tickets_show_with_no_lead_at_work(self):
        for path in ("/api/nest/live", f"/api/nest/live?project={self.key}"):
            status, body = self.get(path)
            self.assertEqual(status, 200)
            self.assertEqual(body, {"projects": [{
                "key": self.key, "name": "Demo", "atlas": True,
                "flagged": [{"key": "#127", "title": "Live list", "anchor": "issue-127"},
                            {"key": "#5", "title": "No anchor", "anchor": None},
                            {"key": "#6", "title": "Odd anchor", "anchor": None}],
                "state": "ok", "leads": False, "jobs": []}]})

    def test_a_jobs_ticket_has_the_atlass_anchor_when_the_atlas_has_it(self):
        self.records(self.record("j1", ticket="127"), self.record("j2", ticket="#1"), self.record("j3", ticket="999"),
                     self.record("j4", ticket="5"), self.record("j5"))
        status, body = self.get("/api/nest/live")
        self.assertEqual(status, 200)
        self.assertEqual([(job["ticket"], job["anchor"]) for job in body["projects"][0]["jobs"]],
                         [("127", "issue-127"), ("1", "issue-1"), ("999", None), ("5", None), (None, None)])

    def test_it_is_not_served_on_the_phone_address(self):
        status, body = self.get("/api/nest/live", ["127.0.0.1"], phone.Attempts(), cookie=True)
        self.assertEqual((status, body), (403, {"error": "work in progress is only shown on the Mac"}))


if __name__ == "__main__":
    unittest.main()
