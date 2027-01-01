"""Orchestra settings: defaults, overrides and the A/B switch.

Resolution order, later wins:
  1. config/settings.default.json in the plugin (every setting, with its default)
  2. <data folder>/settings.json              (user-wide overrides)
  3. <project>/.claude/orchestra.json         (per-project overrides)
  4. ORCHESTRA=on|off in the environment      ('enabled' only, one session)

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import compact, layers as layers_mod

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
DEFAULTS_FILE = PLUGIN_ROOT / "config" / "settings.default.json"
MANIFEST_FILE = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"

USER_SETTINGS_NAME = "settings.json"
PROJECT_SETTINGS_REL = Path(".claude") / "orchestra.json"

_ON = {"1", "on", "true", "yes"}
_OFF = {"0", "off", "false", "no"}

# Settings shown but not saved from /orchestra:settings: they only describe what an agent file pins.
READONLY = {"playbook.inventory_model", "playbook.draft_model"}


class SettingsError(Exception):
    """A settings file is damaged or names a setting that does not exist."""


def plugin_version() -> str:
    return json.loads(MANIFEST_FILE.read_text())["version"]


def load_defaults() -> dict:
    data = json.loads(DEFAULTS_FILE.read_text())
    return {key: spec["default"] for key, spec in data["settings"].items()}


# Whole-number settings where 0 would make no sense (a flow could never start or never run a step).
AT_LEAST_ONE = {"flows.max_depth", "flows.max_steps", "flows.budget_usd", "nest.parallel_drafters",
                "nest.batch_max_jobs", "nest.lead_refresh_percent"}


# Gate modes, loosest first: a lower position lets more through.
MODES = ("off", "warn", "ask", "enforce")
GATES = ("question", "budget", "plan_limit", "mr", "outward", "destructive", "automation", "concurrency",
         "config", "escalation", "fix_round", "scope", "resource", "pr")
NOTIFY = ("conductor", "session", "digest", "none")
OUTWARD_ACTIONS = ("deny", "ask", "allow")  # strictest first
AT_CAP_ACTIONS = ("ask", "refuse", "wait")
AT_CAP_STRICTEST_FIRST = ("refuse", "wait", "ask")  # wait never asks, so it lets less through than ask
CLEANUP_ACTIONS = ("off", "report")  # loosest first
MR_WHO = ("user", "conductor", "session_after_checks")  # strictest first: the last lets the session merge itself
SCOPE_AT_LIMIT = ("stop", "ask")  # strictest first
PLAN_AT_STOP = ("stop", "finish_stage", "ask")  # strictest first
# Plan-limit percentages: a higher one warns or stops later, so it lets more through.
_PLAN_MORE_LOOSER = {"gates.plan_limit.five_hour_warn", "gates.plan_limit.five_hour_stop",
                     "gates.plan_limit.weekly_warn", "gates.plan_limit.weekly_stop"}

# Text settings that take one of a few words.
CHOICES = {
    "display.unit": ("api", "usage"),
    "display.period": ("year", "month", "day", "hour", "run"),
    **{f"gates.{gate}.mode": MODES for gate in GATES},
    "gates.pr.mode": ("off", "ask"),  # opens freely, or asks first
    **{f"gates.{gate}.notify": NOTIFY for gate in ("question", "outward", "destructive", "config")},
    "gates.question.route": ("conductor", "session", "digest"),
    **{f"gates.outward.{field}": OUTWARD_ACTIONS for field in ("publish", "post", "message", "other_repos")},
    "gates.resource.at_cap": AT_CAP_ACTIONS,
    "gates.concurrency.cleanup": CLEANUP_ACTIONS,
    "gates.mr.who": MR_WHO,
    "gates.scope.at_limit": SCOPE_AT_LIMIT,
    "gates.plan_limit.at_stop": ("ask", "finish_stage", "stop"),
    "gates.budget.at_cap": ("ask", "finish_stage", "stop"),
    "gates.fix_round.at_limit": ("step_up", "ask", "stop"),
    "gates.escalation.ask_above": ("never", "step_up"),
    **{f"nest.{role}_family": ("haiku", "sonnet", "opus", "fable") for role in ("conductor", "lead", "drafter")},
    "nest.drafter_permission_mode": ("acceptEdits", "default", "bypassPermissions"),
    "nest.drafting": ("agents", "sessions"),
    "nest.workflows": ("off", "on"),
    "personas.owns_mode": ("off", "warn", "enforce"),  # loosest first
    "conduct.pr_per": ("release", "job"),
}
# The cost gates' choices, strictest first: a project that moves toward no asking lets more through.
COST_ASK_ORDER = {"gates.budget.at_cap": ("ask", "finish_stage", "stop"),
                  "gates.fix_round.at_limit": ("ask", "stop", "step_up"),
                  "gates.escalation.ask_above": ("step_up", "never")}
# Whole-number settings with an upper bound (the engine steps up at most once).
AT_MOST = {"gates.escalation.max_step_ups": 1, "nest.lead_refresh_percent": 100}
# Where 0 means none or "use the run's own limit" and so is the loosest value, like playbook.max_usd.
_ZERO_LOOSEST = {"playbook.max_usd", "gates.scope.max_changed_lines", "gates.budget.cap_usd",
                 "gates.fix_round.max_rounds", "gates.budget.release_cap_usd"}

# The user's own list of project overrides they said yes to: "<project key>:<setting key>".
ACCEPTED_KEY = "gates.accepted_project_overrides"

# Lists that only guard when long: a project that drops an item loosens the gate.
_GUARD_LISTS = {"gates.destructive.patterns", "gates.destructive.script_patterns", "gates.config.paths", "gates.resource.classes",
                "gates.automation.quiet_hours", "gates.automation.applies_to", "gates.mr.device_checks_required",
                "gates.mr.default_branches"}
# Resource is machine-wide: a project may only tighten it. Whole numbers where more lets more through ...
_RESOURCE_MORE_LOOSER = {"gates.resource.wait_seconds", "gates.resource.max_load_x100"}
# ... and where less does.
_RESOURCE_LESS_LOOSER = {"gates.resource.min_free_ram_pct", "gates.resource.min_free_disk_gb"}
# Lists of things let through: a project that adds an item loosens the gate.
_ALLOW_LISTS = {"gates.outward.allow_repos"}
# Switches and the value that lets more through.
_LOOSE_SWITCH = {"playbook.confirm_step_up": False, "gates.destructive.allow_in_worktree": True, "gates.config.require_backup": False,
                 "gates.question.interrupt_on": False, "gates.automation.weekdays_only": False,
                 "gates.mr.require_ci_green": False, "gates.mr.block_on_critical": False,
                 "gates.mr.require_review": False, "gates.escalation.allow_step_up": True,
                 "conduct.merge_without_asking": True, "conduct.start_next_without_asking": True}
# The standing permissions: a project file turns one on only with the user's yes.
STANDING = ("conduct.merge_without_asking", "conduct.start_next_without_asking")


def project_key(project_dir: Path) -> str:
    """The key a project goes by in the accepted list: its resolved folder."""
    return str(Path(project_dir).resolve())


def _loosens(key: str, base, value) -> bool:
    """Whether a project's value lets more through than the value it would replace."""
    if key == "enabled":
        return value is False and base is True
    if key == DRAFTER_MODE:
        return value == "bypassPermissions" and base != value
    if key == WORKFLOWS:
        return value == "on" and base != value
    if key.endswith(".notify") and key in CHOICES:
        return value == "none" and base != "none"
    if key.endswith(".mode") and key in CHOICES:
        return MODES.index(value) < MODES.index(base)
    if key == "personas.owns_mode":
        return CHOICES[key].index(value) < CHOICES[key].index(base)
    if CHOICES.get(key) == OUTWARD_ACTIONS:
        return OUTWARD_ACTIONS.index(value) > OUTWARD_ACTIONS.index(base)
    if key == "gates.resource.at_cap":
        return AT_CAP_STRICTEST_FIRST.index(value) > AT_CAP_STRICTEST_FIRST.index(base)
    if key.startswith("gates.resource.cap."):
        # 0 means the hardware default, which a setting cannot compare: only 1 (the smallest cap) is surely tighter
        if value == base:
            return False
        if value == 0:
            return True
        return value != 1 if base == 0 else value > base
    if key in _RESOURCE_MORE_LOOSER:
        return value > base
    if key in _RESOURCE_LESS_LOOSER:
        return value < base
    if key == "gates.resource.machine_dir":
        return value != base  # a project must not point the slots somewhere nobody else counts
    if key == "gates.concurrency.cleanup":
        return CLEANUP_ACTIONS.index(value) < CLEANUP_ACTIONS.index(base)
    if key in ("gates.concurrency.max_sessions", "gates.concurrency.max_writers_per_file"):
        # 0 means no check: it is the loosest value, and nothing is looser than it
        if value == base or base == 0:
            return False
        return value == 0 or value > base
    if key == "gates.concurrency.active_minutes":
        return value < base  # a shorter memory counts fewer sessions and forgets edits sooner
    if key == "gates.mr.who":
        return MR_WHO.index(value) > MR_WHO.index(base)
    if key == "gates.scope.at_limit":
        return SCOPE_AT_LIMIT.index(value) > SCOPE_AT_LIMIT.index(base)
    if key == "gates.plan_limit.at_stop":
        return PLAN_AT_STOP.index(value) > PLAN_AT_STOP.index(base)
    if key in _PLAN_MORE_LOOSER:
        return value > base
    if key == "gates.plan_limit.stale_minutes":
        return value < base  # a reading is ignored sooner, so the gate is silent more often
    if key in COST_ASK_ORDER:
        return COST_ASK_ORDER[key].index(value) > COST_ASK_ORDER[key].index(base)
    if key == "gates.budget.warn_at":
        # a base percent that no value reaches in time: the notice comes later, or never
        try:
            low = [int(v) for v in value]
            return any(not any(v <= int(b) for v in low) for b in base)
        except (TypeError, ValueError):
            return False
    if key == "gates.escalation.max_step_ups":
        return value > base
    if key in _ZERO_LOOSEST:
        # 0 means no limit: the loosest value, and nothing is looser than it
        if value == base or base == 0:
            return False
        return value == 0 or value > base
    if key == "gates.scope.max_extra_files":
        return value > base
    if key == "gates.automation.windows":
        # empty means always allowed: dropping every window, or adding one, lets more through
        if not base:
            return False
        return not value or any(item not in base for item in value)
    if key in _GUARD_LISTS:
        return any(item not in value for item in base)
    if key in _ALLOW_LISTS:
        return any(item not in base for item in value)
    if key in _LOOSE_SWITCH:
        return value == _LOOSE_SWITCH[key] and base != value
    return False


