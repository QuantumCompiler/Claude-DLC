"""Whether a shell command that names the approval store can only read, or only write a document about it.

This is an allow-list, asked only about a command the approvals rule already caught: every step must be one known
here to change nothing but a document. Anything else, or anything not understood, is "no" and stays blocked."""

from __future__ import annotations

import ast
import os
import re
import shlex
import tempfile
from pathlib import Path

DOCS = (".md", ".txt", ".rst")
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"])([A-Za-z_][A-Za-z0-9_]*)\1")
_SEPARATORS = {";", "&&", "||", "|", "\n"}
_READERS = {"cat", "head", "tail", "grep", "egrep", "fgrep", "ls", "wc", "pwd", "echo", "stat", "diff", "cmp", "cut",
            "basename", "dirname", "realpath", "readlink", "true", "which", "jq"}
_GIT_READS = {"log", "show", "diff", "status", "blame", "ls-files", "rev-parse", "grep"}
_GIT_REFUSED = ("--output", "--open-files-in-pager", "--ext-diff", "--textconv")
_SED_SCRIPT = re.compile(r"(?:\d+|\$)(?:,(?:\d+|\$))?p(?:;(?:\d+|\$)(?:,(?:\d+|\$))?p)*")
_METHODS = {"read", "write", "replace", "index", "count", "split", "splitlines", "join", "strip", "lstrip", "rstrip",
            "find", "startswith", "endswith"}
_BUILTINS = {"open", "print", "len", "range"}
_NODES = (ast.Module, ast.Assign, ast.Expr, ast.Assert, ast.FunctionDef, ast.arguments, ast.arg, ast.Return,
          ast.Global, ast.For, ast.If, ast.IfExp, ast.JoinedStr, ast.FormattedValue, ast.AugAssign, ast.Call, ast.keyword, ast.Name, ast.Constant, ast.Attribute, ast.Subscript,
          ast.Slice, ast.BinOp, ast.Add, ast.Compare, ast.cmpop, ast.BoolOp, ast.boolop, ast.UnaryOp, ast.unaryop,
          ast.Tuple, ast.List, ast.Load, ast.Store)


def _doc(path: str, cwd: str) -> bool:
    """A document by its name and by where the name leads (a link to the store is not one)."""
    if not path or any(c in path for c in "$*?{}[]`"):
        return False
    full = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    if os.path.exists(full) and os.stat(full).st_nlink > 1:
        return False  # a hard link may be the store under another name
    return path.endswith(DOCS) and full.endswith(DOCS)


def _temp_script(path: str, cwd: str) -> str | None:
    """The real path of a .py file under a temporary folder, else None."""
    if not path.endswith(".py") or any(c in path for c in "$*?{}[]`"):
        return None
    real = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    roots = {os.path.realpath(r) for r in ("/tmp", tempfile.gettempdir())}
    return real if real.endswith(".py") and any(real.startswith(r + os.sep) for r in roots) else None


def _document_path(node, fixed: dict, cwd: str) -> bool:
    """A path given as a fixed string, or a name that only ever holds fixed strings. A built path (an f-string, a
    sum) is refused: where it leads cannot be checked, and it could be a link."""
    values = [node.value] if isinstance(node, ast.Constant) else \
        fixed.get(node.id) if isinstance(node, ast.Name) else None
    return bool(values) and all(isinstance(v, str) and _doc(v, cwd) for v in values)


