"""The routine steps Autonomous Mode runs without asking: cleaning up files a tool can make again and scratch files,
deleting a merged branch on GitHub, removing a job's finished worktree, and publishing the project's own atlas page.

Each answers one question about one call: why it may run without asking, or "" to leave the gate's decision as it is.
A gate uses the answer only to turn its own "ask" into "warn" (runs, and is logged). Every fact is read at the time of
the call from the disk, from Git and from Orchestra's records, never from what the command or a message claims. Any
error or doubt answers "".

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import stat
import time
from pathlib import Path

from . import agent_bind, autonomous, nest, project_key, timebox
from . import stops as recognise

REBUILDABLE = ("__pycache__", "node_modules", ".pytest_cache", ".mypy_cache", ".ruff_cache")
PUBLISH_TOOL = "mcp__claude-artifacts__publish_files"
ATLAS = ".claude/charter/atlas.json"
_PUBLISH_KEYS = {"slug", "base_version", "files", "mode", "label", "title", "icon", "shared_live", "remove"}
_FINISHED = ("accepted", "done", "dropped")
_ANYWHERE = {"core.gitproxy", "remote.origin.uploadpack"}  # refused in any settings file
_REDIRECTS = {"core.sshcommand", "remote.origin.receivepack", "remote.origin.vcs", "remote.origin.proxy",
              "remote.origin.proxyauthmethod"}  # refused in the repository's own
GIT_TIMEOUT_S = 5
_QUIET = ("-q", "--quiet")  # change what a push prints, not what it does
WALK_S = 4  # how long folders are read for one call
_UNSAFE = set(";&|<>$`\\*?[]{}()#~^!")
_CD = re.compile(r"""^cd[ \t]+(?P<dir>'[^']*'|"[^"]*"|[^\s'"&]+)[ \t]*&&[ \t]*(?P<rest>[^\n]+)$""")
_GITHUB = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)[\w.-]+/[\w.-]+/?", re.A)


class _No(Exception):
    """The step does not qualify."""


def _need(holds) -> None:
    if not holds:
        raise _No


def _holds(ctx, stop: str) -> bool:
    """Whether the mode is on by a record that can be trusted, and `stop` is ticked."""
    if not (recognise.on(ctx.settings) and recognise.ticked(ctx.settings, stop)):
        return False
    mode = autonomous.state(ctx.data_dir, ctx.project)
    return mode.on and mode.trusted and mode.lower


# ------------------------------------------------------------------ reading

def _git(folder: str, *args, given: bytes | None = None, codes: tuple = (0,)) -> str:
    """What Git prints, with no GIT_* variable of the caller's; raises when it fails or takes too long."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    # no grafts file may say one commit holds another
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_GRAFT_FILE=os.devnull)
    done = timebox.run(["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-C", folder, *args],
                       input=given if given is not None else b"", capture_output=True, timeout=GIT_TIMEOUT_S, env=env)
    _need(done.returncode in codes)
    return os.fsdecode(done.stdout)


def _literal(path: str) -> bool:
    return bool(path) and not path.startswith("-") and ".." not in path.split("/")


def _alias(path: str) -> str:
    """A path under /tmp, by the name the system's own link gives it."""
    return os.path.realpath("/tmp") + path[4:] if path.startswith("/tmp/") else path


def _path(folder: str, written: str) -> str:
    _need(_literal(written))
    return _alias(os.path.normpath(os.path.join(folder, written)))


def _exact(path: str) -> None:
    """The path goes through no symlink and is spelled as the disk spells it."""
    from . import gates

    _need(os.path.realpath(path) == path)
    _need(gates._disk_name(path) in (None, path))