def kind(default) -> str:
    """bool, int, list (of text) or str: a setting's type, read from its default."""
    if isinstance(default, bool):
        return "bool"
    if isinstance(default, int):
        return "int"
    if isinstance(default, list):
        return "list"
    return "str"


def _whole(value, default):
    """3.0 written for a whole-number setting is 3."""
    if kind(default) == "int" and isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _percents(value: list) -> bool:
    try:
        levels = [int(v.strip()) for v in value]
    except ValueError:
        return False
    return bool(levels) and 1 <= levels[0] and levels[-1] <= 99 and all(a < b for a, b in zip(levels, levels[1:]))


def _check_type(key: str, value, default, where: str) -> None:
    want = kind(default)
    value = _whole(value, default)
    ok = {
        "bool": isinstance(value, bool),
        "int": isinstance(value, int) and not isinstance(value, bool) and value >= 0,
        "list": isinstance(value, list) and all(isinstance(v, str) for v in value),
        "str": isinstance(value, str) and value.strip() != "",
    }[want]
    least = 1 if key in AT_LEAST_ONE else 0
    if ok and want == "int" and value < least:
        ok = False
    if ok and want == "int" and key in AT_MOST and value > AT_MOST[key]:
        raise SettingsError(f"{where}: {key} must be a whole number from {least} to {AT_MOST[key]}, "
                            f"not {json.dumps(value)}")
    if ok and key in compact.KEYS.values() and not compact.allowed(value):
        raise SettingsError(f"{where}: {key} must be {compact.OWN} (Claude's own) or {compact.LEAST} or more, "
                            f"not {json.dumps(value)}")
    if ok and key == "gates.budget.warn_at" and not _percents(value):
        raise SettingsError(f"{where}: {key} must be whole percents from 1 to 99, ascending, not {json.dumps(value)}")
    if ok and key in CHOICES and value not in CHOICES[key]:
        raise SettingsError(f"{where}: {key} must be {' or '.join(CHOICES[key])}, not {json.dumps(value)}")
    if not ok:
        wanted = {"bool": "true or false", "int": f"a whole number, {least} or more",
                  "list": "a list of text", "str": "non-empty text"}[want]
        raise SettingsError(f"{where}: {key} must be {wanted}, not {json.dumps(value)}")


