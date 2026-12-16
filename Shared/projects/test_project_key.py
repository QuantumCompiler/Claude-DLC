"""Tests for project_key.py: real temporary folders with hand-written git files."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import project_key as pk  # noqa: E402


def make_repo(root: Path, remote: str | None = None) -> Path:
    """A repository with hand-written git files."""
    (root / ".git").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    cfg = "[core]\n\trepositoryformatversion = 0\n"
    if remote:
        cfg += f'[remote "origin"]\n\turl = {remote}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n'
    (root / ".git" / "config").write_text(cfg)
    return root


def make_worktree(main: Path, wt: Path, name: str = "wt") -> Path:
    gd = main / ".git" / "worktrees" / name
    gd.mkdir(parents=True)
    (gd / "commondir").write_text("../..\n")
    wt.mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {gd}\n")
    return wt


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)


class Remotes(Base):
    FORMS = [
        "https://github.com/Owner/Repo.git",
        "https://github.com/owner/repo",
        "http://github.com/owner/repo/",
        "ssh://git@github.com/owner/repo.git",
        "ssh://git@github.com:2222/owner/repo.git",
        "git@github.com:owner/repo.git",
        "https://user:s3cret-token@GitHub.com:8443/owner/repo.git",
    ]

    def test_each_form_gives_one_value(self):
        for url in self.FORMS:
            self.assertEqual(pk.normalise_remote(url), "github.com/owner/repo", url)

    def test_credentials_never_appear(self):
        info = pk.identify(make_repo(self.tmp / "r", "https://user:s3cret-token@github.com/owner/repo.git"))
        self.assertEqual(info["remote"], "github.com/owner/repo")
        self.assertNotIn("s3cret", json.dumps(info))
        self.assertNotIn("user", info["identity"])

    def test_local_path_and_file_url(self):
        target = self.tmp / "origin.git"
        target.mkdir()
        want = "file/" + str(target).lstrip("/")
        self.assertEqual(pk.normalise_remote(str(target)), want)
        self.assertEqual(pk.normalise_remote("file://" + str(target)), want)

    def test_empty(self):
        self.assertIsNone(pk.normalise_remote(""))
        self.assertIsNone(pk.normalise_remote("https://"))


class Identify(Base):
    def test_remote_identity(self):
        info = pk.identify(make_repo(self.tmp / "Claude-DLC", "git@github.com:Owner/Claude-DLC.git"))
        self.assertEqual(info["kind"], "remote")
        self.assertEqual(info["identity"], "remote:github.com/owner/claude-dlc")
        self.assertRegex(info["key"], r"^claude-dlc-[0-9a-f]{6}$")
        self.assertEqual(info["name"], "claude-dlc")
        self.assertEqual(info["path"], str(self.tmp / "Claude-DLC"))
        self.assertEqual(info["common_dir"], str(self.tmp / "Claude-DLC" / ".git"))
        self.assertIsNone(info["parent"])
        self.assertNotIn(info["key"], info["aliases"])
        self.assertEqual(len(info["aliases"]), 2)  # the common folder and the path

    def test_subfolder_is_the_same_project(self):
        repo = make_repo(self.tmp / "r", "https://github.com/o/r")
        (repo / "a" / "b").mkdir(parents=True)
        self.assertEqual(pk.identify(repo / "a" / "b")["key"], pk.identify(repo)["key"])
        self.assertEqual(pk.identify(repo / "a" / "b")["path"], str(repo))

    def test_two_clones_one_remote_one_key(self):
        a = pk.identify(make_repo(self.tmp / "one" / "proj", "https://github.com/o/proj.git"))
        b = pk.identify(make_repo(self.tmp / "two" / "proj", "git@github.com:o/proj.git"))
        self.assertEqual(a["key"], b["key"])
        self.assertNotEqual(a["path"], b["path"])

    def test_fork_has_its_own_key(self):
        a = pk.identify(make_repo(self.tmp / "a" / "proj", "https://github.com/o/proj.git"))
        b = pk.identify(make_repo(self.tmp / "b" / "proj", "https://github.com/me/proj.git"))
        self.assertNotEqual(a["key"], b["key"])

    def test_no_remote_uses_common_folder(self):
        repo = make_repo(self.tmp / "My Repo")
        info = pk.identify(repo)
        self.assertEqual(info["kind"], "git")
        self.assertEqual(info["identity"], "git:" + str(repo / ".git"))
        self.assertTrue(info["key"].startswith("my-repo-"))
        self.assertIsNone(info["remote"])

    def test_two_clones_without_remote_are_two_projects(self):
        a = pk.identify(make_repo(self.tmp / "a" / "proj"))
        b = pk.identify(make_repo(self.tmp / "b" / "proj"))
        self.assertNotEqual(a["key"], b["key"])

    def test_gaining_a_remote_keeps_the_old_key_as_alias(self):
        repo = make_repo(self.tmp / "proj")
        before = pk.identify(repo)
        (repo / ".git" / "config").write_text('[remote "origin"]\n\turl = https://github.com/o/proj.git\n')
        after = pk.identify(repo)
        self.assertNotEqual(before["key"], after["key"])
        self.assertIn(before["key"], after["aliases"])

    def test_renamed_remote_joins_by_common_folder(self):
        repo = make_repo(self.tmp / "proj", "https://github.com/o/old.git")
        before = pk.identify(repo)
        (repo / ".git" / "config").write_text('[remote "origin"]\n\turl = https://github.com/o/new.git\n')
        after = pk.identify(repo)
        self.assertNotEqual(before["key"], after["key"])
        self.assertTrue(set(before["aliases"]) & set(after["aliases"]))

    def test_only_origin_counts(self):
        repo = make_repo(self.tmp / "proj")
        (repo / ".git" / "config").write_text('[remote "upstream"]\n\turl = https://github.com/o/up.git\n')
        self.assertEqual(pk.identify(repo)["kind"], "git")

    def test_id_file_wins_and_is_never_created(self):
        repo = make_repo(self.tmp / "proj", "https://github.com/o/proj.git")
        self.assertFalse((repo / ".claude").exists())
        pk.identify(repo)
        self.assertFalse((repo / ".claude").exists())
        (repo / ".claude").mkdir()
        (repo / ".claude" / "project.json").write_text(json.dumps({"id": "My Team Project"}))
        info = pk.identify(repo)
        self.assertEqual(info["kind"], "id")
        self.assertEqual(info["identity"], "id:My Team Project")
        self.assertTrue(info["key"].startswith("my-team-project-"))
        self.assertEqual(info["remote"], "github.com/o/proj")
        self.assertEqual(len(info["aliases"]), 3)

    def test_bad_id_file_is_ignored(self):
        repo = make_repo(self.tmp / "proj")
        (repo / ".claude").mkdir()
        (repo / ".claude" / "project.json").write_text("{not json")
        self.assertEqual(pk.identify(repo)["kind"], "git")

    def test_outside_git(self):
        folder = self.tmp / "plain"
        folder.mkdir()
        info = pk.identify(folder)
        self.assertEqual(info["kind"], "path")
        self.assertEqual(info["identity"], "path:" + str(folder))
        self.assertEqual(info["aliases"], [])
        self.assertTrue(info["key"].startswith("plain-"))

    def test_missing_folder_does_not_raise(self):
        info = pk.identify(self.tmp / "nope" / "gone")
        self.assertEqual(info["kind"], "path")
        self.assertTrue(info["key"].startswith("gone-"))

    def test_unreadable_git_files_fall_back_to_path(self):
        folder = self.tmp / "broken"
        folder.mkdir()
        (folder / ".git").write_text("this is not a gitdir line\n")
        info = pk.identify(folder)
        self.assertEqual(info["kind"], "path")
        self.assertEqual(info["path"], str(folder))
        (folder / ".git").unlink()
        (folder / ".git").write_text("gitdir: " + str(self.tmp / "missing") + "\n")
        self.assertEqual(pk.identify(folder)["kind"], "path")

    def test_hand_written_worktree_shares_the_key(self):
        main = make_repo(self.tmp / "main", "https://github.com/o/proj.git")
        wt = make_worktree(main, self.tmp / "elsewhere" / "wt")
        a, b = pk.identify(main), pk.identify(wt)
        self.assertEqual(a["key"], b["key"])
        self.assertEqual(b["path"], str(wt))
        self.assertEqual(b["common_dir"], str(main / ".git"))

    def test_worktree_without_remote_shares_common_folder_key(self):
        main = make_repo(self.tmp / "main")
        wt = make_worktree(main, self.tmp / "wt")
        self.assertEqual(pk.identify(main)["key"], pk.identify(wt)["key"])

    def test_submodule_is_its_own_project_with_parent(self):
        sup = make_repo(self.tmp / "super", "https://github.com/o/super.git")
        gd = sup / ".git" / "modules" / "lib"
        gd.mkdir(parents=True)
        (gd / "config").write_text('[remote "origin"]\n\turl = https://github.com/o/lib.git\n')
        sub = sup / "vendor" / "lib"
        sub.mkdir(parents=True)
        (sub / ".git").write_text("gitdir: ../../.git/modules/lib\n")
        info = pk.identify(sub)
        self.assertEqual(info["remote"], "github.com/o/lib")
        self.assertEqual(info["parent"], str(sup))
        self.assertNotEqual(info["key"], pk.identify(sup)["key"])
        self.assertEqual(info["path"], str(sub))

    def test_submodule_in_a_subfolder_keeps_its_parent(self):
        sup = make_repo(self.tmp / "super", "https://github.com/o/super.git")
        gd = sup / ".git" / "modules" / "MCP" / "lib"
        gd.mkdir(parents=True)
        (gd / "config").write_text('[remote "origin"]\n\turl = https://github.com/o/lib.git\n')
        sub = sup / "MCP" / "lib"
        sub.mkdir(parents=True)
        (sub / ".git").write_text("gitdir: ../../.git/modules/MCP/lib\n")
        self.assertEqual(pk.identify(sub)["parent"], str(sup))

    def test_from_remote_matches_a_checkout_of_it(self):
        repo = make_repo(self.tmp / "r", "git@github.com:O/Thing.git")
        here, there = pk.identify(repo), pk.from_remote("https://github.com/O/Thing")
        for field in ("key", "name", "identity", "kind", "remote"):
            self.assertEqual(there[field], here[field], field)
        self.assertEqual((there["path"], there["common_dir"], there["aliases"]), ("", None, []))
        self.assertIsNone(pk.from_remote(""))

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_real_git_worktree(self):
        env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
        main = self.tmp / "real"
        main.mkdir()

        def git(*args, cwd=main):
            subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)

        git("init", "-q")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
        git("remote", "add", "origin", "git@github.com:o/real.git")
        wt = self.tmp / "real-wt"
        git("worktree", "add", "-q", str(wt), "-b", "side")
        a, b = pk.identify(main), pk.identify(wt)
        self.assertEqual(a["remote"], "github.com/o/real")
        self.assertEqual(a["key"], b["key"])
        self.assertEqual(b["path"], str(wt))


class HubRoot(unittest.TestCase):
    def test_env_wins(self):
        self.assertEqual(pk.hub_root("/x/plugins/data/p", {"CLAUDE_HUB_DIR": "/h"}), Path("/h"))

    def test_derived_from_data_folder(self):
        self.assertEqual(pk.hub_root("/home/u/.claude/plugins/data/orchestra-x", {}), Path("/home/u/.claude/hub"))

    def test_otherwise_none(self):
        self.assertIsNone(pk.hub_root("/tmp/somewhere", {}))
        self.assertIsNone(pk.hub_root(None, {}))


class Register(Base):
    def setUp(self):
        super().setUp()
        self.hub = self.tmp / "hub"
        self.proj = pk.identify(make_repo(self.tmp / "proj", "https://github.com/o/proj.git"))

    def file(self, plugin="orchestra"):
        return self.hub / "projects" / self.proj["key"] / f"{plugin}.json"

    def test_writes_the_design_shape(self):
        out = pk.register(self.hub, "orchestra", self.proj, summary=[{"label": "runs", "value": 2}], route="runs",
                          now=1_000_000_000)
        self.assertEqual(out, self.file())
        data = json.loads(out.read_text())
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["plugin"], "orchestra")
        self.assertEqual(data["project"]["key"], self.proj["key"])
        self.assertEqual(data["project"]["remote"], "github.com/o/proj")
        self.assertEqual(data["project"]["paths"], [self.proj["path"]])
        self.assertEqual(data["first_used"], "2001-09-09T01:46:40Z")
        self.assertEqual(data["summary"], [{"label": "runs", "value": 2}])
        self.assertEqual(data["route"], "runs")
        self.assertNotIn(self.proj["key"], data["project"]["aliases"])

    def test_modes(self):
        out = pk.register(self.hub, "orchestra", self.proj)
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(out.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.hub / "projects").stat().st_mode), 0o700)

    def test_no_temporary_file_is_left(self):
        pk.register(self.hub, "orchestra", self.proj)
        self.assertEqual([p.name for p in self.file().parent.iterdir()], ["orchestra.json"])

    def test_merge_keeps_first_used_summary_route_and_unknown_fields(self):
        pk.register(self.hub, "orchestra", self.proj, summary=[{"label": "a", "value": 1}], route="runs", now=1_000_000_000)
        d = json.loads(self.file().read_text())
        d["extra"] = {"keep": True}
        d["project"]["note"] = "mine"
        self.file().write_text(json.dumps(d))
        other = dict(self.proj, path=str(self.tmp / "clone"))
        pk.register(self.hub, "orchestra", other, now=1_000_100_000)
        d = json.loads(self.file().read_text())
        self.assertEqual(d["first_used"], "2001-09-09T01:46:40Z")
        self.assertEqual(d["last_used"], "2001-09-10T05:33:20Z")
        self.assertEqual(d["summary"], [{"label": "a", "value": 1}])
        self.assertEqual(d["route"], "runs")
        self.assertEqual(d["extra"], {"keep": True})
        self.assertEqual(d["project"]["note"], "mine")
        self.assertEqual(d["project"]["paths"], [self.proj["path"], str(self.tmp / "clone")])

    def test_plugins_have_separate_files(self):
        pk.register(self.hub, "orchestra", self.proj)
        pk.register(self.hub, "foundry", self.proj)
        self.assertTrue(self.file("orchestra").is_file() and self.file("foundry").is_file())

    def test_min_age_leaves_a_young_file_alone(self):
        pk.register(self.hub, "orchestra", self.proj, summary=[], now=1_000_000_000)
        pk.register(self.hub, "orchestra", self.proj, summary=[{"label": "x", "value": 1}], now=1_000_000_100, min_age=600)
        d = json.loads(self.file().read_text())
        self.assertEqual(d["last_used"], "2001-09-09T01:46:40Z")
        self.assertEqual(d["summary"], [])
        pk.register(self.hub, "orchestra", self.proj, now=1_000_000_700, min_age=600)
        self.assertEqual(json.loads(self.file().read_text())["last_used"], "2001-09-09T01:58:20Z")

    def test_min_age_still_adds_a_new_path(self):
        pk.register(self.hub, "orchestra", self.proj, now=1_000_000_000)
        pk.register(self.hub, "orchestra", dict(self.proj, path="/another"), now=1_000_000_001, min_age=600)
        self.assertIn("/another", json.loads(self.file().read_text())["project"]["paths"])

    def test_refusals(self):
        self.assertIsNone(pk.register(None, "orchestra", self.proj))
        for bad in ("", "../x", "a/b", ".hidden", "x\0y"):
            self.assertIsNone(pk.register(self.hub, bad, self.proj), bad)
            self.assertIsNone(pk.register(self.hub, "orchestra", dict(self.proj, key=bad)), bad)
        self.assertFalse(self.hub.exists())

    def test_os_error_returns_none(self):
        blocker = self.tmp / "file"
        blocker.write_text("x")
        self.assertIsNone(pk.register(blocker / "hub", "orchestra", self.proj))

    def test_damaged_old_file_is_replaced(self):
        pk.register(self.hub, "orchestra", self.proj)
        self.file().write_text("{broken")
        self.assertIsNotNone(pk.register(self.hub, "orchestra", self.proj))
        self.assertEqual(json.loads(self.file().read_text())["schema"], 1)


if __name__ == "__main__":
    unittest.main()
