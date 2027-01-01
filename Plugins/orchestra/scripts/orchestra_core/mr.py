"""The MR gate's facts: is this Bash command a merge, and what is true about the pull request now.

`classify` reads the command text only (no subprocess), so a command that is not a merge costs nothing. `decide`
gathers the facts best effort (CI state through `gh`, open Critical findings from Foundry's review store, read only)
and never raises. Every subprocess call goes through an injectable `run(args, cwd, timeout) -> stdout | None`, so
tests need no network.

Standard library only. No model calls.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from pathlib import Path

from . import timebox

TIMEOUT_S = 8  # the most one call that gathers facts may take; in a gate, timebox.py limits them all together
CI_WAIT_S = 60  # how long an empty check list is re-checked when the repository has workflows (hook limit: 90 s)
CI_POLL_S = 5
DEFAULT_BRANCHES = ["main", "master"]
SESSION = "session_after_checks"
FOUNDRY_DATA_GLOB = "foundry*"  # under ~/.claude/plugins/data: Foundry's default is foundry-foundry-local
MAX_RUNS_READ = 300

_QUICK = re.compile(r"\b(?:gh|glab|git)\b")
_SPLIT = re.compile(r"&&|\|\||[;|\n]")
_ENV_WORD = re.compile(r"[A-Za-z_]\w*=")
_PREFIX_WORDS = {"sudo", "command", "exec", "time", "env", "nohup"}
_PR_URL = re.compile(r"/(?:pull|merge_requests)/(\d+)")
_API_MERGE = re.compile(r"/(?:pulls|merge_requests)/(\d+)/merge\b")


def _tokens(text: str) -> list[str]:
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


_REDIRECT = re.compile(r"^(\d*|&)(>>?|<)")
_VALUE_FLAGS = {"--repo", "-R", "--body", "-b", "--body-file", "-F", "--subject", "-t", "--match-head-commit",
                "--author-email", "-A"}


def _after_merge(args: list[str]) -> tuple[list[str], str | None]:
    """(positional words after `merge`, the --repo value): flag values are not positional words."""
    at = next((i for i, a in enumerate(args) if a == "merge"), None)
    rest, positional, repo, skip = (args[at + 1:] if at is not None else []), [], None, False
    for i, a in enumerate(rest):
        if skip:
            skip = False
            continue
        if _REDIRECT.match(a):  # `2>&1`, `>out.txt`, `2>/dev/null`; a bare `>` takes the next word as its file
            skip = a.rstrip("&0123456789-") in (">", ">>", "<", "&>", "&>>", "2>", "2>>", "1>", "1>>")
            continue
        if a.startswith("--repo="):
            repo = a.split("=", 1)[1]
        elif a in _VALUE_FLAGS:
            skip = True
            if a in ("--repo", "-R") and i + 1 < len(rest):
                repo = rest[i + 1]
        elif not a.startswith("-"):
            positional.append(a)
    return positional, repo


def _number(words: list[str]) -> str | None:
    for w in words:
        if w.isdigit():
            return w
        found = _PR_URL.search(w)
        if found:
            return found.group(1)
    return None


def _push_target(rest: list[str], branches: list[str], current_branch) -> str | None:
    """The default branch a `git push` (its arguments after `push`) updates, else None."""
    flags = [a for a in rest if a.startswith("-")]
    words = [a for a in rest if not a.startswith("-")]
    specs = words[1:]  # the first word is the remote
    if "--all" in flags or "--mirror" in flags:
        return branches[0] if branches else None
    for spec in specs:
        spec = spec.lstrip("+")
        dst = spec.split(":", 1)[1] if ":" in spec else spec
        dst = dst.removeprefix("refs/heads/")
        if dst == "HEAD" and current_branch is not None:
            dst = current_branch() or ""
        if dst in branches:
            return dst
    if not specs and current_branch is not None:
        now = current_branch()
        if now in branches:
            return now
    return None


def _segment(text: str, branches: list[str], current_branch) -> dict | None:
    t = _tokens(text)
    while t and (_ENV_WORD.match(t[0]) or t[0] in _PREFIX_WORDS):
        t = t[1:]
    if not t:
        return None
    prog, args = Path(t[0]).name, t[1:]
    words = [a for a in args if not a.startswith("-")]
    if prog in ("gh", "glab"):
        noun = "pr" if prog == "gh" else "mr"
        if words[:2] == [noun, "merge"]:
            positional, repo = _after_merge(args)
            ref = positional[0] if positional else None
            n = _number(positional[:1])
            label = "PR" if prog == "gh" else "MR"
            target = (f"{label} #{n}" if n else f"the {label} of {ref}" if ref else "the current branch's pull request")
            return {"tool": prog, "what": f"{prog} {noun} merge", "number": n, "ref": ref, "repo": repo,
                    "target": target}
        if words[:1] == ["api"]:
            for w in words[1:]:
                found = _API_MERGE.search(w)
                if found:
                    n = found.group(1)
                    return {"tool": prog, "what": f"{prog} api merge", "number": n, "target": f"#{n}"}
        return None
    if prog == "git":
        at = next((i for i, a in enumerate(args[:4]) if a == "push"), None)
        if at is None:
            return None
        dst = _push_target(args[at + 1:], branches, current_branch)
        if dst:
            return {"tool": "git", "what": f"git push to {dst}", "number": None, "target": f"branch {dst}"}
    return None


_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.S | re.M)


def _without_heredocs(command: str) -> str:
    """The command with the text of its here-documents taken out: that text is data fed to a program (a script
    that mentions `gh pr merge`), not a command that runs. The line that starts the here-document stays."""
    return _HEREDOC.sub(lambda m: m.group(0).split("\n", 1)[0] + "\n", command)


def classify(command: str, branches: list[str] | None = None, current_branch=None) -> dict | None:
    """What kind of merge this command is ({tool, what, number, target}), or None when it is not one.
    `current_branch` is called only for a push that names no branch."""
    if not command or not _QUICK.search(command) or not re.search(r"merge|push", command):
        return None
    command = _without_heredocs(command)
    branches = list(branches or DEFAULT_BRANCHES)
    for part in _SPLIT.split(command):
        found = _segment(part, branches, current_branch)
        if found:
            return found
    return None


def merge_unticked(settings: dict) -> bool:
    """Whether Autonomous Mode is on with merging unticked: a pull request merge then asks unless the checks of its
    head commit are green. autonomous.stops is there only while the mode is on."""
    ticked = settings.get("autonomous.stops")
    return ticked is not None and "merging" not in ticked


_API_ENDPOINT = re.compile(r"/?repos/([\w.-]+/[\w.-]+)/pulls/\d+/merge")


def plain_merge(command: str, cwd) -> dict | None:
    """What is read from a command that is exactly one plain pull request merge, optionally after `cd <path> &&`:
    `folder`, where it runs; `match_head`, the commit it pins; `repo`, the repository an API path names. None for any
    other command."""
    from . import routine  # late: routine imports modules that import this one

    try:
        words, folder = routine._parse(command, str(cwd))
    except Exception:
        return None
    if words[0] not in ("gh", "glab") or len(words) < 3:
        return None
    # one-letter flags written together, or joined to a value, can shift which word names the pull request
    if any(w.startswith("-") and not w.startswith("--") and len(w) > 2 for w in words):
        return None
    if any(w == "--auto" or w.startswith(("--auto=", "--hostname")) for w in words):
        return None
    out: dict = {"folder": folder}
    if words[1:3] == ["pr" if words[0] == "gh" else "mr", "merge"]:
        for number, word in enumerate(words):
            if word == "--match-head-commit":
                out["match_head"] = words[number + 1] if number + 1 < len(words) else ""
            elif word.startswith("--match-head-commit="):
                out["match_head"] = word.split("=", 1)[1]
        return out
    # the merge path is the endpoint itself, and only flags that set the method or a field follow it
    named = _API_ENDPOINT.fullmatch(words[2]) if words[1] == "api" else None
    rest = words[3:]
    if not named or len(rest) % 2 or not all(flag in _API_FLAGS and "/merge" not in value
                                             for flag, value in zip(rest[::2], rest[1::2])):
        return None
    out["repo"] = named[1]
    return out


_API_FLAGS = {"-X", "--method", "-f", "--raw-field", "-F", "--field"}
_GH = re.compile(r"(?<![\w.-])(?:gh|glab)(?![\w-])")
_MERGE_WORD = re.compile(r"(?<![\w-])merge(?![\w-])")
_MENTIONS = re.compile(
    r"(?<![\w.-])(?:pr|mr)\s+(?:-[^\s;&|()]+(?:\s+[^\s;&|()-][^\s;&|()]*)?\s+)*?(?:merge(?![\w-])|\$)"
    r"|\b(?:gh|glab)\s+\$\S+\s+merge(?![\w-])"
    r"|/(?:pulls|merge_requests)/[^/\s]+/merge(?![\w-])|repos/\S+/merges(?![\w-])"
    r"|mergePullRequest|enablePullRequestAutoMerge")


_REDIRECTION = re.compile(r"(?:(?<![\w-])\d+|&)?(?:>>?\|?|<{1,3})&?[ \t]*[^\s;&|()<>]*")
# a `{`, `$` or backtick where gh's own words stand, before the verb: what runs cannot be told from the text
_BUILT_WORDS = re.compile(
    r"(?<![\w.-])(?:gh|glab)(?![\w-])"
    r"(?:[{$`]"
    r"|[^\n;&|]*?[{$`][^\n;&|]*?(?<![\w-])merge(?![\w-])"
    r"|(?:[ \t]+-[^\s;&|]*)*[ \t]+(?:[^\s;&|{$`-]*[{$`]"
    r"|(?!api(?![\w-]))[^\s;&|-][^\s;&|]*(?:[ \t]+-[^\s;&|]*)*[ \t]+[^\s;&|{$`-]*[{$`]))")


def mentions_merge(command: str) -> bool:
    """Whether the command's text, quotes and backslashes aside, names a pull request merge anywhere: the words gh (or
    glab) and merge both stand in it, whatever is between them, or it builds the words of a gh or glab command."""
    text = re.sub(r"[\"'\\]", "", command.replace("\\\n", ""))
    # also as it reads once each substitution has printed nothing: it may stand inside a word
    whole = (text, re.sub(r"`[^`]*`|\$\([^()]*\)", "", text))
    if any(_GH.search(one) and _MERGE_WORD.search(one) for one in whole):
        return True
    return any(_MENTIONS.search(one) or _BUILT_WORDS.search(one)
               for one in (*whole, _REDIRECTION.sub(" ", text)))


def only_looks(command: str, cwd) -> bool:
    """Whether the command is one plain `grep`, `rg`, `echo` or `git log`, which only show what they name."""
    from . import routine

    try:
        words, _ = routine._parse(command, str(cwd))
    except Exception:
        return False
    return words[0] in ("grep", "rg", "echo") or words[:2] == ["git", "log"]


def only_quotes(command: str, cwd) -> bool:
    """Whether the command is one `git commit` or `gh pr create` whose quoted words alone could name a merge: each is
    one argument the shell runs nothing of. False when that cannot be told."""
    from . import routine

    text, bare, at = command.strip(), [], 0
    while at < len(text):
        quote = text[at]
        if quote not in "\"'":
            bare.append(quote)
            at += 1
            continue
        end = text.find(quote, at + 1)
        if end < 0 or (quote == '"' and set(text[at + 1:end]) & set("$`\\")):
            return False
        bare.append("_")
        at = end + 1
    try:
        words, _ = routine._parse("".join(bare), str(cwd))
    except Exception:
        return False
    return words[:2] == ["git", "commit"] or words[:3] == ["gh", "pr", "create"]


def gh_target(info: dict) -> list[str]:
    """The pull request a gh command names (a number, a URL or a branch), and its repository: the arguments that
    make `gh pr view` and `gh pr checks` look at that pull request, not at the current branch's."""
    ref = info.get("ref") or info.get("number")
    return ([ref] if ref else []) + (["-R", info["repo"]] if info.get("repo") else [])