def parse_value(key: str, text: str):
    """A value typed into /orchestra:settings, as the setting's own type. Raises SettingsError."""
    defaults = load_defaults()
    if key not in defaults:
        raise SettingsError(f"{key} is not an Orchestra setting")
    want = kind(defaults[key])
    raw = text.strip()
    if want == "bool":
        if raw.lower() not in _ON | _OFF:
            raise SettingsError(f"{key} must be on or off, not {text!r}")
        return raw.lower() in _ON
    if want == "int":
        least = 1 if key in AT_LEAST_ONE else 0
        if raw.endswith(".0"):
            raw = raw[:-2]
        if not raw.isdigit() or int(raw) < least:
            raise SettingsError(f"{key} must be a whole number, {least} or more, not {text!r}")
        if key in AT_MOST and int(raw) > AT_MOST[key]:
            raise SettingsError(f"{key} must be a whole number from {least} to {AT_MOST[key]}, not {text!r}")
        if key in compact.KEYS.values() and not compact.allowed(int(raw)):
            raise SettingsError(f"{key} must be {compact.OWN} (Claude's own) or {compact.LEAST} or more, not {text!r}")
        return int(raw)
    if want == "list":
        if key == AGENT_RULES:  # paragraphs, which hold commas: a JSON list, or else one paragraph
            try:
                parts = json.loads(raw) if raw.startswith("[") else ([raw] if raw else [])
            except ValueError:
                raise SettingsError(f"{key} must be a JSON list of text, or one paragraph") from None
            if not (isinstance(parts, list) and all(isinstance(p, str) for p in parts)):
                raise SettingsError(f"{key} must be a JSON list of text, or one paragraph")
            return parts
        parts = [part.strip() for part in raw.split(",") if part.strip()]
        if key == "gates.budget.warn_at" and not _percents(parts):
            raise SettingsError(f"{key} must be whole percents from 1 to 99, ascending, not {text!r}")
        return parts
    if not raw:
        raise SettingsError(f"{key} cannot be empty")
    if key in CHOICES and raw not in CHOICES[key]:
        raise SettingsError(f"{key} must be {' or '.join(CHOICES[key])}, not {text!r}")
    return raw


