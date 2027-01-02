"""What each of Autonomous Mode's stops names, read from one tool call. The gates use this only while the mode is on;
with it off they recognise what they always did.

The readers take the command with its message text already removed (gates.scrub_text). Where a reader cannot tell what
a step does, it names it, so that the call asks.

Standard library only. No model calls.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

from . import timebox

# Keys autonomous.overlay adds to the values in effect. They are not settings, and none is there while the mode is off.
STOPS_KEY = "autonomous.stops"  # the ticked stops
LOWER_KEY = "autonomous.lower"  # whether unticked stops lower their gates
OUTWARD_SAVED = "autonomous.outward_saved"  # the Outward gate's mode before the mode was laid over it
PUBLISH_SAVED = "autonomous.publish_saved"  # likewise its `publish` choice

_SEPARATORS = set(";&|()\n")
_PUNCTUATION = ";&|()<>\n"
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_PREFIXES = {"sudo", "command", "exec", "time", "env", "nohup", "nice", "then", "do", "else", "if", "while", "!", "{",
             "xargs", "npx", "timeout", "caffeinate", "stdbuf", "setsid", "arch", "ionice", "chronic", "flock"}
# Flags of a wrapper whose value is the next word.
_VALUE_FLAGS = {"timeout": {"-s", "--signal", "-k", "--kill-after"}, "stdbuf": {"-i", "-o", "-e"}, "arch": {"-arch"},
                "ionice": {"-c", "-n"}, "flock": {"-w", "--timeout", "-E"}}
_DURATION = re.compile(r"\d+(\.\d+)?[smhd]?$")
_SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
_SUBSTITUTION = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
_COMMENT = re.compile(r"(?m)(^|[ \t])#[^\n'\"]*$")


def on(settings: dict) -> bool:
    return STOPS_KEY in settings


def ticked(settings: dict, stop: str) -> bool:
    return stop in settings.get(STOPS_KEY, ())


# ------------------------------------------------------------------ reading a command

class Step:
    """One simple command: its words, the folder it runs in and the files its `>` redirects write over."""

    def __init__(self, words: list, cwd: str, writes: list):
        self.words, self.cwd, self.writes = words, cwd, writes
        self.program = os.path.basename(words[0]) if words else ""
        self.args = words[1:]
        self.text = " ".join(words + [f"> {target}" for target in writes])

    def plain(self) -> list:
        return [word for word in self.args if not word.startswith("-")]


def _words(command: str) -> list:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=_PUNCTUATION)
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    try:
        return list(lexer)
    except ValueError:  # an unclosed quote: the words as they are
        return re.sub(r"([;&|\n()]+|>+)", r" \1 ", command).split(" ")


def steps(command: str, cwd: str, depth: int = 0) -> list:
    """Every simple command in a shell command, the ones inside `bash -c`, `eval`, `find -exec` and `$(...)`
    included."""
    command = _COMMENT.sub(r"\1", command.replace("\\\n", " "))
    groups, words, writes, target = [], [], [], None
    for word in _words(command):
        if not word:
            continue
        if target is not None:
            if target:
                writes.append(word)
            target = None
        elif set(word) <= set(_PUNCTUATION) and ("<" in word or ">" in word):
            target = word in (">", ">|", "&>")
            if words and words[-1].isdigit():
                words.pop()
        elif set(word) <= _SEPARATORS:
            groups.append((words, writes))
            words, writes = [], []
        else:
            words.append(word)
    groups.append((words, writes))

    found, here = [], cwd
    for words, writes in groups:
        inner = [a or b for word in words for a, b in _SUBSTITUTION.findall(word)]
        words = _stripped(words)
        if words[:1] == ["cd"] and len(words) == 2:
            here = os.path.normpath(os.path.join(here, os.path.expanduser(words[1])))
            continue
        if words or writes:
            step = Step(words, here, writes)
            found.append(step)
            if step.program in _SHELLS:
                at = next((i for i, a in enumerate(step.args) if a.startswith("-") and a.endswith("c")), None)
                if at is not None and at + 1 < len(step.args):
                    inner.append(step.args[at + 1])
            elif step.program == "eval":
                inner.append(" ".join(step.args))
            elif step.program == "find":
                for i, arg in enumerate(step.args):
                    if arg in ("-exec", "-execdir"):
                        inner.append(shlex.join(a for a in step.args[i + 1:] if a not in (";", "+")))
        if depth < 3:
            for text in inner:
                found += steps(text, here, depth + 1)
    return found


def _stripped(words: list) -> list:
    """The words from the program on: assignments, `sudo`, `xargs` and the like, with their flags, are passed over."""
    at = 0
    while at < len(words):
        word = words[at]
        if _ASSIGNMENT.match(word) or word == "$":
            at += 1
        elif (words[at:at + 2] in (["op", "run"], ["doppler", "run"]) or word == "dotenv") and "--" in words[at:]:
            at = words.index("--", at) + 1
        elif os.path.basename(word) in _PREFIXES:
            wrapper = os.path.basename(word)
            at += 1
            while at < len(words) and (words[at].startswith("-") or words[at] == "{}" or _DURATION.match(words[at])):
                if wrapper == "flock" and words[at] == "-c":
                    break
                at += 2 if words[at] in _VALUE_FLAGS.get(wrapper, ()) else 1
            if wrapper == "flock":
                at += 1  # the lock file
                if words[at:at + 1] == ["-c"]:
                    return ["sh", *words[at:]]
        elif words[at:at + 2] in (["bundle", "exec"], ["pnpm", "exec"], ["yarn", "dlx"], ["pnpm", "dlx"]):
            at += 2
        else:
            break
    return words[at:]


def _git(step: Step) -> tuple:
    """(subcommand, its arguments, the folder git works in) of a git step."""
    args, folder, i = step.args, step.cwd, 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args):
            folder = os.path.normpath(os.path.join(folder, os.path.expanduser(args[i + 1])))
        i += 2 if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    return (args[i], args[i + 1:], folder) if i < len(args) else ("", [], folder)


def _ask_git(folder: str, *args) -> str | None:
    """git's answer, or None when it cannot give one."""
    try:
        done = timebox.run(["git", "--no-optional-locks", "-C", folder, *args], capture_output=True, text=True,
                           timeout=5)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return done.stdout if done.returncode == 0 else None


