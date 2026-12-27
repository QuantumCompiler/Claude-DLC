"""What a persona owns (`persona.json` `owns`), and what a run of one of its routines changed outside it.

A run takes a snapshot of its repository when it starts and compares when it ends: files that already differed from
HEAD then, and are still as they were, are not the run's. A file the run may change matches one of the persona's `owns`
globs or is one the user named for the run, both by the path git gives and by the real path behind it. The setting
`personas.owns_mode` is off, warn (report, the default) or enforce (the run fails); a run can require enforce. An
enforced run whose check cannot run fails.

Standard library only. No model calls."""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import subprocess
from pathlib import Path

from . import personas, routines

SETTING = "personas.owns_mode"
ENFORCE = "enforce"
MAX_SHOWN = 20


class OwnsError(Exception):
    """The check cannot run."""


def _git(root: Path, *args: str) -> str:
    try:
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OwnsError(f"git {args[0]} did not run: {exc}") from None
    if p.returncode != 0:
        raise OwnsError(f"git {args[0]} failed: {p.stderr.decode(errors='replace').strip()[:300]}")
    return os.fsdecode(p.stdout)


def _sig(root: Path, path: str) -> str | None:
    """What is at `path` now, as a text that changes when it does; None when nothing is."""
    p = root / path
    try:
        if p.is_symlink():
            return "link:" + os.readlink(p)
        if p.is_dir():  # a submodule or a repository inside this one
            if not (p / ".git").exists():
                return None
            inner = _git(p, "rev-parse", "HEAD") + "".join(
                f"{n}={_sig(p, n)};" for n in sorted(_status(p)))
            return "dir:" + hashlib.sha256(inner.encode(errors="surrogateescape")).hexdigest()
        if not p.exists():
            return None
        run = "x:" if p.stat().st_mode & 0o100 else ""
        return run + hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError as exc:
        raise OwnsError(f"{path} could not be read: {exc.strerror or exc}") from None


def _names(out: str) -> list[str]:
    return [n for n in out.split("\0") if n]


def _status(root: Path) -> list[str]:
    """Paths that differ from HEAD or are untracked; a rename is its old path and its new one."""
    out = _git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames")
    return [item[3:].rstrip("/") for item in _names(out) if len(item) > 3]


def snapshot(root: Path) -> dict:
    root = Path(root)
    head = _git(root, "rev-parse", "--verify", "HEAD").strip()
    return {"head": head, "files": {p: _sig(root, p) for p in _status(root)}}


def changed(root: Path, before: dict) -> list[str]:
    """Every file changed since `before`, committed or not; a deleted file, and both paths of a renamed one."""
    root = Path(root)
    start, earlier = before["head"], before["files"]
    now = _git(root, "rev-parse", "--verify", "HEAD").strip()
    since = set(_status(root))
    since.update(_names(_git(root, "diff", "--name-only", "-z", "--no-renames", start, "--")))
    if now != start:
        since.update(_names(_git(root, "diff", "--name-only", "-z", "--no-renames", start, now, "--")))
    return sorted({p for p in since - set(earlier)} | {p for p, was in earlier.items() if _sig(root, p) != was})


# ------------------------------------------------------------------ what a run may change


