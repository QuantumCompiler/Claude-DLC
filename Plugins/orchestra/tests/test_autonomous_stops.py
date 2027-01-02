"""The four stops of Autonomous Mode (orchestra_core/stops.py): the criteria of ticket 129."""

import json
import unittest

from test_autonomous import Case, autonomous, cfg, gates, git, mr
from unittest import mock


class StopCase(Case):
    def setUp(self):
        super().setUp()
        git(self.repo, "remote", "add", "origin", "https://github.com/me/repo.git")
        (self.repo / "draft.txt").write_text("never committed\n")

    def decide(self, command, tool="Bash", given=None):
        event = {"tool": tool, "input": given if given is not None else {"command": command}}
        with mock.patch.object(mr, "ci_state", lambda *a, **k: ("green", "checked")):
            return gates.check(event, self.ctx()).action

    def logged(self):
        path = self.data / "gates" / "log.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def waits(self, *commands):
        for command in commands:
            with self.subTest(command):
                self.assertEqual(self.decide(command), "ask")

    def runs_logged(self, *commands):
        for command in commands:
            with self.subTest(command):
                before = len(self.logged())
                self.assertEqual(self.decide(command), "warn")
                self.assertGreater(len(self.logged()), before)

    def runs(self, *commands):
        for command in commands:
            with self.subTest(command):
                self.assertIn(self.decide(command), ("allow", "warn"))


class CantBeUndone(StopCase):
    FORCE_PUSH = ("git push --force origin topic", "git push -f origin topic", "git push origin +topic",
                  "git -C . push --force-with-lease origin topic", "git push origin --delete topic")
    DELETE = ("rm a.txt", "rm -rf build", "find . -name x -delete", "ls | xargs rm", "bash -c 'rm a.txt'",
              "gh repo delete me/repo --yes", "git branch -D topic", "git stash clear")
    OVERWRITE = ("git reset --hard", "git checkout -- a.txt", "git restore a.txt", "git clean -fd",
                 "echo x > draft.txt", "cp a.txt draft.txt", "mv a.txt draft.txt")

    def test_a_force_push_waits(self):
        self.terminal("on", "--stops", "irreversible")
        self.waits(*self.FORCE_PUSH)

    def test_a_permanent_delete_waits(self):
        self.terminal("on", "--stops", "irreversible")
        self.waits(*self.DELETE)
        self.assertEqual(self.decide("", "mcp__some__delete_record", {}), "ask")

    def test_overwriting_work_saved_nowhere_else_waits(self):
        self.terminal("on", "--stops", "irreversible")
        self.waits(*self.OVERWRITE)

    def test_writing_what_git_holds_or_a_new_file_does_not_wait(self):
        self.terminal("on", "--stops", "irreversible")
        for command in ("echo x > a.txt", "echo x > new.txt", "echo x >> draft.txt", "git status", "ls -la",
                        "git checkout -b topic"):
            with self.subTest(command):
                self.assertEqual(self.decide(command), "allow")

    def test_unticked_it_runs_and_is_logged(self):
        self.terminal("on", "--stops", "none")
        self.runs_logged(*self.FORCE_PUSH[:2], *self.DELETE[:3], *self.OVERWRITE[:3])

    def test_a_blocked_gate_stays_blocked_and_unticked_adds_no_block(self):
        self.save(**{"gates.destructive.mode": "enforce"})
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.decide("git reset --hard"), "deny")
        self.assertEqual(self.decide("rm a.txt"), "warn")
        self.terminal("on", "--stops", "irreversible")
        self.assertEqual(self.decide("rm a.txt"), "deny")

    def test_ticked_the_worktree_allowance_stays_off(self):
        tree = self.repo / ".claude" / "worktrees" / "w"
        git(self.repo, "worktree", "add", "-q", "-b", "w", str(tree))
        self.terminal("on", "--stops", "irreversible")
        self.assertFalse(self.values(tree)["gates.destructive.allow_in_worktree"])
        self.assertEqual(self.gate("destructive", "rm a.txt", tree), "ask")

    def test_unticked_in_a_worktree_it_is_logged(self):
        tree = self.repo / ".claude" / "worktrees" / "w"
        git(self.repo, "worktree", "add", "-q", "-b", "w", str(tree))
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.gate("destructive", "git reset --hard", tree), "warn")