def _short(args: list, letter: str) -> bool:
    """Whether a one-letter flag is given, alone or with others."""
    return any(a.startswith("-") and not a.startswith("--") and letter in a[1:] for a in args)


def _method(args: list) -> str:
    """The HTTP method a curl or `gh api` call names, else ""."""
    for i, arg in enumerate(args):
        if arg in ("-X", "--request", "--method") and i + 1 < len(args):
            return args[i + 1].upper()
        for flag in ("--request=", "--method=", "-X"):
            if arg.startswith(flag) and len(arg) > len(flag):
                return arg[len(flag):].upper()
    return ""


_CURL_SENDS = ("-d", "--data", "-F", "--form", "-T", "--upload-file", "--json")
_LOCAL = re.compile(r"^(?:https?://)?(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(?:[:/]|$)", re.I)


def _curl(step: Step) -> str:
    """"delete", "send" or "" for a curl, wget or httpie step that stays on this machine or only reads."""
    urls = [a for a in step.args if "://" in a or _LOCAL.match(a)]
    if urls and all(_LOCAL.match(u) for u in urls):
        return ""
    method = _method(step.args)
    if step.program in ("http", "https", "xh"):
        method = next((a for a in step.args if a in ("POST", "PUT", "PATCH", "DELETE")), method)
    if method == "DELETE":
        return "delete"
    sends = (method in ("POST", "PUT", "PATCH")
             or (step.program == "curl" and any(a.startswith(_CURL_SENDS) for a in step.args))
             or (step.program == "wget" and any(a.startswith(("--post", "--body")) for a in step.args)))
    return "send" if sends else ""


