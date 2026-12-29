#!/usr/bin/env python3
"""The script side of `atelier:ink-change`: what in an Ink change needs the user's approval, read from the real diff.
Standard library only, no model. Run inside the repository.

  ink_change.py start --name <name> [--files a,b]   the proposal file to write (made when missing); prints its path
  ink_change.py items [--proposal <file>]           a JSON array, last line: [] or one question naming everything
                                                    that needs approval
  ink_change.py confirm [--proposal <file>] --approved [<item>...]   fails when the change now needs more than that
  ink_change.py breaking                            yes or no, with no newline
  ink_change.py approved --answer <text>            passes only for yes
  ink_change.py proposal-check                      the check of the proposal routine: every heading answered

The diff is the working tree (committed, uncommitted and untracked) against the merge base of HEAD and origin/main.
Listed: a new token, a changed token value (tokens and brands), a removed token or export, a new export, a changed
prop or signature of what react/src/index.ts exports (and of the declarations those signatures name), a changed token
build script. A type used only inside a module is not listed. Where an exported type is `keyof typeof` an object (the
icon names), each key added or removed is listed and the values are not. Breaking: a removed token, export or key, or a
changed or removed signature. A removed token or export is listed with the places that use it. A change to what a prop
means that leaves every declaration as it was cannot be seen here.

Anything this cannot read or understand is an error (non-zero exit), never an empty list. So are a proposal with a
`## Stopped` section, a change to a package file inside Ink's design layers, and no change in the layers at all."""
from __future__ import annotations

import argparse
import difflib
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path

LAYERS = ("Ink/tokens/", "Ink/react/", "Ink/gallery/", "Ink/brands/")
LAYER_FILES = ("Ink/README.md", "docs/ink-design.md")
PACKAGE_FILES = ("package.json", "package-lock.json")
TOKENS = "Ink/tokens/tokens.json"
INDEX = "Ink/react/src/index.ts"
SOURCE = "Ink/react/src/"
SECTIONS = ("base", "light", "dark")
PROPOSALS = "docs/design/ink-proposals"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
SEARCHED = {".css", ".scss", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".html", ".json", ".py"}
CODE = {".ts", ".tsx", ".js", ".jsx"}
MAX_PLACES = 20


class Unreadable(Exception):
    """The answer cannot be told: the step fails."""


# ------------------------------------------------------------------ git and files