def _parse(command: str, cwd: str) -> tuple:
    """(words, folder) of a command that is exactly one plain step, optionally after `cd <path> &&`."""
    text = command.strip()
    _need(text and all(c.isprintable() or c == "\t" for c in text))
    _need(os.path.isabs(cwd))
    folder = os.path.realpath(cwd)
    found = _CD.match(text)
    if found:
        named = shlex.split(found["dir"])
        _need(len(named) == 1 and not set(named[0]) & _UNSAFE and _literal(named[0]))
        # a bare name may be looked up elsewhere than here (CDPATH)
        _need(named[0] == "." or named[0].startswith(("/", "./")))
        folder = os.path.realpath(os.path.join(folder, named[0]))
        text = found["rest"]
    _need(os.path.isdir(folder))
    # find's own `{}` is the one brace allowed
    checked = re.sub(r"(?<= )\{\}(?= \+$)", "", text) if text.startswith("find ") else text
    _need(not set(checked) & _UNSAFE)
    words = shlex.split(text)
    _need(words and all(word and not word.startswith("=") for word in words))
    return words, folder


def _home(ctx) -> str:
    """The top of the project's work tree."""
    return os.path.realpath(_git(str(ctx.project), "rev-parse", "--show-toplevel").rstrip("\n"))


def _common(folder: str) -> str:
    said = _git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\n")
    _need(said)
    return os.path.realpath(said)


def on_github(url: str) -> bool:
    return bool(_GITHUB.fullmatch(url))


def _own_answers(folder: str) -> None:
    """No setting of this repository changes how origin is reached or who answers for it."""
    listed = _git(folder, "config", "--list", "--show-scope", "--includes", "-z").split("\0")
    for scope, entry in zip(listed[::2], listed[1::2]):
        key = entry.partition("\n")[0].lower()
        _need(key not in _ANYWHERE)
        if scope in ("local", "worktree"):
            _need(key not in _REDIRECTS and not key.startswith(("http.", "url.")))


def _origin(folder: str) -> None:
    """Origin is one repository on github.com, read from and written to."""
    _own_answers(folder)
    fetch = _git(folder, "remote", "get-url", "--all", "origin").splitlines()
    push = _git(folder, "remote", "get-url", "--push", "--all", "origin").splitlines()
    _need(len(fetch) == 1 and fetch == push and on_github(fetch[0]))


def _listing(folder: str) -> tuple:
    """(the remote's default branch, {ref: commit}) as origin answers now."""
    default, refs = "", {}
    # plain ssh, whatever a user's settings name: their own command must not be the one that answers
    for line in _git(folder, "-c", "core.sshCommand=ssh", "ls-remote", "--symref", "origin").splitlines():
        value, _, name = line.partition("\t")
        if value.startswith("ref: refs/heads/") and name == "HEAD":
            default = value[len("ref: refs/heads/"):]
        elif name:
            refs[name] = value
    _need(default and f"refs/heads/{default}" in refs)
    return default, refs


def _walk(root: str, deadline: float):
    """os.walk that follows no link and refuses what cannot be read or read in time."""
    def fail(exc):
        raise exc

    for found in os.walk(root, onerror=fail):
        _need(time.monotonic() < deadline and timebox.left() != 0)
        yield found


# ------------------------------------------------------------------ cleanup

def _tree_of(folder: str) -> str:
    """The nearest folder, `folder` or above it, that holds a `.git`."""
    while not os.path.lexists(os.path.join(folder, ".git")):
        _need(folder != os.path.dirname(folder))
        folder = os.path.dirname(folder)
    return folder


def _of_project(tree: str, home: str, target: str) -> None:
    from . import gates

    _need(gates._same_repository(Path(tree), Path(home), Path(target)))


