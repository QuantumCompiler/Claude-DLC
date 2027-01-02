"""The routine steps Autonomous Mode runs without asking (orchestra_core/routine.py), and the merge tightening."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_autonomous import Case, gates, git
from orchestra_core import mr, project_key, routine

ON_GITHUB = routine.on_github  # before any test stands in for it


class Routine(Case):
    def setUp(self):
        super().setUp()
        (self.repo / ".gitignore").write_text("__pycache__/\nnode_modules/\nbuild/\n.claude/worktrees/\n*.log\n")
        atlas = self.repo / ".claude" / "charter" / "atlas.json"
        atlas.parent.mkdir(parents=True)
        atlas.write_text(json.dumps({"out": "docs/atlas", "artifact": {"slug": "the-page"}}))
        self.commit("ignore and atlas")
        self.origin = self.base / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True,
                       capture_output=True)
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "origin", "main")
        patch = mock.patch.object(routine, "on_github", lambda url: url == str(self.origin))
        patch.start()
        self.addCleanup(patch.stop)
        self.transcript = None

    def commit(self, words, folder=None):
        git(folder or self.repo, "add", "-A")
        git(folder or self.repo, "commit", "-qm", words)

    def folder(self, path, name="x.pyc"):
        path.mkdir(parents=True, exist_ok=True)
        (path / name).write_text("x")
        return path

    def ctx(self, project=None):
        ctx = super().ctx(project)
        if self.transcript:
            ctx.payload["transcript_path"] = str(self.transcript)
        return ctx

    def decide(self, command):
        return gates.check({"tool": "Bash", "input": {"command": command}}, self.ctx()).action

    def runs(self, *commands):
        for command in commands:
            with self.subTest(command):
                self.assertEqual(self.decide(command), "warn")
                self.assertTrue(routine.command(command, self.ctx()), command)

    def asks(self, *commands):
        for command in commands:
            with self.subTest(command):
                self.assertEqual(routine.command(command, self.ctx()), "")
                self.assertEqual(self.decide(command), "ask")


class Cleanup(Routine):
    def setUp(self):
        super().setUp()
        self.folder(self.repo / "node_modules")
        self.folder(self.repo / "sub" / "__pycache__")
        self.terminal("on")

    def test_rebuildable_folders_run(self):
        self.runs("rm -rf node_modules", "rm -r sub/__pycache__ node_modules", "cd ./sub && rm -rf __pycache__",
                  f"rm -rf {self.repo}/node_modules", "find . -name __pycache__ -type d -prune -exec rm -rf {} +",
                  "find . -name __pycache__ -type d -exec rm -rf {} +")

    def test_in_a_linked_worktree(self):
        tree = self.repo / ".claude" / "worktrees" / "w"
        git(self.repo, "worktree", "add", "-q", "-b", "w", str(tree))
        self.folder(tree / "__pycache__")
        self.runs(f"rm -rf {tree}/__pycache__")

    def test_anything_else_in_the_command_asks(self):
        self.asks("rm -rf node_modules && rm a.txt", "rm -rf node_modules; ls", "rm -rf node_modules | cat",
                  "rm -rf node_modules > out", "rm -rf node_modules || true", "rm -rf node_modules &",
                  "rm -rf node_modules\nls", "rm -rf $HOME/node_modules", "rm -rf `pwd`/node_modules",
                  "rm -rf node_module*", "(rm -rf node_modules)", "X=1 rm -rf node_modules",
                  "sudo rm -rf node_modules", "env rm -rf node_modules", "bash -c 'rm -rf node_modules'",
                  "cd sub && cd .. && rm -rf node_modules", "rm -rf sub/../node_modules")

    def test_other_targets_ask(self):
        self.folder(self.repo / "build")
        self.folder(self.repo / "src" / "node_modules")
        git(self.repo, "add", "-f", "src/node_modules/x.pyc")
        self.folder(self.repo / ".mypy_cache")  # not ignored here
        self.folder(self.base / "elsewhere" / "node_modules")
        self.asks("rm -rf build", "rm -rf src/node_modules", "rm -rf .mypy_cache",
                  f"rm -rf {self.base}/elsewhere/node_modules", "rm -rf node_modules a.txt")

    def test_links_and_repositories_inside_ask(self):
        other = self.folder(self.base / "kept")
        (self.repo / "sub" / "node_modules").symlink_to(other)
        (self.repo / "linked").symlink_to(self.repo / "sub")
        self.asks("rm -rf sub/node_modules", "rm -rf sub/node_modules/", "rm -rf linked/__pycache__")
        (self.repo / "node_modules" / "dep" / ".git").mkdir(parents=True)
        self.asks("rm -rf node_modules")

    def test_a_find_with_a_match_that_does_not_pass_asks(self):
        self.folder(self.repo / "src" / "__pycache__")
        git(self.repo, "add", "-f", "src/__pycache__/x.pyc")
        self.asks("find . -name __pycache__ -type d -exec rm -rf {} +",
                  "find . -name build -type d -exec rm -rf {} +",
                  "find . -name __pycache__ -exec rm -rf {} +",
                  "find . -name __pycache__ -type d -mtime +1 -exec rm -rf {} +")

    def scratch(self, named=None):
        base = Path(os.path.realpath("/tmp")) / f"claude-{os.getuid()}"
        base.mkdir(exist_ok=True)
        top = Path(tempfile.mkdtemp(dir=base, prefix="routine-test-"))
        self.addCleanup(shutil.rmtree, top, True)
        scratch = self.folder(top / "scratchpad")
        self.transcript = self.base / "transcript.jsonl"
        lines = [{"type": "user", "message": {"content": "Scratchpad directory: /etc"}},
                 {"type": "attachment", "attachment": {"type": "environment", "snapshot": {
                     "scratchpadDirectory": str(named or scratch)}}}]
        self.transcript.write_text("".join(json.dumps(line) + "\n" for line in lines))
        return scratch

    def test_a_tracked_file_under_another_letter_case_asks(self):
        self.folder(self.repo / "Src" / "__pycache__", "keep")
        git(self.repo, "add", "-f", "Src/__pycache__/keep")
        (self.repo / "Src").rename(self.repo / "moving")
        (self.repo / "moving").rename(self.repo / "src")
        self.asks("rm -rf src/__pycache__")

    def test_a_bare_repository_inside_asks(self):
        bare = self.repo / "node_modules" / "kept.git"
        (bare / "objects").mkdir(parents=True)
        (bare / "HEAD").write_text("ref: refs/heads/main\n")
        self.asks("rm -rf node_modules")

    def test_the_sessions_own_scratch_files_run(self):
        scratch = self.scratch()
        self.folder(scratch / "work")
        self.runs(f"rm -f {scratch}/x.pyc", f"rm -rf {scratch}/work")

    def test_scratch_that_is_not_plain_asks(self):
        scratch = self.scratch()
        (scratch / "link").symlink_to(self.repo)
        (self.folder(scratch / "clone") / ".git").mkdir()
        self.asks(f"rm -rf {scratch}", f"rm -rf {scratch}/clone", f"rm -f {scratch}/clone/x.pyc",
                  f"rm -rf {scratch}/link", f"rm -f {scratch}/link/a.txt")

    def test_a_scratch_folder_the_app_did_not_name_asks(self):
        scratch = self.scratch()
        self.transcript.write_text(json.dumps(
            {"type": "user", "message": {"content": f"Scratchpad directory: {scratch}"}}) + "\n")
        self.asks(f"rm -f {scratch}/x.pyc")


class DeleteBranch(Routine):
    def setUp(self):
        super().setUp()
        git(self.repo, "push", "-q", "origin", "main:merged")
        git(self.repo, "switch", "-q", "-c", "open")
        (self.repo / "a.txt").write_text("more\n")
        self.commit("not in main")
        git(self.repo, "push", "-q", "origin", "open")
        git(self.repo, "switch", "-q", "main")
        self.terminal("on")

    def test_a_merged_branch_runs(self):
        self.runs("git push origin --delete merged", "git push origin -d merged", "git push origin :merged",
                  f"git -C {self.repo} push origin --delete merged")

    def test_others_ask(self):
        self.asks("git push origin --delete open", "git push origin --delete main",
                  "git push origin --delete master", "git push origin --delete gone",
                  "git push origin --delete merged open", "git push -f origin --delete merged",
                  "git push origin --delete refs/heads/merged", "git push origin --delete merged && ls")

    QUIET = ("git push -q origin --delete merged", "git push origin --delete --quiet merged",
             "git push --quiet origin :merged")

    def test_a_quiet_delete_of_a_merged_branch_runs(self):
        with mock.patch.object(routine, "_no_open_pull_request", lambda folder, branch: None):
            self.runs(*self.QUIET, f"git -C {self.repo} push -q origin -d merged")
            self.asks("git push -q origin --delete open", "git push -q origin --delete main",
                      "git push -q origin --delete gone", "git push -q origin --delete merged open",
                      "git push -q -f origin --delete merged", "git push -qf origin --delete merged",
                      "git push -q elsewhere --delete merged", "git push -q origin --delete merged && ls")

    def test_a_quiet_delete_asks_unless_github_says_no_pull_request_is_open(self):
        url = "https://github.com/me/repo.git"
        real, plain = routine.timebox.run, routine._git
        answers = {"fork": (0, b'{"isFork": false}'), "--head": (0, b"[]"), "--base": (0, b"[]")}

        def gh(argv, **kw):
            if argv[0] != "gh":
                return real(argv, **kw)
            self.assertIn("github.com/me/repo", argv)
            code, out = answers["fork" if argv[1] == "repo" else argv[5]]
            return subprocess.CompletedProcess(argv, code, out, b"")

        def git_says(folder, *args, **kw):
            return url + "\n" if args == ("remote", "get-url", "origin") else plain(folder, *args, **kw)

        with mock.patch.object(routine.timebox, "run", gh), mock.patch.object(routine, "_git", git_says):
            self.runs("git push -q origin --delete merged")
            for answer in ((0, b'{"isFork": true}'), (1, b""), (0, b"not json")):
                with self.subTest(("fork", answer)), mock.patch.dict(answers, {"fork": answer}):
                    self.asks("git push -q origin --delete merged")
            for side in ("--head", "--base"):
                for answer in ((0, b'[{"number": 3}]'), (1, b""), (0, b"not json")):
                    with self.subTest((side, answer)), mock.patch.dict(answers, {side: answer}):
                        self.asks("git push -q origin --delete merged")

    def test_a_tag_of_the_same_name_asks(self):
        git(self.repo, "push", "-q", "origin", "main:refs/tags/merged")
        self.asks("git push origin --delete merged")

    def test_an_origin_not_on_github_or_split_asks(self):
        with mock.patch.object(routine, "on_github", lambda url: False):
            self.asks("git push origin --delete merged")
        git(self.repo, "remote", "set-url", "--push", "origin", str(self.base / "other.git"))
        self.asks("git push origin --delete merged")

    def test_a_grafts_file_does_not_make_a_branch_merged(self):
        def tip(name):
            return subprocess.run(["git", "-C", str(self.repo), "rev-parse", name], check=True, capture_output=True,
                                  text=True).stdout.strip()

        (self.repo / ".git" / "info").mkdir(exist_ok=True)
        (self.repo / ".git" / "info" / "grafts").write_text(f"{tip('main')} {tip('open')}\n")
        self.asks("git push origin --delete open")

    def test_a_setting_that_can_answer_for_origin_asks(self):
        for key in ("core.sshCommand", "core.gitProxy", "remote.origin.uploadpack", "remote.origin.receivepack",
                    "remote.origin.vcs", "http.proxy", "url.x.insteadOf"):
            with self.subTest(key):
                git(self.repo, "config", key, "unused-value")
                self.assertEqual(routine.command("git push origin --delete merged", self.ctx()), "")
                git(self.repo, "config", "--unset", key)
        (self.repo / ".git" / "extra").write_text("[http]\n\tproxy = unused\n")
        git(self.repo, "config", "include.path", "extra")
        self.assertEqual(routine.command("git push origin --delete merged", self.ctx()), "")

    def test_a_users_own_setting_that_can_answer_for_origin_asks(self):
        home = self.base / "home"
        home.mkdir()
        for section, key in (("core", "gitProxy"), ('remote "origin"', "uploadpack")):
            with self.subTest(key), mock.patch.dict(os.environ, {"HOME": str(home)}):
                (home / ".gitconfig").write_text(f"[{section}]\n\t{key} = unused\n")
                self.assertEqual(routine.command("git push origin --delete merged", self.ctx()), "")

    def test_a_users_own_ssh_command_does_not_make_it_ask(self):
        home = self.base / "home"
        home.mkdir()
        (home / ".gitconfig").write_text("[core]\n\tsshCommand = unused\n")
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            self.assertNotEqual(routine.command("git push origin --delete merged", self.ctx()), "")

    def test_only_github_addresses_count(self):
        check = ON_GITHUB
        self.assertTrue(check("https://github.com/me/repo.git"))
        self.assertTrue(check("git@github.com:me/repo.git"))
        for url in ("https://github.com.example.org/me/repo", "/tmp/repo", "https://gitlab.com/me/repo"):
            self.assertFalse(check(url), url)


class RemoveWorktree(Routine):
    def setUp(self):
        super().setUp()
        self.tree = self.repo / ".claude" / "worktrees" / "w"
        git(self.repo, "worktree", "add", "-q", "-b", "w", str(self.tree))
        (self.tree / ".orchestra-agent-ready").write_text("ready\n")
        self.folder(self.tree / "__pycache__")
        self.record()
        self.terminal("on")
        self.command_text = f"git worktree remove --force {self.tree}"

    def record(self, state="accepted", root=None):
        path = self.data / "leads" / project_key.identify(self.repo)["key"] / "foundry" / "jobs.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"id": "j", "state": "done", "batch": 1, "drafters": [
            {"id": "j-d1", "state": state, "root": str(root or self.tree)}]}) + "\n")

    def test_a_saved_worktree_of_a_job_runs(self):
        self.runs(self.command_text, "git worktree remove -f .claude/worktrees/w")

    def test_a_bare_repository_inside_asks(self):
        inside = self.tree / "node_modules" / "kept.git"
        inside.parent.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", str(inside)], check=True, capture_output=True)
        self.asks(self.command_text)

    def test_unsaved_work_asks(self):
        for name in ("new.txt", "kept.log"):
            with self.subTest(name):
                (self.tree / name).write_text("only here\n")
                self.asks(self.command_text)
                (self.tree / name).unlink()
        (self.tree / "a.txt").write_text("changed\n")
        self.asks(self.command_text)

    def test_a_hidden_change_asks(self):
        git(self.tree, "update-index", "--assume-unchanged", "a.txt")
        (self.tree / "a.txt").write_text("changed\n")
        self.asks(self.command_text)

    def test_a_detached_head_not_in_main_asks(self):
        git(self.tree, "switch", "-q", "--detach")
        self.runs(self.command_text)
        (self.tree / "a.txt").write_text("more\n")
        self.commit("only on the detached head", self.tree)
        self.asks(self.command_text)

    def test_no_record_an_open_one_or_a_lock_asks(self):
        self.record(root=self.repo / ".claude" / "worktrees" / "other")
        self.asks(self.command_text)
        self.record(state="open")
        self.asks(self.command_text)
        self.record()
        git(self.repo, "worktree", "lock", str(self.tree))
        self.asks(self.command_text)

    def test_a_spares_worktree_is_not_a_finished_job(self):
        spare = {"id": "s", "state": "open", "batch": 1, "root": str(self.tree)}
        folder = self.data / "leads" / project_key.identify(self.repo)["key"] / "foundry"
        for state, jobs_root in (("open", None), ("dropped", None), ("open", self.tree)):
            with self.subTest((state, jobs_root)):
                self.record(root=jobs_root or self.repo / "other")
                (folder / "spares.jsonl").write_text(json.dumps({**spare, "state": state}) + "\n")
                mark = [{"session": "c", "cwd": str(self.tree)}]
                with mock.patch.object(routine.nest.drafter, "marks_for", lambda *a: mark):
                    self.asks(self.command_text)

    def test_two_force_flags_ask_and_a_plain_remove_is_as_before(self):
        self.asks(f"git worktree remove -f -f {self.tree}", f"git worktree remove --force {self.tree} && ls")
        self.assertEqual(routine.command(f"git worktree remove {self.tree}", self.ctx()), "")
        self.assertEqual(self.decide(f"git worktree remove {self.tree}"), "allow")


class Atlas(Routine):
    def publish(self, **given):
        event = {"tool": routine.PUBLISH_TOOL, "input": {"slug": "the-page", **given}}
        return gates.check(event, self.ctx()).action

    def test_the_projects_own_private_page_runs(self):
        self.terminal("on")
        for given in ({}, {"mode": "patch"}, {"shared_live": "owner"}):
            with self.subTest(given):
                self.assertEqual(self.publish(**given), "warn")

    def test_anything_else_asks(self):
        self.terminal("on")
        for given in ({"slug": "another"}, {"slug": None}, {"mode": "replace"}, {"remove": ["../a.html"]},
                      {"remove": ["/a.html"]}, {"remove": "a.html"}, {"shared_live": "anyone"}):
            with self.subTest(given):
                self.assertEqual(self.publish(**given), "ask")

    def test_removing_served_files_and_the_configured_folder(self):
        atlas = self.repo / ".claude" / "charter" / "atlas.json"
        atlas.write_text(json.dumps({"out": "site/page", "artifact": {"slug": "the-page"}}))
        self.commit("another folder")
        git(self.repo, "push", "-q", "origin", "main")
        self.terminal("on")
        page = self.folder(self.repo / "site" / "page", "index.html") / "index.html"
        old = self.folder(self.repo / "docs" / "atlas", "index.html") / "index.html"
        self.assertEqual(self.publish(files=[{"path": str(page), "as": "index.html"}], remove=["tickets/1.json"]),
                         "warn")
        self.assertEqual(self.publish(files=[{"path": str(old), "as": "index.html"}]), "ask")
        for out in (".", "../x", "/tmp/x"):
            with self.subTest(out):
                atlas.write_text(json.dumps({"out": out, "artifact": {"slug": "the-page"}}))
                self.commit("bad folder")
                git(self.repo, "push", "-q", "origin", "main")
                self.assertEqual(self.publish(), "ask")
        atlas.write_text(json.dumps({"out": "docs", "artifact": {"slug": "the-page"}}))
        self.assertEqual(self.publish(), "ask")  # the working copy differs

    def test_only_files_of_the_built_page_are_sent(self):
        self.terminal("on")
        page = self.folder(self.repo / "docs" / "atlas", "index.html") / "index.html"
        secret = self.base / "secret.txt"
        secret.write_text("s")
        (self.repo / "docs" / "atlas" / "link").symlink_to(secret)
        self.assertEqual(self.publish(files=[{"path": str(page), "as": "index.html"}]), "warn")
        for files in ([{"path": str(secret), "as": "index.html"}], [{"path": str(self.repo / "a.txt"), "as": "a"}],
                      [{"path": str(self.repo / "docs" / "atlas" / "link"), "as": "a"}],
                      [{"path": str(page), "as": "../a"}], [{"path": str(page), "as": "/a"}],
                      [{"uri": "x", "as": "a"}], [{"path": str(page), "as": "a", "uri": "x"}], "index.html"):
            with self.subTest(files):
                self.assertEqual(self.publish(files=files), "ask")
        self.assertEqual(self.publish(capabilities={}), "ask")

    def test_a_setting_that_can_answer_for_origin_asks(self):
        self.terminal("on")
        git(self.repo, "config", "core.sshCommand", "unused-value")
        self.assertEqual(self.publish(), "ask")

    def test_a_slug_that_main_on_origin_does_not_hold_asks(self):
        self.terminal("on")
        (self.repo / ".claude" / "charter" / "atlas.json").write_text(json.dumps({"artifact": {"slug": "mine"}}))
        self.assertEqual(self.publish(slug="mine"), "ask")
        self.assertEqual(self.publish(), "ask")
        self.commit("not pushed")
        self.assertEqual(self.publish(slug="mine"), "ask")

    def test_a_block_stays(self):
        self.save(**{"gates.outward.publish": "deny"})
        self.terminal("on")
        self.assertEqual(self.publish(), "deny")


class Unchanged(Routine):
    def setUp(self):
        super().setUp()
        self.folder(self.repo / "node_modules")

    def test_mode_off(self):
        self.assertEqual(routine.command("rm -rf node_modules", self.ctx()), "")
        self.assertEqual(self.decide("rm -rf node_modules"), "ask")

    def test_stop_unticked(self):
        self.terminal("on", "--stops", "none")
        self.assertEqual(routine.command("rm -rf node_modules", self.ctx()), "")
        event = {"tool": routine.PUBLISH_TOOL, "input": {"slug": "the-page"}}
        self.assertEqual(routine.publish(event, self.ctx()), "")

    def test_a_block_stays(self):
        self.save(**{"gates.destructive.mode": "enforce"})
        self.terminal("on")
        self.assertEqual(self.decide("rm -rf node_modules"), "deny")


class Green(Case):
    GREEN = [{"name": "build", "conclusion": "SUCCESS"}]

    def setUp(self):
        super().setUp()
        self.save(**{"gates.mr.block_on_critical": "false"})

    def decide(self, rollup, command="gh pr merge 5", head="aaa", last="aaa"):
        def run(args, cwd, timeout):
            if args[0] == "git":
                return "main\n"
            if rollup is None:
                return None
            if args[:3] == ["gh", "pr", "checks"]:
                return json.dumps([{"name": "build", "bucket": "pass"}])
            return json.dumps({"headRefOid": head, "commits": [{"oid": last}], "statusCheckRollup": rollup})

        ctx = self.ctx()
        ctx.run = run
        return gates.evaluate("mr", {"tool": "Bash", "input": {"command": command}}, ctx).action

    def test_green_checks_of_the_head_run(self):
        self.terminal("on", "--stops", "none")
        for command in ("gh pr merge 5", "cd . && gh pr merge 5 --squash", "gh pr merge 5 --match-head-commit aaa"):
            with self.subTest(command):
                self.assertEqual(self.decide(self.GREEN, command), "warn")

    def test_anything_else_asks(self):
        self.terminal("on", "--stops", "none")
        for rollup in ([], None, [{"name": "b", "status": "IN_PROGRESS", "conclusion": ""}],
                       [{"name": "b", "conclusion": "FAILURE"}], [{"name": "b", "conclusion": "SKIPPED"}]):
            with self.subTest(rollup):
                self.assertEqual(self.decide(rollup), "ask")
        self.assertEqual(self.decide(self.GREEN, last="bbb"), "ask")
        for command in ("gh pr merge 5 --match-head-commit bbb", "gh pr merge 5 --auto",
                        "git push && gh pr merge 5", "gh pr merge 5 && gh pr merge 6"):
            with self.subTest(command):
                self.assertEqual(self.decide(self.GREEN, command), "ask")

    def test_only_one_plain_step_counts(self):
        self.terminal("on", "--stops", "none")
        for command in (
                "cd ../other\ngh pr merge 5", "cd $HOME/x && gh pr merge 5", "cd -- ../other && gh pr merge 5",
                "gh pr merge 5 -sR o/r", "gh pr merge 5 -dR o/r", "gh pr merge 5 & gh pr merge 6",
                "gh pr merge 5 && (gh pr merge 6)", "gh pr merge 5; bash -c 'gh pr merge 6'",
                "gh pr merge 5; if true; then gh pr merge 6; fi", "gh pr merge 5 $(gh pr merge 6)",
                "(gh pr merge 6)", "{ gh pr merge 6; }", "if true; then gh pr merge 6; fi", "! gh pr merge 6",
                "timeout 60 gh pr merge 6", "bash -c 'gh pr merge 6'", "echo 6 | xargs gh pr merge",
                "for n in 6; do gh pr merge $n; done", "$G pr merge 6", "cat <<<x\ngh pr merge 6",
                "echo '<<EOF'\ngh pr merge 6\nEOF", "gh -R o/r pr merge 6", "gh pr 'mer'ge 6",
                "(gh api -X PUT repos/o/r/pulls/6/merge)", "git commit -m x && (gh pr merge 6)",
                'git commit -m "$(gh pr merge 6)"'):
            with self.subTest(command):
                self.assertEqual(self.decide(self.GREEN, command), "ask")

    def test_flags_written_together_and_broken_up_words_ask(self):
        self.terminal("on", "--stops", "none")
        for command in ("gh pr merge -sb 5 6", "gh pr merge -st 5 6", "gh pr merge -dt 5 6", "gh pr merge -sA 5 6",
                        "gh pr merge -sF 5 6", "gh pr 2>/dev/null merge 6", "gh pr>/dev/null merge 6",
                        "gh pr >x merge 6", "gh p{r,} merge 6", "gh pr m{erge,} 6",
                        "gh${IFS}pr${IFS}merge${IFS}6"):
            with self.subTest(command):
                self.assertEqual(self.decide(self.GREEN, command), "ask")

    def test_a_merge_behind_any_redirection_or_substitution_asks(self):
        self.terminal("on", "--stops", "none")
        for command in ("gh pr >'a b' merge 6", "gh pr <<<'x y' merge 6", "gh pr >';' merge 6",
                        "gh pr >a\\ b merge 6", "gh pr 2>'a|b' merge 6", "gh pr > >(cat) merge 6",
                        "gh pr < <(echo) merge 6", "gh pr `true` merge 6", "gh pr mer``ge 6", "gh pr m`true`erge 6",
                        "g``h pr mer``ge 6", "gh pr mer`echo ge` 6", "g$()h pr mer$()ge 6", "gh pr mer$(echo ge) 6"):
            with self.subTest(command):
                self.assertEqual(self.decide(self.GREEN, command), "ask")

    def test_an_api_call_that_is_not_the_merge_is_not_a_plain_merge(self):
        for command in ("gh api -t repos/o/r/pulls/5/merge -X PATCH repos/o/r/git/refs/heads/main -f sha=abc",
                        "gh api --template repos/o/r/pulls/5/merge graphql -F query=@m.graphql",
                        "gh api repos/o/r/pulls/5/merge --template x"):
            with self.subTest(command):
                self.assertIsNone(mr.plain_merge(command, self.repo))

    def test_a_plain_look_does_not_ask(self):
        self.terminal("on", "--stops", "none")
        for command in ("grep -rn 'gh pr merge' .", "echo gh pr merge 6",
                        "git log --grep 'pr merge'", "gh pr view $N", "gh api repos/{owner}/{repo}/pulls"):
            with self.subTest(command):
                self.assertEqual(self.decide(self.GREEN, command), "allow")

    def test_a_message_that_only_quotes_a_merge_does_not_ask(self):
        self.terminal("on", "--stops", "none")
        for command in ("git commit -m 'after gh pr merge 6; done'", 'gh pr create --title t --body "run (gh pr merge)"'):
            with self.subTest(command):
                self.assertEqual(self.decide(self.GREEN, command), "allow")

    def test_required_checks_off_or_a_gate_at_warn_still_ask(self):
        self.save(**{"gates.mr.require_ci_green": "false"})
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.decide([]), "ask")
        self.save(**{"gates.mr.mode": "warn"})
        self.assertEqual(self.decide([]), "ask")

    def test_mode_off_is_as_saved(self):
        self.save(**{"gates.mr.who": mr.SESSION})
        self.assertEqual(self.decide([]), "allow")
        self.assertEqual(self.decide(self.GREEN, last="bbb"), "allow")


if __name__ == "__main__":
    unittest.main()
