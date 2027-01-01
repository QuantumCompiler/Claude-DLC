"""Implementation routines, implementation skills and conduct routines (docs/routines-design.md)."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import confirm_yes  # noqa: E402
import orchestra  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import routines  # noqa: E402
from test_build import SETTINGS, git, make_repo  # noqa: E402

LAYER = """---
name: layer-law
applies: Any Swift source change
when: ["Sources/**"]
---
# Layer law

## Rules
- Layers depend only downward.

## Files
- README.md

## Review
- No import points upward.
"""

DOCS = """---
name: docs-duties
applies: Changes to the docs
when: ["docs/**"]
---
## Rules
- Every new option is in docs/guide.md.
"""

ROUTINE = """
name = "item"
description = "One item"
skills = ["layer-law", "docs-duties"]
check = ["swift build", "swift test"]
check_timeout = 900
max_rounds = 3
review_gate = "counsel-review sovereign"
notes = "A Swift project."
job_drop_sections = ["Comments"]
"""

TICKET = """---
number: 42
title: Clamp
---
# 42 Add a clamp option

## Goal
Add `clamp` to `Sampler`.

### Detail
Keep it small.

## Comments
### 2026-12-01
Old discussion.

## Acceptance
- Tested.
"""

CONDUCT = """
name = "releases"
kind = "conduct"
unit = "release"
title_pattern = "v{major}.{minor}.{patch}"
unit_skill = "/proj-release"
build_routine = "item"
merge_without_asking = true
conductor_model = "claude-sonnet-5-5"
verify = ["echo branch {branch}", "test {pr} = 7"]
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.data = base / "data"
        self.data.mkdir()
        self.repo = make_repo(base)
        d = self.repo / ".claude" / "orchestra"
        (d / "skills").mkdir(parents=True)
        (d / "routines").mkdir()
        (d / "skills" / "layer-law.md").write_text(LAYER)
        (d / "skills" / "docs-duties.md").write_text(DOCS)
        (d / "routines" / "item.toml").write_text(ROUTINE)
        (d / "routines" / "releases.toml").write_text(CONDUCT)
        (self.repo / "ticket.md").write_text(TICKET)
        yes = confirm_yes.yes()
        yes.start()
        self.addCleanup(yes.stop)

    def start(self, *argv):
        return pb.start_build(self.data, "s1", self.repo, list(argv), SETTINGS)

    def cli(self, *argv):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ORCHESTRA": ""}), contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.repo), *argv])
        return code, out.getvalue()


