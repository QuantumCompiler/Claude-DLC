"""The gate's guard on commands it can read for certain: what passes, and what close to it is still stopped.
The guard is only asked about each command; nothing is ever run."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from orchestra_core import gates, proven  # noqa: E402

PLUGIN = gates.PLUGIN_FOLDER
INSIDE = str(PLUGIN / "tests")

SETUP = """R={r}; C={c}
ls -d $R $C 2>/dev/null; mkdir -p $R/notes $R/list $R/.claude $C && cd $R && git init -q -b main
printf '.worktrees/\\n' > .gitignore
echo "draft" > notes/greeting.txt; printf 'cherry\\napple\\nbanana\\n' > list/fruit.txt
cat > $C/a.sh <<'EOF'
# job A
[ "$(sed -n 1p notes/greeting.txt)" = "hello" ] || {{ echo "FAIL: line 1"; exit 1; }}
echo PASS
EOF
cat > $C/jobs.json <<'EOF'
{{"jobs": []}}
EOF"""

NOTES = """cat >> "{path}" <<'EOF'

## Notes
Waiting on `nest diff` > then run.
EOF"""


class Guard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.data = self.root / "data"
        for name in ("approvals", "gates"):
            (self.data / name).mkdir(parents=True)
        (self.data / "settings.json").write_text("{}")
        patch = mock.patch.dict(os.environ, {"ORCHESTRA_MACHINE_DIR": str(self.root / "machine")})
        patch.start()
        self.addCleanup(patch.stop)

    def guard(self, command, cwd=INSIDE):
        ctx = SimpleNamespace(settings={}, data_dir=self.data, project=self.root, session="s1", nested=False)
        decision = gates._guard({"tool": "Bash", "input": {"command": command}}, ctx, cwd)
        return decision.action if decision else None

    def setup_command(self, r=None, c=None):
        return SETUP.format(r=r or self.root / "run", c=c or self.root / "check")

    def notes(self, path=None):
        return NOTES.format(path=path or f"{self.root}/Application Support/notes.md")

    def test_folders_named_by_variables_are_read(self):
        command = self.setup_command()
        self.assertIsNone(self.guard(command), command)
        run, check = self.root / "run", self.root / "check"
        self.assertEqual(proven.written(command, INSIDE), [str(p) for p in (
            run / ".gitignore", run / "notes/greeting.txt", run / "list/fruit.txt", check / "a.sh",
            check / "jobs.json")])

    def test_a_quoted_path_with_a_space_is_read(self):
        command = self.notes()
        self.assertIsNone(self.guard(command), command)
        self.assertEqual(proven.written(command, INSIDE), [f"{self.root}/Application Support/notes.md"])

    def test_guarded_folders_named_by_variables_are_stopped(self):
        for where, action in ((PLUGIN, "ask"), (self.data / "approvals", "deny"), (self.data / "gates", "deny")):
            for command in (self.setup_command(r=where), self.setup_command(c=where)):
                self.assertEqual(self.guard(command), action, command)
        for command in (self.setup_command(r=self.data / "settings.json"),
                        self.setup_command(c=self.data).replace("$C/a.sh", "$C/settings.json")):
            self.assertEqual(self.guard(command), "ask", command)

    def test_a_quoted_path_into_a_guarded_place_is_stopped(self):
        for path, action in ((f"{PLUGIN}/a folder/notes.md", "ask"), (f"{self.data}/approvals/a b.md", "deny"),
                             (f"{self.data}/gates/a b.md", "deny"), (f"{self.data}/settings.json", "ask"),
                             (f"{self.data}/models.json", "deny")):
            command = self.notes(path)
            self.assertEqual(self.guard(command), action, command)
        for folder, name, action in ((PLUGIN, "a b.md", "ask"), (self.data / "approvals", "a b.md", "deny"),
                                     (self.data, "settings.json", "ask")):
            command = f"D={folder}\n" + self.notes("$D/" + name)
            self.assertEqual(self.guard(command), action, command)

    def test_what_is_not_certain_is_stopped_as_before(self):
        good = self.setup_command()
        run = f"R={self.root / 'run'};"
        for command in (
                good.replace(run, "R=$(pwd);"),
                good.replace(run, "R=$OTHER/x;"),
                good.replace(run, f"{run} {run}"),
                good.replace("cd $R", "cd '$R'"),
                good.replace(run, ""),
                good.replace("mkdir -p", "mkdir"),
                good.replace("mkdir -p", "ls && mkdir -p"),
                good.replace("cd $R &&", "cd $R/missing &&"),
                good.replace('echo "draft"', 'ls x || echo "draft"'),
                good.replace('echo "draft"', 'touch x; echo "draft"'),
                good.replace("printf '.worktrees/\\n'", "printf '%d' 'R=1'"),
        ):
            self.assertIsNone(proven.written(command, INSIDE), command)
            self.assertEqual(self.guard(command), "ask", command)

    def test_a_folder_still_to_be_made_is_entered_only_as_spelled(self):
        command = f"mkdir -p {self.root}/Made/sub && cd {self.root}/{{}} && echo x > f"
        self.assertEqual(proven.written(command.format("Made"), INSIDE), [f"{self.root}/Made/f"])
        for name in ("made", "Made/SUB"):
            self.assertIsNone(proven.written(command.format(name), INSIDE), name)

    def test_a_quoted_path_that_is_not_certain_is_stopped_as_before(self):
        path = f"{self.root}/Application Support/notes.md"
        for command in (
                "D=$(pwd)\n" + self.notes("$D/a b.md"),
                "D=$OTHER/x\n" + self.notes("$D/a b.md"),
                f"D={self.root}; D={self.root}\n" + self.notes("$D/a b.md"),
                f"D={self.root}\n" + self.notes().replace(f'"{path}"', "'$D/a b.md'"),
                self.notes("$UNSET_HERE/a b.md"),
                "ls x || " + self.notes(),
                "touch x; " + self.notes(),
        ):
            self.assertIsNone(proven.written(command, INSIDE), command)
            self.assertEqual(self.guard(command), "ask", command)

    def test_a_second_name_for_a_file_is_not_certain(self):
        target = self.root / "one"
        target.write_text("")
        os.link(target, self.root / "two")
        self.assertIsNone(proven.written("echo x > two", str(self.root)))


if __name__ == "__main__":
    unittest.main()