def _rebuildable(targets: list, home: str, deadline: float) -> None:
    """Every target is a folder of a listed name, in a work tree of the project, ignored by Git, with nothing tracked."""
    from . import gates

    trees: dict = {}
    for target in targets:
        _need(os.path.basename(target) in REBUILDABLE)
        _exact(target)
        _need(stat.S_ISDIR(os.lstat(target).st_mode))
        for _, folders, files in _walk(target, deadline):
            _need(not any(name.casefold() == ".git" for name in folders + files))
            _need(not ("HEAD" in files and "objects" in folders))  # a bare repository
        tree = _tree_of(os.path.dirname(target))
        relative = os.path.relpath(target, tree)
        _need(not any(part.casefold() == ".git" for part in relative.split(os.sep)))
        trees.setdefault(tree, []).append(relative)
    for tree, names in trees.items():
        _of_project(tree, home, os.path.join(tree, names[0]))
        # whatever the letter case: the disk may spell a folder otherwise than Git does
        held = tuple(gates._fold(name) + "/" for name in names)
        _need(not any((gates._fold(path) + "/").startswith(held)
                      for path in _git(tree, "ls-files", "-z").split("\0") if path))
        given = b"".join(os.fsencode(name) + b"\0" for name in names)
        ignored = _git(tree, "check-ignore", "-z", "--stdin", given=given, codes=(0, 1))
        _need(set(names) <= set(ignored.split("\0")))


def _scratchpad(ctx) -> str:
    """This session's scratch folder, as the app's own first environment record in the transcript names it; "" when
    that cannot be told. Nothing a user, a model or a tool wrote is read."""
    path = (getattr(ctx, "payload", None) or {}).get("transcript_path")
    if not path:
        return ""
    with open(path, encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle):
            if number >= 500:
                break
            if '"environment"' not in line:
                continue
            entry = json.loads(line)
            if entry.get("type") != "attachment" or (entry.get("attachment") or {}).get("type") != "environment":
                continue
            snapshot = entry["attachment"].get("snapshot")
            named = snapshot.get("scratchpadDirectory") if isinstance(snapshot, dict) else None
            if named is None:
                said = [one.get("content", "") for one in entry.get("rendered") or [] if isinstance(one, dict)]
                found = re.search(r"Scratchpad directory: (/\S+/scratchpad)\b", "\n".join([*said, *(
                    value for value in entry["attachment"].values() if isinstance(value, str))]))
                named = found[1] if found else ""
            return _checked_scratchpad(named)
    return ""


def _checked_scratchpad(named) -> str:
    if not isinstance(named, str) or not _literal(named):
        return ""
    folder = _alias(os.path.normpath(named))
    base = os.path.join(os.path.realpath("/tmp"), f"claude-{os.getuid()}") + os.sep
    if not (folder.startswith(base) and os.path.basename(folder) == "scratchpad" and os.path.isdir(folder)
            and os.path.realpath(folder) == folder):
        return ""
    return folder


def _scratch_target(target: str, scratch: str, deadline: float) -> None:
    """A target in the scratch folder that is no Git work tree or repository, holds none and is in none."""
    _exact(target)
    above = os.path.dirname(target)
    while above != os.path.dirname(scratch):
        _need(not os.path.lexists(os.path.join(above, ".git")))
        above = os.path.dirname(above)
    mode = os.lstat(target).st_mode
    _need(os.path.basename(target).casefold() != ".git")
    if stat.S_ISDIR(mode):
        for _, folders, files in _walk(target, deadline):
            _need(not any(name.casefold() == ".git" for name in folders + files))
            _need(not ("HEAD" in files and "objects" in folders))  # a bare repository


def _rm(words: list, folder: str, ctx) -> str:
    at, flagged = 1, False
    while at < len(words) and words[at].startswith("-"):
        if words[at] == "--":
            at += 1
            break
        _need(re.fullmatch(r"-[rRf]+", words[at]))
        at, flagged = at + 1, True
    _need(flagged and words[at:])
    deadline = time.monotonic() + WALK_S
    scratch = _scratchpad(ctx)
    inside = []
    for written in words[at:]:
        target = _path(folder, written)
        if scratch and target.startswith(scratch + os.sep):
            _scratch_target(target, scratch, deadline)
        else:
            inside.append(target)
    if inside:
        _rebuildable(inside, _home(ctx), deadline)
    return "it removes only files a tool can make again, or this session's scratch files"