class LeavesYourControl(StopCase):
    PUBLIC = ("vercel --prod", "netlify deploy --prod", "gh gist create a.txt", "gh repo create me/x --public")
    STORE = ("xcrun altool --upload-app -f a.ipa", "fastlane beta", "eas submit",
             "xcodebuild -exportArchive -archivePath a -exportOptionsPlist o.plist")
    REGISTRY = ("npm publish", "cargo publish", "twine upload dist/x", "docker push me/x", "gem push x.gem")
    AS_YOU = ("gh issue comment 3 --body hi", "gh issue create --repo them/theirs --title t",
              "gh pr comment 3 --body hi", "curl -d x https://example.com/hook", "curl -F f=@a.txt https://example.com",
              "gh api repos/them/theirs/issues -f title=t", "mail someone@example.com")
    ELSEWHERE = ("git push elsewhere topic", "gh pr create --repo them/theirs --title t",
                 "scp a.txt host.example:/tmp/a", "gh repo fork them/theirs")

    def test_public_publishing_waits(self):
        self.terminal("on", "--stops", "outward")
        self.waits(*self.PUBLIC)

    def test_the_app_store_and_testflight_wait(self):
        self.terminal("on", "--stops", "outward")
        self.waits(*self.STORE)

    def test_a_public_registry_waits(self):
        self.terminal("on", "--stops", "outward")
        self.waits(*self.REGISTRY)

    def test_posting_or_messaging_as_you_waits(self):
        self.terminal("on", "--stops", "outward")
        self.waits(*self.AS_YOU)
        for tool in ("mcp__slack__send_message", "mcp__tracker__createJiraIssue"):
            self.assertEqual(self.decide("", tool, {}), "ask", tool)

    def test_another_repository_waits(self):
        other = self.make_repo("other")
        self.terminal("on", "--stops", "outward")
        self.waits(*self.ELSEWHERE, f"git -C {other} commit -am x", f"cd {other} && git push")

    def test_a_pull_request_in_your_own_repository_is_not_posting(self):
        self.terminal("on", "--stops", "outward")
        for command in ("gh pr create --title t --body b", "gh pr create -R me/repo --title t", "git push origin topic"):
            with self.subTest(command):
                self.assertEqual(self.decide(command), "allow")
        self.assertEqual(self.decide("", "mcp__github__create_pull_request", {"owner": "me", "repo": "repo"}),
                         "allow")
        self.waits("gh pr create --title t && gh issue comment 3 --body hi")

    def test_naming_your_own_repository_is_not_another_repository(self):
        elsewhere = self.base / "no-repository"
        elsewhere.mkdir()
        self.terminal("on", "--stops", "outward")
        for command in ("gh -R me/repo pr view 5", "gh --repo me/repo pr list", "gh --repo=Me/Repo issue view 2",
                        "gh -R github.com/me/repo pr checks 5", "gh -R me/repo run list",
                        "gh -R me/repo pr create --title t"):
            for where in ("", f"cd {elsewhere} && "):
                with self.subTest(where + command):
                    self.assertIn(self.decide(where + command), ("allow", "warn"))
        for command in ("gh -R me/repo pr close 5", "gh -R me/repo issue comment 3 --body hi"):
            with self.subTest(command):
                self.assertEqual(self.decide(f"cd {elsewhere} && {command}"), "ask")
                self.assertNotIn("other than", self.logged()[-1]["reason"])

    def test_naming_anything_else_still_waits(self):
        elsewhere = self.base / "no-repository"
        elsewhere.mkdir()
        self.terminal("on", "--stops", "outward")
        for stops_ticked in ("merging", "outward,merging"):
            self.terminal("on", "--stops", stops_ticked)
            self.assertNotEqual(self.decide(f"cd {elsewhere} && gh -R me/repo pr merge 5"), "allow")
        self.terminal("on", "--stops", "outward")
        self.waits(*(f"cd {elsewhere} && {command}" for command in (
            "gh -R them/theirs pr view 5", "gh -R other.host/me/repo pr view 5", "gh -R $R pr view 5",
            "gh -R me/repo pr create -R them/theirs", "gh -R me/repo pr create -Rthem/theirs",
            "gh -R me/repo pr create -dRthem/theirs", "gh -R me/repo pr view $N", "gh -R me/repo release create v1",
            "gh -R me/repo workflow run ci.yml", "gh -R me/repo run rerun 5", "gh -R me/repo secret set X",
            "gh -R me/repo release delete v1", "gh -R me/repo repo delete me/repo --yes",
            "GH_HOST=other.host gh -R me/repo pr view 5", "export GH_CONFIG_DIR=/x; gh -R me/repo pr view 5",
            "gh -R me/repo pr merge 5", "gh -R me/repo pr merge 5 --admin",
            "gh -R me/repo pr view 5 && gh -R me/repo pr merge 5", "gh -R me/repo pr merge {-Rthem/x,5}",
            "gh -R me/repo pr create {--repo,them/x}", "gh -R me/repo workflow --ref view run ci.yml",
            "gh -R me/repo release --notes view create v1", "gh -R me/repo run -j view rerun 5",
            "gh -R me/repo pr -b view comment 5", "gh -R me/repo issue -b view comment 5",
            "gh -R me/repo pr checkout 5", "echo -Rthem/x | xargs gh -R me/repo pr create")))
        git(self.repo, "remote", "add", "fork", "https://github.com/them/repo.git")
        self.waits(f"cd {elsewhere} && gh -R me/repo pr view 5")

    def test_a_pull_request_that_may_go_elsewhere_waits(self):
        git(self.repo, "remote", "add", "upstream", "https://github.com/them/repo.git")
        self.terminal("on", "--stops", "outward")
        self.waits("gh pr create --title t")

    def test_unticked_it_runs_and_is_logged(self):
        self.terminal("on", "--stops", "none")
        self.runs_logged(self.PUBLIC[0], self.STORE[0], self.REGISTRY[0], self.AS_YOU[0], self.ELSEWHERE[0])

    def test_a_denied_category_stays_blocked(self):
        self.save(**{"gates.outward.post": "deny"})
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.decide("gh issue comment 3 --body hi"), "deny")


