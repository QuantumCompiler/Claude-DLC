"""Gate settings ask you to confirm.

Every write of a settings file goes through `write`: it compares what is in force before and after, and asks first
when a gate is turned off or loosened, when who may merge changes, or when a project's looser value is accepted.

Standard library only.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from . import layers as layers_mod
from . import settings as settings_mod

TIMEOUT_S = 60
NO_DIALOG = "ORCHESTRA_NO_DIALOG"  # set by the test runners; it can only make the answer no
MAX_LINES = 6     # keys described; the rest are named
MAX_ITEMS = 4     # items of a list shown
ITEM_CHARS = 40
NAME_CHARS = 30
PATH_CHARS = 80
# JavaScript for /usr/bin/osascript. The message is its argument, never part of the script. 2 is
# LAPolicyDeviceOwnerAuthentication: Touch ID, or the Mac password.
SCRIPT = """
ObjC.import('Foundation');
ObjC.import('LocalAuthentication');
function run(argv) {
  const context = $.LAContext.alloc.init;
  if (!context.canEvaluatePolicyError(2, $())) return 'no';
  let answer = null;
  context.evaluatePolicyLocalizedReasonReply(2, argv[0], function (ok, error) { answer = ok ? 'yes' : 'no'; });
  const until = $.NSDate.dateWithTimeIntervalSinceNow(55);
  while (answer === null && until.timeIntervalSinceNow > 0) {
    $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.2));
  }
  return answer === 'yes' ? 'yes' : 'no';
}
"""

# gates.* keys with a stricter and a looser side, judged by settings._loosens.
DIRECTED = frozenset("gates." + name for name in (
    "pr.mode question.mode question.interrupt_on question.notify "
    "destructive.mode destructive.patterns destructive.script_patterns destructive.allow_in_worktree destructive.notify "
    "config.mode config.paths config.require_backup config.notify "
    "outward.mode outward.publish outward.post outward.message outward.other_repos outward.allow_repos outward.notify "
    "resource.mode resource.wait_seconds resource.at_cap resource.cap.xcodebuild resource.cap.simulator "
    "resource.cap.docker resource.cap.node resource.cap.tests resource.cap.compile resource.min_free_ram_pct "
    "resource.max_load_x100 resource.min_free_disk_gb resource.classes resource.machine_dir "
    "budget.mode budget.warn_at budget.cap_usd budget.at_cap budget.release_cap_usd "
    "plan_limit.mode plan_limit.five_hour_warn plan_limit.five_hour_stop plan_limit.weekly_warn "
    "plan_limit.weekly_stop plan_limit.at_stop plan_limit.stale_minutes "
    "mr.mode mr.who mr.require_ci_green mr.block_on_critical mr.require_review mr.device_checks_required "
    "mr.default_branches "
    "automation.mode automation.windows automation.quiet_hours automation.weekdays_only automation.applies_to "
    "concurrency.mode concurrency.max_sessions concurrency.max_writers_per_file concurrency.active_minutes "
    "concurrency.cleanup "
    "escalation.mode escalation.allow_step_up escalation.max_step_ups escalation.ask_above "
    "fix_round.mode fix_round.max_rounds fix_round.at_limit "
    "scope.mode scope.max_extra_files scope.max_changed_lines scope.at_limit").split())
# gates.* keys that let nothing more through, whatever their value.
HARMLESS = frozenset({"gates.question.route", "gates.question.digest_minutes"})
# Keys where every change asks: who may merge, and the classes of heavy work (the first match wins).
ANY_CHANGE = frozenset({"gates.mr.who", "gates.resource.classes"})
# Where asking you is looser than stopping, whatever a project file may set without a yes.
STRICTEST_FIRST = {"gates.budget.at_cap": settings_mod.PLAN_AT_STOP,
                   "gates.fix_round.at_limit": ("stop", "ask", "step_up")}

REFUSED = "Not confirmed on this Mac, so nothing changed. Gate settings now ask you to confirm."
BUSY = "Another settings change is waiting to be confirmed, so nothing changed."
MOVED = "The settings changed while waiting, so nothing changed. Try again."


class Refused(settings_mod.SettingsError):
    """A change that needs a yes did not get one. Nothing was written."""


if "unittest" in sys.modules:
    os.environ[NO_DIALOG] = "1"  # so that programs a test starts ask nothing either


def _under_test() -> bool:
    """Inside a test run, or a program one started: nothing is asked there, and the answer is no."""
    return "unittest" in sys.modules or bool(os.environ.get(NO_DIALOG))


def _osascript(argv: list) -> subprocess.CompletedProcess:
    """The one place a program is started to ask. Tests patch this or `ask`."""
    if _under_test():
        raise OSError("nothing is asked during tests")
    return subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL)


def ask(message: str) -> bool:
    """Ask the person at the Mac for Touch ID or the Mac password. Anything but a clear yes is no."""
    if sys.platform != "darwin":
        return False
    try:
        done = _osascript(["/usr/bin/osascript", "-l", "JavaScript", "-e", SCRIPT, message])
        return done.returncode == 0 and done.stdout.strip() == "yes"
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _flat(text: str) -> str:
    """On one line: no control characters, and every run of space is one space."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 3] + "..."