def _find(words: list, folder: str, ctx) -> str:
    _need(len(words) > 6 and words[2] == "-name" and words[3] in REBUILDABLE and words[4:6] == ["-type", "d"])
    rest = words[6:]
    if rest[:1] == ["-prune"]:
        rest = rest[1:]
    _need(rest == ["-exec", "rm", "-rf", "{}", "+"])
    root, name = _path(folder, words[1]), words[3]
    _exact(root)
    _need(os.path.isdir(root))
    home = _home(ctx)
    _of_project(_tree_of(root), home, root)
    deadline = time.monotonic() + WALK_S
    matches = []
    if os.path.basename(root) == name:
        matches.append(root)
    else:
        for here, folders, _ in _walk(root, deadline):
            hit = [one for one in folders if one == name and not os.path.islink(os.path.join(here, one))]
            matches += [os.path.join(here, one) for one in hit]
            folders[:] = [one for one in folders if one not in hit]
    _rebuildable(matches, home, deadline)
    return "it removes only files a tool can make again"


# ------------------------------------------------------------------ git

def _git_words(words: list, folder: str, ctx) -> tuple:
    """(the words after `git` and its -C, the folder), in the project's own repository."""
    _need(words[0] == "git")
    rest = words[1:]
    if rest[:1] == ["-C"]:
        _need(len(rest) > 1 and _literal(rest[1]))
        folder = os.path.realpath(os.path.join(folder, rest[1]))
        rest = rest[2:]
    _need(_common(folder) == _common(str(ctx.project)))
    return rest, folder


def _branch_to_delete(args: list, folder: str, ctx) -> tuple:
    """(the branch's commit, the main branch's commit), as origin answers, of a delete that passes every other test."""
    quiet = args[:1] == ["push"] and any(word in _QUIET for word in args)
    args = [word for word in args if not (quiet and word in _QUIET)]
    if len(args) == 4 and args[:2] == ["push", "origin"] and args[2] in ("--delete", "-d"):
        branch = args[3]
    else:
        _need(len(args) == 3 and args[:2] == ["push", "origin"] and args[2].startswith(":"))
        branch = args[2][1:]
    _need(branch and branch != "HEAD" and ":" not in branch and not branch.startswith(("-", "+", "refs/")))
    _git(folder, "check-ref-format", f"refs/heads/{branch}")
    _origin(folder)
    default, refs = _listing(folder)
    _need(branch not in {"main", "master", default, *(ctx.settings.get("gates.mr.default_branches") or [])})
    _need(not any(f"refs/{kind}{branch}" in refs for kind in ("", "tags/", "remotes/")))
    if quiet:
        _no_open_pull_request(folder, branch)
    return refs[f"refs/heads/{branch}"], refs[f"refs/heads/{default}"]


def _no_open_pull_request(folder: str, branch: str) -> None:
    """GitHub answers that origin is no fork and that no open pull request comes from `branch` or goes into it; raises
    when it does not. A fork's branch may be in a pull request of the repository it was forked from."""
    url = _git(folder, "remote", "get-url", "origin").strip()
    found = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url, re.A)
    _need(found)
    env = {name: value for name, value in os.environ.items()
           if not name.startswith("GIT_") and name not in ("GH_HOST", "GH_REPO")}
    env.update(GH_PROMPT_DISABLED="1")
    repo = f"github.com/{found[1]}"

    def says(*args):
        done = timebox.run(["gh", *args], capture_output=True, timeout=GIT_TIMEOUT_S, env=env)
        _need(done.returncode == 0)
        return json.loads(done.stdout)

    _need(says("repo", "view", repo, "--json", "isFork") == {"isFork": False})
    for side in ("--head", "--base"):
        _need(says("pr", "list", "--repo", repo, side, branch, "--state", "open", "--limit", "1", "--json",
                   "number") == [])


def _delete_branch(args: list, folder: str, ctx) -> str:
    tip, main = _branch_to_delete(args, folder, ctx)
    _git(folder, "merge-base", "--is-ancestor", tip, main)
    return "the branch's work is all in the main branch on GitHub"