class SkillAndRoutineTest(Base):
    def test_skill_parses(self):
        s = routines.parse_skill(LAYER)
        self.assertEqual(s["name"], "layer-law")
        self.assertEqual(s["when"], ["Sources/**"])
        self.assertIn("downward", s["draft"])
        self.assertIn("README.md", s["files"])

    def test_skill_refuses_a_check_and_unknown_sections(self):
        with self.assertRaisesRegex(routines.RoutineError, "routine's alone"):
            routines.parse_skill("---\nname: x\n---\n## Check\nmake\n")
        with self.assertRaisesRegex(routines.RoutineError, "Unknown section"):
            routines.parse_skill("---\nname: x\n---\n## Draft\nx\n")
        with self.assertRaisesRegex(routines.RoutineError, "adds nothing"):
            routines.parse_skill("---\nname: x\n---\n# Title only\n")

    def test_globs(self):
        m = lambda p, f: bool(routines.glob_regex(p).fullmatch(f))
        self.assertTrue(m("Sources/**", "Sources/A/B.swift"))
        self.assertTrue(m("**/*.metal", "lib/k/x.metal"))
        self.assertTrue(m("**/*.metal", "x.metal"))
        self.assertFalse(m("Sources/*.swift", "Sources/A/B.swift"))
        self.assertTrue(m("docs", "docs/guide.md"))
        self.assertFalse(m("docs", "docsx/guide.md"))

    def test_routine_validation(self):
        with self.assertRaisesRegex(routines.RoutineError, "needs a check"):
            routines.parse_routine('name = "x"\n')
        with self.assertRaisesRegex(routines.RoutineError, "Unknown key"):
            routines.parse_routine('name = "x"\ncheck = ["a"]\nmodel = "y"\n')
        with self.assertRaisesRegex(routines.RoutineError, "must be a int"):
            routines.parse_routine('name = "x"\ncheck = ["a"]\nmax_rounds = "3"\n')
        with self.assertRaisesRegex(routines.RoutineError, "between 1 and 6"):
            routines.parse_routine('name = "x"\ncheck = ["a"]\nmax_rounds = 9\n')

    def test_gate_fix_levels(self):
        build = 'name = "x"\ncheck = ["a"]\n'
        flow = 'name = "x"\nkind = "flow"\n'
        step = '[[step]]\nid = "a"\ncheck = ["true"]\n'
        self.assertEqual(routines.parse_routine(build + 'gate_fix_levels = ["medium"]\n')["gate_fix_levels"], ["medium"])
        self.assertEqual(routines.parse_routine(flow + 'gate_fix_levels = ["low"]\n' + step)["gate_fix_levels"], ["low"])
        for bad in ('"medium"', '["high"]', '[""]', '["Medium"]', "[1]"):
            for text in (build + f"gate_fix_levels = {bad}\n", flow + f"gate_fix_levels = {bad}\n" + step):
                with self.subTest(text=text), self.assertRaisesRegex(routines.RoutineError, "gate_fix_levels"):
                    routines.parse_routine(text)

    def test_gate_fix_levels_in_show_and_check(self):
        d = self.repo / ".claude" / "orchestra" / "routines"
        (d / "item.toml").write_text(ROUTINE + 'gate_fix_levels = ["medium"]\n')
        (d / "ship.toml").write_text('name = "ship"\nkind = "flow"\ngate_fix_levels = ["low"]\n'
                                     '[[step]]\nid = "a"\ncheck = ["true"]\n')
        self.assertIn("gate adds      medium", self.cli("routines", "show", "item")[1])
        self.assertIn("gate adds      low", self.cli("routines", "show", "ship")[1])
        (d / "item.toml").write_text(ROUTINE + 'gate_fix_levels = ["high"]\n')
        code, out = self.cli("routines", "check")
        self.assertEqual(code, 1)
        self.assertIn("gate_fix_levels", out)

    def test_review_required(self):
        build = 'name = "x"\ncheck = ["a"]\n'
        flow = 'name = "x"\nkind = "flow"\n'
        step = '[[step]]\nid = "a"\ncheck = ["true"]\n'
        self.assertIs(routines.parse_routine(build + "review_required = true\n")["review_required"], True)
        self.assertIs(routines.parse_routine(flow + "review_required = true\n" + step)["review_required"], True)
        for bad in ("false", '"true"', "1"):
            for text in (build + f"review_required = {bad}\n", flow + f"review_required = {bad}\n" + step):
                with self.subTest(text=text), self.assertRaisesRegex(routines.RoutineError, "review_required"):
                    routines.parse_routine(text)
        with self.assertRaisesRegex(routines.RoutineError, "Unknown key"):
            routines.parse_routine('name = "x"\nkind = "conduct"\nunit = "u"\nreview_required = true\n')
        with self.assertRaisesRegex(pb.PlaybookError, "Unexpected argument"):
            pb.parse_build_args(["--rules", "r.md", "--require-review=no"])
        self.assertTrue(pb.parse_build_args(["--rules", "r.md", "--require-review"])["require_review"])
        self.assertFalse(pb.parse_build_args(["--rules", "r.md"])["require_review"])

    def test_review_required_in_show(self):
        d = self.repo / ".claude" / "orchestra" / "routines"
        self.assertNotIn("Foundry review required", self.cli("routines", "show", "item")[1])
        (d / "item.toml").write_text(ROUTINE + "review_required = true\n")
        (d / "ship.toml").write_text('name = "ship"\nkind = "flow"\nreview_required = true\n'
                                     '[[step]]\nid = "a"\ncheck = ["true"]\n')
        self.assertIn("Foundry review required", self.cli("routines", "show", "item")[1])
        self.assertIn("Foundry review required", self.cli("routines", "show", "ship")[1])

    def test_project_wins_over_yours(self):
        (self.data / "routines").mkdir()
        (self.data / "routines" / "item.toml").write_text('name = "item"\ncheck = ["mine"]\n')
        (self.data / "routines" / "other.toml").write_text('name = "other"\ncheck = ["mine"]\n')
        self.assertEqual(routines.load("item", self.repo, self.data)["source"], "project")
        self.assertEqual(routines.load("other", self.repo, self.data)["source"], "yours")

    def test_read_job_drops_sections_and_front_matter(self):
        title, job = routines.read_job(TICKET, ["Comments"])
        self.assertEqual(title, "42 Add a clamp option (#42)")
        self.assertIn("### Detail", job)
        self.assertIn("## Acceptance", job)
        self.assertNotIn("Old discussion", job)
        self.assertNotIn("number: 42", job)
        title, _ = routines.read_job('---\nnumber: 9\ntitle: "Stop on the end token"\n---\n> ## Goal\nx\n', [])
        self.assertEqual(title, "Stop on the end token (#9)")


