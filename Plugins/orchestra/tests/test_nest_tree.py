"""The cost tree of nested sessions (orchestra_core/nest_tree.py), over made-up records and transcripts."""

import json
import os
import unittest
from decimal import Decimal
from unittest import mock

from test_nest import NestCase  # puts scripts/ on sys.path
from orchestra_core import ledger, nest_tree, project_key

MODEL = sorted(ledger.load_rates()["models"])[0]
APP_ID = "local_" + "a" * 36


class TreeCase(NestCase):
    def setUp(self):
        super().setUp()
        self.config, self.app = self.base / "config", self.base / "app"
        patches = [mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config), "CLAUDE_PLUGIN_DATA": "",
                                                "CLAUDE_CODE_SESSION_ID": "", "CLAUDE_CODE_HOST_SESSION_ID": ""}),
                   mock.patch.object(nest_tree, "APP_SUPPORT", self.app)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.settings(enabled="true")

    def transcript(self, session, model=MODEL, tokens=1000):
        path = self.config / "projects" / "p" / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        for n, second in enumerate((0, 90)):
            usage = {"input_tokens": tokens, "output_tokens": tokens, "cache_read_input_tokens": 0,
                     "cache_creation_input_tokens": 0}
            lines.append(json.dumps({"type": "assistant", "timestamp": f"2026-01-01T00:0{second // 60}:{second % 60:02}Z",
                                     "message": {"id": f"{session}-{n}", "model": model, "usage": usage}}))
        path.write_text("\n".join(lines) + "\n")
        return path

    def records(self, *jobs):
        folder = self.data / "leads" / project_key.identify(self.repo)["key"] / "foundry"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "jobs.jsonl").write_text("".join(json.dumps(job) + "\n" for job in jobs))
        return folder / "jobs.jsonl"

    def record(self, job="j1", drafters=("d1",), **more):
        return {"id": job, "state": "done", "batch": 1, "lead_cli": "lead", "conductor_cli": "boss",
                "drafters": [{"id": f"{job}-{d}", "state": "accepted", "activity": "implement", "family": "sonnet",
                              "cli": d, "session": f"local_{d}"} for d in drafters], **more}

    def found_tree(self):
        return nest_tree.tree(self.data, app_dir=self.app, project=self.repo)

    def cost(self, *paths):
        calls = [call for path in paths for call in ledger.session_calls(path)]
        return ledger.cost_of_calls(calls, ledger.load_rates()).total


