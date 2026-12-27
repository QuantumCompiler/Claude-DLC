"""sync.mjs --list: its lines on a made-up tree, and agreement with --check on this repository."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Ink" / "scripts" / "sync.mjs"
NODE = shutil.which("node")

# A line --check prints about one copy: the vendor path, then what it found.
CHECKED = re.compile(r"^(.+?)[/\\]vendor[/\\](?:ink|ink-mod|ink-server): ")


def run(script, *args, cwd):
    return subprocess.run([NODE, str(script), *args], cwd=cwd, capture_output=True, text=True, timeout=120)


@unittest.skipUnless(NODE, "node is not on PATH")
class ListTree(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.script = self.root / "Ink" / "scripts" / "sync.mjs"
        self.script.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, self.script)
        (self.root / "Plugins").mkdir()

    def make(self, *folders):
        for folder in folders:
            (self.root / "Plugins" / folder).mkdir(parents=True)

    def fill(self):
        self.make(
            "delta/vendor/ink-server",
            "alpha/vendor/ink",
            "alpha/app/vendor/ink",
            "alpha/vendor/ink-mod",
            "bravo/app/vendor/ink",
            "bravo/app/vendor/ink-mod",  # --check looks for a mod copy in the plugin's folder only
            "bravo/app/vendor/ink-server",  # and for a server copy likewise
            "bravo/vendor/ink-server",
            "charlie/vendor/ink-mod",
            "empty/app",
            "plain",
        )

    def assert_lists(self, args, lines):
        done = run(self.script, *args, cwd=self.root)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "".join(f"{x}\n" for x in lines), ""))

    APP = ["app\tPlugins/alpha", "app\tPlugins/alpha/app", "app\tPlugins/bravo/app"]
    MOD = ["mod\tPlugins/alpha", "mod\tPlugins/charlie"]
    SERVER = ["server\tPlugins/bravo", "server\tPlugins/delta"]

    def test_every_kind(self):
        self.fill()
        self.assert_lists(["--list"], self.APP + self.MOD + self.SERVER)

    def test_one_kind(self):
        self.fill()
        self.assert_lists(["--list", "--mod"], self.MOD)
        self.assert_lists(["--list", "--server"], self.SERVER)

    def test_none(self):
        self.make("plain")
        for args in (["--list"], ["--list", "--mod"], ["--list", "--server"]):
            self.assert_lists(args, [])

    def test_usage_errors(self):
        self.fill()
        for args in (
            ["--list", "Plugins/alpha"],
            ["--list", "--check"],
            ["--list", "--mod", "--server"],
        ):
            with self.subTest(args=args):
                done = run(self.script, *args, cwd=self.root)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("usage: sync.mjs", done.stderr)


@unittest.skipUnless(NODE, "node is not on PATH")
class ListMatchesCheck(unittest.TestCase):
    def checked(self, flags):
        """The folders --check reports on, whether or not each copy passes."""
        done = run(SCRIPT, *flags, "--check", cwd=ROOT)
        folders = []
        for line in (done.stdout + done.stderr).splitlines():
            found = CHECKED.match(line)
            if found:
                folder = os.path.realpath(os.path.join(ROOT, found.group(1)))
                folders.append(Path(os.path.relpath(folder, ROOT)).as_posix())
        return sorted(folders)

    def test_same_folders(self):
        for kind, flags in (("app", []), ("mod", ["--mod"]), ("server", ["--server"])):
            with self.subTest(kind=kind):
                done = run(SCRIPT, "--list", *flags, cwd=ROOT)
                self.assertEqual(done.returncode, 0, done.stderr)
                listed = [line.split("\t") for line in done.stdout.splitlines()]
                self.assertEqual(sorted(folder for of, folder in listed if of == kind), self.checked(flags))


if __name__ == "__main__":
    unittest.main()