def git(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Unreadable(f"git {args[0]} did not run: {exc}") from None
    if r.returncode != 0:
        raise Unreadable(f"git {args[0]} failed: {r.stderr.decode(errors='replace').strip()[:300]}")
    return r.stdout.decode("utf-8", errors="surrogateescape")


def top() -> Path:
    return Path(git(Path("."), "rev-parse", "--show-toplevel").strip())


def merge_base(root: Path) -> str:
    return git(root, "merge-base", "HEAD", "origin/main").strip()


def changed(root: Path, base: str) -> list[str]:
    out = git(root, "diff", "--name-only", "--no-renames", "-z", base, "--")
    out += git(root, "ls-files", "-z", "--others", "--exclude-standard")
    return sorted({p for p in out.split("\0") if p})


def in_layers(path: str) -> bool:
    return path.startswith(LAYERS) or path in LAYER_FILES


def before(root: Path, base: str, path: str) -> str | None:
    """The file at the merge base; None when it was not there."""
    if not git(root, "ls-tree", "-z", base, "--", path).strip("\0"):
        return None
    text = git(root, "show", f"{base}:{path}")
    try:
        text.encode("utf-8")
    except UnicodeError:
        raise Unreadable(f"{path} at the merge base is not UTF-8 text") from None
    return text


def now(root: Path, path: str) -> str | None:
    p = root / path
    if not p.exists() and not p.is_symlink():
        return None
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise Unreadable(f"{path} could not be read: {exc}") from None


def parse_json(text: str, path: str):
    def unique(pairs):
        keys = [k for k, _ in pairs]
        if len(set(keys)) != len(keys):
            raise Unreadable(f"{path} names a key twice")
        return dict(pairs)

    try:
        return json.loads(text, object_pairs_hook=unique)
    except ValueError as exc:
        raise Unreadable(f"{path} is not valid JSON: {exc}") from None


def shown(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value)
    return text if len(text) <= 60 else text[:57] + "..."


# ------------------------------------------------------------------ tokens and brands


def token_table(text: str, path: str) -> tuple[dict, dict]:
    """({(section, name): value}, everything that is not a section or the description)."""
    data = parse_json(text, path)
    if not isinstance(data, dict) or not all(isinstance(data.get(s), dict) for s in SECTIONS):
        raise Unreadable(f"{path} has no {', '.join(SECTIONS)} tables")
    table = {(s, n): v for s in SECTIONS for n, v in data[s].items()}
    rest = {k: v for k, v in data.items() if k not in SECTIONS and k != "$description"}
    return table, rest


def token_changes(root: Path, base: str) -> tuple[list[str], list[str], list[str]]:
    """(lines to approve, breaking reasons, names of removed tokens)."""
    old_text, new_text = before(root, base, TOKENS), now(root, TOKENS)
    if old_text is None or new_text is None:
        raise Unreadable(f"{TOKENS} is missing at the merge base or now")
    (old, old_rest), (new, new_rest) = token_table(old_text, TOKENS), token_table(new_text, TOKENS)
    if old_rest != new_rest:
        raise Unreadable(f"{TOKENS} changed outside its base, light and dark tables")
    old_names, new_names = {n for _, n in old}, {n for _, n in new}
    lines, breaking = [], []
    gone = sorted(old_names - new_names)
    for name in sorted(new_names - old_names):
        lines.append(f"new token --ink-{name}")
    for name in gone:
        lines.append(f"removed token --ink-{name}, with no alias")
        breaking.append(name)
    for section, name in sorted(set(old) | set(new)):
        if name not in old_names or name not in new_names:
            continue
        a, b = old.get((section, name)), new.get((section, name))
        if (section, name) not in new:
            lines.append(f"token --ink-{name} is no longer set for {section}")
            breaking.append(f"{name} ({section})")
        elif (section, name) not in old:
            lines.append(f"token --ink-{name} is now set for {section}: {shown(b)}")
        elif a != b:
            lines.append(f"token --ink-{name} ({section}) changes from {shown(a)} to {shown(b)}")
    return lines, breaking, gone


def flat(value, prefix: str = "") -> dict:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k != "$description":
                out.update(flat(v, f"{prefix}.{k}" if prefix else k))
        return out
    return {prefix: value}


def brand_changes(root: Path, base: str, paths: list[str]) -> list[str]:
    lines = []
    for path in paths:
        if not path.startswith("Ink/brands/") or path.endswith(".md"):
            continue
        if not path.endswith(".json"):
            lines.append(f"brand file {path} changed")
            continue
        old_text, new_text = before(root, base, path), now(root, path)
        old = flat(parse_json(old_text, path)) if old_text is not None else {}
        new = flat(parse_json(new_text, path)) if new_text is not None else {}
        for key in sorted(set(old) | set(new)):
            if old.get(key) != new.get(key) or (key in old) != (key in new):
                lines.append(f"brand {Path(path).stem}: {key} changes from "
                             f"{shown(old[key]) if key in old else '(not set)'} to "
                             f"{shown(new[key]) if key in new else '(not set)'}")
    return lines


# ------------------------------------------------------------------ TypeScript, as far as is needed


REGEX = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/")
BEFORE_REGEX = re.compile(r"(?:^|[(,=:\[!&|?;]|=>|\breturn)\s*$")


def strip_ts(text: str, path: str) -> str:
    """The text without comments, with every run of blanks as one space outside strings."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise Unreadable(f"{path}: a comment is not closed")
            i = j + 2
            out.append(" ")
        elif c == "/" and (m := REGEX.match(text, i)) and BEFORE_REGEX.search(text[max(0, i - 40):i]):
            out.append(m.group())  # kept whole: a quote or backtick in a regular expression opens no string
            i = m.end()
        elif c in "\"'`":
            j = i + 1
            while j < n and text[j] != c and (c == "`" or text[j] != "\n"):
                j += 2 if text[j] == "\\" else 1
            if j < n and text[j] == c:
                out.append(text[i:j + 1])
                i = j + 1
            else:  # a quote in JSX text ("don't") is just a character
                out.append(c)
                i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


EXPORT_LIST = re.compile(r"export\s+(type\s+)?\{([^{}]*)\}\s*(?:from\s*(['\"])([^'\"]+)\3)?\s*;?")
EXPORT_DECL = re.compile(r"export\s+(?:declare\s+)?(?:async\s+)?(?:const|let|function|class|type|interface|enum)\s+"
                         r"([A-Za-z_$][\w$]*)")


def exports(text: str | None) -> dict[str, str]:
    """{exported name: where it comes from} of the index. An export form that is not understood is an error."""
    if text is None:
        raise Unreadable(f"{INDEX} is missing at the merge base or now")
    code = strip_ts(text, INDEX)
    found: dict[str, str] = {}
    for m in re.finditer(r"(?<![\w$.])export(?![\w$])", code):
        listed = EXPORT_LIST.match(code, m.start())
        if listed:
            source = listed.group(4) or "."
            for part in listed.group(2).split(","):
                words = part.split()
                if not words:
                    continue
                if words[0] == "type" and len(words) > 1:
                    words = words[1:]
                if len(words) == 3 and words[1] == "as":
                    local, name = words[0], words[2]
                elif len(words) == 1:
                    local = name = words[0]
                else:
                    raise Unreadable(f"{INDEX}: the export of {part.strip()!r} is not understood")
                found[name] = f"{local} from {source}"
            continue
        declared = EXPORT_DECL.match(code, m.start())
        if not declared:
            raise Unreadable(f"{INDEX}: an export is not understood: {code[m.start():m.start() + 60]!r}")
        found[declared.group(1)] = "declared here"
    if not found:
        raise Unreadable(f"{INDEX} exports nothing that can be read")
    return found


DECLARATION = re.compile(r"^(export\s+)?(default\s+)?(?:declare\s+)?(?:async\s+)?(function|type|interface|const|let|class|enum)\b"
                         r"\s*\*?\s*([A-Za-z_$][\w$]*)?", re.M)


def cut(code: str, start: int, kind: str) -> str:
    """One declaration's public part: a type, interface or value whole; a function, class or arrow up to its body."""
    depth, i, n = 0, start, len(code)
    closed = False  # a function's parameter list has ended, so a brace can be its body
    while i < n:
        c = code[i]
        if c in "\"'`":
            j = code.find(c, i + 1)
            if j >= 0 and (c == "`" or "\n" not in code[i:j]):
                i = j + 1
                continue
        if kind == "function" and c == "{" and depth == 0 and closed:
            head = code[start:i].rstrip()
            if not head.endswith((":", "|", "&")):  # else it is an object type in the return annotation
                return head
        if kind in ("const", "let") and depth == 0 and code.startswith("=>", i):
            return code[start:i]
        if c in "({[":
            depth += 1
        elif c in ")}]":
            depth -= 1
            if depth < 0:
                break
            closed = closed or (c == ")" and depth == 0)
        elif depth == 0 and c == ";":
            return code[start:i]
        elif depth == 0 and c == "\n":
            rest = code[i:].lstrip()
            done = code[start:i].rstrip()
            if (kind != "function" and done and not done.endswith(("=", "|", "&", ",", ":", "extends", "=>"))
                    and not rest.startswith(("|", "&", "=", "{", ".", "?", ":", "=>", "extends"))):
                return done
        i += 1
    if depth != 0:
        raise Unreadable("a declaration has unbalanced brackets")
    return code[start:i]


def declarations(text: str, path: str, public: set[str]) -> dict[str, str]:
    """{name: its public part} of the top-level declarations that a user of Ink can see: exported ones, types (props
    are often a type that is not exported) and functions the index exports."""
    code = strip_ts(text, path)
    found: dict[str, str] = {}
    for m in DECLARATION.finditer(code):
        exported, default, kind, name = m.groups()
        name = "default" if default else name
        if not name or not (exported or kind in ("type", "interface") or name in public):
            continue
        try:
            part = cut(code, m.start(), kind)
        except Unreadable as exc:
            raise Unreadable(f"{path}: {name}: {exc}") from None
        part = "\n".join(re.sub(r"\s+", " ", line).strip() for line in part.split("\n") if line.strip())
        part = re.sub(r"^export (default )?", "", part)
        found[name] = f"{found[name]}\n{part}" if name in found else part  # overloads
    return found


PATTERN = re.compile(r"\(\s*\{([^{}]*)\}\s*:")  # destructured props: ({ a, b = 1 }: Props)
OPTIONAL = re.compile(r"(readonly )?[\w$'\"-]+\?\s*:")


def shape(part: str) -> tuple[str, set[str]]:
    """(the declaration, its defaults): a function's destructured names are left out, since the type says which props
    there are; a default or a rename in the pattern is kept, as it changes what a prop does."""
    defaults: set[str] = set()
    if part.startswith(("function ", "async function ")):
        def one(m: re.Match) -> str:
            defaults.update(" ".join(e.split()) for e in m.group(1).split(",") if "=" in e or ":" in e)
            return "({}:"
        part = PATTERN.sub(one, part)
    return part, defaults


def only_added_optional(old: str, new: str) -> bool:
    """Whether `new` is `old` with nothing but whole optional members added."""
    ops = difflib.SequenceMatcher(a=old.split("\n"), b=new.split("\n"), autojunk=False).get_opcodes()
    added = []
    for tag, _, _, start_at, end_at in ops:
        if tag == "insert":
            added += new.split("\n")[start_at:end_at]
        elif tag != "equal":
            return False
    return all(OPTIONAL.match(line) and sum(map(line.count, "({[")) == sum(map(line.count, ")}]")) for line in added)


def compare(old: str, new: str) -> tuple[bool, bool]:
    """(changed, breaking) between two public parts of one name."""
    (a, a_defaults), (b, b_defaults) = shape(old), shape(new)
    if a == b:
        return a_defaults != b_defaults, not a_defaults <= b_defaults
    return True, not (a_defaults <= b_defaults and only_added_optional(a, b))


def is_source(path: str) -> bool:
    return (path.startswith(SOURCE) and path.endswith((".ts", ".tsx")) and path != INDEX
            and not re.search(r"\.(test|spec)\.tsx?$", path))


# ------------------------------------------------------------------ what Ink's exports name


NAMED = re.compile(r"(?:^|;)[ \t]*(?:import|export)\s+(?:type\s+)?(?:[A-Za-z_$][\w$]*\s*,\s*)?\{([^{}]*)\}", re.M)
DEFAULT_IMPORT = re.compile(r"(?:^|;)[ \t]*import\s+(?:type\s+)?([A-Za-z_$][\w$]*)\s*(?:,|from(?![\w$]))", re.M)
DEFAULT_EXPORT = re.compile(r"(?:^|;)[ \t]*export\s+default\s+([A-Za-z_$][\w$]*)[ \t]*;?[ \t]*$", re.M)
ANY_NAME = re.compile(r"(?<![\w$.])import\s+(?:type\s+)?(?:[A-Za-z_$][\w$]*\s*,\s*)?\*\s*as(?![\w$])"
                      r"|(?<![\w$.])import\s*\(")  # `* as ns` or `import('./x').T`: any name may come from elsewhere
IDENTIFIER = re.compile(r"(?<![\w$])[A-Za-z_$][\w$]*")
TYPE_KINDS = ("type ", "interface ", "declare ", "enum ", "class ", "const enum ")


def imported(code: str, path: str, aliases: dict[str, set[str]]) -> set[str]:
    """The names a file imports or lists; adds to `aliases` what each renamed one stands for."""
    here: set[str] = set()
    for m in NAMED.finditer(code):
        for part in m.group(1).split(","):
            words = part.split()
            if len(words) > 1 and words[0] == "type" and words[1] != "as":
                words = words[1:]
            if not words:
                continue
            if len(words) == 3 and words[1] == "as":
                aliases.setdefault(words[2], set()).add(words[0])
                here.update((words[0], words[2]))
            elif len(words) == 1:
                here.add(words[0])
            else:
                raise Unreadable(f"{path}: the name {part.strip()!r} is not understood")
    for m in DEFAULT_IMPORT.finditer(code):
        aliases.setdefault(m.group(1), set()).add("default")
        here.add(m.group(1))
    for m in DEFAULT_EXPORT.finditer(code):
        aliases.setdefault("default", set()).add(m.group(1))
    return here


def module(source: str, sources: dict[str, str]) -> str | None:
    """The file an import path in the index means, when it is one of `sources`."""
    if source == ".":
        return INDEX
    stem = posixpath.normpath(posixpath.join(SOURCE, source))
    return next((stem + end for end in (".tsx", ".ts", ".d.ts", "/index.tsx", "/index.ts") if stem + end in sources),
                None)


# `keyof typeof X`: only the names of X's members are part of the type (group 2 marks a form that reads further)
KEYOF = re.compile(r"(?<![\w$])keyof\s+typeof\s+([A-Za-z_$][\w$]*)([ \t]*[.\[])?"
                   r"|(?<![\w$])keyof\s*\(\s*typeof\s+([A-Za-z_$][\w$]*)\s*\)")
SPACE = re.compile(r"\s*")
KEY = re.compile(r"'([^'\\\n]*)'|\"([^\"\\\n]*)\"|([A-Za-z_$][\w$]*|\d+)")
OBJECT_END = re.compile(r"[ \t]*(?:as[ \t]+const(?![\w$]))?[ \t]*(?:satisfies[ \t][^\n;]*)?[ \t]*(?:;|\r?\n|$)")


def object_keys(code: str, name: str) -> set[str] | None:
    """The keys of `const <name> = { ... }`; None when they cannot be told for certain (no plain object literal, a
    spread, a computed key, an accessor)."""
    start = re.search(rf"^(?:export\s+)?const\s+{re.escape(name)}\s*=\s*\{{", code, re.M)
    if not start:
        return None
    i, n, keys = start.end(), len(code), set()
    while True:
        i = SPACE.match(code, i).end()
        if code.startswith("}", i):
            break
        key = KEY.match(code, i)
        if not key:
            return None
        keys.add(next(g for g in key.groups() if g is not None))
        i = SPACE.match(code, key.end()).end()
        if i >= n or code[i] not in ":,(}":
            return None
        depth = 0
        while i < n:  # over the value, to the next `,` or the closing brace
            c = code[i]
            if depth == 0 and c in ",}":
                break
            if c in "\"'`":
                j = code.find(c, i + 1)
                if j >= 0 and (c == "`" or "\n" not in code[i:j]):
                    i = j + 1
                    continue
            elif c == "/" and (m := REGEX.match(code, i)) and BEFORE_REGEX.search(code[max(0, i - 40):i]):
                i = m.end()
                continue
            if c in "({[":
                depth += 1
            elif c in ")}]":
                depth -= 1
                if depth < 0:
                    return None
            i += 1
        if i >= n:
            return None
        if code[i] == ",":
            i += 1
    return keys if OBJECT_END.match(code, i + 1) else None


def key_names(sources: dict[str, str], decls: dict, found: set[tuple[str, str]]) -> dict[str, set[str]]:
    """{declaration name: the keys it takes with `keyof typeof`} of what `reachable` found."""
    targets = [(path, name, m) for path, name in sorted(found) for m in KEYOF.finditer(decls[path][name])]
    names: dict[str, set[str]] = {}
    if not targets:
        return names
    codes = {path: strip_ts(text, path) for path, text in sources.items()}
    aliases: dict[str, set[str]] = {}
    here = {path: imported(code, path, aliases) for path, code in codes.items()}

    def declares(path: str, value: str) -> bool:
        return bool(re.search(rf"^(?:export\s+)?(?:declare\s+)?(?:const|let)\s+{re.escape(value)}(?![\w$])",
                              codes[path], re.M))

    for path, name, m in targets:
        target = m.group(1) or m.group(3)
        if declares(path, target):
            holders = [(path, target)]
        elif target in here[path]:
            holders = [(p, v) for p in codes for v in sorted({target} | aliases.get(target, set())) if declares(p, v)]
        else:
            holders = []
        keys = object_keys(codes[holders[0][0]], holders[0][1]) if len(holders) == 1 and not m.group(2) else None
        if keys is None:
            raise Unreadable(f"{path}: {name}: the names it takes from `keyof typeof {target}` cannot be read for "
                             "certain (write the object out as `const NAME = { key: value }`)")
        names.setdefault(name, set()).update(keys)
    return names


def reachable(sources: dict[str, str], index: dict[str, str]) -> tuple[dict, set[tuple[str, str]]]:
    """({path: {name: public part}}, the (path, name) of every declaration that the index exports or that such a
    declaration names). Where it cannot be told which declaration a name means, every one of that name counts."""
    codes = {path: strip_ts(text, path) for path, text in sources.items()}
    aliases: dict[str, set[str]] = {}
    here = {path: imported(code, path, aliases) for path, code in codes.items()}
    origins = {}
    for name, origin in index.items():
        local, listed, source = origin.partition(" from ")
        origins[name] = (local, source) if listed else (name, ".")
    public = set(index) | {local for local, _ in origins.values()} | {n for names in aliases.values() for n in names}
    decls = {path: declarations(text, path, public) for path, text in sources.items()}
    ambient = {name for path, found in decls.items() if path.endswith(".d.ts") for name in found}

    def anywhere(name: str) -> list[tuple[str, str]]:
        names, todo = set(), [name]
        while todo:
            n = todo.pop()
            if n not in names:
                names.add(n)
                todo.extend(aliases.get(n, ()))
        return [(path, n) for path in decls for n in sorted(names) if n in decls[path]]

    todo = []
    for local, source in origins.values():
        path = module(source, sources)
        todo += [(path, local)] if local in decls.get(path, {}) else anywhere(local)
    found: set[tuple[str, str]] = set()
    while todo:
        node = todo.pop()
        if node in found:
            continue
        found.add(node)
        path, name = node
        part = decls[path][name]
        words = set(IDENTIFIER.findall(KEYOF.sub(" ", part)))  # `keyof typeof X`: key_names reads X's keys alone
        # a function or value with no written return type (not a component): what it returns cannot be told from
        # its signature, so every type its file declares or imports counts
        if not name[0].isupper() and part.startswith(("function ", "async function ", "const ", "let ")) \
                and part.rstrip().endswith(")"):
            words |= {n for n, p in decls[path].items() if p.startswith(TYPE_KINDS)} | here[path]
        for word in words:
            if word in decls[path]:
                todo.append((path, word))
            elif word in here[path] or word in ambient or ANY_NAME.search(codes[path]):
                todo += anywhere(word)
    return decls, found


def source_texts(root: Path, base: str) -> tuple[dict[str, str], dict[str, str]]:
    """Every source file of Ink's React package and its index, at the merge base and now."""
    def wanted(listed: str) -> list[str]:
        return sorted({p for p in listed.split("\0") if p and (p == INDEX or is_source(p))})

    old = {p: before(root, base, p) for p in wanted(git(root, "ls-tree", "-r", "-z", "--name-only", base, "--", SOURCE))}
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", SOURCE)
    new = {p: now(root, p) for p in wanted(listed)}
    return ({p: t for p, t in old.items() if t is not None}, {p: t for p, t in new.items() if t is not None})


def react_changes(root: Path, base: str, paths: list[str]) -> tuple[list[str], list[str], list[str]]:
    """(lines to approve, breaking reasons, names of removed exports)."""
    lines, breaking = [], []
    old_index, new_index = exports(before(root, base, INDEX)), exports(now(root, INDEX))
    gone = sorted(set(old_index) - set(new_index))
    for name in sorted(set(new_index) - set(old_index)):
        lines.append(f"new export {name}")
    for name in gone:
        lines.append(f"removed export {name}, with no alias")
        breaking.append(name)
    for name in sorted(set(old_index) & set(new_index)):
        if old_index[name] != new_index[name]:
            lines.append(f"export {name} now is {new_index[name]} (was {old_index[name]})")

    # only what the index exports and what those signatures name, before or now; by name over all changed files, so
    # that a declaration moved to another file as it was is no change
    public = set(old_index) | set(new_index)
    old_all: dict[str, list[str]] = {}
    new_all: dict[str, list[str]] = {}
    if any(map(is_source, paths)):
        old_texts, new_texts = source_texts(root, base)
        old_decls, old_found = reachable(old_texts, old_index)
        new_decls, new_found = reachable(new_texts, new_index)
        old_keys = key_names(old_texts, old_decls, old_found)
        new_keys = key_names(new_texts, new_decls, new_found)
        for name in sorted(set(old_keys) & set(new_keys)):  # an icon added or removed is one of these
            if name in gone:
                continue
            for key in sorted(new_keys[name] - old_keys[name]):
                lines.append(f"new value '{key}' of {name}")
            for key in sorted(old_keys[name] - new_keys[name]):
                lines.append(f"removed value '{key}' of {name}, with no alias")
                breaking.append(f"{key} ({name})")
        for path, name in sorted(old_found | new_found):
            if path not in paths:
                continue
            for decls, into in ((old_decls, old_all), (new_decls, new_all)):
                part = decls.get(path, {}).get(name)
                if part is not None:
                    into.setdefault(name, []).append(part)
    for name in sorted(old_all):
        if name in gone:
            continue
        if name not in new_all:
            if name in public:
                lines.append(f"the declaration of {name} is gone from where it was (its props may have changed)")
                breaking.append(name)
            else:
                lines.append(f"the type {name} was removed")
                breaking.append(name)
        else:
            differs, breaks = compare("\n".join(sorted(old_all[name])), "\n".join(sorted(new_all[name])))
            if differs:
                lines.append(f"the props or signature of {name} changed"
                             + ("" if breaks else " (only added to)"))
                if breaks:
                    breaking.append(name)
    return lines, breaking, gone


# ------------------------------------------------------------------ where a removed name is used


def places(root: Path, tokens: list[str], names: list[str]) -> dict[str, list[str]]:
    wanted = {f"--ink-{t}": re.compile(rf"--ink-{re.escape(t)}(?![\w-])") for t in tokens}
    code_only = {n: re.compile(rf"(?<![\w$]){re.escape(n)}(?![\w$])") for n in names}
    found: dict[str, list[str]] = {k: [] for k in [*wanted, *code_only]}
    if not found:
        return found
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    paths = sorted({p for p in listed.split("\0") if p},
                   key=lambda p: ("vendor" in Path(p).parts, p))  # the plugins' own code first
    for path in paths:
        suffix = Path(path).suffix
        if suffix not in SEARCHED or {"node_modules", "dist", "build"} & set(Path(path).parts) \
                or path == TOKENS or path.startswith(PROPOSALS):
            continue
        full = root / path
        if not full.is_file():
            continue
        try:
            text = full.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise Unreadable(f"{path} could not be searched: {exc}") from None
        for key, pattern in [*wanted.items(), *(code_only.items() if suffix in CODE else ())]:
            for number, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    found[key].append(f"{path}:{number}")
    return found


# ------------------------------------------------------------------ the answer


def stopped(root: Path, proposal: str | None) -> str:
    """What the proposal's `## Stopped` section says; "" when it has none."""
    if not proposal:
        return ""
    text = now(root, proposal.strip())
    if text is None:
        raise Unreadable(f"the proposal {proposal} is missing")
    m = re.search(r"^##[ \t]+stopped\b[^\n]*\n?(.*?)(?=^##[ \t]|\Z)", text, re.M | re.S | re.I)
    if not m:
        return ""
    return m.group(1).strip() or "(no reason written)"


def assess(root: Path, proposal: str | None) -> tuple[list[str], bool, str]:
    """(lines to approve, whether it breaks, the places text)."""
    why = stopped(root, proposal)
    if why:
        raise Unreadable(f"the writer stopped, and the user has to decide ({proposal}):\n{why}")
    base = merge_base(root)
    paths = changed(root, base)
    layer = [p for p in paths if in_layers(p)]
    if not layer:
        raise Unreadable("nothing under Ink's design layers changed against the merge base with origin/main: "
                         "there is no Ink change to go on with. The writer's reply says why.")
    packaged = [p for p in layer if Path(p).name in PACKAGE_FILES]
    if packaged:
        raise Unreadable(f"package files are Ink's plumbing, not a design layer: {', '.join(packaged)}")
    lines, breaking, gone_tokens = token_changes(root, base)
    lines += brand_changes(root, base, layer)
    react_lines, react_breaking, gone_names = react_changes(root, base, layer)
    lines += react_lines
    breaking += react_breaking
    for p in layer:
        if p.startswith("Ink/tokens/") and p != TOKENS and not p.startswith("Ink/tokens/dist/") \
                and Path(p).suffix in (".mjs", ".js", ".ts", ".json"):
            lines.append(f"the token build or check {p} changed")
    used = places(root, gone_tokens, gone_names)
    where = []
    for name, found in used.items():
        more = f", and {len(found) - MAX_PLACES} more" if len(found) > MAX_PLACES else ""
        where.append(f"  {name} is used at: {', '.join(found[:MAX_PLACES]) or 'no place found'}{more}")
    return lines, bool(breaking), "\n".join(where)


def question(lines: list[str], where: str) -> str:
    return "\n".join(["Ink changes:", *(f"- {line}" for line in lines)] + ([where] if where else []))


def approval_lines(text: str) -> set[str]:
    return {line for line in text.splitlines() if line.startswith("- ")}


# ------------------------------------------------------------------ the commands


HEADINGS = ("Need", "Screens", "Change", "Props", "States", "Mockup")


def proposal_check(root: Path) -> None:
    """The proposals that differ from HEAD each have every heading with something under it."""
    out = git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", PROPOSALS)
    paths = [item[3:] for item in out.split("\0") if len(item) > 3 and item.endswith(".md")]
    if not paths:
        raise Unreadable(f"no proposal was written under {PROPOSALS}")
    problems = []
    for path in paths:
        text = now(root, path) or ""
        for heading in HEADINGS:
            m = re.search(rf"^## {heading}[ \t]*$(.*?)(?=^## |\Z)", text, re.M | re.S)
            if not m or not m.group(1).strip():
                problems.append(f"{path}: `## {heading}` is missing or empty")
    if problems:
        raise Unreadable("\n".join(problems))


def start(root: Path, name: str, files: str) -> str:
    name = name.strip()
    if not NAME_RE.fullmatch(name):
        raise Unreadable(f"the name {name!r} must be lower case letters, digits and hyphens")
    for entry in (f.strip() for f in files.split(",")):
        if not entry:
            continue
        parts = Path(entry).parts
        inside = in_layers(entry) or in_layers(entry + "/") or entry.startswith("docs/design/")
        if Path(entry).is_absolute() or ".." in parts or not inside or Path(entry).name in PACKAGE_FILES:
            raise Unreadable(f"{entry!r} is not in Ink's design layers: an Ink change names only files of "
                             "Ink/tokens, react, gallery, brands, Ink/README.md, docs/ink-design.md or docs/design")
    path = f"{PROPOSALS}/{name}.md"
    target = root / path
    if any(p.is_symlink() for p in (target, *list(target.parents)[:3])):
        raise Unreadable(f"{path} or a folder above it is a link")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"# Ink proposal: {name}\n\n## Need\n\n## Screens\n\n## Change\n\n## Props\n\n"
                          "## States\n\n## Mockup\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ink_change.py")
    commands = parser.add_subparsers(dest="command", required=True)
    begin = commands.add_parser("start")
    begin.add_argument("--name", required=True)
    begin.add_argument("--files", default="")
    commands.add_parser("items").add_argument("--proposal")
    confirm = commands.add_parser("confirm")
    confirm.add_argument("--proposal")
    confirm.add_argument("--approved", nargs="*", default=[])
    commands.add_parser("breaking")
    commands.add_parser("proposal-check")
    commands.add_parser("approved").add_argument("--answer", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "approved":
            if args.answer.strip().lower() not in ("yes", "y"):
                raise Unreadable(f"the change was not approved: the answer was {args.answer.strip()!r}, not yes")
            return 0
        root = top()
        if args.command == "start":
            sys.stdout.write(start(root, args.name, args.files))
        elif args.command == "items":
            lines, _, where = assess(root, args.proposal)
            print(json.dumps([question(lines, where)] if lines else []))
        elif args.command == "proposal-check":
            proposal_check(root)
        elif args.command == "breaking":
            sys.stdout.write("yes" if assess(root, None)[1] else "no")
        else:
            lines, _, where = assess(root, args.proposal)
            new = approval_lines(question(lines, where)) - approval_lines("\n".join(args.approved))
            if new:
                raise Unreadable("the change now needs more than what was approved; start the flow again:\n"
                                 + "\n".join(sorted(new)))
    except (Unreadable, OSError, RecursionError) as exc:
        print(f"ink_change: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
