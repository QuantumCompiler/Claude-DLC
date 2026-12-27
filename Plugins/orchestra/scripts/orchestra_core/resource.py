"""Orchestra Resource gate: how much heavy work the whole machine takes at once, across every session.

Pieces, all local and without model calls:
  detect_hardware  cores, RAM, free disk and GPU, cached in <machine dir>/hardware.json
  classify         which heavy class (xcodebuild, simulator, docker, node, tests, compile) a Bash command is
  default_cap      the cap a class gets from the hardware when its setting is 0
  load_check       reasons the machine is too loaded right now (memory, load average, disk)
  acquire/release  machine-wide slots: one lease file per running heavy job in <machine dir>/slots/<class>/
  wait_for_slot    poll for a slot up to a time limit

The machine dir (default ~/.claude/orchestra-machine) is shared by every session and every plugin install; it is
never the plugin data folder.

Standard library only. No model calls.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

CLASSES = ("xcodebuild", "simulator", "docker", "node", "tests", "compile")
DISK_CLASSES = {"xcodebuild", "simulator", "docker"}  # the classes the free-disk check applies to
DEFAULT_MACHINE_DIR = "~/.claude/orchestra-machine"
HARDWARE_MAX_AGE_S = 24 * 3600
POLL_S = 2.0
_GB = 1024 ** 3


class SlotError(Exception):
    """The slot files could not be read or written, so the number of running jobs is unknown."""


# ------------------------------------------------------------------ shell

def shell(argv: list[str], timeout: float = 8) -> str | None:
    """The one place a command is run: its stdout, or None when it failed. Tests pass their own `run`."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return done.stdout if done.returncode == 0 else None


def machine_dir(settings: dict, environ=None) -> Path:
    """ORCHESTRA_MACHINE_DIR (tests), else gates.resource.machine_dir, else ~/.claude/orchestra-machine."""
    environ = os.environ if environ is None else environ
    chosen = environ.get("ORCHESTRA_MACHINE_DIR") or settings.get("gates.resource.machine_dir") or DEFAULT_MACHINE_DIR
    return Path(chosen).expanduser()


def _int(text) -> int | None:
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return None


def _meminfo() -> dict:
    """/proc/meminfo as {name: bytes}; empty when it cannot be read."""
    out = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            name, _, rest = line.partition(":")
            number = _int(rest.split()[0]) if rest.split() else None
            if number is not None:
                out[name] = number * 1024
    except OSError:
        return {}
    return out


# ------------------------------------------------------------------ hardware

def _read_hardware(run, system: str) -> dict:
    if system == "darwin":
        cores = _int(run(["sysctl", "-n", "hw.ncpu"]))
        ram = _int(run(["sysctl", "-n", "hw.memsize"]))
        found = re.search(r"Chipset Model:\s*(.+)", run(["system_profiler", "SPDisplaysDataType"]) or "")
        gpu = found.group(1).strip() if found else None
    else:
        cores = os.cpu_count()
        ram = _meminfo().get("MemTotal")
        gpu = None
    return {"cores": cores, "ram_bytes": ram, "gpu": gpu}


def _boot_time(run) -> float | None:
    found = re.search(r"sec\s*=\s*(\d+)", run(["sysctl", "-n", "kern.boottime"]) or "")
    return float(found.group(1)) if found else None


def detect_hardware(machine_dir: Path, run=None, now: float | None = None, system: str | None = None) -> dict:
    """{cores, ram_bytes, disk_free_gb, gpu}; a field that cannot be read is None. Never raises."""
    run = run or shell
    now = time.time() if now is None else now
    system = system or sys.platform
    machine_dir = Path(machine_dir)
    cache = machine_dir / "hardware.json"
    fixed = None
    try:
        cached = json.loads(cache.read_text())
        boot = _boot_time(run) if system == "darwin" else None
        if (isinstance(cached, dict) and now - float(cached["t"]) < HARDWARE_MAX_AGE_S
                and (boot is None or float(cached["t"]) >= boot)):
            fixed = {key: cached.get(key) for key in ("cores", "ram_bytes", "gpu")}
    except (OSError, ValueError, KeyError, TypeError):
        fixed = None
    if fixed is None:
        try:
            fixed = _read_hardware(run, system)
        except Exception:  # detection is a nicety: every field is None rather than an error
            fixed = {"cores": None, "ram_bytes": None, "gpu": None}
        try:
            machine_dir.mkdir(parents=True, exist_ok=True)
            tmp = cache.with_suffix(".tmp")
            tmp.write_text(json.dumps({"t": now, **fixed}))
            os.replace(tmp, cache)
        except OSError:
            pass
    try:
        machine_dir.mkdir(parents=True, exist_ok=True)
        disk = round(shutil.disk_usage(machine_dir).free / 1e9, 1)
    except OSError:
        disk = None
    return {**fixed, "disk_free_gb": disk}


