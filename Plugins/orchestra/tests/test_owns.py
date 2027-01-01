"""A persona's `owns`, checked on builds and flows (orchestra_core/owns.py).

Real git repositories in temporary folders, a made-up persona and no model: a build is finished by hand and a flow's
agent is a fake."""
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from orchestra_core import flows, personas, routines  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402

import confirm_yes  # noqa: E402
from test_build import SETTINGS, git, make_repo  # noqa: E402

ITEM = 'description = "Made up."\ncheck = ["true"]\n'
SKILL = "---\nname: writer\napplies: writing files\n---\n## Rules\n- Write what the input asks.\n"
KEY = "personas.owns_mode"
FAILED = "; failed: changed files outside what atelier owns"


def flow_of(*steps: str, head: str = "") -> str:
    return 'kind = "flow"\n' + head + "".join(f"[[step]]\n{s}\n" for s in steps)


class OwnsCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.persona = self.base / "plugins" / "atelier"
        (self.base / "plugins" / "orchestra").mkdir(parents=True)
        for patch in (mock.patch.object(personas, "PLUGIN_ROOT", self.base / "plugins" / "orchestra"),
                      mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.base / "config"),
                                                   "CLAUDE_HUB_DIR": str(self.base / "hub")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.repo = make_repo(self.base)
        self.data = self.base / "data"
        self.write(self.data / "settings.json", json.dumps({"personas.enabled": ["atelier"]}))
        self.write(self.data / "skills" / "writer.md", SKILL)
        self.owns(["docs/**"])
        self.write(self.persona / "routines" / "item.toml", ITEM)

    @staticmethod
    def write(path: Path, text: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def owns(self, globs):
        meta = {"id": "atelier", **({} if globs is None else {"owns": globs})}
        self.write(self.persona / "persona.json", json.dumps(meta))

    def change(self, path: str, text: str = "changed\n"):
        self.write(self.repo / path, text)

    def commit(self):
        git(self.repo, "add", "-A")
        git(self.repo, "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "more")


class BuildTest(OwnsCase):
    def start(self, *extra: str, mode: str | None = None, routine: str = "atelier:item",
              files: str = "Sources/Sampler.swift") -> dict:
        settings = {**SETTINGS, **({KEY: mode} if mode else {})}
        self.write(self.base / "task.md", "# Task\n\nDo it.\n")  # outside the repository; a later --job wins
        argv = ["--routine", routine, "--job", str(self.base / "task.md"), "--files", files, *extra]
        return pb.start_build(self.data, "s1", self.repo, argv, settings)

    def finish(self, state: dict) -> str:
        pb.after_check(state, True, 0, "ok", "")
        return pb.report(state, self.data, None)

    def outside(self, state: dict) -> list[str]:
        self.finish(state)
        return state["owns_result"]["outside"]

    def test_the_default_warns_and_the_run_passes(self):
        st = self.start()
        self.change("docs/new.md")
        self.change("Sources/Sampler.swift")
        self.change("README.md")
        report = self.finish(st)
        self.assertEqual(st["owns_result"]["outside"], ["README.md"])
        self.assertTrue(pb.passed(st))
        self.assertIn("RESULT: pass", report)
        self.assertIn("Changed outside what atelier owns and the files named (1), a warning:\n  README.md", report)

    def test_the_enforce_setting_fails_the_run(self):
        st = self.start(mode="enforce")
        self.change("README.md")
        report = self.finish(st)
        self.assertFalse(pb.passed(st))
        self.assertTrue(st["outcome"].startswith("check passed"))
        self.assertTrue(st["outcome"].endswith(FAILED))
        self.assertIn("RESULT: fail", report)
        self.assertIn("the run fails", report)

    def test_off_does_nothing(self):
        st = self.start(mode="off")
        self.change("README.md")
        report = self.finish(st)
        self.assertNotIn("owns", st)
        self.assertNotIn("owns_result", st)
        self.assertNotIn("Changed outside", report)
        self.assertTrue(pb.passed(st))

    def test_owns_enforce_overrides_off(self):
        st = self.start("--owns", "enforce", mode="off")
        self.change("README.md")
        self.finish(st)
        self.assertFalse(pb.passed(st))

    def test_owns_takes_only_enforce_and_only_a_personas_routine(self):
        with self.assertRaisesRegex(pb.PlaybookError, "takes only 'enforce'"):
            self.start("--owns", "off")
        self.write(self.data / "routines" / "mine.toml", ITEM)
        with self.assertRaisesRegex(pb.PlaybookError, "cannot be checked"):
            self.start("--owns", "enforce", routine="mine")
        self.write(self.base / "rules.md", "# J\n## Job\nDo it.\n## Files\nREADME.md\n## Check\n```\ntrue\n```\n")
        with self.assertRaisesRegex(pb.PlaybookError, "cannot be checked"):
            pb.start_build(self.data, "s1", self.repo, ["--rules", str(self.base / "rules.md"), "--owns", "enforce"],
                           SETTINGS)

    def test_files_dirty_before_are_blamed_only_when_the_run_changes_them(self):
        self.change("README.md", "mine\n")
        self.assertEqual(self.outside(self.start()), [])
        st = self.start()
        self.change("README.md", "the run's\n")
        self.assertEqual(self.outside(st), ["README.md"])

    def test_delete_and_rename_report_both_paths(self):
        st = self.start()
        (self.repo / "Sources" / "Other.swift").unlink()
        git(self.repo, "mv", "README.md", "moved.md")
        self.assertEqual(self.outside(st), ["README.md", "Sources/Other.swift", "moved.md"])

    def test_a_committed_change_is_reported(self):
        st = self.start()
        self.change("README.md")
        self.commit()
        self.assertEqual(self.outside(st), ["README.md"])

    def test_a_symlink_in_an_owned_folder_that_points_outside_is_reported(self):
        st = self.start()
        os.symlink("../README.md", self.repo / "docs" / "link.md")
        self.assertEqual(self.outside(st), ["docs/link.md"])

    def test_files_the_user_named_are_allowed(self):
        self.change("job.md", "# Job\n\nDo it.\n")
        st = self.start("--job", "job.md", files="Sources/Sampler.swift,README.md", mode="enforce")
        self.change("README.md")
        self.change("job.md", "# Job\n\nDone.\n")
        self.assertEqual(self.outside(st), [])
        self.assertTrue(pb.passed(st))

    def test_a_check_that_cannot_run_only_warns_unless_enforced(self):
        self.owns(["/abs"])
        st = self.start()
        report = self.finish(st)
        self.assertIn("could not run, a warning", report)
        self.assertTrue(pb.passed(st))
        with self.assertRaisesRegex(pb.PlaybookError, "could not start"):
            self.start(mode="enforce")

    def test_an_enforced_run_whose_check_breaks_at_the_end_fails(self):
        st = self.start(mode="enforce")
        st["owns"]["before"]["head"] = "0" * 40
        self.finish(st)
        self.assertFalse(pb.passed(st))
        self.assertTrue(st["outcome"].endswith("; failed: the owns check could not run"))

    def test_a_persona_without_owns(self):
        self.owns(None)
        self.assertNotIn("owns", self.start(mode="enforce"))
        with self.assertRaisesRegex(pb.PlaybookError, "declares no 'owns'"):
            self.start("--owns", "enforce")

    def test_finishing_twice_appends_once(self):
        st = self.start(mode="enforce")
        self.change("README.md")
        pb._finish(st, "check passed")
        pb._finish(st, st["outcome"])
        self.assertEqual(st["outcome"], "check passed" + FAILED)


class FlowTest(OwnsCase):
    def setUp(self):
        super().setUp()
        self.settings = cfg.load_defaults()

    def flow(self, text: str, name: str = "flow"):
        self.write(self.persona / "routines" / f"{name}.toml", text)

    def run_flow(self, **seams) -> dict:
        rid = flows.create(self.data, self.repo, "sess", "atelier:flow", {}, self.settings)["run_id"]
        return self.go(rid, **seams)

    def go(self, rid: str, **seams) -> dict:
        seams.setdefault("price_fn", lambda headless: (Decimal(0), []))
        return flows.execute(self.data, rid, self.settings, **seams)

    def test_a_check_step_warns_by_default(self):
        self.flow(flow_of('id = "w"\ncheck = ["echo x >> README.md"]'))
        state = self.run_flow()
        self.assertEqual(state["status"], "pass")
        self.assertIn("Changed outside what atelier owns", flows.report_text(state))
        self.assertNotIn('"before"', flows.state_file(self.data, state["run_id"]).read_text())

    def test_an_agent_step_fails_under_the_enforce_setting(self):
        self.flow(flow_of('id = "w"\nagent = "writer"'))
        self.settings[KEY] = "enforce"

        def agent(agent, prompt, cwd, model, log_path):
            self.change("README.md")
            return "ok", "agent-1"
        state = self.run_flow(agent_fn=agent)
        self.assertEqual(state["status"], "fail")
        self.assertEqual(flows.find(state["tree"], "w")["owns"]["outside"], ["README.md"])

    def test_the_flow_key_overrides_off_and_a_later_attempt_keeps_the_blame(self):
        once = "test -f docs/done || { touch docs/done; echo x >> README.md; }"
        self.flow(flow_of(f'id = "w"\ncheck = ["{once}"]', head='owns = "enforce"\n'))
        self.settings[KEY] = "off"
        state = self.run_flow()
        self.assertEqual(state["status"], "fail")
        flows._reset(state["tree"])  # what flow-resume does before it starts the process again
        state["status"] = "running"
        with flows.update(self.data, state["run_id"]) as box:
            box["data"] = state
        again = self.go(state["run_id"])
        self.assertEqual(again["status"], "fail")
        self.assertEqual(flows.find(again["tree"], "w")["owns"]["outside"], ["README.md"])

    def resume(self, rid: str, **seams) -> dict:
        state = flows.load(self.data, rid)
        flows._reset(state["tree"])
        state["status"] = "running"
        with flows.update(self.data, rid) as box:
            box["data"] = state
        return self.go(rid, **seams)

    def test_a_committed_change_is_still_blamed_on_resume_until_it_is_restored(self):
        self.flow(flow_of('id = "w"\ncheck = ["true"]', head='owns = "enforce"\n'))

        def commits(command, cwd, timeout, env):
            self.change("README.md")
            git(self.repo, "mv", "Sources/Other.swift", "docs/other.md")
            self.commit()
            return 0, ""
        first = self.run_flow(check_fn=commits)
        again = self.resume(first["run_id"], check_fn=lambda *a: (0, ""))
        self.assertEqual(again["status"], "fail")
        self.assertEqual(flows.find(again["tree"], "w")["owns"]["outside"], ["README.md", "Sources/Other.swift"])
        git(self.repo, "checkout", first["tree"]["children"][0]["owns"]["head"], "--", "README.md",
            "Sources/Other.swift")
        self.commit()
        self.assertEqual(self.resume(first["run_id"], check_fn=lambda *a: (0, ""))["status"], "pass")

    def test_a_step_killed_midway_is_checked_against_its_first_snapshot(self):
        self.flow(flow_of('id = "w"\ncheck = ["true"]', head='owns = "enforce"\n'))
        rid = flows.create(self.data, self.repo, "sess", "atelier:flow", {}, self.settings)["run_id"]

        def killed(*args):
            self.change("README.md")
            raise KeyboardInterrupt
        # a killed process judges nothing
        with mock.patch.object(flows._Run, "judge", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.go(rid, check_fn=killed)
        again = self.resume(rid, check_fn=lambda *a: (0, ""))
        self.assertEqual(again["status"], "fail")
        self.assertEqual(flows.find(again["tree"], "w")["owns"]["outside"], ["README.md"])
        self.assertEqual(list(flows.flow_dir(self.data, rid).glob("owns-*")), [])

    def test_a_build_step_killed_midway_is_checked_against_its_first_snapshot(self):
        self.change("j.md", "# Job\n\nDo it.\n")
        self.flow(flow_of('id = "build"\nrun = "atelier:item"\n'
                          'input = { job = "j.md", files = "Sources/Sampler.swift" }', head='owns = "enforce"\n'))
        rid = flows.create(self.data, self.repo, "sess", "atelier:flow", {}, self.settings)["run_id"]

        def killed(data_dir, session, run_id, review_model):
            self.change("README.md")
            raise KeyboardInterrupt

        def passes(data_dir, session, run_id, review_model):
            with pb.update(data_dir, session) as box:
                pb.after_check(box["data"], True, 0, "ok", "")
        with self.assertRaises(KeyboardInterrupt):
            self.go(rid, drive_fn=killed)
        again = self.resume(rid, drive_fn=passes)
        self.assertEqual(again["status"], "fail")
        self.assertEqual(flows.find(again["tree"], "build")["owns"]["outside"], ["README.md"])

    def test_a_required_flow_fails_a_persona_without_owns(self):
        self.owns(None)
        self.flow(flow_of('id = "w"\ncheck = ["true"]', head='owns = "enforce"\n'))
        state = self.run_flow()
        self.assertEqual(state["status"], "fail")
        self.assertIn("declares no 'owns'", flows.find(state["tree"], "w")["note"])

    def test_a_projects_own_routine_inside_a_persona_flow_is_not_checked(self):
        self.write(self.data / "routines" / "mine.toml", flow_of('id = "w"\ncheck = ["echo x >> README.md"]'))
        self.flow(flow_of('id = "sub"\nrun = "mine"', head='owns = "enforce"\n'))
        state = self.run_flow()
        self.assertEqual(state["status"], "pass")
        self.assertNotIn("owns", flows.find(state["tree"], "sub/w"))

    def test_a_build_step_checks_itself_against_the_flows_inputs_only(self):
        self.change("j.md", "# Job\n\nDo it.\n")
        self.flow(flow_of('id = "build"\nrun = "atelier:item"\n'
                          'input = { job = "j.md", files = "Sources/Sampler.swift" }', head='owns = "enforce"\n'))
        self.settings[KEY] = "off"

        def drive(data_dir, session, run_id, review_model):
            self.change("Sources/Sampler.swift")
            with pb.update(data_dir, session) as box:
                pb.after_check(box["data"], True, 0, "ok", "")
        state = self.run_flow(drive_fn=drive)
        node = flows.find(state["tree"], "build")
        self.assertEqual((state["status"], node["status"]), ("fail", "fail"))
        self.assertEqual(node["owns"]["outside"], ["Sources/Sampler.swift"])
        self.assertIn("Changed outside what atelier owns", flows.report_text(state))


class RulesTest(OwnsCase):
    def test_routines_check_reports_a_bad_glob_once(self):
        self.owns(["docs/**", "../up"])
        for name in (None, "atelier:item"):
            found = [p for p in routines.check(self.repo, self.data, name) if "not a valid glob" in p]
            self.assertEqual(len(found), 1, name)

    def test_the_flow_key_can_only_require(self):
        with self.assertRaisesRegex(routines.RoutineError, "can only be"):
            routines.parse_routine('name = "f"\n' + flow_of('id = "a"\ncheck = ["true"]', head='owns = "warn"\n'))

    def test_a_project_file_cannot_lower_the_mode_without_a_yes(self):
        self.write(self.data / "settings.json", json.dumps({KEY: "enforce"}))
        self.write(self.repo / ".claude" / "orchestra.json", json.dumps({KEY: "off"}))
        loaded = cfg.load(self.data, self.repo, environ={})
        self.assertEqual(loaded["values"][KEY], "enforce")
        self.assertIn(KEY, loaded["pending"])
        with confirm_yes.yes():
            cfg.accept_overrides(self.data, self.repo, [KEY])
        self.assertEqual(cfg.load(self.data, self.repo, environ={})["values"][KEY], "off")


if __name__ == "__main__":
    unittest.main()
