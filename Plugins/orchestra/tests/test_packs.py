"""The job pack engine (orchestra_core/packs.py): a temporary pack plugin with real little scripts and a fake agent."""

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import signal
import tempfile
import textwrap
import threading
import time
import unittest
import unittest.mock
import uuid
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestra  # noqa: E402
from orchestra_core import ledger, packs  # noqa: E402
from test_ledger import record, write_jsonl  # noqa: E402

PY = sys.executable
PLUGIN = "packtest-plugin"
SCRIPT = textwrap.dedent('''\
    import json, os, sys, time
    mode = sys.argv[1]
    inp = json.load(sys.stdin)
    cfg = inp["input"]
    if cfg.get("record"):
        env = {k: v for k, v in os.environ.items() if k.startswith(("CLAUDE", "ANTHROPIC", "X_", "AG_"))}
        with open(cfg["record"], "a") as fh:
            fh.write(json.dumps({"mode": mode, "stdin": inp, "cwd": os.getcwd(), "env": env}) + "\\n")
    if cfg.get("sleep") == mode:
        time.sleep(cfg.get("sleep_s", 10))
    if mode in cfg.get("fail_modes", []):
        sys.exit(3)
    print(json.dumps(cfg.get("outputs", {}).get(mode, {})))
''')
AGENT_WORKER = "---\nname: worker\ntools: Read, Bash, Edit\nmodel: inherit\nmaxTurns: 7\n---\nDo the work.\n"
AGENT_PINNED = "---\nname: pinned\ntools: Read\nmodel: claude-haiku-5-5\n---\nStay pinned.\n"
FAKE_CLAUDE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, pathlib, sys
    if sys.argv[1:3] == ["auth", "status"]:
        print(json.dumps({"loggedIn": True}))
        sys.exit(0)
    prompt = sys.stdin.read()
    with pathlib.Path(__file__).with_name("calls.jsonl").open("a") as fh:
        fh.write(json.dumps({"args": sys.argv[1:], "prompt": prompt}) + "\\n")
    print(json.dumps({"type": "result", "result": "done", "session_id": "fake-sid", "is_error": False}))
''')
# A fake claude that runs for real: prompt "fail" fails once "hang" runs; "hang" (with a child) never ends; any
# other prompt marks S and E in events.log, and waits for `barrier` agents to have started first.
FAKE_BUSY = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, pathlib, subprocess, sys, time
    here = pathlib.Path(__file__).parent
    if sys.argv[1:3] == ["auth", "status"]:
        print(json.dumps({"loggedIn": True}))
        sys.exit(0)
    prompt = sys.stdin.read()
    if prompt == "fail":
        for _ in range(1000):
            if (here / "hang.pids").exists():
                break
            time.sleep(0.02)
        sys.exit(1)
    if prompt == "hang":
        child = subprocess.Popen(["sleep", "60"])
        (here / "hang.tmp").write_text(f"{os.getpid()} {child.pid}")
        os.replace(here / "hang.tmp", here / "hang.pids")
        time.sleep(60)
    def mark(letter):
        with (here / "events.log").open("a") as fh:
            fh.write(letter + "\\n")
    mark("S")
    want = int((here / "barrier").read_text()) if (here / "barrier").exists() else 0
    for _ in range(1000):
        if (here / "events.log").read_text().count("S") >= want:
            break
        time.sleep(0.02)
    time.sleep(0.1)
    mark("E")
    print(json.dumps({"type": "result", "result": "done", "session_id": "busy-sid", "is_error": False}))
''')
REAL_SIGNIN = packs.check_signed_in


def script(mode: str) -> list[str]:
    return [PY, "{plugin}/scripts/pack.py", mode]


def base_pack() -> dict:
    return {"schema": 1, "agents": ["worker"], "keep_env": ["CLAUDE_KEEP"],
            "allow": ["Bash(echo diff *)", "Edit(/{write_dir}/**)"], "deny": ["Bash(git * --output*)"],
            "steps": [{"id": "prepare", "run": script("prepare")}, {"id": "work", "agents_from": "prepare"},
                      {"id": "check", "run": script("check")}],
            "progress": script("progress"), "finally": script("finally")}


class FakeAgent:
    """The seam: stands in for packs.run_agent. `fail` maps a prompt to how many times it fails first."""

    def __init__(self, fail=None):
        self.calls, self.fail = [], dict(fail or {})

    def __call__(self, cmd, prompt, cwd, env, log_path, timeout):
        self.calls.append({"cmd": cmd, "prompt": prompt, "cwd": cwd, "env": env})
        if self.fail.get(prompt, 0) > 0:
            self.fail[prompt] -= 1
            raise packs.PackError("boom")
        return "ok", f"sid-{prompt}"


class PackCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="orchestra-packs-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.config = self.tmp / "config"
        self.plugin = self.tmp / "plugins" / PLUGIN
        self.data = self.tmp / "data"
        self.work = self.tmp / "write"
        self.read = self.tmp / "read"
        for d in (self.config, self.work, self.read, self.plugin / "scripts", self.plugin / "agents",
                  self.plugin / "packs"):
            d.mkdir(parents=True)
        (self.plugin / "scripts" / "pack.py").write_text(SCRIPT)
        (self.plugin / "agents" / "worker.md").write_text(AGENT_WORKER)
        (self.plugin / "agents" / "pinned.md").write_text(AGENT_PINNED)
        (self.plugin / "persona.json").write_text(json.dumps({"schema": 1, "id": PLUGIN, "jobs": {"job": "packs/job.json"}}))
        self.install(self.plugin, "mk")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
        env.update(CLAUDE_CONFIG_DIR=str(self.config), ORCHESTRA_CLAUDE_BIN="claudebin", HOME=str(self.tmp / "home"))
        (self.tmp / "home").mkdir()
        patcher = unittest.mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        signin = unittest.mock.patch.object(packs, "check_signed_in")  # the sign-in has its own tests
        self.signin = signin.start()
        self.addCleanup(signin.stop)
        self.record = self.tmp / "record.jsonl"

    def install(self, path: Path, marketplace: str, updated: str = "2026-01-01") -> None:
        file = self.config / "plugins" / "installed_plugins.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        current = json.loads(file.read_text()) if file.exists() else {"plugins": {}}
        current["plugins"].setdefault(f"{PLUGIN}@{marketplace}", []).append(
            {"installPath": str(path), "lastUpdated": updated})
        file.write_text(json.dumps(current))

    def write_pack(self, pack: dict) -> None:
        (self.plugin / "packs" / "job.json").write_text(json.dumps(pack))

    def load(self, **over) -> dict:
        self.write_pack({**base_pack(), **over})
        return packs.load_pack(f"{PLUGIN}:job")

    def prepare_out(self, **over) -> dict:
        out = {"write_dir": str(self.work), "read_dirs": [str(self.read)],
               "agents": [{"id": "a1", "agent": "worker", "prompt": "p1"}]}
        return {**out, **over}

    def run_pack(self, pack=None, inp=None, session=None, model=None, agent=None, tmp_root=None,
                 project=None, max_usd=None) -> dict:
        self.write_pack(pack or base_pack())
        inp = {"record": str(self.record), **(inp or {})}
        inp["outputs"] = {"prepare": self.prepare_out(), **inp.get("outputs", {})}
        run_id = "r-" + uuid.uuid4().hex[:6]
        folder = packs.run_dir(self.data, run_id)
        folder.mkdir(parents=True)
        (folder / "input.json").write_text(json.dumps(inp))
        packs._patch(folder, run_id=run_id, status="running", error=None, result=None, agents=[], session=session,
                     model=model, project=str(project) if project else None, max_usd=max_usd,
                     spent_usd=None if max_usd is None else "0")
        packs.Run(self.data, packs._load_state(folder), packs.load_pack(f"{PLUGIN}:job"), agent or FakeAgent(),
                  tmp_root).run()
        return packs._load_state(folder)

    def records(self, mode=None) -> list[dict]:
        rows = [json.loads(line) for line in self.record.read_text().splitlines()] if self.record.exists() else []
        return [r for r in rows if mode is None or r["mode"] == mode]


