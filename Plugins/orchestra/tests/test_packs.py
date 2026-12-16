"""The job pack engine (orchestra_core/packs.py): a temporary pack plugin with real little scripts and a fake agent."""

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestra  # noqa: E402
from orchestra_core import packs  # noqa: E402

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
        time.sleep(10)
    if mode in cfg.get("fail_modes", []):
        sys.exit(3)
    print(json.dumps(cfg.get("outputs", {}).get(mode, {})))
''')
AGENT_WORKER = "---\nname: worker\ntools: Read, Bash, Edit\nmodel: inherit\nmaxTurns: 7\n---\nDo the work.\n"
AGENT_PINNED = "---\nname: pinned\ntools: Read\nmodel: claude-haiku-5-5\n---\nStay pinned.\n"
FAKE_CLAUDE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, pathlib, sys
    prompt = sys.stdin.read()
    with pathlib.Path(__file__).with_name("calls.jsonl").open("a") as fh:
        fh.write(json.dumps({"args": sys.argv[1:], "prompt": prompt}) + "\\n")
    print(json.dumps({"type": "result", "result": "done", "session_id": "fake-sid", "is_error": False}))
''')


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

    def run_pack(self, pack=None, inp=None, session=None, model=None, agent=None, tmp_root=None) -> dict:
        self.write_pack(pack or base_pack())
        inp = {"record": str(self.record), **(inp or {})}
        inp["outputs"] = {"prepare": self.prepare_out(), **inp.get("outputs", {})}
        run_id = "r-" + uuid.uuid4().hex[:6]
        folder = packs.run_dir(self.data, run_id)
        folder.mkdir(parents=True)
        (folder / "input.json").write_text(json.dumps(inp))
        packs._patch(folder, run_id=run_id, status="running", error=None, result=None, agents=[], session=session,
                     model=model)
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
        bad_rules = ["Bash", "Edit", "Write", "Read", "Grep", "Glob", "Read(//x/**)", "WebFetch", "Bash(git *)", "Bash(git diff *)", "Bash(git -C * log *)", "Bash(/usr/bin/git show *)", "Bash(*)", "Bash(git:*)",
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
        self.assertEqual(result, {"run_id": started["run_id"], "status": "pass", "result": None, "error": None,
                                  "agents": [{"id": "a1", "ok": True, "session_id": "fake-sid"}]})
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


if __name__ == "__main__":
    unittest.main()
