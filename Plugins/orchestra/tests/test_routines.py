"""Build routines, build skills and conduct routines (docs/routines-design.md)."""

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
import orchestra  # noqa: E402
from orchestra_core import playbook as pb  # noqa: E402
from orchestra_core import routines  # noqa: E402
from test_build import SETTINGS, make_repo  # noqa: E402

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


class BuildByRoutineTest(Base):
    def test_routine_build(self):
        st = self.start("--routine", "item", "--job", "ticket.md", "--files", "Sources/Sampler.swift")
        r = st["rules"]
        self.assertEqual(r["title"], "42 Add a clamp option (#42)")
        self.assertTrue(r["job"].startswith("A Swift project."))
        self.assertIn("## Goal", r["job"])  # the ticket's headings are kept as they are
        self.assertIn("From build skill layer-law", r["draft"])
        self.assertNotIn("docs/guide.md", r["draft"])  # docs-duties: no file under docs/
        self.assertEqual(r["check_commands"], ["swift build", "swift test"])
        self.assertEqual(st["area"], ["Sources/Sampler.swift", "README.md"])  # the skill's ## Files joins
        self.assertEqual((st["max_rounds"], st["check_timeout_s"]), (3, 900))
        self.assertEqual(st["gate"]["routine"], "sovereign")
        self.assertEqual(st["routine"]["skills"], ["layer-law"])
        self.assertEqual(st["routine"]["left_out"], ["docs-duties"])
        self.assertIsNone(st["rules_path"])
        self.assertIn("Routine: item (project); build skills: layer-law", "\n".join(pb.routine_lines(st)))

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
        self.assertIn("From build skill layer-law", r["draft"])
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
        with self.assertRaisesRegex(pb.PlaybookError, "not a build routine"):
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
        self.assertIn("routine: item (project); build skills: layer-law", out)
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
        (run / "report.md").write_text("Orchestra build report: x\nRESULT: pass\nWhy: ok\nRounds: 1 of 3 fix rounds\n"
                                       "Routine: item (project); build skills: layer-law\nCost of this run: $0.4200 (a)\n")
        self.assertEqual(routines.stats_lines(self.data)[1],
                         "  item: 1 run(s), 1 passed, median fix rounds 1, most 1, median cost $0.42, total $0.42")


class ConductRoutineTest(Base):
    def test_conduct_by_routine(self):
        with mock.patch.object(orchestra.runner, "caller_model", return_value="claude-opus-5-5"):
            code, out = self.cli("conduct", "--routine", "releases", "--session", "abc")
        self.assertIn("Standing permission to merge", out)
        self.assertIn("runs /proj-release first", out)
        self.assertIn("--routine item", out)
        self.assertIn("verify --routine releases", out)
        self.assertIn("this session runs on claude-opus-5-5", out)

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


if __name__ == "__main__":
    unittest.main()