def python_only_edits_documents(source: str, cwd: str) -> bool:
    """A script with no imports whose only reach outside itself is open() on documents named by a fixed string."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return False
    bound: dict[str, list] = {}
    functions = set()
    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            return False
        if isinstance(node, ast.FunctionDef):
            if node.decorator_list or node.args.defaults or node.returns or node.name in _BUILTINS:
                return False
            functions.add(node.name)
        elif isinstance(node, ast.arg):
            bound.setdefault(node.arg, []).append(None)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.setdefault(node.id, []).append(None)
    fixed: dict[str, list] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    fixed.setdefault(t.id, []).append(node.value.value)
    # a name stands for a path only when every binding of it is a fixed string
    fixed = {name: values for name, values in fixed.items() if len(values) == len(bound.get(name, []))}
    if set(bound) & _BUILTINS:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id.startswith("_") or node.id not in set(bound) | functions | _BUILTINS:
                return False
        elif isinstance(node, ast.Attribute):
            if node.attr not in _METHODS or not isinstance(node.ctx, ast.Load):
                return False
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                continue
            if not isinstance(node.func, ast.Name) or node.func.id not in functions | _BUILTINS:
                return False
            if node.func.id == "print" and node.keywords:
                return False
            if node.func.id == "open":
                if not 1 <= len(node.args) <= 2 or any(k.arg != "encoding" for k in node.keywords):
                    return False
                if not _document_path(node.args[0], fixed, cwd):
                    return False
    # open itself is only ever called: never handed on under another name
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return all(id(n) in called for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "open")


_OPERATORS = frozenset("();<>|&\n")


def _quote_after(text: str, quote: str) -> str:
    """The quote still open after this text, given the one open before it ('' for none)."""
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 1
        elif c == quote:
            quote = ""
        elif not quote and c in "'\"":
            quote = c
        i += 1
    return quote


def _words_are_plain(text: str) -> bool:
    """False when quoting makes a word that would be taken for an operator or for a here-document's place."""
    quote, word, quoted, escaped = "", "", False, False
    for c in text + " ":
        if escaped:
            word, escaped = word + c, False
        elif c == "\\" and quote != "'":
            escaped, quoted = True, True
        elif quote:
            if c == quote:
                quote = ""
            else:
                word += c
        elif c in "'\"":
            quote, quoted = c, True
        elif c in " \t" or c in _OPERATORS:
            if quoted and word and (set(word) <= _OPERATORS or "__HEREDOC" in word):
                return False
            word, quoted = "", False
        else:
            word += c
    return not quote


def _split_heredocs(command: str) -> tuple[str, list[str]] | None:
    """(the command with each quoted here-document as the word __HEREDOCn__, their bodies), or None."""
    lines = command.split("\n")
    out, bodies, i, quote = [], [], 0, ""
    while i < len(lines):
        line = lines[i]
        i += 1
        found = list(_HEREDOC.finditer(line))
        if len(found) > 1:
            return None
        if found:
            m = found[0]
            if m.group(0).startswith("<<-"):
                return None
            # only a start the shell reads the same way: outside quotes, ended plainly, the line closing its quotes
            if _quote_after(line[:m.start()], quote) or _quote_after(line, quote) \
                    or line[:m.start()].endswith("<") or line[m.end():m.end() + 1] not in ("", *" \t;&|<>)"):
                return None
            body = []
            while i < len(lines) and lines[i] != m.group(2):
                body.append(lines[i])
                i += 1
            if i >= len(lines):
                return None
            i += 1
            line = f"{line[:m.start()]} __HEREDOC{len(bodies)}__ {line[m.end():]}"
            bodies.append("\n".join(body) + "\n")
        quote = _quote_after(line, quote)
        out.append(line)
    text = "\n".join(out)
    return None if "<<" in text else (text, bodies)


