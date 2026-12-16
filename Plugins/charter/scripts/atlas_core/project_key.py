# Copied by Shared/projects/sync.py: do not edit.
# Change Shared/projects/project_key.py, then run the sync again.
"""Which project a folder belongs to, and the shared registry of projects.

One file, standard library only, no imports from any plugin. Every plugin copies it (Shared/projects/sync.py).
See docs/projects-design.md.

identify(folder) works out a project's key from git's own files (no subprocess, so a hook can call it on every
event). register(hub, ...) writes one small file per project per plugin under <hub>/projects/<key>/.
Nothing here raises: a folder or git file that cannot be read falls back to the folder's path.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_PLAIN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


# ---------------------------------------------------------------------------------------------------------------
# Remotes
# ---------------------------------------------------------------------------------------------------------------

def _clean_repo_path(path: str) -> str:
    path = path.strip().strip("/")
    if path.lower().endswith(".git"):
        path = path[:-4]
    return path.strip("/")


def normalise_remote(url: str, base: Path | str | None = None) -> str | None:
    """`host/owner/repo` for any https, http, ssh:// or `git@host:owner/repo` form of one repository, lower-cased,
    without user, password, token, port, `.git` or trailing slashes. A local path or file:// URL gives
    `file/<real path>` (a relative path is taken from `base`). None when nothing usable is left."""
    try:
        url = (url or "").strip().strip('"')
        if not url:
            return None
        if "://" in url:
            parts = urlsplit(url)
            if parts.scheme.lower() == "file":
                return "file/" + _real(parts.path).lstrip("/") if parts.path else None
            host = (parts.hostname or "").lower()
            path = _clean_repo_path(parts.path)
        else:
            scp = re.match(r"^(?:[^@/\\:]+@)?([^/\\:]+):(?!//)(.*)$", url)
            if scp and not url.startswith((".", "/")):
                host, path = scp.group(1).lower(), _clean_repo_path(scp.group(2))
            else:
                p = Path(url).expanduser()
                if not p.is_absolute() and base is not None:
                    p = Path(base) / p
                return "file/" + _real(str(p)).lstrip("/")
        if not host or not path:
            return None
        return f"{host}/{path}".lower()
    except Exception:
        return None


# ---------------------------------------------------------------------------------------------------------------
# Reading git's files
# ---------------------------------------------------------------------------------------------------------------

def _real(path) -> str:
    try:
        return os.path.realpath(str(path))
    except Exception:
        return str(path)


def _read(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace")
    except Exception:
        return None


def _find_top(start: str) -> str | None:
    """The nearest folder at or above `start` that holds a `.git` folder or file."""
    p = Path(start)
    for d in (p, *p.parents):
        try:
            if (d / ".git").exists():
                return str(d)
        except OSError:
            return None
    return None


def _git_dirs(top: str) -> tuple[str, str] | None:
    """(this checkout's git folder, the repository's common git folder), or None when they cannot be read."""
    dot = Path(top) / ".git"
    if dot.is_dir():
        gitdir = Path(_real(dot))
    else:
        text = _read(dot)
        if text is None:
            return None
        m = re.match(r"\s*gitdir:\s*(.+?)\s*$", text.splitlines()[0] if text.splitlines() else "")
        if not m:
            return None
        g = Path(m.group(1))
        gitdir = Path(_real(g if g.is_absolute() else Path(top) / g))
    if not gitdir.is_dir():
        return None
    common = gitdir
    text = _read(gitdir / "commondir")
    if text and text.strip():
        c = Path(text.strip())
        common = Path(_real(c if c.is_absolute() else gitdir / c))
    return str(gitdir), str(common)


def _origin_url(common: str) -> str | None:
    text = _read(Path(common) / "config")
    if text is None:
        return None
    in_origin = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("["):
            in_origin = re.match(r'^\[\s*remote\s+"origin"\s*\]', line, re.I) is not None
            continue
        if in_origin:
            k, _, v = line.partition("=")
            if k.strip().lower() == "url" and v.strip():
                return v.strip()
    return None


def _project_id(top: str) -> str | None:
    text = _read(Path(top) / ".claude" / "project.json")
    if text is None:
        return None
    try:
        value = json.loads(text).get("id")
    except Exception:
        return None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _superproject(top: str, common: str) -> str | None:
    """A submodule's git folder sits under <super>/.git/modules/<its path>; its parent is the folder above it that
    has git."""
    parts = Path(common).parts
    if ".git" not in parts or "modules" not in parts[parts.index(".git") + 1:-1]:
        return None
    return _find_top(str(Path(top).parent))


# ---------------------------------------------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------------------------------------------

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-") or "project"


def _make_key(name: str, identity: str) -> str:
    return f"{_slug(name)}-{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:6]}"


def _common_name(common: str) -> str:
    p = Path(common)
    if p.name == ".git":
        return p.parent.name
    return p.name[:-4] if p.name.lower().endswith(".git") else p.name


def _fallback(folder) -> dict:
    real = _real(folder)
    identity = "path:" + real
    name = _slug(Path(real).name)
    return {"key": _make_key(name, identity), "name": name, "identity": identity, "kind": "path", "remote": None,
            "common_dir": None, "path": real, "parent": None, "aliases": []}


def from_remote(url: str) -> dict | None:
    """The project of a repository known only by its remote URL (a PR or MR link, say), with the same key that
    identify() gives a checkout whose origin is that remote and that has no id file. path is "", common_dir and
    parent are None. None when the URL gives no usable remote."""
    remote = normalise_remote(url)
    if not remote:
        return None
    identity = "remote:" + remote
    name = remote.rsplit("/", 1)[-1]
    return {"key": _make_key(name, identity), "name": _slug(name), "identity": identity, "kind": "remote",
            "remote": remote, "common_dir": None, "path": "", "parent": None, "aliases": []}


def identify(folder) -> dict:
    """The project a folder belongs to: key, name, identity, kind (id, remote, git or path), remote, common_dir,
    path (this checkout's top folder), parent (a submodule's superproject folder) and aliases (the keys the same
    project would have had from its lower signals)."""
    try:
        return _identify(folder)
    except Exception:
        try:
            return _fallback(folder)
        except Exception:
            return {"key": "project-000000", "name": "project", "identity": "path:", "kind": "path", "remote": None,
                    "common_dir": None, "path": "", "parent": None, "aliases": []}


def _local_origin(url: str, top: str) -> str | None:
    """The folder an origin names when it is a repository on this computer (a clone of a clone or of a worktree),
    else None."""
    path = url[7:] if url.startswith("file://") else url
    if not path.startswith(("/", ".", "~")):
        return None
    p = Path(path).expanduser()
    p = p if p.is_absolute() else Path(top) / p
    found = _find_top(_real(p))
    return found if found and _real(found) != _real(top) else None


def _identify(folder, hops: int = 3) -> dict:
    real = _real(folder)
    top = _find_top(real)
    if top is None:
        return _fallback(real)
    dirs = _git_dirs(top)
    if dirs is None:
        return _fallback(top)
    _, common = dirs
    top = _real(top)
    remote_url = _origin_url(common)
    remote = normalise_remote(remote_url, top) if remote_url else None
    pid = _project_id(top)
    source = _local_origin(remote_url, top) if remote_url and not pid and hops else None
    if source:
        # cloned from a repository on this computer: it is that repository's project
        theirs = _identify(source, hops - 1)
        own = [_make_key(nm, ident) for ident, nm in
               (("remote:" + remote, remote.rstrip("/").rsplit("/", 1)[-1]) if remote else ("", ""),
                ("git:" + common, _common_name(common)), ("path:" + top, Path(top).name)) if ident]
        aliases = [k for k in dict.fromkeys(theirs["aliases"] + own) if k != theirs["key"]]
        return dict(theirs, common_dir=common, path=top, parent=_superproject(top, common), aliases=aliases)

    # (kind, identity, name), highest signal first
    signals: list[tuple[str, str, str]] = []
    if pid:
        signals.append(("id", "id:" + pid, pid))
    if remote:
        signals.append(("remote", "remote:" + remote, remote.rstrip("/").rsplit("/", 1)[-1]))
    signals.append(("git", "git:" + common, _common_name(common)))
    signals.append(("path", "path:" + top, Path(top).name))

    kind, identity, name = signals[0]
    key = _make_key(name, identity)
    aliases: list[str] = []
    for _, ident, nm in signals[1:]:
        k = _make_key(nm, ident)
        if k != key and k not in aliases:
            aliases.append(k)
    return {"key": key, "name": _slug(name), "identity": identity, "kind": kind, "remote": remote,
            "common_dir": common, "path": top, "parent": _superproject(top, common), "aliases": aliases}


# ---------------------------------------------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------------------------------------------

def hub_root(data_dir, environ=os.environ) -> Path | None:
    """The shared hub folder: $CLAUDE_HUB_DIR, else <config>/hub when data_dir is <config>/plugins/data/<name>,
    else None (nothing is written)."""
    env = environ.get("CLAUDE_HUB_DIR")
    if env:
        return Path(env)
    if not data_dir:
        return None
    d = Path(data_dir)
    if d.parent.name == "data" and d.parent.parent.name == "plugins":
        return d.parent.parent.parent / "hub"
    return None


def real_hub(hub) -> bool:
    """Whether this is the person's own hub, ~/.claude/hub, not one a test or a trial names."""
    try:
        return hub is not None and _real(hub) == _real(Path.home() / ".claude" / "hub")
    except Exception:
        return False


