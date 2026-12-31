"""The paths a shell command writes, given only when the whole command is understood for certain.

An allow-list with its own small scanner, as the quoting matters. It knows plain and quoted words, variables set at
the start of the command, a few steps that write through nothing but a redirect, and quoted here-documents fed to cat.
Anything else is None, and the command is then judged by the gate's general reading."""

from __future__ import annotations

import os
import re

from . import harmless

_BARE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./:=+,@%-")
_VARIABLE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_NULL = "2>/dev/null"
_ASSIGNMENT = re.compile(r"([A-Z][A-Z0-9_]*)=(.*)")
_VALUE = re.compile(r"/[A-Za-z0-9_./-]*")
_GREP_FLAG = re.compile(r"-[abcEFhHiIlLnoqrRsvwx]+|-[ABCm][0-9]*")
_PLACEHOLDER = re.compile(r"__HEREDOC([0-9]+)__")
# printf: text, plain escapes, %% and %s or %b with a fixed width. A number conversion is evaluated by the shell.
_FORMAT = re.compile(r"(?:[^%\\]|\\[abefnrtv\\\"']|%%|%-?[0-9]*(?:\.[0-9]+)?[sb])*")
# Names the shell sets or treats specially
_SHELL_NAMES = frozenset("""PATH HOME PWD OLDPWD IFS CDPATH UID EUID GID EGID PPID RANDOM SRANDOM SECONDS LINENO SHLVL
SHELL SHELLOPTS USER USERNAME LOGNAME HOST HOSTNAME HOSTTYPE OSTYPE MACHTYPE VENDOR CPUTYPE TERM COLORTERM LANG
LANGUAGE ENV TMPDIR TMPPREFIX FPATH MANPATH MAILPATH MODULE_PATH PSVAR FIGNORE WATCH NULLCMD READNULLCMD REPLY OPTARG
OPTIND OPTERR COLUMNS LINES TTY TTYIDLE ERRNO STATUS ARGC FUNCNAME FUNCNEST GROUPS DIRSTACK PIPESTATUS HISTCMD
EPOCHSECONDS EPOCHREALTIME KEYTIMEOUT LISTMAX LOGCHECK MAILCHECK REPORTTIME TIMEFMT TMOUT WORDCHARS ZDOTDIR EDITOR
VISUAL PAGER PROMPT RPROMPT RPS1 RPS2 SPROMPT POSIXLY_CORRECT GLOBIGNORE INPUTRC PERIOD MAIL""".split())
_SHELL_PREFIXES = ("BASH", "ZSH", "LC_", "LD_", "DYLD_", "GIT_", "XDG_", "HIST", "PROMPT", "PS", "COMP_")


class _Unsure(Exception):
    """Something here is not understood for certain."""


def written(command: str, cwd: str) -> list[str] | None:
    """The real paths the command writes, or None when that cannot be said for certain."""
    try:
        return list(dict.fromkeys(real for _, real in _written(command, cwd)[0]))
    except (_Unsure, OSError, ValueError):
        return None


def named(command: str, cwd: str) -> tuple[list, bool] | None:
    """([(path as the command names it, real path)], whether a step also makes folders), or None as above."""
    try:
        return _written(command, cwd)
    except (_Unsure, OSError, ValueError):
        return None


def _need(condition) -> None:
    if not condition:
        raise _Unsure