class SubmoduleTest(unittest.TestCase):
    """An implementation inside a git submodule also finds the superproject's routines and skills."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()  # git reports real paths
        self.data = base / "data"
        self.data.mkdir()
        lib = make_repo(base / "lib")
        self.sup = base / "super"
        self.sup.mkdir()
        git(self.sup, "init", "-q")
        git(self.sup, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(lib), "MCP/sub")
        git(self.sup, "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "sub")
        self.sub = self.sup / "MCP" / "sub"

    def put(self, root, kind, name, text):
        d = root / ".claude" / "orchestra" / kind
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text)

    def test_superproject_is_searched_between_project_and_yours(self):
        self.assertEqual(routines.superprojects(self.sub), [self.sup])
        self.assertEqual([s for _, s in routines.dirs("routines", self.sub, self.data)],
                         ["project", "superproject", "yours"])
        self.put(self.sup, "routines", "up.toml", 'name = "up"\ncheck = ["a"]\n')
        self.put(self.sup, "routines", "both.toml", 'name = "both"\ncheck = ["super"]\n')
        self.put(self.sub, "routines", "both.toml", 'name = "both"\ncheck = ["sub"]\n')
        self.put(self.sup, "routines", "mine.toml", 'name = "mine"\ncheck = ["super"]\n')
        self.put(self.data, "routines", "mine.toml", 'name = "mine"\ncheck = ["yours"]\n')
        self.put(self.sup, "skills", "s.md", "---\nname: s\n---\n## Rules\n- x\n")
        load = lambda n: routines.load(n, self.sub, self.data)
        self.assertEqual(load("up")["source"], "superproject")
        self.assertEqual((load("both")["source"], load("both")["check"]), ("project", ["sub"]))
        self.assertEqual((load("mine")["source"], load("mine")["check"]), ("superproject", ["super"]))
        self.assertEqual(routines.skills(self.sub, self.data)["s"]["source"], "superproject")
        self.assertIn("superproject", routines.listing(self.sub, self.data))
        with self.assertRaises(routines.RoutineError) as ctx:
            load("nope")
        self.assertIn(str(self.sup / ".claude" / "orchestra" / "routines"), str(ctx.exception))

    def test_nothing_changes_without_a_superproject(self):
        self.assertEqual(routines.superprojects(self.sup), [])
        self.assertEqual([s for _, s in routines.dirs("routines", self.sup, self.data)], ["project", "yours"])
        plain = Path(self.tmp.name) / "plain"
        plain.mkdir()
        self.assertEqual(routines.superprojects(plain), [])
        with mock.patch.object(routines.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(routines.superprojects(self.sub), [])

    def test_nested_submodules(self):
        inner = make_repo(Path(self.tmp.name).resolve() / "inner")
        git(self.sub, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(inner), "deep")
        git(self.sub, "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "deep")
        self.assertEqual(routines.superprojects(self.sub / "deep"), [self.sub, self.sup])


class BuildByRoutineTest(Base):
    def test_routine_build(self):
        st = self.start("--routine", "item", "--job", "ticket.md", "--files", "Sources/Sampler.swift")
        r = st["rules"]
        self.assertEqual(r["title"], "42 Add a clamp option (#42)")
        self.assertTrue(r["job"].startswith("A Swift project."))
        self.assertIn("## Goal", r["job"])  # the ticket's headings are kept as they are
        self.assertIn("From implementation skill layer-law", r["draft"])
        self.assertNotIn("docs/guide.md", r["draft"])  # docs-duties: no file under docs/
        self.assertEqual(r["check_commands"], ["swift build", "swift test"])
        self.assertEqual(st["area"], ["Sources/Sampler.swift", "README.md"])  # the skill's ## Files joins
        self.assertEqual((st["max_rounds"], st["check_timeout_s"]), (3, 900))
        self.assertEqual(st["gate"]["routine"], "sovereign")
        self.assertEqual(st["routine"]["skills"], ["layer-law"])
        self.assertEqual(st["routine"]["left_out"], ["docs-duties"])
        self.assertIsNone(st["rules_path"])
        self.assertIn("Routine: item (project); implementation skills: layer-law", "\n".join(pb.routine_lines(st)))

    def test_arguments_win(self):
        st = self.start("--routine", "item", "--job", "ticket.md", "--files", "docs/guide.md",
                        "--max-rounds", "1", "--check-timeout", "60", "--counsel", "default")
        self.assertEqual((st["max_rounds"], st["check_timeout_s"], st["gate"]["routine"]), (1, 60, "default"))
        self.assertEqual(st["routine"]["skills"], ["docs-duties"])

    def test_rules_file_on_top(self):
        (self.repo / "extra.md").write_text("# Extra\n\n## Rules\n- Keep it fast.\n\n## Files\n- docs/guide.md\n\n"
                                             "## Check\nmake check\n")
        st = self.start("--routine", "item", "--job", "ticket.md", "--files", "Sources/Sampler.swift",
                        "--rules", "extra.md")
        r = st["rules"]
        self.assertEqual(r["title"], "Extra")
        self.assertIn("Keep it fast.", r["draft"])
        self.assertIn("From implementation skill layer-law", r["draft"])
        self.assertEqual(r["check_commands"], ["make check"])  # the rules file's check replaces the routine's
        self.assertIn("docs/guide.md", st["area"])
        self.assertEqual(st["routine"]["skills"], ["layer-law", "docs-duties"])  # the rules file's docs/ file counts
        self.assertNotIn("extra.md", st["dirty_at_start"])

    def test_inventory_skip(self):
        p = self.repo / ".claude" / "orchestra" / "routines" / "docs.toml"
        p.write_text('name = "docs"\ncheck = ["true"]\ninventory = "skip"\n')
        st = self.start("--routine", "docs", "--job", "ticket.md", "--files", "README.md")
        self.assertEqual(st["next"]["mode"], "draft")
        self.assertIn("skips it", Path(st["brief_path"]).read_text())

    def test_errors(self):
        with self.assertRaisesRegex(pb.PlaybookError, "No routine 'nope'"):
            self.start("--routine", "nope", "--files", "README.md")
        with self.assertRaisesRegex(pb.PlaybookError, "no job"):
            self.start("--routine", "item", "--files", "README.md")
        with self.assertRaisesRegex(pb.PlaybookError, "names no files"):
            self.start("--routine", "item", "--job", "ticket.md")
        with self.assertRaisesRegex(pb.PlaybookError, "go with --routine"):
            self.start("--rules", "x.md", "--job", "ticket.md")
        with self.assertRaisesRegex(pb.PlaybookError, "not an implementation routine"):
            self.start("--routine", "releases", "--job", "ticket.md", "--files", "README.md")
        (self.repo / ".claude" / "orchestra" / "routines" / "bad.toml").write_text(
            'name = "bad"\ncheck = ["x"]\nskills = ["ghost"]\n')
        with self.assertRaisesRegex(pb.PlaybookError, "do not exist: ghost"):
            self.start("--routine", "bad", "--job", "ticket.md", "--files", "README.md")

    def test_cli_start_names_the_routine(self):
        with mock.patch.object(orchestra.runner, "claude_bin", return_value=None), \
                mock.patch.object(orchestra.os, "getcwd", return_value=str(self.repo)):
            code, out = self.cli("build-start", "--session", "s2", "--routine", "item", "--job", "ticket.md",
                                 "--files", "Sources/Sampler.swift")
        self.assertEqual(code, 0)
        self.assertIn("routine: item (project); implementation skills: layer-law", out)
        self.assertIn("left out by their 'when'", out)


class CommandsTest(Base):
    def test_list_show_check(self):
        code, out = self.cli("routines")
        self.assertIn("item", out)
        self.assertIn("releases", out)
        self.assertIn("[when Sources/**]", out)
        code, out = self.cli("routines", "show", "item", "--files", "docs/guide.md")
        self.assertIn("uses docs-duties; leaves out layer-law", out)
        self.assertIn("--- docs-duties", out)
        code, out = self.cli("routines", "check")
        self.assertEqual((code, out.strip()), (0, "Routine check: all good"))

    def test_check_finds_problems(self):
        d = self.repo / ".claude" / "orchestra"
        (d / "routines" / "bad.toml").write_text('name = "bad"\ncheck = ["x"]\nskills = ["ghost"]\n'
                                                 'review_gate = "counsel sovereign"\n')
        (d / "routines" / "c.toml").write_text('name = "c"\nkind = "conduct"\nunit = "x"\nbuild_routine = "nope"\n')
        (d / "skills" / "broken.md").write_text("no front matter\n")
        code, out = self.cli("routines", "check")
        self.assertEqual(code, 1)
        self.assertIn("4 problem(s)", out)
        self.assertIn("ghost", out)
        self.assertIn("Review gate", out)
        self.assertIn("'nope'", out)

    def test_stats(self):
        run = self.data / "playbook" / "s1" / "20261215-000000-aaaaaa"
        run.mkdir(parents=True)
        (run / "report.md").write_text("Orchestra implementation report: x\nRESULT: pass\nWhy: ok\nRounds: 1 of 3 fix rounds\n"
                                       "Routine: item (project); implementation skills: layer-law\nCost of this run: $0.4200 (a)\n")
        self.assertEqual(routines.stats_lines(self.data)[1],
                         "  item: 1 run(s), 1 passed, median fix rounds 1, most 1, median cost $0.42, total $0.42")

    def test_stats_does_not_count_a_stopped_run_as_a_pass(self):
        run = self.data / "playbook" / "s1" / "20261215-000000-aaaaaa"
        run.mkdir(parents=True)
        (run / "report.md").write_text("Orchestra implementation report: x\nRESULT: stopped (budget)\nWhy: budget: x\n"
                                       "Rounds: 0 of 3 fix rounds\nRoutine: item (project)\n")
        self.assertIn("item: 1 run(s), 0 passed", routines.stats_lines(self.data)[1])


def nesting_off(case):
    """Leads and Drafters are on by default; some tests are about the rules without them."""
    from orchestra_core import settings as cfg
    cfg.save(case.data, case.repo, "user", {"nest.enabled": "off"}, [])


class ConductRoutineTest(Base):
    def test_conduct_by_routine(self):
        nesting_off(self)
        with mock.patch.object(orchestra.runner, "caller_model", return_value="claude-opus-5-5"):
            code, out = self.cli("conduct", "--routine", "releases", "--session", "abc")
        self.assertIn("No standing permission to merge", out)  # the project's routine alone grants nothing
        self.assertIn("this project's routine turns it on", out)
        self.assertIn("runs /proj-release first", out)
        self.assertIn("--routine item", out)
        self.assertIn("verify --routine releases", out)
        self.assertIn("this session runs on Opus 5.5", out)

    def test_conduct_by_routine_with_the_users_own_permission_to_merge(self):
        from orchestra_core import settings as cfg
        nesting_off(self)
        cfg.save(self.data, self.repo, "user", {"conduct.merge_without_asking": "on"}, [])
        code, out = self.cli("conduct", "--routine", "releases")
        self.assertIn("- Standing permission to merge", out)
        self.assertNotIn("this project's routine turns it on", out)

    def test_conduct_refuses_a_build_routine(self):
        code, out = self.cli("conduct", "--routine", "item")
        self.assertIn("not a conduct routine", out)

    def test_verify(self):
        code, out = self.cli("verify", "--routine", "releases")
        self.assertIn("--set branch=<value> --set pr=<value>", out)
        code, out = self.cli("verify", "--routine", "releases", "--set", "branch=v1.2.3", "--set", "pr=7")
        self.assertIn("VERIFY: all 2 passed", out)
        self.assertIn("branch v1.2.3", out)
        code, out = self.cli("verify", "--routine", "releases", "--set", "branch=v1", "--set", "pr=8")
        self.assertIn("1 of 2 failed", out)
        code, out = self.cli("verify", "--routine", "releases", "--set", "branch=x;rm", "--set", "pr=7")
        self.assertIn("not run", out)


UNITS = """
name = "projects"
kind = "conduct"
unit = "project"
build_routine = "item"
verify_no_checks = "pass"
verify = ["echo none; echo 'no checks reported' >&2; exit 1", "echo broken >&2; exit 1"]