class TestChecking(PackCase):
    def test_a_good_pack_loads_with_plugin_filled_in(self):
        pack = self.load()
        self.assertEqual(pack["steps"][0]["run"][1], f"{self.plugin}/scripts/pack.py")
        self.assertEqual(pack["plugin"]["data"], self.config / "plugins" / "data" / f"{PLUGIN}-mk")

    def test_unknown_plugin_is_refused(self):
        (self.config / "plugins" / "installed_plugins.json").unlink()
        sibling = packs.PLUGIN_ROOT.parent / PLUGIN
        self.assertFalse(sibling.exists())
        with self.assertRaisesRegex(packs.PackError, "No plugin"):
            self.load()

    def test_newest_installed_entry_wins(self):
        old = self.tmp / "old" / PLUGIN
        shutil.copytree(self.plugin, old)
        self.install(old, "other", updated="2025-01-01")
        self.assertEqual(packs.find_plugin(PLUGIN)["root"], self.plugin)
        self.assertEqual(packs.find_plugin(PLUGIN)["data"].name, f"{PLUGIN}-mk")

    def test_refusals(self):
        bad_rules = ["Bash", "Edit", "Write", "Read", "Grep", "Glob", "Read(//x/**)", "WebFetch", "Bash(git *)", "Bash(git diff *)", "Bash(git blame *)", "Bash(git -C * log *)", "Bash(/usr/bin/git show *)", "Bash(*)", "Bash(git:*)",
                     "Edit(/etc/**)", "Write(/tmp/other/**)", "Edit(/{write_dir}/../x/**)"]
        for rule in bad_rules:
            with self.subTest(rule=rule), self.assertRaises(packs.PackError):
                self.load(allow=[rule])
        for rule in ["Bash(python3 check.py git *)", "Edit(/{write_dir}/**)", "Write({write_dir}/**)"]:
            with self.subTest(ok=rule):
                self.load(allow=[rule])
        steps = base_pack()["steps"]
        cases = {
            "duplicate step ids": [steps[0], {"id": "prepare", "run": script("x")}],
            "agent step before its script": [{"id": "w", "agents_from": "prepare"}, steps[0]],
            "agent step naming an agent step": [steps[0], steps[1], {"id": "w2", "agents_from": "work"}],
            "shell string": [{"id": "prepare", "run": "python3 x.py"}],
            "both run and agents_from": [{"id": "p", "run": script("x"), "agents_from": "p"}],
        }
        for name, bad in cases.items():
            with self.subTest(name), self.assertRaises(packs.PackError):
                self.load(steps=bad)
        with self.assertRaisesRegex(packs.PackError, "earlier script step"):
            self.load(steps=[{"id": "w", "agents_from": "prepare"}, steps[0]])
        with self.assertRaisesRegex(packs.PackError, "used twice"):
            self.load(steps=[steps[0], steps[0]])
        for name, over in {"schema": {"schema": 2}, "key": {"surprise": 1}, "agent": {"agents": ["ghost"]},
                           "timeout": {"timeout_s": 0}, "progress": {"progress": "python3 x"}}.items():
            with self.subTest(name), self.assertRaises(packs.PackError):
                self.load(**over)

    def test_parallel_above_one_is_accepted(self):
        self.assertEqual(self.load(parallel=4)["parallel"], 4)

    def test_pack_file_must_stay_inside_the_plugin(self):
        (self.plugin / "persona.json").write_text(json.dumps({"schema": 1, "jobs": {"job": "../outside.json"}}))
        (self.plugin.parent / "outside.json").write_text(json.dumps(base_pack()))
        with self.assertRaisesRegex(packs.PackError, "outside the plugin"):
            packs.load_pack(f"{PLUGIN}:job")

    def test_bad_names(self):
        for name in ("nocolon", "../x:job", f"{PLUGIN}:../job", f"{PLUGIN}:missing"):
            with self.subTest(name), self.assertRaises(packs.PackError):
                packs.load_pack(name)


class TestFolders(PackCase):
    def fails(self, **out):
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(**out)}})
        self.assertEqual(state["status"], "fail", state)
        return state["error"]

    def test_write_dir_rules(self):
        self.assertIn("config folder", self.fails(write_dir=str(self.config)))
        inside = self.config / "sub"
        inside.mkdir()
        self.assertIn("config folder", self.fails(write_dir=str(inside)))
        self.assertIn("inside the read folder", self.fails(write_dir=str(self.work), read_dirs=[str(self.work)]))
        self.assertIn("not an absolute", self.fails(write_dir="relative/dir"))
        self.assertIn("not an existing", self.fails(write_dir=str(self.tmp / "nope")))
        self.assertIn("home folder", self.fails(write_dir=str(self.tmp / "home")))

    def test_read_dir_rules(self):
        for bad in ("/", str(self.tmp / "home"), str(self.tmp), str(self.config), "rel", str(self.tmp / "nope")):
            with self.subTest(bad):
                state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(read_dirs=[bad])}})
                self.assertEqual(state["status"], "fail")
        self.assertEqual(self.run_pack()["status"], "pass")

    def test_read_dir_inside_an_installed_plugin_in_the_config_folder_is_allowed(self):
        installed = self.config / "plugins" / "cache" / PLUGIN
        (installed / "skills").mkdir(parents=True)
        self.install(installed, "cache")
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(read_dirs=[str(installed / "skills")])}})
        self.assertEqual(state["status"], "pass", state)

    def test_write_dir_only_from_the_first_step(self):
        out = {"check": {"write_dir": str(self.work)}}
        state = self.run_pack(inp={"outputs": out})
        self.assertEqual(state["status"], "fail")
        self.assertIn("only the first step", state["error"])