class TreeTest(TreeCase):
    def test_nothing_recorded(self):
        found = self.found_tree()
        self.assertEqual(found["conductors"], [])
        self.assertTrue(found["enabled"])

    def test_totals_match_the_ledger_and_a_session_counts_once(self):
        paths = [self.transcript(s) for s in ("boss", "lead", "d1", "d2")]
        self.records(self.record("j1", ("d1",)), self.record("j2", ("d2", "d1")))
        found = self.found_tree()
        self.assertEqual(Decimal(found["total"]["usd"]), self.cost(*paths))
        self.assertEqual(found["total"]["tokens"], 4 * 4000)
        self.assertEqual(found["total"]["seconds"], 4 * 90)
        self.assertFalse(found["total"]["partial"])
        conductor = found["conductors"][0]
        self.assertEqual(Decimal(conductor["usd"]), self.cost(*paths))
        lead = conductor["leads"][0]
        self.assertEqual(Decimal(lead["usd"]), self.cost(*paths[1:]))
        self.assertEqual(Decimal(lead["own"]["usd"]), self.cost(paths[1]))
        self.assertEqual([len(job["drafters"]) for job in lead["jobs"]], [1, 1])

    def test_an_agent_shows_its_cost_and_is_counted_once(self):
        paths = [self.transcript(s) for s in ("boss", "lead")]
        log = self.transcript("lead/subagents/agent-a1")
        log.with_name("agent-a1.meta.json").write_text("{}")
        agent = {"id": "j1-d1", "state": "accepted", "kind": "agent", "agent_id": "a1", "lead_cli": "lead",
                 "activity": "implement", "family": "sonnet"}
        self.records({**self.record(), "drafters": [agent]})
        found = self.found_tree()
        self.assertEqual(Decimal(found["total"]["usd"]), self.cost(*paths))  # the Lead's holds the agent's
        job = found["conductors"][0]["leads"][0]["jobs"][0]
        self.assertEqual(job["result"], "drafted by an agent and accepted")
        self.assertEqual((job["drafters"][0]["kind"], job["drafters"][0]["tokens"], job["tokens"]),
                         ("agent", 4000, 4000))
        self.assertEqual(found["levels"]["drafter"]["tokens"], 0)
        self.assertEqual(found["total"]["tokens"], 3 * 4000)

    def test_a_job_goes_by_its_name_and_an_agent_by_its_activity(self):
        full = "Orchestra Drafter - A long name Coding"
        agent = {"state": "accepted", "kind": "agent", "activity": "implement", "title": full}
        self.records(
            {**self.record("j1", name="Agents for large jobs", task="A screenful of task text"),
             "drafters": [{**agent, "id": "j1-d1"}, {**agent, "id": "j1-d2", "attempt": 2},
                          {**agent, "id": "j1-d3", "number": 2}]},
            {**self.record("fix-tab-bar", task="More task text"),
             "drafters": [{"id": "fix-tab-bar-d1", "state": "accepted", "cli": "d1", "title": full}]})
        one, two = self.found_tree()["conductors"][0]["leads"][0]["jobs"]
        self.assertEqual((one["title"], two["title"]), ("Agents for large jobs", "fix tab bar"))
        self.assertEqual([row["title"] for row in one["drafters"]], ["Coding", "Coding (try 2)", "Coding 2"])
        self.assertEqual(two["drafters"][0]["title"], full)  # a session's row keeps its title

    def test_an_unknown_model_has_no_dollars(self):
        for session in ("boss", "lead"):
            self.transcript(session)
        self.transcript("d1", model="made-up-model")
        self.records(self.record())
        found = self.found_tree()
        drafter = found["conductors"][0]["leads"][0]["jobs"][0]["drafters"][0]
        self.assertIsNone(drafter["usd"])
        self.assertEqual(drafter["tokens"], 4000)
        self.assertTrue(found["total"]["partial"])
        self.assertEqual(found["total"]["unknown"], ["usd"])
        self.assertIsNotNone(found["total"]["usd"])

    def test_a_deleted_transcript_uses_the_kept_figure(self):
        paths = [self.transcript(s) for s in ("boss", "lead", "d1")]
        self.records(self.record())
        first = self.found_tree()
        paths[2].unlink()
        second = self.found_tree()
        self.assertEqual(second["total"]["usd"], first["total"]["usd"])
        self.assertTrue(second["conductors"][0]["leads"][0]["jobs"][0]["drafters"][0]["kept_from"])

    def test_an_unreadable_transcript_keeps_its_figure_and_is_not_called_gone(self):
        paths = [self.transcript(s) for s in ("boss", "lead", "d1")]
        self.records(self.record())
        first = self.found_tree()
        with paths[2].open("a") as out:
            out.write('{"type": "assistant", "mess\n')
        second = self.found_tree()
        self.assertEqual(second["total"]["usd"], first["total"]["usd"])
        self.assertIsNone(second["conductors"][0]["leads"][0]["jobs"][0]["drafters"][0]["kept_from"])

    def test_old_records_resolve_through_marks_and_the_app_file(self):
        for session in ("cli-lead", "s1"):
            self.transcript(session)
        folder = self.app / "claude-code-sessions" / "a" / "b"
        folder.mkdir(parents=True)
        (folder / f"{APP_ID}.json").write_text(json.dumps({"cliSessionId": "cli-lead"}))
        (self.data / "drafters").mkdir()
        (self.data / "drafters" / "s1.json").write_text(json.dumps(
            {"session": "s1", "job": "j1-d1", "areas": ["/area"], "tools": []}))
        self.records({"id": "j1", "state": "done", "batch": 1, "lead": APP_ID,
                      "drafters": [{"id": "j1-d1", "state": "accepted", "area": "/area", "session": "local_x"}]})
        conductor = self.found_tree()["conductors"][0]
        self.assertIsNone(conductor["own"]["usd"])
        lead = conductor["leads"][0]
        self.assertEqual(lead["own"]["tokens"], 4000)
        self.assertEqual(lead["jobs"][0]["drafters"][0]["tokens"], 4000)

    def test_a_broken_jobs_file_is_named_and_left_alone(self):
        path = self.records()
        path.write_text("not json\n")
        self.assertEqual(self.found_tree()["unread"], [str(path)])
        self.assertEqual(path.read_text(), "not json\n")