def _load_overrides(path: Path, known: dict) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise SettingsError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SettingsError(f"{path} must hold a JSON object of setting: value pairs")
    unknown = sorted(k for k in data if k not in known)
    if unknown:
        raise SettingsError(f"{path} names unknown settings: {', '.join(unknown)}")
    for key, value in data.items():
        _check_type(key, value, known[key], str(path))
    return {key: _whole(value, known[key]) for key, value in data.items()}


# Settings that decide whether a paid run has a dollar limit: a run does not start while one of them is wrong.
SPEND_KEYS = {"playbook.max_usd", "gates.budget.cap_usd", "gates.budget.mode", "flows.budget_usd"}


def _spends(key: str) -> bool:
    """A limit's own key, or an unknown one that looks meant as a limit (misspelt, or written as nested objects)."""
    return key in SPEND_KEYS or "usd" in key or "budget" in key or key in ("playbook", "gates", "flows")


def _problem(path, key, what, data=None) -> dict:
    try:
        stat = os.stat(path)
        stamp = f"{stat.st_mtime_ns}:{stat.st_size}"
    except (OSError, TypeError):
        stamp = ""
    return {"file": str(path), "setting": key, "what": what, "stamp": stamp,
            "spend": key is None or _spends(key)}


def _read_overrides(path: Path, known: dict) -> tuple[dict, list]:
    """One file's usable values and what is wrong with the rest. A bad setting costs only itself; a file that
    cannot be read as a JSON object is skipped whole. Never raises, never rewrites the file."""
    try:
        if not path.is_file():
            return {}, []
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        return {}, [_problem(path, None, f"cannot be read ({type(exc).__name__})")]
    except (ValueError, RecursionError) as exc:
        return {}, [_problem(path, None, f"is not valid JSON ({exc})")]
    if not isinstance(data, dict):
        return {}, [_problem(path, None, "does not hold a JSON object of setting: value pairs")]
    good, problems = {}, []
    for key, value in data.items():
        if key not in known:
            problems.append(_problem(path, key, "is not an Orchestra setting"))
            continue
        try:
            _check_type(key, value, known[key], str(path))
        except SettingsError as exc:
            problems.append(_problem(path, key, str(exc).split(f"{key} ", 1)[-1]))
            continue
        good[key] = _whole(value, known[key])
    return good, problems