def unfetched(text: str, ctx) -> bool:
    """Whether a branch delete passes every test up to the comparison with the main branch, and that branch's newest
    commit is not here to compare with. Only words a stop (hints.py); it lets nothing run."""
    try:
        if not _holds(ctx, "irreversible"):
            return False
        words, folder = _parse(text, str((getattr(ctx, "payload", None) or {}).get("cwd") or ctx.project))
        args, folder = _git_words(words, folder, ctx)
        if args[:1] != ["push"]:
            return False
        _, main = _branch_to_delete(args, folder, ctx)
        try:
            _git(folder, "cat-file", "-e", f"{main}^{{commit}}")
        except _No:
            return True
        return False
    except Exception:
        return False


def _worktree_list(folder: str) -> list:
    """[(path, its other lines)], the main checkout first."""
    listed = _git(folder, "worktree", "list", "--porcelain", "-z")
    records = [record.split("\0") for record in listed.split("\0\0") if record]
    _need(records and all(record[0].startswith("worktree ") for record in records))
    return [(record[0][len("worktree "):], record[1:]) for record in records]


def _finished_job(tree: str, ctx) -> None:
    """A job's Drafter or agent worked in `tree` and is finished, and no record naming it (a spare's included) is open,
    waiting or parked."""
    folder = Path(ctx.data_dir) / "leads" / project_key.identify(ctx.project)["key"]

    def naming(records):
        return [one for one in records
                if isinstance(one.get("root"), str) and os.path.realpath(one["root"]) == tree]

    jobs = naming(one for path in sorted(folder.glob("*/jobs.jsonl")) for job in nest.load_jobs(path)
                  for one in job["drafters"])
    every = naming(nest._all_drafters(folder))
    _need(jobs and all(one.get("state") in _FINISHED and not one.get("parked") for one in every))


def _all_saved(tree: str, ctx) -> None:
    """Nothing in the worktree would be lost with it."""
    staged = _git(tree, "ls-files", "-z", "-s").split("\0")
    _need(not any(line.startswith("160000 ") for line in staged))  # no submodule
    # a file marked to be skipped hides its changes from status
    _need(all(line.startswith("H ") for line in _git(tree, "ls-files", "-z", "-v").split("\0") if line))
    status = _git(tree, "status", "--porcelain", "-z", "--untracked-files=all", "--ignore-submodules=none")
    _need(all(line == f"?? {agent_bind.MARKER}" for line in status.split("\0") if line))
    for name in _git(tree, "ls-files", "-z", "--others", "--ignored", "--exclude-standard").split("\0"):
        if name and name != agent_bind.MARKER:
            _need(not name.endswith("/") and set(name.split("/")[:-1]) & set(REBUILDABLE))
    deadline = time.monotonic() + WALK_S
    for here, folders, files in _walk(tree, deadline):
        _need(here == tree or not any(name.casefold() == ".git" for name in folders + files))
        _need(not ("HEAD" in files and "objects" in folders))  # a bare repository
    admin = _git(tree, "rev-parse", "--path-format=absolute", "--git-dir").rstrip("\n")
    _need(not any(os.path.lexists(os.path.join(admin, name))
                  for name in ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "BISECT_LOG")))
    head = _git(tree, "rev-parse", "--verify", "HEAD^{commit}").strip()
    if _git(tree, "symbolic-ref", "-q", "HEAD", codes=(0, 1)).startswith("refs/heads/"):
        return
    for name in ctx.settings.get("gates.mr.default_branches") or ["main", "master"]:
        for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
            try:
                _git(tree, "merge-base", "--is-ancestor", head, ref)
                return
            except _No:
                continue
    raise _No