class TestRuns(PackCase):
    def test_stdin_outputs_and_result(self):
        outputs = {"prepare": self.prepare_out(result={"n": 1}), "check": {"result": {"n": 2}}}
        state = self.run_pack(inp={"input_marker": 5, "outputs": outputs})
        self.assertEqual(state["status"], "pass", state)
        self.assertEqual(state["result"], {"n": 2})
        self.assertEqual(state["agents"][0]["session_id"], "sid-p1")
        check = self.records("check")[0]["stdin"]
        self.assertEqual(check["run_id"], state["run_id"])
        self.assertEqual(check["input"]["input_marker"], 5)
        self.assertEqual(check["steps"]["prepare"]["result"], {"n": 1})
        self.assertEqual(check["items"], [{"step": "work", "id": "a1", "ok": True}])

    def test_progress_and_finally_input(self):
        state = self.run_pack()
        progress = [(r["stdin"]["step"], r["stdin"]["done"], r["stdin"]["total"]) for r in self.records("progress")]
        self.assertEqual(progress, [("prepare", 0, 1), ("work", 0, 1), ("work", 1, 1), ("check", 0, 1)])
        final = self.records("finally")
        self.assertEqual(len(final), 1)
        self.assertEqual((final[0]["stdin"]["status"], final[0]["stdin"]["error"]), ("pass", None))
        self.assertEqual(state["status"], "pass")

    def test_end_empty_stops_early_and_runs_finally(self):
        end = {"end": {"status": "empty", "message": "nothing to do"}}
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(**end)}})
        self.assertEqual((state["status"], state["error"]), ("empty", "nothing to do"))
        self.assertEqual(self.records("check"), [])
        self.assertEqual(self.records("finally")[0]["stdin"]["status"], "empty")

    def test_failing_script_fails_the_run_and_keeps_the_result(self):
        outputs = {"prepare": self.prepare_out(result={"kept": True})}
        state = self.run_pack(inp={"outputs": outputs, "fail_modes": ["check"]})
        self.assertEqual(state["status"], "fail")
        self.assertIn("exited with code 3", state["error"])
        self.assertEqual(state["result"], {"kept": True})
        self.assertEqual(self.records("finally")[0]["stdin"]["status"], "fail")

    def test_failing_progress_and_finally_do_not_change_the_status(self):
        state = self.run_pack(inp={"fail_modes": ["progress", "finally"]})
        self.assertEqual((state["status"], state["error"]), ("pass", None))
        self.assertIn("progress failed", (packs.run_dir(self.data, state["run_id"]) / "logs" / "run.log").read_text())

    def test_unknown_output_key_fails(self):
        state = self.run_pack(inp={"outputs": {"check": {"surprise": 1}}})
        self.assertIn("unknown key", state["error"])

    def test_empty_agent_list_skips_the_step(self):
        agent = FakeAgent()
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=[])}}, agent=agent)
        self.assertEqual((state["status"], agent.calls), ("pass", []))

    def test_agent_retry_then_pass(self):
        agent = FakeAgent({"p1": 1})
        state = self.run_pack(agent=agent)
        self.assertEqual(state["status"], "pass")
        self.assertEqual(len(agent.calls), 2)
        self.assertNotEqual(agent.calls[0]["cmd"][agent.calls[0]["cmd"].index("--session-id") + 1],
                            agent.calls[1]["cmd"][agent.calls[1]["cmd"].index("--session-id") + 1])

    def test_failed_agent_is_tried_twice_and_the_run_goes_on(self):
        agents = [{"id": "a1", "agent": "worker", "prompt": "p1"}, {"id": "a2", "agent": "worker", "prompt": "p2"}]
        agent = FakeAgent({"p1": 5})
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=agents)}}, agent=agent)
        self.assertEqual(state["status"], "pass")
        self.assertEqual([a["ok"] for a in state["agents"]], [False, True])
        self.assertEqual([c["prompt"] for c in agent.calls], ["p1", "p1", "p2"])
        self.assertEqual(self.records("check")[0]["stdin"]["items"][0]["ok"], False)

    def test_required_agent_and_all_failed_fail_the_run(self):
        agents = [{"id": "a1", "agent": "worker", "prompt": "p1", "required": True},
                  {"id": "a2", "agent": "worker", "prompt": "p2"}]
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=agents)}},
                              agent=FakeAgent({"p1": 5}))
        self.assertIn("required agent a1", state["error"])
        agent = FakeAgent({"p1": 5})
        state = self.run_pack(agent=agent)
        self.assertIn("Every agent of step work failed", state["error"])

    def test_agent_not_in_the_pack_fails(self):
        agents = [{"id": "a1", "agent": "pinned", "prompt": "p1"}]
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=agents)}})
        self.assertIn("not in the pack's agents", state["error"])

    def test_then_runs_after_success_only(self):
        agents = [{"id": "a1", "agent": "worker", "prompt": "p1", "then": script("then")},
                  {"id": "a2", "agent": "worker", "prompt": "p2", "then": script("then")}]
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=agents)}},
                              agent=FakeAgent({"p2": 5}))
        self.assertEqual(state["status"], "pass")
        thens = self.records("then")
        self.assertEqual([t["stdin"]["agent"]["id"] for t in thens], ["a1"])

    def test_working_folder_is_empty_outside_a_repository_and_removed(self):
        state = self.run_pack()
        cwds = {r["cwd"] for r in self.records()}
        self.assertEqual(len(cwds), 1)
        cwd = Path(cwds.pop())
        self.assertEqual(cwd.parent, Path(tempfile.gettempdir()).resolve())
        self.assertFalse(cwd.exists())
        self.assertEqual(state["status"], "pass")

    @unittest.skipUnless(shutil.which("git"), "git is needed")
    def test_refuses_inside_a_git_work_tree(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        agent = FakeAgent()
        state = self.run_pack(tmp_root=repo, agent=agent)
        self.assertEqual(state["status"], "fail")
        self.assertIn("git work tree", state["error"])
        self.assertEqual((agent.calls, self.records("prepare")), ([], []))

    def test_timeout_bounds_the_run(self):
        pack = {**base_pack(), "timeout_s": 1}
        state = self.run_pack(pack=pack, inp={"sleep": "prepare"})
        self.assertEqual(state["status"], "fail")
        self.assertIn("time limit", state["error"])

    def test_environment_with_no_session(self):
        os.environ.update(CLAUDE_KEEP="1", CLAUDE_DROP="1", ANTHROPIC_API_KEY="k")
        outputs = {"prepare": self.prepare_out(env={"X_ONE": "1"}, agent_env={"AG_ONE": "2"})}
        agent = FakeAgent()
        state = self.run_pack(inp={"outputs": outputs}, agent=agent)
        self.assertEqual(state["status"], "pass", state)
        self.assertEqual(self.records("prepare")[0]["env"].get("X_ONE"), None)
        env = self.records("check")[0]["env"]
        self.assertEqual(env["CLAUDE_KEEP"], "1")
        self.assertNotIn("CLAUDE_DROP", env)
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("AG_ONE", env)
        self.assertEqual(env["X_ONE"], "1")
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], str(self.config))
        self.assertEqual(env["CLAUDE_PLUGIN_ROOT"], str(self.plugin))
        self.assertEqual(env["CLAUDE_PLUGIN_DATA"], str(self.config / "plugins" / "data" / f"{PLUGIN}-mk"))
        for key in ("CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA", "AG_ONE", "X_ONE", "CLAUDE_KEEP"):
            self.assertIn(key, agent.calls[0]["env"])
        self.assertNotIn("ANTHROPIC_API_KEY", agent.calls[0]["env"])
        for mode in ("progress", "finally"):
            self.assertEqual(self.records(mode)[0]["env"]["CLAUDE_PLUGIN_ROOT"], str(self.plugin))

    def test_environment_with_a_session_keeps_the_callers(self):
        os.environ.update(CLAUDE_DROP="1", ANTHROPIC_API_KEY="k", CLAUDE_PLUGIN_ROOT="/elsewhere")
        state = self.run_pack(session="s-1")
        self.assertEqual(state["status"], "pass")
        env = self.records("check")[0]["env"]
        self.assertEqual((env["CLAUDE_DROP"], env["ANTHROPIC_API_KEY"]), ("1", "k"))
        self.assertEqual(env["CLAUDE_PLUGIN_ROOT"], str(self.plugin))

    def test_five_minute_cache_only_when_the_setting_is_on(self):
        cache = ("CLAUDE_CODE_PROMPT_CACHE_TTL", "CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL")
        agent = FakeAgent()
        self.run_pack(agent=agent)
        for key in cache:
            self.assertNotIn(key, agent.calls[0]["env"])
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "settings.json").write_text(json.dumps({"playbook.cache_5m": True}))
        agent = FakeAgent()
        self.run_pack(agent=agent)
        for key in cache:
            self.assertEqual(agent.calls[0]["env"][key], "5m")
        for key in cache:  # scripts are not model calls: they do not get it
            self.assertNotIn(key, self.records("check")[-1]["env"])

    def test_five_minute_cache_from_the_projects_settings(self):
        project = self.tmp / "proj"
        (project / ".claude").mkdir(parents=True)
        (project / ".claude" / "orchestra.json").write_text(json.dumps({"playbook.cache_5m": True}))
        agent = FakeAgent()
        self.run_pack(agent=agent, project=project)
        for key in ("CLAUDE_CODE_PROMPT_CACHE_TTL", "CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL"):
            self.assertEqual(agent.calls[0]["env"][key], "5m")

    def test_every_agent_command_is_strict_about_mcp(self):
        agent = FakeAgent()
        self.run_pack(agent=agent)
        self.assertTrue(agent.calls)
        for call in agent.calls:
            self.assertEqual(call["cmd"][1], "-p")
            self.assertIn("--strict-mcp-config", call["cmd"])

    def test_exact_agent_command_line(self):
        agent = FakeAgent()
        self.run_pack(model="caller-model", agent=agent)
        cmd = agent.calls[0]["cmd"]
        sid = cmd[cmd.index("--session-id") + 1]
        uuid.UUID(sid)
        defn = {"description": "Orchestra job pack agent (worker)", "prompt": "Do the work.",
                "tools": ["Read", "Bash", "Edit"], "maxTurns": 7, "model": "caller-model"}
        self.assertEqual(cmd, [
            "claudebin", "-p", "--agents", json.dumps({"worker": defn}), "--agent", "worker", "--session-id", sid,
            "--permission-mode", "dontAsk", "--tools", "Read,Bash,Edit",
            "--allowedTools", "Bash(echo diff *)", f"Edit(/{self.work}/**)",
            "--disallowedTools", "Bash(git * --output*)",
            "--add-dir", str(self.read), "--add-dir", str(self.work),
            "--strict-mcp-config", "--setting-sources", "", "--output-format", "json",
            "--model", "caller-model"])
        self.assertEqual(agent.calls[0]["prompt"], "p1")
        self.assertEqual(Path(agent.calls[0]["cwd"]).parent, Path(tempfile.gettempdir()).resolve())

    def test_allowed_tools_only_for_tools_the_agent_has(self):
        agents = [{"id": "a1", "agent": "pinned", "prompt": "p1"}]
        pack = {**base_pack(), "agents": ["pinned"]}
        agent = FakeAgent()
        state = self.run_pack(pack=pack, inp={"outputs": {"prepare": self.prepare_out(agents=agents)}}, agent=agent)
        self.assertEqual(state["status"], "pass", state)
        self.assertNotIn("--allowedTools", agent.calls[0]["cmd"])

    def test_model_order(self):
        def model_of(entry, pack_over=None, model=None):
            agent = FakeAgent()
            pack = {**base_pack(), **(pack_over or {})}
            self.run_pack(pack=pack, model=model, agent=agent,
                          inp={"outputs": {"prepare": self.prepare_out(agents=[entry])}})
            cmd = agent.calls[0]["cmd"]
            return cmd[cmd.index("--model") + 1] if "--model" in cmd else None
        worker = {"id": "a1", "agent": "worker", "prompt": "p1"}
        both = {"agents": ["worker", "pinned"]}
        self.assertEqual(model_of({**worker, "model": "m-item"}, model="caller"), "m-item")
        self.assertEqual(model_of({**worker, "agent": "pinned"}, both, "caller"), "claude-haiku-5-5")
        self.assertEqual(model_of({**worker, "model": "inherit", "agent": "pinned"}, both), "claude-haiku-5-5")
        self.assertEqual(model_of(worker, model="caller"), "caller")
        self.assertEqual(model_of(worker, {"default_model": "dflt"}), "dflt")
        self.assertIsNone(model_of(worker))