def warning(problem: dict) -> str:
    """One problem as the user reads it: the file, the setting, what is wrong and what is used instead."""
    if problem["setting"] is None:
        return (f"{problem['file']} {problem['what']}: the whole file is skipped until it is fixed; "
                "your other settings file and the defaults apply.")
    name = f"{problem['file']}: {problem['setting']} {problem['what']}"
    if "using" not in problem:
        return f"{name}; it is ignored."
    return f"{name}; using {json.dumps(problem['using'])} ({problem['from']}) until it is fixed."


def spend_refusal(problems: list) -> str | None:
    """Why a paid run may not start: a spending limit, or a file that may hold one, is wrong. None when fine."""
    bad = [warning(p) for p in problems if p["spend"]]
    if not bad:
        return None
    return ("a spending limit cannot be read, and Orchestra will not run without it. Fix it, or give --max-usd. "
            + " ".join(bad))


def resolve_data_dir(explicit: str | None = None) -> Path:
    """The plugin's data folder, as Claude Code provides it (CLAUDE_PLUGIN_DATA)."""
    value = explicit or os.environ.get("CLAUDE_PLUGIN_DATA")
    if not value:
        raise SettingsError(
            "No data folder: Claude Code did not provide CLAUDE_PLUGIN_DATA and no --data was given."
        )
    path = Path(value).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


# Settings outside gates.* that a project file may tighten but not loosen, like a gate.
RUN_LIMITS = ("playbook.max_usd", "playbook.confirm_step_up", "personas.owns_mode")
# Likewise outside gates.*: a project file that turns bypass on for Drafters waits for the user's yes.
DRAFTER_MODE = "nest.drafter_permission_mode"
# Likewise: a project file that lets a Lead draft with a Workflow waits for the user's yes.
WORKFLOWS = "nest.workflows"
# Paragraphs every drafting agent's prompt holds: a project file's are added to yours.
AGENT_RULES = "nest.agent_rules"


# Whether a project file's value is ignored for now: it loosens a gate and the user has not said yes.
# The accepted list itself is the user's alone.
def _pending(settings: dict, project_dir: Path, key: str, value) -> bool:
    if key == ACCEPTED_KEY:
        return True
    if key not in ("enabled", DRAFTER_MODE, WORKFLOWS, *RUN_LIMITS, *STANDING) and not key.startswith("gates."):
        return False
    if f"{project_key(project_dir)}:{key}" in settings.get(ACCEPTED_KEY, []):
        return False
    return _loosens(key, settings[key], value)


def waiting_lines(pending: list, project_dir: Path) -> list:
    """One line for each standing permission a project file turns on that waits for the user's yes."""
    return [f"{key}: this project's settings file turns it on. It is not in force until the user's yes: they accept "
            f"it on the app's Gates page on their Mac, or add '{project_key(project_dir)}:{key}' to {ACCEPTED_KEY} in "
            "their own settings file."
            for key in STANDING if key in pending]


def for_phone(described: dict) -> dict:
    """What `describe` gives, as the phone gets it: no standing permission is shown as waiting for a yes."""
    rows = [{**{k: v for k, v in row.items() if k != "pending_value"}, "pending": False}
            if row["key"] in STANDING else row for row in described["settings"]]
    return {**described, "settings": rows}


