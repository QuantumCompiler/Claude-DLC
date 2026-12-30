"""The job pack engine (parts A1a and A1b of docs/job-packs-design.md): runs another plugin's job as steps.

A pack is a plugin's own file (`<plugin>/packs/<job>.json`, named by its `persona.json`) that lists script steps
and agent steps. The plugin's scripts decide what the job needs; this module orders the steps, starts the agents
(up to `parallel` at once) and keeps the engine's rules: no agent starts in a repository, `dontAsk` only, a write
folder outside the config folder, no MCP servers, and a clean environment when no session started the run.

Nothing here calls a model itself: an agent step starts a headless `claude -p`, as the one-turn implementation runner does.
`/foundry:implement`, playbook.py and runner.py are not touched by this module.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from decimal import Decimal
from pathlib import Path

from . import autonomous, ledger, models
from . import playbook as pb
from . import project_key as pkey  # a copy: Shared/projects/sync.py writes it
from . import runner, stop_all
from .digest import locked_json
from .model_names import model_with_id  # a copy: Shared/models/sync.py writes it

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = PLUGIN_ROOT / "scripts"
AGENT_ATTEMPTS = 2        # an agent that fails is tried once more
HOOK_TIMEOUT_S = 120      # `progress` and `finally`, each call
WAIT_S = 30               # pack-wait, when the caller gives no --wait
STOP_WAIT_S = 150         # pack-stop waits for `finally` (HOOK_TIMEOUT_S) and the kills
SIGNIN_TIMEOUT_S = 60     # `claude auth status`

PACK_KEYS = {"schema", "timeout_s", "max_usd", "parallel", "default_model", "agents", "keep_env", "allow", "deny",
             "steps", "progress", "finally"}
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


class _Stopped(Exception):
    """pack-stop (SIGTERM) asked the run to end: not a failure of the pack."""


class _BudgetStop(Exception):
    """The run's dollar cap is spent, or its cost is unknown: the run ends `stopped`, the note starting `budget:`."""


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
    cap = raw.get("max_usd")
    if cap is not None and (not isinstance(cap, (int, float)) or isinstance(cap, bool) or not cap > 0
                            or cap == float("inf")):
        raise PackError(f"{pack}: max_usd must be a number above zero.")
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
    out = {"timeout_s": raw.get("timeout_s", 3600), "max_usd": cap, "parallel": raw.get("parallel", 1),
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
                  model: str | None, binary: str, max_budget_usd: str | None = None) -> list[str]:
    """The headless command of one agent: dontAsk, only the folders it may read, no MCP, and no settings of the
    project or the user, so no allow rule, hook or plugin of theirs reaches the agent. With `max_budget_usd` (dollars
    as text) the agent also gets `--max-budget-usd`; without it, no such flag."""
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
    if max_budget_usd:
        cmd += ["--max-budget-usd", max_budget_usd]
    return cmd


def check_signed_in(binary: str, env: dict, cwd: Path) -> None:
    """`<claude> auth status` says whether Claude Code is signed in. Raises PackError if it is not."""
    again = "Run `claude auth login`, then start the job again."
    try:
        r = subprocess.run([binary, "auth", "status"], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=SIGNIN_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PackError(f"Claude Code's sign-in could not be checked ({exc}). {again}") from None
    try:
        status = json.loads(r.stdout)
    except json.JSONDecodeError:
        status = None
    if not isinstance(status, dict) or status.get("loggedIn") is not True:
        raise PackError(f"Claude Code is not signed in. {again}")


def run_agent(cmd: list[str], prompt: str, cwd: Path, env: dict, log_path: Path, timeout: float,
              owner=None) -> tuple[str, str]:
    """Run one agent command headless. Returns (final text, session id). Raises PackError.
    `owner` (a Run) is told of the process, so that a stop can kill its process group."""
    with open(log_path, "a") as err_fh:
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err_fh,
                                    text=True, env=env, start_new_session=True)
        except OSError as exc:
            raise PackError(f"the claude command could not start: {exc}") from None
        if owner:
            owner._track(proc)
        try:
            out, _ = proc.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            runner._kill_group(proc)
            raise PackError(f"the agent ran past {int(timeout)} s and was stopped") from None
        finally:
            if owner:
                owner._untrack(proc)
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