def _gh_api(step: Step) -> str:
    """What a `gh api` step does: "", "delete", "merge", "release" or "post"."""
    args = step.args[1:]
    fields = any(a.startswith(("-f", "-F", "--field", "--raw-field", "--input")) for a in args)
    method = _method(args) or ("POST" if fields else "GET")
    text = " ".join(args)
    if "graphql" in args:
        if "mutation" not in text and "--input" not in text and "@" not in text:
            return ""
        if re.search(r"delete", text, re.I):
            return "delete"
        if re.search(r"merge(PullRequest|Branch)|enablePullRequestAutoMerge", text):
            return "merge"
        return "release" if re.search(r"createRelease|createRef|updateRef", text) else "post"
    if method == "GET":
        return ""
    if method == "DELETE":
        return "delete"
    if re.search(r"/(pulls|merge_requests)/\d+/merge\b|/merges\b", text):
        return "merge"
    return "release" if re.search(r"/(releases|git/refs|git/tags)\b", text) else "post"


# ------------------------------------------------------------------ can't be undone

_SQL = re.compile(r"\bDELETE\s+FROM\b", re.I)


def _unsaved(path: str, cwd: str) -> bool:
    """Whether writing over `path` could lose work saved nowhere else. True when that cannot be told."""
    if path.startswith("/dev/"):
        return False
    if "$" in path or "*" in path or "`" in path:
        return True
    full = Path(cwd, os.path.expanduser(path))
    try:
        if not full.is_file() or full.stat().st_size == 0:
            return False
        real = full.resolve()
    except OSError:
        return True
    if any((folder / ".git").exists() for folder in real.parents):
        said = _ask_git(str(real.parent), "status", "--porcelain", "--ignored", "--untracked-files=all", "--",
                        str(real))
        return said is None or bool(said.strip())  # "" is a tracked file with nothing uncommitted
    temporary = [os.path.realpath(t) for t in (tempfile.gettempdir(), "/tmp")]
    return not any(str(real).startswith(t + os.sep) for t in temporary)


def _git_loses(sub: str, args: list, folder: str) -> str:
    flags, plain = set(args), [a for a in args if not a.startswith("-")]
    force = "--force" in flags or _short(args, "f")
    if sub == "reset" and flags & {"--hard", "--merge"}:
        return "discards uncommitted work"
    if sub == "clean" and force:
        return "deletes files git does not track"
    if sub == "checkout" and (force or "-B" in flags or "--" in flags or "." in plain
                              or any(os.path.exists(os.path.join(folder, a)) for a in plain)):
        return "may write over uncommitted work"
    if sub == "switch" and (force or "-C" in flags or flags & {"--discard-changes", "--force-create"}):
        return "may write over uncommitted work or move a branch"
    if sub == "restore" and not (flags & {"--staged", "-S"} and not flags & {"--worktree", "-W"}):
        return "writes over uncommitted work"
    if sub == "stash" and plain[:1] in (["drop"], ["clear"]):
        return "drops stashed work"
    if sub == "rm" and force:
        return "deletes uncommitted work"
    if sub == "branch" and (force or _short(args, "D") or _short(args, "M")):
        return "deletes or overwrites a branch"
    if sub == "tag" and (force or flags & {"-d", "--delete"}):
        return "deletes or moves a tag"
    if sub == "push" and (force or flags & {"-d", "--delete", "--mirror", "--prune"}
                          or any(a.startswith("--force") for a in args)
                          or any(a.startswith(("+", ":")) for a in plain)):
        return "writes over or deletes what is on the remote"
    if sub == "worktree" and plain[:1] == ["remove"] and force:
        return "deletes a worktree with its uncommitted work"
    if (sub == "reflog" and plain[:1] in (["expire"], ["delete"])) or (sub == "update-ref" and "-d" in flags) \
            or (sub == "gc" and any(a.startswith("--prune") for a in args)) or sub in ("filter-branch", "filter-repo"):
        return "removes history"
    return ""