def action_key(info: dict, workdir, branch) -> str:
    """What an approval is about: this merge of this pull request (or this push), not the command's exact text, so a
    yes covers the same action asked again (a retry, or the call with other commands around it)."""
    named = info.get("ref") or info.get("number")
    if info["tool"] == "gh" and info["what"].endswith("merge") and not named:
        return f"{info['what']}|{Path(str(workdir))}|{branch or ''}"
    return f"{info['what']}|{info.get('repo') or ''}|{named or info['target']}"


def command_dir(command: str, cwd) -> Path:
    """The folder the command runs in: the tool call's own working directory (not the folder the session was started
    in, which need not be the repository), moved by a leading `cd <folder> &&` when there is one."""
    here = Path(str(cwd))
    try:
        words = shlex.split(command.strip().split("&&")[0].split(";")[0])
    except ValueError:
        return here
    if len(words) == 2 and words[0] == "cd":
        target = Path(words[1]).expanduser()
        target = target if target.is_absolute() else here / target
        if target.is_dir():
            return target
    return here


def effective_who(settings: dict, sources: dict | None = None) -> str:
    """`gates.mr.who`, with conduct.merge_without_asking as its alias while the user has not set `who`.
    `settings` are those in force (settings.load): a project file's alias is in them only after the user's yes."""
    sources = sources or {}
    who = settings.get("gates.mr.who", "user")
    given = sources.get("gates.mr.who")
    unset = given == "default" if given is not None else who == "user"
    if unset and settings.get("conduct.merge_without_asking"):
        return SESSION
    return who