def throwaway(path) -> bool:
    """A folder that is no project of anyone's: in a temporary folder, or inside a plugin's data folder (sample
    repositories, review checkouts)."""
    if not path:
        return False
    real = _real(path)
    temporary = {_real(t) for t in ("/tmp", "/var/folders", tempfile.gettempdir())}
    return "/.claude/plugins/data/" in real + "/" or any(real == t or real.startswith(t + os.sep) for t in temporary)


def _epoch(now) -> float:
    if now is None:
        return time.time()
    if isinstance(now, datetime):
        return now.timestamp()
    return float(now)


def _parse_time(text) -> float | None:
    try:
        return float(calendar.timegm(time.strptime(text, TIME_FORMAT)))
    except Exception:
        return None


def _mkdir_private(path: Path) -> None:
    if not path.is_dir():
        path.mkdir(mode=0o700, exist_ok=True)  # another hook may be making it too
        os.chmod(path, 0o700)


def register(hub, plugin: str, project: dict, summary=None, route: str = "", now=None, min_age: float = 0,
             url: str = "") -> Path | None:
    """Write <hub>/projects/<key>/<plugin>.json for `project` (an identify() result). Keeps first_used, adds the path
    to paths, keeps the old summary and route when none is given, keeps unknown fields. With min_age, a file used
    more recently than that many seconds ago that already lists the path is left alone. Returns the file, or None
    (no hub, a refused name, a throwaway folder in the person's own hub, any OS error); never raises. url: where
    the plugin's page for this project is, when it is published (kept when none is given)."""
    try:
        if hub is None or not isinstance(plugin, str) or not _PLAIN_NAME.fullmatch(plugin):
            return None
        key = project.get("key")
        if not isinstance(key, str) or not _PLAIN_NAME.fullmatch(key):
            return None
        hub = Path(hub)
        if real_hub(hub) and throwaway(project.get("path")):
            return None
        folder = hub / "projects" / key
        target = folder / f"{plugin}.json"
        t = _epoch(now)
        path = project.get("path") or ""

        old: dict = {}
        text = _read(target)
        if text:
            try:
                loaded = json.loads(text)
                if isinstance(loaded, dict):
                    old = loaded
            except Exception:
                old = {}
        old_project = old.get("project") if isinstance(old.get("project"), dict) else {}
        paths = [p for p in old_project.get("paths", []) if isinstance(p, str)] if isinstance(old_project.get("paths"), list) else []

        if min_age and old:
            last = _parse_time(old.get("last_used"))
            if last is not None and 0 <= t - last < min_age and path in paths:
                return target

        if path and path not in paths:
            paths.append(path)
        aliases = [a for a in old_project.get("aliases", []) if isinstance(a, str)] if isinstance(old_project.get("aliases"), list) else []
        for a in project.get("aliases") or []:
            if a not in aliases:
                aliases.append(a)
        aliases = [a for a in aliases if a != key]

        stamp = time.strftime(TIME_FORMAT, time.gmtime(t))
        record = dict(old)
        record["schema"] = 1
        record["plugin"] = plugin
        merged = dict(old_project)
        merged.update({"key": key, "name": project.get("name"), "remote": project.get("remote"),
                       "common_dir": project.get("common_dir"), "paths": paths, "aliases": aliases,
                       "parent": project.get("parent")})
        record["project"] = merged
        record["first_used"] = old.get("first_used") or stamp
        record["last_used"] = stamp
        record["summary"] = summary if summary is not None else old.get("summary", [])
        record["route"] = route or old.get("route", "")
        if url:
            record["url"] = url

        os.makedirs(hub, mode=0o700, exist_ok=True)
        _mkdir_private(hub / "projects")
        _mkdir_private(folder)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{plugin}.", suffix=".tmp")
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