# ------------------------------------------------------------------ classes

_PREFIX = re.compile(r"^(?:\w+=\S*\s+|sudo\s+|time\s+|env\s+|nice\s+(?:-n\s*\d+\s+)?|caffeinate\s+(?:-\w+\s+)*)*")
_SPLIT = re.compile(r"&&|\|\||[;|&\n]")

DEFAULT_CLASSES = [
    r"xcodebuild:^(?:xcrun\s+)?xcodebuild\b",
    r"simulator:^xcrun\s+simctl\b|^open\s+(?:-\w+\s+)*-a\s+Simulator\b",
    r"docker:^docker(?:-compose)?\s+(?:compose\s+)?(?:build|buildx|run|up)\b",
    r"node:^(?:npm|pnpm|yarn)\s+(?:install|i|ci|add|build|test|run\s+(?:build|test))\b",
    r"tests:^(?:pytest|py\.test|swift\s+test|cargo\s+test|go\s+test|ctest|gradle|\./gradlew|gradlew)\b"
    r"|^python3?\s+-m\s+pytest\b",
    r"compile:^(?:make|ninja)\b|^cmake\s+--build\b",
]


def _class_patterns(classes) -> list[tuple[str, re.Pattern]]:
    out = []
    for item in (classes or DEFAULT_CLASSES):
        name, _, pattern = str(item).partition(":")
        name = name.strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or not pattern:
            continue
        try:
            out.append((name, re.compile(pattern, re.IGNORECASE)))
        except re.error:
            continue
    return out


def classify(command: str, classes=None) -> str | None:
    """The heavy class a Bash command belongs to, or None. `classes` is a list of "class:regex" (default built in).
    The command is split into segments (&&, ||, ;, |) and each is matched from its start, past env and sudo."""
    patterns = None
    for segment in _SPLIT.split(command or ""):
        text = _PREFIX.sub("", segment.strip(), count=1)
        if not text:
            continue
        if patterns is None:
            patterns = _class_patterns(classes)
        for name, regex in patterns:
            if regex.search(text):
                return name
    return None


