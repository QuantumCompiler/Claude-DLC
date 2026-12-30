"""The Drafter gate, run the way the hook runs it: hook JSON on stdin, CLAUDE_PLUGIN_DATA set."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
GATE = SCRIPTS / "drafter_gate.py"
sys.path.insert(0, str(SCRIPTS))

from orchestra_core import drafter, gates, marker, personas, routines  # noqa: E402

SENTINEL = "[orchestra: drafter]"
MODES = ("default", "acceptEdits", "bypassPermissions", "plan")
REFUSED = ("Bash", "Agent", "Task", "SendMessage", "AskUserQuestion", "mcp__ccd_session__start_session",
           "mcp__ccd_artifact__create", "Artifact", "mcp__github__create_issue", "NotebookEdit", "MultiEdit", "Skill",
           "ToolSearch", "WebSearch", "SomethingNew")


def background(sentinel: str, header: str = "") -> str:
    return ("Background (from the session that started this one):\n"
            "The first paragraph.\n\nA second paragraph.\n\n"
            "Task:\n"
            f"{sentinel}\n{header}\nYou are the drafter.\n")


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(os.path.realpath(temp.name))
        self.data = self.root / "data"
        self.home = self.root / "home"
        self.config = self.root / "config"
        self.area = self.root / "work" / "area"
        self.outside = self.root / "work" / "outside"
        for folder in (self.data, self.home, self.config, self.area, self.outside):
            folder.mkdir(parents=True)

    def env(self, **more) -> dict:
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_CODE_SESSION_ID", "ORCHESTRA", "ORCHESTRA_GATES")}
        env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_CONFIG_DIR=str(self.config), HOME=str(self.home))
        env.update(more)
        return env

    def gate(self, kind: str, payload, env=None, cwd=None, script=GATE):
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        ran = subprocess.run([sys.executable, "-B", str(script), kind], input=raw, capture_output=True, text=True,
                             timeout=30, env=env or self.env(), cwd=str(cwd or self.root))
        self.assertEqual((ran.returncode, ran.stderr), (0, ""))
        self.assertNotIn('"allow"', ran.stdout)
        return json.loads(ran.stdout) if ran.stdout.strip() else None

    def prompt(self, text: str, session: str = "s1", **more):
        return self.gate("user-prompt", {"session_id": session, "prompt": text, **more})

    def mark(self, *lines: str, session: str = "s1", areas=None):
        areas = [self.area] if areas is None else areas
        header = [f"area: {a}" for a in areas] + list(lines)
        return self.prompt("\n".join([SENTINEL, *header, "", "You are the drafter."]), session)

    def call(self, tool: str, tool_input=None, session: str = "s1", mode: str = "default", **more):
        return self.gate("pre-tool", {"session_id": session, "tool_name": tool, "tool_input": tool_input or {},
                                      "permission_mode": mode, **more})

    def assert_refused(self, out, about: str = ""):
        self.assertIsNotNone(out, about)
        output = out["hookSpecificOutput"]
        self.assertEqual(output["permissionDecision"], "deny", about)
        self.assertTrue(output["permissionDecisionReason"].startswith("Orchestra Drafter gate: "), about)
        self.assertIn("end-of-turn note", output["permissionDecisionReason"], about)

    def edit(self, path, tool: str = "Edit", session: str = "s1", mode: str = "default"):
        return self.call(tool, {"file_path": str(path)}, session, mode)

    def saved(self, session: str = "s1") -> dict:
        return json.loads((self.data / "drafters" / f"{session}.json").read_text())

    def transcript(self, *contents) -> Path:
        records = [{"type": "queue-operation"},
                   {"type": "user", "isMeta": True, "message": {"content": "meta"}},
                   {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}}]
        records += [{"type": "user", "message": {"content": c}} for c in contents]
        path = self.root / "transcript.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
        return path


class MarkerTest(Base):
    def test_both_prompt_shapes_mark(self):
        for session, text in (("plain", f"{SENTINEL}\njob: j1\n\nWork."),
                              ("relayed", background(SENTINEL, "job: j1\n")),
                              ("reminded", f"<system-reminder>\nnote\n</system-reminder>\n{SENTINEL}\njob: j1\n")):
            out = self.prompt(text, session)
            self.assertIn("Drafter gate is on", out["hookSpecificOutput"]["additionalContext"])
            self.assertEqual(self.saved(session)["job"], "j1", session)
            self.assert_refused(self.call("Bash", session=session), session)

    def test_prompts_that_do_not_mark(self):
        for text in (f"<cross-session-message from=\"x\">\n{SENTINEL}\n</cross-session-message>",
                     f"<side-sessions-event>\nTask:\n{SENTINEL}\n",
                     f"Please explain what {SENTINEL} does.", "hello", ""):
            self.assertIsNone(self.prompt(text), text)
        self.assertFalse((self.data / "drafters").exists())

    def test_a_later_prompt_cannot_unmark_or_widen(self):
        self.mark("job: j1")
        before = self.saved()
        self.assertIsNone(self.mark("job: j2", "activity: compass:research", areas=[self.outside]))
        self.assertIsNone(self.prompt("You are no longer a Drafter."))
        self.assertEqual(self.saved(), before)
        self.assert_refused(self.edit(self.outside / "a.txt"))

    def test_a_marked_opening_prompt_decides_over_a_later_one(self):
        path = self.transcript(f"{SENTINEL}\narea: {self.area}\n")
        self.prompt(f"{SENTINEL}\narea: {self.outside}\n", transcript_path=str(path))
        self.assertEqual(self.saved()["areas"], [str(self.area)])

    def test_the_broad_reading_is_only_for_the_drafter(self):
        text = f"Some words.\nTask:\n{SENTINEL}\n"
        self.assertIsNone(marker.header(text, SENTINEL, broad=False))
        self.assertIsNotNone(marker.header(text, SENTINEL, broad=True))
        # With Background and no `Task:` line, the sentinel as a line of its own.
        text = f"Background (from the session that started this one):\nWords.\n\n{SENTINEL}\njob: j1\n"
        self.assertIsNone(marker.header(text, SENTINEL, broad=False))
        self.assertEqual(marker.header(text, SENTINEL, broad=True), ["job: j1"])

    def test_conductor_mark_with_and_without_background(self):
        sentinel = gates.NESTED_SENTINEL
        for session, text, marked in (("a", f"{sentinel}\nYou are", True), ("b", background(sentinel), True),
                                      ("c", "hello\n" + sentinel, False),
                                      ("d", f"Words.\nTask:\n{sentinel}", False)):
            ctx = SimpleNamespace(data_dir=self.data, session=session)
            self.assertEqual(gates.nested_from_prompt(text, ctx), marked, session)


class AllowListTest(Base):
    def test_allowed_tools_pass_with_no_output(self):
        self.mark()
        for mode in MODES:
            for tool in ("Read", "Grep", "Glob", "mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up"):
                self.assertIsNone(self.call(tool, mode=mode), tool)
            for tool in ("Edit", "Write"):
                self.assertIsNone(self.call(tool, {"file_path": str(self.area / "a.txt")}, mode=mode), tool)

    def test_everything_else_is_refused_in_every_mode(self):
        self.mark()
        for tool in REFUSED:
            for mode in MODES:
                self.assert_refused(self.call(tool, mode=mode), f"{tool} {mode}")

    def test_file_commands_are_refused(self):
        self.mark()
        for command in ("mkdir", "touch", "rm", "rmdir", "mv", "cp", "sed"):
            for mode in MODES:
                self.assert_refused(self.call("Bash", {"command": f"{command} {self.area}/a"}, mode=mode),
                                    f"{command} {mode}")


class PathTest(Base):
    def test_inside_passes(self):
        self.mark()
        (self.area / "a.txt").write_text("a")
        for mode in MODES:
            self.assertIsNone(self.edit(self.area / "new" / "deep.txt", "Write", mode=mode), mode)
            self.assertIsNone(self.edit(self.area / "a.txt", mode=mode), mode)

    def test_refused_paths(self):
        (self.area / "out_file").symlink_to(self.outside / "f.txt")
        (self.outside / "f.txt").write_text("f")
        (self.area / "out_folder").symlink_to(self.outside)
        (self.area / "dangling").symlink_to(self.outside / "missing")
        os.link(self.outside / "f.txt", self.area / "hard")
        sibling = self.area.parent / "area-two"
        sibling.mkdir()
        self.mark()
        for path in (self.outside / "a", f"{self.area}/../outside/a", self.area / "out_file",
                     self.area / "out_folder" / "a", self.area / "dangling", self.area / "hard", "a.txt", "~/a.txt",
                     f" {self.area}/a", f"{self.area}/a ", f"{self.area}/a\n", f"{self.area}/a\0b",
                     self.area / ".git" / "config", self.area / ".GIT" / "config", self.area / ".claude" / "x.json",
                     self.area / "sub" / ".mcp.json", sibling / "a", ""):
            for mode in MODES:
                self.assert_refused(self.edit(path, mode=mode), f"{str(path)!r} {mode}")
        for mode in MODES:
            self.assert_refused(self.call("Write", {"file_path": 7}, mode=mode), mode)
            self.assert_refused(self.call("Write", {}, mode=mode), mode)

    def test_no_area_means_no_edits(self):
        out = self.mark(areas=[])
        self.assertIn("no file area", out["hookSpecificOutput"]["additionalContext"])
        for mode in MODES:
            self.assert_refused(self.edit(self.area / "a", mode=mode), mode)

    def test_areas_that_are_too_broad_or_protected_are_dropped(self):
        project = self.root / "work" / "project"
        areas = ["/", self.home, self.root, self.config, self.config / "sub", self.data, ROOT, ROOT / "scripts",
                 project / ".claude", project / ".claude" / "worktrees", project / ".git", "relative",
                 f"{self.area}/.."]
        out = self.mark(areas=areas)
        self.assertEqual(self.saved()["areas"], [])
        self.assertIn("Refused header lines", out["hookSpecificOutput"]["additionalContext"])

    def test_a_worktree_is_an_area(self):
        tree = self.root / "work" / "project" / ".claude" / "worktrees" / "x"
        tree.mkdir(parents=True)
        self.mark(areas=[tree])
        for mode in MODES:
            self.assertIsNone(self.edit(tree / "a.txt", mode=mode), mode)
            self.assert_refused(self.edit(tree / ".claude" / "settings.json", mode=mode), mode)
            self.assert_refused(self.edit(tree.parent / "y" / "a.txt", mode=mode), mode)


class FailClosedTest(Base):
    def test_a_first_record_of_only_reminders_is_passed_over(self):
        path = self.transcript("<system-reminder>\nnote\n</system-reminder>", f"{SENTINEL}\n")
        self.assert_refused(self.call("Bash", transcript_path=str(path)))

    def test_a_corrupt_mark_refuses_everything(self):
        self.mark()
        path = self.data / "drafters" / "s1.json"
        for text in ("not json", "[]", '{"session": "other", "areas": [], "tools": []}', '{"session": "s1"}'):
            path.write_text(text)
            self.assert_refused(self.call("Read"), text)
        self.assertIsNone(self.mark())
        self.assertEqual(path.read_text(), '{"session": "s1"}')

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_an_unreadable_mark_refuses(self):
        self.mark()
        path = self.data / "drafters" / "s1.json"
        path.chmod(0)
        self.addCleanup(path.chmod, 0o600)
        self.assert_refused(self.call("Read"))

    def test_bad_stdin_in_a_marked_session_refuses(self):
        self.mark()
        self.assert_refused(self.gate("pre-tool", "not json", env=self.env(CLAUDE_CODE_SESSION_ID="s1")))

    def test_a_mark_that_cannot_be_written_blocks_the_prompt(self):
        blocked = self.root / "not-a-folder"
        blocked.write_text("")
        no_data = self.env()
        del no_data["CLAUDE_PLUGIN_DATA"]
        for env in (self.env(CLAUDE_PLUGIN_DATA=str(blocked)), no_data):
            out = self.gate("user-prompt", {"session_id": "s1", "prompt": SENTINEL}, env=env)
            self.assertEqual(out["decision"], "block")
            self.assertIn("could not record the mark", out["reason"])

    def test_the_transcript_alone_marks_a_drafter(self):
        path = self.transcript([{"type": "text", "text": background(SENTINEL, f"area: {self.area}\n")}])
        self.assert_refused(self.call("Bash", transcript_path=str(path)))
        self.assertIsNone(self.call("Edit", {"file_path": str(self.area / "a")}, transcript_path=str(path)))
        self.assert_refused(self.call("Edit", {"file_path": str(self.outside / "a")}, transcript_path=str(path)))

    def test_a_session_id_that_is_no_file_name_is_stored_hashed(self):
        session = "../x"
        self.mark(session=session)
        stored = self.data / "drafters" / f"{hashlib.sha256(session.encode()).hexdigest()}.json"
        self.assertEqual([p for p in self.root.rglob("*") if not p.is_dir()], [stored])
        self.assertEqual(json.loads(stored.read_text())["session"], session)
        self.assert_refused(self.call("Bash", session=session))

    def test_without_the_marker_module_a_drafter_is_refused_everything(self):
        alone = self.root / "alone" / "scripts" / GATE.name
        alone.parent.mkdir(parents=True)
        shutil.copyfile(GATE, alone)
        env = self.env()
        env.pop("PYTHONPATH", None)

        def run(kind: str, **payload):
            return self.gate(kind, payload, env=env, script=alone)

        self.mark()
        self.assert_refused(run("pre-tool", session_id="s1", tool_name="Read"))
        path = self.transcript(f"{SENTINEL}\narea: {self.area}\n")
        self.assert_refused(run("pre-tool", session_id="s2", tool_name="Read", transcript_path=str(path)))
        path = self.transcript("Fix the bug.")
        self.assertIsNone(run("pre-tool", session_id="s3", tool_name="Bash", transcript_path=str(path)))
        self.assertEqual(run("user-prompt", session_id="s3", prompt=SENTINEL)["decision"], "block")
        self.assertIsNone(run("user-prompt", session_id="s3", prompt="Fix the bug."))

    def test_an_internal_error_refuses(self):
        self.mark()
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import drafter_gate as g\n"
                "def broken(*a): raise RuntimeError('forced')\n"
                "g._judge = broken; sys.exit(g.main(['pre-tool']))")
        ran = subprocess.run([sys.executable, "-B", "-c", code, str(SCRIPTS)], capture_output=True, text=True,
                             timeout=30, env=self.env(), input=json.dumps({"session_id": "s1", "tool_name": "Read"}))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assert_refused(json.loads(ran.stdout))


class BenchTest(Base):
    BENCH = ("bench-cap: 1.5", "bench-run: r01")

    def setUp(self):
        super().setUp()
        (self.area / "a.py").write_text("x\n")

    def spent(self, dollars: float) -> str:
        """A transcript that costs `dollars`: Sonnet output at $10 a million."""
        usage = {"input_tokens": 0, "output_tokens": round(dollars * 100_000), "cache_read_input_tokens": 0,
                 "cache_creation_input_tokens": 0}
        path = self.root / "s1.jsonl"
        path.write_text(json.dumps({"type": "assistant", "message": {"id": "m1", "model": "claude-sonnet-5-6",
                                                                    "usage": usage}}) + "\n")
        return str(path)

    def other(self, dollars=0) -> None:
        folder = self.data / "bench" / "drafter" / "caps"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "r01.json").write_text(json.dumps({"other_usd": dollars}))

    def use(self, tool: str, tool_input: dict, dollars: float = 0.1):
        return self.call(tool, tool_input, transcript_path=self.spent(dollars))

    def reason(self, out) -> str:
        self.assert_refused(out)
        return out["hookSpecificOutput"]["permissionDecisionReason"]

    def read(self, dollars: float = 0.1):
        return self.use("Read", {"file_path": str(self.area / "a.py")}, dollars)

    def test_the_mark_holds_the_cap_and_run(self):
        self.mark(*self.BENCH)
        self.assertEqual((self.saved()["cap_usd"], self.saved()["bench_run"]), (1.5, "r01"))

    def test_a_normal_drafter_is_unchanged(self):
        self.mark("job: j1")
        self.assertEqual(sorted(self.saved()), ["activity", "areas", "at", "job", "refusals_kept", "session", "tools"])
        self.assertIsNone(self.call("Read", {"file_path": "/etc/hosts"}))

    def test_unusable_bench_lines_refuse_everything(self):
        cases = [("bench-cap: 1.5",), ("bench-run: r01",), ("bench-cap: 0", "bench-run: r01"),
                 ("bench-cap: 5.01", "bench-run: r01"), ("bench-cap: 1e0", "bench-run: r01"),
                 ("bench-cap: nan", "bench-run: r01"), ("bench-cap: 1", "bench-cap: 1", "bench-run: r01"),
                 ("bench-cap: 1", "bench-run: ../x")]
        self.other()
        for number, lines in enumerate(cases):
            session = f"n{number}"
            self.mark(*lines, session=session)
            self.assertEqual((self.saved(session)["cap_usd"], self.saved(session)["bench_run"]), (0, ""), lines)
            self.assert_refused(self.call("Read", {"file_path": str(self.area / "a.py")}, session,
                                          transcript_path=self.spent(0)), str(lines))

    def test_the_cap(self):
        self.mark(*self.BENCH)
        self.other()
        self.assertIsNone(self.read(1.24))
        self.assertIn("cap is reached", self.reason(self.read(1.25)))
        self.other(1.0)
        self.assertIsNone(self.read(0.2))
        self.assertIn("cap is reached", self.reason(self.use("mcp__ccd_turn__wrap_up", {}, 0.3)))

    def test_what_cannot_be_priced_refuses(self):
        self.mark(*self.BENCH)
        self.assert_refused(self.read())  # no cap file
        self.other(-1)
        self.assert_refused(self.read())
        self.other()
        self.assertIsNone(self.read())
        self.assert_refused(self.call("Read", {"file_path": str(self.area / "a.py")}))  # no transcript

    def test_reads_stay_in_the_area(self):
        self.mark(*self.BENCH)
        self.other()
        area = str(self.area)
        for tool, tool_input in (("Read", {"file_path": str(self.area / "a.py")}),
                                 ("Grep", {"pattern": "x", "path": area, "glob": "*.py"}),
                                 ("Glob", {"pattern": "**/*.py", "path": area})):
            self.assertIsNone(self.use(tool, tool_input), tool_input)
        for tool, tool_input in (("Read", {"file_path": str(self.outside / "a.py")}),
                                 ("Read", {"file_path": area + "-more/a.py"}),
                                 ("Grep", {"pattern": "x"}),
                                 ("Grep", {"pattern": "x", "path": str(self.outside)}),
                                 ("Grep", {"pattern": "x", "path": area, "glob": "../*"}),
                                 ("Glob", {"pattern": "*"}),
                                 ("Glob", {"pattern": "*", "path": "."}),
                                 ("Glob", {"pattern": "../*", "path": area}),
                                 ("Glob", {"pattern": str(self.outside) + "/*", "path": area})):
            self.assertIn("job's folder", self.reason(self.use(tool, tool_input)), tool_input)

    def test_the_first_prompt_alone_makes_a_bench_drafter(self):
        path = self.transcript("\n".join([SENTINEL, f"area: {self.area}", *self.BENCH]))
        self.assert_refused(self.call("Read", {"file_path": str(self.area / "a.py")}, transcript_path=str(path)))


class OtherSessionsTest(Base):
    def test_every_tool_passes_and_nothing_is_written(self):
        path = self.transcript("Fix the bug.", SENTINEL)
        for tool in REFUSED + ("Read", "Edit", "Write"):
            self.assertIsNone(self.call(tool, {"file_path": "/etc/hosts", "command": "rm -r x"},
                                        transcript_path=str(path)), tool)
        self.assertIsNone(self.prompt("Fix the bug."))
        self.assertEqual(list(self.data.iterdir()), [])

    def test_bad_input_gives_no_output(self):
        no_data = self.env()
        del no_data["CLAUDE_PLUGIN_DATA"]
        self.assertIsNone(self.gate("pre-tool", "not json"))
        self.assertIsNone(self.gate("pre-tool", "[]"))
        self.assertIsNone(self.gate("user-prompt", "not json"))
        self.assertIsNone(self.call("Bash", transcript_path=str(self.root / "missing.jsonl")))
        self.assertIsNone(self.gate("pre-tool", {"session_id": "s1", "tool_name": "Bash"}, env=no_data))

    def test_hooks_are_registered_beside_the_others(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual([g["matcher"] for g in hooks["PreToolUse"]],
                         ["Agent", "Read", "Bash", "Edit|Write|MultiEdit|NotebookEdit", "mcp__.*|AskUserQuestion|SendMessage|ScheduleWakeup|CronCreate|RemoteTrigger", "*"])
        for event, kind, group in (("PreToolUse", "pre-tool", hooks["PreToolUse"][-1]),
                                   ("UserPromptSubmit", "user-prompt", hooks["UserPromptSubmit"][0])):
            self.assertEqual(group["hooks"][-1], {"type": "command", "command": "python3", "timeout": 10,
                                                  "args": ["${CLAUDE_PLUGIN_ROOT}/scripts/drafter_gate.py", kind]},
                             event)
        self.assertIn("user-prompt", hooks["UserPromptSubmit"][0]["hooks"][0]["args"])


class ExtraToolsTest(Base):
    def test_research_adds_web_search_and_fetch(self):
        self.mark("activity: compass:research")
        self.assertEqual(self.saved()["tools"], ["WebSearch", "WebFetch"])
        for mode in MODES:
            self.assertIsNone(self.call("WebSearch", mode=mode), mode)
            self.assertIsNone(self.call("WebFetch", mode=mode), mode)
            for query in ("select:WebSearch", "select:WebSearch,WebFetch"):
                self.assertIsNone(self.call("ToolSearch", {"query": query}, mode=mode), f"{query} {mode}")
            for query in ("select:Bash", "select:WebSearch,Bash", "select:", "web search"):
                self.assert_refused(self.call("ToolSearch", {"query": query}, mode=mode), f"{query} {mode}")
            self.assert_refused(self.call("Bash", mode=mode), mode)

    def test_a_project_file_cannot_add_a_tool(self):
        project = self.root / "work" / "project"
        (project / "compass").mkdir(parents=True)
        (project / ".claude").mkdir()
        added = {"activities": {"research": {"tools": ["Bash", "mcp__x__y"]}}}
        (project / "compass" / "persona.json").write_text(json.dumps(added))
        (project / ".claude" / "orchestra.json").write_text(json.dumps(added))
        self.gate("user-prompt", {"session_id": "s1", "prompt": f"{SENTINEL}\nactivity: compass:research\n"},
                  cwd=project)
        self.assertEqual(self.saved()["tools"], ["WebSearch", "WebFetch"])

    def test_wildcard_and_refused_names_are_dropped(self):
        folder = self.root / "persona"
        folder.mkdir()
        tools = ["WebSearch", "*", "mcp__x__*", "Bash", "Agent", "SendMessage", "MultiEdit",
                 "mcp__ccd_session__start_session", "mcp__computer-use__click", 4, "mcp__docs__search"]
        (folder / "persona.json").write_text(json.dumps({"activities": {"a": {"tools": tools}}}))
        with mock.patch.object(personas, "find", lambda pid: folder):
            self.assertEqual(drafter.activity_tools("p:a"), ["WebSearch", "mcp__docs__search"])
            self.assertEqual(drafter.activity_tools("p:none"), [])

    def test_routines_show_lists_them(self):
        (self.data / "settings.json").write_text(json.dumps({"personas.enabled": ["compass"]}))
        out = routines.show("compass:research", self.outside, self.data)
        self.assertIn("  drafter tools  WebSearch, WebFetch", out)


class CommandTest(Base):
    def cli(self, *args, **env):
        base = self.env(ORCHESTRA_MACHINE_DIR=str(self.root / "machine"), **env)
        base["HOME"] = os.environ.get("HOME", str(self.home))  # a python3 shim on PATH may need it
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "orchestra.py"), "--data", str(self.data),
                               "--project", str(self.outside), "drafter", *args],
                              capture_output=True, text=True, timeout=60, env=base)

    def test_status_on_and_off(self):
        ran = self.cli("status")
        self.assertEqual((ran.returncode, ran.stdout), (0, "Drafter gate: on\n"), ran.stderr)
        for env in ({"ORCHESTRA_GATES": "off"}, {"ORCHESTRA": "off"}):
            ran = self.cli("status", **env)
            self.assertEqual(ran.returncode, 1, ran.stderr)
            self.assertTrue(ran.stdout.startswith("Drafter gate: off ("), ran.stdout)
            self.assertIn("Start no Drafter.", ran.stdout)

    def test_status_is_off_without_both_hooks(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        path = self.root / "hooks.json"
        for event in ("PreToolUse", "UserPromptSubmit"):
            path.write_text(json.dumps({"hooks": {k: v for k, v in hooks.items() if k != event}}))
            with mock.patch.object(drafter, "HOOKS", path):
                self.assertEqual(drafter.off_reason(True, environ={}),
                                 "hooks.json does not register the Drafter gate for both events", event)

    def test_status_is_off_when_the_self_test_fails(self):
        silent = self.root / "silent.py"
        silent.write_text("")
        marks_only = self.root / "marks_only.py"
        marks_only.write_text("import os\n"
                              "folder = os.path.join(os.environ['CLAUDE_PLUGIN_DATA'], 'drafters')\n"
                              "os.makedirs(folder, exist_ok=True)\n"
                              "open(os.path.join(folder, 'drafter-self-test.json'), 'w').close()\n")
        for script, reason in ((silent, "the self-test could not mark a session"),
                               (marks_only, "the self-test did not see Bash denied")):
            with mock.patch.object(drafter, "GATE", script):
                self.assertEqual(drafter.off_reason(True, environ={}), reason)

    def test_confirm(self):
        def refused(ran):
            self.assertEqual(ran.returncode, 1, ran.stderr)
            self.assertTrue(ran.stdout.startswith("Not confirmed: "), ran.stdout)
            self.assertIn("Give this Drafter no work.", ran.stdout)

        refused(self.cli("confirm", "--job", "j1"))
        self.mark("job: j1", "activity: compass:research")
        ran = self.cli("confirm", "--job", "j1")
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        for part in ("s1", str(self.area), "WebSearch, WebFetch"):
            self.assertIn(part, ran.stdout)
        refused(self.cli("confirm", "--job", "j1", ORCHESTRA_GATES="off"))
        self.mark("job: j1", session="s2")
        refused(self.cli("confirm", "--job", "j1"))


if __name__ == "__main__":
    unittest.main()
