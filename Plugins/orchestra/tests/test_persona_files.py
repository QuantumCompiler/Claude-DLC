"""Every persona plugin of this repository ships only skill, routine and pack files Orchestra can load. One skill it cannot
parse stops every routine of its persona, so each implementation routine also starts a run the way `run-start` does.
No network, no model: a run's start starts no agent."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PLUGINS = ROOT.parent
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import flows, packs, personas, playbook, routines, settings as cfg, stages  # noqa: E402

PERSONAS = sorted(p.parent.name for p in PLUGINS.glob("*/persona.json"))
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


def shipped(pid: str, *folders: str) -> list[Path]:
    """The files of a persona's folders, hidden ones left out."""
    return [f for folder in folders for f in sorted((PLUGINS / pid / folder).glob("*"))
            if f.is_file() and not f.name.startswith(".")]


class PersonaFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.beside = base / "plugins"  # the folder Orchestra sits in: its siblings are found there
        (self.beside / "orchestra").mkdir(parents=True)
        for pid in PERSONAS:
            shutil.copytree(PLUGINS / pid, self.beside / pid,
                            ignore=shutil.ignore_patterns("node_modules", "tests", ".git", "app", "__pycache__"))
        self.data, self.project = base / "data", base / "project"
        self.data.mkdir()
        self.project.mkdir()
        for p in (mock.patch.object(personas, "PLUGIN_ROOT", self.beside / "orchestra"),
                  mock.patch.object(packs, "PLUGIN_ROOT", self.beside / "orchestra"),
                  mock.patch.dict(os.environ, {**GIT_ENV, "CLAUDE_CONFIG_DIR": str(base / "config"),
                                               "CLAUDE_HUB_DIR": str(base / "hub")})):
            p.start()
            self.addCleanup(p.stop)
        (self.data / "settings.json").write_text(json.dumps({"personas.enabled": PERSONAS}))
        # the project's own routines that a persona's flow may run
        own = self.project / ".claude" / "orchestra" / "routines"
        own.mkdir(parents=True)
        (own / "ticket.toml").write_text('check = ["true"]\n')
        # flows like the project's real ones, taking the same inputs and doing nothing
        for name, check in (("ink-version", "true {summary} {breaking}"), ("ink-carriers", "true {summary}")):
            (own / f"{name}.toml").write_text(
                f'name = "{name}"\nkind = "flow"\n\n[[step]]\nid = "stand-in"\ncheck = ["{check}"]\n')
        (self.project / "a.txt").write_text("a\n")
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
            subprocess.run(["git", "-C", str(self.project), *args], check=True, capture_output=True)
        self.job = base / "job.md"
        self.job.write_text("# Job\nDo it.\n")
        self.settings = cfg.load(self.data, self.project)["values"]

    def start(self, name: str, pack: str) -> dict:
        """What `orchestra.py run-start` does for this routine."""
        return playbook.start_build(self.data, "s1", self.project,
                                    ["--pack", pack, "--routine", name, "--job", str(self.job), "--files", "a.txt"],
                                    self.settings)

    def test_there_are_personas(self):
        self.assertTrue(PERSONAS)

    def test_every_skill_file_parses_under_its_own_name(self):
        for pid in PERSONAS:
            for f in shipped(pid, "implementation-skills", "build-skills"):
                with self.subTest(file=f"{pid}/{f.parent.name}/{f.name}"):
                    self.assertEqual(f.suffix, ".md")
                    self.assertIn(f.stem, personas.skill_files(pid))
                    self.assertEqual(routines.parse_skill(f.read_text(), f)["name"], f.stem)

    def test_every_routine_file_loads_checks_and_starts(self):
        for pid in PERSONAS:
            for f in shipped(pid, "routines"):
                name = f"{pid}:{f.stem}"
                with self.subTest(routine=name):
                    self.assertEqual(f.suffix, ".toml")
                    routine = routines.load(name, self.project, self.data)
                    self.assertEqual(routines.check(self.project, self.data, name), [])
                    if routine["kind"] == "build":
                        pack = routine.get("pack") or stages.DEFAULT["build"]
                        self.assertEqual(self.start(name, pack)["routine"]["name"], name)
                    elif routine["kind"] == "flow":
                        self.assertIn(name, flows.graph(name, self.project, self.data, self.settings))

    def test_a_persona_flow_naming_a_routine_nobody_has_fails(self):
        pid = PERSONAS[0]
        flow = self.beside / pid / "routines" / "names-nobody.toml"
        flow.parent.mkdir(exist_ok=True)
        flow.write_text('kind = "flow"\n\n[[step]]\nid = "a"\nrun = "nobody-has-this"\n')
        with self.assertRaisesRegex(flows.FlowError, "No routine 'nobody-has-this'"):
            flows.graph(f"{pid}:names-nobody", self.project, self.data, self.settings)

    def test_every_persona_passes_the_routine_check(self):
        # a job or routine added without an activity word fails here
        self.assertEqual(routines.check(self.project, self.data), [])

    def test_every_pack_a_persona_names_loads(self):
        for pid in PERSONAS:
            jobs = json.loads((PLUGINS / pid / "persona.json").read_text()).get("jobs", {})
            for job, rel in jobs.items():
                with self.subTest(pack=f"{pid}:{job}"):
                    # a job pack has `steps`; a stage pack (the agents and prompts of an implementation) has none
                    load = packs.load_pack if "steps" in json.loads((PLUGINS / pid / rel).read_text()) else stages.load
                    load(f"{pid}:{job}")

    def test_a_skill_with_an_unknown_section_stops_the_start(self):
        self.start("compass:strategy", "compass:write")
        skill = self.beside / "compass" / "implementation-skills" / "spec-format.md"
        skill.write_text(skill.read_text() + "\n## Unknown\nx\n")
        # a broken skill stops every routine of its persona, also one that does not name it
        with self.assertRaisesRegex(playbook.PlaybookError, "Unknown section"):
            self.start("compass:strategy", "compass:write")


if __name__ == "__main__":
    unittest.main()