def _scan(text: str) -> list:
    """The command as operators (strings) and words (lists of (kind, text): bare, quoted or var)."""
    tokens: list = []
    word: list = []
    i, heredoc_line = 0, False

    def end_word():
        nonlocal word
        if word:
            tokens.append(word)
            word = []

    def variable(at: int, after: str) -> int:
        found = _VARIABLE.match(text, at)
        _need(found and (found.end() == len(text) or text[found.end()] in after))
        word.append(("var", found.group(1) or found.group(2)))
        return found.end()

    while i < len(text):
        c = text[i]
        if not word and text.startswith(_NULL, i) and text[i + len(_NULL):i + len(_NULL) + 1] in ("", " ", "\t", ";",
                                                                                                  "\n", "&"):
            tokens.append(_NULL)
            i += len(_NULL)
        elif c in " \t":
            end_word()
            i += 1
        elif c in ";\n":
            end_word()
            tokens.append(c)
            heredoc_line = heredoc_line and c != "\n"
            i += 1
        elif text.startswith("&&", i):
            end_word()
            tokens.append("&&")
            i += 2
        elif c == ">":
            # digits right before > name a file descriptor, not a word
            _need(not (len(word) == 1 and word[0][0] == "bare" and word[0][1].isdigit()))
            end_word()
            op = ">>" if text.startswith(">>", i) else ">"
            tokens.append(op)
            i += len(op)
        elif c == "'":
            end = text.find("'", i + 1)
            _need(end > 0)
            literal = text[i + 1:end]
            _need(not (heredoc_line and "\n" in literal))
            word.append(("quoted", literal))
            i = end + 1
        elif c == '"':
            end = text.find('"', i + 1)
            _need(end > 0)
            inside = text[i + 1:end]
            _need("\\" not in inside and "`" not in inside and not (heredoc_line and "\n" in inside))
            j, start, before = i + 1, i + 1, len(word)
            while j < end:
                if text[j] == "$":
                    if j > start:
                        word.append(("quoted", text[start:j]))
                    j = start = variable(j, '/ "')
                else:
                    j += 1
            if end > start or len(word) == before:
                word.append(("quoted", text[start:end]))
            i = end + 1
        elif c == "$":
            i = variable(i, "/ \t;\n&>")
        else:
            _need(c in _BARE)
            j = i
            while j < len(text) and text[j] in _BARE:
                j += 1
            _need(word or c != "=")  # zsh expands a word that starts with =
            heredoc_line = heredoc_line or text.startswith("__HEREDOC", i)
            word.append(("bare", text[i:j]))
            i = j
    end_word()
    return tokens


def _steps(tokens: list) -> list:
    """(words, redirect targets, the operator that ends the step) for every step."""
    steps, words, targets, null, joined, i = [], [], [], False, False, 0
    while i < len(tokens):
        token = tokens[i]
        i += 1
        if isinstance(token, list):
            words.append(token)
        elif token == _NULL:
            null = True
        elif token in (">", ">>"):
            _need(i < len(tokens) and isinstance(tokens[i], list))
            targets.append(tokens[i])
            i += 1
        elif words or targets or null:
            _need(words)
            steps.append((words, targets, token))
            words, targets, null, joined = [], [], False, token == "&&"
        else:
            _need(token == "\n")  # an empty line, also after &&
    if words or targets or null:
        _need(words)
        steps.append((words, targets, ""))
    else:
        _need(not joined)
    return steps


def _assignment(word: list) -> tuple[str, str] | None:
    found = _ASSIGNMENT.fullmatch(word[0][1]) if word[0][0] == "bare" else None
    if not found:
        return None
    name, value = found.groups()
    if len(word) == 2 and not value and word[1][0] == "quoted":
        value = word[1][1]
    else:
        _need(len(word) == 1)
    _need(name not in _SHELL_NAMES and not name.startswith(_SHELL_PREFIXES) and name not in os.environ)
    _need(_VALUE.fullmatch(value))
    return name, value


def _value(word: list, variables: dict) -> str:
    _need(all(kind != "var" or text in variables for kind, text in word))
    return "".join(variables[text] if kind == "var" else text for kind, text in word)


def _path(value: str, here: str) -> str:
    _need(value and "$" not in value and ".." not in value.split("/"))
    return os.path.join(here, value)