def _loses(step: Step) -> str:
    """Why a step cannot be undone, else ""."""
    program, args, plain = step.program, step.args, step.plain()
    if any(_unsaved(target, step.cwd) for target in step.writes):
        return "writes over work saved nowhere else"
    if program in ("rm", "unlink", "shred", "truncate", "srm"):
        return "deletes permanently"
    if program == "find" and "-delete" in args:
        return "deletes permanently"
    if program == "git":
        sub, rest, folder = _git(step)
        return _git_loses(sub, rest, folder)
    if program in ("cp", "mv") and len(plain) >= 2 and not (_short(args, "n") or "--no-clobber" in args):
        *sources, into = plain
        folder = os.path.isdir(os.path.join(step.cwd, os.path.expanduser(into)))
        targets = [os.path.join(into, os.path.basename(s)) for s in sources] if folder else [into]
        if any(_unsaved(t, step.cwd) for t in targets):
            return "writes over work saved nowhere else"
    if program == "tee" and not (_short(args, "a") or "--append" in args):
        if any(_unsaved(t, step.cwd) for t in plain):
            return "writes over work saved nowhere else"
    if program == "dd" and any(a.startswith("of=") and _unsaved(a[3:], step.cwd) for a in args):
        return "writes over work saved nowhere else"
    if program == "rsync" and any(a.startswith(("--delete", "--remove-source")) for a in args):
        return "deletes permanently"
    if program == "gh" and (plain[:2] in (["repo", "delete"], ["release", "delete"], ["release", "delete-asset"])
                            or (plain[:1] == ["api"] and _gh_api(step) == "delete")):
        return "deletes permanently"
    if program == "glab" and plain[1:2] == ["delete"]:
        return "deletes permanently"
    if program in ("curl", "http", "https", "xh") and _curl(step) == "delete":
        return "deletes on another machine"
    if program in ("npm", "pnpm", "yarn") and plain[:1] == ["unpublish"]:
        return "removes a published package"
    if program == "docker" and set(plain[:2]) & {"prune", "rm", "rmi"}:
        return "deletes containers, images or volumes"
    if program in ("kubectl", "gsutil", "gcloud", "az", "aws") and set(plain) & {"delete", "rm", "rb"}:
        return "deletes permanently"
    if program == "aws" and "--delete" in args:
        return "deletes permanently"
    if (program == "diskutil" and any(a.lower().startswith("erase") for a in plain)) or program.startswith("mkfs"):
        return "erases a disk"
    if program == "xcrun" and plain[:1] == ["simctl"] and set(plain[1:2]) & {"delete", "erase"}:
        return "erases a simulator"
    if program in ("psql", "mysql", "sqlite3") and _SQL.search(step.text):
        return "deletes rows"
    return ""


def destroys(command: str, cwd: str) -> list:
    """[(step text, why it cannot be undone)] of a shell command."""
    return [(step.text, why) for step in steps(command, cwd) for why in [_loses(step)] if why]


_MCP_DELETES = re.compile(r"delete|destroy|purge|erase|executedestructive|clear_session", re.I)


def destroys_mcp(tool: str) -> bool:
    return tool.startswith("mcp__") and bool(_MCP_DELETES.search(tool.split("__")[-1]))


# ------------------------------------------------------------------ merging and releasing

_TAG_LISTS = ("-l", "--list", "-n", "-v", "--verify", "--contains", "--no-contains", "--points-at", "--merged",
              "--no-merged", "--sort", "--column", "-d", "--delete")


def _pushes_tag(args: list, folder: str) -> bool:
    if "--tags" in args or "--follow-tags" in args or "--mirror" in args:
        return True
    specs = [a.lstrip("+") for a in args if not a.startswith("-")][1:]  # the first word is the remote
    if "tag" in specs:
        return True
    for spec in specs:
        if spec.startswith(":"):
            continue
        source, _, target = spec.partition(":")
        if "refs/tags/" in spec:
            return True
        said = _ask_git(folder, "show-ref", "--verify", f"refs/tags/{source or target}")
        if said is not None or timebox.missed():  # unread counts as a tag
            return True
    return False