def load(data_dir: Path, project_dir: Path | None = None, environ=None, overlaid: bool = True) -> dict:
    """Return the effective settings, where each came from, and the project overrides waiting for a yes.

    With a project folder, the values are those in effect: the project's Autonomous Mode lies over the saved gates
    (autonomous.py). `overlaid=False` gives the saved values, for showing and for anything that compares them. Nothing
    loaded with the overlay is ever written back to a settings file."""
    environ = os.environ if environ is None else environ
    defaults = load_defaults()
    user, problems = _read_overrides(data_dir / USER_SETTINGS_NAME, defaults)
    layers = [("user", user, f"user ({data_dir / USER_SETTINGS_NAME})")]
    if project_dir is not None:
        path = project_dir / PROJECT_SETTINGS_REL
        project, more = _read_overrides(path, defaults)
        problems += more
        layers.append(("project", project, f"project ({path})"))

    def accept(scope, key, value, current):
        return not (scope == "project" and _pending(current, project_dir, key, value))

    settings, sources, pending = layers_mod.overlay_values(defaults, layers, accept)
    if len(layers) > 1 and AGENT_RULES in layers[1][1]:  # a project adds to your paragraphs and drops none
        settings[AGENT_RULES] = list(dict.fromkeys([*user.get(AGENT_RULES, []), *layers[1][1][AGENT_RULES]]))

    switch = environ.get("ORCHESTRA", "").strip().lower()
    if switch in _ON | _OFF:
        settings["enabled"] = switch in _ON
        sources["enabled"] = f"environment (ORCHESTRA={switch})"
    elif switch:
        problems.append({"file": "The environment", "setting": "ORCHESTRA", "stamp": switch, "spend": False,
                         "what": f"is {switch!r}, not on or off"})

    for problem in problems:
        key = problem["setting"]
        if key in settings:
            source = sources[key]
            problem["using"] = settings[key]
            problem["from"] = "your own setting" if source.startswith("user") else (
                "the default" if source == "default" else "the other file")

    if overlaid and project_dir is not None:
        from . import autonomous  # late: it reads this module

        settings, changed = autonomous.apply(data_dir, project_dir, settings)
        sources.update({key: autonomous.SOURCE for key in changed})

    return {"values": settings, "sources": sources, "pending": pending, "problems": problems}


def _scope_path(data_dir: Path, project_dir: Path | None, scope: str) -> Path:
    if scope == "user":
        return data_dir / USER_SETTINGS_NAME
    if scope == "project":
        if project_dir is None:
            raise SettingsError("no project folder to save project settings in")
        return project_dir / PROJECT_SETTINGS_REL
    raise SettingsError(f"scope must be user or project, not {scope!r}")


def _as_text(value) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


def _model_options(data_dir: Path) -> list[dict]:
    """The choices of a *_model setting: each family's approved model, then every priced id."""
    from . import ledger, models  # only describe() needs them
    from .model_names import model_name  # a copy: Shared/models/sync.py writes it

    approved = models.approved(data_dir)
    options = []
    for family in models.FAMILIES:
        name, title = model_name(approved[family]), family.capitalize()
        options.append({"value": family, "label": f"{title}: approved ({name.removeprefix(title + ' ')})"})
    try:
        ids = list(ledger.load_rates()["models"])
    except ledger.LedgerError:
        ids = list(approved.values())
    return options + [{"value": i, "label": model_name(i)} for i in ids]


def _with_value(options: list[dict], value: str) -> list[dict]:
    """The options, with the value in force added when it is none of them."""
    if any(o["value"] == value for o in options):
        return options
    from .model_names import model_name

    return [{"value": value, "label": model_name(value) if value else "The calling session's model"}, *options]


def describe(data_dir: Path, project_dir: Path | None = None, environ=None) -> dict:
    """Every setting with its saved value in force, default, source, each scope's override and its comment. What
    Autonomous Mode changes while it is on is not shown here: these are the values the user saved."""
    environ = os.environ if environ is None else environ
    loaded = load(data_dir, project_dir, environ, overlaid=False)
    spec = json.loads(DEFAULTS_FILE.read_text())["settings"]
    defaults = load_defaults()
    user = _read_overrides(data_dir / USER_SETTINGS_NAME, defaults)[0]
    project = _read_overrides(project_dir / PROJECT_SETTINGS_REL, defaults)[0] if project_dir else {}
    switch = environ.get("ORCHESTRA", "").strip().lower()
    rows = [{
        "key": key,
        "kind": kind(entry["default"]),
        "value": loaded["values"][key],
        "default": entry["default"],
        "source": loaded["sources"][key],
        "user": user.get(key),
        "project": project.get(key),
        "pending": key in loaded["pending"],
        **({"pending_value": _as_text(project.get(key))} if key in loaded["pending"] else {}),
        "readonly": key in READONLY,
        "comment": entry["comment"],
        **({"choices": list(CHOICES[key])} if key in CHOICES else {}),
    } for key, entry in spec.items()]
    options = _model_options(data_dir)
    for row in rows:
        if row["key"].endswith("_model"):
            row["options"] = _with_value(options, row["value"])
    return {
        "scopes": {"user": str(data_dir / USER_SETTINGS_NAME),
                   "project": str(project_dir / PROJECT_SETTINGS_REL) if project_dir else None},
        "environment": f"ORCHESTRA={switch}" if switch else None,
        "problems": [warning(p) for p in loaded["problems"]],
        "settings": rows,
    }