class TestCommands(PackCase):
    def setUp(self):
        super().setUp()
        self.claude = self.tmp / "bin" / "claude-fake"
        self.claude.parent.mkdir()
        self.claude.write_text(FAKE_CLAUDE)
        self.claude.chmod(self.claude.stat().st_mode | stat.S_IEXEC)
        os.environ["ORCHESTRA_CLAUDE_BIN"] = str(self.claude)

    def call(self, *argv) -> tuple[int, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.tmp), *argv])
        return code, json.loads(out.getvalue())

    def input_file(self) -> Path:
        path = self.tmp / "in.json"
        path.write_text(json.dumps({"record": str(self.record), "outputs": {"prepare": self.prepare_out()}}))
        return path

    def test_start_and_wait_end_to_end(self):
        self.write_pack(base_pack())
        code, started = self.call("pack-start", "--pack", f"{PLUGIN}:job", "--input", str(self.input_file()),
                                  "--model", "caller-model")
        self.assertEqual((code, list(started)), (0, ["run_id"]))
        code, result = self.call("pack-wait", "--run", started["run_id"], "--wait", "60")
        self.assertEqual(code, 0)
        unknown = result["cost_unknown"]  # the fake leaves no transcript: the attempt's session is unknown
        self.assertEqual(len(unknown), 1)
        self.assertEqual(result, {"run_id": started["run_id"], "status": "pass", "result": None, "error": None,
                                  "agents": [{"id": "a1", "ok": True, "session_id": "fake-sid"}],
                                  "max_usd": None, "spent_usd": None,
                                  "cost_usd": None, "cost_estimated_usd": 0.0, "cost_unknown": unknown,
                                  "cost_missing": 1, "cost_note": result["cost_note"]})
        self.assertIn(unknown[0], result["cost_note"])
        calls = [json.loads(line) for line in (self.claude.parent / "calls.jsonl").read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["prompt"], "p1")
        self.assertIn("dontAsk", calls[0]["args"])
        self.assertEqual(calls[0]["args"][calls[0]["args"].index("--model") + 1], "caller-model")
        folder = self.data / "runs" / started["run_id"]
        self.assertTrue((folder / "state.json").is_file())
        self.assertTrue((folder / "logs").is_dir())

    def test_pack_error_prints_error_and_exits_non_zero(self):
        self.write_pack({**base_pack(), "allow": ["Bash"]})
        code, out = self.call("pack-start", "--pack", f"{PLUGIN}:job", "--input", str(self.input_file()))
        self.assertEqual(code, 1)
        self.assertIn("every use of Bash", out["error"])
        code, out = self.call("pack-wait", "--run", "no-such-run")
        self.assertEqual(code, 1)
        self.assertIn("No run", out["error"])

    def test_refuses_when_orchestra_is_off(self):
        self.write_pack(base_pack())
        os.environ["ORCHESTRA"] = "off"
        code, out = self.call("pack-start", "--pack", f"{PLUGIN}:job", "--input", str(self.input_file()))
        self.assertEqual(code, 1)
        self.assertIn("Orchestra is off", out["error"])
        self.assertFalse((self.data / "runs").exists())