# Publishing to a store or a public package registry: both "leaves your control" and "merging and releasing".
def _to_registry(step: Step) -> bool:
    program, args, plain = step.program, step.args, step.plain()
    if program in ("npm", "pnpm", "yarn", "bun", "cargo", "poetry", "uv", "flit", "hatch", "vsce", "ovsx"):
        return "publish" in plain[:2]
    if program == "twine":
        return plain[:1] == ["upload"]
    if program in ("python", "python3"):
        return "twine" in args and "upload" in args
    if program in ("gem", "helm"):
        return plain[:1] == ["push"]
    if program == "pod":
        return plain[:2] in (["trunk", "push"], ["repo", "push"])
    if program == "docker":
        return "push" in plain[:3] or "--push" in args
    if program in ("dotnet", "nuget"):
        return "push" in plain[:2]
    if program in ("mvn", "gradle", "gradlew"):
        return any(re.search(r"deploy|publish|upload", a, re.I) for a in plain)
    if program == "xcrun":
        return "altool" in plain[:1] and any(a.startswith("--upload") for a in args)
    if program == "xcodebuild":  # an export may upload: its options file, not the command, says
        return "-exportArchive" in args
    if program == "fastlane":
        return bool(plain)
    if program == "eas":
        return plain[:1] == ["submit"] or "--auto-submit" in args
    return False


def _releases(step: Step) -> str:
    """"tag", "release", "release_delete", "registry", "merge" (one whose checks cannot be read) or ""."""
    program, args, plain = step.program, step.args, step.plain()
    if program == "git":
        sub, rest, folder = _git(step)
        if sub == "tag" and any(not a.startswith("-") for a in rest) \
                and not any(a.split("=", 1)[0] in _TAG_LISTS for a in rest):
            return "tag"
        return "tag" if sub == "push" and _pushes_tag(rest, folder) else ""
    if program in ("gh", "glab"):
        if plain[:1] == ["release"] and plain[1:2] not in ([], ["list"], ["view"], ["download"]):
            return "release_delete" if plain[1].startswith("delete") else "release"
        if plain[:2] == ["workflow", "run"]:  # a workflow may release, and the command cannot say
            return "release"
        if plain[:1] == ["api"]:
            found = _gh_api(step)
            if found == "merge":  # the plain pull-request merge is the Merging gate's own, with its checks
                return "" if re.search(r"/(pulls|merge_requests)/\d+/merge\b", step.text) else "merge"
            return "release" if found == "release" else ""
        return ""
    return "registry" if _to_registry(step) else ""


_MCP_MERGES = re.compile(r"merge_?(pull|merge|pr\b|branch)|enable_?(pr_?)?auto_?merge", re.I)
_MCP_RELEASES = re.compile(r"(create|update|publish|push)_?(release|tag)", re.I)


def releases(event: dict, command: str, cwd: str) -> list:
    """[(kind, step text)] of what a call releases, or merges by a way the merge checks cannot read."""
    tool = event["tool"]
    if tool == "Bash":
        return [(kind, step.text) for step in steps(command, cwd) for kind in [_releases(step)] if kind]
    if tool.startswith("mcp__"):
        name = tool.split("__")[-1]
        if _MCP_MERGES.search(name):
            return [("merge", tool)]
        if _MCP_RELEASES.search(name):
            return [("release", tool)]
    return []


# ------------------------------------------------------------------ leaves your control

_DEPLOYS = {"netlify": {"deploy"}, "firebase": {"deploy"}, "wrangler": {"deploy", "publish", "pages"},
            "fly": {"deploy"}, "flyctl": {"deploy"}}
_GH_READS = {"view", "list", "status", "checks", "diff", "checkout", "download", "watch", "clone"}
_GH_SHOWS = {"view", "list", "status", "checks", "diff", "watch"}  # print only
_GIT_WRITES = {"push", "commit", "add", "reset", "merge", "rebase", "checkout", "switch", "restore", "rm", "mv", "tag",
               "branch", "stash", "apply", "am", "cherry-pick", "revert", "pull", "clean", "worktree", "config"}
_REMOTE_PATH = re.compile(r"^(?:[\w.-]+@)?[\w.-]{2,}:")