class StillRecognised(StopCase):
    """With the mode on, everything a gate recognises without it is still recognised, step by step. `watch`
    before a command is something only the recognition used without the mode reads through."""

    def test_an_own_pull_request_does_not_hide_the_step_after_it(self):
        chained = "gh pr create --title t && watch gh issue comment 3 --body hi"
        self.assertEqual(self.decide(chained), "ask")
        self.terminal("on", "--stops", "outward")
        self.waits(chained)

    def test_an_allowed_step_does_not_hide_the_step_after_it(self):
        self.save(**{"gates.outward.post": "allow"})
        self.terminal("on", "--stops", "none")
        self.runs_logged("gh issue comment 3 --body hi && watch npm publish")

    def test_a_denied_step_after_another_stays_blocked(self):
        self.save(**{"gates.outward.publish": "deny"})
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.decide("gh issue comment 3 --body hi && watch npm publish"), "deny")

    def test_the_destructive_patterns_still_apply_beside_what_the_mode_adds(self):
        self.terminal("on", "--stops", "irreversible")
        event = {"tool": "Bash", "input": {"command": "rm a.txt && git reset --hard"}}
        reason = gates.evaluate("destructive", event, self.ctx()).reason
        self.assertIn("rm a.txt", reason)
        self.assertIn("git reset --hard", reason)