# ------------------------------------------------------------------ running things

def run_command(args: list[str], cwd, timeout: float) -> str | None:
    """Standard output of a command, or None when it cannot run or times out. A nonzero exit still gives its
    output (`gh pr checks` exits 8 while checks are pending)."""
    try:
        done = timebox.run(args, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return done.stdout


class _Budget:
    def __init__(self, run, cwd, total: float = TIMEOUT_S):
        self.run, self.cwd = run or run_command, cwd
        self.end = time.monotonic() + total

    def __call__(self, args: list[str]) -> str | None:
        left = self.end - time.monotonic()
        if left <= 0:
            return None
        try:
            return self.run(args, self.cwd, min(TIMEOUT_S, left))
        except Exception:
            return None


def git_branch(cwd, run=None) -> str | None:
    out = _Budget(run, cwd)(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    return out.strip() if out and out.strip() else None


# ------------------------------------------------------------------ CI

_PASS, _FAIL, _WAIT = "pass", "fail", "pending"


def _word_bucket(word: str) -> str:
    w = str(word or "").upper()
    if w in {"SUCCESS", "PASS", "NEUTRAL", "SKIPPED", "SKIPPING"}:
        return _PASS
    if w in {"FAILURE", "FAIL", "ERROR", "TIMED_OUT", "CANCELLED", "CANCEL", "ACTION_REQUIRED", "STARTUP_FAILURE"}:
        return _FAIL
    return _WAIT


def _verdict(items: list[tuple[str, str]]) -> tuple[str, str] | None:
    """[(name, bucket)] -> (green | red | pending, detail); None when there are no checks."""
    if not items:
        return None
    bad = [n for n, b in items if b == _FAIL]
    if bad:
        return "red", f"{len(bad)} failing: {', '.join(bad[:5])}"
    waiting = [n for n, b in items if b == _WAIT]
    if waiting:
        return "pending", f"{len(waiting)} still running: {', '.join(waiting[:5])}"
    return "green", f"{len(items)} checks passed"


def _from_checks(out: str | None) -> tuple[str, str] | None:
    try:
        data = json.loads(out or "")
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    items = []
    for e in data:
        if isinstance(e, dict):
            items.append((str(e.get("name") or "check"), _word_bucket(e.get("bucket") or e.get("state"))))
    return _verdict(items)


def _from_rollup(out: str | None) -> tuple[str, str] | None:
    try:
        data = json.loads(out or "")
    except ValueError:
        return None
    rollup = data.get("statusCheckRollup") if isinstance(data, dict) else None
    if not isinstance(rollup, list):
        return None
    if not rollup:  # gh answered, and the pull request has no checks at all: no CI is configured
        return "none", "no CI is configured: the pull request has no checks"
    items = []
    for e in rollup:
        if isinstance(e, dict):
            word = e.get("conclusion") or e.get("state") or e.get("status")
            items.append((str(e.get("name") or e.get("context") or "check"), _word_bucket(word)))
    return _verdict(items)


def workflow_files(project) -> list[Path]:
    """The GitHub workflow files of the repository (the project folder or a parent); [] when there are none."""
    try:
        here = Path(str(project)).resolve()
    except (OSError, ValueError):
        return []
    for folder in [here, *here.parents]:
        flows = folder / ".github" / "workflows"
        try:
            found = sorted(f for f in flows.iterdir() if f.suffix in (".yml", ".yaml")) if flows.is_dir() else []
        except OSError:
            return []
        if found:
            return found
        if (folder / ".git").exists():
            break
    return []


def has_workflows(project) -> bool:
    return bool(workflow_files(project))


_EVENTS = ("pull_request", "pull_request_target", "push")


def _unquote(text: str) -> str:
    text = text.split(" #")[0].strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1]
    return text


def _items(text: str) -> list[str] | None:
    """Values of an inline list `[a, b]` or a single scalar; None when it is not one."""
    text = text.split(" #")[0].strip()
    if text.startswith("[") and text.endswith("]"):
        return [_unquote(x) for x in text[1:-1].split(",") if x.strip()]
    return [_unquote(text)] if text and text[0] not in "{|>&*" else None


def _workflow_events(lines: list[str]) -> dict | None:
    """{event: {"paths": [...] | None, "paths-ignore": [...] | None}} for the push and pull request events of one
    workflow; None when the file is not shaped in a way this small reader understands."""
    rows = [(len(l) - len(l.lstrip(" ")), l.strip()) for l in lines if l.strip() and not l.strip().startswith("#")]
    start = next((n for n, (ind, t) in enumerate(rows) if ind == 0 and re.match(r"""["']?(on|true)["']?\s*:""", t)), None)
    if start is None:
        return None
    head = rows[start][1].split(":", 1)[1].strip()
    out: dict = {}
    if head:  # `on: push` or `on: [push, pull_request]`
        names = _items(head)
        if names is None:
            return None
        return {e: {"paths": None, "paths-ignore": None} for e in names if e in _EVENTS}
    block = []
    for ind, t in rows[start + 1:]:
        if ind == 0:
            break
        block.append((ind, t))
    if not block:
        return None
    base = block[0][0]
    n = 0
    while n < len(block):
        ind, t = block[n]
        n += 1
        if ind != base:
            continue
        if t.startswith("- "):  # a list of event names
            name = _unquote(t[2:])
            if name in _EVENTS:
                out[name] = {"paths": None, "paths-ignore": None}
            continue
        name, _, rest = t.partition(":")
        name = _unquote(name)
        sub = []
        while n < len(block) and block[n][0] > base:
            sub.append(block[n])
            n += 1
        if name not in _EVENTS:
            continue
        filters = {"paths": None, "paths-ignore": None}
        k = 0
        while k < len(sub):
            sind, st = sub[k]
            k += 1
            key, _, val = st.partition(":")
            if key not in filters or sind != sub[0][0]:
                continue
            if val.strip():
                got = _items(val)
                if got is None:
                    return None
                filters[key] = got
                continue
            values = []
            while k < len(sub) and sub[k][0] >= sind and sub[k][1].startswith("- "):
                values.append(_unquote(sub[k][1][2:]))
                k += 1
            filters[key] = values
        out[name] = filters
    return out


def _glob(pattern: str) -> "re.Pattern":
    out, i = "", 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
            continue
        if pattern.startswith("**", i):
            out += ".*"
            i += 2
            continue
        out += "[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c)
        i += 1
    return re.compile(out + r"\Z")


def _selected(path: str, patterns: list[str]) -> bool:
    """GitHub's rule: the last matching pattern wins, and a `!` pattern excludes."""
    hit = False
    for pat in patterns:
        neg = pat.startswith("!")
        if _glob(pat[1:] if neg else pat).match(path):
            hit = not neg
    return hit


def would_trigger(workflows: list[Path], files: list[str] | None) -> bool | None:
    """Whether at least one workflow runs for a change to these files; None when that cannot be told (the files
    are unknown, or a workflow is not shaped in a way this reader understands). Conservative: unsure is None."""
    if files is None:
        return None
    unsure = False
    for wf in workflows:
        try:
            events = _workflow_events(wf.read_text(errors="replace").splitlines())
        except OSError:
            events = None
        if events is None:
            unsure = True
            continue
        for filters in events.values():
            paths, ignore = filters["paths"], filters["paths-ignore"]
            if paths is None and ignore is None:
                return True
            if paths is not None and any(_selected(f, paths) for f in files):
                return True
            if ignore is not None and any(not _selected(f, ignore) for f in files):
                return True
    return None if unsure else False


def changed_files(info: dict, call) -> list[str] | None:
    number = gh_target(info)
    try:
        data = json.loads(call(["gh", "pr", "view", *number, "--json", "files"]) or "")
        files = [str(f["path"]) for f in data["files"]]
    except (ValueError, KeyError, TypeError):
        return None
    return files


def _poll(info: dict, call) -> tuple[str, str] | None:
    number = gh_target(info)
    found = _from_checks(call(["gh", "pr", "checks", *number, "--json", "name,state,bucket"]))
    if found is None:
        found = _from_rollup(call(["gh", "pr", "view", *number, "--json", "statusCheckRollup"]))
    return found


def _poll_head(info: dict, call) -> tuple[str, str] | None:
    """`_poll`, tied to the pull request's head commit: the head and its checks come from one answer, and the checks
    are those of the last commit listed, which must be that head. Green needs at least one check that succeeded."""
    out = call(["gh", "pr", "view", *gh_target(info), "--json", "headRefOid,commits,statusCheckRollup"])
    try:
        data = json.loads(out or "")
        head = data["headRefOid"]
        last = data["commits"][-1]["oid"]
        rollup = data["statusCheckRollup"]
        passed = any(str(e.get("conclusion") or e.get("state") or "").upper() in ("SUCCESS", "PASS") for e in rollup)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None
    if not head or head != last:
        return "unknown", "the checks read may be those of another commit than the head"
    pinned = info.get("match_head")
    if pinned is not None and pinned != head:
        return "unknown", "the commit the command names is not the pull request's head"
    found = _from_rollup(out)
    if found and found[0] == "green" and not passed:
        return "none", "no check of the head commit succeeded"
    return found


def ci_state(info: dict, call, project=None, sleep=time.sleep, wait_s: float | None = None,
             poll_s: float | None = None, clock=time.monotonic, pinned: bool = False) -> tuple[str, str]:
    """(green | none | red | pending | unknown, detail) for the pull request a merge command names. `none` is gh
    answering that the pull request has no checks and the repository has no workflows (no CI configured); `unknown`
    is gh not answering at all. With workflows, an empty list may only mean the checks have not started yet, so it is
    re-checked for up to `wait_s` seconds and then counts as pending."""
    if info["tool"] != "gh":
        why = "a push to a default branch has no pull request" if info["tool"] == "git" else "glab merges are not checked"
        return "unknown", why
    poll = _poll_head if pinned else _poll
    found = poll(info, call)
    if found is None or found[0] != "none":
        return found or ("unknown", "gh gave no checks (no gh, no network or no pull request)")
    flows = workflow_files(project)
    if not flows:
        return found
    if would_trigger(flows, changed_files(info, call)) is False:
        return "none", "no CI for these paths: no workflow is set to run for the files this pull request changes"
    wait_s = CI_WAIT_S if wait_s is None else wait_s
    poll_s = CI_POLL_S if poll_s is None else poll_s
    end = clock() + wait_s
    while clock() < end:
        rest = timebox.left()
        if rest is not None and rest <= poll_s:  # no time to wait again: the same answer as a wait that ran out
            return "pending", "the repository has workflows but no checks showed up within the time limit"
        sleep(poll_s)
        found = poll(info, call)
        if found is None:
            return "unknown", "gh stopped answering while waiting for the checks to start"
        if found[0] != "none":
            return found
    return "pending", f"the repository has workflows but no checks showed up in {int(wait_s)} s"


# ------------------------------------------------------------------ Foundry's review store (read only)

def foundry_data_dirs() -> list[Path]:
    """Foundry's data folders: its default one (counsel_core/paths.py) and any other `foundry*` install."""
    base = Path.home() / ".claude" / "plugins" / "data"
    try:
        return sorted(p for p in base.glob(FOUNDRY_DATA_GLOB) if (p / "runs").is_dir())
    except OSError:
        return []


def _json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _same(a, b) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except (OSError, TypeError, ValueError):
        return False


def open_critical(project, branch: str | None, dirs: list | None = None) -> tuple[int | None, str]:
    """(count, run id) of open Critical findings in the latest finished review of this repository and branch;
    (None, "") when no such review is found and (None, run id) when its findings cannot be read. A finding the user
    marked invalid in triage is not open."""
    best = None  # (started_at, run folder)
    for data in (dirs if dirs is not None else foundry_data_dirs()):
        runs = Path(data) / "runs"
        try:
            names = sorted((p for p in runs.iterdir() if p.is_dir()), reverse=True)[:MAX_RUNS_READ]
        except OSError:
            continue
        for run in names:
            state = _json(run / "state.json")
            if not isinstance(state, dict) or state.get("phase") != "done" or not state.get("repo_root"):
                continue
            if not _same(state["repo_root"], project):
                continue
            change = _json(run / "change.json")
            if branch and isinstance(change, dict) and change.get("head") not in (None, branch):
                continue
            started = state.get("started_at") or 0
            if best is None or started > best[0]:
                best = (started, run)
    if best is None:
        return None, ""
    found = _json(best[1] / "findings.json")
    if not isinstance(found, dict) or not isinstance(found.get("findings") or [], list):
        return None, best[1].name
    triage = _json(best[1] / "triage.json")
    calls = triage.get("findings") if isinstance(triage, dict) and isinstance(triage.get("findings"), dict) else {}
    count = 0
    for f in found.get("findings") or []:
        if not isinstance(f, dict) or f.get("level") != "critical":
            continue
        call = calls.get(f.get("id"))
        if isinstance(call, dict) and call.get("verdict") == "invalid":
            continue
        count += 1
    return count, best[1].name


# ------------------------------------------------------------------ the decision

def decide(info: dict, settings: dict, project, sources: dict | None = None, run=None,
           foundry_dirs: list | None = None, sleep=None) -> dict:
    """{action: allow | ask, reason, options} for a merge command. Never raises."""
    who = effective_who(settings, sources)
    # What Autonomous Mode says about who merges (autonomous.overlay); both keys are absent while it is off.
    if settings.get("autonomous.merge_waits") and who == SESSION:
        who = "user"
    lifted = bool(settings.get("autonomous.merge_lifted")) and who != SESSION
    if lifted:
        who = SESSION
    device = list(settings.get("gates.mr.device_checks_required") or [])
    head = f"{info['what']} ({info['target']})"
    options = ["merge it", "do not merge it"]
    notes = []
    if device:
        notes.append("device checks you must have done: " + ", ".join(device))
    checked = None
    if info.get("green"):  # a plain merge, where `merge_unticked` holds
        try:
            call = _Budget(run, project, TIMEOUT_S + CI_WAIT_S + 10)
            state, detail = ci_state(info, call, project, sleep=sleep or time.sleep, pinned=True)
        except Exception:
            state, detail = "unknown", "the checks could not be read"
        if state != "green":
            return {"action": "ask", "options": options, "unchecked": True,
                    "reason": "; ".join([f"{head}: the checks are not green for the pull request's head commit "
                                         f"(CI: {state}, {detail})", *notes])}
        checked = (state, detail)
    if who == "user":
        return {"action": "ask", "options": options,
                "reason": "; ".join([f"{head}: only the user may merge, so ask the user first", *notes])}
    if who == "conductor":
        return {"action": "ask", "options": options,
                "reason": "; ".join([f"{head}: merges go through the conductor, so ask the conductor, which asks "
                                     "the user", *notes])}
    unmet, facts = [], []
    try:
        call = _Budget(run, project, TIMEOUT_S + CI_WAIT_S + 10)
        if settings.get("gates.mr.require_ci_green", True):
            state, detail = checked or ci_state(info, call, project, sleep=sleep or time.sleep)
            facts.append(f"CI: {state} ({detail})" if state != "unknown" else f"CI state unknown ({detail})")
            if state not in ("green", "none"):
                unmet.append("CI state unknown, which counts as not green" if state == "unknown"
                             else f"CI is not green ({detail})")
        if settings.get("gates.mr.block_on_critical", True):
            branch = git_branch(project, run)
            if branch is None:
                unmet.append("git could not say the branch, so the review read may be another branch's")
            count, review = open_critical(project, branch, foundry_dirs)
            if count is None and review:
                unreadable = f"the findings file of Foundry review {review} cannot be read"
                facts.append(unreadable)
                unmet.append(unreadable)
            elif count is None:
                if settings.get("gates.mr.require_review", False):
                    facts.append("no Foundry review found")
                    unmet.append("no Foundry review found for this branch")
                else:
                    facts.append("no Foundry review found, so no Critical finding is open (a review is not required)")
            else:
                facts.append(f"Foundry review {review}: {count} open Critical finding(s)")
                if count:
                    unmet.append(f"{count} open Critical Foundry finding(s) in review {review}")
    except Exception:  # facts are best effort: what could not be read is unmet or noted, never a crash
        unmet.append("the facts could not be gathered")
    if not unmet and not device:
        return {"action": "allow", "options": [], "lifted": lifted,
                "reason": f"{head}: the session may merge ({'; '.join(facts) or 'no checks required'})"}
    parts = [f"{head}: not allowed to merge yet"] if unmet else [f"{head}: needs the user's word"]
    parts += [f"unmet: {u}" for u in unmet] + notes
    if facts:
        parts.append("facts: " + "; ".join(facts))
    return {"action": "ask", "options": options, "reason": "; ".join(parts)}