def _slug(url: str) -> str:
    found = re.search(r"([^/:\s]+/[^/\s]+?)(?:\.git)?/?\s*$", url or "")
    return found.group(1).lower() if found else ""


def _own_repository(folder: str, named: str | None) -> bool:
    """Whether a pull request opened from `folder` goes to the project's own repository: its one remote is `origin`,
    and no other repository is named. False when that cannot be told."""
    remotes = (_ask_git(folder, "remote") or "").split()
    if remotes != ["origin"]:  # a second remote may be the repository a fork's pull request goes to
        return False
    mine = _slug(_ask_git(folder, "remote", "get-url", "origin") or "")
    return bool(mine) and (named is None or _slug(named) == mine)


def _named_repo(args: list) -> str | None:
    for i, arg in enumerate(args):
        if arg in ("-R", "--repo") and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--repo="):
            return arg.split("=", 1)[1]
    return None


def _names_this_repository(project: str, named: str) -> bool:
    """Whether a `-R` value is exactly the project's own repository on github.com. False when that cannot be told."""
    from . import routine

    if not re.fullmatch(r"(?:(?:https://)?github\.com/)?[\w.-]+/[\w.-]+", named, re.A):  # no other host
        return False
    url = (_ask_git(project, "remote", "get-url", "origin") or "").strip()
    return routine.on_github(url) and _own_repository(project, named)


def _repo_flags(args: list) -> tuple | None:
    """(the arguments without `-R`/`--repo`, the values given), or None when a flag is written another way or a word
    is left for the shell to work out."""
    rest, named, words = [], [], iter(args)
    for arg in words:
        if set(arg) & set("$`{}*?["):
            return None
        if arg in ("-R", "--repo"):
            named.append(next(words, ""))
        elif arg.startswith("--repo="):
            named.append(arg.split("=", 1)[1])
        elif re.match(r"-[A-Za-z]*R", arg):
            return None
        else:
            rest.append(arg)
    return rest, named


def _in_own_repository(step: Step, project: str, found: tuple) -> tuple | None:
    """A gh step the reading took for another repository, when every `-R` names this one and the command's two words
    come first. A view or listing sends nothing, nor does `pr create`; a pull request or issue command that posts is
    still one that posts. Anything else, a merge included, stays as it was found."""
    flags = _repo_flags(step.args)
    if not flags or not flags[1] or not all(_names_this_repository(project, value) for value in flags[1]):
        return found
    rest = flags[0]
    noun, verb = (rest + ["", ""])[:2]  # a flag before or between them may take the next word as its value
    if noun in ("pr", "issue", "run", "workflow", "release", "label") and verb in _GH_SHOWS:
        return None
    if noun not in ("pr", "issue") or not verb or verb.startswith("-"):
        return found
    if (noun, verb) == ("pr", "create"):
        return None
    return _leaves_by_gh(Step([step.words[0], *rest], project, step.writes)) or found


def _common(folder: str) -> str | None:
    said = _ask_git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.realpath(said.strip()) if said else None