class MergingAndReleasing(StopCase):
    MERGE = ("gh pr merge 5", "git push origin main", "gh api repos/me/repo/merges -f base=main -f head=topic")
    TAG = ("git tag v1.0", "git tag -a v1.0 -m one", "git push origin --tags", "git push origin refs/tags/v1")
    RELEASE = ("gh release create v1", "gh release upload v1 a.txt", "gh api repos/me/repo/releases -f tag_name=v1")

    def test_a_merge_waits(self):
        self.terminal("on", "--stops", "merging")
        self.waits(*self.MERGE)
        self.assertEqual(self.decide("", "mcp__github__merge_pull_request", {}), "ask")

    def test_a_tag_waits(self):
        git(self.repo, "tag", "nightly")
        self.terminal("on", "--stops", "merging")
        self.waits(*self.TAG, "git push origin nightly")

    def test_a_repository_release_waits(self):
        self.terminal("on", "--stops", "merging")
        self.waits(*self.RELEASE)

    def test_a_command_behind_a_wrapper_is_read(self):
        self.terminal("on", "--stops", "merging")
        self.waits(*[f"{wrapper} gh release create v1" for wrapper in (
            "caffeinate -i", "stdbuf -oL", "setsid", "arch -arm64", "ionice -c 3", "chronic", "flock /tmp/l",
            "op run --", "doppler run --", "dotenv --", "timeout 30s", "timeout -s KILL 5m")],
            "flock /tmp/l -c 'git tag v1'")
        self.runs("grep git README.md", "echo gh release create")

    def test_a_tag_or_release_is_not_leaving_your_control(self):
        self.terminal("on", "--stops", "outward")
        self.runs(*self.TAG, *self.RELEASE)

    def test_a_store_or_registry_waits_with_either_stop(self):
        for stops in ("outward", "merging", "outward,merging"):
            self.terminal("on", "--stops", "none")
            for stop in stops.split(","):
                self.terminal("tick", stop)
            with self.subTest(stops):
                self.waits("npm publish", "fastlane release")

    def test_one_yes_is_enough_for_a_publish_both_stops_name(self):
        self.terminal("on")
        event = {"tool": "Bash", "input": {"command": "npm publish"}}
        first = gates.check(event, self.ctx())
        self.say_yes(first.id)
        self.assertEqual(gates.check(event, self.ctx()).action, "allow")

    def test_unticked_a_tag_release_or_publish_runs_and_is_logged(self):
        self.terminal("on", "--stops", "none")
        self.runs_logged(self.TAG[0], self.RELEASE[0], "npm publish")

    def test_unticked_merging_follows_the_merging_gates_own_rules(self):
        self.save(**{"gates.mr.block_on_critical": "false"})
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.decide("gh pr merge 5"), "warn")
        self.save(**{"gates.mr.device_checks_required": "tried on a phone"})
        self.assertEqual(self.decide("gh pr merge 5"), "ask")

    def test_a_listed_tag_is_not_a_new_one(self):
        self.terminal("on", "--stops", "merging")
        for command in ("git tag", "git tag -l", "gh release view v1", "gh release list"):
            with self.subTest(command):
                self.assertEqual(self.decide(command), "allow")


class Spending(StopCase):
    def test_ticked_holds_the_budget_gate_and_unticked_lowers_it(self):
        self.save(**{"gates.budget.mode": "ask"})
        self.terminal("on", "--stops", "spending")
        self.assertEqual(self.values()["gates.budget.mode"], "ask")
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.values()["gates.budget.mode"], "warn")


class OtherGates(StopCase):
    def test_a_gate_no_stop_covers_still_asks(self):
        self.terminal("on", "--stops", "none")
        self.assertEqual(self.decide("", "Edit", {"file_path": str(self.repo / "CLAUDE.md")}), "ask")

    def test_every_other_gate_acts_as_saved(self):
        saved = cfg.load(self.data, self.repo, overlaid=False)["values"]
        self.terminal("on")
        values = self.values()
        for gate in set(cfg.GATES) - {g for named in autonomous.STOP_GATES.values() for g in named}:
            self.assertEqual(values[f"gates.{gate}.mode"], saved[f"gates.{gate}.mode"], gate)


class ModeOff(StopCase):
    def test_no_gate_recognises_more_than_before(self):
        for command in ("rm a.txt", "echo x > draft.txt", "git tag v1", "vercel --prod", "docker push me/x"):
            with self.subTest(command):
                self.assertEqual(self.decide(command), "allow")
        self.assertEqual(self.decide("gh pr create --title t"), "ask")


if __name__ == "__main__":
    unittest.main()