[[units]]
name = "Orchestra"
folder = "Plugins/orchestra"
build_routine = "docs"

[[units]]
name = "Skill"
folder = "Skills/x"
title = "Skill X"

[[standing]]
name = "Thinking Room"
covers = "Anything that belongs to no unit."
"""


class UnitsTest(Base):
    def setUp(self):
        super().setUp()
        d = self.repo / ".claude" / "orchestra" / "routines"
        (d / "projects.toml").write_text(UNITS)
        (d / "docs.toml").write_text('name = "docs"\ncheck = ["true"]\n')

    def test_parse(self):
        r = routines.parse_routine(UNITS)
        self.assertEqual([u["name"] for u in r["units"]], ["Orchestra", "Skill"])
        self.assertEqual(r["standing"][0]["covers"], "Anything that belongs to no unit.")
        bad = lambda text, msg: self.assertRaisesRegex(routines.RoutineError, msg)
        head = 'name = "p"\nkind = "conduct"\nunit = "u"\n'
        with bad("", "list of tables"):
            routines.parse_routine(head + 'units = ["a"]\n')
        with bad("", "Unknown key 'color' in units entry 1.*routine 'p'"):
            routines.parse_routine(head + '[[units]]\nname = "a"\ncolor = "x"\n')
        with bad("", "needs 'name'"):
            routines.parse_routine(head + '[[units]]\nfolder = "a"\n')
        with bad("", "'title' in units entry 1 \\('a'\\).*non-empty string"):
            routines.parse_routine(head + '[[units]]\nname = "a"\ntitle = " "\n')
        with bad("", "needs 'covers'"):
            routines.parse_routine(head + '[[standing]]\nname = "a"\n')
        with bad("", "used twice"):
            routines.parse_routine(head + '[[units]]\nname = "a"\n[[standing]]\nname = "a"\ncovers = "x"\n')
        with bad("", "must list non-empty strings"):
            routines.parse_routine(head + 'verify = [""]\n')
        with bad("", "'fail' or 'pass'"):
            routines.parse_routine(head + 'verify_no_checks = "maybe"\n')

    def test_units_command(self):
        code, out = self.cli("conduct", "units", "--routine", "projects")
        self.assertEqual(code, 0)
        self.assertIn("Orchestra: folder Plugins/orchestra; title (by the pattern); implementation routine docs", out)
        self.assertIn("Skill: folder Skills/x; title Skill X; implementation routine item", out)  # the top-level one
        self.assertIn("Thinking Room: covers Anything that belongs to no unit.", out)
        code, out = self.cli("conduct", "units")
        self.assertEqual(code, 2)
        self.assertIn("--routine", out)
        code, out = self.cli("conduct", "units", "--routine", "item")
        self.assertEqual(code, 1)
        self.assertIn("not a conduct routine", out)

    def test_conduct_rules_carry_the_units_to_the_leads(self):
        code, out = self.cli("conduct", "--routine", "projects")
        self.assertEqual(code, 0)
        self.assertIn("implementation routine item: say so in the job's task", out)
        self.assertIn("Project 'Orchestra': folder Plugins/orchestra; implementation routine docs.", out)
        self.assertIn("Standing work 'Thinking Room' is not a project", out)
        self.assertNotIn("<TASK>", out)

    def test_conduct_rules_carry_the_units(self):
        nesting_off(self)
        code, out = self.cli("conduct", "--routine", "projects")
        self.assertEqual(code, 0)
        self.assertIn("foundry:implement --routine item", out)
        self.assertIn("uses that one instead", out)
        self.assertIn("Project 'Orchestra' (folder Plugins/orchestra)", out)
        self.assertIn("put foundry:implement --routine docs in that session's <TASK>", out)
        self.assertIn("title its session 'Skill X'", out)
        self.assertIn("Standing session 'Thinking Room' is not a project", out)
        self.assertIn("Start it when it is first needed and keep it", out)

    def test_show(self):
        code, out = self.cli("routines", "show", "projects")
        self.assertIn("Units:", out)
        self.assertIn("Orchestra: folder Plugins/orchestra; implementation routine docs", out)
        self.assertIn("Standing sessions:", out)
        self.assertNotIn("[{", out)

    def test_branch_rule(self):
        d = self.repo / ".claude" / "orchestra" / "routines"
        (d / "projects.toml").write_text(UNITS.replace('verify_no_checks = "pass"\n', 'verify_no_checks = "pass"\n'
                                                       'branch_rule = "Use <plugin>/<kind>/<name>."\n'))
        code, out = self.cli("routines", "show", "projects")
        self.assertIn("branch_rule", out)
        self.assertIn("Use <plugin>/<kind>/<name>.", out)
        for bad in ('""', '"  "', '"a\\nb"', "3"):
            (d / "projects.toml").write_text(UNITS.replace('verify_no_checks = "pass"\n', f'branch_rule = {bad}\n'))
            code, out = self.cli("routines", "check")
            self.assertEqual(code, 1, bad)
            self.assertIn("branch_rule", out)

    def test_check_reports_a_bad_unit_build_routine(self):
        code, out = self.cli("routines", "check")
        self.assertEqual((code, out.strip()), (0, "Routine check: all good"))
        d = self.repo / ".claude" / "orchestra" / "routines"
        (d / "projects.toml").write_text(UNITS.replace('"docs"', '"ghost"').replace(
            'title = "Skill X"', 'title = "Skill X"\nbuild_routine = "releases"'))
        code, out = self.cli("routines", "check")
        self.assertEqual(code, 1)
        self.assertIn("2 problem(s)", out)
        self.assertIn("unit 'Orchestra' names implementation routine 'ghost'", out)
        self.assertIn("unit 'Skill' names implementation routine 'releases'", out)

    def test_verify_no_checks(self):
        code, out = self.cli("verify", "--routine", "projects")
        self.assertIn("1 of 2 failed", out)
        self.assertIn("ok (no checks on this branch): echo none", out)
        self.assertIn("FAILED (exit 1): echo broken", out)
        d = self.repo / ".claude" / "orchestra" / "routines"
        (d / "projects.toml").write_text(UNITS.replace('verify_no_checks = "pass"\n', ""))
        code, out = self.cli("verify", "--routine", "projects")
        self.assertIn("2 of 2 failed", out)


if __name__ == "__main__":
    unittest.main()


class ReviewKey(unittest.TestCase):
    def parse(self, extra):
        return routines.parse_routine('name = "r"\nkind = "build"\ndescription = "d"\ncheck = ["true"]\n' + extra)

    def test_review_is_run_or_skip(self):
        self.assertEqual(self.parse('review = "skip"\n')["review"], "skip")
        with self.assertRaises(routines.RoutineError):
            self.parse('review = "never"\n')
