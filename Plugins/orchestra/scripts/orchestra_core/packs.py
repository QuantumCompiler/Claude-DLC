"""The job pack engine (part A1a of docs/job-packs-design.md): runs another plugin's job as steps.

A pack is a plugin's own file (`<plugin>/packs/<job>.json`, named by its `persona.json`) that lists script steps
and agent steps. The plugin's scripts decide what the job needs; this module orders the steps, starts the agents
one at a time and keeps the engine's rules: no agent starts in a repository, `dontAsk` only, a write folder
outside the config folder, no MCP servers, and a clean environment when no session started the run.

Nothing here calls a model itself: an agent step starts a headless `claude -p`, as the one-turn build runner does.
`/orchestra:build`, playbook.py and runner.py are not touched by this module.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from . import ledger
from . import playbook as pb
from . import runner
from .digest import locked_json

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = PLUGIN_ROOT / "scripts"
AGENT_ATTEMPTS = 2        # an agent that fails is tried once more
HOOK_TIMEOUT_S = 120      # `progress` and `finally`, each call
WAIT_S = 30               # pack-wait, when the caller gives no --wait

PACK_KEYS = {"schema", "timeout_s", "parallel", "default_model", "agents", "keep_env", "allow", "deny", "steps",
             "progress", "finally"}
STEP_KEYS = {"id", "run", "agents_from"}
OUT_KEYS = {"agents", "read_dirs", "write_dir", "env", "agent_env", "end", "result"}
AGENT_KEYS = {"id", "agent", "prompt", "model", "then", "required"}
BARE_TOOLS = {"Bash", "Edit", "Write"}
EDIT_TOOLS = {"Edit", "Write"}
ALLOW_TOOLS = {"Bash"} | EDIT_TOOLS
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ID = re.compile(r"^[A-Za-z0-9_-]+$")


class PackError(Exception):
    pass


# ------------------------------------------------------------------ finding a pack


def _installed() -> dict:
    try:
        installed = json.loads((ledger.config_dir() / "plugins" / "installed_plugins.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    plugins = installed.get("plugins", installed) if isinstance(installed, dict) else {}
    return plugins if isinstance(plugins, dict) else {}


def _installed_entries(plugin: str) -> list[tuple[str, dict]]:
    """(marketplace, entry) of every installed copy of the plugin, newest first."""
    found = []
    for key, entries in _installed().items():
        name, _, marketplace = key.partition("@")
        if name == plugin and isinstance(entries, list):
            found += [(marketplace, e) for e in entries if isinstance(e, dict)]
    return sorted(found, key=lambda me: str(me[1].get("lastUpdated", "")), reverse=True)


def _installed_folders() -> list[Path]:
    folders = []
    for entries in _installed().values():
        for e in entries if isinstance(entries, list) else []:
            if isinstance(e, dict) and e.get("installPath"):
                folders.append(Path(str(e["installPath"])).resolve())
    return folders


def find_plugin(plugin: str) -> dict:
    """{'name', 'root', 'data'}: the plugin beside this one, else its newest installed copy. Never a caller's path."""
    if not NAME.match(plugin):
        raise PackError(f"{plugin!r} is not a plugin name.")
    entries = _installed_entries(plugin)
    root = PLUGIN_ROOT.parent / plugin
    if not (root / "persona.json").is_file():
        root = next((Path(str(e.get("installPath", ""))) for _, e in entries
                     if (Path(str(e.get("installPath", ""))) / "persona.json").is_file()), None)
        if root is None:
            raise PackError(f"No plugin {plugin} with a persona.json is beside Orchestra or installed.")
    marketplace = entries[0][0] if entries and entries[0][0] else "local"
    data = ledger.config_dir() / "plugins" / "data" / f"{plugin}-{marketplace}"
    return {"name": plugin, "root": root.resolve(), "data": data}