def glob_problem(glob) -> str | None:
    """Why an `owns` entry is not a path glob of the repository; None when it is one."""
    if not isinstance(glob, str) or not glob.strip() or glob != glob.strip():
        return "not a non-empty path glob"
    if glob.startswith(("/", "~", "./", "!")) or "\\" in glob or "\0" in glob:
        return "a path glob is relative to the repository, with '/' between folders"
    parts = glob.rstrip("/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        return "a path glob has no empty, '.' or '..' folder"
    if any("**" in p and p != "**" for p in parts):
        return "'**' stands alone between slashes"
    return None


def globs(pid: str) -> list[str] | None:
    """The `owns` of persona `pid`; None when it declares none. Raises OwnsError when it cannot be read or is bad."""
    root = personas.find(pid)
    if root is None:
        raise OwnsError(f"persona {pid} was not found")
    try:
        meta = json.loads((root / "persona.json").read_text(encoding="utf-8"))
        given = meta.get("owns")
    except (OSError, ValueError, AttributeError):
        raise OwnsError(f"the persona.json of {pid} could not be read") from None
    if given is None:
        return None
    if not isinstance(given, list):
        raise OwnsError(f"'owns' in the persona.json of {pid} must be a list of path globs")
    for g in given:
        why = glob_problem(g)
        if why:
            raise OwnsError(f"'owns' entry {g!r} of {pid} is not a valid glob: {why}")
    return list(given)


def problems(pid: str) -> list[str]:
    try:
        globs(pid)
    except OwnsError as exc:
        return [f"Persona {pid!r}: {exc}."]
    return []


def named(root: Path, entries) -> list[str]:
    """The files and folders a user named, as paths inside the repository; one outside it is left out."""
    top = os.path.realpath(root)
    out = []
    for entry in entries:
        e = str(entry).strip()
        if not e:
            continue
        if os.path.isabs(e):
            for base in (str(root), top):
                if e.startswith(base.rstrip("/") + "/"):
                    e = e[len(base.rstrip("/")) + 1:]
                    break
            else:
                continue
        e = posixpath.normpath(e)
        if e not in (".", "..") and not e.startswith("../"):
            out.append(e)
    return out


def input_names(root: Path, inputs: dict) -> list[str]:
    """The files a user named in a flow's inputs: every entry of `files`, and any other input that is only files."""
    out = []
    for key, value in inputs.items():
        parts = [p.strip() for p in str(value).split(",") if p.strip()]
        if key != "files":
            try:
                if not all(len(p) < 1024 and (Path(root) / p).is_file() for p in parts):
                    continue
            except (OSError, ValueError):
                continue
        out += parts
    return named(root, out)


def outside(root: Path, paths: list[str], owned: list[str], names: list[str]) -> list[str]:
    """The paths that neither the persona owns nor the user named, by their own path or by their real one."""
    top = os.path.realpath(root)
    patterns = [routines.glob_regex(g) for g in owned]
    for n in names:
        # a name with a wildcard is a glob; any other is that file, or what is under that folder
        patterns.append(routines.glob_regex(n))
    real_names = [os.path.relpath(os.path.realpath(os.path.join(top, n)), top)
                  for n in names if "*" not in n and "?" not in n]

    def allowed(p: str) -> bool:
        return any(r.fullmatch(p) for r in patterns) or any(p == n or p.startswith(n + "/") for n in real_names)

    out = []
    for p in paths:
        real = os.path.relpath(os.path.realpath(os.path.join(top, p)), top)
        if not (allowed(p) and allowed(real)):
            out.append(p)
    return out


# ------------------------------------------------------------------ a run


def mode(settings: dict, required: bool) -> str:
    return ENFORCE if required else settings.get(SETTING, "warn")


def begin(root: Path, pid: str, settings: dict, required: bool = False, names=()) -> dict | None:
    """The record a run keeps to be checked when it ends; None when there is nothing to check: the mode is off, or the
    persona declares no `owns` and the run does not require one."""
    how = mode(settings, required)
    if how == "off":
        return None
    record = {"persona": pid, "mode": how, "named": named(root, names), "owns": [], "before": None, "error": None}
    try:
        owned = globs(pid)
        if owned is None:
            if not required:
                return None
            raise OwnsError(f"{pid} declares no 'owns', and this run requires one")
        record["owns"] = owned
        record["before"] = snapshot(root)
    except OwnsError as exc:
        record["error"] = str(exc)
    return record


def end(root: Path, record: dict) -> dict:
    """{persona, mode, outside, error, failed}: failed is an enforced run that changed a file outside, or that could
    not be checked."""
    out, error = [], record.get("error")
    if not error:
        try:
            if not record.get("before"):
                raise OwnsError("no snapshot was taken when the run started")
            out = outside(root, changed(root, record["before"]), record["owns"], record["named"])
        except Exception as exc:  # whatever stops the check, an enforced run must not pass
            error = str(exc) or type(exc).__name__
    return {"persona": record["persona"], "mode": record["mode"], "outside": out, "error": error,
            "failed": record["mode"] == ENFORCE and bool(out or error)}


def lines(result: dict) -> list[str]:
    """What a report says; nothing when the check ran and found nothing."""
    who, how = result["persona"], "the run fails" if result["failed"] else "a warning"
    if result["error"]:
        return [f"Owns check ({who}, {result['mode']}) could not run, {how}: {result['error']}"]
    if not result["outside"]:
        return []
    out = [f"Changed outside what {who} owns and the files named ({len(result['outside'])}), {how}:"]
    out += [f"  {p}" for p in result["outside"][:MAX_SHOWN]]
    if len(result["outside"]) > MAX_SHOWN:
        out.append(f"  and {len(result['outside']) - MAX_SHOWN} more")
    return out