def accept_project_override(data_dir: Path, project_dir: Path, key: str) -> Path:
    """Record the user's yes to one project override, in the user's own file."""
    path = data_dir / USER_SETTINGS_NAME
    defaults = load_defaults()
    gate = key in ("enabled", "personas.owns_mode", DRAFTER_MODE, WORKFLOWS, *STANDING) or key.startswith("gates.")
    if not gate or key not in defaults or key == ACCEPTED_KEY:
        raise SettingsError(f"{key} is not a gate setting a project can override")
    entry = f"{project_key(project_dir)}:{key}"
    return _write_accepted(data_dir, project_dir, lambda had: had if entry in had else [*had, entry])


def _write_accepted(data_dir: Path, project_dir: Path, change) -> Path:
    """`change` takes the accepted list and gives the new one."""
    from . import confirm  # late: it reads this module

    path = data_dir / USER_SETTINGS_NAME
    confirm.write(data_dir, project_dir, path,
                  lambda current: {**current, ACCEPTED_KEY: change(list(current.get(ACCEPTED_KEY, [])))})
    return path


def accept_overrides(data_dir: Path, project_dir: Path, keys: list) -> Path:
    """Record the user's yes to project overrides that are pending right now, in the user's own file."""
    pending = load(data_dir, project_dir)["pending"]
    for key in keys:
        if key == ACCEPTED_KEY or key not in pending:
            raise SettingsError(f"{key} is not waiting for your yes in this project")
    entries = [f"{project_key(project_dir)}:{key}" for key in keys]
    return _write_accepted(data_dir, project_dir,
                           lambda had: list(dict.fromkeys([*had, *entries])))


def revoke_overrides(data_dir: Path, project_dir: Path, keys: list) -> Path:
    """Take back the user's yes to project overrides."""
    gone = {f"{project_key(project_dir)}:{key}" for key in keys}
    return _write_accepted(data_dir, project_dir, lambda had: [entry for entry in had if entry not in gone])


def save(data_dir: Path, project_dir: Path | None, scope: str, values: dict, resets: list) -> Path:
    """Write typed values into one scope's file and drop the reset keys, all or nothing."""
    path = _scope_path(data_dir, project_dir, scope)
    defaults = load_defaults()
    for key in [*values, *resets]:
        if key not in defaults:
            raise SettingsError(f"{key} is not an Orchestra setting")
        if key in READONLY:
            raise SettingsError(f"{key} is informational: change the model in the agent's file instead")
    parsed = {key: parse_value(key, text) for key, text in values.items()}
    from . import confirm  # late: it reads this module

    confirm.write(data_dir, project_dir, path,
                  lambda current: {**{k: v for k, v in current.items() if k not in resets}, **parsed})
    changed = {**{k: json.dumps(v) for k, v in parsed.items()}, **{k: "its default" for k in resets}}
    changed = {k: v for k, v in changed.items() if k in ("enabled", "app.phone_stop") or k.startswith("gates.")}
    if changed:
        from . import approvals  # late: only some settings are recorded

        with approvals.locked(data_dir) as (_, add):
            if parsed.get("gates.budget.release_cap_usd", 0) > 0:
                # when it was set: a budget per release with no release start counts from the first of these
                mark = {"kind": "release_cap", "scope": scope}
                if scope == "project":
                    from . import autonomous

                    who = autonomous._who(project_dir)
                    mark.update(key=who[0], common=who[1], project=str(project_dir))
                add(mark)
            for key, value in changed.items():
                add({"kind": "setting", "key": key, "value": value[:120], "scope": scope})
    return path
