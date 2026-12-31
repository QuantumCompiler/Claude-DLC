"""The settings gate's reading of shell commands: harmless ones pass, and every change it stopped is still stopped."""

import argparse
import fcntl
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from orchestra_core import gates, proven  # noqa: E402

PASS = (
    "grep -oE '</b>[0-9.]+' file",
    "S=/private/tmp/x; echo hi > $S/log",
    'S=/private/tmp/x\necho hi >> "${S}/log"',
    'echo x >> "/Users/a/Library/Application Support/notes/n.md"',
)

# {s} is the settings file, spelled from the project; {a} is its full path
CHANGES = (
    "echo x > {s}",
    "echo x >> {s}",
    "echo x >{s}",
    'echo x > "{s}"',
    "echo x > '{a}'",
    "echo x > .cla''ude/settings.json",
    'echo x > .claude/"settings".json',
    "printf '{{}}' > {s}",
    "cat > {s} <<'EOF'\n{{}}\nEOF",
    "grep -o 'a>b' file > {s}",
    "F={a}; echo x > $F",
    "D={p}/.claude\necho x > \"$D/settings.json\"",
    "F={s}; echo x > $F",
    "S=/private/tmp/x; S={p}/.claude; echo x > $S/settings.json",
    "true && S={p}/.claude; echo x > $S/settings.json",
    "S=/private/tmp/x; echo x > $S/log; echo y > {s}",
    "cd .claude && echo x > settings.json",
    "echo x > link",
    "echo x | tee {s}",
    "echo x | tee -a '{a}'",
    "cp /private/tmp/new {s}",
    "mv /private/tmp/new {s}",
    "sed -i '' s/a/b/ {s}",
    "rm {s}",
    "bash -c 'echo x > {s}'",
    'sh -c "echo x >> {s}"',
    "echo x > {s} # '</b>'",
    "grep -q a file && echo x > {s}",
)


# {r} is the folder that holds .claude
FOLDERS = (
    "S=/private/tmp/x; mkdir -p {r}/.claude/newdir && echo x > $S/log",
    "S=/private/tmp/x; mkdir -p {r}/.claude/settings.local.json && echo x > $S/log",
)

# patterns shaped as the shipped ones; the second step is a harmless one that is read as naming a guarded file
NAMED = ["**/.claude/settings*.json", "CLAUDE.md"]
WORD = "grep -c 'a>CLAUDE.md b' /dev/null"
SPELLINGS = (
    "echo x > {h}/.claude/Settings.json; " + WORD,
    "echo x > {r}/claude.md; " + WORD,
    "echo x > /System/Volumes/Data{h}/.claude/settings.json; " + WORD,
)
QUOTED = (
    'echo x > "{r}/CLAUDE.md"',
    "echo x >> '{h}/.claude/settings.json'",
    'echo x > "{h}/.claude/Settings.json"',
    "echo x > claude.md",
    "F={r}/CLAUDE.md; echo x > $F",
    'mkdir -p /private/tmp/x && echo x > "{r}/CLAUDE.md"',
)
QUOTED_ELSEWHERE = (
    'echo x > "{r}/notes.md"',
    "echo x >> '{h}/.claude/notes/a.md'",
    'echo x > "{r}/CLAUDE.md notes.txt"',
)


@unittest.skipUnless(hasattr(fcntl, "F_GETPATH"), "the pass needs the disk's own names for paths")
class ReadingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # a project under .claude, where a misread word taken as a relative path falls under the guarded pattern
        self.project = Path(os.path.realpath(tmp.name)) / ".claude" / "worktrees" / "w"
        (self.project / ".claude").mkdir(parents=True)
        (self.project / "link").symlink_to(self.project / ".claude" / "settings.json")
        self.ctx = argparse.Namespace(settings={"gates.config.paths": ["*/.claude/*"]}, project=self.project,
                                      payload={"cwd": str(self.project)})

    def before(self, command):
        return gates._writes(command, lambda word: gates._guarded(word, self.ctx))

    def test_harmless_commands_pass(self):
        # the paths named here are outside the project
        for command in PASS:
            self.assertEqual(gates._bash_config_writes(command, self.ctx), [], command)

    def test_every_change_is_still_stopped(self):
        names = {"s": ".claude/settings.json", "a": str(self.project / ".claude" / "settings.json"),
                 "p": str(self.project)}
        for shape in CHANGES:
            command = shape.format(**names)
            found = gates._bash_config_writes(command, self.ctx)
            self.assertTrue(found, command)
            self.assertEqual(found, self.before(command), command)

    def test_another_letter_case_and_made_folders_are_still_stopped(self):
        root = str(self.project.parents[2])
        for shape in ("F={r}/.CLAUDE/settings.json; echo x > $F", "cd {r}/.Claude && echo x > settings.json",
                      *FOLDERS):
            command = shape.format(r=root)
            self.assertTrue(gates._bash_config_writes(command, self.ctx), command)

    def named_ctx(self):
        root = self.project.parents[2]
        home, project = root / "home", root / "repo"
        for folder in (home / ".claude", project):
            folder.mkdir(parents=True)
        self.ctx = argparse.Namespace(settings={"gates.config.paths": NAMED}, project=project,
                                      payload={"cwd": str(project)})
        return {"h": str(home), "r": str(project)}

    def test_another_spelling_of_a_guarded_file_keeps_the_stop(self):
        names = self.named_ctx()
        for shape in SPELLINGS:
            command = shape.format(**names)
            self.assertTrue(gates._bash_config_writes(command, self.ctx), command)

    def test_a_quoted_guarded_path_stops_and_others_pass(self):
        names = self.named_ctx()
        for shape in QUOTED:
            command = shape.format(**names)
            self.assertTrue(gates._bash_config_writes(command, self.ctx), command)
        for shape in QUOTED_ELSEWHERE:
            command = shape.format(**names)
            self.assertEqual(gates._bash_config_writes(command, self.ctx), [], command)

    def test_a_linked_guarded_file_written_by_its_target_keeps_the_stop(self):
        names = self.named_ctx()
        target = Path(names["r"]).parent / "shared" / "notes.md"
        target.parent.mkdir()
        target.write_text("x")
        (Path(names["r"]) / "CLAUDE.md").symlink_to(target)
        self.assertTrue(gates._bash_config_writes(f"echo x > {target}; {WORD}", self.ctx))
        other = target.with_name("other.md")
        self.assertEqual(gates._bash_config_writes(f"echo x > {other}", self.ctx), [])

    def test_own_files_are_matched_whatever_the_letter_case(self):
        data = self.project / "data"
        (data / "approvals").mkdir(parents=True)
        self.assertTrue(gates._within_disk(str(data / "Approvals" / "log.jsonl"), data / "approvals"))
        self.assertFalse(gates._within_disk(str(data / "approvals-notes"), data / "approvals"))

    def test_grep_is_certain_only_with_flags_that_search(self):
        self.assertEqual(proven.written("grep -rn -A2 'a>b' src", str(self.project)), [])
        for command in ("grep --color=always a file", "grep -Q a file", "grep a file -z"):
            self.assertIsNone(proven.written(command, str(self.project)), command)

    def test_what_is_not_certain_is_read_as_before(self):
        for command in ("echo $(date) > /private/tmp/x/log", "eval 'echo x > /private/tmp/x/log'",
                        "S=/private/tmp/x; (echo hi > $S/log)", "S=/private/tmp/x; echo hi > $S/log | cat"):
            self.assertIsNone(proven.named(command, str(self.project)), command)
            self.assertEqual(gates._bash_config_writes(command, self.ctx), self.before(command), command)


if __name__ == "__main__":
    unittest.main()
