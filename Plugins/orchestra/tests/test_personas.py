"""A persona's own routines, named <id>:<routine>: orchestra_core/personas.py and what routines.py and appdata.py do with it."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import appdata, personas, playbook, routines  # noqa: E402

ROUTINE = 'description = "Made up."\nskills = ["style"]\ncheck = ["true"]\n'
NO_SKILLS = 'description = "Made up."\ncheck = ["true"]\n'
CONDUCT ='kind = "conduct"\nunit = "item"\nbuild_routine = "atelier:item"\n'
SKILL = "---\nname: {name}\napplies: {what}\n---\n# {name}\n## Rules\n{rule}\n"
RULES = "# Item\n## Job\nDo it.\n## Files\na.py\n## Check\ntrue\n"


class Personas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.beside = base / "plugins"  # the folder Orchestra sits in: its siblings are found there
        (self.beside / "orchestra").mkdir(parents=True)
        self.data = base / "data"
        self.project = base / "project"
        self.data.mkdir()
        self.project.mkdir()
        self.persona = self.beside / "atelier"
        words = {n: {"word": "Testing"} for n in ("item", "flow", "other", "conduct")}
        self.write(self.persona / "persona.json", json.dumps({"id": "atelier", "activities": words}))
        self.write(self.persona / "routines" / "item.toml", ROUTINE)
        self.write(self.persona / "build-skills" / "style.md", SKILL.format(name="style", what="persona style", rule="Persona."))
        for patch in (mock.patch.object(personas, "PLUGIN_ROOT", self.beside / "orchestra"),
                      mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(base / "config")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.switch(["atelier"])

    @staticmethod
    def write(path: Path, text: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def switch(self, ids):
        self.write(self.data / "settings.json", json.dumps({"personas.enabled": ids}))

    def test_check_leaves_a_persona_flows_project_routine_to_the_project(self):
        from orchestra_core import flows, settings as cfg
        flow = 'kind = "flow"\n[[step]]\nid = "t"\nrun = "{}"\n'
        self.write(self.persona / "routines" / "flow.toml", flow.format("ticket"))
        self.write(self.persona / "routines" / "other.toml", flow.format("atelier:ghost"))
        self.assertEqual(routines.check(self.project, self.data, "atelier:flow"), [])
        self.assertEqual(len(routines.check(self.project, self.data, "atelier:other")), 1)
        with self.assertRaisesRegex(flows.FlowError, "No routine 'ticket'"):
            flows.graph("atelier:flow", self.project, self.data, cfg.load_defaults())
        with self.assertRaises(flows.FlowError):
            flows.create(self.data, self.project, "sess", "atelier:flow", {}, cfg.load_defaults())
        # a routine that exists but is broken is still reported
        self.write(self.project / ".claude" / "orchestra" / "routines" / "ticket.toml", "kind = 3\n")
        self.assertEqual(len(routines.check(self.project, self.data, "atelier:flow")), 1)

    def test_found_and_named(self):
        found = routines.routine_files(self.project, self.data)
        self.assertEqual(found["atelier:item"], (self.persona.resolve() / "routines" / "item.toml", "atelier"))
        r = routines.load("atelier:item", self.project, self.data, kind="build")
        self.assertEqual((r["name"], r["source"]), ("atelier:item", "atelier"))

    def test_persona_in_a_check_is_the_persona_folder_quoted(self):
        folder = self.beside / "my atelier"
        self.write(folder / "persona.json", "{}")
        self.write(folder / "routines" / "q.toml", 'check = ["python3 {persona}/x.py"]\n')
        self.write(self.data / "routines" / "mine.toml", 'check = ["python3 {persona}/x.py"]\n')
        self.switch(["atelier"])
        self.write(self.persona / "routines" / "item.toml", 'check = ["python3 {persona}/x.py", "true"]\n')
        r = routines.load("atelier:item", self.project, self.data)
        self.assertEqual(r["check"], [f"python3 {self.persona.resolve()}/x.py", "true"])
        self.assertEqual(routines.load("mine", self.project, self.data)["check"], ["python3 {persona}/x.py"])

    def test_installed_stage_packs_include_the_personas(self):
        self.write(self.persona / "persona.json", json.dumps(
            {"id": "atelier", "jobs": {"write": "packs/write.json", "walk": "packs/walk.json", "gone": "packs/gone.json"}}))
        pack = {"agents": {"inventory": "i", "draft": "d", "step_up": "s", "review": "r"}, "prompts": "prompts/write",
                "defaults": {"rules": "x"}}
        self.write(self.persona / "packs" / "write.json", json.dumps(pack))
        self.write(self.persona / "packs" / "walk.json", json.dumps({"steps": []}))
        self.write(self.persona / "prompts" / "write" / "draft.md", "DRAFT")
        self.write(self.beside / "broken" / "persona.json", "{not json")
        from orchestra_core import packs, stages
        with mock.patch.object(packs, "find_plugin", lambda n: {"root": (self.beside / n).resolve()}):
            names = [s["name"] for s in stages.installed()]
        self.assertEqual(names, ["atelier:write"])

    def test_the_default_is_foundry_and_charter(self):
        self.assertEqual(json.loads((ROOT / "config" / "settings.default.json").read_text())
                         ["settings"]["personas.enabled"]["default"], ["foundry", "charter"])
        (self.data / "settings.json").unlink()
        self.assertEqual(personas.enabled(self.project, self.data), ["foundry", "charter"])

    def test_a_settings_file_with_an_error_gives_the_default(self):
        (self.data / "settings.json").write_text("{not json")
        self.assertEqual(personas.enabled(self.project, self.data), ["foundry", "charter"])
        self.assertNotIn("atelier:item", routines.routine_files(self.project, self.data))

    def test_the_project_setting_wins_over_yours(self):
        self.write(self.project / ".claude" / "orchestra.json", json.dumps({"personas.enabled": []}))
        self.assertEqual(personas.enabled(self.project, self.data), [])
        self.assertNotIn("atelier:item", routines.routine_files(self.project, self.data))

    def test_switched_off(self):
        self.switch(["charter"])
        self.assertNotIn("atelier:item", routines.routine_files(self.project, self.data))
        with self.assertRaises(routines.RoutineError) as cm:
            routines.load("atelier:item", self.project, self.data)
        self.assertIn("switched off", str(cm.exception))
        self.assertIn("personas.enabled", str(cm.exception))

    def test_not_installed(self):
        self.switch(["atelier", "ghost"])
        with self.assertRaises(routines.RoutineError) as cm:
            routines.load("ghost:item", self.project, self.data)
        self.assertIn("no plugin ghost", str(cm.exception))
        self.assertEqual(sorted(routines.routine_files(self.project, self.data)), ["atelier:item"])  # skipped, not broken

    def test_an_unknown_routine_names_the_folder(self):
        with self.assertRaises(routines.RoutineError) as cm:
            routines.load("atelier:nope", self.project, self.data)
        self.assertIn(str(self.persona.resolve() / "routines"), str(cm.exception))

    def test_a_persona_without_a_readable_folder_is_skipped(self):
        for f in (self.persona / "routines" / "item.toml", self.persona / "routines"):
            f.unlink() if f.is_file() else f.rmdir()
        self.assertEqual(routines.routine_files(self.project, self.data), {})

    def test_installed_copy_is_found_when_none_is_beside(self):
        copy = Path(self.data) / "cache" / "atelier"
        self.write(copy / "persona.json", "{}")
        self.write(copy / "routines" / "other.toml", ROUTINE)
        for f in sorted(self.persona.rglob("*"), reverse=True):
            f.unlink() if f.is_file() else f.rmdir()
        self.persona.rmdir()
        self.write(Path(os.environ["CLAUDE_CONFIG_DIR"]) / "plugins" / "installed_plugins.json", json.dumps(
            {"version": 2, "plugins": {"atelier@market": [{"installPath": str(copy), "lastUpdated": "2026-01-01"}]}}))
        self.assertEqual(personas.find("atelier"), copy.resolve())
        self.assertIn("atelier:other", routines.routine_files(self.project, self.data))

    def test_skill_order(self):
        def skill(folder, rule):
            self.write(folder / "style.md", SKILL.format(name="style", what="x", rule=rule))
        known = lambda: routines.skills(self.project, self.data, "atelier")["style"]
        self.assertEqual((known()["source"], known()["draft"]), ("atelier", "Persona."))
        skill(self.data / "skills", "Yours.")
        self.assertEqual((known()["source"], known()["draft"]), ("yours", "Yours."))
        skill(self.project / ".claude" / "orchestra" / "skills", "Project.")
        self.assertEqual((known()["source"], known()["draft"]), ("project", "Project."))
        self.assertEqual(routines.skills(self.project, self.data)["style"]["draft"], "Project.")

    def test_a_project_or_yours_routine_does_not_see_persona_skills(self):
        self.write(self.data / "routines" / "mine.toml", ROUTINE)
        self.assertNotIn("style", routines.skills(self.project, self.data))
        self.assertIn("names implementation skills that do not exist",
                      "\n".join(self._raises(lambda: routines.pick_skills(routines.load("mine", self.project, self.data),
                                                                          routines.skills(self.project, self.data), []))))
        self.assertTrue(any("style" in p for p in routines.check(self.project, self.data, "mine")))
        self.assertEqual(routines.check(self.project, self.data, "atelier:item"), [])

    @staticmethod
    def _raises(fn):
        try:
            fn()
        except routines.RoutineError as exc:
            return [str(exc)]
        return []

    def test_a_project_file_cannot_claim_a_name_with_a_colon(self):
        self.write(self.project / ".claude" / "orchestra" / "routines" / "x:y.toml", NO_SKILLS)
        self.write(self.data / "routines" / "atelier:item.toml", ROUTINE)
        found = routines.routine_files(self.project, self.data)
        self.assertNotIn("x:y", found)
        self.assertEqual(found["atelier:item"][1], "atelier")
        with self.assertRaises(routines.RoutineError):
            routines.load("x:y", self.project, self.data)
        self.assertEqual(routines.parse_routine('name = "a"\ncheck = ["true"]\n')["name"], "a")
        with self.assertRaises(routines.RoutineError):
            routines.parse_routine('name = "x:y"\ncheck = ["true"]\n')

    def test_listing_and_show(self):
        text = routines.listing(self.project, self.data)
        self.assertRegex(text, r"atelier:item +build +atelier +Made up\.")
        self.assertIn("Personas: atelier (on)", text)
        self.assertIn("Where:", text)
        self.switch([])
        self.assertIn("Personas: atelier (off)", routines.listing(self.project, self.data))
        self.assertNotIn("atelier:item ", routines.listing(self.project, self.data))
        self.switch(["atelier"])
        self.assertIn("--- style (atelier)", routines.show("atelier:item", self.project, self.data))

    def test_check_reports_a_broken_persona_skill_and_a_missing_one(self):
        self.write(self.persona / "build-skills" / "bad.md", "no front matter")
        self.assertTrue(any("front matter" in p for p in routines.check(self.project, self.data)))
        (self.persona / "build-skills" / "style.md").unlink()
        self.assertTrue(any("style" in p for p in routines.check(self.project, self.data, "atelier:item")))
        self.switch([])
        self.assertIn("switched off", routines.check(self.project, self.data, "atelier:item")[0])

    def test_conduct_routines_name_persona_build_routines(self):
        self.write(self.data / "routines" / "run.toml", CONDUCT)
        self.write(self.persona / "routines" / "conduct.toml", CONDUCT)
        self.assertEqual(routines.check(self.project, self.data), [])
        self.assertEqual(routines.load("atelier:conduct", self.project, self.data, kind="conduct")["build_routine"],
                         "atelier:item")
        self.switch([])
        self.assertTrue(any("atelier:item" in p for p in routines.check(self.project, self.data, "run")))

    def test_a_build_by_persona_routine_loads_its_rules(self):
        self.write(self.project / "a.py", "x = 1\n")
        self.write(self.project / "job.md", "# Job\nDo it.\n")
        for args in (["init", "-q"], ["add", "a.py", "job.md"]):
            subprocess.run(["git", "-C", str(self.project), *args], check=True, capture_output=True)
        opts = {"routine": "atelier:item", "job": "job.md", "files": ["a.py"], "rules": None}
        rules, info = playbook._routine_rules(opts, self.project, self.project, None, self.data)
        self.assertIn("From implementation skill style:\nPersona.", rules["draft"])
        self.assertEqual((info["name"], info["source"], info["skills"]), ("atelier:item", "atelier", ["style"]))
        self.assertIn("atelier:item (atelier)", "\n".join(playbook.routine_lines({"routine": info})))

    def test_the_app_library_and_default(self):
        self.write(self.data / "routines" / "mine.toml", NO_SKILLS)
        self.write(self.data / "skills" / "other.md", SKILL.format(name="other", what="o", rule="O."))
        got = appdata.library(self.data, self.project)
        self.assertEqual([(r["name"], r["source"], r["problem"]) for r in got["routines"]],
                         [("atelier:item", "atelier", ""), ("mine", "yours", "")])
        self.assertEqual([(s["name"], s["source"], s["problem"]) for s in got["skills"]],
                         [("other", "yours", ""), ("style", "atelier", "")])
        self.assertEqual(appdata.set_default(self.data, self.project, "atelier:item"), {"default": "atelier:item"})
        self.assertEqual(appdata.library(self.data, self.project)["default"], "atelier:item")
        self.assertIn("error", appdata.set_default(self.data, self.project, "atelier:nope"))
        self.switch([])
        got = appdata.library(self.data, self.project)
        self.assertEqual([r["name"] for r in got["routines"]], ["mine"])
        self.assertEqual([s["name"] for s in got["skills"]], ["other"])

    def test_the_app_library_leaves_out_a_routine_with_its_own_pack(self):
        self.write(self.persona / "routines" / "write.toml", NO_SKILLS + 'pack = "atelier:write"\n')
        names = [r["name"] for r in appdata.library(self.data, self.project)["routines"]]
        self.assertNotIn("atelier:write", names)
        self.assertIn("atelier:item", names)

    def test_a_saved_routine_cannot_use_a_persona_skill(self):
        draft = {"name": "mine", "text": ROUTINE}
        self.assertIn("no implementation skill named style", appdata.check(self.data, self.project, "build-routine", draft)["problems"][0])

    # ---- a persona named by a conduct routine and its units

    def conduct(self, text: str, name: str = "run") -> dict:
        self.write(self.project / ".claude" / "orchestra" / "routines" / f"{name}.toml", text)
        return routines.load(name, self.project, self.data)

    def test_title_is_the_json_title_else_the_capitalised_id(self):
        self.assertEqual(personas.title("atelier"), "Atelier")
        self.write(self.persona / "persona.json", json.dumps({"id": "atelier", "title": "The Atelier"}))
        self.assertEqual(personas.title("atelier"), "The Atelier")
        self.write(self.persona / "persona.json", json.dumps({"title": "  "}))
        self.assertEqual(personas.title("atelier"), "Atelier")

    def test_conduct_persona_parses_on_a_routine_and_a_unit(self):
        r = self.conduct('kind = "conduct"\nunit = "item"\npersona = "atelier"\n'
                         '[[units]]\nname = "a"\npersona = "atelier"\n')
        self.assertEqual((r["persona"], r["units"][0]["persona"]), ("atelier", "atelier"))

    def test_a_bad_persona_id_is_refused(self):
        for text in ('persona = "a b"\n', 'persona = ""\n', 'persona = 3\n', '[[units]]\nname = "a"\npersona = "-x"\n'):
            with self.assertRaises(routines.RoutineError, msg=text):
                routines.parse_routine('kind = "conduct"\nunit = "item"\n' + text)

    def test_persona_is_refused_elsewhere(self):
        with self.assertRaises(routines.RoutineError):
            routines.parse_routine(ROUTINE + 'persona = "atelier"\n')
        with self.assertRaises(routines.RoutineError):
            routines.parse_routine('kind = "conduct"\nunit = "item"\n[[standing]]\nname = "s"\ncovers = "x"\n'
                                   'persona = "atelier"\n')
        with self.assertRaises(routines.RoutineError):
            routines.parse_routine('kind = "flow"\npersona = "atelier"\n[[step]]\nid = "a"\nrun = "x"\n')

    def test_load_and_check_report_an_unknown_and_a_switched_off_persona(self):
        text = 'kind = "conduct"\nunit = "item"\n[[units]]\nname = "a"\npersona = "ghost"\n'
        with self.assertRaises(routines.RoutineError) as ctx:
            self.conduct(text)
        self.assertIn("no plugin ghost", str(ctx.exception))
        self.assertTrue(any("no plugin ghost" in p for p in routines.check(self.project, self.data)))
        self.write(self.project / ".claude" / "orchestra" / "routines" / "run.toml",
                   'kind = "conduct"\nunit = "item"\npersona = "atelier"\n')
        self.switch([])
        with self.assertRaises(routines.RoutineError) as ctx:
            routines.load("run", self.project, self.data)
        self.assertIn("switched off", str(ctx.exception))
        self.assertIn("personas.enabled", str(ctx.exception))
        self.assertTrue(any("switched off" in p for p in routines.check(self.project, self.data, "run")))
        self.assertIn("run", routines.listing(self.project, self.data))

    def test_rules_text_for_a_unit_with_a_persona(self):
        from orchestra_core import conduct
        base = 'kind = "conduct"\nunit = "item"\n'
        r = self.conduct(base + '[[units]]\nname = "a"\npersona = "atelier"\n'
                         '[[units]]\nname = "b"\ntitle = "Bee"\npersona = "atelier"\n'
                         '[[units]]\nname = "c"\npersona = "atelier"\nbuild_routine = "mine"\n')
        text = "\n".join(conduct.routine_lines(r, "", None))
        self.assertIn("Item 'a': title its session by the pattern with 'Atelier: ' in front, from the item's name 'a'; "
                      "it works as Atelier; it builds with Atelier's routines (atelier:item): "
                      "foundry:implement --routine atelier:<name> with --job and --files for the item", text)
        self.assertIn("Item 'b': title its session 'Bee'; it works as Atelier", text)
        self.assertIn("Item 'c': title its session by the pattern with 'Atelier: ' in front, from the item's name 'c'; "
                      "put foundry:implement --routine mine in that session's <TASK> (with --job and --files for the item); "
                      "it works as Atelier.", text)

    def test_a_routine_level_persona(self):
        from orchestra_core import conduct
        r = self.conduct('kind = "conduct"\nunit = "item"\npersona = "atelier"\n[[units]]\nname = "a"\n'
                         '[[units]]\nname = "z"\npersona = "atelier"\n')
        text = "\n".join(conduct.routine_lines(r, "", None))
        self.assertIn("Each item's session that is not listed with its own works as Atelier, is titled by the "
                      "pattern with 'Atelier: ' in front, and builds with Atelier's routines (atelier:item)", text)
        r = self.conduct('kind = "conduct"\nunit = "item"\npersona = "atelier"\nbuild_routine = "mine"\n')
        text = "\n".join(conduct.routine_lines(r, "", None))
        self.assertIn("works as Atelier, is titled by the pattern with 'Atelier: ' in front: say so", text)
        self.assertNotIn("builds with Atelier", text)

    def test_no_persona_leaves_the_rules_and_units_unchanged(self):
        from orchestra_core import conduct
        r = self.conduct('kind = "conduct"\nunit = "item"\n[[units]]\nname = "a"\n')
        text = "\n".join(conduct.routine_lines(r, "", None))
        self.assertNotIn("works as", text)
        self.assertIn("Item 'a': title its session by the pattern, from the item's name 'a'.", text)
        self.assertNotIn("persona", conduct.units_text(r))
        self.assertEqual(conduct.routine_lines(r, "", None), [
            "", f"Conduct routine run ({r.get('source', '?')}: {r.get('path')}):",
            "- Item 'a': title its session by the pattern, from the item's name 'a'."])
        self.assertEqual(conduct.units_text(r), "Conduct routine run: 1 item unit(s), 0 standing session(s).\n"
                         "  a: folder -; title (by the pattern); implementation routine none")

    def test_a_unit_persona_with_the_routines_build_routine_builds_with_that(self):
        from orchestra_core import conduct
        r = self.conduct('kind = "conduct"\nunit = "item"\nbuild_routine = "mine"\n'
                         '[[units]]\nname = "a"\npersona = "atelier"\n')
        text = "\n".join(conduct.routine_lines(r, "", None))
        self.assertIn("it works as Atelier.", text)
        self.assertNotIn("builds with Atelier", text)

    def test_units_text_shows_the_persona(self):
        from orchestra_core import conduct
        r = self.conduct('kind = "conduct"\nunit = "item"\npersona = "atelier"\n[[units]]\nname = "a"\n'
                         '[[units]]\nname = "b"\npersona = "atelier"\n')
        text = conduct.units_text(r)
        self.assertIn("a: folder -; title (by the pattern); implementation routine none; persona atelier", text)
        r = self.conduct('kind = "conduct"\nunit = "item"\n[[units]]\nname = "a"\n[[units]]\nname = "b"\n'
                         'persona = "atelier"\n')
        self.assertIn("a: folder -; title (by the pattern); implementation routine none; persona -", conduct.units_text(r))
        self.assertIn("persona atelier", routines.show("run", self.project, self.data))


if __name__ == "__main__":
    unittest.main()