def name_words(folder) -> str:
    """A project folder's short name."""
    return _cut(_flat(Path(folder).resolve().name), NAME_CHARS)


def message_for(lines: list, head: str = "loosen Orchestra gate settings:") -> str:
    """`lines` is (key, words) pairs. Every key is named, with or without its words."""
    # macOS puts "osascript is trying to" in front of this
    shown = [f"{_flat(key)}: {_flat(words)}" for key, words in lines[:MAX_LINES]]
    rest = lines[MAX_LINES:]
    if rest:
        shown.append(f"and {len(rest)} more: " + ", ".join(_flat(key) for key, _ in rest))
    return head + "\n" + "\n".join(shown)


def _value_words(value) -> str:
    if isinstance(value, str):
        return json.dumps(_cut(_flat(value), ITEM_CHARS), ensure_ascii=False)
    return json.dumps(value)


def _items_words(items: list) -> str:
    words = ", ".join(_value_words(str(item)) for item in items[:MAX_ITEMS])
    return words + (f" and {len(items) - MAX_ITEMS} more" if len(items) > MAX_ITEMS else "")


def _change_words(before, after) -> str:
    if isinstance(before, list) and isinstance(after, list):
        parts = [f"{word} {len(items)}: {_items_words(items)}" for word, items in
                 (("removes", [v for v in before if v not in after]),
                  ("adds", [v for v in after if v not in before])) if items]
        return "; ".join(parts) or "changes the order"
    return f"{_value_words(before)} becomes {_value_words(after)}"


def _path_words(folder: str) -> str:
    """A project folder, with enough of its end to tell two apart."""
    text, home = _flat(str(folder)), str(Path.home())
    if text.startswith(home + os.sep):
        text = "~" + text[len(home):]
    return text if len(text) <= PATH_CHARS else "..." + text[-(PATH_CHARS - 3):]


def _covered(entries: list) -> set | None:
    """The minutes of a week the entries cover, or None when no entry can be read."""
    from . import automation  # late: only for its two settings

    parsed = automation._parse_all(entries, [], "")
    if not parsed:
        return None
    monday = datetime(2024, 1, 1)
    moments = ((m, monday + timedelta(minutes=m)) for m in range(7 * 1440))
    return {m for m, moment in moments if any(automation._covers(entry, moment) for _, entry in parsed)}


def _in_force(defaults: dict, user: dict, project: dict | None, project_dir: Path | None) -> tuple:
    """The saved values as they would come into force, without Autonomous Mode or the environment, and who may
    merge in effect."""
    layers = [("user", user, "user")]
    if project is not None:
        layers.append(("project", project, "project"))

    def accept(scope, key, value, current):
        return not (scope == "project" and settings_mod._pending(current, project_dir, key, value))

    values, sources, _ = layers_mod.overlay_values(defaults, layers, accept)
    from . import plan_limit  # late: only for its thresholds

    # a pair that does not fit together is not used as saved: judge the one that would be
    pairs = plan_limit.thresholds(values)[0]
    values = dict(values)
    for window, prefix, _ in plan_limit.WINDOWS:
        values[f"gates.plan_limit.{prefix}_warn"], values[f"gates.plan_limit.{prefix}_stop"] = pairs[window]
    # While who may merge is not set by you, the standing permission to merge counts as the loosest choice.
    unset = sources["gates.mr.who"] == "default" and values["conduct.merge_without_asking"]
    return values, "session_after_checks" if unset else values["gates.mr.who"]


def _guarded(key: str) -> bool:
    names = ("enabled", "flows.budget_usd", settings_mod.DRAFTER_MODE, settings_mod.WORKFLOWS,
             *settings_mod.RUN_LIMITS, *settings_mod.STANDING)
    return key in names or key.startswith("gates.")


def _needs_yes(key: str, before, after) -> bool:
    if before == after or not _guarded(key) or key == settings_mod.ACCEPTED_KEY or key in HARMLESS:
        return False
    if key in ANY_CHANGE or (key.startswith("gates.") and key not in DIRECTED):
        return True
    if key in STRICTEST_FIRST:
        return STRICTEST_FIRST[key].index(after) > STRICTEST_FIRST[key].index(before)
    if key == "flows.budget_usd":
        return after > before
    if key == "gates.automation.windows":
        # no window means always allowed
        was, now = _covered(before), _covered(after)
        return was is not None and (now is None or bool(now - was))
    if key == "gates.automation.quiet_hours":
        return bool((_covered(before) or set()) - (_covered(after) or set()))
    return settings_mod._loosens(key, before, after)