def load_pack(pack: str) -> dict:
    """Find, read and check `<plugin>:<job>`. Returns the checked pack with 'plugin' (find_plugin's answer) added."""
    plugin, sep, job = pack.partition(":")
    if not sep or not NAME.match(job):
        raise PackError(f"{pack!r} is not a pack name: it is <plugin>:<job>.")
    found = find_plugin(plugin)
    root = found["root"]
    try:
        persona = json.loads((root / "persona.json").read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise PackError(f"{plugin}'s persona.json cannot be read: {exc}") from None
    jobs = persona.get("jobs") if isinstance(persona, dict) else None
    if not isinstance(jobs, dict) or not isinstance(jobs.get(job), str):
        raise PackError(f"{plugin}'s persona.json has no job {job}.")
    path = (root / jobs[job]).resolve()
    if not path.is_relative_to(root):
        raise PackError(f"The pack file of {pack} is outside the plugin's folder.")
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise PackError(f"The pack file {path} cannot be read: {exc}") from None
    checked = check_pack(raw, found, pack)
    checked["plugin"] = found
    return checked


# ------------------------------------------------------------------ checking a pack


def _fill(text: str, plugin_root: Path, write_dir: Path | None = None) -> str:
    text = text.replace("{plugin}", str(plugin_root))
    return text.replace("{write_dir}", str(write_dir)) if write_dir else text


def _strings(value, what: str, pack: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise PackError(f"{pack}: {what} must be a list of non-empty strings.")
    return value


def _argv(value, what: str, pack: str) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise PackError(f"{pack}: {what} must be an argument list (a list of strings, never a shell line).")
    return value


def check_rule(rule: str, kind: str, pack: str) -> None:
    """Refuse an allow rule that gives an agent too much."""
    m = re.match(r"^\s*([A-Za-z_][\w-]*)\s*(?:\((.*)\))?\s*$", rule, re.DOTALL)
    if not m:
        raise PackError(f"{pack}: the {kind} rule {rule!r} is not a tool rule.")
    tool, spec = m.group(1), m.group(2)
    if kind != "allow":
        return
    if tool not in ALLOW_TOOLS:
        raise PackError(f"{pack}: the allow rule {rule!r} is refused: only Bash, Edit and Write rules may be given. "
                        "An agent reads its own folders without one.")
    if tool in BARE_TOOLS | EDIT_TOOLS and (spec is None or spec.strip() == ""):
        raise PackError(f"{pack}: the allow rule {rule!r} allows every use of {tool}; name what it may touch.")
    squeezed = re.sub(r"\s+", "", spec or "")
    if tool == "Bash" and squeezed in {"*", "**", ":*"}:
        raise PackError(f"{pack}: the allow rule {rule!r} allows every command.")
    if tool == "Bash" and re.match(r"""^\s*["']?(?:\S*/)?git(?![\w-])""", spec or ""):
        raise PackError(f"{pack}: the allow rule {rule!r} is refused: a git command takes options that read any "
                        "file, write one or run a program. Allow a script of the plugin's that checks them.")
    if tool in EDIT_TOOLS:
        target = (spec or "").strip()
        if not re.match(r"^/?\{write_dir\}(/.*)?$", target) or ".." in target.split("/"):
            raise PackError(f"{pack}: the allow rule {rule!r} lets an agent write outside {{write_dir}}.")


def check_pack(raw, found: dict, pack: str) -> dict:
    """The pack with `{plugin}` filled in, or a PackError saying what is wrong."""
    if not isinstance(raw, dict):
        raise PackError(f"{pack}: the pack file is not a JSON object.")
    unknown = sorted(set(raw) - PACK_KEYS)
    if unknown:
        raise PackError(f"{pack}: unknown key(s) {', '.join(unknown)}.")
    if raw.get("schema") != 1 or isinstance(raw.get("schema"), bool):
        raise PackError(f"{pack}: schema must be 1.")
    root = found["root"]
    for key, default in (("timeout_s", 3600), ("parallel", 1)):
        value = raw.get(key, default)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise PackError(f"{pack}: {key} must be a whole number above zero.")
    if raw.get("default_model") is not None and not isinstance(raw["default_model"], str):
        raise PackError(f"{pack}: default_model must be a string.")
    agents = _strings(raw.get("agents", []), "agents", pack)
    for name in agents:
        if not ID.match(name):
            raise PackError(f"{pack}: {name!r} is not an agent name.")
        agent_spec(root, name)
    keep_env = _strings(raw.get("keep_env", []), "keep_env", pack)
    allow = _strings(raw.get("allow", []), "allow", pack)
    deny = _strings(raw.get("deny", []), "deny", pack)
    for rule in allow:
        check_rule(rule, "allow", pack)
    for rule in deny:
        check_rule(rule, "deny", pack)
    steps, seen, scripts = [], set(), set()
    if not isinstance(raw.get("steps"), list) or not raw["steps"]:
        raise PackError(f"{pack}: steps must be a list with at least one step.")
    for step in raw["steps"]:
        if not isinstance(step, dict):
            raise PackError(f"{pack}: a step is not an object.")
        unknown = sorted(set(step) - STEP_KEYS)
        if unknown:
            raise PackError(f"{pack}: a step has unknown key(s) {', '.join(unknown)}.")
        sid = step.get("id")
        if not isinstance(sid, str) or not ID.match(sid):
            raise PackError(f"{pack}: a step has no usable id.")
        if sid in seen:
            raise PackError(f"{pack}: the step id {sid} is used twice.")
        if ("run" in step) == ("agents_from" in step):
            raise PackError(f"{pack}: step {sid} must have exactly one of run and agents_from.")
        if "run" in step:
            run = [_fill(a, root) for a in _argv(step["run"], f"step {sid}'s run", pack)]
            steps.append({"id": sid, "run": run})
            scripts.add(sid)
        else:
            if step["agents_from"] not in scripts:
                raise PackError(f"{pack}: step {sid} takes agents from {step['agents_from']!r}, which is not an "
                                "earlier script step.")
            steps.append({"id": sid, "agents_from": step["agents_from"]})
        seen.add(sid)
    out = {"timeout_s": raw.get("timeout_s", 3600), "parallel": raw.get("parallel", 1),
           "default_model": raw.get("default_model"), "agents": agents, "keep_env": keep_env,
           "allow": [_fill(r, root) for r in allow], "deny": [_fill(r, root) for r in deny], "steps": steps,
           "progress": None, "finally": None}
    for key in ("progress", "finally"):
        if raw.get(key) is not None:
            out[key] = [_fill(a, root) for a in _argv(raw[key], key, pack)]
    return out


def agent_spec(plugin_root: Path, name: str) -> dict:
    """<plugin>/agents/<name>.md -> {'name', 'prompt', 'tools', 'model', 'max_turns'} (model None for inherit)."""
    path = plugin_root / "agents" / f"{name}.md"
    try:
        text = path.read_text()
    except OSError:
        raise PackError(f"No agent file {path}.") from None
    m = re.match(r"^---\n(.*?)\n---\n(.*)\Z", text, re.DOTALL)
    if not m:
        raise PackError(f"{path.name} has no front matter.")
    front = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            front[k.strip()] = v.strip()
    tools = [t.strip() for t in front.get("tools", "").split(",") if t.strip()]
    if not tools:
        raise PackError(f"{path.name} names no tools.")
    turns = front.get("maxTurns")
    if turns is not None and not (turns.isdigit() and int(turns) > 0):
        raise PackError(f"{path.name}: maxTurns must be a whole number above zero.")
    model = front.get("model") or "inherit"
    return {"name": name, "prompt": m.group(2).strip(), "tools": tools,
            "model": None if model == "inherit" else model, "max_turns": int(turns) if turns else None}


# ------------------------------------------------------------------ folders


def _under(path: Path, folder: Path) -> bool:
    return path == folder or path.is_relative_to(folder)


def _existing_dir(value, what: str) -> Path:
    if not isinstance(value, str) or not value or not Path(value).is_absolute():
        raise PackError(f"{what} {value!r} is not an absolute path.")
    if not Path(value).is_dir():
        raise PackError(f"{what} {value} is not an existing folder.")
    return Path(value).resolve()


def _too_wide(path: Path) -> bool:
    home = Path.home().resolve()
    return path == home or path in home.parents


def check_read_dir(value, plugin_root: Path) -> Path:
    path = _existing_dir(value, "The read folder")
    if _too_wide(path):
        raise PackError(f"The read folder {path} is the home folder or a parent of it.")
    config = ledger.config_dir().resolve()
    if _under(config, path):
        raise PackError(f"The read folder {path} holds the config folder.")
    if _under(path, config) and not any(_under(path, f) for f in [plugin_root, *_installed_folders()]):
        raise PackError(f"The read folder {path} is in the config folder, outside an installed plugin's folder.")
    return path


def check_write_dir(value, read_dirs: list[Path]) -> Path:
    path = _existing_dir(value, "The write folder")
    config = ledger.config_dir().resolve()
    if _too_wide(path) or _under(config, path):
        raise PackError(f"The write folder {path} is the home folder, or holds the config folder.")
    if _under(path, config):
        raise PackError(f"The write folder {path} is in the config folder ({config}), where headless Claude Code "
                        "will not write.")
    for r in read_dirs:
        if _under(path, r):
            raise PackError(f"The write folder {path} is inside the read folder {r}.")
    return path


# ------------------------------------------------------------------ agents


def agent_command(spec: dict, pack: dict, read_dirs: list[Path], write_dir: Path | None, session_id: str,
                  model: str | None, binary: str) -> list[str]:
    """The headless command of one agent: dontAsk, only the folders it may read, no MCP, and no settings of the
    project or the user, so no allow rule, hook or plugin of theirs reaches the agent."""
    defn = {"description": f"Orchestra job pack agent ({spec['name']})", "prompt": spec["prompt"],
            "tools": spec["tools"]}
    if spec["max_turns"]:
        defn["maxTurns"] = spec["max_turns"]
    if model:
        defn["model"] = model
    has = {t.split("(")[0].strip() for t in spec["tools"]}
    if has & EDIT_TOOLS:
        has |= EDIT_TOOLS  # an Edit rule is what lets the Write tool write, too
    root = pack["plugin"]["root"]

    def usable(rules: list[str]) -> list[str]:
        out = []
        for rule in rules:
            if "{write_dir}" in rule and write_dir is None:
                continue
            out.append(_fill(rule, root, write_dir))
        return out

    allowed = [r for r in usable(pack["allow"]) if r.split("(")[0].strip() in has]
    cmd = [binary, "-p", "--agents", json.dumps({spec["name"]: defn}), "--agent", spec["name"],
           "--session-id", session_id, "--permission-mode", "dontAsk", "--tools", ",".join(spec["tools"])]
    if allowed:
        cmd += ["--allowedTools", *allowed]
    deny = usable(pack["deny"])
    if deny:
        cmd += ["--disallowedTools", *deny]
    for folder in [*read_dirs, *([write_dir] if write_dir else [])]:
        cmd += ["--add-dir", str(folder)]
    cmd += ["--strict-mcp-config", "--setting-sources", "", "--output-format", "json"]
    if model:
        cmd += ["--model", model]
    return cmd


def run_agent(cmd: list[str], prompt: str, cwd: Path, env: dict, log_path: Path, timeout: float) -> tuple[str, str]:
    """Run one agent command headless. Returns (final text, session id). Raises PackError."""
    with open(log_path, "a") as err_fh:
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err_fh,
                                    text=True, env=env, start_new_session=True)
        except OSError as exc:
            raise PackError(f"the claude command could not start: {exc}") from None
        try:
            out, _ = proc.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            runner._kill_group(proc)
            raise PackError(f"the agent ran past {int(timeout)} s and was stopped") from None
    try:
        res = runner.parse_result(out)
    except runner.RunnerError as exc:
        raise PackError(f"{exc} (exit code {proc.returncode}; stderr in {log_path})") from None
    text = res.get("result") if isinstance(res.get("result"), str) else ""
    if res.get("is_error") or proc.returncode != 0:
        raise PackError(f"the agent ended with an error ({res.get('subtype') or proc.returncode}): {text[:300]}")
    session = res.get("session_id") or cmd[cmd.index("--session-id") + 1]
    return text, session


# ------------------------------------------------------------------ runs


def runs_dir(data_dir: Path) -> Path:
    return data_dir / "runs"


def run_dir(data_dir: Path, run_id: str) -> Path:
    if not ID.match(run_id or ""):
        raise PackError(f"{run_id!r} is not a run id.")
    return runs_dir(data_dir) / run_id


def _patch(folder: Path, **fields) -> None:
    with locked_json(folder / "state.json", None) as box:
        box["data"] = {**(box["data"] or {}), **fields}


def _load_state(folder: Path) -> dict | None:
    try:
        return json.loads((folder / "state.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def in_git_work_tree(folder: Path) -> bool:
    try:
        r = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=folder, capture_output=True, text=True)
    except OSError:
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def start(data_dir: Path, pack: str, input_file: Path, session: str | None, model: str | None) -> str:
    """Check the pack, make the run, start `pack-run` detached. Returns the run id."""
    load_pack(pack)
    try:
        payload = json.loads(Path(input_file).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise PackError(f"The input file {input_file} cannot be read as JSON: {exc}") from None
    run_id = pb._new_run_id()
    folder = run_dir(data_dir, run_id)
    (folder / "logs").mkdir(parents=True)
    (folder / "input.json").write_text(json.dumps(payload))
    _patch(folder, run_id=run_id, pack=pack, session=session or None, model=model or None, status="running",
           error=None, result=None, agents=[], started=_now(), finished=None, pid=None)
    with open(folder / "logs" / "pack-run.err", "a") as err_fh:
        proc = subprocess.Popen([sys.executable, str(SCRIPTS_DIR / "orchestra.py"), "--data", str(data_dir),
                                 "pack-run", "--run", run_id], cwd=tempfile.gettempdir(), start_new_session=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err_fh)
    _patch(folder, pid=proc.pid)
    return run_id


def main(data_dir: Path, run_id: str) -> int:
    """The detached process pack-start launches."""
    folder = run_dir(data_dir, run_id)
    state = _load_state(folder)
    if state is None:
        return 2
    try:
        pack = load_pack(state["pack"])
        Run(data_dir, state, pack).run()
    except Exception as exc:  # the run must end with a status, never stay "running"
        _patch(folder, status="fail", error=f"the run stopped: {type(exc).__name__}: {exc}", finished=_now())
        return 1
    return 0


class Run:
    """One run of a checked pack: its steps, in order, agents one at a time."""

    def __init__(self, data_dir: Path, state: dict, pack: dict, agent_fn=run_agent, tmp_root: Path | None = None):
        self.run_id = state["run_id"]
        self.folder = run_dir(data_dir, self.run_id)
        self.session = state.get("session")
        self.model = state.get("model")
        self.pack = pack
        self.agent_fn = agent_fn
        self.tmp_root = tmp_root
        (self.folder / "logs").mkdir(parents=True, exist_ok=True)
        self.input = json.loads((self.folder / "input.json").read_text())
        self.root: Path = pack["plugin"]["root"]
        self.steps: dict = {}
        self.items: list[dict] = []
        self.read_dirs: list[Path] = []
        self.write_dir: Path | None = None
        self.env: dict = {}
        self.agent_env: dict = {}
        self.workdir: Path | None = None
        self.deadline = time.monotonic() + pack["timeout_s"]
        self.ended: dict | None = None

    # -- the run

    def run(self) -> None:
        try:
            self.workdir = Path(tempfile.mkdtemp(prefix="orchestra-pack-", dir=self.tmp_root)).resolve()
        except OSError as exc:
            _patch(self.folder, status="fail", error=f"the run's working folder could not be made: {exc}",
                   finished=_now())
            return
        try:
            self._log(f"working folder {self.workdir}")
            status, error = "pass", None
            try:
                if in_git_work_tree(self.workdir):
                    raise PackError(f"The working folder {self.workdir} is inside a git work tree: the run is refused.")
                self._steps()
                if self.ended:
                    status, error = "empty", self.ended.get("message")
            except PackError as exc:
                status, error = "fail", str(exc)
            except Exception as exc:  # the run still ends, with finally
                status, error = "fail", f"{type(exc).__name__}: {exc}"
            self._log(f"status {status}" + (f": {error}" if error else ""))
            if self.pack["finally"]:
                try:
                    self._script(self.pack["finally"], "finally", HOOK_TIMEOUT_S, status=status, error=error)
                except PackError as exc:
                    self._log(f"finally failed: {exc}")
        finally:
            shutil.rmtree(self.workdir, ignore_errors=True)
        _patch(self.folder, status=status, error=error, finished=_now())

    def _steps(self) -> None:
        listed: dict[str, list] = {}
        for index, step in enumerate(self.pack["steps"]):
            self._check_time()
            if "run" in step:
                self._progress(step["id"], 0, 1)
                out = self._parse(self._script(step["run"], step["id"]), step["id"])
                self.steps[step["id"]] = out
                listed[step["id"]] = self._apply(out, step["id"], index == 0)
                if self.ended:
                    return
            elif listed.get(step["agents_from"]):
                self._agent_step(step, listed[step["agents_from"]])

    def _check_time(self) -> None:
        if self.deadline - time.monotonic() <= 0:
            raise PackError(f"The run ran past its {self.pack['timeout_s']} s limit and was stopped.")

    def _log(self, line: str) -> None:
        with open(self.folder / "logs" / "run.log", "a") as fh:
            fh.write(f"{_now()} {line}\n")

    # -- scripts

    def _stdin(self, **extra) -> dict:
        return {"run_id": self.run_id, "input": self.input, "steps": self.steps, "items": self.items, **extra}

    def _environment(self, agent: bool) -> dict:
        env = dict(os.environ)
        if not self.session:
            keep = set(self.pack["keep_env"]) | {"CLAUDE_CONFIG_DIR"}
            env = {k: v for k, v in env.items() if k in keep or not k.startswith(("CLAUDE", "ANTHROPIC"))}
        env.update(self.env)
        if agent:
            env.update(self.agent_env)
            env.update({"ORCHESTRA_PLAYBOOK": "1", "ORCHESTRA_HEADLESS_STAGE": "1"})
        plugin = self.pack["plugin"]
        env["CLAUDE_PLUGIN_ROOT"] = str(plugin["root"])
        env["CLAUDE_PLUGIN_DATA"] = str(plugin["data"])
        return env

    def _script(self, argv: list[str], name: str, timeout: float | None = None, **extra) -> str:
        """Run one argument list in the working folder with the run's stdin; returns its stdout."""
        if timeout is None:
            self._check_time()
            timeout = self.deadline - time.monotonic()
        argv = [_fill(a, self.root, self.write_dir) for a in argv]
        if any("{write_dir}" in a for a in argv):
            raise PackError(f"Step {name} uses {{write_dir}} but no step has set it.")
        log = self.folder / "logs" / f"{name}.log"
        with open(log, "a") as err_fh:
            try:
                proc = subprocess.Popen(argv, cwd=self.workdir, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=err_fh, text=True, env=self._environment(False),
                                        start_new_session=True)
            except OSError as exc:
                raise PackError(f"Step {name} could not start {argv[0]}: {exc}.") from None
            try:
                out, _ = proc.communicate(json.dumps(self._stdin(**extra)), timeout=timeout)
            except subprocess.TimeoutExpired:
                runner._kill_group(proc)
                raise PackError(f"Step {name} ran past the run's time limit and was stopped.") from None
        if proc.returncode != 0:
            raise PackError(f"Step {name} exited with code {proc.returncode} (log: {log}).")
        return out

    def _progress(self, step: str, done: int, total: int) -> None:
        if not self.pack["progress"]:
            return
        try:
            self._script(self.pack["progress"], "progress", HOOK_TIMEOUT_S, step=step, done=done, total=total)
        except PackError as exc:
            self._log(f"progress failed: {exc}")

    def _parse(self, out: str, name: str) -> dict:
        try:
            obj = json.loads(out)
        except json.JSONDecodeError:
            raise PackError(f"Step {name} did not print one JSON object.") from None
        if not isinstance(obj, dict):
            raise PackError(f"Step {name} did not print one JSON object.")
        return obj

    def _apply(self, out: dict, name: str, first: bool) -> list:
        """Take a script step's output into the run. Returns the agents it listed."""
        if "result" in out:
            _patch(self.folder, result=out["result"])  # kept even if the run then fails
        unknown = sorted(set(out) - OUT_KEYS)
        if unknown:
            raise PackError(f"Step {name} printed unknown key(s) {', '.join(unknown)}.")
        agents = out.get("agents") or []
        if not isinstance(agents, list):
            raise PackError(f"Step {name}: agents must be a list.")
        read_dirs = out.get("read_dirs") or []
        if not isinstance(read_dirs, list):
            raise PackError(f"Step {name}: read_dirs must be a list.")
        for value in read_dirs:
            path = check_read_dir(value, self.root)
            if self.write_dir and _under(self.write_dir, path):
                raise PackError(f"The write folder {self.write_dir} is inside the read folder {path}.")
            if path not in self.read_dirs:
                self.read_dirs.append(path)
        if out.get("write_dir") is not None:
            if not first:
                raise PackError(f"Step {name} set write_dir: only the first step may.")
            self.write_dir = check_write_dir(out["write_dir"], self.read_dirs)
        for key in ("env", "agent_env"):
            value = out.get(key) or {}
            if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str)
                                                      for k, v in value.items()):
                raise PackError(f"Step {name}: {key} must map names to strings.")
            getattr(self, key).update(value)
        end = out.get("end")
        if end is not None:
            if not isinstance(end, dict) or end.get("status") != "empty":
                raise PackError(f"Step {name}: end must be {{\"status\": \"empty\", \"message\": ...}}.")
            self.ended = end
        return agents

    # -- agents

    def _agent_step(self, step: dict, entries: list) -> None:
        total, passed = len(entries), 0
        self._progress(step["id"], 0, total)
        for done, entry in enumerate(entries, 1):
            self._check_time()
            entry = self._check_entry(entry, step["id"])
            ok, session_id, error = self._one_agent(step, entry)
            self.items.append({"step": step["id"], "id": entry["id"], "ok": ok})
            _patch(self.folder, agents=[*_load_state(self.folder)["agents"],
                                        {"id": entry["id"], "ok": ok, "session_id": session_id, "error": error}])
            if ok:
                passed += 1
                if entry.get("then"):
                    self._script(entry["then"], f"then-{entry['id']}", agent={"id": entry["id"], "step": step["id"]})
            self._progress(step["id"], done, total)
            if not ok and entry.get("required"):
                raise PackError(f"The required agent {entry['id']} failed: {error}")
        if not passed:
            raise PackError(f"Every agent of step {step['id']} failed.")

    def _check_entry(self, entry, step: str) -> dict:
        if not isinstance(entry, dict):
            raise PackError(f"Step {step} listed an agent that is not an object.")
        unknown = sorted(set(entry) - AGENT_KEYS)
        if unknown:
            raise PackError(f"Step {step} listed an agent with unknown key(s) {', '.join(unknown)}.")
        if not isinstance(entry.get("id"), str) or not ID.match(entry["id"]):
            raise PackError(f"Step {step} listed an agent without a usable id.")
        if entry.get("agent") not in self.pack["agents"]:
            raise PackError(f"Step {step} listed agent {entry.get('agent')!r}, which is not in the pack's agents.")
        if not isinstance(entry.get("prompt"), str) or not entry["prompt"].strip():
            raise PackError(f"Agent {entry['id']} has no prompt.")
        if entry.get("model") is not None and not isinstance(entry["model"], str):
            raise PackError(f"Agent {entry['id']}: model must be a string.")
        if entry.get("then") is not None:
            _argv(entry["then"], f"agent {entry['id']}'s then", "the pack")
        return entry

    def _model(self, entry: dict, spec: dict) -> str | None:
        for choice in (entry.get("model"), spec["model"]):
            if choice and choice != "inherit":
                return choice
        caller = self.model or (runner.caller_model(self.session) if self.session else None)
        return caller or self.pack["default_model"]

    def _one_agent(self, step: dict, entry: dict) -> tuple[bool, str | None, str | None]:
        spec = agent_spec(self.root, entry["agent"])
        model = self._model(entry, spec)
        log = self.folder / "logs" / f"agent-{entry['id']}.log"
        error = None
        for attempt in range(1, AGENT_ATTEMPTS + 1):
            self._check_time()
            cmd = agent_command(spec, self.pack, self.read_dirs, self.write_dir, str(uuid.uuid4()), model,
                                runner.claude_bin() or "claude")
            try:
                _, session_id = self.agent_fn(cmd, entry["prompt"], self.workdir, self._environment(True), log,
                                              min(self.deadline - time.monotonic(), runner.AGENT_TIMEOUT_S))
                return True, session_id, None
            except (PackError, OSError) as exc:
                error = str(exc)
                self._log(f"agent {entry['id']} attempt {attempt} failed: {error}")
        return False, None, error


# ------------------------------------------------------------------ waiting


def result_object(state: dict) -> dict:
    return {"run_id": state["run_id"], "status": state["status"], "result": state.get("result"),
            "error": state.get("error"),
            "agents": [{"id": a["id"], "ok": a["ok"], "session_id": a.get("session_id")}
                       for a in state.get("agents", [])]}


def wait(data_dir: Path, run_id: str, wait_s: float = WAIT_S) -> dict:
    """The run's result object once it is over; with status 'running' if it is still going after wait_s."""
    folder = run_dir(data_dir, run_id)
    end = time.monotonic() + max(0.0, wait_s)
    while True:
        state = _load_state(folder)
        if state is None:
            raise PackError(f"No run {run_id}.")
        if state["status"] != "running":
            return result_object(state)
        if state.get("pid") and not runner.alive(state["pid"]):
            state = _load_state(folder) or state
            if state["status"] == "running":
                _patch(folder, status="fail", error="the run's process stopped before it finished.",
                       finished=_now())
                continue
        if time.monotonic() >= end:
            return result_object(state)
        time.sleep(min(0.5, max(0.05, end - time.monotonic())))
