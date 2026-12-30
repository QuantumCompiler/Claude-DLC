import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import compact, nest, project_key, settings, statusbar  # noqa: E402


class CompactTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.project = Path(self.tmp.name) / "project"
        self.data.mkdir()
        (self.project / ".claude").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def jobs(self, name="jobs.jsonl", **record):
        folder = self.data / "leads" / project_key.identify(self.project)["key"] / "foundry"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / name, "a", encoding="utf-8") as out:
            out.write(json.dumps(record) + "\n")

    def mark(self, session, **extra):
        (self.data / "drafters").mkdir(exist_ok=True)
        (self.data / "drafters" / f"{session}.json").write_text(
            json.dumps({"session": session, "areas": [], "tools": [], **extra}))

    def values(self):
        return settings.load(self.data, self.project, {})["values"]

    def test_each_role_defaults_to_400000(self):
        values = self.values()
        self.assertEqual([compact.tokens(values, role) for role in compact.ROLES], [400000] * 3)

    def test_each_role_is_its_own_setting_for_all_projects_or_one(self):
        settings.save(self.data, self.project, "user", {"nest.compact_tokens.lead": "300000"}, [])
        settings.save(self.data, self.project, "project", {"nest.compact_tokens.drafter": "100000",
                                                           "nest.compact_tokens.conductor": "0"}, [])
        values = self.values()
        self.assertEqual([compact.tokens(values, role) for role in compact.ROLES], [0, 300000, 100000])

    def test_under_claude_codes_limit_is_refused(self):
        for text in ("99999", "1", "-1"):
            with self.assertRaises(settings.SettingsError):
                settings.save(self.data, self.project, "user", {"nest.compact_tokens.lead": text}, [])
        (self.data / "settings.json").write_text('{"nest.compact_tokens.lead": 5000}')
        self.assertEqual(self.values()["nest.compact_tokens.lead"], 400000)

    def test_role_of_a_session(self):
        self.jobs(id="a", conductor_cli="c-1", lead_cli="l-1")
        self.jobs("spares.jsonl", id="s", lead_cli="l-2")
        self.mark("d-1")
        self.mark("bench", bench_run="r")
        found = {s: compact.role_of(self.data, self.project, s) for s in ("c-1", "l-1", "l-2", "d-1", "bench", "x")}
        self.assertEqual(found, {"c-1": "conductor", "l-1": "lead", "l-2": "lead", "d-1": "drafter", "bench": None,
                                 "x": None})
        self.assertIsNone(compact.role_of(self.data, self.project, "../d-1"))

    def test_statusbar_gives_a_role_its_number_and_writes_no_settings_file(self):
        self.jobs(id="a", lead_cli="l-1")
        before = sorted(str(p) for p in self.project.rglob("*"))
        shown = statusbar.state(self.data, self.project, "l-1", environ={})
        self.assertEqual(shown["compact"], {"role": "lead", "tokens": 400000})
        self.assertNotIn("compact", statusbar.state(self.data, self.project, "x", environ={}))
        self.assertEqual(sorted(str(p) for p in self.project.rglob("*")), before)
        self.assertEqual(list(Path(self.tmp.name).rglob("settings*.json")), [])

    def test_a_drafter_takes_the_settings_of_the_project_it_was_placed_in(self):
        settings.save(self.data, self.project, "project", {"nest.compact_tokens.drafter": "200000"}, [])
        self.mark("d-1", project=str(self.project))
        elsewhere = Path(self.tmp.name) / "worktree"
        elsewhere.mkdir()
        shown = statusbar.state(self.data, elsewhere, "d-1", environ={})
        self.assertEqual(shown["compact"], {"role": "drafter", "tokens": 200000})
        self.mark("d-2")  # not placed yet: known by its mark
        shown = statusbar.state(self.data, elsewhere, "d-2", environ={})
        self.assertEqual(shown["compact"], {"role": "drafter", "tokens": 400000})

    def test_a_session_that_read_the_conductors_rules_is_a_conductor(self):
        compact.note_conductor(self.data, "c-9")
        compact.note_conductor(self.data, "../no")
        compact.note_conductor(self.data, None)
        self.assertEqual(compact.role_of(self.data, self.project, "c-9"), "conductor")
        self.assertEqual([p.name for p in (self.data / "conductors").iterdir()], ["c-9"])

    def test_a_session_does_not_raise_its_own_number(self):
        values = {**self.values(), "nest.compact_tokens.lead": 200000}
        key = "nest.compact_tokens.lead"
        for sets, resets in (({key: "300000"}, []), ({key: "0"}, []), ({}, [key])):
            self.assertIn("Settings page", compact.session_refusal(values, sets, resets))
        self.assertIsNone(compact.session_refusal(values, {key: "100000", "nest.max_rounds": "9"}, []))

    def test_percent_counts_against_the_number_not_the_window(self):
        self.assertEqual(compact.counted_percent(20, 1_000_000, 400000), 50)
        self.assertEqual(compact.counted_percent(20, 200000, 400000), 20)  # over the window: the window
        self.assertEqual(compact.counted_percent(20, 1_000_000, compact.OWN), 20)
        self.assertEqual(compact.counted_percent(20, None, 400000), 20)

    def test_lead_refresh_percent_counts_against_the_number(self):
        values = {**self.values(), "nest.lead_refresh_percent": 50}
        args = SimpleNamespace(context_percent=20, context_window=1_000_000)
        self.assertEqual(nest.Nest(args, self.data, values, self.project)._context_percent("lead"), 50)
        values["nest.lead_refresh_percent"] = 100  # no figure stops a session: taken as given
        self.assertEqual(nest.Nest(args, self.data, values, self.project)._context_percent("lead"), 20)


if __name__ == "__main__":
    unittest.main()