def _leaves(step: Step, project: str, allowed: list, same_host: bool = False) -> tuple | None:
    """(Outward category, kind) of a step, else None. kind is "release", "registry" or "other"."""
    program, args, plain = step.program, step.args, step.plain()
    if _to_registry(step):
        return "publish", "registry"
    if _releases(step) in ("release", "release_delete"):
        return "publish", "release"
    if program in _DEPLOYS and _DEPLOYS[program] & set(plain[:2]):
        return "publish", "other"
    if program in ("vercel", "surge") and not set(plain[:1]) & {"dev", "build", "login", "logs", "ls", "list", "link"}:
        return "publish", "other"
    if program == "xcrun" and plain[:2] == ["notarytool", "submit"]:
        return "publish", "other"
    if program in ("aws", "gsutil") and set(plain) & {"cp", "sync", "mv"} and plain[-1].startswith(("s3://", "gs://")):
        return "publish", "other"
    if program in ("gh", "glab"):
        found = _leaves_by_gh(step)
        if same_host and program == "gh" and found and found[0] == "other_repos":
            return _in_own_repository(step, project, found)
        return found
    if program == "git":
        sub, rest, folder = _git(step)
        here, there = _common(project), _common(folder)
        if sub in _GIT_WRITES and folder != project and (timebox.missed() or there and here != there):
            return "other_repos", "other"
        if sub == "push":
            names = [a for a in rest if not a.startswith("-")]
            remote = names[0] if names else "origin"
            if not any(a and (remote == a or a in remote) for a in ["origin", *allowed]):
                return "other_repos", "other"
        return None
    if program in ("curl", "wget", "http", "https", "xh"):
        return ("post", "other") if _curl(step) else None
    if program in ("mail", "sendmail", "mutt", "mailx"):
        return "message", "other"
    if program == "osascript" and re.search(r"\b(Mail|Messages)\b|\bsend\b", step.text):
        return "message", "other"
    if program in ("scp", "rsync", "sftp") and any(_REMOTE_PATH.match(a) for a in plain):
        return "other_repos", "other"
    if program == "ssh" and plain:
        return "other_repos", "other"
    return None


def _leaves_by_gh(step: Step) -> tuple | None:
    args, plain = step.args, step.plain()
    noun, verb = (plain + ["", ""])[:2]
    named = _named_repo(args)
    if noun == "api":
        return ("post", "other") if _gh_api(step) == "post" else None
    if noun == "gist" and verb in ("create", "edit"):
        return "publish", "other"
    if noun == "repo":
        if "--public" in args or "public" in args:
            return "publish", "other"
        return ("other_repos", "other") if verb not in _GH_READS | {"set-default"} else None
    if noun in ("pr", "issue", "mr"):
        if verb in _GH_READS or verb in ("merge", ""):
            return None
        if noun in ("pr", "mr") and verb == "create" and _own_repository(step.cwd, named):
            return None  # opening a pull request in your own repository is not posting
        return "post", "other"
    if named and verb not in _GH_READS and not _own_repository(step.cwd, named):
        return "other_repos", "other"
    return None


_MCP_WRITES = re.compile(r"^(create|update|edit|add|transition|upload|submit|share|invite|write)|execute_?write|"
                         r"testflight|app_?store", re.I)
# Servers of the desktop app itself: their tools change the app and this machine, not an outside service.
_APP_SERVERS = re.compile(r"^mcp__(ccd_|Claude_|claude-in-chrome|computer-use|visualize|terminal|scheduled-tasks)")


def leaves(event: dict, command: str, cwd: str, project: str, allowed: list) -> tuple[list, list]:
    """([(category, kind, step text)] of what a call sends out, the steps that open an own-repository pull request and
    are left out)."""
    tool = event["tool"]
    if tool == "Bash":
        found, own = [], []
        # `-R owner/name` may mean another repository where gh is given another host or other settings, and xargs
        # adds arguments the command does not show
        same_host = not any(word in command for word in ("xargs", "XDG_CONFIG_HOME", "HOME=")) \
            and not any(name in command or os.environ.get(name) for name in ("GH_HOST", "GH_CONFIG_DIR"))
        for step in steps(command, cwd):
            hit = _leaves(step, project, allowed, same_host)
            if hit:
                found.append((*hit, step.text))
            elif step.program == "gh" and step.plain()[:2] == ["pr", "create"]:
                own.append(step.text)
        return found, own
    if not tool.startswith("mcp__") or _APP_SERVERS.match(tool):
        return [], []
    name = tool.split("__")[-1]
    if _MCP_MERGES.search(name):
        return [], []
    if re.search(r"create_?(pull_?request|pr)$", name, re.I):
        given = event.get("input") or {}
        named = f"{given.get('owner', '')}/{given.get('repo', '')}" if given.get("repo") else None
        if named and _own_repository(cwd, named):
            return [], [tool]
        return [("post", "other", tool)], []
    if _MCP_RELEASES.search(name):
        return [("publish", "release", tool)], []
    if _MCP_WRITES.search(name):
        return [("post", "other", tool)], []
    return [], []