def loosened(before_files: tuple, after_files: tuple, project_dir: Path | None) -> list:
    """What a change lets through that was not let through before: (key, plain words), one for each key. Each
    argument is (your own saved values, the project's saved values or None)."""
    defaults = settings_mod.load_defaults()
    had = set(before_files[0].get(settings_mod.ACCEPTED_KEY, []))
    has = set(after_files[0].get(settings_mod.ACCEPTED_KEY, []))
    rest = [({k: v for k, v in user.items() if k != settings_mod.ACCEPTED_KEY}, project)
            for user, project in (before_files, after_files)]
    if has < had and rest[0] == rest[1]:
        return []  # taking back a yes and nothing else never asks
    contexts = [("for all projects", False)]
    if project_dir is not None:
        contexts.append((f"in {_cut(_flat(Path(project_dir).resolve().name), NAME_CHARS)}", True))
    found = {}  # key -> {words: [where]}
    for label, with_project in contexts:
        (before, who), (after, who_after) = (
            _in_force(defaults, user, project if with_project else None, project_dir)
            for user, project in (before_files, after_files))
        for key in defaults:
            if _needs_yes(key, before[key], after[key]):
                found.setdefault(key, {}).setdefault(_change_words(before[key], after[key]), []).append(label)
        # who may merge can loosen with no value changing: your own "Only me" is removed while the standing
        # permission to merge is on
        same = all(before[k] == after[k] for k in ("gates.mr.who", "conduct.merge_without_asking"))
        if same and settings_mod._loosens("gates.mr.who", who, who_after):
            words = f"who may merge: {_change_words(who, who_after)}"
            found.setdefault("gates.mr.who", {}).setdefault(words, []).append(label)
    lines = {key: "; ".join(f"{words} {' and '.join(places)}" for words, places in changes.items())
             for key, changes in found.items()}
    for entry in after_files[0].get(settings_mod.ACCEPTED_KEY, []):
        if entry not in had:
            folder, _, key = entry.rpartition(":")
            note = f"accepts whatever the project {_path_words(folder)} sets for it, now or later"
            lines[key] = f"{lines[key]}; {note}" if key in lines else note
    return list(lines.items())


@contextlib.contextmanager
def _writing(data_dir: Path):
    """One write at a time, for as long as it takes to compare and write."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with open(data_dir / "confirm.lock", "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


@contextlib.contextmanager
def _one_dialog(data_dir: Path):
    with open(data_dir / "dialog.lock", "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Refused(BUSY) from exc
        yield


@contextlib.contextmanager
def confirmed(data_dir: Path, message: str, refused: str = REFUSED):
    """Runs its body after a yes, one question at a time; raises Refused without one."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with _one_dialog(data_dir):
        if not ask(message):
            raise Refused(refused)
        yield


def _usable(content, defaults: dict) -> dict:
    """The values that would be read from a file holding this: a dict, its bytes, or None for no file."""
    if isinstance(content, bytes):
        try:
            content = json.loads(content.decode("utf-8"))
        except (ValueError, RecursionError):
            return {}
    if not isinstance(content, dict):
        return {}
    good = {}
    for key, value in content.items():
        if key not in defaults:
            continue
        try:
            settings_mod._check_type(key, value, defaults[key], "settings")
        except settings_mod.SettingsError:
            continue
        good[key] = settings_mod._whole(value, defaults[key])
    return good


def replace(data_dir: Path, project_dir: Path | None, path: Path, make) -> None:
    """The one way a settings file changes. `make` gives what the file will hold: a dict, bytes written as they
    are, or None to remove the file. It is called again after a yes."""
    defaults = settings_mod.load_defaults()
    user_path = data_dir / settings_mod.USER_SETTINGS_NAME
    project_path = None if project_dir is None else project_dir / settings_mod.PROJECT_SETTINGS_REL

    def plan():
        new = make()
        user = settings_mod._read_overrides(user_path, defaults)[0]
        project = None if project_path is None else settings_mod._read_overrides(project_path, defaults)[0]
        after_user = _usable(new, defaults) if path == user_path else user
        after_project = _usable(new, defaults) if path == project_path else project
        return new, loosened((user, project), (after_user, after_project), project_dir)

    # the write lock is never held while asking: a change that asks nothing goes through meanwhile
    with _writing(data_dir):
        new, lines = plan()
        if not lines:
            _put(path, new)
            return
    with confirmed(data_dir, message_for(lines)):
        with _writing(data_dir):
            new, again = plan()
            if again != lines:
                raise Refused(MOVED)
            _put(path, new)


def _put(path: Path, new) -> None:
    """Writes the file through a new file of its own name, so only the file named changes."""
    if new is None:
        path.unlink(missing_ok=True)
        return
    data = new if isinstance(new, bytes) else (json.dumps(new, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        found = os.lstat(path)
        mode = stat.S_IMODE(found.st_mode) if stat.S_ISREG(found.st_mode) else 0o600
    except FileNotFoundError:
        mode = 0o600
    handle, name = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as out:
            os.fchmod(out.fileno(), mode)
            out.write(data)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def write(data_dir: Path, project_dir: Path | None, path: Path, change) -> None:
    """`replace` for a change of values: `change` takes the file's values and gives the new ones."""
    defaults = settings_mod.load_defaults()
    replace(data_dir, project_dir, path, lambda: change(settings_mod._load_overrides(path, defaults)))
