"""One pull request per release: the settings in force, the brief's lines and the `release` commands."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import confirm_yes  # noqa: E402
import orchestra  # noqa: E402
from orchestra_core import conduct, release_pr  # noqa: E402
from orchestra_core import settings as cfg  # noqa: E402


class ReleasePrTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.project = Path(tmp.name) / "project"
        self.data.mkdir()
        self.project.mkdir()
        env = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "T",
               "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com",
               "ORCHESTRA": ""}
        for patch in (mock.patch.dict(os.environ, env),
                      mock.patch.object(release_pr.shutil, "which", lambda name: "/usr/bin/" + name),
                      confirm_yes.yes()):
            patch.start()
            self.addCleanup(patch.stop)
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "start")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.project), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def remote(self, url):
        self.git("remote", "add", "origin", url)

    def values(self):
        return cfg.load(self.data, self.project)["values"]

    def brief(self, **options):
        return "\n".join(release_pr.brief_lines(self.values(), self.project, **options))

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.project), "release", *args])
        return code, out.getvalue()

    def test_a_new_project_has_one_request_per_release_and_asks_to_merge(self):
        values = self.values()
        self.assertEqual("release", values["conduct.pr_per"])
        self.assertEqual("auto", values["conduct.pr_base"])
        self.assertEqual("none", values["conduct.pr_footer"])
        self.assertEqual([], values["conduct.commit_trailers"])
        self.assertFalse(values["conduct.atlas_commit_to_base"])
        self.assertFalse(values["conduct.merge_without_asking"])
        self.remote("git@github.com:example/thing.git")
        text = self.brief()
        for needed in ("One per release version", "GitHub: a pull request, with gh", "Base branch: main",
                       "ask the user before each merge"):
            self.assertIn(needed, text)

    def test_the_brief_the_command_and_the_rules_say_what_releases_taught(self):
        self.remote("git@github.com:example/thing.git")
        brief, printed = self.brief(), self.cli("settings")[1]
        rules = release_pr.RULES_FILE.read_text(encoding="utf-8")
        for needed in ("review, fixes, tickets filed from the review, atlas, final checks on that head, then mark ready",
                       "at most two fix rounds, then what is left is filed as tickets; where a Critical is left, ask "
                       "the user",
                       "the project's own review routine where it has one",
                       "names no unread file",
                       "git worktree add --track -b planning/atlas-v<x.y.z> <scratch folder> origin/",
                       "git push -u origin HEAD"):
            for name, text in (("brief", brief), ("release settings", printed), ("rules", rules)):
                with self.subTest(name=name, needed=needed):
                    self.assertIn(needed, text)
        self.assertIn("origin/main`", brief)

    def test_job_adds_one_line_and_nothing_else(self):
        cfg.save(self.data, self.project, "project", {"conduct.pr_per": "job"}, [])
        self.assertEqual("\nPull requests: one per job (conduct.pr_per job).", self.brief())
        self.assertEqual("", release_pr.session_line(self.values()))
        self.assertEqual(conduct.brief("release"),
                         conduct.brief("release", release_rule=release_pr.session_line(self.values())))

    def test_gitlab_says_merge_request(self):
        self.remote("https://gitlab.example.com/group/thing.git")
        self.assertIn("GitLab: a merge request, with glab", self.brief())

    def test_neither_host_says_so_and_stops(self):
        self.assertIn("neither GitHub nor GitLab", self.brief())
        self.remote("https://git.example.com/thing.git")
        self.assertIn("open no request and merge nothing", self.brief())
        code, said = self.cli("tag", "--version", "1.2.3", "--commit", "HEAD", "--words", "first one")
        self.assertEqual(1, code)
        self.assertIn("neither GitHub nor GitLab", said)

    def test_the_projects_own_release_skill_wins(self):
        skill = self.project / ".claude" / "skills" / "thing-release"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: thing-release\n---\n")
        self.assertIn("A release skill of this project (thing-release) wins", self.brief())

    def test_the_merge_is_asked_unless_this_projects_permission_is_on(self):
        self.assertIn("ask the user before each merge", self.brief(added=True))
        cfg.save(self.data, self.project, "project", {"conduct.merge_without_asking": "on"}, [])
        self.assertIn("ask the user before each merge", self.brief())  # the project's file alone grants nothing
        cfg.accept_overrides(self.data, self.project, ["conduct.merge_without_asking"])
        self.assertIn("without asking is on for this project", self.brief())
        self.assertNotIn("Merging:", self.brief(added=True))  # added jobs grant nothing

    def test_the_users_own_permission_to_merge_is_in_force(self):
        cfg.save(self.data, self.project, "user", {"conduct.merge_without_asking": "on"}, [])
        self.assertIn("without asking is on for this project", self.brief())

    def test_title_body_and_subjects(self):
        self.assertEqual("v1.2.3 - Fix The iOS Tab Bar", release_pr.title("1.2.3", "fix the iOS tab bar"))
        body = self.cli("body", "--item", "12 A thing")[1]
        for section in release_pr.SECTIONS:
            self.assertIn(f"## {section}", body)
        self.assertIn("### Not built yet\n\n- 12 A thing", body)
        self.assertEqual(0, self.cli("check", "--version", "1.2.3", "--subject", "v1.2.3 : Add The API")[0])
        for wrong in ("v1.2.3 - Add The API", "v1.2.4 : Add The API", "v1.2.3 : add the API"):
            self.assertEqual(1, self.cli("check", "--version", "1.2.3", "--subject", wrong)[0])

    def test_the_tag_goes_on_a_merge_commit_and_is_not_pushed(self):
        self.remote("git@github.com:example/thing.git")
        self.assertEqual(1, self.cli("tag", "--version", "1.2.3", "--commit", "HEAD", "--words", "one")[0])
        self.git("switch", "-q", "-c", "v1.2.3")
        self.git("commit", "-q", "--allow-empty", "-m", "v1.2.3 : One")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge", "v1.2.3")
        code, said = self.cli("tag", "--version", "1.2.3", "--commit", "main", "--words", "one")
        self.assertEqual(0, code, said)
        self.assertIn("nothing is pushed", said)
        self.assertIn("git worktree add --track -b planning/atlas-v1.2.3 <scratch folder> origin/main", said)
        self.assertEqual("tag", self.git("cat-file", "-t", "refs/tags/v1.2.3"))
        self.assertEqual(1, self.cli("tag", "--version", "1.2.3", "--commit", "main", "--words", "one")[0])


if __name__ == "__main__":
    unittest.main()