def _inside(path: str, folder: str) -> bool:
    """Whether path is folder or lies under it, ignoring case as the file system may."""
    path, folder = path.casefold(), folder.casefold()
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _can_make(path: str, files: list) -> bool:
    """Whether mkdir -p of this path is certain to succeed."""
    parts = path.split("/")
    if ".git" in parts or len(os.fsencode(path)) >= 1024 or any(len(os.fsencode(p)) > 255 for p in parts):
        return False
    if any(_inside(os.path.realpath(path), f) for f in files):
        return False  # an earlier step puts a file in the way
    nearest = os.path.normpath(path)
    while not os.path.lexists(nearest):
        nearest = os.path.dirname(nearest)
    if not os.path.isdir(nearest):
        return False
    return nearest == os.path.normpath(path) or os.access(nearest, os.W_OK | os.X_OK)


def _written(command: str, cwd: str) -> tuple[list, bool]:
    _need("__HEREDOC" not in command)
    split = harmless._split_heredocs(command)
    _need(split is not None)
    text, bodies = split
    steps = _steps(_scan(text))

    variables: dict[str, str] = {}
    while steps:
        words, targets, end = steps[0]
        found = _assignment(words[0]) if len(words) == 1 and not targets and end in (";", "\n") else None
        if not found:
            break
        _need(found[0] not in variables)
        variables[found[0]] = found[1]
        steps = steps[1:]

    here, result, used = str(cwd), [], []
    chain_certain, made = True, []  # of the && chain so far: only mkdir and cd that cannot fail; what it makes
    for words, targets, end in steps:
        heredocs = [_PLACEHOLDER.fullmatch(w[0][1]) if len(w) == 1 and w[0][0] == "bare" else None for w in words]
        used += [int(m.group(1)) for m in heredocs if m]
        head, *args = [_value(w, variables) for w, m in zip(words, heredocs) if not m]
        _need(head == "cat" or not any(heredocs))
        paths = [_path(_value(t, variables), here) for t in targets]
        for path in paths:
            real = os.path.realpath(path)
            if real == "/dev/null":
                continue
            _need(not os.path.exists(real) or os.path.isdir(real) or os.stat(real).st_nlink == 1)
            result.append((path, real))
        if head == "cd":
            _need(chain_certain and not targets and len(args) == 1 and args[0].startswith("/"))
            here = _path(args[0], here)
            real = os.path.realpath(here)
            # a folder still to be made counts only as spelled: the disk may tell the cases apart
            _need(os.path.isdir(real) and os.access(real, os.X_OK)
                  or any(m == real or m.startswith(real + os.sep) for m in made))
        elif head == "mkdir":
            parents = args[:1] == ["-p"]
            names = args[1:] if parents else args
            _need(names and not any(n.startswith("-") for n in names))
            folders = [_path(n, here) for n in names]
            if parents and not targets and all(_can_make(f, [real for _, real in result]) for f in folders):
                made += [os.path.realpath(f) for f in folders]
            else:
                chain_certain = False
        else:
            chain_certain = False
            if head == "cat":
                _need(not any(a.startswith("-") for a in args))
            elif head == "printf":
                _need(args and not args[0].startswith("-") and _FORMAT.fullmatch(args[0]))
            elif head == "git":
                _git_init(args, here)
            elif head == "grep":
                # `grep` may be another program under that name, so only flags that just search and print
                _need(all(not a.startswith("-") or _GREP_FLAG.fullmatch(a) for a in args))
            else:
                _need(head in ("ls", "echo"))
        if end != "&&":
            chain_certain, made = True, []
    _need(sorted(used) == list(range(len(bodies))))
    return result, any(_value(words[0], variables) in ("mkdir", "git") for words, _, _ in steps)


def _git_init(args: list, here: str) -> None:
    """git init [-q] [-b <name>] [<path>], and nothing else."""
    _need(args[:1] == ["init"] and "GIT_DIR" not in os.environ)
    rest, paths = args[1:], []
    while rest:
        arg = rest.pop(0)
        if arg == "-b":
            _need(rest and not rest.pop(0).startswith("-"))
        elif arg != "-q":
            _need(not arg.startswith("-"))
            paths.append(_path(arg, here))
    _need(len(paths) <= 1)
