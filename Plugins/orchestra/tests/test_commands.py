"""The menu: exactly /orchestra:conduct, /orchestra:create and /orchestra:info, each a thin router.

Reads every skills/*/SKILL.md front matter (docs/plugin-commands-design.md, "Adding a capability later")."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
VISIBLE = {"conduct", "create", "info"}
HIDDEN = {"build", "digest", "routines", "port", "run"}


def front_matter(path: Path) -> dict:
    """The `key: value` lines between the two `---` lines (every value here is on one line)."""
    lines = path.read_text().split("\n")
    assert lines[0] == "---", f"{path} has no front matter"
    end = lines.index("---", 1)
    out = {}
    for line in lines[1:end]:
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def capability_rows(path: Path) -> list[list[str]]:
    """The cells of each row of the capability table (the header and the separator left out)."""
    rows = []
    for line in path.read_text().split("\n"):
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(set(c) <= set("- :") for c in cells):
                rows.append(cells)
    return rows[1:]


class CommandsTest(unittest.TestCase):
    def setUp(self):
        self.skills = {p.parent.name: front_matter(p) for p in sorted(SKILLS.glob("*/SKILL.md"))}

    def test_the_menu_is_exactly_three_commands(self):
        visible = {n for n, f in self.skills.items() if f.get("user-invocable") != "false"}
        self.assertEqual(visible, VISIBLE)
        hidden = {n for n, f in self.skills.items() if f.get("user-invocable") == "false"}
        self.assertEqual(hidden, HIDDEN)

    def test_names_match_their_folders(self):
        for name, fields in self.skills.items():
            self.assertEqual(fields.get("name"), name)

    def test_visible_descriptions_are_short_enough_and_the_model_may_use_them(self):
        for name in VISIBLE:
            fields = self.skills[name]
            self.assertTrue(fields.get("description"), name)
            self.assertLess(len(fields["description"]), 1024, name)
            self.assertNotIn("disable-model-invocation", fields, name)

    def test_hidden_skills_keep_their_description_and_stay_open_to_the_model(self):
        for name in HIDDEN:
            self.assertTrue(self.skills[name].get("description"), name)
            self.assertNotIn("disable-model-invocation", self.skills[name], name)

    def test_every_capability_row_names_a_file_or_skill_that_exists(self):
        for name in sorted(VISIBLE):
            rows = capability_rows(SKILLS / name / "SKILL.md")
            self.assertGreaterEqual(len(rows), 2, name)
            for cells in rows:
                self.assertEqual(len(cells), 3, f"{name}: {cells}")
                named = re.findall(r"`([^`]+)`", cells[2])
                files = [t for t in named if t.endswith(".md")]
                skills = [t for t in named if re.fullmatch(r"orchestra:[a-z-]+", t)]
                if any(t == "foundry:run" for t in named):
                    self.assertTrue((ROOT.parent / "foundry" / "skills" / "run" / "SKILL.md").is_file())
                    continue
                self.assertTrue(files or skills, f"{name}: {cells[0]} names no file or skill")
                for t in files:
                    self.assertTrue((SKILLS / name / t).is_file(), f"{name}: {t}")
                for t in skills:
                    self.assertTrue((SKILLS / t.split(":")[1] / "SKILL.md").is_file(), f"{name}: {t}")

    def test_every_reference_is_in_a_table(self):
        for name in sorted(VISIBLE):
            table = "\n".join(" | ".join(r) for r in capability_rows(SKILLS / name / "SKILL.md"))
            for ref in sorted((SKILLS / name / "references").glob("*.md")):
                self.assertIn(f"references/{ref.name}", table, f"{name}: {ref.name} is in no row")

    def test_references_hold_no_variables_and_the_router_gives_them(self):
        for name in sorted(VISIBLE):
            for ref in (SKILLS / name / "references").glob("*.md"):
                self.assertNotIn("${CLAUDE_", ref.read_text(), f"{name}: {ref.name} is read as it is")
            router = (SKILLS / name / "SKILL.md").read_text()
            for token in ("`<root>` = `${CLAUDE_PLUGIN_ROOT}`", "`<data>` = `${CLAUDE_PLUGIN_DATA}`",
                          "`<session>` = `${CLAUDE_SESSION_ID}`"):
                self.assertIn(token, router, name)


if __name__ == "__main__":
    unittest.main()