def _remove_worktree(args: list, folder: str, ctx) -> str:
    # a plain remove is left to the gate as it is
    _need(len(args) == 4 and args[:2] == ["worktree", "remove"] and args[2] in ("--force", "-f"))
    written = args[3]
    tree = _path(folder, written)
    _exact(tree)
    listed = _worktree_list(folder)
    main = listed[0][0]
    _need(os.path.dirname(tree) == os.path.join(main, ".claude", "worktrees"))
    # Git takes a name that ends one worktree's path for that worktree, before it reads it as a path
    ending = [path for path, _ in listed if path.endswith("/" + written.rstrip("/"))]
    _need(len(ending) != 1 or ending[0] == tree)
    named = [lines for path, lines in listed if path == tree]
    _need(len(named) == 1 and not any(line.split(" ")[0] in ("locked", "prunable", "bare") for line in named[0]))
    for used in (str(ctx.project), folder, (getattr(ctx, "payload", None) or {}).get("cwd")):
        real = os.path.realpath(str(used or ctx.project))
        _need(real != tree and not real.startswith(tree + os.sep))
    _finished_job(tree, ctx)
    _all_saved(tree, ctx)
    return "everything in this job's finished worktree is saved in Git"


# ------------------------------------------------------------------ what the gates ask

def command(text: str, ctx) -> str:
    """Why a Bash command the "can't be undone" stop names may run without asking, else ""."""
    try:
        if not _holds(ctx, "irreversible"):
            return ""
        words, folder = _parse(text, str((getattr(ctx, "payload", None) or {}).get("cwd") or ctx.project))
        if words[0] == "rm":
            return _rm(words, folder, ctx)
        if words[0] == "find":
            return _find(words, folder, ctx)
        args, folder = _git_words(words, folder, ctx)
        if args[:1] == ["push"]:
            return _delete_branch(args, folder, ctx)
        return _remove_worktree(args, folder, ctx)
    except Exception:  # any doubt leaves the gate's decision
        return ""


def _atlas_in(text: str) -> tuple:
    """(the page's slug, the folder it is built into) of an atlas.json."""
    config = json.loads(text)
    slug, out = config["artifact"]["slug"], config["out"]
    _need(isinstance(slug, str) and slug and isinstance(out, str) and _literal(out) and not out.startswith("/"))
    out = os.path.normpath(out)
    _need(out != ".")
    return slug, out


def _served(name) -> bool:
    """Whether a value is the relative name of a file of a published page."""
    return isinstance(name, str) and _literal(name) and not name.startswith("/") and "\\" not in name


def _page_files(files, home: str, out: str) -> None:
    """Every file sent is a file of the built atlas page, in a work tree of the project, under a relative name."""
    _need(isinstance(files, list))
    for one in files:
        _need(isinstance(one, dict) and set(one) == {"path", "as"})
        path, name = one["path"], one["as"]
        _need(isinstance(path, str) and os.path.isabs(path) and _literal(path))
        _need(_served(name))
        _exact(path)
        found = os.lstat(path)
        _need(stat.S_ISREG(found.st_mode) and found.st_nlink == 1)
        tree = _tree_of(os.path.dirname(path))
        _need(os.path.relpath(path, tree).startswith(out + os.sep))
        _of_project(tree, home, path)


def publish(event: dict, ctx) -> str:
    """Why a publish may run without asking: it updates the project's own atlas page, kept private. Else ""."""
    try:
        if event["tool"] != PUBLISH_TOOL or not _holds(ctx, "outward"):
            return ""
        given = event["input"]
        _need(set(given) <= _PUBLISH_KEYS and given.get("mode", "patch") == "patch")
        _need(given.get("shared_live", "owner") == "owner")
        removed = given.get("remove", [])
        _need(isinstance(removed, list) and all(_served(name) for name in removed))
        home = _home(ctx)
        _origin(home)
        default, refs = _listing(home)
        committed = _atlas_in(_git(home, "show", f"{refs[f'refs/heads/{default}']}:{ATLAS}"))
        working = _atlas_in((Path(home) / ATLAS).read_text(encoding="utf-8"))
        _need(committed == working and given.get("slug") == committed[0])
        _page_files(given.get("files", []), home, committed[1])
        return "it updates this project's own atlas page"
    except Exception:
        return ""