def gone(pid: int, within: float = 5.0) -> bool:
    """Whether the process is gone (polled: a killed process may take a moment to be reaped)."""
    end = time.monotonic() + within
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.02)
    return False


def hang_pids(folder: Path, within: float = 20.0) -> list[int]:
    end = time.monotonic() + within
    file = folder / "hang.pids"
    while time.monotonic() < end:
        if file.exists():
            return [int(p) for p in file.read_text().split()]
        time.sleep(0.02)
    raise AssertionError("the hanging agent never started")


class GateAgent:
    """A thread-safe fake agent: `a1` does not finish until `a2`'s `then` has run (so a2 finishes first)."""

    def __init__(self, record_path: Path):
        self.record_path, self.lock, self.running, self.peak = record_path, threading.Lock(), 0, 0
        self.a1_started = threading.Event()  # so the two always overlap, however quick a2 is

    def __call__(self, cmd, prompt, cwd, env, log_path, timeout):
        with self.lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
        try:
            if prompt != "p1":
                self.a1_started.wait(20)
            if prompt == "p1":
                self.a1_started.set()
                end = time.monotonic() + 20
                while time.monotonic() < end:
                    if self.record_path.exists() and '"mode": "then"' in self.record_path.read_text():
                        break
                    time.sleep(0.01)
            return "ok", f"sid-{prompt}"
        finally:
            with self.lock:
                self.running -= 1


def entries(*prompts, **over) -> list[dict]:
    return [{"id": f"a{i}", "agent": "worker", "prompt": p, **over} for i, p in enumerate(prompts, 1)]


class BusyCase(PackCase):
    """Real agent processes: the fake claude of FAKE_BUSY."""

    def setUp(self):
        super().setUp()
        self.claude = self.tmp / "bin" / "claude-busy"
        self.claude.parent.mkdir()
        self.claude.write_text(FAKE_BUSY)
        self.claude.chmod(self.claude.stat().st_mode | stat.S_IEXEC)
        os.environ["ORCHESTRA_CLAUDE_BIN"] = str(self.claude)
        self.bin = self.claude.parent

    def run_busy(self, prompts, parallel, **inp) -> dict:
        out = self.prepare_out(agents=entries(*prompts, **inp.pop("entry", {})))
        return self.run_pack({**base_pack(), "parallel": parallel},
                             inp={"outputs": {"prepare": out}, **inp}, agent=packs.run_agent)


class TestParallel(BusyCase):
    def test_at_most_parallel_agents_run_at_once(self):
        (self.bin / "barrier").write_text("2")  # an agent waits until two have started: serial runs would hang
        state = self.run_busy(["p1", "p2", "p3", "p4"], 2)
        self.assertEqual(state["status"], "pass", state)
        peak = running = 0
        for letter in (self.bin / "events.log").read_text().split():
            running += 1 if letter == "S" else -1
            peak = max(peak, running)
        self.assertEqual(peak, 2)

    def test_parallel_one_runs_one_at_a_time(self):
        state = self.run_busy(["p1", "p2", "p3"], 1)
        self.assertEqual(state["status"], "pass", state)
        self.assertEqual((self.bin / "events.log").read_text().split(), ["S", "E"] * 3)

    def test_items_and_agents_keep_the_listed_order(self):
        agent = GateAgent(self.record)  # a2 finishes first
        out = self.prepare_out(agents=entries("p1", "p2", then=script("then")))
        state = self.run_pack({**base_pack(), "parallel": 2}, inp={"outputs": {"prepare": out}}, agent=agent)
        self.assertEqual(state["status"], "pass", state)
        self.assertEqual(agent.peak, 2)
        self.assertEqual([a["id"] for a in state["agents"]], ["a1", "a2"])
        thens = self.records("then")
        self.assertEqual([t["stdin"]["agent"]["id"] for t in thens], ["a2", "a1"])  # as they finished
        self.assertEqual([i["id"] for i in thens[0]["stdin"]["items"]], ["a2"])
        self.assertEqual([i["id"] for i in thens[1]["stdin"]["items"]], ["a1", "a2"])
        self.assertEqual([i["id"] for i in self.records("check")[0]["stdin"]["items"]], ["a1", "a2"])

    def test_entry_ids_must_be_unique_within_a_step(self):
        out = self.prepare_out(agents=[{"id": "a1", "agent": "worker", "prompt": "p1"},
                                       {"id": "a1", "agent": "worker", "prompt": "p2"}])
        agent = FakeAgent()
        state = self.run_pack(inp={"outputs": {"prepare": out}}, agent=agent)
        self.assertEqual(state["status"], "fail")
        self.assertIn("twice", state["error"])
        self.assertEqual(agent.calls, [])

    def test_a_required_agent_failing_stops_the_agents_still_running(self):
        state = self.run_busy(["fail", "hang"], 2, entry={"required": True})
        self.assertEqual(state["status"], "fail")
        self.assertIn("required agent a1", state["error"])
        for pid in hang_pids(self.bin):  # the agent and the child it started
            self.assertTrue(gone(pid), f"process {pid} was left behind")
        self.assertEqual(len(self.records("finally")), 1)

    def test_a_failing_then_stops_the_agents_still_running(self):
        out = self.prepare_out(agents=[{"id": "a1", "agent": "worker", "prompt": "p1", "then": script("then")},
                                       {"id": "a2", "agent": "worker", "prompt": "hang"}])
        state = self.run_pack({**base_pack(), "parallel": 2},
                              inp={"outputs": {"prepare": out}, "fail_modes": ["then"]}, agent=packs.run_agent)
        self.assertEqual(state["status"], "fail")
        self.assertIn("then-a1", state["error"])
        for pid in hang_pids(self.bin):
            self.assertTrue(gone(pid), f"process {pid} was left behind")

    def test_the_time_limit_stops_the_agents_still_running(self):
        out = self.prepare_out(agents=entries("hang"))
        state = self.run_pack({**base_pack(), "timeout_s": 2}, inp={"outputs": {"prepare": out}},
                              agent=packs.run_agent)
        self.assertEqual(state["status"], "fail")
        for pid in hang_pids(self.bin):
            self.assertTrue(gone(pid), f"process {pid} was left behind")