def _words(text: str) -> list[str] | None:
    lex = shlex.shlex(text, posix=True, punctuation_chars="();<>|&\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:
        return None


def _long_refused(word: str) -> bool:
    name = word.split("=")[0]
    return name[:2] == "--" and len(name) > 2 and any(f.startswith(name) or name.startswith(f) for f in _GIT_REFUSED)


def _reads(words: list[str]) -> bool:
    head, args = words[0], words[1:]
    if head in _READERS:
        return True
    loose = any(c in a for a in args for c in "${}`")
    if head == "rg":
        return not loose and not any(a.startswith(("--pre", "--hostname-bin")) for a in args)
    if head == "git":
        # long options may be shortened, and -O may hide in a bundle such as -nO
        return bool(args) and args[0] in _GIT_READS and not loose and not any(
            _long_refused(a) or (a[:1] == "-" and a[:2] != "--" and "O" in a) for a in args)
    if head == "sed":
        return len(args) >= 2 and args[0] == "-n" and bool(_SED_SCRIPT.fullmatch(args[1])) \
            and not any(a.startswith("-") or any(c in a for c in "${}*?[`") for a in args[2:])
    return False


def only_reads_or_writes_documents(command: str, cwd: str) -> bool:
    """True only when every step is a known read, a document written from a quoted here-document, or a Python script
    given in this same command that only edits documents."""
    split = _split_heredocs(command)
    if split is None or "__HEREDOC" in command:
        return False
    text, bodies = split
    # anything the word splitter below would read differently from the shell
    if any(t in text for t in ("\\\n", "`", "$(", "<(", ">(", "$'", '$"')) or re.search(r"(?:^|[\s;&|()<>])#", text):
        return False
    if "\r" in text or not _words_are_plain(text):
        return False
    words = _words(text)
    if words is None:
        return False
    steps, step = [], []
    for w in words:
        if w in _SEPARATORS or (w and set(w) == {"\n"}) or (w.startswith(";") and set(w) <= {";", "\n"}):
            steps.append(step)
            step = []
        elif w and set(w) <= set("();<>|&\n") and w not in ("<", ">", ">>", ">&"):
            if w.rstrip("\n") in _SEPARATORS:
                steps.append(step)
                step = []
            else:
                return False
        else:
            step.append(w)
    steps.append(step)
    written: set[str] = set()  # temporary scripts this command wrote, each checked
    folders = [cwd]  # a cd may not take effect (after | or ||), so a name must be safe in all of them
    used = 0
    for step in steps:
        while step and step[0] in ("do", "then"):
            step = step[1:]
        if not step or step == ["done"]:
            continue
        if step[0] == "for":
            if len(step) < 3 or step[2] != "in" or not re.fullmatch(r"[a-z][a-z0-9_]*", step[1]):
                return False
            continue
        plain, target, here, i = [], None, None, 0
        while i < len(step):
            w = step[i]
            after = step[i + 1] if i + 1 < len(step) else ""
            if w == ">&":
                if after not in ("1", "2"):
                    return False
                i += 2
            elif w in (">", ">>"):
                if after != "/dev/null":
                    if target is not None:
                        return False
                    target = after
                i += 2
            elif w.startswith("__HEREDOC") and w.endswith("__"):
                if here is not None:
                    return False
                here = bodies[int(w[9:-2])]
                used += 1
                i += 1
            else:
                plain.append(w)
                i += 1
        if plain and plain[-1] in ("1", "2") and ">" in step:
            plain.pop()  # the 2 of 2>/dev/null
        if not plain:
            return False
        if target is not None:  # only `cat > file <<'END'` writes
            if plain != ["cat"] or here is None:
                return False
            script = _temp_script(target, folders[-1])
            if script and all(python_only_edits_documents(here, f) for f in folders):
                written.add(script)
            elif not all(_doc(target, f) for f in folders):
                return False
        elif plain[0] in ("python", "python3"):
            plain = [plain[0], *[w for w in plain[1:] if w not in ("-I", "-B", "-u")]]  # flags that add nothing
            if here is not None:
                if plain[1:] not in ([], ["-"]) or not all(python_only_edits_documents(here, f) for f in folders):
                    return False
            elif len(plain) != 2 or _temp_script(plain[1], folders[-1]) not in written:
                return False
        elif plain[0] == "cd":
            if len(plain) != 2 or any(c in plain[1] for c in "$*?{}[]`"):
                return False
            folders.append(str(Path(folders[-1]) / os.path.expanduser(plain[1])))
        elif here is not None or not _reads(plain):
            return False
    return used == len(bodies)


_DOC_WORD = r"[\"']?([^\s;&|<>()'\"]+\.(?:md|txt|rst))\b[\"']?"
_RUNNER = r"(?:\S*/)?(?:sh|bash|zsh|dash|ksh|fish|source|\.|python[0-9.]*|node|ruby|perl)"
_START = r"(?:^|[;&|\n(])\s*"
_RUNS = (re.compile(_START + _RUNNER + r"(?:\s+-[a-zA-Z]+)*\s*<?\s+" + _DOC_WORD),  # bash notes.md, sh < notes.md
         re.compile(_START + r"cat\s+" + _DOC_WORD + r"[^;&\n]*\|\s*" + _RUNNER + r"(?=\s|$)"),  # cat notes.md | sh
         re.compile(_START + r"(\.{0,2}/[^\s;&|<>()'\"]*\.(?:md|txt|rst))(?=\s|$|[;&|])"))  # ./notes.md


def runs_a_document(command: str, cwd: str, caught: re.Pattern) -> bool:
    """Whether the command hands a shell or an interpreter a document that holds what the approvals rule catches:
    writing such a document is allowed, running it is not."""
    for word in [w for rx in _RUNS for w in rx.findall(command)]:
        path = Path(cwd) / os.path.expanduser(word)
        try:
            if path.stat().st_size > 1 << 20 or caught.search(path.read_text(errors="replace")):
                return True
        except OSError:
            continue
    return False