class HandedTest(TreeCase):
    """One Drafter session that did several jobs."""

    def setUp(self):
        super().setUp()
        self.transcript("boss")
        self.transcript("lead")

    def calls(self, *seconds, timed=True):
        """The session d1's transcript: a call at each of these seconds."""
        path = self.config / "projects" / "p" / "d1.jsonl"
        lines = []
        for n, second in enumerate(seconds):
            usage = {"input_tokens": 1000, "output_tokens": 1000 + n, "cache_read_input_tokens": 0,
                     "cache_creation_input_tokens": 0}
            record = {"type": "assistant", "message": {"id": f"d1-{n}", "model": MODEL, "usage": usage}}
            if timed:
                record["timestamp"] = f"2026-01-01T00:{second // 60:02}:{second % 60:02}.125Z"
            lines.append(json.dumps(record))
        path.write_text("\n".join(lines) + "\n")
        return path

    def jobs(self, *sinces):
        """j1, then one job handed to the same session for each of `sinces` (seconds, or None for no record of it)."""
        jobs = [self.record("j1")]
        for number, since in enumerate(sinces, 1):
            job = self.record(f"j{number + 1}")
            job["drafters"][0]["handed"] = number
            if since is not None:
                job["drafters"][0]["since"] = f"2026-01-01T00:{since // 60:02}:{since % 60:02}+00:00"
            jobs.append(job)
        return jobs

    def rows(self, found):
        jobs = found["conductors"][0]["leads"][0]["jobs"]
        self.assertEqual([len(job["drafters"]) for job in jobs], [1] * len(jobs))
        return [job["drafters"][0] for job in jobs]

    def figures(self, node):
        return {key: node[key] for key in ("usd", "tokens", "seconds", "partial", "unknown")}

    def totals(self, found):
        conductor = found["conductors"][0]
        return (found["total"], found["levels"], self.figures(conductor), self.figures(conductor["leads"][0]))

    def unknown(self, row):
        self.assertEqual(self.figures(row), {"usd": None, "tokens": None, "seconds": None, "partial": True,
                                             "unknown": ["usd", "tokens", "seconds"]})

    def test_two_jobs_are_split_at_the_hand_over_and_the_totals_stay(self):
        path = self.calls(0, 60, 200, 300)
        unsplit = self.jobs(100)
        del unsplit[1]["drafters"][0]["handed"]  # read as one job's session, as before
        self.records(*unsplit)
        before = self.found_tree()
        self.records(*self.jobs(100))
        found = self.found_tree()
        one, two = self.rows(found)
        self.assertEqual((one["tokens"], two["tokens"]), (4001, 4005))
        self.assertAlmostEqual(one["seconds"], 99.875)
        self.assertAlmostEqual(two["seconds"], 200.25 - 0.125)
        self.assertEqual(one["seconds"] + two["seconds"], 300)
        self.assertEqual(Decimal(one["usd"]) + Decimal(two["usd"]), self.cost(path))
        self.assertEqual(found["conductors"][0]["leads"][0]["jobs"][1]["usd"], two["usd"])
        self.assertEqual(self.totals(found), self.totals(before))

    def test_a_record_with_no_time_is_unknown_and_the_totals_are_whole(self):
        self.calls(0, 60, 200, 300)
        self.records(*self.jobs(100, None))
        found = self.found_tree()
        one, two, three = self.rows(found)
        self.assertEqual(one["tokens"], 4001)
        self.unknown(two)
        self.unknown(three)
        self.assertEqual(found["total"]["tokens"], 2 * 4000 + 8006)
        self.assertFalse(found["total"]["partial"])

    def test_a_call_with_no_time_leaves_every_share_unknown(self):
        self.calls(0, 60, timed=False)
        self.records(*self.jobs(30))
        found = self.found_tree()
        for row in self.rows(found):
            self.unknown(row)
        self.assertEqual(found["total"]["tokens"], 2 * 4000 + 4001)
        self.assertFalse(found["total"]["partial"])

    def test_a_deleted_session_keeps_the_split_taken_from_one_job(self):
        path = self.calls(0, 60, 200, 300)
        jobs = self.jobs(100)
        self.records(*jobs)
        nest_tree.take(self.data, jobs[:1], self.app)  # the cuts come from the whole file
        first = self.found_tree()
        path.unlink()
        second = self.found_tree()
        self.assertEqual([self.figures(row) for row in self.rows(second)],
                         [self.figures(row) for row in self.rows(first)])
        self.assertTrue(all(row["kept_from"] for row in self.rows(second)))
        self.assertEqual(second["total"], first["total"])

    def test_a_kept_split_is_not_lost_to_a_poorer_one(self):
        path = self.calls(0, 60, 200, 300)
        self.records(*self.jobs(100))
        first = [self.figures(row) for row in self.rows(self.found_tree())]
        self.records(*self.jobs(None))
        nest_tree.take(self.data, self.jobs(None), self.app)
        self.records(*self.jobs(100))
        path.unlink()
        self.assertEqual([self.figures(row) for row in self.rows(self.found_tree())], first)

    def test_a_kept_figure_with_no_split_is_unknown_for_each_job(self):
        path = self.calls(0, 60, 200, 300)
        self.records(self.record("j1"))
        total = self.found_tree()["total"]
        self.assertNotIn("split", json.loads(nest_tree.costs_file(self.data).read_text())["d1"])
        path.unlink()
        self.records(*self.jobs(100))
        found = self.found_tree()
        for row in self.rows(found):
            self.unknown(row)
        self.assertEqual(found["total"], total)


class RecordTest(TreeCase):
    def test_new_id_fields_and_commands_survive_a_failure_to_take_figures(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "boss", "CLAUDE_CODE_HOST_SESSION_ID": APP_ID}):
            self.brief("j1")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "lead"}):
            self.ok("next", "--plugin", "foundry")
        self.prepared()
        job = json.loads(self.jobs_file().read_text())
        self.assertEqual((job["conductor_cli"], job["conductor"], job["lead_cli"]), ("boss", APP_ID, "lead"))
        self.assertEqual(job["drafters"][0]["cli"], "s1")
        with mock.patch.object(nest_tree, "take", side_effect=RuntimeError("no")):
            self.ok("drafters", "--plugin", "foundry")
            self.ok("note", "--plugin", "foundry", "--text", "x")
            self.ok(*self.job("drop"))

    def test_drafters_keeps_the_figures(self):
        self.brief("j1")
        self.prepared()
        self.transcript("s1")
        self.ok("drafters", "--plugin", "foundry")
        self.assertIn("s1", json.loads(nest_tree.costs_file(self.data).read_text()))


if __name__ == "__main__":
    unittest.main()