class TestSignIn(PackCase):
    def test_checked_once_before_the_first_agent_step(self):
        out = self.prepare_out(agents=entries("p1", "p2"))
        state = self.run_pack(inp={"outputs": {"prepare": out}})
        self.assertEqual(state["status"], "pass", state)
        self.assertEqual(self.signin.call_count, 1)
        self.assertEqual(self.signin.call_args.args[0], "claudebin")

    def test_checked_with_the_cleaned_environment(self):
        os.environ["CLAUDE_DROP"] = "1"
        os.environ["CLAUDE_KEEP"] = "1"
        self.run_pack()
        env = self.signin.call_args.args[1]
        self.assertNotIn("CLAUDE_DROP", env)
        self.assertEqual(env["CLAUDE_KEEP"], "1")

    def test_not_checked_with_a_session(self):
        state = self.run_pack(session="s1", model="m")
        self.assertEqual(state["status"], "pass", state)
        self.signin.assert_not_called()

    def test_not_checked_when_the_steps_end_before_any_agent(self):
        end = {"end": {"status": "empty", "message": "nothing"}}
        self.run_pack(inp={"outputs": {"prepare": self.prepare_out(**end)}})
        self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=[])}})
        self.signin.assert_not_called()

    def test_not_signed_in_fails_the_run_before_any_agent(self):
        self.signin.side_effect = packs.PackError("Claude Code is not signed in. Run `claude auth login`.")
        agent = FakeAgent()
        state = self.run_pack(agent=agent)
        self.assertEqual(state["status"], "fail")
        self.assertIn("claude auth login", state["error"])
        self.assertEqual(agent.calls, [])
        self.assertEqual(self.records("finally")[0]["stdin"]["status"], "fail")

    def claude(self, body: str) -> str:
        path = self.tmp / "bin" / "claude-auth"
        path.parent.mkdir(exist_ok=True)
        path.write_text("#!/usr/bin/env python3\nimport sys\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return str(path)

    def test_the_real_check(self):
        signed_in = self.claude("assert sys.argv[1:] == ['auth', 'status']\nprint('{\"loggedIn\": true}')\n")
        REAL_SIGNIN(signed_in, dict(os.environ), self.tmp)
        for body in ("print('{\"loggedIn\": false}')\n", "print('not json')\n", "print('[]')\n",
                     "sys.exit(1)\n"):
            with self.assertRaises(packs.PackError) as ctx:
                REAL_SIGNIN(self.claude(body), dict(os.environ), self.tmp)
            self.assertIn("claude auth login", str(ctx.exception))
        with self.assertRaises(packs.PackError):
            REAL_SIGNIN(str(self.tmp / "no-such-claude"), dict(os.environ), self.tmp)


class TestCost(PackCase):
    def transcript(self, session: str, *records, subagents=()):
        folder = self.config / "projects" / "proj"
        write_jsonl(folder / f"{session}.jsonl", records)
        for n, rec in enumerate(subagents):
            write_jsonl(folder / session / "subagents" / f"agent-{n}.jsonl", [rec])

    def priced_agent(self, fail=None):
        """Writes a transcript for the session id it is given, as Claude Code would; a prompt in `fail` fails
        that many times first."""
        fail = dict(fail or {})

        def agent(cmd, prompt, cwd, env, log_path, timeout):
            session = cmd[cmd.index("--session-id") + 1]
            self.transcript(session, record(msg_id="m1", inp=1_000_000),
                            subagents=[record(msg_id="s1", inp=1_000_000)])
            if fail.get(prompt, 0) > 0:
                fail[prompt] -= 1
                raise packs.PackError("boom")
            return "ok", "reported-by-claude"
        return agent

    def two(self) -> dict:
        return {"outputs": {"prepare": self.prepare_out(agents=entries("p1", "p2"))}}

    def test_every_attempt_and_its_subagents_are_priced(self):
        state = self.run_pack(agent=self.priced_agent({"p1": 1}))
        self.assertEqual(state["status"], "pass", state)
        result = packs.result_object(state)
        self.assertEqual(result["cost_usd"], 16.0)  # two attempts, each its own call and a subagent's: $4 each
        self.assertEqual(result["cost_missing"], 0)
        self.assertEqual(len(state["sessions"]), 2)

    def test_a_failed_agent_is_still_priced(self):
        state = self.run_pack(inp=self.two(), agent=self.priced_agent({"p1": 2}))
        self.assertEqual(state["status"], "pass", state)
        self.assertEqual([a["ok"] for a in state["agents"]], [False, True])
        self.assertEqual(packs.result_object(state)["cost_usd"], 24.0)  # p1 twice, p2 once

    def test_null_when_nothing_could_be_priced(self):
        state = self.run_pack()  # the fake agent leaves no transcript
        result = packs.result_object(state)
        self.assertIsNone(result["cost_usd"])
        self.assertEqual(result["cost_missing"], 1)

    def test_missing_sessions_are_counted_beside_the_priced_ones(self):
        priced = self.priced_agent()
        state = self.run_pack(inp=self.two(), agent=lambda *a: priced(*a) if a[1] == "p1" else ("ok", "x"))
        result = packs.result_object(state)
        self.assertEqual((result["cost_usd"], result["cost_missing"]), (8.0, 1))

    def test_no_agents_no_cost(self):
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=[])}})
        result = packs.result_object(state)
        self.assertEqual((result["cost_usd"], result["cost_missing"]), (None, 0))
        self.assertIn("no agent", result["cost_note"])  # null is never silent

    def test_a_model_with_no_price_is_an_estimate_and_marked(self):
        def agent(cmd, prompt, cwd, env, log_path, timeout):
            self.transcript(cmd[cmd.index("--session-id") + 1], record(model="claude-nimbus-9", inp=1_000_000))
            return "ok", "x"
        state = self.run_pack(agent=agent)
        result = packs.result_object(state)
        dearest = float(ledger.dearest_rates(ledger.load_rates())["input"])
        self.assertEqual((result["cost_usd"], result["cost_estimated_usd"]), (dearest, dearest))
        self.assertEqual((result["cost_unknown"], result["cost_missing"]), ([], 0))
        self.assertIn("estimate", result["cost_note"])
        self.assertEqual(state["cost_usd"], dearest)  # recorded in the run state too
        self.assertEqual(state["cost_estimated_usd"], dearest)

    def test_an_unreadable_session_is_named_and_the_figure_is_not_zero_without_a_note(self):
        state = self.run_pack()  # the fake agent leaves no transcript
        result = packs.result_object(state)
        session = state["sessions"][0]["session"]
        self.assertEqual(result["cost_unknown"], [session])
        self.assertIn(session, result["cost_note"])
        self.assertEqual(state["cost_unknown"], [session])

    # ---- the dollar cap

    def test_no_cap_means_no_flag_and_no_check(self):
        agent = FakeAgent()
        state = self.run_pack(inp=self.two(), agent=agent)
        self.assertEqual(state["status"], "pass", state)
        self.assertEqual(len(agent.calls), 2)  # an unknown cost does not stop a run with no cap
        for call in agent.calls:
            self.assertNotIn("--max-budget-usd", call["cmd"])
        self.assertNotIn("budget", packs.result_object(state)["error"] or "")

    def test_at_or_above_the_cap_no_agent_starts_and_the_run_ends_stopped(self):
        started = []
        priced = self.priced_agent()

        def agent(cmd, prompt, cwd, env, log_path, timeout):
            started.append(prompt)
            return priced(cmd, prompt, cwd, env, log_path, timeout)
        state = self.run_pack(inp={"outputs": {"prepare": self.prepare_out(agents=entries("p1", "p2", "p3"))}},
                              agent=agent, max_usd="10")
        self.assertEqual(started, ["p1", "p2"])  # $8 after p1 is under $10; $16 after p2 is over: p3 never starts
        self.assertEqual(state["status"], "stopped")
        self.assertTrue(state["error"].startswith("budget:"), state["error"])
        self.assertEqual(Decimal(state["spent_usd"]), Decimal(16))
        self.assertEqual([r["stdin"]["status"] for r in self.records("finally")], ["stopped"])  # finally still ran
        result = packs.result_object(state)
        self.assertEqual((result["status"], result["result"]), ("stopped", "stopped (budget)"))
        self.assertEqual((result["cost_usd"], result["max_usd"]), (16.0, "10"))

    def test_a_cap_not_reached_lets_the_run_pass(self):
        state = self.run_pack(agent=self.priced_agent(), max_usd="100")
        self.assertEqual(state["status"], "pass", state)
        result = packs.result_object(state)
        self.assertIsNone(result["result"])
        self.assertEqual(result["cost_usd"], 8.0)

    def test_an_unknown_cost_stops_a_capped_run_and_names_the_session(self):
        agent = FakeAgent()  # leaves no transcript
        state = self.run_pack(inp=self.two(), agent=agent, max_usd="50")
        self.assertEqual(len(agent.calls), 1)  # the second agent never starts
        self.assertEqual(state["status"], "stopped")
        self.assertTrue(state["error"].startswith("budget:"))
        self.assertIn("unknown", state["error"])
        self.assertIn(state["sessions"][0]["session"], state["error"])
        self.assertEqual(packs.result_object(state)["result"], "stopped (budget)")

    def test_a_cost_unknown_before_any_agent_cannot_exist_so_the_first_agent_starts(self):
        agent = FakeAgent()
        self.run_pack(agent=agent, max_usd="50")
        self.assertEqual(len(agent.calls), 1)

    def test_each_agent_gets_what_is_left_divided_by_the_agents_running_at_once(self):
        cmds = []
        priced = self.priced_agent()

        def agent(cmd, prompt, cwd, env, log_path, timeout):
            cmds.append(cmd)
            return priced(cmd, prompt, cwd, env, log_path, timeout)

        def flag(cmd):
            return cmd[cmd.index("--max-budget-usd") + 1]
        self.run_pack(inp=self.two(), agent=agent, max_usd="20")  # one at a time: $20, then $12 left
        self.assertEqual([flag(c) for c in cmds], ["20.0000", "12.0000"])
        cmds.clear()
        # Both agents are running before either ends: else the first may be priced before the second's share is worked
        # out, and the second then rightly gets a share of what is left.
        both = threading.Barrier(2, timeout=30)

        def together(*args):
            both.wait()
            return agent(*args)
        self.run_pack(pack={**base_pack(), "parallel": 2}, inp=self.two(), agent=together, max_usd="20")
        self.assertEqual([flag(c) for c in cmds], ["10.0000", "10.0000"])  # two at once share the $20

    def test_agent_command_adds_the_flag_only_with_a_budget(self):
        pack = self.load()
        spec = packs.agent_spec(pack["plugin"]["root"], "worker")
        args = (spec, pack, [], None, "sid", None, "claude")
        self.assertNotIn("--max-budget-usd", packs.agent_command(*args))
        cmd = packs.agent_command(*args, "2.5000")
        self.assertEqual(cmd[cmd.index("--max-budget-usd") + 1], "2.5000")