def default_cap(cls: str, hw: dict) -> int:
    """The cap the hardware allows: xcodebuild and simulator RAM/16 GB (1 to 2), docker 2, the rest cores/4 (1 or more)."""
    if cls in ("xcodebuild", "simulator"):
        return max(1, min(2, int((hw.get("ram_bytes") or 0) // (16 * _GB))))
    if cls == "docker":
        return 2
    return max(1, int(hw.get("cores") or 0) // 4)


def cap_for(cls: str, hw: dict, settings: dict) -> int:
    """gates.resource.cap.<class>: 0 means the hardware default, any other number is used as is."""
    value = settings.get(f"gates.resource.cap.{cls}", 0)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else default_cap(cls, hw)


# ------------------------------------------------------------------ load

def _free_ram_pct(hw: dict, run, system: str) -> float | None:
    if system == "darwin":
        text = run(["vm_stat"])
        if not text:
            return None
        size = re.search(r"page size of (\d+) bytes", text)
        pages = {m.group(1).strip().lower(): int(m.group(2))
                 for m in re.finditer(r"^Pages ([^:]+):\s+(\d+)", text, re.MULTILINE)}
        free = pages.get("free", 0) + pages.get("inactive", 0)
        total = sum(pages.get(k, 0) for k in ("free", "active", "inactive", "speculative", "wired down",
                                              "occupied by compressor"))
        if size and hw.get("ram_bytes"):
            total = hw["ram_bytes"] / int(size.group(1))
        return 100.0 * free / total if total else None
    info = _meminfo()
    total = info.get("MemTotal")
    if not total:
        return None
    free = info.get("MemFree", 0) + info.get("Inactive", 0) if "MemAvailable" not in info else info["MemAvailable"]
    return 100.0 * free / total


def load_check(hw_now: dict, settings: dict, cls: str | None = None, run=None, system: str | None = None,
               fake: dict | None = None, notes: list | None = None) -> list[str]:
    """Reasons the machine is too loaded for a heavy job now; an empty list means fine. A reading that cannot be
    taken counts as fine and is added to `notes`; an exception in the checker counts as over the cap."""
    run = run or shell
    system = system or sys.platform
    notes = notes if notes is not None else []
    reasons: list[str] = []
    try:
        fake = fake or {}
        if fake.get("raise"):
            raise RuntimeError(str(fake["raise"]))
        min_ram = settings.get("gates.resource.min_free_ram_pct", 15)
        max_load = settings.get("gates.resource.max_load_x100", 150) / 100
        min_disk = settings.get("gates.resource.min_free_disk_gb", 15)
        free_pct = fake["free_ram_pct"] if "free_ram_pct" in fake else _free_ram_pct(hw_now, run, system)
        if free_pct is None:
            notes.append("free memory could not be read")
        elif free_pct < min_ram:
            reasons.append(f"free memory is {free_pct:.0f}% (needs {min_ram}%)")
        if "load_per_core" in fake:
            per_core = fake["load_per_core"]
        else:
            try:
                cores = hw_now.get("cores")
                per_core = os.getloadavg()[0] / cores if cores else None
            except (OSError, AttributeError):
                per_core = None
        if per_core is None:
            notes.append("load average could not be read")
        elif per_core > max_load:
            reasons.append(f"load is {per_core:.2f} per core (limit {max_load:.2f})")
        if cls is None or cls in DISK_CLASSES:
            disk = fake["free_disk_gb"] if "free_disk_gb" in fake else hw_now.get("disk_free_gb")
            if disk is None:
                notes.append("free disk could not be read")
            elif disk < min_disk:
                reasons.append(f"free disk is {disk:.0f} GB (needs {min_disk} GB)")
    except Exception as exc:  # a broken checker counts as over the cap
        reasons.append(f"the load check failed ({type(exc).__name__}: {exc})")
    return reasons


# ------------------------------------------------------------------ slots

_LEASE_ID = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)-[0-9a-f]{12}$")


def _slot_dir(machine_dir: Path, cls: str) -> Path:
    return Path(machine_dir) / "slots" / cls


def _alive(pid) -> bool:
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _read_lease(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _live_leases(folder: Path, now: float, prune: bool) -> list[dict]:
    """Leases that count: not past `expires` and with a live owner process. Others are deleted when `prune`."""
    live = []
    for path in sorted(folder.glob("*.json")):
        lease = _read_lease(path)
        if lease is None:  # unreadable: it counts until it is an hour old, so a half-written file is not ignored
            try:
                stale = now - path.stat().st_mtime > 3600
            except OSError:
                continue
            if not stale:
                live.append({"id": path.stem})
                continue
            ok = False
        else:
            try:
                ok = float(lease["expires"]) > now and _alive(lease.get("pid"))
            except (KeyError, TypeError, ValueError):
                ok = False
        if ok:
            live.append(lease)
        elif prune:
            with contextlib.suppress(OSError):
                path.unlink()
    return live


def active_count(machine_dir: Path, cls: str, now: float | None = None) -> int:
    """How many live leases a class holds (reads only, deletes nothing)."""
    try:
        return len(_live_leases(_slot_dir(machine_dir, cls), time.time() if now is None else now, False))
    except OSError:
        return 0


def acquire(machine_dir: Path, cls: str, owner: str, cap: int, lease_s: int = 1800, pid: int | None = None,
            now: float | None = None) -> str | None:
    """Take a slot: the lease id, or None when the class is at its cap. Count and create happen under one flock, so
    concurrent acquirers never exceed the cap. Raises SlotError when the slot files cannot be used."""
    now = time.time() if now is None else now
    folder = _slot_dir(machine_dir, cls)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        lock = os.open(folder / ".lock", os.O_CREAT | os.O_RDWR, 0o644)
    except OSError as exc:
        raise SlotError(f"cannot open the {cls} slot folder {folder}: {exc}") from exc
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if len(_live_leases(folder, now, True)) >= cap:
            return None
        lease_id = f"{cls}-{uuid.uuid4().hex[:12]}"
        lease = {"id": lease_id, "class": cls, "owner": owner, "pid": os.getppid() if pid is None else pid,
                 "started": now, "expires": now + lease_s}
        fd = os.open(folder / f"{lease_id}.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        try:
            os.write(fd, json.dumps(lease).encode())
        finally:
            os.close(fd)
        return lease_id
    except OSError as exc:
        raise SlotError(f"cannot count or create {cls} slots: {exc}") from exc
    finally:
        os.close(lock)  # closing the descriptor drops the flock


def _lease_path(machine_dir: Path, lease_id: str) -> Path | None:
    found = _LEASE_ID.match(lease_id or "")
    return _slot_dir(machine_dir, found.group(1)) / f"{lease_id}.json" if found else None


def lease_owner(machine_dir: Path, lease_id: str) -> str | None:
    """Who holds a lease; None when there is no such lease. SlotError on an id that is not one."""
    path = _lease_path(machine_dir, lease_id)
    if path is None:
        raise SlotError(f"not a lease id: {lease_id!r}")
    return (_read_lease(path) or {}).get("owner")


def release(machine_dir: Path, lease_id: str) -> bool:
    """Give a slot back. False when there was nothing to release."""
    path = _lease_path(machine_dir, lease_id)
    if path is None:
        return False
    try:
        path.unlink()
    except OSError:
        return False
    return True


def renew(machine_dir: Path, lease_id: str, lease_s: int = 1800, now: float | None = None) -> bool:
    """Push a lease's end time out again. False when the lease is gone."""
    path = _lease_path(machine_dir, lease_id)
    lease = _read_lease(path) if path else None
    if path is None or lease is None:
        return False
    lease["expires"] = (time.time() if now is None else now) + lease_s
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(lease))
        os.replace(tmp, path)
    except OSError:
        return False
    return True


def _owned(machine_dir: Path, owner: str) -> list[Path]:
    out = []
    for path in sorted((Path(machine_dir) / "slots").glob("*/*.json")):
        lease = _read_lease(path)
        if lease and lease.get("owner") == owner:
            out.append(path)
    return out


def release_owner(machine_dir: Path, owner: str) -> int:
    """Release every lease a session holds (Stop, SubagentStop). Returns how many were released."""
    n = 0
    for path in _owned(machine_dir, owner):
        with contextlib.suppress(OSError):
            path.unlink()
            n += 1
    return n


def renew_owner(machine_dir: Path, owner: str, lease_s: int = 1800, now: float | None = None) -> int:
    n = 0
    for path in _owned(machine_dir, owner):
        n += renew(machine_dir, path.stem, lease_s, now)
    return n


def wait_for_slot(machine_dir: Path, cls: str, owner: str, cap: int, lease_s: int, wait_s: float, check=None,
                  poll: float = POLL_S, sleep=time.sleep, clock=time.monotonic,
                  pid: int | None = None) -> tuple[str | None, str, float]:
    """Poll for a slot every `poll` seconds up to `wait_s`. Returns (lease id or None, why not, seconds waited).
    `check` is a function returning load reasons (empty = fine). May raise SlotError."""
    started = clock()
    while True:
        reasons = list(check()) if check else []
        reason = "; ".join(reasons)
        if not reasons:
            lease = acquire(machine_dir, cls, owner, cap, lease_s, pid)
            if lease:
                return lease, "", round(clock() - started, 1)
            n = active_count(machine_dir, cls)
            reason = f"queued behind {n} {cls} job{'s' if n != 1 else ''} (cap {cap})"
        elapsed = clock() - started
        if elapsed >= wait_s:
            return None, reason, round(elapsed, 1)
        sleep(min(poll, wait_s - elapsed))


# ------------------------------------------------------------------ leases by call

def call_key(payload: dict) -> str:
    """The file a lease is remembered under: the tool call's id, else the session."""
    ident = payload.get("tool_use_id")
    key = f"call-{ident}" if ident else f"session-{payload.get('session_id', 'unknown')}"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", key)


def remember(machine_dir: Path, key: str, data: dict) -> None:
    folder = Path(machine_dir) / "leases-by-call"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / key).write_text(json.dumps(data))


def forget_session(machine_dir: Path, session: str) -> None:
    """Drop every remembered call of a session (its leases are released by release_owner)."""
    for path in (Path(machine_dir) / "leases-by-call").glob("*"):
        try:
            if json.loads(path.read_text()).get("session") == session:
                path.unlink()
        except (OSError, ValueError, AttributeError):
            continue


def forget(machine_dir: Path, key: str) -> dict | None:
    """Remove and return what was remembered under a key; None when nothing was."""
    path = Path(machine_dir) / "leases-by-call" / key
    try:
        data = json.loads(path.read_text())
        path.unlink()
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None