def run_cap(data_dir: Path, pack_cap, given, project) -> str | None:
    """The run's dollar cap as text, or None. `given` (--max-usd) wins over the pack's and the user's limits, higher
    or lower; 0 removes both, as for a build, and `gates.budget.cap_usd` (modes ask and enforce) then applies. With
    nothing given, the lower of the pack file's `max_usd` and the user's limit (`playbook.default_cap`)."""
    from . import cost_gates, settings as cfg

    try:
        values = cfg.load(data_dir, project)["values"]
    except Exception:
        return pb._limit_usd(given) if given is not None else pb._limit_usd(pack_cap)
    if given is None:
        return pb.default_cap(pack_cap, values)
    cap = pb._limit_usd(given)
    if cap is None:
        tmp = {"max_usd": None, "max_rounds": 0}
        cost_gates.start_limits(tmp, values, data_dir)
        cap = tmp["max_usd"]
    return cap
    if cap is None:
        cap = pb._limit_usd(values.get("playbook.max_usd"))
    if cap is None:
        tmp = {"max_usd": None, "max_rounds": 0}  # start_limits tightens max_rounds: not used here
        cost_gates.start_limits(tmp, values, data_dir)
        cap = tmp["max_usd"]
    return cap


def start(data_dir: Path, pack: str, input_file: Path, session: str | None, model: str | None,
          project: Path | str | None = None, max_usd=None) -> str:
    """Check the pack, make the run, start `pack-run` detached. Returns the run id. The project (if any) is kept
    in the state, so the run reads the project's settings. The run's dollar cap is `max_usd` when given, else the
    lower of the pack file's `max_usd` and the user's limit (`run_cap`); none is no cap."""
    if max_usd is None:
        from . import settings as cfg

        refusal = cfg.spend_refusal(cfg.load(data_dir, Path(project) if project else None)["problems"])
        if refusal:
            raise PackError(f"The run could not start: {refusal}")
    loaded = load_pack(pack)
    cap = run_cap(data_dir, loaded.get("max_usd") if isinstance(loaded, dict) else None, max_usd, project)
    try:
        payload = json.loads(Path(input_file).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise PackError(f"The input file {input_file} cannot be read as JSON: {exc}") from None
    run_id = pb._new_run_id()
    folder = run_dir(data_dir, run_id)
    (folder / "logs").mkdir(parents=True)
    (folder / "input.json").write_text(json.dumps(payload))
    _patch(folder, run_id=run_id, pack=pack, session=session or None, model=model or None, project=str(project) if project else None, status="running",
           error=None, result=None, agents=[], started=_now(), finished=None, pid=None,
           max_usd=cap, spent_usd=None if cap is None else "0")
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
        run = Run(data_dir, state, pack)
        signal.signal(signal.SIGTERM, run.on_term)  # pack-stop
        run.run()
    except Exception as exc:  # the run must end with a status, never stay "running"
        _patch(folder, status="fail", error=f"the run stopped: {type(exc).__name__}: {exc}", finished=_now())
        return 1
    return 0


def write_engine_json(data_dir: Path) -> Path | None:
    """`<hub>/engine.json`: where other plugins find this engine. Atomic, mode 0600. Returns the file, or None
    (no hub for this data folder, any OS error); never raises."""
    try:
        hub = pkey.hub_root(data_dir)
        if hub is None:
            return None
        hub = Path(hub)
        target = hub / "engine.json"
        record = {"schema": 1, "script": str(SCRIPTS_DIR / "orchestra.py"), "data": str(data_dir)}
        os.makedirs(hub, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=hub, prefix=".engine.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                os.fchmod(fh.fileno(), 0o600)
                fh.write(json.dumps(record, indent=2) + "\n")
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return target
    except Exception:
        return None


class Run:
    """One run of a checked pack: its steps in order; the agents of a step, up to `parallel` at once."""

    def __init__(self, data_dir: Path, state: dict, pack: dict, agent_fn=run_agent, tmp_root: Path | None = None):
        self.run_id = state["run_id"]
        self.data_dir = data_dir
        self.folder = run_dir(data_dir, self.run_id)
        self.session = state.get("session")
        self.project = state.get("project")
        self.model = state.get("model")
        self.pack = pack
        self.agent_fn = agent_fn
        self.tmp_root = tmp_root
        self.cache_5m = runner.cache_5m_enabled(data_dir, state.get("project")) # playbook.cache_5m: a 5-minute prompt cache for the agents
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
        self.agent_records: list[dict] = []   # the state's agent list, in the order the entries were listed
        self.attempts: list[dict] = []        # every agent attempt's session, for the cost
        self.procs: list[subprocess.Popen] = []  # the live agent and script processes (group leaders)
        self.plock = threading.Lock()
        self.threads: list[threading.Thread] = []
        self.signed_in = False
        cap = pb._limit_usd(state.get("max_usd"))
        self.max_usd = Decimal(cap) if cap else None   # the run's dollar cap; None is no cap
        self.spent = Decimal(0)                        # what the finished attempts cost, at the last check
        self.live: set[str] = set()                    # attempts still running: not priced until they end
        self.budget_lock = threading.Lock()
        self.budget_stop: str | None = None            # the note once the budget has stopped the run
        self.step_width = 1                            # agents of the running step that run at once
        self.stop_requested = False  # SIGTERM came: the run ends "stopped"
        self.halted = False          # no agent may start or go on
        self.finishing = False       # `finally` runs: a stop now lets it finish

    # -- stopping

    def on_term(self, signum, frame) -> None:
        """SIGTERM (pack-stop). Only sets flags and signals the process groups: the run's thread does the rest."""
        if self.finishing:
            return
        self.stop_requested = True
        self.halted = True
        for proc in list(self.procs):
            self._signal(proc, signal.SIGTERM)

    @staticmethod
    def _signal(proc: subprocess.Popen, sig: int) -> None:
        try:
            if proc.poll() is None:
                os.killpg(proc.pid, sig)
        except (OSError, ValueError):
            pass

    def _track(self, proc: subprocess.Popen) -> None:
        with self.plock:
            self.procs.append(proc)
            doomed = self.halted
        if doomed:
            self._signal(proc, signal.SIGKILL)

    def _untrack(self, proc: subprocess.Popen) -> None:
        with self.plock:
            if proc in self.procs:
                self.procs.remove(proc)

    def _halt(self) -> None:
        """Stop every agent and script process still running (their whole process groups), and wait for them."""
        self.halted = True
        with self.plock:
            live = list(self.procs)
        for proc in live:
            if proc.poll() is None:
                runner._kill_group(proc)
        for thread in self.threads:
            thread.join(timeout=30)
        self.threads = []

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
            except _Stopped:
                status, error = "stopped", "The run was stopped."
            except _BudgetStop as exc:
                status, error = "stopped", str(exc)
            except PackError as exc:
                status, error = "fail", str(exc)
            except Exception as exc:  # the run still ends, with finally
                status, error = "fail", f"{type(exc).__name__}: {exc}"
            if self.stop_requested and status == "fail":
                status, error = "stopped", "The run was stopped."
            self._halt()  # no agent or script is left behind when finally runs
            self.finishing = True  # a stop from here on lets finally finish
            self.halted = False
            self._log(f"status {status}" + (f": {error}" if error else ""))
            if self.pack["finally"]:
                try:
                    self._script(self.pack["finally"], "finally", HOOK_TIMEOUT_S, status=status, error=error)
                except PackError as exc:
                    self._log(f"finally failed: {exc}")
        finally:
            shutil.rmtree(self.workdir, ignore_errors=True)
        fields = {}
        try:
            report = cost_report({"sessions": list(self.attempts)})
            fields = {k: report[k] for k in ("cost_usd", "cost_estimated_usd", "cost_unknown", "cost_note")}
            if self.max_usd:
                fields["spent_usd"] = str(report["_usd"])
        except Exception:
            pass
        _patch(self.folder, status=status, error=error, finished=_now(), sessions=list(self.attempts), **fields)

    # -- the dollar cap

    def _check_budget(self) -> None:
        """With a cap: price the attempts that have ended and raise _BudgetStop at or above the cap, or when a cost is
        unknown (an unknown cost is not free). Called before each agent attempt and after each one ends. Attempts
        still running are not priced: a run can overshoot by what the agents already running spend."""
        if not self.max_usd:
            return
        self._check_stop()
        with self.budget_lock:
            if self.budget_stop:
                raise _BudgetStop(self.budget_stop)
            ended = [a["session"] for a in list(self.attempts) if a["session"] not in self.live]
            priced = runner.price_sessions(ended)
            self.spent = priced["usd"]
            _patch(self.folder, spent_usd=str(self.spent))
            cap = ledger.usd(self.max_usd)
            if priced["unknown"]:
                self.budget_stop = (f"budget: the cost of the run is unknown (no readable record for session "
                                    f"{', '.join(priced['unknown'])}), so its {cap} budget cannot be kept; "
                                    "no agent was started after that")
            elif self.spent >= self.max_usd:
                self.budget_stop = (f"budget: the run has spent {ledger.usd(self.spent)} of its {cap} budget; "
                                    "no agent was started after that")
            if self.budget_stop:
                raise _BudgetStop(self.budget_stop)

    def _release_hold(self, step: str) -> None:
        """Autonomous Mode's release limit, before a stage's agents start: at the limit the run ends stopped. A run with
        no project belongs to no release, and a project not in the mode is not looked at."""
        if not self.project or not autonomous.state(self.data_dir, self.project).on:
            return
        from . import gates, settings as cfg

        values = cfg.load(self.data_dir, Path(self.project))["values"]
        why = gates.release_stop(self.data_dir, self.project, values, f"the pack's stage {step!r}", self.session or "")
        if why:
            raise _BudgetStop(f"budget: {why}")

    def _agent_budget(self) -> str | None:
        """`--max-budget-usd` for an agent: what is left, divided by the agents of its step that run at once."""
        if not self.max_usd:
            return None
        share = ((self.max_usd - self.spent) / max(1, self.step_width)).quantize(Decimal("0.0001"), rounding="ROUND_DOWN")
        return format(max(share, Decimal("0.0001")), "f")

    def _steps(self) -> None:
        listed: dict[str, list] = {}
        for index, step in enumerate(self.pack["steps"]):
            self._hold()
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

    def _check_stop(self) -> None:
        if (self.stop_requested or self.halted) and not self.finishing:
            raise _Stopped()

    def _hold(self) -> None:
        """Stop everything: the run waits until Resume, and the wait does not count against its time limit. pack-stop
        still ends it."""
        left = self.deadline - time.monotonic()
        if stop_all.wait(self.data_dir, self.project, check=self._check_stop):
            self.deadline = max(self.deadline, time.monotonic() + left)

    def _check_time(self) -> None:
        self._check_stop()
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
            if self.cache_5m:
                env.update(runner.CACHE_5M_ENV)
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
            self._track(proc)
            try:
                out, _ = proc.communicate(json.dumps(self._stdin(**extra)), timeout=timeout)
            except subprocess.TimeoutExpired:
                runner._kill_group(proc)
                raise PackError(f"Step {name} ran past the run's time limit and was stopped.") from None
            finally:
                self._untrack(proc)
        self._check_stop()  # a stop killed it: not a failure of the step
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

    def _check_signed_in(self) -> None:
        """Once, before the first agent step: a run with no session needs Claude Code to be signed in."""
        if self.signed_in or self.session:
            return
        self._check_time()
        check_signed_in(runner.claude_bin() or "claude", self._environment(False), self.workdir)
        self.signed_in = True

    def _agent_step(self, step: dict, entries: list) -> None:
        """Run the entries, at most `parallel` at a time. Every result is taken on this thread, one at a time, as
        the agents finish: only this thread writes the state, runs `progress` and `then`, and sets `items`."""
        sid = step["id"]
        entries = [self._check_entry(entry, sid) for entry in entries]
        ids = [entry["id"] for entry in entries]
        for one in ids:
            if ids.count(one) > 1:
                raise PackError(f"Step {sid} listed the agent id {one!r} twice.")
        self._release_hold(sid)
        self._check_signed_in()
        total, passed, done = len(entries), 0, 0
        self._progress(sid, 0, total)
        before_items, before_agents = list(self.items), list(self.agent_records)
        finished: dict[int, dict] = {}
        results: queue.Queue = queue.Queue()

        def work(index: int) -> None:
            try:
                results.put((index, self._one_agent(step, entries[index])))
            except BaseException as exc:  # handed to the run's thread
                results.put((index, exc))

        pending, running = deque(range(total)), 0
        self.step_width = max(1, min(self.pack["parallel"], total))
        try:
            while done < total:
                while pending and running < self.pack["parallel"]:
                    self._check_time()
                    thread = threading.Thread(target=work, args=(pending.popleft(),), daemon=True)
                    self.threads.append(thread)
                    thread.start()
                    running += 1
                while True:
                    if stop_all.marked(self.data_dir):
                        self._hold()
                    self._check_time()
                    try:
                        index, res = results.get(timeout=0.05)
                        break
                    except queue.Empty:
                        pass
                running -= 1
                if isinstance(res, BaseException):
                    raise res
                entry, (ok, session_id, error) = entries[index], res
                finished[index] = {"id": entry["id"], "ok": ok, "session_id": session_id, "error": error}
                self.items = before_items + [{"step": sid, "id": entries[i]["id"], "ok": finished[i]["ok"]}
                                             for i in sorted(finished)]
                self.agent_records = before_agents + [finished[i] for i in sorted(finished)]
                _patch(self.folder, agents=self.agent_records, sessions=list(self.attempts))
                done += 1
                if ok:
                    passed += 1
                    if entry.get("then"):
                        self._script(entry["then"], f"then-{entry['id']}", agent={"id": entry["id"], "step": sid})
                self._progress(sid, done, total)
                if not ok and entry.get("required"):
                    raise PackError(f"The required agent {entry['id']} failed: {error}")
            if not passed:
                raise PackError(f"Every agent of step {sid} failed.")
        except BaseException:
            self._halt()  # the agents still running are stopped before finally
            raise
        for thread in self.threads:
            thread.join()
        self.threads = []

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
        # a family becomes its approved id, unless the environment the agent gets maps it itself
        model = models.resolve(self._model(entry, spec), self.data_dir, self._environment(True))
        log = self.folder / "logs" / f"agent-{entry['id']}.log"
        error = None
        attempt = 0
        while attempt < AGENT_ATTEMPTS:
            attempt += 1
            self._hold()
            stops_before = stop_all.count(self.data_dir)
            self._check_time()
            self._check_budget()  # no agent starts once the cap is spent or the cost is unknown
            attempt_session = str(uuid.uuid4())
            cmd = agent_command(spec, self.pack, self.read_dirs, self.write_dir, attempt_session, model,
                                runner.claude_bin() or "claude", self._agent_budget())
            # kept before the attempt runs, so that a failed or stopped attempt is still priced
            self.live.add(attempt_session)
            self.attempts.append({"session": attempt_session, "mode": entry["id"], "stage": step["id"]})
            args = (cmd, entry["prompt"], self.workdir, self._environment(True), log,
                    min(self.deadline - time.monotonic(), runner.AGENT_TIMEOUT_S))
            outcome = None
            try:
                _, session_id = (run_agent(*args, owner=self) if self.agent_fn is run_agent
                                 else self.agent_fn(*args))
                outcome = (True, session_id, None)
            except (PackError, OSError) as exc:
                error = str(exc)
                self._log(f"agent {entry['id']} attempt {attempt} failed: {error}")
            finally:
                self.live.discard(attempt_session)
            self._check_budget()  # the attempt has ended: what it cost counts now
            if stop_all.cut_short(self.data_dir, self.project, stops_before):
                attempt -= 1  # its calls were refused while stopped: neither a result nor a failed try
                continue
            if outcome:
                return outcome
        return False, None, error


# ------------------------------------------------------------------ waiting


def run_cost(state: dict) -> tuple[float | None, int]:
    """(dollars, sessions not found) of every agent attempt of the run, failed ones and subagents included,
    priced from the transcripts as `runner.headless_costs` does. The dollars are None when nothing could be priced."""
    report = cost_report(state)
    return report["cost_usd"], report["cost_missing"]


def cost_report(state: dict) -> dict:
    """The cost of every agent attempt of the run (failed ones and subagents included), never counting an unknown
    session as free. A model with no price is priced as an estimate (the dearest model's rates). `cost_usd` is
    None only when nothing could be priced or no agent ran, and `cost_note` then says why. `_usd` is the exact sum."""
    sessions = [s["session"] for s in state.get("sessions") or []]
    if not sessions:
        return {"cost_usd": None, "cost_estimated_usd": 0.0, "cost_unknown": [], "cost_missing": 0,
                "cost_note": "no agent was started, so nothing was spent.", "_usd": Decimal(0)}
    priced = runner.price_sessions(sessions)
    unknown, estimated = priced["unknown"], priced["estimated"]
    notes = []
    if estimated:
        models = ", ".join(model_with_id(m) for m in runner.unpriced_models(estimated))
        notes.append(f"{len(estimated)} session(s) used a model with no price in rates.json"
                     f"{f', {models},' if models else ''} and are priced as an "
                     f"estimate at the dearest model's rates: {', '.join(estimated)}.")
    if unknown:
        notes.append(f"{len(unknown)} session(s) have no readable transcript, so the cost is at least this: "
                     f"{', '.join(unknown)}.")
    some = len(unknown) < len(set(sessions))
    if not some:
        notes.append("nothing could be priced, so there is no figure.")
    return {"cost_usd": float(priced["usd"]) if some else None,
            "cost_estimated_usd": float(priced["estimated_usd"]), "cost_unknown": unknown,
            "cost_missing": len(unknown), "cost_note": " ".join(notes) or None, "_usd": priced["usd"]}


def result_object(state: dict) -> dict:
    report = cost_report(state)
    stopped_by_budget = state["status"] == "stopped" and str(state.get("error") or "").startswith("budget:")
    return {"run_id": state["run_id"], "status": state["status"],
            "result": "stopped (budget)" if stopped_by_budget else state.get("result"),
            "error": state.get("error"),
            "agents": [{"id": a["id"], "ok": a["ok"], "session_id": a.get("session_id")}
                       for a in state.get("agents", [])],
            "max_usd": state.get("max_usd"), "spent_usd": state.get("spent_usd"),
            **{k: v for k, v in report.items() if not k.startswith("_")}}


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


def _command_line(pid: int) -> list[str] | None:
    """The arguments of a process, or None when it cannot be read (it is gone)."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        if raw:
            return [a for a in raw.decode(errors="replace").split("\0") if a]
    except OSError:
        pass
    try:
        r = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True,
                           timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.split() if r.returncode == 0 and r.stdout.strip() else None


def is_pack_run(pid: int, run_id: str) -> bool:
    """Whether the process is this run's own `pack-run` (process ids are reused)."""
    argv = _command_line(pid) or []
    return "pack-run" in argv and "--run" in argv and argv[argv.index("--run") + 1:][:1] == [run_id]


def stop(data_dir: Path, run_id: str, wait_s: float = STOP_WAIT_S) -> dict:
    """Stop a running run (SIGTERM to its pack-run process: its agents and scripts are killed, `finally` runs with
    status "stopped") and wait for it to end. Returns the result object; a run that is over is only reported."""
    folder = run_dir(data_dir, run_id)
    state = _load_state(folder)
    if state is None:
        raise PackError(f"No run {run_id}.")
    give_up = time.monotonic() + 5  # pack-start records the pid just after it starts the process
    while state["status"] == "running" and not state.get("pid") and time.monotonic() < give_up:
        time.sleep(0.05)
        state = _load_state(folder) or state
    pid = state.get("pid")
    if state["status"] == "running" and pid and is_pack_run(pid, run_id):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    return wait(data_dir, run_id, wait_s)