class TestCap(PackCase):
    def test_pack_key_must_be_a_number_above_zero(self):
        self.assertEqual(self.load(max_usd=5)["max_usd"], 5)
        self.assertEqual(self.load(max_usd=0.5)["max_usd"], 0.5)
        self.assertIsNone(self.load()["max_usd"])
        for bad in (0, -1, "5", True, [1]):
            with self.subTest(bad=bad), self.assertRaisesRegex(packs.PackError, "max_usd must be a number above zero"):
                self.load(max_usd=bad)

    def cap(self, pack_cap=None, given=None, **settings):
        values = {"playbook.max_usd": 0, "gates.budget.mode": "warn", "gates.budget.cap_usd": 0, **settings}
        with unittest.mock.patch("orchestra_core.settings.load", return_value={"values": values}):
            return packs.run_cap(self.data, pack_cap, given, None)

    def test_precedence_flag_pack_playbook_gate(self):
        both = {"playbook.max_usd": 3, "gates.budget.mode": "enforce", "gates.budget.cap_usd": 2}
        self.assertEqual(self.cap(5, "7", **both), "7")  # --max-usd
        self.assertEqual(self.cap(5, None, **both), "3")  # the user's lower limit beats the pack's key
        self.assertEqual(self.cap(1, None, **both), "1")  # a lower pack key beats the user's
        self.assertEqual(self.cap(None, None, **both), "3")  # playbook.max_usd
        self.assertEqual(self.cap(None, None, **{**both, "playbook.max_usd": 0}), "2")  # the gate's cap
        self.assertEqual(self.cap(None, None, **{**both, "gates.budget.mode": "ask", "playbook.max_usd": 0}), "2")

    def test_the_gates_cap_applies_only_in_ask_and_enforce(self):
        self.assertIsNone(self.cap(None, None, **{"gates.budget.cap_usd": 2}))  # warn
        self.assertIsNone(self.cap(None, None, **{"gates.budget.cap_usd": 2, "gates.budget.mode": "off"}))

    def test_nothing_set_is_no_cap(self):
        self.assertIsNone(self.cap())
        self.assertIsNone(self.cap(None, "0"))

    def test_start_keeps_the_cap_in_the_state(self):
        self.write_pack({**base_pack(), "max_usd": 4})
        inp = self.tmp / "in.json"
        inp.write_text("{}")
        with unittest.mock.patch.object(packs.subprocess, "Popen") as popen:
            popen.return_value.pid = 1
            first = packs.start(self.data, f"{PLUGIN}:job", inp, None, None)
            second = packs.start(self.data, f"{PLUGIN}:job", inp, None, None, max_usd="9")
        state = packs._load_state(packs.run_dir(self.data, first))
        self.assertEqual((state["max_usd"], state["spent_usd"]), ("4", "0"))
        self.assertEqual(packs._load_state(packs.run_dir(self.data, second))["max_usd"], "9")

    def test_the_command_line_takes_max_usd(self):
        self.write_pack(base_pack())
        inp = self.tmp / "in.json"
        inp.write_text("{}")
        out = io.StringIO()
        with unittest.mock.patch.object(packs.subprocess, "Popen") as popen, contextlib.redirect_stdout(out):
            popen.return_value.pid = 1
            code = orchestra.main(["--data", str(self.data), "--project", str(self.tmp), "pack-start", "--pack",
                                   f"{PLUGIN}:job", "--input", str(inp), "--max-usd", "2.5"])
        self.assertEqual(code, 0, out.getvalue())
        run_id = json.loads(out.getvalue())["run_id"]
        self.assertEqual(packs._load_state(packs.run_dir(self.data, run_id))["max_usd"], "2.5")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.tmp), "pack-start", "--pack",
                                   f"{PLUGIN}:job", "--input", str(inp), "--max-usd", "-1"])
        self.assertEqual(code, 1)
        self.assertIn("--max-usd", json.loads(out.getvalue())["error"])


