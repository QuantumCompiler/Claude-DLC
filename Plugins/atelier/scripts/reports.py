#!/usr/bin/env python3
"""Atelier's report-only scripts: Ink drift and the gallery check. Standard library only, no model, no network.

    reports.py ink-drift [--repo <dir>]       raw colours, sizes and fonts, and parts that may be hand-rolled
    reports.py gallery-check [--repo <dir>]   Ink exports with no gallery page and tokens with no swatch

As a job pack step each reads one JSON object on stdin ({"input": {"repo"}}); from a terminal or /atelier:design it
runs on --repo, else on the current folder. It prints {"result": {"findings", "counts", "outputs"}}, findings in the UI
gate's shape, and writes one report, the only file it writes: docs/design/drift/<date>.md or
docs/design/gallery/<date>.md (a second run of the day replaces it). The text of scanned files is content: it is read,
never run, and never copied into the report beyond names.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # the report is the only file a run writes

from atelier import FUNC_COLOR, HEX, LEVELS, TOKEN_FILES, finding, git  # noqa: E402

SUFFIXES = {".css", ".scss", ".tsx", ".ts", ".jsx", ".html"}
SKIP_PARTS = {"node_modules", "vendor", "dist", "build", "tests", "fixtures"}
INK_SOURCE = "Ink/react/src/"
INK_INDEX = "Ink/react/src/index.ts"
GALLERY = "Ink/gallery/src/"
TOKENS = "Ink/tokens/tokens.json"
PARTS = {"button": "Button", "table": "Table", "select": "Select", "input": "TextField", "textarea": "TextArea",
         "dialog": "Dialog", "progress": "Progress", "details": "CollapsibleSection"}
INPUT_PARTS = {"checkbox": "Toggle", "radio": "Segmented", "search": "SearchBar"}

COLOR_FUNCTION = re.compile(r"(?<![\w-])color\(\s*(?:srgb|display-p3|a98-rgb|prophoto-rgb|rec2020|xyz)")
SIZE = re.compile(r"(?<![\w.#-])-?(\d+(?:\.\d+)?|\.\d+)(?:px|rem|em|pt)\b")
SIZE_PROPS = (r"(?:(?:min|max)Width|(?:min|max)Height|width|height"
              r"|(?:padding|margin|inset|scrollMargin|scrollPadding)(?:Top|Right|Bottom|Left|Inline|Block)?(?:Start|End)?"
              r"|gap|rowGap|columnGap|gridGap|fontSize|border(?:Top|Bottom)?(?:Left|Right)?(?:Radius|Width)?"
              r"|outlineWidth|outlineOffset|top|left|right|bottom|flexBasis|letterSpacing|textIndent)")
SIZE_KEY = re.compile(rf"""(?<![\w$-])['"]?{SIZE_PROPS}['"]?\s*:(?!:)""")
SIZE_STRING = re.compile(rf"""(?<![\w$-])['"]?{SIZE_PROPS}['"]?\s*[:=]\s*\{{?\s*(['"`])((?:(?!\1)[^\n])*)\1""")
STYLE_STRING = re.compile(r"""\.style\.\w+\s*=\s*(['"`])((?:(?!\1)[^\n])*)\1""")
# a CSS declaration ends at `;`, `}` or the end of the text; what ends at `{` is a selector
CSS_DECLARATION = re.compile(r"(?<![\w$@.#-])\$?-{0,2}[A-Za-z_][\w-]*\s*:\s*([^;{}]*)(?=[;}]|\Z)")
# a declaration written in a script's string or template
TEXT_DECLARATION = re.compile(r"""(?<![\w($.-])(?:--)?[a-z]+(?:-[a-z]+)*\s*:\s*((?:\$\{[^{}\n]*\}|[^;{}'"`\n])*)""")
FONT_CSS = re.compile(r"""(?<![\w-])font-family['"]?\s*:\s*([^;{}\n]*(?:,\s*\n[^;{}\n]*)*)""")
FONT_JSX = re.compile(r"""(?<![\w-])fontFamily['"]?\s*[:=]\s*\{?\s*(['"`])((?:(?!\1)[^\n])*)\1""")
FONT_SHORT = re.compile(r"""(?<![\w-])font['"]?\s*:\s*([^;{}\n]+)""")
AFTER_SIZE = re.compile(r"""\d(?:px|rem|em|pt|%)(?:\s*/\s*[\w.]+)?\s+["'A-Za-z-]""")
REGEX_LITERAL = re.compile(r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/")


# ------------------------------------------------------------------ reading


def lex(text: str, lang: str) -> tuple[str, str]:
    """(code, bare) for "js", "css", "scss" or "html", each as long as `text` with the same line breaks: `code` has the
    comments blanked, `bare` also the insides of strings, so that braces and tags in them are not read."""
    code, bare = list(text), list(text)

    def blank(out: list[str], start: int, end: int) -> None:
        out[start:end] = [c if c == "\n" else " " for c in out[start:end]]

    def comment(start: int, end: int) -> None:
        blank(code, start, end)
        blank(bare, start, end)

    if lang == "html":
        for m in re.finditer(r"<!--.*?-->", text, re.S):
            comment(*m.span())
        clean = "".join(code)
        for m in re.finditer(r"(?is)<(style|script)\b[^>]*>(.*?)</\1\s*>", clean):
            start, end = m.span(2)
            inner = lex(m.group(2), "css" if m.group(1).lower() == "style" else "js")
            code[start:end], bare[start:end] = list(inner[0]), list(inner[1])
        return "".join(code), "".join(bare)

    i, template, depths, last = 0, False, [], ""
    while i < len(text):
        c, two = text[i], text[i:i + 2]
        if template:
            if c == "\\":
                blank(bare, i, i + 2)
                i += 2
            elif c == "`":
                template, last = False, c
                i += 1
            elif two == "${":
                template, last = False, "{"
                depths.append(0)
                i += 2
            else:
                blank(bare, i, i + 1)
                i += 1
            continue
        if two == "/*" and text.find("*/", i + 2) >= 0:
            end = text.find("*/", i + 2) + 2
            comment(i, end)
            i = end
            continue
        if two == "//" and lang != "css" and text[i - 1:i] != ":" and not (lang == "scss" and text[i - 1:i] == "("):
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            comment(i, end)
            i = end
            continue
        if c in "'\"" and not (lang == "js" and text[i - 1:i].isalnum()):  # an apostrophe in JSX text opens nothing
            m = re.compile(rf"{c}(?:\\.|[^{c}\\\n])*{c}").match(text, i)
            if m:
                blank(bare, i + 1, m.end() - 1)
                i, last = m.end(), c
                continue
        if lang == "js":
            if c == "`" and text.find("`", i + 1) >= 0:
                template = True
                i += 1
                continue
            if c == "/" and (not last or last in "(,=:[!&|?{;"):
                m = REGEX_LITERAL.match(text, i)
                if m:
                    blank(bare, i + 1, m.end() - 1)
                    i, last = m.end(), "/"
                    continue
            if depths and c == "{":
                depths[-1] += 1
            elif depths and c == "}":
                if depths[-1]:
                    depths[-1] -= 1
                else:
                    depths.pop()
                    template = True
        if not c.isspace():
            last = c
        i += 1
    return "".join(code), "".join(bare)


def read(root: Path, rel: str, skipped: dict[str, str]) -> str | None:
    """The text of a file of the project, or None after noting in `skipped` why it was not scanned."""
    path = root / rel
    try:
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            skipped[rel] = "a link"
        elif not path.is_file():
            skipped[rel] = "not found, or not a file"
        else:
            text = path.read_bytes().decode("utf-8-sig")
            if "\0" not in text:
                return text
            skipped[rel] = "not text"
    except UnicodeDecodeError:
        skipped[rel] = "not UTF-8 text"
    except OSError as exc:
        skipped[rel] = f"cannot be read ({exc.strerror or 'error'})"
    return None


def listed(root: Path) -> list[str]:
    """The project's files: tracked, and untracked but not ignored."""
    out = git(str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    return sorted({p for p in out.split("\0") if p})


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def exports(text: str) -> dict[str, int]:
    """{name: line} of the value exports of an index.ts."""
    code = lex(text, "js")[0]
    out: dict[str, int] = {}
    for block in re.finditer(r"\bexport\s*\{([^}]*)\}", code):
        for item in re.finditer(r"[^,]+", block.group(1)):
            words = item.group().split()
            if words and words[0] != "type":
                at = block.start(1) + item.start() + len(item.group()) - len(item.group().lstrip())
                out.setdefault(words[-1], line_of(code, at))
    for m in re.finditer(r"\bexport\s+(?:async\s+)?(?:function|const|let|class)\s+([A-Za-z_$][\w$]*)", code):
        out.setdefault(m.group(1), line_of(code, m.start(1)))
    return out


# ------------------------------------------------------------------ ink drift


def is_drift_file(rel: str) -> bool:
    p = Path(rel)
    if p.suffix.lower() not in SUFFIXES or rel.startswith(TOKEN_FILES):
        return False
    if any(part in SKIP_PARTS for part in p.parts[:-1]) or ".test." in p.name or ".spec." in p.name:
        return False
    return "app" in p.parts[:-1] or rel.startswith(INK_SOURCE)


def closing(bare: str, start: int) -> int:
    """The offset after the brace that closes the one at `start`."""
    depth = 0
    for i in range(start, len(bare)):
        depth += {"{": 1, "}": -1}.get(bare[i], 0)
        if not depth:
            return i + 1
    return len(bare)


def style_ranges(bare: str) -> list[tuple[int, int]]:
    """Where a script writes a style object: `style={...}`, an object it names there, or one typed CSSProperties."""
    starts = [m.end() - 1 for m in re.finditer(r"\bstyle=\{", bare)]
    for name in set(re.findall(r"\bstyle=\{\s*([A-Za-z_$][\w$]*)\s*\}", bare)):
        starts += [m.end() - 1 for m in re.finditer(rf"\b(?:const|let)\s+{re.escape(name)}\b[^=\n]*=\s*\{{", bare)]
    starts += [m.end() - 1 for m in re.finditer(r"\bCSSProperties\b[^=\n;(){}]*=\s*\{", bare)]
    return [(s, closing(bare, s)) for s in starts]


def nonzero_sizes(text: str, offset: int = 0) -> list[int]:
    return [offset + m.start() for m in SIZE.finditer(text) if float(m.group(1))]


def size_offsets(code: str, bare: str, lang: str) -> list[int]:
    """Where a raw size is written."""
    # an @media or @container condition is not a declaration
    code = re.sub(r"@(?:media|container)\b[^{};]*", lambda m: re.sub(r"[^\n]", " ", m.group()), code)
    found: list[int] = []

    def declarations(pattern: re.Pattern, text: str, offset: int) -> None:
        for m in pattern.finditer(text):
            found.extend(nonzero_sizes(m.group(1), offset + m.start(1)))

    if lang in ("css", "scss"):
        declarations(CSS_DECLARATION, code, 0)
    elif lang == "html":
        for m in re.finditer(r"(?is)<style\b[^>]*>(.*?)</style\s*>", code):
            declarations(CSS_DECLARATION, m.group(1), m.start(1))
        for m in re.finditer(r"""(?<![\w-])style\s*=\s*(['"])(.*?)\1""", code, re.S):
            declarations(TEXT_DECLARATION, m.group(2), m.start(2))
        for m in re.finditer(r"(?is)<script\b[^>]*>(.*?)</script\s*>", code):
            start, end = m.span(1)
            found.extend(start + at for at in size_offsets(code[start:end], bare[start:end], "js"))
    else:
        declarations(TEXT_DECLARATION, code, 0)
        for pattern in (SIZE_STRING, STYLE_STRING):
            for m in pattern.finditer(code):
                found.extend(nonzero_sizes(m.group(2), m.start(2)))
        for start, end in style_ranges(bare):
            found.extend(nonzero_sizes(code[start:end], start))
            for key in SIZE_KEY.finditer(code, start, end):
                value = re.match(r"[^,{}\n]*", bare[key.end():end]).group()
                branches = re.split(r"\?\??|:|\|\|", value)
                for branch in branches[1:] if len(branches) > 1 else branches:
                    number = re.fullmatch(r"[\s(]*(-?(?:\d+(?:\.\d+)?|\.\d+))[\s)]*(?:as const\s*)?", branch)
                    if number and float(number.group(1)):
                        found.append(key.start())
    return found


def raw_font(value: str) -> bool:
    bare = value.replace("!important", "").strip().strip("\"'").strip()
    if not bare or bare.startswith("${") or "var(--ink-font-" in bare or "var(--font-" in bare:
        return False
    return bare not in ("inherit", "initial", "unset", "revert")


def font_offsets(code: str) -> list[int]:
    found = [m.start() for m in FONT_CSS.finditer(code) if raw_font(m.group(1))]
    found += [m.start() for m in FONT_JSX.finditer(code) if raw_font(m.group(2))]
    found += [m.start() for m in FONT_SHORT.finditer(code) if AFTER_SIZE.search(m.group(1)) and raw_font(m.group(1))]
    return found


def colour_lines(code: str, lang: str) -> list[int]:
    found, offset = [], 0
    for n, line in enumerate(code.split("\n"), 1):
        hits = [m for m in HEX.finditer(line)
                if not re.search(r"""(?:\.|href=\{?\s*["']|url\(\s*["']?)$""", line[:m.start()])
                # in a style sheet, `#add:hover {` is a selector
                and not (lang in ("css", "scss") and re.match(r"[^;{}]*\{", code[offset + m.end():]))]
        hits += [m for m in FUNC_COLOR.finditer(line)
                 if line[m.start() - 1:m.start()] != "." and not re.match(r"\s*(?:from\s+)?var\(", line[m.end():])]
        if hits or COLOR_FUNCTION.search(line):
            found.append(n)
        offset += len(line) + 1
    return found


def hand_rolled(code: str, bare: str) -> list[tuple[int, str, str]]:
    """(line, tag, Ink component) of each JSX element Ink has a part for."""
    out = []
    for m in re.finditer(rf"<({'|'.join(PARTS)})(?=[\s/>]|\Z)", bare):
        tag, component = m.group(1), PARTS[m.group(1)]
        if tag == "input":
            depth, end = 0, m.end()
            while end < len(bare) and (depth or bare[end] != ">"):
                depth += {"{": 1, "}": -1}.get(bare[end], 0)
                end += 1
            kind = re.search(r"""\btype\s*=\s*\{?\s*["'](\w+)["']""", code[m.end():end])
            if kind and kind.group(1) in ("file", "hidden", "range", "color"):  # Ink has no part for these
                continue
            component = INPUT_PARTS.get(kind.group(1) if kind else "", component)
        out.append((line_of(bare, m.start()), tag, component))
    return out


def ink_parts(root: Path, rel: str, skipped: dict[str, str], cache: dict[str, set[str]]) -> set[str]:
    """Ink's exports as the file's project has them: Ink's own index, else the copy vendored in its app."""
    parts = Path(rel).parts
    apps = [Path(*parts[:i + 1]) for i in range(len(parts) - 1) if parts[i] == "app"]
    candidates = [INK_INDEX] + [(app / "vendor/ink/react" / tail).as_posix()
                                for app in reversed(apps) for tail in ("src/index.ts", "index.ts")]
    for index in candidates:
        if (root / index).is_file():
            if index not in cache:
                text = read(root, index, skipped)
                cache[index] = set(exports(text)) if text is not None else set()
            return cache[index]
    return set()


def ink_drift(root: Path) -> tuple[list[dict], int, dict[str, str]]:
    """(findings, how many files were scanned, {file not scanned: why})."""
    findings: list[dict] = []
    skipped: dict[str, str] = {}
    cache: dict[str, set[str]] = {}
    scanned = 0
    for rel in filter(is_drift_file, listed(root)):
        text = read(root, rel, skipped)
        if text is None:
            continue
        scanned += 1
        suffix = Path(rel).suffix.lower()
        lang = {".css": "css", ".scss": "scss", ".html": "html"}.get(suffix, "js")
        code, bare = lex(text, lang)
        found: dict[tuple[int, str], dict] = {}

        def add(line: int, level: str, title: str, blurb: str, fix: str) -> None:
            found.setdefault((line, title), finding(level, title, rel, line, blurb, fix))

        for n in colour_lines(code, lang):
            add(n, "medium", "raw colour", "A colour is written as a value, not as an Ink token.",
                "Use an Ink colour token.")
        for at in font_offsets(code):
            add(line_of(code, at), "medium", "raw font", "A font family is written as a value, not as an Ink token.",
                "Use var(--font-ui) for text and var(--font-mono) for code.")
        for at in size_offsets(code, bare, lang):
            add(line_of(code, at), "low", "raw size", "A size is a fixed value, not an Ink token.",
                "Use an Ink size, space or corner token.")
        if suffix in (".tsx", ".jsx") and "app" in Path(rel).parts[:-1]:
            elements = hand_rolled(code, bare)
            have = ink_parts(root, rel, skipped, cache) if elements else set()
            for n, tag, component in elements:
                if component in have:
                    add(n, "low", f"may be hand-rolled: <{tag}>", f"This <{tag}> may be hand-rolled; Ink has {component}.",
                        f"Use Ink's {component} if it fits.")
        findings += sorted(found.values(), key=lambda f: (f["start_line"], f["title"]))
    return findings, scanned, skipped


# ------------------------------------------------------------------ gallery check


def shown_tokens(code: str, names: list[str]) -> set[str]:
    """The tokens a gallery file shows: quoted, written as --ink-<name>, or made by a template over a literal list."""
    shown = {n for n in names
             if re.search(rf"""(['"`]){re.escape(n)}\1|--ink-{re.escape(n)}(?![\w-])""", code)}
    lists = {m.group(1): m.group(2)
             for m in re.finditer(r"\bconst\s+(\w+)\b[^=\n]*=\s*\[([^\[\]]*)\]", code)}
    values: dict[str, set[str]] = {}
    loops = [(m.group(2), lists.get(m.group(1), "")) for m in
             re.finditer(r"\b(\w+)\s*\.\s*(?:map|forEach|flatMap)\s*\(\s*\(?\s*(\w+)", code)]
    loops += [(m.group(2), m.group(1)) for m in
              re.finditer(r"\[([^\[\]]*)\](?:\s*as const\s*\))?\s*\.\s*(?:map|forEach|flatMap)\s*\(\s*\(?\s*(\w+)", code)]
    loops += [(m.group(1), lists.get(m.group(2), "")) for m in
              re.finditer(r"\bfor\s*\(\s*const\s+(\w+)\s+of\s+(\w+)", code)]
    for variable, items in loops:
        values.setdefault(variable, set()).update(
            a or b for a, b in re.findall(r"""['"]([\w-]+)['"]|(?<![\w-])(\d+)(?![\w-])""", items))
    for m in re.finditer(r"((?:--ink-)?[A-Za-z][\w-]*-|--ink-)\$\{\s*(\w+)\s*\}([\w-]*)", code):
        prefix = m.group(1).removeprefix("--ink-")
        shown.update(f"{prefix}{v}{m.group(3)}" for v in values.get(m.group(2), ()))
    return shown & set(names)


def gallery_check(root: Path) -> tuple[list[dict], int, dict[str, str]]:
    """(findings, how many files were scanned, {file not scanned: why}). Nothing scanned and nothing skipped: there is
    nothing to check."""
    findings: list[dict] = []
    skipped: dict[str, str] = {}
    pages = [p for p in listed(root) if p.startswith(GALLERY) and Path(p).suffix.lower() in (".ts", ".tsx", ".js", ".jsx")
             and ".test." not in p and ".spec." not in p]
    if not pages or any(not (root / p).exists() and not (root / p).is_symlink() for p in (INK_INDEX, TOKENS)):
        return findings, 0, skipped
    index, tokens = read(root, INK_INDEX, skipped), read(root, TOKENS, skipped)
    sources = []
    for rel in pages:
        text = read(root, rel, skipped)
        if text is not None:
            code, bare = lex(text, "js")
            imports = [m.span() for m in re.finditer(
                r"""(?m)^[ \t]*import\b(?:[^'";]*?\bfrom\b)?\s*(['"])[^'"\n]*\1""", code)]
            for start, end in imports:
                blank = re.sub(r"[^\n]", " ", code[start:end])
                code, bare = code[:start] + blank + code[end:], bare[:start] + blank + bare[end:]
            sources.append((code, bare))
    scanned = len(sources) + (index is not None) + (tokens is not None)
    if not sources:  # no page could be read: every export and token would seem to be missing
        return findings, scanned, skipped

    if index is not None:
        for name, line in exports(index).items():
            if any(re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", bare) for _, bare in sources):
                continue
            findings.append(finding("low" if name[0].islower() else "medium", f"no gallery page: {name}", INK_INDEX, line,
                                    f"Ink exports {name} and the gallery never uses it.", "Show it in Ink's gallery."))
    if tokens is not None:
        try:
            given = json.loads(tokens)
            names = list(dict.fromkeys(n for group in ("base", "light", "dark") for n in given.get(group, {})))
        except (ValueError, TypeError, AttributeError):
            skipped[TOKENS] = "not the JSON of Ink's tokens"
            return findings, scanned - 1, skipped
        shown = set().union(*(shown_tokens(code, names) for code, _ in sources))
        for name in names:
            if name in shown:
                continue
            at = re.search(rf"""(?m)^\s*{re.escape(json.dumps(name))}\s*:""", tokens)
            line = line_of(tokens, at.end()) if at else 1
            findings.append(finding("low", f"no swatch: {one_line(name)}", TOKENS, line,
                                    f"The token {one_line(name)} is not shown in the gallery.", "Show it in Ink's gallery."))
    return findings, scanned, skipped


# ------------------------------------------------------------------ the report


KINDS = {
    "ink-drift": (ink_drift, "drift", "Ink drift",
                  "Nothing to scan: no UI files under a folder named `app` or under `Ink/react/src`."),
    "gallery-check": (gallery_check, "gallery", "Gallery check",
                      f"There is nothing to check: it needs `{INK_INDEX}`, `{GALLERY.rstrip('/')}` and `{TOKENS}`."),
}


def one_line(text: str) -> str:
    """A name from the project as plain text on one line."""
    return re.sub(r"[\x00-\x1f\x7f`]", "?", text)


def report_path(root: Path, folder: str, date: str) -> Path:
    """docs/design/<folder>/<date>.md, refused when it or a folder above it is a link."""
    path = root
    for part in ("docs", "design", folder, f"{date}.md"):
        path = path / part
        if path.is_symlink():
            raise SystemExit(f"{path.relative_to(root).as_posix()} is a link")
    return path


def report(title: str, date: str, nothing: str, findings: list[dict], counts: dict, scanned: int,
           skipped: dict[str, str]) -> str:
    lines = [f"# {title}: {date}", ""]
    if not scanned and not skipped:
        lines.append(nothing)
    elif not scanned:
        lines.append("Nothing was scanned, so this says nothing about the project.")
    else:
        lines.append(f"Files scanned: {scanned}. Findings: " + ", ".join(f"{counts[x]} {x}" for x in LEVELS) + ".")
        if skipped:
            lines += ["", f"Files not scanned: {len(skipped)}. This report does not cover them."]
    if findings:
        lines += ["", "## Findings", ""]
        lines += [f"- `{one_line(f['file'])}:{f['start_line']}` {f['level']}: {f['title']}. {f['fix']}" for f in findings]
    if skipped:
        lines += ["", "## Not scanned", ""]
        lines += [f"- `{one_line(rel)}`: {why}" for rel, why in sorted(skipped.items())]
    return "\n".join(lines) + "\n"


def run(kind: str, repo: str) -> dict:
    scan, folder, title, nothing = KINDS[kind]
    root = Path(git(repo, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
    date = datetime.date.today().isoformat()
    path = report_path(root, folder, date)  # refused before any work
    findings, scanned, skipped = scan(root)
    counts = {x: sum(1 for f in findings if f["level"] == x) for x in LEVELS}
    text = report(title, date, nothing, findings, counts, scanned, skipped)
    path = report_path(root, folder, date)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        with path.open("x", encoding="utf-8", errors="replace") as out:
            out.write(text)
    except OSError as exc:
        raise SystemExit(f"{kind}: the report cannot be written: {exc}") from None
    return {"findings": findings, "counts": counts, "outputs": [path.relative_to(root).as_posix()]}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="reports.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in KINDS:
        sub.add_parser(name).add_argument("--repo")
    a = ap.parse_args(argv)
    repo = a.repo
    if not repo:
        given = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read().strip()
        if given:
            try:
                repo = json.loads(given)["input"]["repo"]
            except (ValueError, KeyError, TypeError):
                raise SystemExit(f"{a.cmd}: the input needs repo") from None
            if not isinstance(repo, str) or not repo:
                raise SystemExit(f"{a.cmd}: the input needs repo")
    print(json.dumps({"result": run(a.cmd, repo or ".")}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