class TestStop(BusyCase):
    def pid(self, run_id: str) -> int:
        return json.loads((self.data / "runs" / run_id / "state.json").read_text())["pid"]

    def call(self, *argv) -> tuple[int, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = orchestra.main(["--data", str(self.data), "--project", str(self.tmp), *argv])
        return code, json.loads(out.getvalue())

    def start(self, **inp) -> str:
        self.write_pack(base_pack())
        path = self.tmp / "in.json"
        out = self.prepare_out(agents=entries("hang"))
        path.write_text(json.dumps({"record": str(self.record), "outputs": {"prepare": out}, **inp}))
        code, started = self.call("pack-start", "--pack", f"{PLUGIN}:job", "--input", str(path))
        self.assertEqual(code, 0, started)
        return started["run_id"]

    def test_stop_kills_the_agents_and_runs_finally_once_with_stopped(self):
        run_id = self.start()
        pids = hang_pids(self.bin)
        code, result = self.call("pack-stop", "--run", run_id, "--wait", "60")
        self.assertEqual(code, 0, result)
        self.assertEqual((result["run_id"], result["status"]), (run_id, "stopped"))
        for key in ("result", "error", "agents", "cost_usd", "cost_missing"):
            self.assertIn(key, result)
        for pid in pids:
            self.assertTrue(gone(pid), f"process {pid} was left behind")
        final = self.records("finally")
        self.assertEqual([f["stdin"]["status"] for f in final], ["stopped"])
        self.assertEqual(self.records("check"), [])
        again_code, again = self.call("pack-stop", "--run", run_id)  # over: only its result
        self.assertEqual((again_code, again), (0, result))
        self.assertEqual(self.call("pack-wait", "--run", run_id)[1], result)

    def test_stop_kills_a_running_script_step(self):
        run_id = self.start(sleep="prepare", sleep_s=60)
        deadline = time.monotonic() + 20
        while not self.records("prepare") and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(self.records("prepare"))
        code, result = self.call("pack-stop", "--run", run_id, "--wait", "60")
        self.assertEqual((code, result["status"]), (0, "stopped"))
        self.assertEqual([f["stdin"]["status"] for f in self.records("finally")], ["stopped"])

    def test_a_stop_during_finally_lets_finally_finish(self):
        run_id = self.start(sleep="finally", sleep_s=4)
        pid = self.pid(run_id)
        hang_pids(self.bin)  # the run is past its start-up (its SIGTERM handler is set) and in its agent
        stopper = threading.Thread(target=self.call, args=("pack-stop", "--run", run_id, "--wait", "60"))
        stopper.start()
        deadline = time.monotonic() + 30
        while not self.records("finally") and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(self.records("finally"))
        self.assertTrue(packs.is_pack_run(pid, run_id), "the run ended before the second stop")
        os.kill(pid, signal.SIGTERM)  # the run's own process, now in finally
        stopper.join()
        code, result = self.call("pack-wait", "--run", run_id, "--wait", "60")
        self.assertEqual(result["status"], "stopped")
        self.assertNotIn("finally failed", (self.data / "runs" / run_id / "logs" / "run.log").read_text())
        self.assertEqual(len(self.records("finally")), 1)

    def test_a_run_whose_process_is_gone_becomes_fail(self):
        dead = subprocess.Popen([PY, "-c", "pass"])
        dead.wait()
        folder = packs.run_dir(self.data, "r-gone")
        folder.mkdir(parents=True)
        packs._patch(folder, run_id="r-gone", status="running", error=None, result=None, agents=[], pid=dead.pid)
        result = packs.stop(self.data, "r-gone", 5)
        self.assertEqual(result["status"], "fail")
        self.assertIn("process stopped", result["error"])

    def test_unknown_run_is_an_error(self):
        code, out = self.call("pack-stop", "--run", "no-such-run")
        self.assertEqual(code, 1)
        self.assertIn("No run", out["error"])

    def test_only_the_runs_own_pack_run_process_is_signalled(self):
        other = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
        self.addCleanup(other.kill)
        folder = packs.run_dir(self.data, "r-reused")
        folder.mkdir(parents=True)
        packs._patch(folder, run_id="r-reused", status="running", error=None, result=None, agents=[], pid=other.pid)
        result = packs.stop(self.data, "r-reused", 0.3)  # a reused process id: not signalled
        self.assertEqual(result["status"], "running")
        self.assertIsNone(other.poll())
        mine = subprocess.Popen([PY, "-c", "import time; time.sleep(60)", "pack-run", "--run", "r-reused"])
        self.addCleanup(mine.kill)
        self.assertTrue(packs.is_pack_run(mine.pid, "r-reused"))
        self.assertFalse(packs.is_pack_run(mine.pid, "r-other"))
        self.assertFalse(packs.is_pack_run(other.pid, "r-reused"))
        self.assertFalse(packs.is_pack_run(os.getpid(), "r-reused"))


class TestEngineJson(PackCase):
    def data_folder(self) -> Path:
        folder = self.config / "plugins" / "data" / "orchestra-test"
        folder.mkdir(parents=True)
        return folder

    def test_written_atomically_with_mode_0600(self):
        data = self.data_folder()
        target = packs.write_engine_json(data)
        self.assertEqual(target, self.config / "hub" / "engine.json")
        self.assertEqual(json.loads(target.read_text()),
                         {"schema": 1, "script": str(packs.SCRIPTS_DIR / "orchestra.py"), "data": str(data)})
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        self.assertEqual([p.name for p in target.parent.iterdir()], ["engine.json"])  # no temporary file left
        packs.write_engine_json(data)  # again: replaced
        self.assertEqual([p.name for p in target.parent.iterdir()], ["engine.json"])

    def test_nothing_is_written_for_a_test_data_folder(self):
        self.assertIsNone(packs.write_engine_json(self.data))
        self.assertFalse((self.config / "hub").exists())
        self.assertFalse((self.tmp / "hub").exists())

    def test_the_hub_folder_may_come_from_the_environment(self):
        os.environ["CLAUDE_HUB_DIR"] = str(self.tmp / "elsewhere")
        target = packs.write_engine_json(self.data)
        self.assertEqual(target, self.tmp / "elsewhere" / "engine.json")

    def test_never_raises(self):
        (self.config / "hub").write_text("a file, not a folder")
        self.assertIsNone(packs.write_engine_json(self.data_folder()))

    def test_the_session_start_hook_writes_it(self):
        data = self.data_folder()
        env = {**os.environ, "CLAUDE_PLUGIN_DATA": str(data)}
        r = subprocess.run([PY, str(ROOT / "scripts" / "hook.py"), "session-start"], input='{"session_id": "s1"}',
                           capture_output=True, text=True, env=env, cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        engine = json.loads((self.config / "hub" / "engine.json").read_text())
        self.assertEqual(engine["data"], str(data))
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertIn("session-start", hooks["SessionStart"][0]["hooks"][0]["args"])


if __name__ == "__main__":
    unittest.main()
